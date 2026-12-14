"""Diagnóstico dos componentes físicos da BitDogLab V6.3.

Este arquivo é utilizado somente durante o desenvolvimento para verificar:

- LED RGB;
- matriz de LEDs WS2812 5x5;
- buzzer;
- botão A.

Ele não participa da execução normal do NetSonda.
"""

from machine import Pin
from machine import PWM
import neopixel
import time


# ---------------------------------------------------------
# Mapeamento da BitDogLab V6.3
# ---------------------------------------------------------

GPIO_MATRIZ = 7

GPIO_LED_VERDE = 11
GPIO_LED_AZUL = 12
GPIO_LED_VERMELHO = 13

GPIO_BOTAO_A = 5
GPIO_BUZZER = 21

QUANTIDADE_LEDS_MATRIZ = 25


# ---------------------------------------------------------
# Inicialização dos componentes
# ---------------------------------------------------------

led_verde = Pin(
    GPIO_LED_VERDE,
    Pin.OUT,
)

led_azul = Pin(
    GPIO_LED_AZUL,
    Pin.OUT,
)

led_vermelho = Pin(
    GPIO_LED_VERMELHO,
    Pin.OUT,
)

botao_a = Pin(
    GPIO_BOTAO_A,
    Pin.IN,
    Pin.PULL_UP,
)

matriz = neopixel.NeoPixel(
    Pin(
        GPIO_MATRIZ,
        Pin.OUT,
    ),
    QUANTIDADE_LEDS_MATRIZ,
)

buzzer = PWM(
    Pin(
        GPIO_BUZZER,
        Pin.OUT,
    )
)


# ---------------------------------------------------------
# Funções auxiliares
# ---------------------------------------------------------

def apagar_led_rgb():
    """Desliga as três cores do LED RGB."""

    led_vermelho.value(0)
    led_verde.value(0)
    led_azul.value(0)


def apagar_matriz():
    """Desliga todos os 25 LEDs da matriz."""

    for indice in range(QUANTIDADE_LEDS_MATRIZ):
        matriz[indice] = (
            0,
            0,
            0,
        )

    matriz.write()


def desligar_buzzer():
    """Interrompe qualquer som emitido pelo buzzer."""

    buzzer.duty_u16(0)


def tocar_buzzer(
    frequencia=1000,
    duracao_ms=250,
):
    """Emite um sinal sonoro curto."""

    buzzer.freq(frequencia)
    buzzer.duty_u16(2000)

    time.sleep_ms(duracao_ms)

    desligar_buzzer()


def testar_led_rgb():
    """Acende separadamente as três cores do LED RGB."""

    print()
    print("Teste 1: LED RGB")
    print("-----------------")

    apagar_led_rgb()

    print("Acendendo vermelho...")
    led_vermelho.value(1)
    time.sleep(1)
    apagar_led_rgb()

    print("Acendendo verde...")
    led_verde.value(1)
    time.sleep(1)
    apagar_led_rgb()

    print("Acendendo azul...")
    led_azul.value(1)
    time.sleep(1)
    apagar_led_rgb()

    print("LED RGB finalizado.")


def testar_matriz():
    """Testa os quatro LEDs que representarão os quatro alvos."""

    print()
    print("Teste 2: matriz 5x5")
    print("-------------------")

    apagar_matriz()

    print("Acendendo quatro LEDs verdes...")

    for indice in range(4):
        matriz[indice] = (
            0,
            20,
            0,
        )

    matriz.write()
    time.sleep(2)

    print("Alterando os quatro LEDs para vermelho...")

    for indice in range(4):
        matriz[indice] = (
            20,
            0,
            0,
        )

    matriz.write()
    time.sleep(2)

    print("Testando um LED por vez...")

    apagar_matriz()

    for indice in range(4):
        matriz[indice] = (
            0,
            0,
            20,
        )

        matriz.write()
        time.sleep(0.5)

        matriz[indice] = (
            0,
            0,
            0,
        )

    matriz.write()

    print("Matriz finalizada.")


def testar_buzzer():
    """Emite dois sinais sonoros curtos."""

    print()
    print("Teste 3: buzzer")
    print("---------------")

    print("Primeiro sinal...")
    tocar_buzzer(
        frequencia=800,
        duracao_ms=200,
    )

    time.sleep_ms(200)

    print("Segundo sinal...")
    tocar_buzzer(
        frequencia=1200,
        duracao_ms=200,
    )

    print("Buzzer finalizado.")


def testar_botao_a():
    """Aguarda o usuário pressionar e soltar o botão A."""

    print()
    print("Teste 4: botão A")
    print("----------------")

    print("Pressione o botão A da BitDogLab.")

    inicio = time.ticks_ms()
    limite_ms = 15000

    while botao_a.value() == 1:
        if time.ticks_diff(
            time.ticks_ms(),
            inicio,
        ) >= limite_ms:
            print(
                "Tempo esgotado: o botão A não foi pressionado."
            )
            return False

        time.sleep_ms(20)

    print("Botão A pressionado.")

    while botao_a.value() == 0:
        time.sleep_ms(20)

    print("Botão A solto.")
    return True


def sinalizar_resultado(sucesso):
    """Mostra o resultado geral por meio do LED RGB."""

    apagar_led_rgb()

    if sucesso:
        print()
        print("DIAGNÓSTICO CONCLUÍDO COM SUCESSO.")

        led_verde.value(1)

    else:
        print()
        print("DIAGNÓSTICO CONCLUÍDO COM FALHA.")

        led_vermelho.value(1)

    time.sleep(3)
    apagar_led_rgb()


def executar_diagnostico():
    """Executa todos os testes físicos na ordem."""

    print("=" * 55)
    print("Diagnóstico de hardware - BitDogLab V6.3")
    print("=" * 55)

    apagar_led_rgb()
    apagar_matriz()
    desligar_buzzer()

    sucesso = False

    try:
        testar_led_rgb()
        testar_matriz()
        testar_buzzer()

        sucesso = testar_botao_a()

        sinalizar_resultado(sucesso)

    except Exception as erro:
        print()
        print(
            "Erro durante o diagnóstico:",
            erro,
        )

        sinalizar_resultado(False)

    finally:
        apagar_led_rgb()
        apagar_matriz()
        desligar_buzzer()

        print()
        print("Componentes desligados.")


if __name__ == "__main__":
    executar_diagnostico()