"""Envio dos alertas automáticos do NetSonda pelo Telegram.

Este módulo envia mensagens de queda e retorno aos administradores
autorizados.

As credenciais não ficam no código. São lidas das variáveis:

TELEGRAM_BOT_TOKEN
    Token privado fornecido pelo BotFather.

TELEGRAM_CHAT_IDS_AUTORIZADOS
    IDs autorizados, separados por vírgula.

O servidor faz somente conexões HTTPS de saída para a Bot API. Por isso,
não precisa possuir IP público nem receber conexões da internet.
"""

from __future__ import annotations

import logging
import os
import threading
from contextlib import closing
from datetime import datetime
from pathlib import Path
from typing import Any

import requests

from servidor.banco import conectar


URL_TELEGRAM = (
    "https://api.telegram.org/bot{token}/sendMessage"
)

TIMEOUT_TELEGRAM_SEGUNDOS = 10

logger = logging.getLogger(__name__)


def obter_token_telegram() -> str | None:
    """Obtém o token do bot sem registrá-lo nos logs."""

    token = os.environ.get(
        "TELEGRAM_BOT_TOKEN",
        "",
    ).strip()

    return token or None


def obter_chat_ids_autorizados() -> list[str]:
    """Lê e valida os chat_ids autorizados.

    A variável aceita vários IDs separados por vírgula:

    TELEGRAM_CHAT_IDS_AUTORIZADOS=123456789,987654321
    """

    texto = os.environ.get(
        "TELEGRAM_CHAT_IDS_AUTORIZADOS",
        "",
    )

    resultado = []

    for item in texto.split(","):
        chat_id = item.strip()

        if not chat_id:
            continue

        # IDs de grupos do Telegram podem ser negativos.
        if not chat_id.lstrip("-").isdigit():
            logger.warning(
                "Um chat_id configurado foi ignorado "
                "porque não é numérico."
            )
            continue

        if chat_id not in resultado:
            resultado.append(chat_id)

    return resultado


def configuracao_telegram_disponivel() -> bool:
    """Informa se token e destinatários foram configurados."""

    return bool(
        obter_token_telegram()
        and obter_chat_ids_autorizados()
    )


def buscar_dados_incidente(
    incidente_id: int,
    caminho_banco: str | Path | None = None,
) -> dict[str, Any]:
    """Obtém do banco os dados necessários para montar o alerta."""

    if (
        not isinstance(incidente_id, int)
        or isinstance(incidente_id, bool)
        or incidente_id <= 0
    ):
        raise ValueError(
            "incidente_id deve ser um número inteiro positivo."
        )

    with closing(conectar(caminho_banco)) as conexao:
        linha = conexao.execute(
            """
            SELECT
                i.id AS incidente_id,
                i.inicio,
                i.fim,
                i.duracao_segundos,
                i.motivo,
                a.id AS alvo_id,
                a.nome AS alvo_nome,
                a.tipo,
                a.host,
                a.porta,
                s.id AS sonda_id,
                s.identificador AS sonda_identificador
            FROM incidentes AS i
            INNER JOIN alvos AS a
                ON a.id = i.alvo_id
            INNER JOIN sondas AS s
                ON s.id = i.sonda_id
            WHERE i.id = ?
            """,
            (incidente_id,),
        ).fetchone()

    if linha is None:
        raise ValueError(
            "O incidente informado não existe."
        )

    return dict(linha)


def formatar_instante_local(
    instante: str | None,
) -> str:
    """Converte o instante ISO do banco para o horário local."""

    if instante is None:
        return "-"

    normalizado = instante.replace(
        "Z",
        "+00:00",
    )

    data = datetime.fromisoformat(
        normalizado
    )

    # astimezone() sem argumento utiliza o fuso configurado no Windows.
    data_local = data.astimezone()

    return data_local.strftime(
        "%d/%m/%Y %H:%M:%S"
    )


def formatar_duracao(
    segundos: float | None,
) -> str:
    """Transforma segundos em texto legível."""

    if segundos is None:
        return "-"

    segundos_inteiros = max(
        0,
        round(segundos),
    )

    horas, restante = divmod(
        segundos_inteiros,
        3600,
    )

    minutos, segundos_finais = divmod(
        restante,
        60,
    )

    partes = []

    if horas:
        partes.append(f"{horas} h")

    if minutos:
        partes.append(f"{minutos} min")

    partes.append(f"{segundos_finais} s")

    return " ".join(partes)


def montar_mensagem_alerta(
    evento: str,
    dados: dict[str, Any],
) -> str:
    """Monta a mensagem de queda ou retorno."""

    if evento == "queda":
        titulo = "🔴 ALERTA DE QUEDA"

        linhas = [
            titulo,
            "",
            f"Sonda: {dados['sonda_identificador']}",
            f"Alvo: {dados['alvo_nome']}",
            f"Tipo: {dados['tipo'].upper()}",
            f"Host: {dados['host']}",
        ]

        if dados["porta"] is not None:
            linhas.append(
                f"Porta: {dados['porta']}"
            )

        linhas.extend(
            [
                (
                    "Início: "
                    f"{formatar_instante_local(dados['inicio'])}"
                ),
                (
                    "Motivo: "
                    f"{dados['motivo'] or 'Falha detectada'}"
                ),
                (
                    "Incidente: "
                    f"#{dados['incidente_id']}"
                ),
            ]
        )

        return "\n".join(linhas)

    if evento == "retorno":
        titulo = "🟢 SERVIÇO RESTABELECIDO"

        linhas = [
            titulo,
            "",
            f"Sonda: {dados['sonda_identificador']}",
            f"Alvo: {dados['alvo_nome']}",
            f"Tipo: {dados['tipo'].upper()}",
            (
                "Início: "
                f"{formatar_instante_local(dados['inicio'])}"
            ),
            (
                "Retorno: "
                f"{formatar_instante_local(dados['fim'])}"
            ),
            (
                "Duração: "
                f"{formatar_duracao(dados['duracao_segundos'])}"
            ),
            f"Incidente: #{dados['incidente_id']}",
        ]

        return "\n".join(linhas)

    raise ValueError(
        "O evento deve ser 'queda' ou 'retorno'."
    )


def enviar_mensagem_telegram(
    mensagem: str,
    token: str | None = None,
    chat_ids: list[str] | None = None,
) -> dict[str, Any]:
    """Envia uma mensagem para todos os administradores.

    O retorno informa quantos envios tiveram sucesso ou falharam.
    Uma falha no Telegram não desfaz a medição nem o incidente.
    """

    if not isinstance(mensagem, str) or not mensagem.strip():
        raise ValueError(
            "A mensagem não pode estar vazia."
        )

    token = token or obter_token_telegram()

    if chat_ids is None:
        chat_ids = obter_chat_ids_autorizados()

    if not token:
        raise RuntimeError(
            "TELEGRAM_BOT_TOKEN não está configurada."
        )

    if not chat_ids:
        raise RuntimeError(
            "Nenhum chat_id autorizado foi configurado."
        )

    url = URL_TELEGRAM.format(
        token=token
    )

    enviados = 0
    falhas = 0

    for chat_id in chat_ids:
        try:
            resposta = requests.post(
                url,
                json={
                    "chat_id": chat_id,
                    "text": mensagem,
                },
                timeout=TIMEOUT_TELEGRAM_SEGUNDOS,
            )

            resposta.raise_for_status()
            dados_resposta = resposta.json()

            if not dados_resposta.get("ok"):
                raise RuntimeError(
                    "A Bot API recusou a mensagem."
                )

            enviados += 1

        except (
            requests.RequestException,
            RuntimeError,
            ValueError,
        ) as erro:
            falhas += 1

            # O token e a URL completa não são registrados.
            logger.error(
                "Não foi possível enviar alerta ao chat_id %s: %s",
                chat_id,
                erro,
            )

    return {
        "enviados": enviados,
        "falhas": falhas,
        "total": len(chat_ids),
    }


def enviar_alerta_evento(
    evento: str,
    incidente_id: int,
    caminho_banco: str | Path | None = None,
) -> dict[str, Any]:
    """Busca o incidente, monta a mensagem e envia o alerta."""

    dados = buscar_dados_incidente(
        incidente_id=incidente_id,
        caminho_banco=caminho_banco,
    )

    mensagem = montar_mensagem_alerta(
        evento=evento,
        dados=dados,
    )

    return enviar_mensagem_telegram(
        mensagem=mensagem,
    )


def agendar_alerta_evento(
    evento: str,
    incidente_id: int,
    caminho_banco: str | Path | None = None,
) -> bool:
    """Agenda o envio em uma thread de segundo plano.

    O servidor TCP não deve ficar parado aguardando o Telegram. Por isso,
    o envio ocorre em outra thread. A medição pode ser respondida à placa
    imediatamente.

    Retorna False quando o Telegram ainda não está configurado.
    """

    if not configuracao_telegram_disponivel():
        logger.warning(
            "Alerta %s do incidente %s não enviado: "
            "Telegram não configurado.",
            evento,
            incidente_id,
        )

        return False

    def executar_envio() -> None:
        try:
            resultado = enviar_alerta_evento(
                evento=evento,
                incidente_id=incidente_id,
                caminho_banco=caminho_banco,
            )

            logger.info(
                "Alerta %s do incidente %s: "
                "%s enviado(s), %s falha(s).",
                evento,
                incidente_id,
                resultado["enviados"],
                resultado["falhas"],
            )

        except Exception:
            logger.exception(
                "Erro inesperado ao enviar alerta %s "
                "do incidente %s.",
                evento,
                incidente_id,
            )

    thread = threading.Thread(
        target=executar_envio,
        daemon=True,
        name=f"alerta-{evento}-{incidente_id}",
    )

    thread.start()
    return True