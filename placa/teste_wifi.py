"""Teste isolado da conexão Wi-Fi da BitDogLab.

Este arquivo é usado somente durante o desenvolvimento para confirmar
que a placa consegue:

- ler o config.py;
- ativar a interface Wi-Fi;
- entrar na rede;
- obter um endereço IPv4.

Ele não participa da execução normal do NetSonda.
"""

import network
import time

from config import WIFI_SSID
from config import WIFI_PASSWORD


TEMPO_LIMITE_SEGUNDOS = 30


def traduzir_status(codigo):
    """Converte o código de conexão para uma descrição legível."""

    estados = {
    network.STAT_IDLE: "interface ociosa",
    network.STAT_CONNECTING: "conectando",
    2: "associado à rede, aguardando endereço IP",
    network.STAT_WRONG_PASSWORD: "senha incorreta",
    network.STAT_NO_AP_FOUND: "rede Wi-Fi não encontrada",
    network.STAT_CONNECT_FAIL: "falha de conexão",
    network.STAT_GOT_IP: "endereço IP recebido",
}

    return estados.get(
        codigo,
        "estado desconhecido: {}".format(codigo),
    )


def conectar_wifi():
    """Conecta a BitDogLab à rede configurada."""

    interface = network.WLAN(network.STA_IF)
    interface.active(True)

    if interface.isconnected():
        print("A placa já estava conectada ao Wi-Fi.")
        return interface

    print("Conectando ao Wi-Fi...")
    print("Rede configurada:", WIFI_SSID)

    interface.connect(
        WIFI_SSID,
        WIFI_PASSWORD,
    )

    inicio = time.ticks_ms()

    while not interface.isconnected():
        status = interface.status()

        if status in (
            network.STAT_WRONG_PASSWORD,
            network.STAT_NO_AP_FOUND,
            network.STAT_CONNECT_FAIL,
        ):
            raise RuntimeError(
                "Não foi possível conectar: {}".format(
                    traduzir_status(status)
                )
            )

        tempo_decorrido = time.ticks_diff(
            time.ticks_ms(),
            inicio,
        )

        if tempo_decorrido >= TEMPO_LIMITE_SEGUNDOS * 1000:
            raise RuntimeError(
                "Tempo limite excedido ao conectar ao Wi-Fi."
            )

        print(
            "Estado:",
            traduzir_status(status),
        )

        time.sleep(1)

    return interface


def executar_teste():
    """Executa o teste e apresenta a configuração de rede."""

    print("=" * 55)
    print("Teste de Wi-Fi - BitDogLab V6.3")
    print("=" * 55)

    try:
        interface = conectar_wifi()

        configuracao = interface.ifconfig()

        print()
        print("CONEXÃO WI-FI REALIZADA COM SUCESSO.")
        print("Endereço IP da placa:", configuracao[0])
        print("Máscara de rede:", configuracao[1])
        print("Gateway:", configuracao[2])
        print("Servidor DNS:", configuracao[3])
        print("Potência do sinal:", interface.status("rssi"), "dBm")

    except Exception as erro:
        print()
        print("FALHA NO TESTE DE WI-FI.")
        print("Motivo:", erro)


if __name__ == "__main__":
    executar_teste()