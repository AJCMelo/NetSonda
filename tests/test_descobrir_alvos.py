"""Testes do script de descoberta de novos alvos do NetSonda."""

from __future__ import annotations

import ipaddress
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from scripts.descobrir_alvos import sugerir_novos_alvos
from scripts.descobrir_alvos import validar_portas
from scripts.descobrir_alvos import validar_rede
from scripts.descobrir_alvos import varrer_rede
from scripts.descobrir_alvos import listar_alvos_cadastrados
from servidor.banco import conectar
from servidor.banco import inicializar_banco


class TestDescobrirAlvos(unittest.TestCase):
    """Verifica validação, varredura e geração das sugestões."""

    def test_aceita_rede_ipv4_privada(self):
        """A rede local deve ser normalizada para seu endereço CIDR."""

        rede = validar_rede("192.168.0.168/24")
        self.assertEqual(str(rede), "192.168.0.0/24")

    def test_rejeita_rede_publica_ipv6_e_faixa_grande(self):
        """A descoberta deve permanecer limitada a uma rede local segura."""

        invalidas = (
            "8.8.8.0/24",
            "2001:db8::/64",
            "10.0.0.0/8",
        )

        for rede in invalidas:
            with self.subTest(rede=rede):
                with self.assertRaises(ValueError):
                    validar_rede(rede)

    def test_valida_e_remove_portas_repetidas(self):
        """A lista deve conter apenas portas válidas e únicas."""

        self.assertEqual(
            validar_portas("80, 443,80,8000"),
            (80, 443, 8000),
        )

        for texto in ("", "0", "65536", "abc"):
            with self.subTest(texto=texto):
                with self.assertRaises(ValueError):
                    validar_portas(texto)

    @patch("scripts.descobrir_alvos.testar_porta")
    def test_varredura_retorna_somente_portas_abertas(
        self,
        testar_porta,
    ):
        """Resultados vazios representam portas fechadas."""

        def resultado(host, porta, _timeout):
            if host == "192.168.50.1" and porta == 80:
                return {
                    "host": host,
                    "porta": porta,
                    "servico": "http",
                    "latencia_ms": 1.25,
                }
            return None

        testar_porta.side_effect = resultado
        rede = ipaddress.ip_network("192.168.50.0/30")

        encontrados = varrer_rede(
            rede,
            (80, 443),
            trabalhadores=2,
        )

        self.assertEqual(
            encontrados,
            [
                {
                    "host": "192.168.50.1",
                    "porta": 80,
                    "servico": "http",
                    "latencia_ms": 1.25,
                }
            ],
        )
        self.assertEqual(testar_porta.call_count, 4)

    def test_consulta_alvos_ativos_do_banco(self):
        """A comparação deve considerar alvos TCP e HTTP ativos."""

        with tempfile.TemporaryDirectory() as temporario:
            banco = Path(temporario) / "descoberta.db"
            inicializar_banco(banco)

            with closing(conectar(banco)) as conexao:
                cursor = conexao.execute(
                    """
                    INSERT INTO sondas (identificador, token_hash)
                    VALUES (?, ?)
                    """,
                    ("LAB-DESCOBERTA", "hash"),
                )
                sonda_id = cursor.lastrowid
                conexao.execute(
                    """
                    INSERT INTO alvos (
                        sonda_id, nome, tipo, host, porta, ativo
                    )
                    VALUES (?, ?, ?, ?, ?, 1)
                    """,
                    (
                        sonda_id,
                        "Painel",
                        "tcp",
                        "192.168.0.168",
                        8000,
                    ),
                )
                conexao.commit()

            cadastrados = listar_alvos_cadastrados(banco)

        self.assertEqual(
            cadastrados,
            {("192.168.0.168", 8000)},
        )

    def test_sugere_apenas_servicos_nao_cadastrados(self):
        """O script não deve sugerir um host e porta já monitorados."""

        encontrados = [
            {
                "host": "192.168.0.168",
                "porta": 8000,
                "servico": "painel-http",
                "latencia_ms": 2.0,
            },
            {
                "host": "192.168.0.50",
                "porta": 80,
                "servico": "http",
                "latencia_ms": 3.0,
            },
        ]

        sugestoes = sugerir_novos_alvos(
            encontrados,
            {("192.168.0.168", 8000)},
            "BITDOG-01",
        )

        self.assertEqual(len(sugestoes), 1)
        self.assertEqual(
            sugestoes[0]["nome_sugerido"],
            "http-192-168-0-50-80",
        )
        self.assertEqual(
            sugestoes[0]["comando_bot"],
            (
                "/alvo add http-192-168-0-50-80 "
                "192.168.0.50:80 BITDOG-01"
            ),
        )


if __name__ == "__main__":
    unittest.main()
