"""Testes do processamento de comandos do bot.

Este arquivo não participa da execução normal do NetSonda. Ele utiliza
clientes falsos para testar autorização, comandos e formatação sem
acessar o Telegram real ou a API real.
"""

from __future__ import annotations

import unittest

from bot.bot import ProcessadorBot
from bot.bot import carregar_configuracao
from bot.bot import extrair_comando
from bot.bot import formatar_historico
from bot.bot import formatar_status
from bot.bot import ler_chat_ids_autorizados
from bot.bot import validar_limite_historico


class TelegramFalso:
    """Armazena as mensagens que o bot tentaria enviar."""

    def __init__(self):
        self.mensagens = []

    def enviar_mensagem(
        self,
        chat_id,
        texto,
    ):
        """Guarda a mensagem sem acessar o Telegram."""

        self.mensagens.append(
            {
                "chat_id": str(chat_id),
                "texto": texto,
            }
        )


class ApiFalsa:
    """Simula a API REST usada pelo bot."""

    def __init__(self):
        self.auditorias = []
        self.limites_consultados = []

    def registrar_auditoria(
        self,
        chat_id,
        usuario,
        comando,
        autorizado,
    ):
        """Guarda o registro que seria enviado à API."""

        self.auditorias.append(
            {
                "chat_id": str(chat_id),
                "usuario": usuario,
                "comando": comando,
                "autorizado": autorizado,
            }
        )

        return {
            "registro_id": len(self.auditorias),
        }

    def consultar_status(self):
        """Retorna um status controlado."""

        return {
            "total": 1,
            "alvos": [
                {
                    "alvo": "Servidor web",
                    "sonda": "LAB1",
                    "tipo": "http",
                    "estado": "online",
                    "latencia_ms": 12.5,
                    "instante": (
                        "2026-12-11T15:00:00+00:00"
                    ),
                }
            ],
        }

    def consultar_incidentes(self, limite):
        """Retorna um incidente controlado."""

        self.limites_consultados.append(limite)

        return {
            "total": 1,
            "incidentes": [
                {
                    "alvo": "Servidor web",
                    "sonda": "LAB1",
                    "aberto": False,
                    "inicio": (
                        "2026-12-11T14:00:00+00:00"
                    ),
                    "fim": (
                        "2026-12-11T14:01:30+00:00"
                    ),
                    "duracao_segundos": 90,
                    "motivo": "Conexão recusada.",
                }
            ],
        }


def criar_atualizacao(
    chat_id=123456789,
    texto="/status",
    username="administrador",
):
    """Cria uma atualização semelhante à do Telegram."""

    return {
        "update_id": 100,
        "message": {
            "message_id": 10,
            "chat": {
                "id": chat_id,
                "type": "private",
            },
            "from": {
                "id": chat_id,
                "username": username,
                "first_name": "Administrador",
            },
            "text": texto,
        },
    }


class TestBot(unittest.TestCase):
    """Testa as regras do bot do NetSonda."""

    def setUp(self):
        """Cria clientes falsos e o processador."""

        self.telegram = TelegramFalso()
        self.api = ApiFalsa()

        self.processador = ProcessadorBot(
            telegram=self.telegram,
            api=self.api,
            chat_ids_autorizados=frozenset(
                {"123456789"}
            ),
        )

    def test_le_chat_ids_autorizados(self):
        """IDs válidos devem ser normalizados."""

        resultado = ler_chat_ids_autorizados(
            "123, 456, -100789, 123"
        )

        self.assertEqual(
            resultado,
            frozenset(
                {
                    "123",
                    "456",
                    "-100789",
                }
            ),
        )

    def test_carrega_configuracao(self):
        """As variáveis válidas devem gerar configuração."""

        configuracao = carregar_configuracao(
            {
                "TELEGRAM_BOT_TOKEN": "token-teste",
                (
                    "TELEGRAM_CHAT_IDS_AUTORIZADOS"
                ): "123,456",
                "NETSONDA_API_URL": (
                    "http://127.0.0.1:5000/"
                ),
                "NETSONDA_API_KEY": "chave-teste",
            }
        )

        self.assertEqual(
            configuracao.token,
            "token-teste",
        )

        self.assertEqual(
            configuracao.api_url,
            "http://127.0.0.1:5000",
        )

        self.assertEqual(
            configuracao.chat_ids_autorizados,
            frozenset({"123", "456"}),
        )

    def test_rejeita_configuracao_incompleta(self):
        """O bot não deve iniciar sem credenciais."""

        with self.assertRaises(RuntimeError):
            carregar_configuracao({})

    def test_extrai_comando_com_mencao(self):
        """A menção ao nome do bot deve ser removida."""

        comando, argumentos = extrair_comando(
            "/historico@NetSondaBot 20"
        )

        self.assertEqual(
            comando,
            "/historico",
        )

        self.assertEqual(
            argumentos,
            ["20"],
        )

    def test_usuario_nao_autorizado_e_auditado(self):
        """O comando é auditado, mas não respondido."""

        atualizacao = criar_atualizacao(
            chat_id=999999999,
            texto="/status",
            username="intruso",
        )

        self.processador.processar_atualizacao(
            atualizacao
        )

        self.assertEqual(
            len(self.api.auditorias),
            1,
        )

        self.assertFalse(
            self.api.auditorias[0][
                "autorizado"
            ]
        )

        self.assertEqual(
            self.telegram.mensagens,
            [],
        )

    def test_status_autorizado(self):
        """Um administrador pode consultar o status."""

        self.processador.processar_atualizacao(
            criar_atualizacao(
                texto="/status"
            )
        )

        self.assertEqual(
            len(self.api.auditorias),
            1,
        )

        self.assertTrue(
            self.api.auditorias[0][
                "autorizado"
            ]
        )

        self.assertEqual(
            len(self.telegram.mensagens),
            1,
        )

        self.assertIn(
            "STATUS DO NETSONDA",
            self.telegram.mensagens[0]["texto"],
        )

        self.assertIn(
            "Servidor web",
            self.telegram.mensagens[0]["texto"],
        )

    def test_historico_com_limite(self):
        """O limite informado deve ser enviado à API."""

        self.processador.processar_atualizacao(
            criar_atualizacao(
                texto="/historico 20"
            )
        )

        self.assertEqual(
            self.api.limites_consultados,
            [20],
        )

        self.assertIn(
            "HISTÓRICO DE INCIDENTES",
            self.telegram.mensagens[0]["texto"],
        )

    def test_historico_rejeita_limite_invalido(self):
        """O limite deve permanecer entre 1 e 50."""

        self.processador.processar_atualizacao(
            criar_atualizacao(
                texto="/historico 100"
            )
        )

        self.assertEqual(
            self.api.limites_consultados,
            [],
        )

        self.assertIn(
            "entre 1 e 50",
            self.telegram.mensagens[0]["texto"],
        )

    def test_mensagem_comum_e_ignorada(self):
        """Texto sem barra não é considerado comando."""

        self.processador.processar_atualizacao(
            criar_atualizacao(
                texto="Olá, NetSonda"
            )
        )

        self.assertEqual(
            self.api.auditorias,
            [],
        )

        self.assertEqual(
            self.telegram.mensagens,
            [],
        )

    def test_start_mostra_ajuda(self):
        """O comando start deve explicar o bot."""

        self.processador.processar_atualizacao(
            criar_atualizacao(
                texto="/start"
            )
        )

        resposta = self.telegram.mensagens[0][
            "texto"
        ]

        self.assertIn(
            "/status",
            resposta,
        )

        self.assertIn(
            "/historico",
            resposta,
        )

    def test_comando_desconhecido(self):
        """Um comando desconhecido deve mostrar ajuda."""

        self.processador.processar_atualizacao(
            criar_atualizacao(
                texto="/comando_inexistente"
            )
        )

        resposta = self.telegram.mensagens[0][
            "texto"
        ]

        self.assertIn(
            "Comando não reconhecido",
            resposta,
        )

    def test_valida_limite_historico(self):
        """O histórico usa 10 por padrão e aceita até 50."""

        self.assertEqual(
            validar_limite_historico([]),
            10,
        )

        self.assertEqual(
            validar_limite_historico(["50"]),
            50,
        )

        for argumentos in (
            ["0"],
            ["51"],
            ["abc"],
            ["10", "20"],
        ):
            with self.subTest(
                argumentos=argumentos
            ):
                with self.assertRaises(ValueError):
                    validar_limite_historico(
                        list(argumentos)
                    )

    def test_formata_status_vazio(self):
        """A ausência de alvos deve ser informada."""

        mensagem = formatar_status(
            {
                "total": 0,
                "alvos": [],
            }
        )

        self.assertIn(
            "Nenhum alvo",
            mensagem,
        )

    def test_formata_historico_vazio(self):
        """A ausência de incidentes deve ser informada."""

        mensagem = formatar_historico(
            {
                "total": 0,
                "incidentes": [],
            }
        )

        self.assertIn(
            "Nenhum incidente",
            mensagem,
        )


if __name__ == "__main__":
    unittest.main()