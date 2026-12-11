"""Testes do envio de alertas do NetSonda pelo Telegram.

As requisições ao Telegram são substituídas por objetos simulados.
Nenhum teste envia mensagens reais.
"""

from __future__ import annotations

import os
import tempfile
import unittest
from contextlib import closing
from datetime import datetime
from datetime import timedelta
from datetime import timezone
from pathlib import Path
from unittest.mock import Mock
from unittest.mock import patch

from servidor.alertas import buscar_dados_incidente
from servidor.alertas import enviar_alerta_evento
from servidor.alertas import enviar_mensagem_telegram
from servidor.alertas import montar_mensagem_alerta
from servidor.alertas import obter_chat_ids_autorizados
from servidor.banco import conectar
from servidor.banco import inicializar_banco
from servidor.incidentes import registrar_resultado
from servidor.protocolo import processar_mensagem


class TestAlertas(unittest.TestCase):
    """Testa mensagens e envios sem acessar o Telegram real."""

    def setUp(self):
        """Cria um banco temporário com uma sonda e um alvo."""

        self.pasta_temporaria = (
            tempfile.TemporaryDirectory()
        )

        self.caminho_banco = (
            Path(self.pasta_temporaria.name)
            / "teste_alertas.db"
        )

        inicializar_banco(
            self.caminho_banco
        )

        with closing(
            conectar(self.caminho_banco)
        ) as conexao:
            cursor = conexao.execute(
                """
                INSERT INTO sondas (
                    identificador,
                    token_hash,
                    descricao
                )
                VALUES (?, ?, ?)
                """,
                (
                    "LAB-ALERTA",
                    "hash-ficticio",
                    "Sonda de teste",
                ),
            )

            self.sonda_id = cursor.lastrowid

            cursor = conexao.execute(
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
                    self.sonda_id,
                    "Servidor HTTP",
                    "tcp",
                    "127.0.0.1",
                    8000,
                ),
            )

            self.alvo_id = cursor.lastrowid
            conexao.commit()

        inicio = datetime(
            2026,
            12,
            8,
            18,
            0,
            0,
            tzinfo=timezone.utc,
        )

        resultado = registrar_resultado(
            sonda_id=self.sonda_id,
            alvo_id=self.alvo_id,
            sucesso=False,
            detalhe="Conexão recusada",
            instante=inicio.isoformat(),
            caminho_banco=self.caminho_banco,
        )

        self.incidente_id = resultado[
            "incidente_id"
        ]

    def tearDown(self):
        """Remove os dados temporários."""

        self.pasta_temporaria.cleanup()

    def test_le_chat_ids_separados_por_virgula(self):
        """IDs numéricos devem ser aceitos sem duplicidades."""

        with patch.dict(
            os.environ,
            {
                "TELEGRAM_CHAT_IDS_AUTORIZADOS": (
                    "123, 456,123,valor-invalido"
                )
            },
            clear=False,
        ):
            resultado = (
                obter_chat_ids_autorizados()
            )

        self.assertEqual(
            resultado,
            ["123", "456"],
        )

    def test_monta_mensagem_de_queda(self):
        """A mensagem deve identificar sonda, alvo e motivo."""

        dados = buscar_dados_incidente(
            incidente_id=self.incidente_id,
            caminho_banco=self.caminho_banco,
        )

        mensagem = montar_mensagem_alerta(
            evento="queda",
            dados=dados,
        )

        self.assertIn(
            "ALERTA DE QUEDA",
            mensagem,
        )

        self.assertIn(
            "LAB-ALERTA",
            mensagem,
        )

        self.assertIn(
            "Servidor HTTP",
            mensagem,
        )

        self.assertIn(
            "Conexão recusada",
            mensagem,
        )

    @patch(
        "servidor.alertas.requests.post"
    )
    def test_envia_mensagem_para_todos_os_ids(
        self,
        post_mock,
    ):
        """Uma requisição deve ser feita para cada administrador."""

        resposta = Mock()
        resposta.raise_for_status.return_value = None
        resposta.json.return_value = {
            "ok": True
        }

        post_mock.return_value = resposta

        resultado = enviar_mensagem_telegram(
            mensagem="Teste",
            token="token-ficticio",
            chat_ids=["111", "222"],
        )

        self.assertEqual(
            post_mock.call_count,
            2,
        )

        self.assertEqual(
            resultado["enviados"],
            2,
        )

        self.assertEqual(
            resultado["falhas"],
            0,
        )

    @patch(
        "servidor.alertas.requests.post"
    )
    def test_envia_alerta_de_retorno(
        self,
        post_mock,
    ):
        """O retorno deve informar a duração do incidente."""

        fim = (
            datetime(
                2026,
                12,
                8,
                18,
                0,
                0,
                tzinfo=timezone.utc,
            )
            + timedelta(seconds=65)
        )

        registrar_resultado(
            sonda_id=self.sonda_id,
            alvo_id=self.alvo_id,
            sucesso=True,
            detalhe="Serviço recuperado",
            instante=fim.isoformat(),
            caminho_banco=self.caminho_banco,
        )

        resposta = Mock()
        resposta.raise_for_status.return_value = None
        resposta.json.return_value = {
            "ok": True
        }

        post_mock.return_value = resposta

        with patch.dict(
            os.environ,
            {
                "TELEGRAM_BOT_TOKEN": (
                    "token-ficticio"
                ),
                "TELEGRAM_CHAT_IDS_AUTORIZADOS": (
                    "123"
                ),
            },
            clear=False,
        ):
            resultado = enviar_alerta_evento(
                evento="retorno",
                incidente_id=self.incidente_id,
                caminho_banco=self.caminho_banco,
            )

        mensagem_enviada = (
            post_mock.call_args.kwargs[
                "json"
            ]["text"]
        )

        self.assertEqual(
            resultado["enviados"],
            1,
        )

        self.assertIn(
            "SERVIÇO RESTABELECIDO",
            mensagem_enviada,
        )

        self.assertIn(
            "1 min 5 s",
            mensagem_enviada,
        )

    @patch(
        "servidor.protocolo.agendar_alerta_evento"
    )
    def test_protocolo_agenda_alerta_na_queda(
        self,
        agendar_mock,
    ):
        """Uma queda recebida pelo TCP deve agendar o alerta."""

        # O incidente criado no setUp precisa ser encerrado para
        # que uma nova falha represente outra mudança de estado.
        registrar_resultado(
            sonda_id=self.sonda_id,
            alvo_id=self.alvo_id,
            sucesso=True,
            detalhe="Serviço recuperado",
            instante=datetime(
                2026,
                12,
                8,
                18,
                1,
                0,
                tzinfo=timezone.utc,
            ).isoformat(),
            caminho_banco=self.caminho_banco,
        )

        estado = {
            "sonda_id": self.sonda_id,
            "sonda": "LAB-ALERTA",
        }

        resposta = processar_mensagem(
            mensagem={
                "tipo_mensagem": "medicao",
                "alvo_id": self.alvo_id,
                "sucesso": False,
                "latencia_ms": None,
                "codigo_resposta": None,
                "detalhe": "Nova falha simulada",
                "instante": datetime(
                    2026,
                    12,
                    8,
                    18,
                    2,
                    0,
                    tzinfo=timezone.utc,
                ).isoformat(),
            },
            estado=estado,
            caminho_banco=self.caminho_banco,
            enviar_alertas=True,
        )

        self.assertEqual(
            resposta["evento"],
            "queda",
        )

        self.assertIsInstance(
            resposta["incidente_id"],
            int,
        )

        agendar_mock.assert_called_once_with(
            evento="queda",
            incidente_id=resposta[
                "incidente_id"
            ],
            caminho_banco=self.caminho_banco,
        )


if __name__ == "__main__":
    unittest.main()