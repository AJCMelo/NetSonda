"""Testes da detecção de perda de comunicação das sondas.

Este arquivo não participa da execução normal do NetSonda. Ele é
executado separadamente durante o desenvolvimento ou integração
contínua e utiliza somente um banco SQLite temporário.
"""

from __future__ import annotations

import tempfile
import unittest
from contextlib import closing
from datetime import datetime
from datetime import timedelta
from datetime import timezone
from pathlib import Path

from servidor.banco import conectar
from servidor.banco import inicializar_banco
from servidor.comunicacao_sondas import (
    verificar_comunicacao_sondas,
)
from servidor.incidentes import registrar_resultado


class TestComunicacaoSondas(unittest.TestCase):
    """Testa perda, repetição e retorno da comunicação."""

    def setUp(self):
        """Cria banco, sonda e alvo isolados."""

        self.pasta_temporaria = (
            tempfile.TemporaryDirectory()
        )

        self.caminho_banco = (
            Path(self.pasta_temporaria.name)
            / "teste_comunicacao_sondas.db"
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
                    "SONDA-TESTE",
                    "hash-ficticio",
                    "Sonda do teste de comunicação",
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
                    "Alvo de teste",
                    "tcp",
                    "127.0.0.1",
                    5555,
                ),
            )

            self.alvo_id = cursor.lastrowid
            conexao.commit()

        self.inicio = datetime(
            2026,
            12,
            14,
            12,
            0,
            0,
            tzinfo=timezone.utc,
        )

        registrar_resultado(
            sonda_id=self.sonda_id,
            alvo_id=self.alvo_id,
            sucesso=True,
            latencia_ms=10.0,
            detalhe="Medição inicial",
            instante=self.inicio.isoformat(),
            caminho_banco=self.caminho_banco,
        )

    def tearDown(self):
        """Remove o banco temporário."""

        self.pasta_temporaria.cleanup()

    def contar_incidentes_abertos(
        self,
    ) -> int:
        """Conta os incidentes abertos da sonda de teste."""

        with closing(
            conectar(self.caminho_banco)
        ) as conexao:
            linha = conexao.execute(
                """
                SELECT COUNT(*) AS quantidade
                FROM incidentes_sondas
                WHERE sonda_id = ?
                  AND fim IS NULL
                """,
                (
                    self.sonda_id,
                ),
            ).fetchone()

        return linha["quantidade"]

    def test_nao_abre_antes_do_limite(
        self,
    ):
        """Uma medição com 60 segundos ainda é considerada recente."""

        referencia = (
            self.inicio
            + timedelta(seconds=60)
        )

        eventos = verificar_comunicacao_sondas(
            caminho_banco=self.caminho_banco,
            instante_referencia=referencia,
            limite_segundos=90,
        )

        self.assertEqual(
            eventos,
            [],
        )

        self.assertEqual(
            self.contar_incidentes_abertos(),
            0,
        )

    def test_abre_incidente_depois_do_limite(
        self,
    ):
        """Uma sonda atrasada deve abrir incidente."""

        referencia = (
            self.inicio
            + timedelta(seconds=120)
        )

        eventos = verificar_comunicacao_sondas(
            caminho_banco=self.caminho_banco,
            instante_referencia=referencia,
            limite_segundos=90,
        )

        self.assertEqual(
            len(eventos),
            1,
        )

        self.assertEqual(
            eventos[0]["evento"],
            "perda_comunicacao",
        )

        self.assertEqual(
            eventos[0]["sonda"],
            "SONDA-TESTE",
        )

        self.assertEqual(
            self.contar_incidentes_abertos(),
            1,
        )

    def test_nao_duplica_incidente_aberto(
        self,
    ):
        """Verificações repetidas não devem duplicar o incidente."""

        primeira_referencia = (
            self.inicio
            + timedelta(seconds=120)
        )

        segunda_referencia = (
            self.inicio
            + timedelta(seconds=180)
        )

        primeiro_resultado = verificar_comunicacao_sondas(
            caminho_banco=self.caminho_banco,
            instante_referencia=primeira_referencia,
            limite_segundos=90,
        )

        segundo_resultado = verificar_comunicacao_sondas(
            caminho_banco=self.caminho_banco,
            instante_referencia=segunda_referencia,
            limite_segundos=90,
        )

        self.assertEqual(
            len(primeiro_resultado),
            1,
        )

        self.assertEqual(
            segundo_resultado,
            [],
        )

        self.assertEqual(
            self.contar_incidentes_abertos(),
            1,
        )

    def test_encerra_quando_comunicacao_retorna(
        self,
    ):
        """Nova medição deve encerrar a perda de comunicação."""

        referencia_falha = (
            self.inicio
            + timedelta(seconds=120)
        )

        verificar_comunicacao_sondas(
            caminho_banco=self.caminho_banco,
            instante_referencia=referencia_falha,
            limite_segundos=90,
        )

        retorno = (
            self.inicio
            + timedelta(seconds=200)
        )

        registrar_resultado(
            sonda_id=self.sonda_id,
            alvo_id=self.alvo_id,
            sucesso=True,
            latencia_ms=8.0,
            detalhe="Comunicação recuperada",
            instante=retorno.isoformat(),
            caminho_banco=self.caminho_banco,
        )

        eventos = verificar_comunicacao_sondas(
            caminho_banco=self.caminho_banco,
            instante_referencia=(
                retorno
                + timedelta(seconds=10)
            ),
            limite_segundos=90,
        )

        self.assertEqual(
            len(eventos),
            1,
        )

        self.assertEqual(
            eventos[0]["evento"],
            "comunicacao_restabelecida",
        )

        self.assertEqual(
            eventos[0]["duracao_segundos"],
            110.0,
        )

        self.assertEqual(
            self.contar_incidentes_abertos(),
            0,
        )

    def test_sonda_sem_nenhuma_medicao_nao_alerta(
        self,
    ):
        """Uma sonda nunca utilizada permanece desconhecida."""

        with closing(
            conectar(self.caminho_banco)
        ) as conexao:
            conexao.execute(
                """
                INSERT INTO sondas (
                    identificador,
                    token_hash,
                    descricao
                )
                VALUES (?, ?, ?)
                """,
                (
                    "SONDA-NOVA",
                    "outro-hash",
                    "Nunca enviou medições",
                ),
            )

            conexao.commit()

        eventos = verificar_comunicacao_sondas(
            caminho_banco=self.caminho_banco,
            instante_referencia=(
                self.inicio
                + timedelta(hours=1)
            ),
            limite_segundos=90,
        )

        # A SONDA-TESTE gera uma perda, mas a SONDA-NOVA não deve
        # aparecer entre os eventos porque nunca enviou medição.
        sondas_com_evento = {
            evento["sonda"]
            for evento in eventos
        }

        self.assertIn(
            "SONDA-TESTE",
            sondas_com_evento,
        )

        self.assertNotIn(
            "SONDA-NOVA",
            sondas_com_evento,
        )


if __name__ == "__main__":
    unittest.main()