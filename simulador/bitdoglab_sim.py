"""Simulador da sonda BitDogLab do NetSonda.

O programa representa uma placa durante o desenvolvimento. Ele:

1. abre uma conexão TCP com o servidor central;
2. autentica a sonda usando identificador e token;
3. cadastra ou atualiza seus alvos;
4. executa testes TCP, DNS e HTTP;
5. envia cada resultado como uma linha JSON;
6. repete os testes no intervalo configurado;
7. reconecta automaticamente se a conexão cair.

Este simulador não utiliza WebSocket. A comunicação entre a sonda
e o servidor central utiliza socket TCP comum.
"""

from __future__ import annotations

import http.client
import json
import socket
import time
from datetime import datetime
from datetime import timezone
from typing import Any

from simulador import config


def agora_utc() -> str:
    """Retorna o horário atual em UTC no formato ISO 8601."""

    return datetime.now(timezone.utc).isoformat()


def validar_configuracao() -> None:
    """Verifica os campos obrigatórios da configuração."""

    if not isinstance(config.SERVIDOR_HOST, str):
        raise ValueError(
            "SERVIDOR_HOST deve ser um texto."
        )

    if not isinstance(config.SERVIDOR_PORTA, int):
        raise ValueError(
            "SERVIDOR_PORTA deve ser um número inteiro."
        )

    if not isinstance(config.SONDA_IDENTIFICADOR, str):
        raise ValueError(
            "SONDA_IDENTIFICADOR deve ser um texto."
        )

    if not isinstance(config.SONDA_TOKEN, str):
        raise ValueError(
            "SONDA_TOKEN deve ser um texto."
        )

    token = config.SONDA_TOKEN.strip()

    if not token:
        raise ValueError(
            "SONDA_TOKEN não pode estar vazio."
        )

    if token == "substitua_pelo_token_privado_da_sonda":
        raise ValueError(
            "Substitua o token fictício no arquivo "
            "simulador/config.py."
        )

    if not isinstance(config.ALVOS, list):
        raise ValueError(
            "ALVOS deve ser uma lista."
        )

    if len(config.ALVOS) < 4:
        raise ValueError(
            "A configuração precisa possuir pelo menos quatro alvos."
        )

    tipos = {
        alvo.get("tipo")
        for alvo in config.ALVOS
        if isinstance(alvo, dict)
    }

    if len(tipos) < 2:
        raise ValueError(
            "A configuração precisa possuir pelo menos "
            "dois tipos diferentes de alvo."
        )


def enviar_json(
    conexao: socket.socket,
    mensagem: dict[str, Any],
) -> None:
    """Envia um objeto JSON terminado por nova linha."""

    texto = json.dumps(
        mensagem,
        ensure_ascii=False,
        separators=(",", ":"),
    )

    conexao.sendall(
        (texto + "\n").encode("utf-8")
    )


def receber_json(
    leitor: Any,
) -> dict[str, Any]:
    """Recebe uma linha JSON enviada pelo servidor."""

    linha = leitor.readline()

    if not linha:
        raise ConnectionError(
            "O servidor encerrou a conexão."
        )

    try:
        resposta = json.loads(
            linha.decode("utf-8")
        )
    except (UnicodeDecodeError, json.JSONDecodeError) as erro:
        raise ConnectionError(
            "O servidor enviou uma resposta inválida."
        ) from erro

    if not isinstance(resposta, dict):
        raise ConnectionError(
            "A resposta do servidor não é um objeto JSON."
        )

    return resposta


def trocar_mensagem(
    conexao: socket.socket,
    leitor: Any,
    mensagem: dict[str, Any],
) -> dict[str, Any]:
    """Envia uma mensagem e aguarda a resposta correspondente."""

    enviar_json(
        conexao,
        mensagem,
    )

    resposta = receber_json(leitor)

    if not resposta.get("ok"):
        codigo = resposta.get("codigo", "?")
        erro = resposta.get(
            "erro",
            "Erro desconhecido.",
        )

        raise RuntimeError(
            f"Servidor recusou a mensagem: "
            f"código {codigo} - {erro}"
        )

    return resposta


def autenticar(
    conexao: socket.socket,
    leitor: Any,
) -> int:
    """Autentica a LAB1 na conexão TCP."""

    resposta = trocar_mensagem(
        conexao,
        leitor,
        {
            "tipo_mensagem": "autenticacao",
            "sonda": config.SONDA_IDENTIFICADOR,
            "token": config.SONDA_TOKEN,
        },
    )

    sonda_id = resposta["sonda_id"]

    print(
        f"Sonda {config.SONDA_IDENTIFICADOR} "
        f"autenticada. ID interno: {sonda_id}"
    )

    return sonda_id


def cadastrar_alvos(
    conexao: socket.socket,
    leitor: Any,
) -> list[dict[str, Any]]:
    """Cadastra os alvos e guarda os IDs retornados."""

    alvos_cadastrados: list[dict[str, Any]] = []

    for alvo_configurado in config.ALVOS:
        mensagem = {
            "tipo_mensagem": "alvo",
            "nome": alvo_configurado["nome"],
            "tipo": alvo_configurado["tipo"],
            "host": alvo_configurado["host"],
        }

        if "porta" in alvo_configurado:
            mensagem["porta"] = alvo_configurado["porta"]

        if "caminho_http" in alvo_configurado:
            mensagem["caminho_http"] = (
                alvo_configurado["caminho_http"]
            )

        resposta = trocar_mensagem(
            conexao,
            leitor,
            mensagem,
        )

        alvo = dict(alvo_configurado)
        alvo["alvo_id"] = resposta["alvo_id"]

        alvos_cadastrados.append(alvo)

        print(
            f"Alvo cadastrado: {alvo['nome']} "
            f"(ID {alvo['alvo_id']})"
        )

    return alvos_cadastrados


def testar_tcp(
    alvo: dict[str, Any],
) -> dict[str, Any]:
    """Tenta abrir uma conexão TCP e mede sua latência."""

    inicio = time.perf_counter()

    try:
        with socket.create_connection(
            (
                alvo["host"],
                alvo["porta"],
            ),
            timeout=config.TIMEOUT_TESTE_SEGUNDOS,
        ):
            pass

        latencia = (
            time.perf_counter() - inicio
        ) * 1000

        return {
            "sucesso": True,
            "latencia_ms": round(latencia, 2),
            "codigo_resposta": None,
            "detalhe": "Conexão TCP estabelecida.",
        }

    except OSError as erro:
        return {
            "sucesso": False,
            "latencia_ms": None,
            "codigo_resposta": None,
            "detalhe": f"Falha TCP: {erro}",
        }


def testar_dns(
    alvo: dict[str, Any],
) -> dict[str, Any]:
    """Resolve um nome por meio de socket.getaddrinfo()."""

    inicio = time.perf_counter()

    try:
        enderecos = socket.getaddrinfo(
            alvo["host"],
            None,
        )

        latencia = (
            time.perf_counter() - inicio
        ) * 1000

        if not enderecos:
            raise OSError(
                "Nenhum endereço foi retornado."
            )

        endereco_ip = enderecos[0][4][0]

        return {
            "sucesso": True,
            "latencia_ms": round(latencia, 2),
            "codigo_resposta": None,
            "detalhe": (
                f"Nome resolvido para {endereco_ip}."
            ),
        }

    except OSError as erro:
        return {
            "sucesso": False,
            "latencia_ms": None,
            "codigo_resposta": None,
            "detalhe": f"Falha DNS: {erro}",
        }


def testar_http(
    alvo: dict[str, Any],
) -> dict[str, Any]:
    """Faz uma requisição HTTP GET e confere o código recebido."""

    porta = alvo.get("porta", 80)
    caminho = alvo.get("caminho_http", "/")

    inicio = time.perf_counter()
    conexao_http = None

    try:
        conexao_http = http.client.HTTPConnection(
            host=alvo["host"],
            port=porta,
            timeout=config.TIMEOUT_TESTE_SEGUNDOS,
        )

        conexao_http.request(
            "GET",
            caminho,
            headers={
                "User-Agent": "NetSonda-Simulador/1.0",
                "Connection": "close",
            },
        )

        resposta = conexao_http.getresponse()

        # Lê o corpo para concluir corretamente a resposta HTTP.
        resposta.read()

        latencia = (
            time.perf_counter() - inicio
        ) * 1000

        sucesso = 200 <= resposta.status < 400

        return {
            "sucesso": sucesso,
            "latencia_ms": round(latencia, 2),
            "codigo_resposta": resposta.status,
            "detalhe": (
                f"HTTP {resposta.status} "
                f"{resposta.reason}"
            ),
        }

    except (OSError, http.client.HTTPException) as erro:
        return {
            "sucesso": False,
            "latencia_ms": None,
            "codigo_resposta": None,
            "detalhe": f"Falha HTTP: {erro}",
        }

    finally:
        if conexao_http is not None:
            conexao_http.close()


def executar_teste(
    alvo: dict[str, Any],
) -> dict[str, Any]:
    """Executa o teste correspondente ao tipo do alvo."""

    tipo = alvo["tipo"]

    if tipo == "tcp":
        return testar_tcp(alvo)

    if tipo == "dns":
        return testar_dns(alvo)

    if tipo == "http":
        return testar_http(alvo)

    return {
        "sucesso": False,
        "latencia_ms": None,
        "codigo_resposta": None,
        "detalhe": f"Tipo de alvo desconhecido: {tipo}",
    }


def enviar_medicao(
    conexao: socket.socket,
    leitor: Any,
    alvo: dict[str, Any],
    resultado: dict[str, Any],
) -> dict[str, Any]:
    """Envia uma medição ao servidor central."""

    mensagem = {
        "tipo_mensagem": "medicao",
        "alvo_id": alvo["alvo_id"],
        "sucesso": resultado["sucesso"],
        "latencia_ms": resultado["latencia_ms"],
        "codigo_resposta": resultado["codigo_resposta"],
        "detalhe": resultado["detalhe"],
        "instante": agora_utc(),
    }

    return trocar_mensagem(
        conexao,
        leitor,
        mensagem,
    )


def mostrar_resultado(
    alvo: dict[str, Any],
    resultado: dict[str, Any],
    resposta: dict[str, Any],
) -> None:
    """Mostra no terminal o resultado enviado."""

    estado = (
        "OK"
        if resultado["sucesso"]
        else "FALHA"
    )

    latencia = resultado["latencia_ms"]

    if latencia is None:
        latencia_texto = "-"
    else:
        latencia_texto = f"{latencia:.2f} ms"

    print(
        f"[{estado}] {alvo['nome']} | "
        f"latência: {latencia_texto} | "
        f"{resultado['detalhe']}"
    )

    evento = resposta.get("evento")

    if evento == "queda":
        print(
            "  Evento registrado pelo servidor: QUEDA."
        )

    elif evento == "retorno":
        print(
            "  Evento registrado pelo servidor: RETORNO."
        )


def executar_ciclo(
    conexao: socket.socket,
    leitor: Any,
    alvos: list[dict[str, Any]],
) -> None:
    """Executa e envia um ciclo completo de testes."""

    print()
    print(
        "Iniciando ciclo:",
        datetime.now().strftime("%d/%m/%Y %H:%M:%S"),
    )

    for alvo in alvos:
        resultado = executar_teste(alvo)

        resposta = enviar_medicao(
            conexao,
            leitor,
            alvo,
            resultado,
        )

        mostrar_resultado(
            alvo,
            resultado,
            resposta,
        )


def executar_sessao() -> None:
    """Abre uma conexão e permanece nela enquanto estiver ativa."""

    print(
        f"Conectando ao servidor "
        f"{config.SERVIDOR_HOST}:"
        f"{config.SERVIDOR_PORTA}..."
    )

    with socket.create_connection(
        (
            config.SERVIDOR_HOST,
            config.SERVIDOR_PORTA,
        ),
        timeout=10,
    ) as conexao:
        # Depois de conectada, a sonda pode esperar continuamente
        # pelas respostas do servidor.
        conexao.settimeout(None)

        with conexao.makefile("rb") as leitor:
            autenticar(
                conexao,
                leitor,
            )

            alvos = cadastrar_alvos(
                conexao,
                leitor,
            )

            while True:
                executar_ciclo(
                    conexao,
                    leitor,
                    alvos,
                )

                print(
                    f"Aguardando "
                    f"{config.INTERVALO_SEGUNDOS} segundos..."
                )

                time.sleep(
                    config.INTERVALO_SEGUNDOS
                )


def main() -> None:
    """Executa o simulador e reconecta após falhas."""

    validar_configuracao()

    print("=" * 60)
    print("Simulador BitDogLab - NetSonda")
    print("=" * 60)
    print(
        f"Sonda: {config.SONDA_IDENTIFICADOR}"
    )
    print(
        f"Intervalo: "
        f"{config.INTERVALO_SEGUNDOS} segundos"
    )
    print(
        "Pressione Ctrl+C para encerrar."
    )

    while True:
        try:
            executar_sessao()

        except KeyboardInterrupt:
            print()
            print("Simulador encerrado pelo usuário.")
            break

        except (
            ConnectionError,
            OSError,
            RuntimeError,
        ) as erro:
            print()
            print(
                f"Conexão indisponível: {erro}"
            )
            print(
                f"Nova tentativa em "
                f"{config.TEMPO_RECONEXAO_SEGUNDOS} segundos..."
            )

            time.sleep(
                config.TEMPO_RECONEXAO_SEGUNDOS
            )


if __name__ == "__main__":
    main()