"""Testes da lógica de alarme do hardware da BitDogLab.

Este arquivo não participa da execução normal do NetSonda. Ele existe
somente para verificar o comportamento do sistema durante o desenvolvimento.
"""

import importlib.util
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch


class TestHardwarePlaca(unittest.TestCase):
    """Verifica regras do buzzer sem depender da placa física."""

    @classmethod
    def setUpClass(cls):
        """Carrega o módulo com substitutos mínimos do MicroPython."""

        machine = types.ModuleType("machine")
        machine.ADC = object
        machine.I2C = object
        machine.Pin = object
        machine.PWM = object

        neopixel = types.ModuleType("neopixel")
        neopixel.NeoPixel = object

        caminho = (
            Path(__file__).resolve().parents[1]
            / "placa"
            / "hardware.py"
        )

        especificacao = importlib.util.spec_from_file_location(
            "hardware_placa_teste",
            caminho,
        )

        modulo = importlib.util.module_from_spec(
            especificacao
        )

        with patch.dict(
            sys.modules,
            {
                "machine": machine,
                "neopixel": neopixel,
                "ssd1306": types.ModuleType("ssd1306"),
            },
        ):
            especificacao.loader.exec_module(modulo)

        cls.modulo = modulo

    def criar_hardware_logico(self):
        """Cria somente o estado necessário para testar o alarme."""

        hardware = object.__new__(
            self.modulo.HardwareNetSonda
        )

        hardware.alarme_ativo = True
        hardware.alarme_silenciado = False
        hardware.silenciado_pelo_botao = False
        hardware.silenciamento_remoto_ate = None
        hardware.buzzer_ligado = True
        hardware.ultimo_instante_buzzer = 0

        hardware.desligar_buzzer = lambda: setattr(
            hardware,
            "buzzer_ligado",
            False,
        )

        hardware.ligar_buzzer = lambda: setattr(
            hardware,
            "buzzer_ligado",
            True,
        )

        hardware.mostrar_mensagem = (
            lambda *args, **kwargs: None
        )

        return hardware

    def criar_hardware_oled(self):
        """Cria o estado lógico necessário para testar o joystick."""

        hardware = object.__new__(
            self.modulo.HardwareNetSonda
        )

        hardware.quantidade_alvos = 3
        hardware.indice_alvo_selecionado = 0
        hardware.joystick_liberado = True
        hardware.alvos_atuais = [
            {"nome": "Servidor TCP"},
            {"nome": "API REST"},
            {"nome": "DNS externo"},
        ]
        hardware.resultados_atuais = [
            {"sucesso": True, "latencia_ms": 12},
            {"sucesso": True, "latencia_ms": 23.4},
            {"sucesso": False, "latencia_ms": 5001},
        ]
        hardware.linhas_oled = None
        hardware.mostrar_mensagem = lambda *linhas: setattr(
            hardware,
            "linhas_oled",
            linhas,
        )

        class JoystickFalso:
            def __init__(self):
                self.valor = 32768

            def read_u16(self):
                return self.valor

        hardware.joystick_x = JoystickFalso()
        return hardware

    def test_botao_mantem_alarme_silenciado(self):
        """O botão A deve silenciar enquanto a falha permanecer ativa."""

        hardware = self.criar_hardware_logico()

        self.assertTrue(
            hardware.silenciar_alarme()
        )

        hardware.atualizar_som_alarme()

        self.assertTrue(
            hardware.alarme_ativo
        )

        self.assertTrue(
            hardware.alarme_silenciado
        )

        self.assertTrue(
            hardware.silenciado_pelo_botao
        )

        self.assertFalse(
            hardware.buzzer_ligado
        )

    def test_novo_estado_normal_libera_silencio_do_botao(self):
        """O silêncio local deve ser limpo quando todas as falhas acabam."""

        hardware = self.criar_hardware_logico()

        hardware.silenciar_alarme()
        hardware.encerrar_alarme()

        self.assertFalse(
            hardware.alarme_ativo
        )

        self.assertFalse(
            hardware.alarme_silenciado
        )

        self.assertFalse(
            hardware.silenciado_pelo_botao
        )

        self.assertFalse(
            hardware.buzzer_ligado
        )

    def test_oled_mostra_nome_estado_e_latencia(self):
        """O OLED deve apresentar os dados do alvo selecionado."""

        hardware = self.criar_hardware_oled()

        self.assertTrue(
            hardware.mostrar_alvo_selecionado()
        )

        self.assertEqual(
            hardware.linhas_oled,
            (
                "Alvo 1/3",
                "Servidor TCP",
                "Estado: ONLINE",
                "Lat: 12 ms",
            ),
        )

    def test_joystick_avanca_apenas_uma_vez_por_movimento(self):
        """Manter o eixo inclinado não deve saltar vários alvos."""

        hardware = self.criar_hardware_oled()
        hardware.joystick_x.valor = 60000

        self.assertTrue(hardware.processar_joystick())
        self.assertEqual(hardware.indice_alvo_selecionado, 1)

        self.assertFalse(hardware.processar_joystick())
        self.assertEqual(hardware.indice_alvo_selecionado, 1)

        hardware.joystick_x.valor = 32768
        self.assertFalse(hardware.processar_joystick())

        hardware.joystick_x.valor = 60000
        self.assertTrue(hardware.processar_joystick())
        self.assertEqual(hardware.indice_alvo_selecionado, 2)

    def test_joystick_percorre_alvos_em_ciclo(self):
        """A navegação deve voltar ao começo ou ao fim da lista."""

        hardware = self.criar_hardware_oled()

        hardware.selecionar_alvo(-1)
        self.assertEqual(hardware.indice_alvo_selecionado, 2)

        hardware.selecionar_alvo(1)
        self.assertEqual(hardware.indice_alvo_selecionado, 0)


if __name__ == "__main__":
    unittest.main()
