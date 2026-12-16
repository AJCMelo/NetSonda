"""Controle do hardware da BitDogLab V6.3 para o NetSonda.

Responsabilidades deste módulo:

- representar um alvo em cada LED da matriz 5x5;
- mostrar o estado geral no LED RGB;
- acionar o buzzer na transição de OK para falha;
- permitir que o botão A silencie o alarme;
- apresentar informações resumidas no OLED.

Este arquivo participa da execução normal do NetSonda.
"""

from machine import ADC
from machine import I2C
from machine import Pin
from machine import PWM

import neopixel
import time


try:
    import ssd1306
except ImportError:
    ssd1306 = None


# ---------------------------------------------------------
# Mapeamento da BitDogLab V6.3
# ---------------------------------------------------------

GPIO_MATRIZ = 7

GPIO_LED_VERDE = 11
GPIO_LED_AZUL = 12
GPIO_LED_VERMELHO = 13

GPIO_BOTAO_A = 5
GPIO_BUZZER = 21

GPIO_OLED_SDA = 14
GPIO_OLED_SCL = 15

GPIO_JOYSTICK_X = 26
GPIO_JOYSTICK_Y = 27
GPIO_BOTAO_JOYSTICK = 22

LIMITE_JOYSTICK_ESQUERDA = 18000
LIMITE_JOYSTICK_DIREITA = 47000

QUANTIDADE_LEDS_MATRIZ = 25

LARGURA_OLED = 128
ALTURA_OLED = 64


# ---------------------------------------------------------
# Cores da matriz WS2812
# ---------------------------------------------------------

COR_APAGADA = (
    0,
    0,
    0,
)

COR_VERDE = (
    0,
    20,
    0,
)

COR_VERMELHA = (
    20,
    0,
    0,
)

COR_AZUL = (
    0,
    0,
    20,
)

COR_AMARELA = (
    20,
    12,
    0,
)


class HardwareNetSonda:
    """Controla os componentes físicos usados pelo NetSonda."""

    def __init__(
        self,
        quantidade_alvos=4,
    ):
        """Inicializa os componentes da BitDogLab."""

        if quantidade_alvos < 1:
            raise ValueError(
                "A quantidade de alvos deve ser positiva."
            )

        if quantidade_alvos > QUANTIDADE_LEDS_MATRIZ:
            raise ValueError(
                "A matriz suporta no máximo 25 alvos."
            )

        self.quantidade_alvos = quantidade_alvos

        self.led_verde = Pin(
            GPIO_LED_VERDE,
            Pin.OUT,
        )

        self.led_azul = Pin(
            GPIO_LED_AZUL,
            Pin.OUT,
        )

        self.led_vermelho = Pin(
            GPIO_LED_VERMELHO,
            Pin.OUT,
        )

        self.botao_a = Pin(
            GPIO_BOTAO_A,
            Pin.IN,
            Pin.PULL_UP,
        )

        self.joystick_x = None
        self.joystick_y = None

        try:
            self.joystick_x = ADC(
                Pin(GPIO_JOYSTICK_X)
            )
            self.joystick_y = ADC(
                Pin(GPIO_JOYSTICK_Y)
            )
        except Exception as erro:
            print(
                "Aviso: não foi possível iniciar o joystick:",
                erro,
            )

        self.matriz = neopixel.NeoPixel(
            Pin(
                GPIO_MATRIZ,
                Pin.OUT,
            ),
            QUANTIDADE_LEDS_MATRIZ,
        )

        self.buzzer = PWM(
            Pin(
                GPIO_BUZZER,
                Pin.OUT,
            )
        )

        self.display = None

        self.estados_anteriores = [
            None
            for _ in range(quantidade_alvos)
        ]

        self.alarme_ativo = False
        self.alarme_silenciado = False
        self.silenciado_pelo_botao = False
        self.silenciamento_remoto_ate = None

        self.ultimo_estado_botao = self.botao_a.value()
        self.ultimo_instante_buzzer = time.ticks_ms()
        self.buzzer_ligado = False

        self.indice_alvo_selecionado = 0
        self.joystick_liberado = True
        self.resultados_atuais = []
        self.alvos_atuais = []

        self._inicializar_oled()
        self.desligar_saidas()

    def _inicializar_oled(self):
        """Inicializa o OLED, quando o driver estiver disponível."""

        if ssd1306 is None:
            print(
                "Aviso: driver ssd1306 não encontrado. "
                "OLED desativado."
            )
            return

        try:
            barramento = I2C(
                1,
                sda=Pin(GPIO_OLED_SDA),
                scl=Pin(GPIO_OLED_SCL),
                freq=400000,
            )

            dispositivos = barramento.scan()

            if not dispositivos:
                print(
                    "Aviso: nenhum dispositivo I2C encontrado. "
                    "OLED desativado."
                )
                return

            self.display = ssd1306.SSD1306_I2C(
                LARGURA_OLED,
                ALTURA_OLED,
                barramento,
            )

            self.display.fill(0)
            self.display.text(
                "NetSonda",
                0,
                0,
            )
            self.display.text(
                "OLED iniciado",
                0,
                16,
            )
            self.display.show()

        except Exception as erro:
            self.display = None

            print(
                "Aviso: não foi possível iniciar o OLED:",
                erro,
            )

    def apagar_led_rgb(self):
        """Desliga as três cores do LED RGB."""

        self.led_vermelho.value(0)
        self.led_verde.value(0)
        self.led_azul.value(0)

    def definir_led_rgb(
        self,
        vermelho=False,
        verde=False,
        azul=False,
    ):
        """Define as cores do LED RGB geral."""

        self.led_vermelho.value(
            1 if vermelho else 0
        )

        self.led_verde.value(
            1 if verde else 0
        )

        self.led_azul.value(
            1 if azul else 0
        )

    def apagar_matriz(self):
        """Desliga todos os LEDs da matriz."""

        for indice in range(QUANTIDADE_LEDS_MATRIZ):
            self.matriz[indice] = COR_APAGADA

        self.matriz.write()

    def definir_cor_alvo(
        self,
        indice,
        cor,
    ):
        """Define a cor do LED correspondente a um alvo."""

        if indice < 0 or indice >= self.quantidade_alvos:
            return

        self.matriz[indice] = cor
        self.matriz.write()

    def desligar_buzzer(self):
        """Interrompe a emissão sonora."""

        self.buzzer.duty_u16(0)
        self.buzzer_ligado = False

    def ligar_buzzer(self):
        """Liga o buzzer com frequência audível."""

        self.buzzer.freq(1000)
        self.buzzer.duty_u16(2000)
        self.buzzer_ligado = True

    def iniciar_alarme(self):
        """Ativa o alarme de uma nova queda."""

        self.alarme_ativo = True
        self.alarme_silenciado = (
            self.silenciado_pelo_botao
            or self.silenciamento_remoto_ativo()
        )
        self.ultimo_instante_buzzer = time.ticks_ms()

        if not self.alarme_silenciado:
            self.ligar_buzzer()

    def silenciamento_remoto_ativo(self):
        """Informa se o prazo de silêncio remoto ainda está vigente."""

        if self.silenciamento_remoto_ate is None:
            return False

        restante = time.ticks_diff(
            self.silenciamento_remoto_ate,
            time.ticks_ms(),
        )

        if restante > 0:
            return True

        self.silenciamento_remoto_ate = None
        return False

    def silenciar_por(self, minutos):
        """Silencia o buzzer remotamente pelo período informado."""

        duracao_ms = int(minutos * 60 * 1000)
        self.silenciamento_remoto_ate = time.ticks_add(
            time.ticks_ms(),
            duracao_ms,
        )
        self.alarme_silenciado = True
        self.desligar_buzzer()

        self.mostrar_mensagem(
            "NetSonda",
            "Silencio remoto",
            "{} min".format(minutos),
        )

    def reconfigurar_quantidade_alvos(self, quantidade):
        """Ajusta a representação quando alvos remotos mudam."""

        if quantidade < 1 or quantidade > QUANTIDADE_LEDS_MATRIZ:
            raise ValueError(
                "A matriz suporta entre 1 e 25 alvos."
            )

        anteriores = self.estados_anteriores
        self.quantidade_alvos = quantidade

        self.estados_anteriores = [
            anteriores[indice]
            if indice < len(anteriores)
            else None
            for indice in range(quantidade)
        ]

        if self.indice_alvo_selecionado >= quantidade:
            self.indice_alvo_selecionado = quantidade - 1

        self.mostrar_alvo_selecionado()

    def silenciar_alarme(self):
        """Silencia o alarme por solicitação do botão A."""

        if not self.alarme_ativo:
            return False

        self.silenciado_pelo_botao = True
        self.alarme_silenciado = True
        self.desligar_buzzer()

        print("Alarme silenciado pelo botão A.")

        self.mostrar_mensagem(
            "NetSonda",
            "Alarme",
            "silenciado",
        )

        return True

    def encerrar_alarme(self):
        """Encerra o alarme quando não existem mais falhas."""

        self.alarme_ativo = False
        self.alarme_silenciado = False
        self.silenciado_pelo_botao = False

        self.desligar_buzzer()

    def processar_botao(self):
        """Detecta o pressionamento do botão A."""

        estado_atual = self.botao_a.value()

        pressionado = (
            self.ultimo_estado_botao == 1
            and estado_atual == 0
        )

        self.ultimo_estado_botao = estado_atual

        if pressionado:
            time.sleep_ms(30)

            if self.botao_a.value() == 0:
                return self.silenciar_alarme()

        return False

    def atualizar_som_alarme(self):
        """Produz um alarme intermitente enquanto estiver ativo."""

        silencio_remoto = self.silenciamento_remoto_ativo()

        if self.alarme_ativo:
            self.alarme_silenciado = (
                self.silenciado_pelo_botao
                or silencio_remoto
            )

        if (
            not self.alarme_ativo
            or self.alarme_silenciado
        ):
            self.desligar_buzzer()
            return

        agora = time.ticks_ms()

        tempo_decorrido = time.ticks_diff(
            agora,
            self.ultimo_instante_buzzer,
        )

        if tempo_decorrido < 350:
            return

        self.ultimo_instante_buzzer = agora

        if self.buzzer_ligado:
            self.desligar_buzzer()
        else:
            self.ligar_buzzer()

    def mostrar_mensagem(
        self,
        linha_1,
        linha_2="",
        linha_3="",
        linha_4="",
    ):
        """Mostra até quatro linhas no OLED."""

        if self.display is None:
            return

        try:
            self.display.fill(0)

            self.display.text(
                str(linha_1)[:16],
                0,
                0,
            )

            self.display.text(
                str(linha_2)[:16],
                0,
                16,
            )

            self.display.text(
                str(linha_3)[:16],
                0,
                32,
            )

            self.display.text(
                str(linha_4)[:16],
                0,
                48,
            )

            self.display.show()

        except Exception as erro:
            print(
                "Falha ao atualizar o OLED:",
                erro,
            )

    def mostrar_inicializacao(self):
        """Mostra que o sistema está iniciando."""

        self.apagar_matriz()

        for indice in range(self.quantidade_alvos):
            self.matriz[indice] = COR_AZUL

        self.matriz.write()

        self.definir_led_rgb(
            azul=True,
        )

        self.mostrar_mensagem(
            "NetSonda",
            "Iniciando...",
            "BitDogLab V6.3",
        )

    def mostrar_conectando(self):
        """Mostra que a placa está tentando conectar."""

        self.definir_led_rgb(
            azul=True,
        )

        self.mostrar_mensagem(
            "NetSonda",
            "Conectando",
            "ao servidor...",
        )

    def _nome_alvo(self, indice):
        """Obtém o nome do alvo exibido no OLED."""

        if indice < len(self.alvos_atuais):
            alvo = self.alvos_atuais[indice]

            if isinstance(alvo, dict):
                return str(
                    alvo.get("nome", "Alvo {}".format(indice + 1))
                )

        if indice < len(self.resultados_atuais):
            resultado = self.resultados_atuais[indice]

            if isinstance(resultado, dict):
                nome = resultado.get("nome") or resultado.get("alvo")

                if nome:
                    return str(nome)

        return "Alvo {}".format(indice + 1)

    def mostrar_alvo_selecionado(self):
        """Mostra nome, estado e latência do alvo selecionado."""

        if not self.resultados_atuais:
            return False

        quantidade = min(
            len(self.resultados_atuais),
            self.quantidade_alvos,
        )

        if quantidade < 1:
            return False

        self.indice_alvo_selecionado %= quantidade
        indice = self.indice_alvo_selecionado
        resultado = self.resultados_atuais[indice]
        nome = self._nome_alvo(indice)

        if resultado.get("sucesso"):
            estado = "ONLINE"
        else:
            estado = "FALHA"

        latencia = resultado.get("latencia_ms")

        if latencia is None:
            latencia_texto = "Latencia: --"
        else:
            try:
                latencia_texto = "Lat: {:.0f} ms".format(float(latencia))
            except (TypeError, ValueError):
                latencia_texto = "Latencia: --"

        self.mostrar_mensagem(
            "Alvo {}/{}".format(indice + 1, quantidade),
            nome,
            "Estado: {}".format(estado),
            latencia_texto,
        )

        return True

    def selecionar_alvo(self, deslocamento):
        """Avança ou retorna um alvo e atualiza o OLED."""

        quantidade = min(
            len(self.resultados_atuais),
            self.quantidade_alvos,
        )

        if quantidade < 1:
            return False

        self.indice_alvo_selecionado = (
            self.indice_alvo_selecionado + int(deslocamento)
        ) % quantidade

        self.mostrar_alvo_selecionado()
        return True

    def processar_joystick(self):
        """Lê o eixo horizontal e troca o alvo uma vez por movimento."""

        if self.joystick_x is None:
            return False

        try:
            valor = self.joystick_x.read_u16()
        except Exception as erro:
            print("Falha ao ler o joystick:", erro)
            return False

        fora_do_centro = (
            valor <= LIMITE_JOYSTICK_ESQUERDA
            or valor >= LIMITE_JOYSTICK_DIREITA
        )

        if not fora_do_centro:
            self.joystick_liberado = True
            return False

        if not self.joystick_liberado:
            return False

        self.joystick_liberado = False

        if valor <= LIMITE_JOYSTICK_ESQUERDA:
            return self.selecionar_alvo(-1)

        return self.selecionar_alvo(1)

    def detectar_novas_falhas(
        self,
        resultados,
    ):
        """Detecta transições de funcionamento para falha."""

        nova_falha = False

        for indice, resultado in enumerate(resultados):
            if indice >= self.quantidade_alvos:
                break

            sucesso_atual = bool(
                resultado.get("sucesso")
            )

            estado_anterior = self.estados_anteriores[indice]

            if (
                estado_anterior is True
                and sucesso_atual is False
            ):
                nova_falha = True

            self.estados_anteriores[indice] = sucesso_atual

        return nova_falha

    def atualizar_resultados(
        self,
        resultados,
        alvos=None,
    ):
        """Atualiza matriz, LED RGB, OLED e buzzer."""

        self.resultados_atuais = list(resultados)

        if alvos is not None:
            self.alvos_atuais = list(alvos)

        quantidade_ok = 0
        quantidade_falha = 0

        # Limpa posições de alvos removidos antes de redesenhar a matriz.
        for indice in range(QUANTIDADE_LEDS_MATRIZ):
            self.matriz[indice] = COR_APAGADA

        for indice in range(self.quantidade_alvos):
            if indice >= len(resultados):
                self.matriz[indice] = COR_AMARELA
                continue

            resultado = resultados[indice]

            if resultado.get("sucesso"):
                self.matriz[indice] = COR_VERDE
                quantidade_ok += 1
            else:
                self.matriz[indice] = COR_VERMELHA
                quantidade_falha += 1

        self.matriz.write()

        nova_falha = self.detectar_novas_falhas(
            resultados
        )

        if quantidade_falha > 0:
            self.definir_led_rgb(
                vermelho=True,
            )
        else:
            self.definir_led_rgb(
                verde=True,
            )

        if nova_falha:
            print(
                "Nova transição de OK para falha detectada."
            )

            self.iniciar_alarme()

        if quantidade_falha == 0:
            self.encerrar_alarme()

        self.mostrar_alvo_selecionado()

        return {
            "quantidade_ok": quantidade_ok,
            "quantidade_falha": quantidade_falha,
            "nova_falha": nova_falha,
            "alarme_ativo": self.alarme_ativo,
            "alarme_silenciado": self.alarme_silenciado,
        }

    def aguardar(
        self,
        segundos,
    ):
        """Espera sem deixar de verificar o botão e o buzzer."""

        inicio = time.ticks_ms()
        duracao_ms = int(segundos * 1000)

        while time.ticks_diff(
            time.ticks_ms(),
            inicio,
        ) < duracao_ms:
            self.processar_botao()
            self.processar_joystick()
            self.atualizar_som_alarme()

            time.sleep_ms(50)

    def desligar_saidas(self):
        """Desliga matriz, LED RGB e buzzer."""

        self.apagar_led_rgb()
        self.apagar_matriz()
        self.desligar_buzzer()

    def encerrar(self):
        """Desliga os componentes ao encerrar o programa."""

        self.encerrar_alarme()
        self.desligar_saidas()

        self.mostrar_mensagem(
            "NetSonda",
            "Encerrado",
        )
