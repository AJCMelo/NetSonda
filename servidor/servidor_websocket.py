"""Servidor WebSocket do painel em tempo real do NetSonda.

Responsabilidade deste módulo:

1. Consultar o estado atual dos alvos no banco SQLite.
2. Consultar o histórico recente de incidentes de alvos.
3. Consultar os incidentes de comunicação das sondas.
4. Montar um snapshot JSON do sistema.
5. Enviar periodicamente esse snapshot aos navegadores conectados.

Este servidor não recebe medições da BitDogLab. As medições continuam
sendo recebidas pelo servidor TCP, na porta 5555.

O WebSocket é destinado ao painel web. Enquanto a conexão permanecer
aberta, o servidor pode enviar novas informações automaticamente, sem
que o usuário precise atualizar a página com F5.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
from contextlib import closing
from datetime import datetime
from datetime import timezone
from pathlib import Path
from typing import Any

from websockets.asyncio.server import serve
from websockets.exceptions import ConnectionClosed

from servidor.api import consultar_incidentes
from servidor.api import consultar_status
from servidor.banco import conectar
from servidor.banco import inicializar_banco


HOST_PADRAO = "0.0.0.0"
PORTA_PADRAO = 8765
INTERVALO_PADRAO_SEGUNDOS = 5.0
LIMITE_INCIDENTES_PADRAO = 20
LIMITE_INCIDENTES_SONDAS_PADRAO = 20
LIMITE_MEDICOES_GRAFICO_PADRAO = 30

logger = logging.getLogger("netsonda.websocket")


def agora_utc_iso() -> str:
    """Retorna o instante atual em UTC no formato ISO 8601."""

    return datetime.now(timezone.utc).isoformat()


def validar_inteiro_positivo(
    valor: int,
    nome: str,
) -> int:
    """Valida valores inteiros que precisam ser maiores que zero."""

    if isinstance(valor, bool) or not isinstance(valor, int):
        raise ValueError(
            f"{nome} deve ser um número inteiro."
        )

    if valor <= 0:
        raise ValueError(
            f"{nome} deve ser maior que zero."
        )

    return valor


def validar_numero_positivo(
    valor: int | float,
    nome: str,
) -> float:
    """Valida números que precisam ser maiores que zero."""

    if isinstance(valor, bool) or not isinstance(
        valor,
        (int, float),
    ):
        raise ValueError(
            f"{nome} deve ser um número."
        )

    numero = float(valor)

    if numero <= 0:
        raise ValueError(
            f"{nome} deve ser maior que zero."
        )

    return numero


def consultar_incidentes_sondas(
    limite: int = LIMITE_INCIDENTES_SONDAS_PADRAO,
    caminho_banco: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Consulta os incidentes de perda de comunicação das sondas.

    Esses incidentes são diferentes dos incidentes dos alvos.

    Um incidente de alvo representa, por exemplo, a queda de uma API
    ou de uma porta TCP monitorada.

    Um incidente de sonda representa que a própria sonda deixou de
    enviar medições ao servidor central.
    """

    validar_inteiro_positivo(
        limite,
        "limite",
    )

    with closing(
        conectar(caminho_banco)
    ) as conexao:
        linhas = conexao.execute(
            """
            SELECT
                i.id AS incidente_sonda_id,
                i.sonda_id,
                s.identificador AS sonda,
                s.descricao,
                i.inicio,
                i.fim,
                i.duracao_segundos,
                i.ultima_medicao,
                i.motivo
            FROM incidentes_sondas AS i
            INNER JOIN sondas AS s
                ON s.id = i.sonda_id
            ORDER BY
                i.inicio DESC,
                i.id DESC
            LIMIT ?
            """,
            (limite,),
        ).fetchall()

    return [
        {
            "incidente_sonda_id": linha[
                "incidente_sonda_id"
            ],
            "sonda_id": linha["sonda_id"],
            "sonda": linha["sonda"],
            "descricao": linha["descricao"],
            "inicio": linha["inicio"],
            "fim": linha["fim"],
            "duracao_segundos": linha[
                "duracao_segundos"
            ],
            "ultima_medicao": linha[
                "ultima_medicao"
            ],
            "motivo": linha["motivo"],
            "aberto": linha["fim"] is None,
        }
        for linha in linhas
    ]


def consultar_historico_latencias(
    limite_por_alvo: int = LIMITE_MEDICOES_GRAFICO_PADRAO,
    caminho_banco: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Retorna as medições recentes agrupadas por alvo ativo."""

    validar_inteiro_positivo(
        limite_por_alvo,
        "limite_por_alvo",
    )

    historicos: list[dict[str, Any]] = []

    with closing(
        conectar(caminho_banco)
    ) as conexao:
        alvos = conexao.execute(
            """
            SELECT
                a.id AS alvo_id,
                a.nome AS alvo,
                s.identificador AS sonda
            FROM alvos AS a
            INNER JOIN sondas AS s
                ON s.id = a.sonda_id
            WHERE
                a.ativo = 1
                AND s.ativa = 1
            ORDER BY
                s.identificador,
                a.nome,
                a.id
            """
        ).fetchall()

        for alvo in alvos:
            linhas = conexao.execute(
                """
                SELECT
                    instante,
                    latencia_ms,
                    sucesso
                FROM medicoes
                WHERE
                    alvo_id = ?
                    AND latencia_ms IS NOT NULL
                ORDER BY id DESC
                LIMIT ?
                """,
                (
                    alvo["alvo_id"],
                    limite_por_alvo,
                ),
            ).fetchall()

            pontos = [
                {
                    "instante": linha["instante"],
                    "latencia_ms": linha["latencia_ms"],
                    "sucesso": bool(linha["sucesso"]),
                }
                for linha in reversed(linhas)
            ]

            historicos.append(
                {
                    "alvo_id": alvo["alvo_id"],
                    "sonda": alvo["sonda"],
                    "alvo": alvo["alvo"],
                    "pontos": pontos,
                }
            )

    return historicos


def resumir_estados_alvos(
    alvos: list[dict[str, Any]],
) -> dict[str, int]:
    """Conta quantos alvos existem em cada estado."""

    contadores = {
        "total_alvos": len(alvos),
        "online": 0,
        "offline": 0,
        "sem_comunicacao": 0,
        "desconhecido": 0,
    }

    for alvo in alvos:
        estado = alvo.get(
            "estado",
            "desconhecido",
        )

        if estado not in contadores:
            estado = "desconhecido"

        contadores[estado] += 1

    return contadores


def montar_resumo_sondas(
    alvos: list[dict[str, Any]],
    incidentes_sondas: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Agrupa os alvos por sonda para o painel.

    O estado de comunicação da sonda é determinado prioritariamente
    pela existência de um incidente de comunicação aberto.

    Isso evita confundir duas situações:

    - alvo offline: a sonda está comunicando, mas encontrou um serviço
      indisponível;
    - sonda sem comunicação: o servidor central deixou de receber
      qualquer medição daquela sonda.
    """

    incidentes_abertos_por_sonda = {
        incidente["sonda_id"]: incidente
        for incidente in incidentes_sondas
        if incidente["aberto"]
    }

    sondas: dict[int, dict[str, Any]] = {}

    for alvo in alvos:
        sonda_id = alvo["sonda_id"]

        if sonda_id not in sondas:
            sondas[sonda_id] = {
                "sonda_id": sonda_id,
                "sonda": alvo["sonda"],
                "estado_comunicacao": "online",
                "total_alvos": 0,
                "alvos_online": 0,
                "alvos_offline": 0,
                "alvos_sem_comunicacao": 0,
                "alvos_desconhecidos": 0,
                "ultima_medicao": None,
                "incidente_comunicacao_aberto": None,
            }

        resumo = sondas[sonda_id]
        resumo["total_alvos"] += 1

        estado = alvo["estado"]

        if estado == "online":
            resumo["alvos_online"] += 1
        elif estado == "offline":
            resumo["alvos_offline"] += 1
        elif estado == "sem_comunicacao":
            resumo["alvos_sem_comunicacao"] += 1
        else:
            resumo["alvos_desconhecidos"] += 1

        instante = alvo.get("instante")

        if (
            instante is not None
            and (
                resumo["ultima_medicao"] is None
                or instante > resumo["ultima_medicao"]
            )
        ):
            resumo["ultima_medicao"] = instante

    for sonda_id, resumo in sondas.items():
        incidente_aberto = (
            incidentes_abertos_por_sonda.get(
                sonda_id
            )
        )

        if incidente_aberto is not None:
            resumo["estado_comunicacao"] = (
                "sem_comunicacao"
            )
            resumo[
                "incidente_comunicacao_aberto"
            ] = incidente_aberto[
                "incidente_sonda_id"
            ]

        elif (
            resumo["total_alvos"] > 0
            and resumo["alvos_sem_comunicacao"]
            == resumo["total_alvos"]
        ):
            resumo["estado_comunicacao"] = (
                "sem_comunicacao"
            )

    return sorted(
        sondas.values(),
        key=lambda item: item["sonda"],
    )


def montar_snapshot(
    caminho_banco: str | Path | None = None,
    limite_incidentes: int = LIMITE_INCIDENTES_PADRAO,
    limite_incidentes_sondas: int = (
        LIMITE_INCIDENTES_SONDAS_PADRAO
    ),
    limite_medicoes_grafico: int = (
        LIMITE_MEDICOES_GRAFICO_PADRAO
    ),
) -> dict[str, Any]:
    """Monta a fotografia atual do NetSonda.

    O snapshot é o objeto completo enviado pelo WebSocket ao painel.
    O painel não precisa consultar diretamente o SQLite nem conhecer
    suas tabelas.
    """

    validar_inteiro_positivo(
        limite_incidentes,
        "limite_incidentes",
    )

    validar_inteiro_positivo(
        limite_incidentes_sondas,
        "limite_incidentes_sondas",
    )

    validar_inteiro_positivo(
        limite_medicoes_grafico,
        "limite_medicoes_grafico",
    )

    alvos = consultar_status(
        caminho_banco=caminho_banco
    )

    incidentes = consultar_incidentes(
        limite=limite_incidentes,
        caminho_banco=caminho_banco,
    )

    incidentes_sondas = (
        consultar_incidentes_sondas(
            limite=limite_incidentes_sondas,
            caminho_banco=caminho_banco,
        )
    )

    historico_latencias = consultar_historico_latencias(
        limite_por_alvo=limite_medicoes_grafico,
        caminho_banco=caminho_banco,
    )

    resumo = resumir_estados_alvos(
        alvos
    )

    resumo["incidentes_abertos"] = sum(
        1
        for incidente in incidentes
        if incidente["aberto"]
    )

    resumo["sondas_sem_comunicacao"] = sum(
        1
        for incidente in incidentes_sondas
        if incidente["aberto"]
    )

    sondas = montar_resumo_sondas(
        alvos=alvos,
        incidentes_sondas=incidentes_sondas,
    )

    resumo["total_sondas"] = len(sondas)

    return {
        "tipo_mensagem": "snapshot",
        "gerado_em": agora_utc_iso(),
        "resumo": resumo,
        "sondas": sondas,
        "alvos": alvos,
        "incidentes": incidentes,
        "incidentes_sondas": incidentes_sondas,
        "historico_latencias": historico_latencias,
    }


def serializar_snapshot(
    snapshot: dict[str, Any],
) -> str:
    """Converte o snapshot para uma mensagem JSON UTF-8."""

    return json.dumps(
        snapshot,
        ensure_ascii=False,
        separators=(",", ":"),
    )


class ServidorWebSocket:
    """Mantém o serviço WebSocket do painel NetSonda."""

    def __init__(
        self,
        host: str = HOST_PADRAO,
        porta: int = PORTA_PADRAO,
        intervalo_segundos: int | float = (
            INTERVALO_PADRAO_SEGUNDOS
        ),
        caminho_banco: str | Path | None = None,
        limite_incidentes: int = (
            LIMITE_INCIDENTES_PADRAO
        ),
        limite_incidentes_sondas: int = (
            LIMITE_INCIDENTES_SONDAS_PADRAO
        ),
        limite_medicoes_grafico: int = (
            LIMITE_MEDICOES_GRAFICO_PADRAO
        ),
    ) -> None:
        """Configura o servidor sem iniciá-lo."""

        host = str(host).strip()

        if not host:
            raise ValueError(
                "host não pode ser vazio."
            )

        validar_inteiro_positivo(
            porta,
            "porta",
        )

        if porta > 65535:
            raise ValueError(
                "porta deve ser menor ou igual a 65535."
            )

        self.host = host
        self.porta = porta
        self.intervalo_segundos = (
            validar_numero_positivo(
                intervalo_segundos,
                "intervalo_segundos",
            )
        )

        self.caminho_banco = caminho_banco

        self.limite_incidentes = (
            validar_inteiro_positivo(
                limite_incidentes,
                "limite_incidentes",
            )
        )

        self.limite_incidentes_sondas = (
            validar_inteiro_positivo(
                limite_incidentes_sondas,
                "limite_incidentes_sondas",
            )
        )

        self.limite_medicoes_grafico = (
            validar_inteiro_positivo(
                limite_medicoes_grafico,
                "limite_medicoes_grafico",
            )
        )

    def criar_snapshot(self) -> dict[str, Any]:
        """Monta o snapshot usando a configuração do servidor."""

        return montar_snapshot(
            caminho_banco=self.caminho_banco,
            limite_incidentes=self.limite_incidentes,
            limite_incidentes_sondas=(
                self.limite_incidentes_sondas
            ),
            limite_medicoes_grafico=(
                self.limite_medicoes_grafico
            ),
        )

    async def atender_cliente(
        self,
        conexao,
    ) -> None:
        """Envia snapshots enquanto o navegador estiver conectado."""

        endereco = getattr(
            conexao,
            "remote_address",
            None,
        )

        logger.info(
            "Painel WebSocket conectado: %s",
            endereco,
        )

        try:
            while True:
                snapshot = await asyncio.to_thread(
                    self.criar_snapshot
                )

                mensagem = serializar_snapshot(
                    snapshot
                )

                await conexao.send(
                    mensagem
                )

                await asyncio.sleep(
                    self.intervalo_segundos
                )

        except ConnectionClosed:
            logger.info(
                "Painel WebSocket desconectado: %s",
                endereco,
            )

        except asyncio.CancelledError:
            logger.info(
                "Atendimento WebSocket cancelado: %s",
                endereco,
            )
            raise

        except Exception:
            logger.exception(
                "Erro ao atender o painel WebSocket: %s",
                endereco,
            )

    async def executar(self) -> None:
        """Inicia o servidor e permanece aguardando conexões."""

        inicializar_banco(
            self.caminho_banco
        )

        logger.info(
            "Servidor WebSocket escutando em "
            "ws://%s:%s | atualização: %.1fs",
            self.host,
            self.porta,
            self.intervalo_segundos,
        )

        async with serve(
            self.atender_cliente,
            self.host,
            self.porta,
            ping_interval=20,
            ping_timeout=20,
        ):
            await asyncio.Future()


def configurar_logging() -> None:
    """Configura o formato das mensagens exibidas no terminal."""

    logging.basicConfig(
        level=logging.INFO,
        format=(
            "%(asctime)s | %(levelname)s | "
            "%(name)s | %(message)s"
        ),
    )


def criar_parser_argumentos() -> argparse.ArgumentParser:
    """Cria os argumentos opcionais da linha de comando."""

    parser = argparse.ArgumentParser(
        description=(
            "Servidor WebSocket do painel NetSonda."
        )
    )

    parser.add_argument(
        "--host",
        default=HOST_PADRAO,
        help=(
            "Endereço de escuta. "
            f"Padrão: {HOST_PADRAO}."
        ),
    )

    parser.add_argument(
        "--porta",
        type=int,
        default=PORTA_PADRAO,
        help=(
            "Porta do WebSocket. "
            f"Padrão: {PORTA_PADRAO}."
        ),
    )

    parser.add_argument(
        "--intervalo",
        type=float,
        default=INTERVALO_PADRAO_SEGUNDOS,
        help=(
            "Intervalo entre atualizações em segundos. "
            f"Padrão: {INTERVALO_PADRAO_SEGUNDOS}."
        ),
    )

    parser.add_argument(
        "--banco",
        default=None,
        help=(
            "Caminho opcional para o banco SQLite. "
            "Quando omitido, usa dados/netsonda.db."
        ),
    )

    return parser


def main() -> None:
    """Ponto de entrada executado por python -m."""

    configurar_logging()

    parser = criar_parser_argumentos()
    argumentos = parser.parse_args()

    caminho_banco = (
        Path(argumentos.banco)
        if argumentos.banco
        else None
    )

    servidor = ServidorWebSocket(
        host=argumentos.host,
        porta=argumentos.porta,
        intervalo_segundos=argumentos.intervalo,
        caminho_banco=caminho_banco,
    )

    try:
        asyncio.run(
            servidor.executar()
        )

    except KeyboardInterrupt:
        logger.info(
            "Servidor WebSocket encerrado pelo usuário."
        )


if __name__ == "__main__":
    main()
