"""Testes automatizados da API REST do NetSonda.

Os testes utilizam um banco SQLite temporário. O banco real localizado
em dados/netsonda.db não é alterado durante esta execução.

Este arquivo não participa da execução normal do NetSonda. Ele é
executado separadamente pelo desenvolvedor, professor ou ferramenta
de integração contínua.
"""

from __future__ import annotations

import tempfile
import unittest
from contextlib import closing
from datetime import datetime
from datetime import timedelta
from datetime import timezone
from pathlib import Path

from servidor.api import calcular_disponibilidade_alvo
from servidor.api import consultar_status
from servidor.api import criar_app
from servidor.banco import conectar
from servidor.banco import inicializar_banco
from servidor.incidentes import registrar_resultado


class TestApi(unittest.TestCase):
    """Testa as rotas e os cálculos da API REST."""

    def setUp(self):
        """Cria um banco isolado antes de cada teste."""

        self.pasta_temporaria = (
            tempfile.TemporaryDirectory()
        )

        self.caminho_banco = (
            Path(self.pasta_temporaria.name)
            / "teste_api.db"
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
                    "LAB-TESTE",
                    "hash-ficticio",
                    "Sonda utilizada nos testes da API",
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
                    porta,
                    ativo
                )
                VALUES (?, ?, ?, ?, ?, 1)
                """,
                (
                    self.sonda_id,
                    "Servidor de teste",
                    "tcp",
                    "127.0.0.1",
                    5555,
                ),
            )

            self.alvo_id = cursor.lastrowid

            conexao.commit()

        self.app = criar_app(
            self.caminho_banco
        )

        self.app.config["TESTING"] = True

        self.cliente = (
            self.app.test_client()
        )

    def tearDown(self):
        """Remove o banco temporário depois de cada teste."""

        self.pasta_temporaria.cleanup()

    def registrar_medicao(
        self,
        sucesso: bool,
        instante: str,
        detalhe: str,
        latencia_ms: float | None = None,
    ):
        """Registra uma medição no banco temporário."""

        return registrar_resultado(
            sonda_id=self.sonda_id,
            alvo_id=self.alvo_id,
            sucesso=sucesso,
            latencia_ms=latencia_ms,
            detalhe=detalhe,
            instante=instante,
            caminho_banco=self.caminho_banco,
        )

    def test_status_medicao_antiga_retorna_sem_comunicacao(
        self,
    ):
        """Uma medição atrasada não deve aparecer como online."""

        referencia = datetime(
            2026,
            12,
            14,
            18,
            0,
            0,
            tzinfo=timezone.utc,
        )

        instante_antigo = (
            referencia
            - timedelta(minutes=5)
        ).isoformat()

        self.registrar_medicao(
            sucesso=True,
            instante=instante_antigo,
            detalhe="Último resultado conhecido",
            latencia_ms=10.0,
        )

        alvos = consultar_status(
            caminho_banco=self.caminho_banco,
            instante_referencia=referencia,
            limite_sem_comunicacao_segundos=90,
        )

        self.assertEqual(
            len(alvos),
            1,
        )

        alvo = alvos[0]

        self.assertEqual(
            alvo["estado"],
            "sem_comunicacao",
        )

        # O último resultado recebido foi bem-sucedido, mas está antigo.
        self.assertTrue(
            alvo["sucesso"]
        )

        self.assertEqual(
            alvo["idade_medicao_segundos"],
            300.0,
        )

        self.assertEqual(
            alvo[
                "limite_sem_comunicacao_segundos"
            ],
            90,
        )

    def test_status_sem_medicao_retorna_desconhecido(
        self,
    ):
        """Um alvo nunca testado deve possuir estado desconhecido."""

        resposta = self.cliente.get(
            "/api/status"
        )

        self.assertEqual(
            resposta.status_code,
            200,
        )

        dados = resposta.get_json()

        self.assertEqual(
            dados["total"],
            1,
        )

        alvo = dados["alvos"][0]

        self.assertEqual(
            alvo["estado"],
            "desconhecido",
        )

        self.assertIsNone(
            alvo["sucesso"]
        )

        self.assertIsNone(
            alvo["instante"]
        )

        self.assertIsNone(
            alvo["idade_medicao_segundos"]
        )

    def test_status_retorna_ultima_medicao(
        self,
    ):
        """A rota deve mostrar a medição mais recente do alvo."""

        primeira = (
            datetime.now(timezone.utc)
            - timedelta(seconds=60)
        ).isoformat()

        segunda = (
            datetime.now(timezone.utc)
            - timedelta(seconds=10)
        ).isoformat()

        self.registrar_medicao(
            sucesso=False,
            instante=primeira,
            detalhe="Falha simulada",
        )

        self.registrar_medicao(
            sucesso=True,
            instante=segunda,
            detalhe="Serviço recuperado",
            latencia_ms=12.5,
        )

        resposta = self.cliente.get(
            "/api/status"
        )

        dados = resposta.get_json()
        alvo = dados["alvos"][0]

        self.assertEqual(
            resposta.status_code,
            200,
        )

        self.assertEqual(
            alvo["estado"],
            "online",
        )

        self.assertTrue(
            alvo["sucesso"]
        )

        self.assertEqual(
            alvo["detalhe"],
            "Serviço recuperado",
        )

        self.assertEqual(
            alvo["latencia_ms"],
            12.5,
        )

        self.assertIsNotNone(
            alvo["idade_medicao_segundos"]
        )

        self.assertLess(
            alvo["idade_medicao_segundos"],
            90,
        )

    def test_incidentes_retorna_queda_encerrada(
        self,
    ):
        """Uma falha seguida de retorno deve aparecer no histórico."""

        inicio = (
            datetime.now(timezone.utc)
            - timedelta(minutes=2)
        )

        fim = inicio + timedelta(
            seconds=60
        )

        self.registrar_medicao(
            sucesso=False,
            instante=inicio.isoformat(),
            detalhe="Serviço indisponível",
        )

        self.registrar_medicao(
            sucesso=True,
            instante=fim.isoformat(),
            detalhe="Serviço recuperado",
            latencia_ms=8.0,
        )

        resposta = self.cliente.get(
            "/api/incidentes"
        )

        dados = resposta.get_json()

        self.assertEqual(
            resposta.status_code,
            200,
        )

        self.assertEqual(
            dados["total"],
            1,
        )

        incidente = dados[
            "incidentes"
        ][0]

        self.assertFalse(
            incidente["aberto"]
        )

        self.assertEqual(
            incidente["alvo"],
            "Servidor de teste",
        )

        self.assertAlmostEqual(
            incidente["duracao_segundos"],
            60.0,
            places=2,
        )

    def test_incidentes_valida_limite(
        self,
    ):
        """O limite deve ser um número inteiro positivo."""

        resposta_zero = self.cliente.get(
            "/api/incidentes?limite=0"
        )

        resposta_texto = self.cliente.get(
            "/api/incidentes?limite=abc"
        )

        resposta_excessiva = self.cliente.get(
            "/api/incidentes?limite=1001"
        )

        self.assertEqual(
            resposta_zero.status_code,
            400,
        )

        self.assertEqual(
            resposta_texto.status_code,
            400,
        )

        self.assertEqual(
            resposta_excessiva.status_code,
            400,
        )

    def test_disponibilidade_calcula_cinquenta_por_cento(
        self,
    ):
        """Metade do período online deve resultar em 50%."""

        inicio = datetime(
            2026,
            12,
            8,
            10,
            0,
            0,
            tzinfo=timezone.utc,
        )

        fim = inicio + timedelta(
            hours=2
        )

        medicoes = [
            {
                "instante": inicio.isoformat(),
                "sucesso": 1,
            },
            {
                "instante": (
                    inicio
                    + timedelta(hours=1)
                ).isoformat(),
                "sucesso": 0,
            },
        ]

        resultado = calcular_disponibilidade_alvo(
            medicoes=medicoes,
            inicio_periodo=inicio,
            fim_periodo=fim,
        )

        self.assertEqual(
            resultado[
                "disponibilidade_percentual"
            ],
            50.0,
        )

        self.assertEqual(
            resultado["estado_periodo"],
            "calculado",
        )

        self.assertEqual(
            resultado["segundos_monitorados"],
            7200.0,
        )

        self.assertEqual(
            resultado["segundos_online"],
            3600.0,
        )

        self.assertEqual(
            resultado["total_medicoes"],
            2,
        )

    def test_disponibilidade_sem_medicao_no_periodo(
        self,
    ) -> None:
        """Uma medição antiga não deve produzir 100% indevido."""

        inicio = datetime(
            2026,
            12,
            10,
            12,
            0,
            0,
            tzinfo=timezone.utc,
        )

        fim = inicio + timedelta(
            days=1
        )

        medicoes = [
            {
                "instante": (
                    inicio
                    - timedelta(hours=1)
                ).isoformat(),
                "sucesso": 1,
            }
        ]

        resultado = calcular_disponibilidade_alvo(
            medicoes=medicoes,
            inicio_periodo=inicio,
            fim_periodo=fim,
        )

        self.assertIsNone(
            resultado[
                "disponibilidade_percentual"
            ]
        )

        self.assertEqual(
            resultado["estado_periodo"],
            "sem_dados",
        )

        self.assertEqual(
            resultado["total_medicoes"],
            0,
        )

        self.assertEqual(
            resultado["segundos_monitorados"],
            0.0,
        )

        self.assertEqual(
            resultado["segundos_online"],
            0.0,
        )

    def test_disponibilidade_rejeita_dias_invalidos(
        self,
    ):
        """O parâmetro dias precisa ser inteiro e positivo."""

        respostas_invalidas = [
            self.cliente.get(
                "/api/disponibilidade?dias=0"
            ),
            self.cliente.get(
                "/api/disponibilidade?dias=-1"
            ),
            self.cliente.get(
                "/api/disponibilidade?dias=abc"
            ),
            self.cliente.get(
                "/api/disponibilidade?dias=3651"
            ),
        ]

        for resposta in respostas_invalidas:
            with self.subTest(
                resposta=resposta
            ):
                self.assertEqual(
                    resposta.status_code,
                    400,
                )

                dados = resposta.get_json()

                self.assertEqual(
                    dados["codigo"],
                    400,
                )

    def test_respostas_impedem_cache(
        self,
    ):
        """As respostas não devem ser armazenadas pelo navegador."""

        resposta = self.cliente.get(
            "/api/status"
        )

        cache_control = (
            resposta.headers.get(
                "Cache-Control"
            )
        )

        self.assertIn(
            "no-store",
            cache_control,
        )

    def test_rota_inexistente_retorna_json(
        self,
    ):
        """Rotas inexistentes devem retornar erro JSON 404."""

        resposta = self.cliente.get(
            "/api/rota-inexistente"
        )

        dados = resposta.get_json()

        self.assertEqual(
            resposta.status_code,
            404,
        )

        self.assertEqual(
            dados["codigo"],
            404,
        )

        self.assertEqual(
            dados["erro"],
            "Rota não encontrada.",
        )


if __name__ == "__main__":
    unittest.main()