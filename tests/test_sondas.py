"""Testes de cadastro, autenticação e alvos das sondas."""

import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from servidor.banco import conectar
from servidor.banco import inicializar_banco
from servidor.sondas import autenticar_sonda
from servidor.sondas import cadastrar_ou_atualizar_alvo
from servidor.sondas import cadastrar_sonda


class TestSondas(unittest.TestCase):
    """Verifica a identificação segura das sondas."""

    def setUp(self):
        """Cria um banco temporário e cadastra uma sonda."""

        self.pasta_temporaria = tempfile.TemporaryDirectory()

        self.banco = (
            Path(self.pasta_temporaria.name)
            / "teste_sondas.db"
        )

        inicializar_banco(self.banco)

        # Token fictício usado apenas nos testes automatizados.
        self.token = "token-ficticio-lab1"

        self.sonda_id = cadastrar_sonda(
            identificador="LAB1",
            token=self.token,
            descricao="BitDogLab do laboratório 1",
            caminho_banco=self.banco,
        )

    def tearDown(self):
        """Remove o banco temporário após cada teste."""

        self.pasta_temporaria.cleanup()

    def test_token_nao_e_armazenado_em_texto_puro(self):
        """O banco deve guardar somente o hash do token."""

        with closing(conectar(self.banco)) as conexao:
            sonda = conexao.execute(
                """
                SELECT token_hash
                FROM sondas
                WHERE id = ?
                """,
                (self.sonda_id,),
            ).fetchone()

        self.assertNotEqual(
            sonda["token_hash"],
            self.token,
        )

        # Um hash SHA-256 hexadecimal possui 64 caracteres.
        self.assertEqual(
            len(sonda["token_hash"]),
            64,
        )

    def test_autentica_com_token_correto(self):
        """O token correto deve retornar o ID da sonda."""

        resultado = autenticar_sonda(
            identificador="LAB1",
            token=self.token,
            caminho_banco=self.banco,
        )

        self.assertEqual(
            resultado,
            self.sonda_id,
        )

        with closing(conectar(self.banco)) as conexao:
            sonda = conexao.execute(
                """
                SELECT ultima_conexao
                FROM sondas
                WHERE id = ?
                """,
                (self.sonda_id,),
            ).fetchone()

        self.assertIsNotNone(
            sonda["ultima_conexao"]
        )

    def test_rejeita_token_incorreto_ou_vazio(self):
        """Tokens incorretos e vazios devem ser recusados."""

        token_incorreto = autenticar_sonda(
            identificador="LAB1",
            token="token-incorreto",
            caminho_banco=self.banco,
        )

        token_vazio = autenticar_sonda(
            identificador="LAB1",
            token="",
            caminho_banco=self.banco,
        )

        token_com_espacos = autenticar_sonda(
            identificador="LAB1",
            token="   ",
            caminho_banco=self.banco,
        )

        self.assertIsNone(token_incorreto)
        self.assertIsNone(token_vazio)
        self.assertIsNone(token_com_espacos)

    def test_rejeita_sonda_inativa(self):
        """Uma sonda inativa não pode se autenticar."""

        with closing(conectar(self.banco)) as conexao:
            conexao.execute(
                """
                UPDATE sondas
                SET ativa = 0
                WHERE id = ?
                """,
                (self.sonda_id,),
            )

            conexao.commit()

        resultado = autenticar_sonda(
            identificador="LAB1",
            token=self.token,
            caminho_banco=self.banco,
        )

        self.assertIsNone(resultado)

    def test_cadastra_alvo_tcp(self):
        """Cadastra um alvo TCP pertencente à sonda."""

        alvo_id = cadastrar_ou_atualizar_alvo(
            sonda_id=self.sonda_id,
            nome="Servidor TCP",
            tipo="tcp",
            host="192.168.1.10",
            porta=5555,
            caminho_banco=self.banco,
        )

        self.assertIsInstance(alvo_id, int)
        self.assertGreater(alvo_id, 0)

        with closing(conectar(self.banco)) as conexao:
            alvo = conexao.execute(
                """
                SELECT
                    nome,
                    tipo,
                    host,
                    porta
                FROM alvos
                WHERE id = ?
                """,
                (alvo_id,),
            ).fetchone()

        self.assertEqual(
            alvo["nome"],
            "Servidor TCP",
        )

        self.assertEqual(
            alvo["tipo"],
            "tcp",
        )

        self.assertEqual(
            alvo["host"],
            "192.168.1.10",
        )

        self.assertEqual(
            alvo["porta"],
            5555,
        )

    def test_atualiza_alvo_sem_criar_duplicidade(self):
        """O mesmo nome deve atualizar o alvo existente."""

        primeiro_id = cadastrar_ou_atualizar_alvo(
            sonda_id=self.sonda_id,
            nome="Servidor web",
            tipo="http",
            host="192.168.1.20",
            porta=8000,
            caminho_http="status",
            caminho_banco=self.banco,
        )

        segundo_id = cadastrar_ou_atualizar_alvo(
            sonda_id=self.sonda_id,
            nome="Servidor web",
            tipo="http",
            host="192.168.1.30",
            porta=8080,
            caminho_http="/saude",
            caminho_banco=self.banco,
        )

        self.assertEqual(
            primeiro_id,
            segundo_id,
        )

        with closing(conectar(self.banco)) as conexao:
            quantidade = conexao.execute(
                """
                SELECT COUNT(*)
                FROM alvos
                WHERE sonda_id = ?
                  AND nome = ?
                """,
                (
                    self.sonda_id,
                    "Servidor web",
                ),
            ).fetchone()[0]

            alvo = conexao.execute(
                """
                SELECT
                    host,
                    porta,
                    caminho_http
                FROM alvos
                WHERE id = ?
                """,
                (primeiro_id,),
            ).fetchone()

        self.assertEqual(quantidade, 1)
        self.assertEqual(alvo["host"], "192.168.1.30")
        self.assertEqual(alvo["porta"], 8080)
        self.assertEqual(alvo["caminho_http"], "/saude")

    def test_rejeita_tipo_e_portas_invalidas(self):
        """Tipos inválidos e configurações TCP incorretas são recusados."""

        with self.subTest("tipo inválido"):
            with self.assertRaises(ValueError):
                cadastrar_ou_atualizar_alvo(
                    sonda_id=self.sonda_id,
                    nome="Teste ping",
                    tipo="ping",
                    host="127.0.0.1",
                    caminho_banco=self.banco,
                )

        with self.subTest("TCP sem porta"):
            with self.assertRaises(ValueError):
                cadastrar_ou_atualizar_alvo(
                    sonda_id=self.sonda_id,
                    nome="TCP sem porta",
                    tipo="tcp",
                    host="127.0.0.1",
                    porta=None,
                    caminho_banco=self.banco,
                )

        with self.subTest("porta igual a zero"):
            with self.assertRaises(ValueError):
                cadastrar_ou_atualizar_alvo(
                    sonda_id=self.sonda_id,
                    nome="Porta zero",
                    tipo="tcp",
                    host="127.0.0.1",
                    porta=0,
                    caminho_banco=self.banco,
                )

        with self.subTest("porta acima do limite"):
            with self.assertRaises(ValueError):
                cadastrar_ou_atualizar_alvo(
                    sonda_id=self.sonda_id,
                    nome="Porta inválida",
                    tipo="tcp",
                    host="127.0.0.1",
                    porta=70000,
                    caminho_banco=self.banco,
                )


if __name__ == "__main__":
    unittest.main()