"""Testes da auditoria dos comandos do bot.

Este arquivo testa diretamente as funções de servidor/auditoria.py.

Ele não participa da execução normal do NetSonda. É executado
separadamente pelo desenvolvedor ou professor durante a validação do
projeto.

Os testes utilizam um banco SQLite temporário e não alteram o banco
real localizado em dados/netsonda.db.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from servidor.auditoria import listar_comandos
from servidor.auditoria import registrar_comando
from servidor.banco import inicializar_banco


class TestAuditoria(unittest.TestCase):
    """Testa o registro dos comandos do Telegram."""

    def setUp(self):
        """Cria um banco temporário para cada teste."""

        self.pasta_temporaria = tempfile.TemporaryDirectory()

        self.caminho_banco = (
            Path(self.pasta_temporaria.name)
            / "teste.db"
        )

        inicializar_banco(self.caminho_banco)

    def tearDown(self):
        """Remove o banco temporário depois do teste."""

        self.pasta_temporaria.cleanup()

    def test_registra_comando_autorizado(self):
        """Um comando autorizado deve ser armazenado."""

        registro_id = registrar_comando(
            chat_id=123456789,
            usuario="administrador",
            comando="/status",
            autorizado=True,
            caminho_banco=self.caminho_banco,
        )

        self.assertIsInstance(registro_id, int)

        registros = listar_comandos(
            caminho_banco=self.caminho_banco
        )

        self.assertEqual(len(registros), 1)

        self.assertEqual(
            registros[0]["chat_id"],
            "123456789",
        )

        self.assertEqual(
            registros[0]["usuario"],
            "administrador",
        )

        self.assertEqual(
            registros[0]["comando"],
            "/status",
        )

        self.assertTrue(
            registros[0]["autorizado"]
        )

    def test_registra_tentativa_nao_autorizada(self):
        """Tentativas não autorizadas também são auditadas."""

        registrar_comando(
            chat_id=987654321,
            usuario="desconhecido",
            comando="/historico",
            autorizado=False,
            caminho_banco=self.caminho_banco,
        )

        registros = listar_comandos(
            caminho_banco=self.caminho_banco
        )

        self.assertEqual(len(registros), 1)

        self.assertFalse(
            registros[0]["autorizado"]
        )

    def test_aceita_chat_id_negativo(self):
        """IDs negativos de grupos do Telegram são válidos."""

        registrar_comando(
            chat_id="-1001234567890",
            usuario=None,
            comando="/status",
            autorizado=True,
            caminho_banco=self.caminho_banco,
        )

        registros = listar_comandos(
            caminho_banco=self.caminho_banco
        )

        self.assertEqual(
            registros[0]["chat_id"],
            "-1001234567890",
        )

        self.assertIsNone(
            registros[0]["usuario"]
        )

    def test_rejeita_dados_invalidos(self):
        """Dados inválidos não devem entrar no banco."""

        casos_invalidos = [
            {
                "chat_id": "",
                "usuario": "usuario",
                "comando": "/status",
                "autorizado": True,
            },
            {
                "chat_id": "abc",
                "usuario": "usuario",
                "comando": "/status",
                "autorizado": True,
            },
            {
                "chat_id": 123,
                "usuario": "usuario",
                "comando": "",
                "autorizado": True,
            },
            {
                "chat_id": 123,
                "usuario": "usuario",
                "comando": "/status",
                "autorizado": 1,
            },
        ]

        for caso in casos_invalidos:
            with self.subTest(caso=caso):
                with self.assertRaises(ValueError):
                    registrar_comando(
                        caminho_banco=self.caminho_banco,
                        **caso,
                    )

    def test_lista_primeiro_o_comando_mais_recente(self):
        """A listagem deve usar ordem decrescente."""

        primeiro_id = registrar_comando(
            chat_id=123,
            usuario="admin",
            comando="/status",
            autorizado=True,
            caminho_banco=self.caminho_banco,
        )

        segundo_id = registrar_comando(
            chat_id=123,
            usuario="admin",
            comando="/historico",
            autorizado=True,
            caminho_banco=self.caminho_banco,
        )

        registros = listar_comandos(
            caminho_banco=self.caminho_banco
        )

        self.assertEqual(
            registros[0]["id"],
            segundo_id,
        )

        self.assertEqual(
            registros[1]["id"],
            primeiro_id,
        )

    def test_valida_limite_da_listagem(self):
        """O limite deve permanecer entre 1 e 1000."""

        for limite in (0, -1, 1001, True, "50"):
            with self.subTest(limite=limite):
                with self.assertRaises(ValueError):
                    listar_comandos(
                        limite=limite,
                        caminho_banco=self.caminho_banco,
                    )


if __name__ == "__main__":
    unittest.main()