"""Fila persistente de comandos remotos destinados às sondas.

O bot não escreve no socket da placa. Ele solicita o comando à API,
que o grava no SQLite. A placa consulta a fila pela conexão TCP já
autenticada, executa o comando e envia o resultado ao servidor.
"""

from __future__ import annotations

import json
from contextlib import closing
from datetime import datetime
from datetime import timedelta
from datetime import timezone
from pathlib import Path
from typing import Any

from servidor.banco import conectar


TIPOS_COMANDO = {
    "alvo_add",
    "alvo_del",
    "intervalo",
    "testar",
    "silenciar",
}


def _agora_iso() -> str:
    """Retorna o instante UTC atual em ISO 8601."""

    return datetime.now(timezone.utc).isoformat()


def listar_sondas(
    caminho_banco: str | Path | None = None,
    limite_sem_comunicacao_segundos: int = 90,
) -> list[dict[str, Any]]:
    """Lista sondas ativas e classifica a comunicação atual."""

    agora = datetime.now(timezone.utc)

    with closing(conectar(caminho_banco)) as conexao:
        linhas = conexao.execute(
            """
            SELECT
                s.id,
                s.identificador,
                s.descricao,
                s.ativa,
                s.ultima_conexao,
                MAX(m.instante) AS ultima_medicao,
                COUNT(DISTINCT a.id) AS total_alvos
            FROM sondas AS s
            LEFT JOIN alvos AS a
                ON a.sonda_id = s.id
               AND a.ativo = 1
            LEFT JOIN medicoes AS m
                ON m.sonda_id = s.id
            WHERE s.ativa = 1
            GROUP BY s.id
            ORDER BY s.identificador
            """
        ).fetchall()

    resultado = []

    for linha in linhas:
        ultima = linha["ultima_medicao"]
        idade = None

        if ultima:
            instante = datetime.fromisoformat(
                ultima.replace("Z", "+00:00")
            )

            if instante.tzinfo is None:
                instante = instante.replace(tzinfo=timezone.utc)

            idade = max(
                0.0,
                (agora - instante.astimezone(timezone.utc)).total_seconds(),
            )

        if idade is None:
            estado = "sem_medicoes"
        elif idade > limite_sem_comunicacao_segundos:
            estado = "sem_comunicacao"
        else:
            estado = "online"

        resultado.append(
            {
                "sonda_id": linha["id"],
                "identificador": linha["identificador"],
                "descricao": linha["descricao"],
                "estado": estado,
                "ultima_conexao": linha["ultima_conexao"],
                "ultima_medicao": ultima,
                "idade_medicao_segundos": (
                    None if idade is None else round(idade, 2)
                ),
                "total_alvos": linha["total_alvos"],
            }
        )

    return resultado


def resolver_sonda(
    identificador: str | None,
    caminho_banco: str | Path | None = None,
) -> dict[str, Any]:
    """Resolve a sonda indicada ou a única sonda atualmente online."""

    sondas = listar_sondas(caminho_banco)

    if identificador:
        procurado = identificador.strip().casefold()

        for sonda in sondas:
            if sonda["identificador"].casefold() == procurado:
                return sonda

        raise ValueError("Sonda não encontrada ou inativa.")

    online = [sonda for sonda in sondas if sonda["estado"] == "online"]

    if len(online) == 1:
        return online[0]

    if not online:
        raise ValueError("Nenhuma sonda está comunicando no momento.")

    raise ValueError(
        "Há mais de uma sonda online. Informe o identificador da sonda."
    )


def enfileirar_comando(
    tipo: str,
    parametros: dict[str, Any] | None = None,
    identificador_sonda: str | None = None,
    solicitado_por: str | None = None,
    caminho_banco: str | Path | None = None,
) -> dict[str, Any]:
    """Valida e grava um comando para entrega posterior pela conexão TCP."""

    tipo = str(tipo).strip().lower()

    if tipo not in TIPOS_COMANDO:
        raise ValueError("Tipo de comando remoto inválido.")

    if parametros is None:
        parametros = {}

    if not isinstance(parametros, dict):
        raise ValueError("Os parâmetros do comando devem formar um objeto.")

    sonda = resolver_sonda(
        identificador_sonda,
        caminho_banco=caminho_banco,
    )

    with closing(conectar(caminho_banco)) as conexao:
        cursor = conexao.execute(
            """
            INSERT INTO comandos_sondas (
                sonda_id,
                tipo,
                parametros_json,
                solicitado_por
            )
            VALUES (?, ?, ?, ?)
            """,
            (
                sonda["sonda_id"],
                tipo,
                json.dumps(parametros, ensure_ascii=False),
                solicitado_por,
            ),
        )
        conexao.commit()
        comando_id = cursor.lastrowid

    return {
        "comando_id": comando_id,
        "sonda": sonda["identificador"],
        "tipo": tipo,
        "estado": "pendente",
    }


def obter_proximo_comando(
    sonda_id: int,
    caminho_banco: str | Path | None = None,
) -> dict[str, Any] | None:
    """Entrega o comando pendente mais antigo para uma sonda autenticada.

    Uma entrega sem confirmação volta a ficar disponível depois de dois
    minutos. Isso evita perder o comando se a conexão cair no meio da
    execução.
    """

    limite_reentrega = (
        datetime.now(timezone.utc) - timedelta(minutes=2)
    ).isoformat()

    with closing(conectar(caminho_banco)) as conexao:
        conexao.execute("BEGIN IMMEDIATE")

        linha = conexao.execute(
            """
            SELECT id, tipo, parametros_json
            FROM comandos_sondas
            WHERE sonda_id = ?
              AND concluido_em IS NULL
              AND (
                    entregue_em IS NULL
                    OR entregue_em < ?
              )
            ORDER BY id
            LIMIT 1
            """,
            (sonda_id, limite_reentrega),
        ).fetchone()

        if linha is None:
            conexao.commit()
            return None

        conexao.execute(
            """
            UPDATE comandos_sondas
            SET entregue_em = ?
            WHERE id = ?
            """,
            (_agora_iso(), linha["id"]),
        )
        conexao.commit()

    return {
        "comando_id": linha["id"],
        "tipo": linha["tipo"],
        "parametros": json.loads(linha["parametros_json"]),
    }


def concluir_comando(
    sonda_id: int,
    comando_id: int,
    sucesso: bool,
    resultado: str,
    caminho_banco: str | Path | None = None,
) -> None:
    """Registra a confirmação enviada pela sonda."""

    if not isinstance(comando_id, int) or isinstance(comando_id, bool):
        raise ValueError("O ID do comando deve ser inteiro.")

    if not isinstance(sucesso, bool):
        raise ValueError("O resultado do comando deve ser booleano.")

    if not isinstance(resultado, str):
        raise ValueError("A descrição do resultado deve ser texto.")

    with closing(conectar(caminho_banco)) as conexao:
        comando = conexao.execute(
            """
            SELECT tipo, parametros_json
            FROM comandos_sondas
            WHERE id = ? AND sonda_id = ?
            """,
            (comando_id, sonda_id),
        ).fetchone()

        if comando is None:
            raise ValueError("Comando não encontrado.")

        cursor = conexao.execute(
            """
            UPDATE comandos_sondas
            SET concluido_em = ?, sucesso = ?, resultado = ?
            WHERE id = ?
              AND sonda_id = ?
              AND concluido_em IS NULL
            """,
            (
                _agora_iso(),
                1 if sucesso else 0,
                resultado.strip()[:1000],
                comando_id,
                sonda_id,
            ),
        )

        if cursor.rowcount != 1:
            raise ValueError("Comando não encontrado ou já concluído.")

        if sucesso and comando["tipo"] == "alvo_del":
            parametros = json.loads(comando["parametros_json"])
            nome = str(parametros.get("nome", "")).strip()

            conexao.execute(
                """
                UPDATE alvos
                SET ativo = 0
                WHERE sonda_id = ?
                  AND nome = ? COLLATE NOCASE
                """,
                (sonda_id, nome),
            )

        conexao.commit()
