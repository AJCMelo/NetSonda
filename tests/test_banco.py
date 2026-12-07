"""Testes automatizados da estrutura SQLite do NetSonda.

Os testes usam um banco temporário, de modo que o banco real do projeto
não seja alterado durante as verificações.
"""

import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from servidor.banco import conectar
from servidor.banco import inicializar_banco
from servidor.banco import listar_tabelas


class TestBanco(unittest.TestCase):
    """Verifica a criação e as restrições do banco."""

    def setUp(self):
        """Cria um banco temporário antes de cada teste."""

        self.pasta_temporaria = tempfile.TemporaryDirectory()

        self.banco = (
            Path(self.pasta_temporaria.name)
            / "teste.db"
        )

        inicializar_banco(self.banco)

    def tearDown(self):
        """Remove o banco temporário após cada teste."""

        self.pasta_temporaria.cleanup()

    def test_cria_tabelas_obrigatorias_e_log_do_bot(self):
        """Confirma a criação das tabelas da aplicação."""

        tabelas_esperadas = [
            "alvos",
            "comandos_bot",
            "incidentes",
            "medicoes",
            "sondas",
        ]

        self.assertEqual(
            listar_tabelas(self.banco),
            tabelas_esperadas,
        )

    def test_habilita_chaves_estrangeiras(self):
        """Confirma a ativação das chaves estrangeiras."""

        # closing() garante que close() seja executado ao sair do bloco.
        with closing(conectar(self.banco)) as conexao:
            resultado = conexao.execute(
                "PRAGMA foreign_keys"
            ).fetchone()

            chaves_habilitadas = resultado[0]

        self.assertEqual(
            chaves_habilitadas,
            1,
        )

    def test_rejeita_tipo_de_alvo_invalido(self):
        """Somente tcp, dns e http devem ser aceitos."""

        with closing(conectar(self.banco)) as conexao:
            cursor = conexao.execute(
                """
                INSERT INTO sondas (
                    identificador,
                    token_hash
                )
                VALUES (?, ?)
                """,
                (
                    "LAB1",
                    "hash-de-teste",
                ),
            )

            sonda_id = cursor.lastrowid

            with self.assertRaises(
                sqlite3.IntegrityError
            ):
                conexao.execute(
                    """
                    INSERT INTO alvos (
                        sonda_id,
                        nome,
                        tipo,
                        host
                    )
                    VALUES (?, ?, ?, ?)
                    """,
                    (
                        sonda_id,
                        "Alvo inválido",
                        "ping",
                        "127.0.0.1",
                    ),
                )

    def test_impede_dois_incidentes_abertos_para_o_mesmo_alvo(
        self,
    ):
        """Um alvo só pode possuir um incidente aberto."""

        with closing(conectar(self.banco)) as conexao:
            sonda_id = conexao.execute(
                """
                INSERT INTO sondas (
                    identificador,
                    token_hash
                )
                VALUES (?, ?)
                """,
                (
                    "LAB1",
                    "hash-de-teste",
                ),
            ).lastrowid

            alvo_id = conexao.execute(
                """
                INSERT INTO alvos (
                    sonda_id,
                    nome,
                    tipo,
                    host,
                    porta
                )
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    sonda_id,
                    "Servidor web",
                    "tcp",
                    "127.0.0.1",
                    8000,
                ),
            ).lastrowid

            conexao.execute(
                """
                INSERT INTO incidentes (
                    sonda_id,
                    alvo_id,
                    inicio,
                    motivo
                )
                VALUES (?, ?, ?, ?)
                """,
                (
                    sonda_id,
                    alvo_id,
                    "2026-12-07T12:00:00Z",
                    "Conexão recusada",
                ),
            )

            with self.assertRaises(
                sqlite3.IntegrityError
            ):
                conexao.execute(
                    """
                    INSERT INTO incidentes (
                        sonda_id,
                        alvo_id,
                        inicio,
                        motivo
                    )
                    VALUES (?, ?, ?, ?)
                    """,
                    (
                        sonda_id,
                        alvo_id,
                        "2026-12-07T12:01:00Z",
                        "Nova falha",
                    ),
                )


if __name__ == "__main__":
    unittest.main()