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


if __name__ == "__main__":
    unittest.main()