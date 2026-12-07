"""Testes do registro de medições e controle de incidentes."""

import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from servidor.banco import conectar
from servidor.banco import inicializar_banco
from servidor.incidentes import registrar_resultado


class TestIncidentes(unittest.TestCase):
    """Verifica a abertura e o encerramento de incidentes."""

    def setUp(self):
        """Cria um banco temporário com uma sonda e um alvo."""

        self.pasta_temporaria = tempfile.TemporaryDirectory()

        self.banco = (
            Path(self.pasta_temporaria.name)
            / "teste_incidentes.db"
        )

        inicializar_banco(self.banco)

        with closing(conectar(self.banco)) as conexao:
            self.sonda_id = conexao.execute(
                """
                INSERT INTO sondas (
                    identificador,
                    token_hash,
                    descricao
                )
                VALUES (?, ?, ?)
                """,
                (
                    "LAB1",
                    "hash-de-teste",
                    "BitDogLab do laboratório 1",
                ),
            ).lastrowid

            self.alvo_id = conexao.execute(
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
                    "Servidor web",
                    "tcp",
                    "127.0.0.1",
                    8000,
                ),
            ).lastrowid

            conexao.commit()

    def tearDown(self):
        """Remove o banco temporário depois de cada teste."""

        self.pasta_temporaria.cleanup()

    def contar_registros(self, tabela):
        """Retorna a quantidade de registros de uma tabela."""

        tabelas_permitidas = {
            "medicoes",
            "incidentes",
        }

        if tabela not in tabelas_permitidas:
            raise ValueError(
                "Tabela não permitida no teste."
            )

        with closing(conectar(self.banco)) as conexao:
            resultado = conexao.execute(
                f"SELECT COUNT(*) FROM {tabela}"
            ).fetchone()

            return resultado[0]

    def buscar_incidente(self):
        """Retorna o primeiro incidente do banco de teste."""

        with closing(conectar(self.banco)) as conexao:
            return conexao.execute(
                """
                SELECT
                    id,
                    inicio,
                    fim,
                    duracao_segundos,
                    motivo
                FROM incidentes
                ORDER BY id
                LIMIT 1
                """
            ).fetchone()

    def test_falha_abre_incidente(self):
        """A primeira falha deve abrir um incidente."""

        resultado = registrar_resultado(
            sonda_id=self.sonda_id,
            alvo_id=self.alvo_id,
            sucesso=False,
            detalhe="Conexão recusada",
            instante="2026-12-07T12:00:00+00:00",
            caminho_banco=self.banco,
        )

        self.assertEqual(
            resultado["evento"],
            "queda",
        )

        self.assertIsNotNone(
            resultado["incidente_id"]
        )

        self.assertEqual(
            self.contar_registros("medicoes"),
            1,
        )

        self.assertEqual(
            self.contar_registros("incidentes"),
            1,
        )

        incidente = self.buscar_incidente()

        self.assertEqual(
            incidente["motivo"],
            "Conexão recusada",
        )

        self.assertIsNone(
            incidente["fim"]
        )

        self.assertIsNone(
            incidente["duracao_segundos"]
        )

    def test_falhas_consecutivas_nao_duplicam_incidente(self):
        """Falhas seguidas devem manter um único incidente."""

        primeiro = registrar_resultado(
            sonda_id=self.sonda_id,
            alvo_id=self.alvo_id,
            sucesso=False,
            detalhe="Tempo esgotado",
            instante="2026-12-07T12:00:00+00:00",
            caminho_banco=self.banco,
        )

        segundo = registrar_resultado(
            sonda_id=self.sonda_id,
            alvo_id=self.alvo_id,
            sucesso=False,
            detalhe="Tempo esgotado novamente",
            instante="2026-12-07T12:00:30+00:00",
            caminho_banco=self.banco,
        )

        self.assertEqual(
            primeiro["evento"],
            "queda",
        )

        self.assertIsNone(
            segundo["evento"]
        )

        self.assertEqual(
            self.contar_registros("medicoes"),
            2,
        )

        self.assertEqual(
            self.contar_registros("incidentes"),
            1,
        )

    def test_retorno_encerra_incidente_e_calcula_duracao(self):
        """O retorno deve encerrar a queda e calcular sua duração."""

        registrar_resultado(
            sonda_id=self.sonda_id,
            alvo_id=self.alvo_id,
            sucesso=False,
            detalhe="Serviço indisponível",
            instante="2026-12-07T12:00:00+00:00",
            caminho_banco=self.banco,
        )

        resultado = registrar_resultado(
            sonda_id=self.sonda_id,
            alvo_id=self.alvo_id,
            sucesso=True,
            latencia_ms=15.5,
            detalhe="Serviço normalizado",
            instante="2026-12-07T12:02:30+00:00",
            caminho_banco=self.banco,
        )

        self.assertEqual(
            resultado["evento"],
            "retorno",
        )

        incidente = self.buscar_incidente()

        self.assertEqual(
            incidente["fim"],
            "2026-12-07T12:02:30+00:00",
        )

        # De 12:00:00 até 12:02:30 são 150 segundos.
        self.assertEqual(
            incidente["duracao_segundos"],
            150.0,
        )

        self.assertEqual(
            self.contar_registros("medicoes"),
            2,
        )

    def test_resultado_ok_sem_falha_nao_abre_incidente(self):
        """Uma medição normal não deve criar incidente."""

        resultado = registrar_resultado(
            sonda_id=self.sonda_id,
            alvo_id=self.alvo_id,
            sucesso=True,
            latencia_ms=8.2,
            codigo_resposta=200,
            detalhe="Serviço disponível",
            instante="2026-12-07T12:00:00+00:00",
            caminho_banco=self.banco,
        )

        self.assertIsNone(
            resultado["evento"]
        )

        self.assertEqual(
            self.contar_registros("medicoes"),
            1,
        )

        self.assertEqual(
            self.contar_registros("incidentes"),
            0,
        )

    def test_rejeita_identificadores_invalidos(self):
        """IDs devem ser números inteiros positivos."""

        with self.assertRaises(ValueError):
            registrar_resultado(
                sonda_id=0,
                alvo_id=self.alvo_id,
                sucesso=True,
                caminho_banco=self.banco,
            )

        with self.assertRaises(ValueError):
            registrar_resultado(
                sonda_id=self.sonda_id,
                alvo_id=-1,
                sucesso=True,
                caminho_banco=self.banco,
            )

    def test_rejeita_alvo_que_nao_pertence_a_sonda(self):
        """A sonda não pode enviar resultado para alvo de outra sonda."""

        with closing(conectar(self.banco)) as conexao:
            outra_sonda_id = conexao.execute(
                """
                INSERT INTO sondas (
                    identificador,
                    token_hash
                )
                VALUES (?, ?)
                """,
                (
                    "LAB2",
                    "outro-hash",
                ),
            ).lastrowid

            conexao.commit()

        with self.assertRaises(ValueError):
            registrar_resultado(
                sonda_id=outra_sonda_id,
                alvo_id=self.alvo_id,
                sucesso=True,
                caminho_banco=self.banco,
            )


if __name__ == "__main__":
    unittest.main()