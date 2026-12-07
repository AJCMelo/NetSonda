"""Registro de medições e controle de incidentes do NetSonda.

Este módulo registra o resultado recebido de uma sonda e controla
automaticamente a abertura e o encerramento das quedas dos serviços.
"""

from __future__ import annotations

from contextlib import closing
from datetime import datetime
from datetime import timezone
from pathlib import Path

from servidor.banco import conectar


def agora_utc() -> str:
    """Retorna o instante atual no padrão ISO 8601 e no fuso UTC."""

    return datetime.now(timezone.utc).isoformat()


def converter_instante(instante: str) -> datetime:
    """Converte um instante ISO 8601 em objeto datetime."""

    instante_normalizado = instante.replace(
        "Z",
        "+00:00",
    )

    resultado = datetime.fromisoformat(
        instante_normalizado
    )

    if resultado.tzinfo is None:
        resultado = resultado.replace(
            tzinfo=timezone.utc
        )

    return resultado


def validar_ids(
    sonda_id: int,
    alvo_id: int,
) -> None:
    """Confirma que os identificadores são inteiros positivos."""

    if not isinstance(sonda_id, int) or sonda_id <= 0:
        raise ValueError(
            "sonda_id deve ser um número inteiro positivo."
        )

    if not isinstance(alvo_id, int) or alvo_id <= 0:
        raise ValueError(
            "alvo_id deve ser um número inteiro positivo."
        )


def registrar_resultado(
    sonda_id: int,
    alvo_id: int,
    sucesso: bool,
    latencia_ms: float | None = None,
    codigo_resposta: int | None = None,
    detalhe: str | None = None,
    instante: str | None = None,
    caminho_banco: str | Path | None = None,
) -> dict:
    """Registra uma medição e atualiza o incidente do alvo.

    Retorna um dicionário com o identificador da medição e o evento
    produzido. O evento pode ser:

    - None: não ocorreu mudança de estado;
    - "queda": um incidente foi aberto;
    - "retorno": um incidente foi encerrado.
    """

    validar_ids(sonda_id, alvo_id)

    if not isinstance(sucesso, bool):
        raise ValueError(
            "sucesso deve receber True ou False."
        )

    if latencia_ms is not None and latencia_ms < 0:
        raise ValueError(
            "latencia_ms não pode ser negativa."
        )

    instante = instante or agora_utc()
    evento = None
    incidente_id = None

    with closing(conectar(caminho_banco)) as conexao:
        try:
            # BEGIN IMMEDIATE evita que duas threads alterem o mesmo
            # incidente simultaneamente.
            conexao.execute("BEGIN IMMEDIATE")

            alvo = conexao.execute(
                """
                SELECT id
                FROM alvos
                WHERE id = ?
                  AND sonda_id = ?
                  AND ativo = 1
                """,
                (
                    alvo_id,
                    sonda_id,
                ),
            ).fetchone()

            if alvo is None:
                raise ValueError(
                    "O alvo não existe, está inativo ou não pertence "
                    "à sonda informada."
                )

            medicao_anterior = conexao.execute(
                """
                SELECT sucesso
                FROM medicoes
                WHERE alvo_id = ?
                ORDER BY instante DESC, id DESC
                LIMIT 1
                """,
                (alvo_id,),
            ).fetchone()

            cursor = conexao.execute(
                """
                INSERT INTO medicoes (
                    sonda_id,
                    alvo_id,
                    instante,
                    sucesso,
                    latencia_ms,
                    codigo_resposta,
                    detalhe
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    sonda_id,
                    alvo_id,
                    instante,
                    int(sucesso),
                    latencia_ms,
                    codigo_resposta,
                    detalhe,
                ),
            )

            medicao_id = cursor.lastrowid

            incidente_aberto = conexao.execute(
                """
                SELECT id, inicio
                FROM incidentes
                WHERE alvo_id = ?
                  AND fim IS NULL
                LIMIT 1
                """,
                (alvo_id,),
            ).fetchone()

            if not sucesso and incidente_aberto is None:
                cursor = conexao.execute(
                    """
                    INSERT INTO incidentes (
                        sonda_id,
                        alvo_id,
                        inicio,
                        motivo
                    )
                    VALUES (?, ?, ?, ?)
                    """,
                    (
                        sonda_id,
                        alvo_id,
                        instante,
                        detalhe or "Falha detectada",
                    ),
                )

                incidente_id = cursor.lastrowid
                evento = "queda"

            elif sucesso and incidente_aberto is not None:
                inicio = converter_instante(
                    incidente_aberto["inicio"]
                )

                fim = converter_instante(instante)

                duracao = max(
                    0.0,
                    (fim - inicio).total_seconds(),
                )

                conexao.execute(
                    """
                    UPDATE incidentes
                    SET fim = ?,
                        duracao_segundos = ?
                    WHERE id = ?
                    """,
                    (
                        instante,
                        duracao,
                        incidente_aberto["id"],
                    ),
                )

                incidente_id = incidente_aberto["id"]
                evento = "retorno"

            conexao.commit()

            return {
                "medicao_id": medicao_id,
                "incidente_id": incidente_id,
                "evento": evento,
                "estado_anterior": (
                    None
                    if medicao_anterior is None
                    else bool(medicao_anterior["sucesso"])
                ),
                "sucesso": sucesso,
            }

        except Exception:
            conexao.rollback()
            raise