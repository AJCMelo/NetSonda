"""Detecção de perda e restabelecimento das sondas do NetSonda.

Este módulo verifica se as sondas ativas continuam enviando medições.

Uma falha de comunicação da sonda é diferente de uma falha de alvo:

- falha de alvo: a sonda respondeu que um serviço está indisponível;
- falha da sonda: nenhuma medição nova foi recebida dentro do limite.

Os incidentes são armazenados na tabela incidentes_sondas para evitar
alertas duplicados e preservar o histórico após reinicializações.

O MonitorComunicacaoSondas executa essa verificação periodicamente em
uma thread independente do atendimento das conexões TCP.
"""

from __future__ import annotations

import logging
import threading
from contextlib import closing
from datetime import datetime
from datetime import timedelta
from datetime import timezone
from pathlib import Path
from typing import Any

from servidor.alertas import configuracao_telegram_disponivel
from servidor.alertas import enviar_mensagem_telegram
from servidor.alertas import formatar_duracao
from servidor.alertas import formatar_instante_local
from servidor.banco import conectar


LIMITE_SEM_COMUNICACAO_SEGUNDOS = 90
INTERVALO_VERIFICACAO_SEGUNDOS = 15

logger = logging.getLogger(__name__)


def agora_utc() -> datetime:
    """Retorna o horário atual em UTC."""

    return datetime.now(timezone.utc)


def para_iso_utc(
    instante: datetime,
) -> str:
    """Converte um datetime para ISO 8601 em UTC."""

    if instante.tzinfo is None:
        instante = instante.replace(
            tzinfo=timezone.utc
        )

    return instante.astimezone(
        timezone.utc
    ).isoformat()


def converter_instante(
    instante: str,
) -> datetime:
    """Converte um instante textual do banco para UTC."""

    normalizado = instante.replace(
        "Z",
        "+00:00",
    )

    resultado = datetime.fromisoformat(
        normalizado
    )

    if resultado.tzinfo is None:
        resultado = resultado.replace(
            tzinfo=timezone.utc
        )

    return resultado.astimezone(
        timezone.utc
    )


def validar_inteiro_positivo(
    valor: int,
    nome: str,
) -> None:
    """Valida uma configuração inteira positiva."""

    if (
        not isinstance(valor, int)
        or isinstance(valor, bool)
        or valor <= 0
    ):
        raise ValueError(
            f"{nome} deve ser um inteiro positivo."
        )


def verificar_comunicacao_sondas(
    caminho_banco: str | Path | None = None,
    instante_referencia: datetime | None = None,
    limite_segundos: int = (
        LIMITE_SEM_COMUNICACAO_SEGUNDOS
    ),
) -> list[dict[str, Any]]:
    """Verifica as sondas e abre ou encerra incidentes.

    Retorna somente mudanças de estado. Os eventos possíveis são:

    - perda_comunicacao;
    - comunicacao_restabelecida.

    Se uma sonda permanecer sem comunicação por várias verificações,
    apenas a primeira abrirá incidente. Isso impede alertas repetidos.
    """

    validar_inteiro_positivo(
        limite_segundos,
        "limite_segundos",
    )

    referencia = (
        instante_referencia
        or agora_utc()
    )

    if referencia.tzinfo is None:
        referencia = referencia.replace(
            tzinfo=timezone.utc
        )

    referencia = referencia.astimezone(
        timezone.utc
    )

    eventos = []

    with closing(
        conectar(caminho_banco)
    ) as conexao:
        try:
            conexao.execute(
                "BEGIN IMMEDIATE"
            )

            sondas = conexao.execute(
                """
                SELECT
                    s.id AS sonda_id,
                    s.identificador,
                    MAX(m.instante) AS ultima_medicao
                FROM sondas AS s
                LEFT JOIN medicoes AS m
                    ON m.sonda_id = s.id
                WHERE s.ativa = 1
                GROUP BY
                    s.id,
                    s.identificador
                ORDER BY
                    s.identificador
                """
            ).fetchall()

            for sonda in sondas:
                ultima_medicao_texto = (
                    sonda["ultima_medicao"]
                )

                # Uma sonda cadastrada que nunca enviou medição
                # permanece desconhecida. Ela não gera alerta até
                # transmitir sua primeira medição.
                if ultima_medicao_texto is None:
                    continue

                ultima_medicao = converter_instante(
                    ultima_medicao_texto
                )

                idade_segundos = max(
                    0.0,
                    (
                        referencia
                        - ultima_medicao
                    ).total_seconds(),
                )

                incidente_aberto = conexao.execute(
                    """
                    SELECT
                        id,
                        inicio
                    FROM incidentes_sondas
                    WHERE sonda_id = ?
                      AND fim IS NULL
                    LIMIT 1
                    """,
                    (
                        sonda["sonda_id"],
                    ),
                ).fetchone()

                sem_comunicacao = (
                    idade_segundos
                    > limite_segundos
                )

                if (
                    sem_comunicacao
                    and incidente_aberto is None
                ):
                    # A perda começa quando termina o prazo após
                    # a última medição, e não somente quando o
                    # monitor executa a verificação.
                    inicio = (
                        ultima_medicao
                        + timedelta(
                            seconds=limite_segundos
                        )
                    )

                    motivo = (
                        "A sonda deixou de enviar medições "
                        f"por mais de {limite_segundos} segundos."
                    )

                    cursor = conexao.execute(
                        """
                        INSERT INTO incidentes_sondas (
                            sonda_id,
                            inicio,
                            ultima_medicao,
                            motivo
                        )
                        VALUES (?, ?, ?, ?)
                        """,
                        (
                            sonda["sonda_id"],
                            para_iso_utc(inicio),
                            ultima_medicao_texto,
                            motivo,
                        ),
                    )

                    eventos.append(
                        {
                            "evento": (
                                "perda_comunicacao"
                            ),
                            "incidente_sonda_id": (
                                cursor.lastrowid
                            ),
                            "sonda_id": (
                                sonda["sonda_id"]
                            ),
                            "sonda": (
                                sonda["identificador"]
                            ),
                            "inicio": para_iso_utc(
                                inicio
                            ),
                            "ultima_medicao": (
                                ultima_medicao_texto
                            ),
                            "idade_segundos": round(
                                idade_segundos,
                                2,
                            ),
                            "motivo": motivo,
                        }
                    )

                elif (
                    not sem_comunicacao
                    and incidente_aberto is not None
                ):
                    # A medição mais recente representa o momento
                    # em que a comunicação foi recuperada.
                    fim = ultima_medicao

                    inicio = converter_instante(
                        incidente_aberto["inicio"]
                    )

                    duracao = max(
                        0.0,
                        (
                            fim
                            - inicio
                        ).total_seconds(),
                    )

                    conexao.execute(
                        """
                        UPDATE incidentes_sondas
                        SET fim = ?,
                            duracao_segundos = ?
                        WHERE id = ?
                        """,
                        (
                            para_iso_utc(fim),
                            duracao,
                            incidente_aberto["id"],
                        ),
                    )

                    eventos.append(
                        {
                            "evento": (
                                "comunicacao_restabelecida"
                            ),
                            "incidente_sonda_id": (
                                incidente_aberto["id"]
                            ),
                            "sonda_id": (
                                sonda["sonda_id"]
                            ),
                            "sonda": (
                                sonda["identificador"]
                            ),
                            "inicio": (
                                incidente_aberto["inicio"]
                            ),
                            "fim": para_iso_utc(
                                fim
                            ),
                            "duracao_segundos": round(
                                duracao,
                                2,
                            ),
                        }
                    )

            conexao.commit()

        except Exception:
            conexao.rollback()
            raise

    return eventos


def buscar_dados_incidente_sonda(
    incidente_sonda_id: int,
    caminho_banco: str | Path | None = None,
) -> dict[str, Any]:
    """Busca os dados necessários para montar o alerta."""

    validar_inteiro_positivo(
        incidente_sonda_id,
        "incidente_sonda_id",
    )

    with closing(
        conectar(caminho_banco)
    ) as conexao:
        linha = conexao.execute(
            """
            SELECT
                i.id AS incidente_sonda_id,
                i.inicio,
                i.fim,
                i.duracao_segundos,
                i.ultima_medicao,
                i.motivo,
                s.id AS sonda_id,
                s.identificador AS sonda_identificador,
                s.descricao AS sonda_descricao
            FROM incidentes_sondas AS i
            INNER JOIN sondas AS s
                ON s.id = i.sonda_id
            WHERE i.id = ?
            """,
            (
                incidente_sonda_id,
            ),
        ).fetchone()

    if linha is None:
        raise ValueError(
            "O incidente de comunicação informado não existe."
        )

    return dict(linha)


def montar_mensagem_alerta_comunicacao(
    evento: str,
    dados: dict[str, Any],
) -> str:
    """Monta a mensagem de perda ou restabelecimento da sonda."""

    if evento == "perda_comunicacao":
        linhas = [
            "🟠 SONDA SEM COMUNICAÇÃO",
            "",
            (
                "Sonda: "
                f"{dados['sonda_identificador']}"
            ),
        ]

        if dados.get("sonda_descricao"):
            linhas.append(
                "Descrição: "
                f"{dados['sonda_descricao']}"
            )

        linhas.extend(
            [
                (
                    "Última medição: "
                    f"{formatar_instante_local(dados['ultima_medicao'])}"
                ),
                (
                    "Início da perda: "
                    f"{formatar_instante_local(dados['inicio'])}"
                ),
                (
                    "Motivo: "
                    f"{dados['motivo']}"
                ),
                (
                    "Incidente de sonda: "
                    f"#{dados['incidente_sonda_id']}"
                ),
            ]
        )

        return "\n".join(
            linhas
        )

    if evento == "comunicacao_restabelecida":
        return "\n".join(
            [
                "🟢 COMUNICAÇÃO DA SONDA RESTABELECIDA",
                "",
                (
                    "Sonda: "
                    f"{dados['sonda_identificador']}"
                ),
                (
                    "Início da perda: "
                    f"{formatar_instante_local(dados['inicio'])}"
                ),
                (
                    "Restabelecimento: "
                    f"{formatar_instante_local(dados['fim'])}"
                ),
                (
                    "Duração: "
                    f"{formatar_duracao(dados['duracao_segundos'])}"
                ),
                (
                    "Incidente de sonda: "
                    f"#{dados['incidente_sonda_id']}"
                ),
            ]
        )

    raise ValueError(
        "Evento de comunicação inválido."
    )


def enviar_alerta_comunicacao(
    evento: str,
    incidente_sonda_id: int,
    caminho_banco: str | Path | None = None,
) -> dict[str, Any]:
    """Busca, formata e envia um alerta de comunicação."""

    dados = buscar_dados_incidente_sonda(
        incidente_sonda_id=incidente_sonda_id,
        caminho_banco=caminho_banco,
    )

    mensagem = montar_mensagem_alerta_comunicacao(
        evento=evento,
        dados=dados,
    )

    return enviar_mensagem_telegram(
        mensagem=mensagem,
    )


def agendar_alerta_comunicacao(
    evento: str,
    incidente_sonda_id: int,
    caminho_banco: str | Path | None = None,
) -> bool:
    """Agenda o alerta sem bloquear o monitor."""

    if not configuracao_telegram_disponivel():
        logger.warning(
            "Alerta de comunicação %s do incidente %s "
            "não enviado: Telegram não configurado.",
            evento,
            incidente_sonda_id,
        )

        return False

    def executar_envio() -> None:
        try:
            resultado = enviar_alerta_comunicacao(
                evento=evento,
                incidente_sonda_id=incidente_sonda_id,
                caminho_banco=caminho_banco,
            )

            logger.info(
                "Alerta de comunicação %s do incidente %s: "
                "%s enviado(s), %s falha(s).",
                evento,
                incidente_sonda_id,
                resultado["enviados"],
                resultado["falhas"],
            )

        except Exception:
            logger.exception(
                "Erro ao enviar alerta de comunicação %s "
                "do incidente %s.",
                evento,
                incidente_sonda_id,
            )

    thread = threading.Thread(
        target=executar_envio,
        daemon=True,
        name=(
            "alerta-sonda-"
            f"{evento}-{incidente_sonda_id}"
        ),
    )

    thread.start()
    return True


class MonitorComunicacaoSondas:
    """Executa periodicamente a verificação das sondas."""

    def __init__(
        self,
        caminho_banco: str | Path | None = None,
        limite_segundos: int = (
            LIMITE_SEM_COMUNICACAO_SEGUNDOS
        ),
        intervalo_segundos: int = (
            INTERVALO_VERIFICACAO_SEGUNDOS
        ),
        alertas_ativos: bool = True,
    ) -> None:
        """Configura o monitor sem iniciar a thread."""

        validar_inteiro_positivo(
            limite_segundos,
            "limite_segundos",
        )

        validar_inteiro_positivo(
            intervalo_segundos,
            "intervalo_segundos",
        )

        self.caminho_banco = caminho_banco
        self.limite_segundos = limite_segundos
        self.intervalo_segundos = intervalo_segundos
        self.alertas_ativos = alertas_ativos

        self._encerrando = threading.Event()
        self._thread: threading.Thread | None = None

    def iniciar(self) -> bool:
        """Inicia o monitor em segundo plano."""

        if (
            self._thread is not None
            and self._thread.is_alive()
        ):
            return False

        self._encerrando.clear()

        self._thread = threading.Thread(
            target=self._executar,
            daemon=True,
            name="monitor-comunicacao-sondas",
        )

        self._thread.start()
        return True

    def parar(
        self,
        timeout: float = 5.0,
    ) -> None:
        """Solicita o encerramento e aguarda a thread."""

        self._encerrando.set()

        thread = self._thread

        if (
            thread is not None
            and thread is not threading.current_thread()
        ):
            thread.join(
                timeout=timeout
            )

        self._thread = None

    def esta_ativo(self) -> bool:
        """Informa se a thread do monitor está executando."""

        return bool(
            self._thread is not None
            and self._thread.is_alive()
        )

    def executar_verificacao(self) -> list[dict[str, Any]]:
        """Executa uma verificação imediata.

        Este método também facilita testes automatizados sem precisar
        aguardar o intervalo da thread.
        """

        eventos = verificar_comunicacao_sondas(
            caminho_banco=self.caminho_banco,
            limite_segundos=self.limite_segundos,
        )

        for evento in eventos:
            tipo_evento = evento["evento"]
            incidente_id = evento[
                "incidente_sonda_id"
            ]

            if tipo_evento == "perda_comunicacao":
                logger.warning(
                    "Sonda %s sem comunicação. "
                    "Incidente de sonda #%s.",
                    evento["sonda"],
                    incidente_id,
                )

            else:
                logger.info(
                    "Comunicação da sonda %s restabelecida. "
                    "Incidente de sonda #%s.",
                    evento["sonda"],
                    incidente_id,
                )

            if self.alertas_ativos:
                agendar_alerta_comunicacao(
                    evento=tipo_evento,
                    incidente_sonda_id=incidente_id,
                    caminho_banco=self.caminho_banco,
                )

        return eventos

    def _executar(self) -> None:
        """Laço interno da thread do monitor."""

        logger.info(
            "Monitor de sondas iniciado: "
            "limite=%ss, intervalo=%ss, alertas=%s.",
            self.limite_segundos,
            self.intervalo_segundos,
            (
                "ativos"
                if self.alertas_ativos
                else "desativados"
            ),
        )

        while not self._encerrando.is_set():
            try:
                self.executar_verificacao()
            except Exception:
                logger.exception(
                    "Erro durante a verificação "
                    "da comunicação das sondas."
                )

            self._encerrando.wait(
                self.intervalo_segundos
            )

        logger.info(
            "Monitor de sondas encerrado."
        )