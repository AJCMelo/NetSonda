"""Testes da rota REST de auditoria do bot.

Este arquivo não participa da execução normal do NetSonda. Ele é
executado separadamente durante o desenvolvimento para verificar a
comunicação entre a API REST, o módulo de auditoria e o SQLite.

Os testes utilizam um banco temporário e uma chave fictícia. Portanto,
não alteram dados reais nem utilizam a NETSONDA_API_KEY verdadeira.
"""

from __future__ import annotations

import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from servidor.api import criar_app
from servidor.auditoria import listar_comandos
from servidor.banco import conectar


CHAVE_TESTE = "chave-interna-somente-para-testes"


class TestApiAuditoria(unittest.TestCase):
    """Testa o registro de comandos por meio da API."""

    def setUp(self):
        """Cria uma aplicação e um banco temporários."""

        self.pasta_temporaria = (
            tempfile.TemporaryDirectory()
        )

        self.caminho_banco = (
            Path(self.pasta_temporaria.name)
            / "teste-api-auditoria.db"
        )

        self.app = criar_app(
            caminho_banco=self.caminho_banco,
            api_key=CHAVE_TESTE,
        )

        self.app.config["TESTING"] = True
        self.cliente = self.app.test_client()

    def tearDown(self):
        """Libera os recursos temporários."""

        self.pasta_temporaria.cleanup()

    def cabecalhos_autorizados(self):
        """Retorna os cabeçalhos usados nos testes."""

        return {
            "X-API-Key": CHAVE_TESTE,
        }

    def test_registra_comando_autorizado_pela_api(self):
        """A API deve registrar um comando autorizado."""

        resposta = self.cliente.post(
            "/api/auditoria/comandos",
            headers=self.cabecalhos_autorizados(),
            json={
                "chat_id": "123456789",
                "usuario": "administrador",
                "comando": "/status",
                "autorizado": True,
            },
        )

        self.assertEqual(resposta.status_code, 201)

        conteudo = resposta.get_json()

        self.assertIn("registro_id", conteudo)

        registros = listar_comandos(
            caminho_banco=self.caminho_banco
        )

        self.assertEqual(len(registros), 1)

        self.assertEqual(
            registros[0]["comando"],
            "/status",
        )

        self.assertTrue(
            registros[0]["autorizado"]
        )

    def test_registra_tentativa_nao_autorizada(self):
        """A tentativa bloqueada também deve ser registrada."""

        resposta = self.cliente.post(
            "/api/auditoria/comandos",
            headers=self.cabecalhos_autorizados(),
            json={
                "chat_id": "987654321",
                "usuario": "desconhecido",
                "comando": "/historico",
                "autorizado": False,
            },
        )

        self.assertEqual(resposta.status_code, 201)

        registros = listar_comandos(
            caminho_banco=self.caminho_banco
        )

        self.assertEqual(len(registros), 1)

        self.assertFalse(
            registros[0]["autorizado"]
        )

    def test_rejeita_requisicao_sem_chave(self):
        """A rota protegida exige a chave interna."""

        resposta = self.cliente.post(
            "/api/auditoria/comandos",
            json={
                "chat_id": "123456789",
                "usuario": "admin",
                "comando": "/status",
                "autorizado": True,
            },
        )

        self.assertEqual(resposta.status_code, 401)

        self.assertEqual(
            resposta.get_json()["codigo"],
            401,
        )

        registros = listar_comandos(
            caminho_banco=self.caminho_banco
        )

        self.assertEqual(registros, [])

    def test_rejeita_chave_incorreta(self):
        """Uma chave incorreta não pode registrar comandos."""

        resposta = self.cliente.post(
            "/api/auditoria/comandos",
            headers={
                "X-API-Key": "chave-incorreta",
            },
            json={
                "chat_id": "123456789",
                "usuario": "admin",
                "comando": "/status",
                "autorizado": True,
            },
        )

        self.assertEqual(resposta.status_code, 401)

        registros = listar_comandos(
            caminho_banco=self.caminho_banco
        )

        self.assertEqual(registros, [])

    def test_rejeita_corpo_json_invalido(self):
        """O corpo precisa ser um objeto JSON."""

        resposta = self.cliente.post(
            "/api/auditoria/comandos",
            headers=self.cabecalhos_autorizados(),
            data="não é um objeto JSON",
            content_type="text/plain",
        )

        self.assertEqual(resposta.status_code, 400)

    def test_rejeita_campos_ausentes(self):
        """Os campos obrigatórios devem ser informados."""

        resposta = self.cliente.post(
            "/api/auditoria/comandos",
            headers=self.cabecalhos_autorizados(),
            json={
                "chat_id": "123456789",
            },
        )

        self.assertEqual(resposta.status_code, 400)

        mensagem = resposta.get_json()["erro"]

        self.assertIn("autorizado", mensagem)
        self.assertIn("comando", mensagem)

    def test_rejeita_dados_invalidos(self):
        """A API deve repassar a validação da auditoria."""

        resposta = self.cliente.post(
            "/api/auditoria/comandos",
            headers=self.cabecalhos_autorizados(),
            json={
                "chat_id": "não-numerico",
                "usuario": "admin",
                "comando": "/status",
                "autorizado": True,
            },
        )

        self.assertEqual(resposta.status_code, 400)

        registros = listar_comandos(
            caminho_banco=self.caminho_banco
        )

        self.assertEqual(registros, [])

    def test_enfileira_comando_remoto_com_chave(self):
        """A rota interna deve preparar um comando para a placa."""

        with closing(conectar(self.caminho_banco)) as conexao:
            conexao.execute(
                """
                INSERT INTO sondas (identificador, token_hash, descricao)
                VALUES ('BITDOG-TESTE', 'hash', 'Placa de teste')
                """
            )
            conexao.commit()

        resposta = self.cliente.post(
            "/api/comandos/sondas",
            headers=self.cabecalhos_autorizados(),
            json={
                "sonda": "BITDOG-TESTE",
                "tipo": "testar",
                "parametros": {},
                "solicitado_por": "administrador",
            },
        )

        self.assertEqual(resposta.status_code, 202)
        self.assertEqual(resposta.get_json()["sonda"], "BITDOG-TESTE")

    def test_comando_remoto_exige_chave(self):
        """Comandos destinados à placa não podem ser públicos."""

        resposta = self.cliente.post(
            "/api/comandos/sondas",
            json={"tipo": "testar", "parametros": {}},
        )

        self.assertEqual(resposta.status_code, 401)

    def test_rejeita_rota_sem_chave_configurada(self):
        """A API não deve operar sem chave configurada."""

        app_sem_chave = criar_app(
            caminho_banco=self.caminho_banco,
            api_key="",
        )

        app_sem_chave.config["TESTING"] = True

        cliente_sem_chave = (
            app_sem_chave.test_client()
        )

        resposta = cliente_sem_chave.post(
            "/api/auditoria/comandos",
            headers={
                "X-API-Key": CHAVE_TESTE,
            },
            json={
                "chat_id": "123456789",
                "usuario": "admin",
                "comando": "/status",
                "autorizado": True,
            },
        )

        self.assertEqual(resposta.status_code, 503)


if __name__ == "__main__":
    unittest.main()
