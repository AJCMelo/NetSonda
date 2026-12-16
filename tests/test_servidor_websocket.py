"""Testes do servidor WebSocket do NetSonda.

Os testes utilizam um banco SQLite temporário e não alteram o banco
real localizado em dados/netsonda.db.

Este arquivo não participa da execução normal do NetSonda. Ele é
executado separadamente pelo desenvolvedor, professor ou ferramenta
de integração contínua para verificar o comportamento do sistema.
"""

from __future__ import annotations

import json
import tempfile
import unittest
from contextlib import closing
from datetime import datetime
from datetime import timezone
from pathlib import Path

from servidor.banco import conectar
from servidor.banco import inicializar_banco
from servidor.incidentes import registrar_resultado
from servidor.servidor_websocket import ServidorWebSocket
from servidor.servidor_websocket import consultar_historico_latencias
from servidor.servidor_websocket import montar_snapshot
from servidor.servidor_websocket import serializar_snapshot


class TestServidorWebSocket(unittest.TestCase):
    """Testa a montagem dos dados enviados ao painel."""

    def setUp(self):
        """Cria um banco isolado para cada teste."""

        self.pasta_temporaria = (
            tempfile.TemporaryDirectory()
        )

        self.caminho_banco = (
            Path(self.pasta_temporaria.name)
            / "teste_websocket.db"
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
                    descricao,
                    ativa
                )
                VALUES (?, ?, ?, 1)
                """,
                (
                    "SONDA-WS",
                    "hash-ficticio",
                    "Sonda dos testes WebSocket",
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
                    "Servidor WebSocket de teste",
                    "tcp",
                    "127.0.0.1",
                    5555,
                ),
            )

            self.alvo_id = cursor.lastrowid
            conexao.commit()

    def tearDown(self):
        """Remove o banco temporário ao final do teste."""

        self.pasta_temporaria.cleanup()

    def registrar_medicao(
        self,
        sucesso: bool,
        detalhe: str,
    ) -> None:
        """Registra uma medição recente no banco temporário."""

        registrar_resultado(
            sonda_id=self.sonda_id,
            alvo_id=self.alvo_id,
            sucesso=sucesso,
            latencia_ms=12.5,
            detalhe=detalhe,
            instante=datetime.now(
                timezone.utc
            ).isoformat(),
            caminho_banco=self.caminho_banco,
        )

    def test_snapshot_sem_medicao_retorna_desconhecido(
        self,
    ):
        """Alvo nunca medido deve aparecer como desconhecido."""

        snapshot = montar_snapshot(
            caminho_banco=self.caminho_banco
        )

        self.assertEqual(
            snapshot["tipo_mensagem"],
            "snapshot",
        )

        self.assertEqual(
            snapshot["resumo"]["total_alvos"],
            1,
        )

        self.assertEqual(
            snapshot["resumo"]["desconhecido"],
            1,
        )

        self.assertEqual(
            snapshot["resumo"]["online"],
            0,
        )

        self.assertEqual(
            snapshot["alvos"][0]["estado"],
            "desconhecido",
        )

    def test_snapshot_contabiliza_alvo_online(
        self,
    ):
        """Medição recente bem-sucedida deve aparecer online."""

        self.registrar_medicao(
            sucesso=True,
            detalhe="Conexão estabelecida.",
        )

        snapshot = montar_snapshot(
            caminho_banco=self.caminho_banco
        )

        self.assertEqual(
            snapshot["resumo"]["online"],
            1,
        )

        self.assertEqual(
            snapshot["resumo"]["offline"],
            0,
        )

        self.assertEqual(
            snapshot["alvos"][0]["estado"],
            "online",
        )

        self.assertEqual(
            snapshot["alvos"][0]["latencia_ms"],
            12.5,
        )

        self.assertEqual(
            snapshot["sondas"][0][
                "estado_comunicacao"
            ],
            "online",
        )

        self.assertEqual(
            snapshot["historico_latencias"][0][
                "pontos"
            ][0]["latencia_ms"],
            12.5,
        )

    def test_historico_latencias_respeita_limite_e_ordem(
        self,
    ):
        """O gráfico deve receber somente os pontos mais recentes."""

        with closing(
            conectar(self.caminho_banco)
        ) as conexao:
            for indice in range(5):
                conexao.execute(
                    """
                    INSERT INTO medicoes (
                        sonda_id,
                        alvo_id,
                        sucesso,
                        latencia_ms,
                        instante,
                        detalhe
                    )
                    VALUES (?, ?, 1, ?, ?, ?)
                    """,
                    (
                        self.sonda_id,
                        self.alvo_id,
                        float(indice),
                        f"2026-12-15T10:00:0{indice}+00:00",
                        "Medição do gráfico.",
                    ),
                )
            conexao.commit()

        historicos = consultar_historico_latencias(
            limite_por_alvo=3,
            caminho_banco=self.caminho_banco,
        )

        self.assertEqual(
            [
                ponto["latencia_ms"]
                for ponto in historicos[0]["pontos"]
            ],
            [2.0, 3.0, 4.0],
        )

        self.assertEqual(
            historicos[0]["alvo_id"],
            self.alvo_id,
        )

    def test_historico_latencias_rejeita_limite_invalido(
        self,
    ):
        """O limite de pontos precisa ser inteiro e positivo."""

        with self.assertRaises(ValueError):
            consultar_historico_latencias(
                limite_por_alvo=0,
                caminho_banco=self.caminho_banco,
            )

    def test_snapshot_contabiliza_alvo_offline(
        self,
    ):
        """Falha recente deve aparecer como alvo offline."""

        self.registrar_medicao(
            sucesso=False,
            detalhe="Serviço indisponível.",
        )

        snapshot = montar_snapshot(
            caminho_banco=self.caminho_banco
        )

        self.assertEqual(
            snapshot["resumo"]["offline"],
            1,
        )

        self.assertEqual(
            snapshot["resumo"]["online"],
            0,
        )

        self.assertEqual(
            snapshot["resumo"][
                "incidentes_abertos"
            ],
            1,
        )

        self.assertEqual(
            snapshot["alvos"][0]["estado"],
            "offline",
        )

    def test_snapshot_inclui_incidente_de_comunicacao(
        self,
    ):
        """Perda da sonda deve aparecer no snapshot."""

        ultima_medicao = datetime.now(
            timezone.utc
        ).isoformat()

        with closing(
            conectar(self.caminho_banco)
        ) as conexao:
            cursor = conexao.execute(
                """
                INSERT INTO incidentes_sondas (
                    sonda_id,
                    inicio,
                    ultima_medicao,
                    motivo
                )
                VALUES (?, ?, ?, ?)
                """,
                (
                    self.sonda_id,
                    ultima_medicao,
                    ultima_medicao,
                    (
                        "A sonda deixou de enviar "
                        "medições por mais de 90 segundos."
                    ),
                ),
            )

            incidente_id = cursor.lastrowid
            conexao.commit()

        snapshot = montar_snapshot(
            caminho_banco=self.caminho_banco
        )

        self.assertEqual(
            snapshot["resumo"][
                "sondas_sem_comunicacao"
            ],
            1,
        )

        self.assertEqual(
            len(snapshot["incidentes_sondas"]),
            1,
        )

        incidente = snapshot[
            "incidentes_sondas"
        ][0]

        self.assertEqual(
            incidente["incidente_sonda_id"],
            incidente_id,
        )

        self.assertTrue(
            incidente["aberto"]
        )

        self.assertEqual(
            snapshot["sondas"][0][
                "estado_comunicacao"
            ],
            "sem_comunicacao",
        )

        self.assertEqual(
            snapshot["sondas"][0][
                "incidente_comunicacao_aberto"
            ],
            incidente_id,
        )

    def test_serializacao_preserva_acentos(
        self,
    ):
        """O JSON deve preservar textos em português."""

        snapshot = {
            "tipo_mensagem": "snapshot",
            "detalhe": "Comunicação restabelecida",
        }

        mensagem = serializar_snapshot(
            snapshot
        )

        self.assertIn(
            "Comunicação",
            mensagem,
        )

        dados = json.loads(
            mensagem
        )

        self.assertEqual(
            dados["detalhe"],
            "Comunicação restabelecida",
        )

    def test_servidor_rejeita_configuracao_invalida(
        self,
    ):
        """Portas e intervalos inválidos devem ser recusados."""

        with self.assertRaises(ValueError):
            ServidorWebSocket(
                porta=0
            )

        with self.assertRaises(ValueError):
            ServidorWebSocket(
                porta=70000
            )

        with self.assertRaises(ValueError):
            ServidorWebSocket(
                intervalo_segundos=0
            )

        with self.assertRaises(ValueError):
            ServidorWebSocket(
                host=""
            )

    def test_instancia_cria_snapshot(
        self,
    ):
        """A classe deve montar o snapshot do banco configurado."""

        self.registrar_medicao(
            sucesso=True,
            detalhe="Serviço funcionando.",
        )

        servidor = ServidorWebSocket(
            caminho_banco=self.caminho_banco,
            intervalo_segundos=1,
        )

        snapshot = servidor.criar_snapshot()

        self.assertEqual(
            snapshot["resumo"]["total_sondas"],
            1,
        )

        self.assertEqual(
            snapshot["resumo"]["total_alvos"],
            1,
        )

        self.assertEqual(
            snapshot["alvos"][0]["sonda"],
            "SONDA-WS",
        )


if __name__ == "__main__":
    unittest.main()
