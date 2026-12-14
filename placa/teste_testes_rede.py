"""Teste isolado dos testes TCP, DNS e HTTP.

Este arquivo é utilizado somente durante o desenvolvimento.

Ele conecta a BitDogLab ao Wi-Fi, executa todos os alvos configurados
e apresenta os resultados no Shell do Thonny.

Ele não participa da execução normal do NetSonda.
"""

from config import ALVOS
from config import TIMEOUT_REDE_SEGUNDOS

from teste_wifi import conectar_wifi
from testes_rede import executar_todos


def formatar_latencia(latencia_ms):
    """Formata uma latência para exibição."""

    if latencia_ms is None:
        return "-"

    return "{} ms".format(latencia_ms)


def mostrar_resultado(
    numero,
    resultado,
):
    """Apresenta um resultado no Shell."""

    if resultado["sucesso"]:
        estado = "OK"
    else:
        estado = "FALHA"

    print()
    print(
        "Alvo {}: {}".format(
            numero,
            resultado["nome"],
        )
    )

    print(
        "Tipo:",
        resultado["tipo"],
    )

    print(
        "Estado:",
        estado,
    )

    print(
        "Latência:",
        formatar_latencia(
            resultado["latencia_ms"]
        ),
    )

    if resultado["codigo_resposta"] is not None:
        print(
            "Código HTTP:",
            resultado["codigo_resposta"],
        )

    print(
        "Detalhe:",
        resultado["detalhe"],
    )


def executar():
    """Conecta ao Wi-Fi e executa todos os testes."""

    print("=" * 60)
    print("Teste dos serviços de rede - NetSonda")
    print("=" * 60)

    interface = conectar_wifi()

    if not interface.isconnected():
        print("Não foi possível conectar ao Wi-Fi.")
        return

    print()
    print(
        "BitDogLab conectada com IP:",
        interface.ifconfig()[0],
    )

    print()
    print(
        "Quantidade de alvos configurados:",
        len(ALVOS),
    )

    resultados = executar_todos(
        ALVOS,
        TIMEOUT_REDE_SEGUNDOS,
    )

    quantidade_ok = 0
    quantidade_falha = 0

    for numero, resultado in enumerate(
        resultados,
        start=1,
    ):
        mostrar_resultado(
            numero,
            resultado,
        )

        if resultado["sucesso"]:
            quantidade_ok += 1
        else:
            quantidade_falha += 1

    print()
    print("=" * 60)
    print("Resumo")
    print("=" * 60)
    print("Alvos testados:", len(resultados))
    print("Alvos funcionando:", quantidade_ok)
    print("Alvos com falha:", quantidade_falha)


if __name__ == "__main__":
    executar()