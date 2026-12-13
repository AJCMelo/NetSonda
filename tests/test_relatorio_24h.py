"""Testes do relatório de disponibilidade das últimas 24 horas.

Este arquivo não participa da execução normal do NetSonda. Ele é
executado separadamente pelo desenvolvedor, professor ou ferramenta
de integração contínua para verificar o comportamento do relatório.
"""

from __future__ import annotations

import csv
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import Mock
from unittest.mock import patch

from scripts.relatorio_24h import criar_caminho_saida
from scripts.relatorio_24h import gerar_relatorio
from scripts.relatorio_24h import obter_disponibilidade
from scripts.relatorio_24h import salvar_csv


class TestRelatorio24h(unittest.TestCase):
    """Testes automatizados do relatório diário."""

    @patch("scripts.relatorio_24h.requests.get")
    def test_consulta_disponibilidade_de_um_dia(
        self,
        requisicao_get: Mock,
    ) -> None:
        """A consulta deve solicitar exatamente um dia."""

        resposta = Mock()

        resposta.json.return_value = {
            "dias": 1,
            "total": 1,
            "alvos": [
                {
                    "sonda": "LAB1",
                    "alvo": "API local",
                    "tipo": "http",
                    "estado_periodo": "calculado",
                    "disponibilidade_percentual": 99.5,
                }
            ],
        }

        requisicao_get.return_value = resposta

        alvos = obter_disponibilidade(
            "http://127.0.0.1:5000/"
        )

        self.assertEqual(
            len(alvos),
            1,
        )

        self.assertEqual(
            alvos[0]["alvo"],
            "API local",
        )

        requisicao_get.assert_called_once_with(
            "http://127.0.0.1:5000/api/disponibilidade",
            params={"dias": 1},
            timeout=15,
        )

        resposta.raise_for_status.assert_called_once_with()

    def test_cria_nome_padronizado(self) -> None:
        """O nome deve conter a data e a hora da execução."""

        instante = datetime(
            2026,
            12,
            11,
            17,
            30,
            45,
        )

        caminho = criar_caminho_saida(
            diretorio="relatorios",
            instante=instante,
        )

        self.assertEqual(
            caminho,
            Path(
                "relatorios/"
                "disponibilidade_24h_"
                "2026-12-11_17-30-45.csv"
            ),
        )

    def test_salva_csv_com_cabecalho_e_dados(
        self,
    ) -> None:
        """O CSV deve conter cabeçalho e uma linha por alvo."""

        alvos = [
            {
                "sonda": "LAB1",
                "alvo": "Servidor HTTP",
                "tipo": "http",
                "estado_periodo": "calculado",
                "disponibilidade_percentual": 99.75,
                "segundos_monitorados": 86400,
                "segundos_online": 86184,
                "total_medicoes": 2880,
                "periodo_inicio": (
                    "2026-12-10T20:00:00+00:00"
                ),
                "periodo_fim": (
                    "2026-12-11T20:00:00+00:00"
                ),
            }
        ]

        with tempfile.TemporaryDirectory() as temporario:
            caminho = (
                Path(temporario)
                / "relatorio.csv"
            )

            salvar_csv(
                alvos,
                caminho,
            )

            with caminho.open(
                "r",
                encoding="utf-8-sig",
                newline="",
            ) as arquivo:
                linhas = list(
                    csv.DictReader(
                        arquivo,
                        delimiter=";",
                    )
                )

        self.assertEqual(
            len(linhas),
            1,
        )

        self.assertEqual(
            linhas[0]["sonda"],
            "LAB1",
        )

        self.assertEqual(
            linhas[0]["alvo"],
            "Servidor HTTP",
        )

        self.assertEqual(
            linhas[0]["estado_periodo"],
            "calculado",
        )

        self.assertEqual(
            linhas[0][
                "disponibilidade_percentual"
            ],
            "99.75",
        )

    @patch(
        "scripts.relatorio_24h.obter_disponibilidade"
    )
    def test_gerar_relatorio_retorna_quantidade(
        self,
        obter: Mock,
    ) -> None:
        """O fluxo completo deve informar quantos alvos exportou."""

        obter.return_value = [
            {
                "sonda": "LAB1",
                "alvo": "TCP local",
                "tipo": "tcp",
                "estado_periodo": "calculado",
                "disponibilidade_percentual": 100.0,
            },
            {
                "sonda": "LAB1",
                "alvo": "DNS local",
                "tipo": "dns",
                "estado_periodo": "calculado",
                "disponibilidade_percentual": 100.0,
            },
        ]

        with tempfile.TemporaryDirectory() as temporario:
            caminho = (
                Path(temporario)
                / "relatorio.csv"
            )

            arquivo, quantidade = gerar_relatorio(
                api_url="http://127.0.0.1:5000",
                caminho_saida=caminho,
            )

            self.assertTrue(
                arquivo.exists()
            )

        self.assertEqual(
            quantidade,
            2,
        )

    @patch("scripts.relatorio_24h.requests.get")
    def test_rejeita_resposta_sem_lista_de_alvos(
        self,
        requisicao_get: Mock,
    ) -> None:
        """Uma resposta incompleta da API deve ser rejeitada."""

        resposta = Mock()

        resposta.json.return_value = {
            "dias": 1,
            "total": 0,
        }

        requisicao_get.return_value = resposta

        with self.assertRaisesRegex(
            ValueError,
            "lista de alvos",
        ):
            obter_disponibilidade(
                "http://127.0.0.1:5000"
            )

        resposta.raise_for_status.assert_called_once_with()

    def test_csv_identifica_periodo_sem_dados(
        self,
    ) -> None:
        """Ausência de medições deve aparecer claramente no CSV."""

        alvos = [
            {
                "sonda": "LAB1",
                "alvo": "Servidor sem medições",
                "tipo": "tcp",
                "estado_periodo": "sem_dados",
                "disponibilidade_percentual": None,
                "segundos_monitorados": 0.0,
                "segundos_online": 0.0,
                "total_medicoes": 0,
                "periodo_inicio": (
                    "2026-12-10T20:00:00+00:00"
                ),
                "periodo_fim": (
                    "2026-12-11T20:00:00+00:00"
                ),
            }
        ]

        with tempfile.TemporaryDirectory() as temporario:
            caminho = (
                Path(temporario)
                / "relatorio.csv"
            )

            salvar_csv(
                alvos,
                caminho,
            )

            with caminho.open(
                "r",
                encoding="utf-8-sig",
                newline="",
            ) as arquivo:
                linhas = list(
                    csv.DictReader(
                        arquivo,
                        delimiter=";",
                    )
                )

        self.assertEqual(
            len(linhas),
            1,
        )

        self.assertEqual(
            linhas[0]["estado_periodo"],
            "sem_dados",
        )

        self.assertEqual(
            linhas[0][
                "disponibilidade_percentual"
            ],
            "sem dados",
        )

        self.assertEqual(
            linhas[0]["total_medicoes"],
            "0",
        )


if __name__ == "__main__":
    unittest.main()