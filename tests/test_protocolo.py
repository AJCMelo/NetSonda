"""Testes do protocolo JSON utilizado sobre TCP."""

import json
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from servidor.banco import conectar
from servidor.banco import inicializar_banco
from servidor.comandos_sondas import enfileirar_comando
from servidor.protocolo import ErroProtocolo
from servidor.protocolo import codificar_resposta
from servidor.protocolo import decodificar_linha
from servidor.protocolo import processar_mensagem
from servidor.sondas import cadastrar_sonda


class TestProtocolo(unittest.TestCase):
    """Verifica a decodificação e o processamento das mensagens."""

    def setUp(self):
        """Cria banco, sonda e estado de conexão temporários."""

        self.pasta_temporaria = tempfile.TemporaryDirectory()

        self.banco = (
            Path(self.pasta_temporaria.name)
            / "teste_protocolo.db"
        )

        inicializar_banco(self.banco)

        self.token = "token-ficticio-protocolo"

        self.sonda_id = cadastrar_sonda(
            identificador="LAB1",
            token=self.token,
            descricao="Sonda de teste",
            caminho_banco=self.banco,
        )

        # Cada conexão TCP terá seu próprio dicionário de estado.
        self.estado = {}

    def tearDown(self):
        """Remove o banco temporário."""

        self.pasta_temporaria.cleanup()

    def autenticar(self):
        """Autentica a conexão utilizada pelo teste."""

        return processar_mensagem(
            {
                "tipo_mensagem": "autenticacao",
                "sonda": "LAB1",
                "token": self.token,
            },
            self.estado,
            self.banco,
        )

    def cadastrar_alvo(self):
        """Autentica e cadastra um alvo TCP."""

        self.autenticar()

        return processar_mensagem(
            {
                "tipo_mensagem": "alvo",
                "nome": "Servidor TCP",
                "tipo": "tcp",
                "host": "127.0.0.1",
                "porta": 5555,
            },
            self.estado,
            self.banco,
        )

    def test_decodifica_json_valido(self):
        """Uma linha JSON válida deve gerar um dicionário."""

        mensagem = decodificar_linha(
            b'{"tipo_mensagem":"autenticacao",'
            b'"sonda":"LAB1","token":"teste"}\n'
        )

        self.assertEqual(
            mensagem["tipo_mensagem"],
            "autenticacao",
        )

        self.assertEqual(
            mensagem["sonda"],
            "LAB1",
        )

    def test_rejeita_json_malformado(self):
        """JSON incompleto deve produzir erro 400."""

        with self.assertRaises(ErroProtocolo) as contexto:
            decodificar_linha(
                '{"tipo_mensagem":"autenticacao"',
            )

        self.assertEqual(
            contexto.exception.codigo,
            400,
        )

    def test_rejeita_json_que_nao_e_objeto(self):
        """Listas JSON não são mensagens válidas."""

        with self.assertRaises(ErroProtocolo) as contexto:
            decodificar_linha(
                '["autenticacao", "LAB1"]',
            )

        self.assertEqual(
            contexto.exception.codigo,
            400,
        )

    def test_codifica_resposta_com_nova_linha(self):
        """A resposta deve ser UTF-8 e terminar com nova linha."""

        resposta = codificar_resposta(
            {
                "ok": True,
                "mensagem": "Autenticação concluída",
            }
        )

        self.assertIsInstance(resposta, bytes)
        self.assertTrue(resposta.endswith(b"\n"))

        dados = json.loads(
            resposta.decode("utf-8")
        )

        self.assertTrue(dados["ok"])

    def test_exige_autenticacao_antes_do_alvo(self):
        """Não é permitido cadastrar alvo antes da autenticação."""

        with self.assertRaises(ErroProtocolo) as contexto:
            processar_mensagem(
                {
                    "tipo_mensagem": "alvo",
                    "nome": "Servidor TCP",
                    "tipo": "tcp",
                    "host": "127.0.0.1",
                    "porta": 5555,
                },
                self.estado,
                self.banco,
            )

        self.assertEqual(
            contexto.exception.codigo,
            401,
        )

    def test_autentica_sonda_com_sucesso(self):
        """A mensagem de autenticação deve identificar a conexão."""

        resposta = self.autenticar()

        self.assertTrue(resposta["ok"])

        self.assertEqual(
            resposta["sonda_id"],
            self.sonda_id,
        )

        self.assertEqual(
            self.estado["sonda_id"],
            self.sonda_id,
        )

    def test_rejeita_token_incorreto(self):
        """Token incorreto deve produzir erro 401."""

        with self.assertRaises(ErroProtocolo) as contexto:
            processar_mensagem(
                {
                    "tipo_mensagem": "autenticacao",
                    "sonda": "LAB1",
                    "token": "token-errado",
                },
                self.estado,
                self.banco,
            )

        self.assertEqual(
            contexto.exception.codigo,
            401,
        )

    def test_cadastra_alvo_depois_da_autenticacao(self):
        """Uma conexão autenticada pode cadastrar seus alvos."""

        resposta = self.cadastrar_alvo()

        self.assertTrue(resposta["ok"])
        self.assertGreater(resposta["alvo_id"], 0)

        with closing(conectar(self.banco)) as conexao:
            quantidade = conexao.execute(
                """
                SELECT COUNT(*)
                FROM alvos
                WHERE sonda_id = ?
                """,
                (self.sonda_id,),
            ).fetchone()[0]

        self.assertEqual(quantidade, 1)

    def test_medicao_com_falha_abre_incidente(self):
        """Uma falha recebida pelo protocolo deve abrir incidente."""

        alvo = self.cadastrar_alvo()

        resposta = processar_mensagem(
            {
                "tipo_mensagem": "medicao",
                "alvo_id": alvo["alvo_id"],
                "sucesso": False,
                "latencia_ms": None,
                "detalhe": "Conexão recusada",
                "instante": "2026-12-07T16:00:00+00:00",
            },
            self.estado,
            self.banco,
        )

        self.assertTrue(resposta["ok"])

        self.assertEqual(
            resposta["evento"],
            "queda",
        )

        self.assertIsNotNone(
            resposta["incidente_id"]
        )

    def test_entrega_e_confirma_comando_remoto(self):
        """A sonda autenticada deve consumir e confirmar a fila."""

        self.autenticar()
        criado = enfileirar_comando(
            tipo="testar",
            parametros={},
            identificador_sonda="LAB1",
            caminho_banco=self.banco,
        )

        entrega = processar_mensagem(
            {"tipo_mensagem": "buscar_comando"},
            self.estado,
            self.banco,
        )

        self.assertEqual(
            entrega["comando"]["comando_id"],
            criado["comando_id"],
        )

        confirmacao = processar_mensagem(
            {
                "tipo_mensagem": "resultado_comando",
                "comando_id": criado["comando_id"],
                "sucesso": True,
                "resultado": "Ciclo solicitado.",
            },
            self.estado,
            self.banco,
        )

        self.assertTrue(confirmacao["ok"])


if __name__ == "__main__":
    unittest.main()
