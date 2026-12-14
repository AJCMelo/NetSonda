"""Testes de serviços de rede executados pela BitDogLab.

Este módulo implementa os três tipos de teste exigidos pelo NetSonda:

- TCP: tenta conectar a um host e uma porta;
- DNS: resolve um nome usando socket.getaddrinfo;
- HTTP: envia uma requisição GET e verifica o código da resposta.

Cada função devolve um dicionário padronizado contendo o resultado,
a latência, uma descrição e, quando aplicável, o código HTTP.
"""

import gc
import socket
import time


TIPOS_SUPORTADOS = (
    "tcp",
    "dns",
    "http",
)


def calcular_latencia(inicio_ms):
    """Calcula o tempo transcorrido desde inicio_ms."""

    fim_ms = time.ticks_ms()

    return time.ticks_diff(
        fim_ms,
        inicio_ms,
    )


def criar_resultado(
    alvo,
    sucesso,
    latencia_ms=None,
    detalhe="",
    codigo_resposta=None,
):
    """Cria um resultado padronizado para qualquer tipo de alvo."""

    return {
        "nome": alvo.get("nome", "Alvo sem nome"),
        "tipo": alvo.get("tipo", "desconhecido"),
        "host": alvo.get("host"),
        "porta": alvo.get("porta"),
        "caminho": alvo.get("caminho"),
        "sucesso": bool(sucesso),
        "latencia_ms": latencia_ms,
        "detalhe": detalhe,
        "codigo_resposta": codigo_resposta,
    }


def obter_endereco(
    host,
    porta,
):
    """Resolve host e porta para um endereço utilizável pelo socket."""

    enderecos = socket.getaddrinfo(
        host,
        porta,
        0,
        socket.SOCK_STREAM,
    )

    if not enderecos:
        raise OSError(
            "Nenhum endereço foi encontrado para o host."
        )

    familia = enderecos[0][0]
    tipo_socket = enderecos[0][1]
    endereco = enderecos[0][-1]

    return (
        familia,
        tipo_socket,
        endereco,
    )


def testar_tcp(
    alvo,
    timeout_segundos=5,
):
    """Tenta estabelecer uma conexão TCP e mede a latência."""

    host = alvo.get("host")
    porta = alvo.get("porta")

    if not host:
        return criar_resultado(
            alvo=alvo,
            sucesso=False,
            detalhe="O alvo TCP não informou o host.",
        )

    if not isinstance(porta, int):
        return criar_resultado(
            alvo=alvo,
            sucesso=False,
            detalhe="O alvo TCP não informou uma porta válida.",
        )

    cliente = None
    inicio_ms = time.ticks_ms()

    try:
        familia, tipo_socket, endereco = obter_endereco(
            host,
            porta,
        )

        cliente = socket.socket(
            familia,
            tipo_socket,
        )

        cliente.settimeout(timeout_segundos)
        cliente.connect(endereco)

        latencia_ms = calcular_latencia(inicio_ms)

        return criar_resultado(
            alvo=alvo,
            sucesso=True,
            latencia_ms=latencia_ms,
            detalhe="Conexão TCP estabelecida.",
        )

    except Exception as erro:
        latencia_ms = calcular_latencia(inicio_ms)

        return criar_resultado(
            alvo=alvo,
            sucesso=False,
            latencia_ms=latencia_ms,
            detalhe="Falha TCP: {}".format(erro),
        )

    finally:
        if cliente is not None:
            try:
                cliente.close()
            except Exception:
                pass

        gc.collect()


def testar_dns(
    alvo,
    timeout_segundos=5,
):
    """Resolve um nome utilizando socket.getaddrinfo."""

    del timeout_segundos

    host = alvo.get("host")

    if not host:
        return criar_resultado(
            alvo=alvo,
            sucesso=False,
            detalhe="O alvo DNS não informou o nome.",
        )

    inicio_ms = time.ticks_ms()

    try:
        enderecos = socket.getaddrinfo(
            host,
            80,
        )

        latencia_ms = calcular_latencia(inicio_ms)

        if not enderecos:
            raise OSError(
                "A resolução não retornou endereços."
            )

        endereco_resolvido = enderecos[0][-1][0]

        return criar_resultado(
            alvo=alvo,
            sucesso=True,
            latencia_ms=latencia_ms,
            detalhe="Nome resolvido para {}.".format(
                endereco_resolvido
            ),
        )

    except Exception as erro:
        latencia_ms = calcular_latencia(inicio_ms)

        return criar_resultado(
            alvo=alvo,
            sucesso=False,
            latencia_ms=latencia_ms,
            detalhe="Falha DNS: {}".format(erro),
        )

    finally:
        gc.collect()


def ler_primeira_linha_http(cliente):
    """Lê somente a primeira linha da resposta HTTP."""

    dados = b""

    while b"\r\n" not in dados:
        parte = cliente.recv(128)

        if not parte:
            break

        dados += parte

        if len(dados) > 1024:
            break

    primeira_linha = dados.split(
        b"\r\n",
        1,
    )[0]

    return primeira_linha.decode(
        "utf-8",
        "replace",
    )


def extrair_codigo_http(linha_status):
    """Extrai o código numérico de uma linha de status HTTP."""

    partes = linha_status.split()

    if len(partes) < 2:
        raise ValueError(
            "Linha de status HTTP inválida."
        )

    return int(partes[1])


def testar_http(
    alvo,
    timeout_segundos=5,
):
    """Envia uma requisição HTTP GET e verifica o código retornado."""

    host = alvo.get("host")
    porta = alvo.get("porta", 80)
    caminho = alvo.get("caminho", "/")

    if not host:
        return criar_resultado(
            alvo=alvo,
            sucesso=False,
            detalhe="O alvo HTTP não informou o host.",
        )

    if not isinstance(porta, int):
        return criar_resultado(
            alvo=alvo,
            sucesso=False,
            detalhe="O alvo HTTP não informou uma porta válida.",
        )

    if not isinstance(caminho, str) or not caminho:
        caminho = "/"

    if not caminho.startswith("/"):
        caminho = "/" + caminho

    cliente = None
    inicio_ms = time.ticks_ms()

    try:
        familia, tipo_socket, endereco = obter_endereco(
            host,
            porta,
        )

        cliente = socket.socket(
            familia,
            tipo_socket,
        )

        cliente.settimeout(timeout_segundos)
        cliente.connect(endereco)

        requisicao = (
            "GET {} HTTP/1.1\r\n"
            "Host: {}:{}\r\n"
            "User-Agent: NetSonda-BitDogLab/1.0\r\n"
            "Accept: application/json,text/plain,*/*\r\n"
            "Connection: close\r\n"
            "\r\n"
        ).format(
            caminho,
            host,
            porta,
        )

        cliente.send(
            requisicao.encode("utf-8")
        )

        linha_status = ler_primeira_linha_http(
            cliente
        )

        codigo_resposta = extrair_codigo_http(
            linha_status
        )

        latencia_ms = calcular_latencia(inicio_ms)

        sucesso = 200 <= codigo_resposta < 400

        if sucesso:
            detalhe = "HTTP {} recebido.".format(
                codigo_resposta
            )
        else:
            detalhe = (
                "HTTP {} indica falha no serviço."
            ).format(
                codigo_resposta
            )

        return criar_resultado(
            alvo=alvo,
            sucesso=sucesso,
            latencia_ms=latencia_ms,
            detalhe=detalhe,
            codigo_resposta=codigo_resposta,
        )

    except Exception as erro:
        latencia_ms = calcular_latencia(inicio_ms)

        return criar_resultado(
            alvo=alvo,
            sucesso=False,
            latencia_ms=latencia_ms,
            detalhe="Falha HTTP: {}".format(erro),
        )

    finally:
        if cliente is not None:
            try:
                cliente.close()
            except Exception:
                pass

        gc.collect()


def executar_teste(
    alvo,
    timeout_segundos=5,
):
    """Seleciona e executa o teste correspondente ao tipo do alvo."""

    if not isinstance(alvo, dict):
        raise ValueError(
            "A configuração do alvo deve ser um dicionário."
        )

    tipo = alvo.get("tipo")

    if isinstance(tipo, str):
        tipo = tipo.strip().lower()

    if tipo not in TIPOS_SUPORTADOS:
        return criar_resultado(
            alvo=alvo,
            sucesso=False,
            detalhe=(
                "Tipo de teste não suportado: {}."
            ).format(tipo),
        )

    if tipo == "tcp":
        return testar_tcp(
            alvo,
            timeout_segundos,
        )

    if tipo == "dns":
        return testar_dns(
            alvo,
            timeout_segundos,
        )

    return testar_http(
        alvo,
        timeout_segundos,
    )


def executar_todos(
    alvos,
    timeout_segundos=5,
):
    """Executa sequencialmente todos os alvos configurados."""

    resultados = []

    for alvo in alvos:
        resultado = executar_teste(
            alvo,
            timeout_segundos,
        )

        resultados.append(resultado)

    return resultados