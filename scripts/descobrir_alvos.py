"""Descoberta de serviços TCP em uma rede local para o NetSonda.

O script testa uma faixa IPv4 privada, identifica portas TCP acessíveis,
compara os resultados com os alvos retornados pela API REST e sugere somente
serviços ainda não cadastrados.

Ele não altera o banco nem envia comandos à placa automaticamente.
"""

from __future__ import annotations

import argparse
import ipaddress
import socket
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import as_completed
from typing import Any

import requests


PORTAS_PADRAO = (
    22,
    53,
    80,
    443,
    5000,
    5555,
    8000,
    8765,
)
LIMITE_ENDERECOS = 1024
TIMEOUT_PADRAO = 0.4
TRABALHADORES_PADRAO = 64
API_URL_PADRAO = "http://127.0.0.1:5000"
TIMEOUT_API_PADRAO = 10

SERVICOS_CONHECIDOS = {
    22: "ssh",
    53: "dns-tcp",
    80: "http",
    443: "https",
    5000: "api",
    5555: "netsonda-tcp",
    8000: "painel-http",
    8765: "websocket",
}


def validar_rede(rede: str) -> ipaddress.IPv4Network:
    """Valida uma faixa IPv4 privada com tamanho seguro."""

    try:
        resultado = ipaddress.ip_network(
            str(rede).strip(),
            strict=False,
        )
    except ValueError as erro:
        raise ValueError(
            "A rede deve usar o formato IPv4/CIDR, "
            "por exemplo 192.168.0.0/24."
        ) from erro

    if not isinstance(resultado, ipaddress.IPv4Network):
        raise ValueError("Somente redes IPv4 são aceitas.")

    if not resultado.is_private:
        raise ValueError(
            "Por segurança, a descoberta aceita somente redes privadas."
        )

    if resultado.num_addresses > LIMITE_ENDERECOS:
        raise ValueError(
            "A rede pode conter no máximo "
            f"{LIMITE_ENDERECOS} endereços."
        )

    return resultado


def validar_portas(texto: str) -> tuple[int, ...]:
    """Converte uma lista separada por vírgulas em portas únicas."""

    if not str(texto).strip():
        raise ValueError("Informe pelo menos uma porta.")

    portas = []

    for parte in str(texto).split(","):
        try:
            porta = int(parte.strip())
        except ValueError as erro:
            raise ValueError(
                f"Porta inválida: {parte.strip() or '(vazia)'}."
            ) from erro

        if porta < 1 or porta > 65535:
            raise ValueError(
                f"A porta {porta} deve estar entre 1 e 65535."
            )

        if porta not in portas:
            portas.append(porta)

    return tuple(portas)


def testar_porta(
    host: str,
    porta: int,
    timeout: float,
) -> dict[str, Any] | None:
    """Tenta abrir uma conexão TCP e mede sua latência."""

    inicio = time.perf_counter()

    try:
        conexao = socket.create_connection(
            (host, porta),
            timeout=timeout,
        )
    except (OSError, TimeoutError):
        return None

    try:
        latencia_ms = (
            time.perf_counter() - inicio
        ) * 1000
    finally:
        conexao.close()

    return {
        "host": host,
        "porta": porta,
        "servico": SERVICOS_CONHECIDOS.get(
            porta,
            "tcp",
        ),
        "latencia_ms": round(latencia_ms, 2),
    }


def varrer_rede(
    rede: ipaddress.IPv4Network,
    portas: tuple[int, ...],
    timeout: float = TIMEOUT_PADRAO,
    trabalhadores: int = TRABALHADORES_PADRAO,
) -> list[dict[str, Any]]:
    """Testa todas as combinações de hosts e portas concorrentemente."""

    if timeout <= 0:
        raise ValueError("O timeout deve ser maior que zero.")

    if trabalhadores < 1 or trabalhadores > 256:
        raise ValueError(
            "A quantidade de trabalhadores deve estar entre 1 e 256."
        )

    encontrados = []

    with ThreadPoolExecutor(
        max_workers=trabalhadores
    ) as executor:
        tarefas = {
            executor.submit(
                testar_porta,
                str(host),
                porta,
                timeout,
            ): (str(host), porta)
            for host in rede.hosts()
            for porta in portas
        }

        for tarefa in as_completed(tarefas):
            resultado = tarefa.result()

            if resultado is not None:
                encontrados.append(resultado)

    encontrados.sort(
        key=lambda item: (
            ipaddress.ip_address(item["host"]),
            item["porta"],
        )
    )
    return encontrados


def consultar_alvos_cadastrados(
    api_url: str,
    timeout: float = TIMEOUT_API_PADRAO,
) -> set[tuple[str, int]]:
    """Obtém pela API REST os pares host/porta já monitorados."""

    if not isinstance(api_url, str) or not api_url.strip():
        raise ValueError("O endereço da API não pode estar vazio.")

    resposta = requests.get(
        f"{api_url.rstrip('/')}/api/status",
        timeout=timeout,
    )
    resposta.raise_for_status()
    dados = resposta.json()

    if not isinstance(dados, dict):
        raise ValueError("A API retornou um JSON inválido.")

    alvos = dados.get("alvos")

    if not isinstance(alvos, list):
        raise ValueError(
            "A resposta da API não contém a lista de alvos."
        )

    cadastrados = set()

    for alvo in alvos:
        if not isinstance(alvo, dict):
            raise ValueError(
                "A API retornou um alvo em formato inválido."
            )

        host = alvo.get("host")
        porta = alvo.get("porta")

        if host and porta is not None:
            cadastrados.add(
                (str(host).lower(), int(porta))
            )

    return cadastrados


def criar_nome_sugerido(
    servico: str,
    host: str,
    porta: int,
) -> str:
    """Cria um nome sem espaços, adequado ao comando do bot."""

    host_nome = host.replace(".", "-")
    return f"{servico}-{host_nome}-{porta}"


def sugerir_novos_alvos(
    encontrados: list[dict[str, Any]],
    cadastrados: set[tuple[str, int]],
    sonda: str,
) -> list[dict[str, Any]]:
    """Remove duplicidades e monta comandos apenas para novos serviços."""

    sugestoes = []

    for encontrado in encontrados:
        chave = (
            str(encontrado["host"]).lower(),
            int(encontrado["porta"]),
        )

        if chave in cadastrados:
            continue

        nome = criar_nome_sugerido(
            encontrado["servico"],
            encontrado["host"],
            encontrado["porta"],
        )

        sugestoes.append(
            {
                **encontrado,
                "nome_sugerido": nome,
                "comando_bot": (
                    f"/alvo add {nome} "
                    f"{encontrado['host']}:{encontrado['porta']} "
                    f"{sonda}"
                ),
            }
        )

    return sugestoes


def descobrir(
    rede_texto: str,
    portas_texto: str,
    sonda: str,
    api_url: str = API_URL_PADRAO,
    timeout: float = TIMEOUT_PADRAO,
    trabalhadores: int = TRABALHADORES_PADRAO,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Executa a descoberta e devolve encontrados e sugestões novas."""

    rede = validar_rede(rede_texto)
    portas = validar_portas(portas_texto)
    encontrados = varrer_rede(
        rede,
        portas,
        timeout=timeout,
        trabalhadores=trabalhadores,
    )
    cadastrados = consultar_alvos_cadastrados(
        api_url
    )
    sugestoes = sugerir_novos_alvos(
        encontrados,
        cadastrados,
        sonda,
    )
    return encontrados, sugestoes


def criar_parser() -> argparse.ArgumentParser:
    """Cria os argumentos da linha de comando."""

    parser = argparse.ArgumentParser(
        description=(
            "Descobre serviços TCP em uma rede privada e sugere "
            "novos alvos para o NetSonda."
        )
    )
    parser.add_argument(
        "--rede",
        required=True,
        help="Rede IPv4 privada em CIDR, como 192.168.0.0/24.",
    )
    parser.add_argument(
        "--portas",
        default=",".join(str(porta) for porta in PORTAS_PADRAO),
        help="Portas TCP separadas por vírgula.",
    )
    parser.add_argument(
        "--sonda",
        default="BITDOG-01",
        help="Identificador usado nos comandos sugeridos.",
    )
    parser.add_argument(
        "--api-url",
        default=API_URL_PADRAO,
        help="Endereço da API REST usada para consultar alvos existentes.",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=TIMEOUT_PADRAO,
        help="Timeout de cada tentativa TCP em segundos.",
    )
    parser.add_argument(
        "--trabalhadores",
        type=int,
        default=TRABALHADORES_PADRAO,
        help="Quantidade de tentativas concorrentes, de 1 a 256.",
    )
    return parser


def main() -> int:
    """Executa a descoberta pela linha de comando."""

    parser = criar_parser()
    argumentos = parser.parse_args()

    try:
        encontrados, sugestoes = descobrir(
            rede_texto=argumentos.rede,
            portas_texto=argumentos.portas,
            sonda=argumentos.sonda,
            api_url=argumentos.api_url,
            timeout=argumentos.timeout,
            trabalhadores=argumentos.trabalhadores,
        )
    except ValueError as erro:
        parser.error(str(erro))

    print()
    print("DESCOBERTA DE SERVIÇOS DO NETSONDA")
    print(f"Serviços TCP encontrados: {len(encontrados)}")
    print(f"Novos alvos sugeridos: {len(sugestoes)}")

    if not encontrados:
        print("Nenhuma das portas informadas respondeu na rede.")
        return 0

    print()
    print("SERVIÇOS ENCONTRADOS")

    for item in encontrados:
        print(
            f"- {item['host']}:{item['porta']} | "
            f"{item['servico']} | {item['latencia_ms']:.2f} ms"
        )

    if not sugestoes:
        print()
        print("Todos os serviços encontrados já estão cadastrados.")
        return 0

    print()
    print("SUGESTÕES — revise antes de enviar ao bot")

    for item in sugestoes:
        print(f"- {item['comando_bot']}")

    print()
    print(
        "A descoberta é somente informativa: nenhum alvo foi "
        "adicionado automaticamente."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
