"""Processamento do protocolo TCP em linhas JSON do NetSonda.

Este módulo não abre sockets. Ele apenas:

- decodifica uma linha JSON;
- valida os campos recebidos;
- autentica a sonda;
- cadastra ou atualiza alvos;
- registra medições;
- produz respostas JSON;
- agenda alertas de queda e retorno quando habilitados.

A separação permite testar o protocolo sem iniciar o servidor TCP.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from servidor.alertas import agendar_alerta_evento
from servidor.comandos_sondas import concluir_comando
from servidor.comandos_sondas import obter_proximo_comando
from servidor.incidentes import registrar_resultado
from servidor.sondas import autenticar_sonda
from servidor.sondas import cadastrar_ou_atualizar_alvo


TAMANHO_MAXIMO_LINHA = 16 * 1024

TIPOS_MENSAGEM = {
    "autenticacao",
    "alvo",
    "medicao",
    "buscar_comando",
    "resultado_comando",
}


class ErroProtocolo(Exception):
    """Representa um erro conhecido do protocolo NetSonda."""

    def __init__(
        self,
        codigo: int,
        mensagem: str,
    ) -> None:
        super().__init__(mensagem)
        self.codigo = codigo
        self.mensagem = mensagem

    def para_resposta(self) -> dict[str, Any]:
        """Converte a exceção em uma resposta do protocolo."""

        return {
            "ok": False,
            "codigo": self.codigo,
            "erro": self.mensagem,
        }


def codificar_resposta(
    resposta: dict[str, Any],
) -> bytes:
    """Converte uma resposta em JSON UTF-8 terminado por nova linha."""

    texto = json.dumps(
        resposta,
        ensure_ascii=False,
        separators=(",", ":"),
    )

    return (texto + "\n").encode("utf-8")


def decodificar_linha(
    linha: bytes | str,
) -> dict[str, Any]:
    """Decodifica e valida uma linha JSON recebida pelo socket."""

    if isinstance(linha, bytes):
        if len(linha) > TAMANHO_MAXIMO_LINHA:
            raise ErroProtocolo(
                413,
                "A mensagem ultrapassa o limite de 16 KiB.",
            )

        try:
            texto = linha.decode("utf-8")
        except UnicodeDecodeError as erro:
            raise ErroProtocolo(
                400,
                "A mensagem não utiliza codificação UTF-8 válida.",
            ) from erro

    elif isinstance(linha, str):
        if len(linha.encode("utf-8")) > TAMANHO_MAXIMO_LINHA:
            raise ErroProtocolo(
                413,
                "A mensagem ultrapassa o limite de 16 KiB.",
            )

        texto = linha

    else:
        raise ErroProtocolo(
            400,
            "A mensagem deve ser texto ou bytes.",
        )

    texto = texto.strip()

    if not texto:
        raise ErroProtocolo(
            400,
            "A mensagem está vazia.",
        )

    try:
        mensagem = json.loads(texto)
    except json.JSONDecodeError as erro:
        raise ErroProtocolo(
            400,
            "JSON inválido.",
        ) from erro

    if not isinstance(mensagem, dict):
        raise ErroProtocolo(
            400,
            "A mensagem JSON deve ser um objeto.",
        )

    tipo_mensagem = mensagem.get("tipo_mensagem")

    if not isinstance(tipo_mensagem, str):
        raise ErroProtocolo(
            400,
            "O campo tipo_mensagem é obrigatório.",
        )

    if tipo_mensagem not in TIPOS_MENSAGEM:
        raise ErroProtocolo(
            400,
            "Tipo de mensagem desconhecido.",
        )

    return mensagem


def obter_texto_obrigatorio(
    mensagem: dict[str, Any],
    campo: str,
) -> str:
    """Obtém um campo textual obrigatório."""

    valor = mensagem.get(campo)

    if not isinstance(valor, str) or not valor.strip():
        raise ErroProtocolo(
            400,
            f"O campo {campo} deve ser um texto não vazio.",
        )

    return valor.strip()


def exigir_autenticacao(
    estado: dict[str, Any],
) -> int:
    """Retorna o ID autenticado ou gera erro 401."""

    sonda_id = estado.get("sonda_id")

    if not isinstance(sonda_id, int) or sonda_id <= 0:
        raise ErroProtocolo(
            401,
            "A sonda precisa se autenticar primeiro.",
        )

    return sonda_id


def processar_autenticacao(
    mensagem: dict[str, Any],
    estado: dict[str, Any],
    caminho_banco: str | Path | None,
) -> dict[str, Any]:
    """Processa a primeira mensagem de uma conexão."""

    if estado.get("sonda_id") is not None:
        raise ErroProtocolo(
            409,
            "A conexão já possui uma sonda autenticada.",
        )

    identificador = obter_texto_obrigatorio(
        mensagem,
        "sonda",
    )

    token = obter_texto_obrigatorio(
        mensagem,
        "token",
    )

    sonda_id = autenticar_sonda(
        identificador=identificador,
        token=token,
        caminho_banco=caminho_banco,
    )

    if sonda_id is None:
        raise ErroProtocolo(
            401,
            "Sonda ou token inválido.",
        )

    estado["sonda_id"] = sonda_id
    estado["sonda"] = identificador

    return {
        "ok": True,
        "tipo_mensagem": "autenticacao",
        "sonda_id": sonda_id,
    }


def processar_alvo(
    mensagem: dict[str, Any],
    estado: dict[str, Any],
    caminho_banco: str | Path | None,
) -> dict[str, Any]:
    """Processa o cadastro ou a atualização de um alvo."""

    sonda_id = exigir_autenticacao(estado)

    nome = obter_texto_obrigatorio(
        mensagem,
        "nome",
    )

    tipo = obter_texto_obrigatorio(
        mensagem,
        "tipo",
    )

    host = obter_texto_obrigatorio(
        mensagem,
        "host",
    )

    porta = mensagem.get("porta")
    caminho_http = mensagem.get("caminho_http")

    if porta is not None and (
        not isinstance(porta, int)
        or isinstance(porta, bool)
    ):
        raise ErroProtocolo(
            400,
            "O campo porta deve ser um número inteiro.",
        )

    if caminho_http is not None and not isinstance(
        caminho_http,
        str,
    ):
        raise ErroProtocolo(
            400,
            "O campo caminho_http deve ser um texto.",
        )

    try:
        alvo_id = cadastrar_ou_atualizar_alvo(
            sonda_id=sonda_id,
            nome=nome,
            tipo=tipo,
            host=host,
            porta=porta,
            caminho_http=caminho_http,
            caminho_banco=caminho_banco,
        )
    except ValueError as erro:
        raise ErroProtocolo(
            400,
            str(erro),
        ) from erro

    return {
        "ok": True,
        "tipo_mensagem": "alvo",
        "alvo_id": alvo_id,
        "nome": nome,
    }


def processar_medicao(
    mensagem: dict[str, Any],
    estado: dict[str, Any],
    caminho_banco: str | Path | None,
    enviar_alertas: bool = False,
) -> dict[str, Any]:
    """Processa uma medição enviada pela sonda autenticada.

    Quando enviar_alertas for True, eventos de queda e retorno são
    encaminhados ao módulo de alertas em segundo plano.
    """

    sonda_id = exigir_autenticacao(estado)

    alvo_id = mensagem.get("alvo_id")
    sucesso = mensagem.get("sucesso")
    latencia_ms = mensagem.get("latencia_ms")
    codigo_resposta = mensagem.get("codigo_resposta")
    detalhe = mensagem.get("detalhe")
    instante = mensagem.get("instante")

    if (
        not isinstance(alvo_id, int)
        or isinstance(alvo_id, bool)
        or alvo_id <= 0
    ):
        raise ErroProtocolo(
            400,
            "O campo alvo_id deve ser um inteiro positivo.",
        )

    if not isinstance(sucesso, bool):
        raise ErroProtocolo(
            400,
            "O campo sucesso deve ser true ou false.",
        )

    if latencia_ms is not None and (
        not isinstance(latencia_ms, (int, float))
        or isinstance(latencia_ms, bool)
        or latencia_ms < 0
    ):
        raise ErroProtocolo(
            400,
            "O campo latencia_ms deve ser um número não negativo.",
        )

    if codigo_resposta is not None and (
        not isinstance(codigo_resposta, int)
        or isinstance(codigo_resposta, bool)
    ):
        raise ErroProtocolo(
            400,
            "O campo codigo_resposta deve ser um inteiro.",
        )

    if detalhe is not None and not isinstance(
        detalhe,
        str,
    ):
        raise ErroProtocolo(
            400,
            "O campo detalhe deve ser um texto.",
        )

    if instante is not None and not isinstance(
        instante,
        str,
    ):
        raise ErroProtocolo(
            400,
            "O campo instante deve ser um texto ISO 8601.",
        )

    try:
        resultado = registrar_resultado(
            sonda_id=sonda_id,
            alvo_id=alvo_id,
            sucesso=sucesso,
            latencia_ms=latencia_ms,
            codigo_resposta=codigo_resposta,
            detalhe=detalhe,
            instante=instante,
            caminho_banco=caminho_banco,
        )
    except ValueError as erro:
        raise ErroProtocolo(
            404,
            str(erro),
        ) from erro

    evento = resultado["evento"]
    incidente_id = resultado["incidente_id"]

    # Somente uma mudança de estado gera um alerta:
    #
    # None      -> não houve mudança;
    # queda     -> um incidente foi aberto;
    # retorno   -> um incidente foi encerrado.
    if (
        enviar_alertas
        and evento in {"queda", "retorno"}
        and isinstance(incidente_id, int)
    ):
        agendar_alerta_evento(
            evento=evento,
            incidente_id=incidente_id,
            caminho_banco=caminho_banco,
        )

    return {
        "ok": True,
        "tipo_mensagem": "medicao",
        "medicao_id": resultado["medicao_id"],
        "incidente_id": incidente_id,
        "evento": evento,
    }


def processar_busca_comando(
    estado: dict[str, Any],
    caminho_banco: str | Path | None,
) -> dict[str, Any]:
    """Entrega o próximo comando da fila à sonda autenticada."""

    sonda_id = exigir_autenticacao(estado)
    comando = obter_proximo_comando(
        sonda_id=sonda_id,
        caminho_banco=caminho_banco,
    )

    return {
        "ok": True,
        "tipo_mensagem": "buscar_comando",
        "comando": comando,
    }


def processar_resultado_comando(
    mensagem: dict[str, Any],
    estado: dict[str, Any],
    caminho_banco: str | Path | None,
) -> dict[str, Any]:
    """Confirma a execução de um comando remoto pela sonda."""

    sonda_id = exigir_autenticacao(estado)
    comando_id = mensagem.get("comando_id")
    sucesso = mensagem.get("sucesso")
    resultado = mensagem.get("resultado", "")

    try:
        concluir_comando(
            sonda_id=sonda_id,
            comando_id=comando_id,
            sucesso=sucesso,
            resultado=resultado,
            caminho_banco=caminho_banco,
        )
    except ValueError as erro:
        raise ErroProtocolo(400, str(erro)) from erro

    return {
        "ok": True,
        "tipo_mensagem": "resultado_comando",
        "comando_id": comando_id,
    }


def processar_mensagem(
    mensagem: dict[str, Any],
    estado: dict[str, Any],
    caminho_banco: str | Path | None = None,
    enviar_alertas: bool = False,
) -> dict[str, Any]:
    """Encaminha a mensagem para o processador correspondente."""

    tipo_mensagem = mensagem.get("tipo_mensagem")

    if tipo_mensagem == "autenticacao":
        return processar_autenticacao(
            mensagem,
            estado,
            caminho_banco,
        )

    if tipo_mensagem == "alvo":
        return processar_alvo(
            mensagem,
            estado,
            caminho_banco,
        )

    if tipo_mensagem == "medicao":
        return processar_medicao(
            mensagem,
            estado,
            caminho_banco,
            enviar_alertas=enviar_alertas,
        )

    if tipo_mensagem == "buscar_comando":
        return processar_busca_comando(
            estado,
            caminho_banco,
        )

    if tipo_mensagem == "resultado_comando":
        return processar_resultado_comando(
            mensagem,
            estado,
            caminho_banco,
        )

    raise ErroProtocolo(
        400,
        "Tipo de mensagem desconhecido.",
    )
