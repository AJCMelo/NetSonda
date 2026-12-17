"""Testes da fila persistente de comandos remotos."""

import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from servidor.banco import conectar
from servidor.banco import inicializar_banco
from servidor.comandos_sondas import concluir_comando
from servidor.comandos_sondas import enfileirar_comando
from servidor.comandos_sondas import obter_proximo_comando


class TestComandosSondas(unittest.TestCase):
    """Valida enfileiramento, entrega e confirmação."""

    def setUp(self):
        self.pasta = tempfile.TemporaryDirectory()
        self.banco = Path(self.pasta.name) / "comandos.db"
        inicializar_banco(self.banco)

        with closing(conectar(self.banco)) as conexao:
            cursor = conexao.execute(
                """
                INSERT INTO sondas (identificador, token_hash, descricao)
                VALUES ('BITDOG-TESTE', 'hash', 'Placa de teste')
                """
            )
            self.sonda_id = cursor.lastrowid
            conexao.execute(
                """
                INSERT INTO alvos (sonda_id, nome, tipo, host, porta)
                VALUES (?, 'Servidor', 'tcp', '127.0.0.1', 5555)
                """,
                (self.sonda_id,),
            )
            conexao.execute(
                """
                INSERT INTO medicoes (sonda_id, alvo_id, sucesso)
                VALUES (?, 1, 1)
                """,
                (self.sonda_id,),
            )
            conexao.commit()

    def tearDown(self):
        self.pasta.cleanup()

    def test_enfileira_entrega_e_conclui(self):
        criado = enfileirar_comando(
            tipo="intervalo",
            parametros={"segundos": 60},
            caminho_banco=self.banco,
        )
        comando = obter_proximo_comando(
            self.sonda_id,
            caminho_banco=self.banco,
        )

        self.assertEqual(comando["comando_id"], criado["comando_id"])
        self.assertEqual(comando["parametros"]["segundos"], 60)

        concluir_comando(
            self.sonda_id,
            comando["comando_id"],
            True,
            "Intervalo alterado.",
            caminho_banco=self.banco,
        )

        self.assertIsNone(
            obter_proximo_comando(
                self.sonda_id,
                caminho_banco=self.banco,
            )
        )

    def test_rejeita_tipo_desconhecido(self):
        with self.assertRaises(ValueError):
            enfileirar_comando(
                tipo="executar_shell",
                caminho_banco=self.banco,
            )

    def test_remocao_concluida_desativa_alvo(self):
        criado = enfileirar_comando(
            tipo="alvo_del",
            parametros={"nome": "Servidor"},
            caminho_banco=self.banco,
        )
        obter_proximo_comando(self.sonda_id, caminho_banco=self.banco)
        concluir_comando(
            self.sonda_id,
            criado["comando_id"],
            True,
            "Removido.",
            caminho_banco=self.banco,
        )

        with closing(conectar(self.banco)) as conexao:
            ativo = conexao.execute(
                "SELECT ativo FROM alvos WHERE nome = 'Servidor'"
            ).fetchone()[0]

        self.assertEqual(ativo, 0)

    def test_remocao_concluida_encerra_incidente_aberto(self):
        with closing(conectar(self.banco)) as conexao:
            conexao.execute(
                """
                INSERT INTO incidentes (
                    sonda_id,
                    alvo_id,
                    inicio,
                    motivo
                )
                VALUES (
                    ?,
                    1,
                    '2026-12-17T12:00:00+00:00',
                    'Falha TCP: [Errno 110] ETIMEDOUT'
                )
                """,
                (self.sonda_id,),
            )
            conexao.commit()

        criado = enfileirar_comando(
            tipo="alvo_del",
            parametros={"nome": "Servidor"},
            caminho_banco=self.banco,
        )
        obter_proximo_comando(
            self.sonda_id,
            caminho_banco=self.banco,
        )
        concluir_comando(
            self.sonda_id,
            criado["comando_id"],
            True,
            "Removido.",
            caminho_banco=self.banco,
        )

        with closing(conectar(self.banco)) as conexao:
            alvo = conexao.execute(
                "SELECT ativo FROM alvos WHERE nome = 'Servidor'"
            ).fetchone()
            incidente = conexao.execute(
                """
                SELECT fim, duracao_segundos
                FROM incidentes
                WHERE alvo_id = 1
                """
            ).fetchone()

        self.assertEqual(alvo["ativo"], 0)
        self.assertIsNotNone(incidente["fim"])
        self.assertIsNotNone(incidente["duracao_segundos"])
        self.assertGreaterEqual(incidente["duracao_segundos"], 0)

    def test_remocao_com_falha_nao_desativa_nem_encerra_incidente(self):
        with closing(conectar(self.banco)) as conexao:
            conexao.execute(
                """
                INSERT INTO incidentes (
                    sonda_id,
                    alvo_id,
                    inicio,
                    motivo
                )
                VALUES (
                    ?,
                    1,
                    '2026-12-17T12:00:00+00:00',
                    'Falha TCP: [Errno 110] ETIMEDOUT'
                )
                """,
                (self.sonda_id,),
            )
            conexao.commit()

        criado = enfileirar_comando(
            tipo="alvo_del",
            parametros={"nome": "Servidor"},
            caminho_banco=self.banco,
        )
        obter_proximo_comando(
            self.sonda_id,
            caminho_banco=self.banco,
        )
        concluir_comando(
            self.sonda_id,
            criado["comando_id"],
            False,
            "Falha ao remover.",
            caminho_banco=self.banco,
        )

        with closing(conectar(self.banco)) as conexao:
            alvo = conexao.execute(
                "SELECT ativo FROM alvos WHERE nome = 'Servidor'"
            ).fetchone()
            incidente = conexao.execute(
                """
                SELECT fim, duracao_segundos
                FROM incidentes
                WHERE alvo_id = 1
                """
            ).fetchone()

        self.assertEqual(alvo["ativo"], 1)
        self.assertIsNone(incidente["fim"])
        self.assertIsNone(incidente["duracao_segundos"])


if __name__ == "__main__":
    unittest.main()
