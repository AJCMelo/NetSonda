"""Geração do relatório de disponibilidade das últimas 24 horas.

Este script consulta exclusivamente a API REST do NetSonda. Ele não
acessa diretamente a placa, o servidor TCP ou o banco SQLite.

O arquivo CSV é gravado na pasta relatorios e pode ser gerado
manualmente, pelo cron no Linux ou pelo Agendador de Tarefas do Windows.
"""

from __future__ import annotations

import argparse
import csv
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

import requests


API_URL_PADRAO = "http://127.0.0.1:5000"
TIMEOUT_PADRAO = 15

COLUNAS_CSV = [
    "sonda",
    "alvo",
    "tipo",
    "estado_periodo",
    "disponibilidade_percentual",
    "segundos_monitorados",
    "segundos_online",
    "total_medicoes",
    "periodo_inicio",
    "periodo_fim",
]


def obter_disponibilidade(
    api_url: str,
    timeout: int = TIMEOUT_PADRAO,
) -> list[dict[str, Any]]:
    """Consulta a disponibilidade das últimas 24 horas na API.

    A API realiza os cálculos usando as medições armazenadas no SQLite.
    Este script recebe somente o resultado em JSON.
    """

    if not isinstance(api_url, str) or not api_url.strip():
        raise ValueError(
            "O endereço da API não pode estar vazio."
        )

    url = (
        f"{api_url.rstrip('/')}"
        "/api/disponibilidade"
    )

    resposta = requests.get(
        url,
        params={"dias": 1},
        timeout=timeout,
    )

    resposta.raise_for_status()
    dados = resposta.json()

    if not isinstance(dados, dict):
        raise ValueError(
            "A API retornou um JSON em formato inválido."
        )

    alvos = dados.get("alvos")

    if not isinstance(alvos, list):
        raise ValueError(
            "A resposta da API não contém uma lista de alvos."
        )

    for alvo in alvos:
        if not isinstance(alvo, dict):
            raise ValueError(
                "A lista de alvos contém um item inválido."
            )

    return alvos


def criar_caminho_saida(
    diretorio: str | Path = "relatorios",
    instante: datetime | None = None,
) -> Path:
    """Cria o nome padronizado do arquivo do relatório."""

    if instante is None:
        instante = datetime.now()

    diretorio = Path(diretorio)

    nome_arquivo = (
        "disponibilidade_24h_"
        f"{instante.strftime('%Y-%m-%d_%H-%M-%S')}.csv"
    )

    return diretorio / nome_arquivo


def salvar_csv(
    alvos: list[dict[str, Any]],
    caminho_saida: str | Path,
) -> Path:
    """Grava os dados de disponibilidade em um arquivo CSV."""

    caminho_saida = Path(caminho_saida)

    caminho_saida.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    with caminho_saida.open(
        "w",
        encoding="utf-8-sig",
        newline="",
    ) as arquivo:
        escritor = csv.DictWriter(
            arquivo,
            fieldnames=COLUNAS_CSV,
            delimiter=";",
            extrasaction="ignore",
        )

        escritor.writeheader()

        for alvo in alvos:
            linha = {
                coluna: alvo.get(coluna, "")
                for coluna in COLUNAS_CSV
            }

            percentual = alvo.get(
                "disponibilidade_percentual"
            )

            if percentual is None:
                linha[
                    "disponibilidade_percentual"
                ] = "sem dados"

            estado_periodo = alvo.get(
                "estado_periodo"
            )

            if not estado_periodo:
                linha["estado_periodo"] = (
                    "sem_dados"
                    if percentual is None
                    else "calculado"
                )

            escritor.writerow(linha)

    return caminho_saida.resolve()


def gerar_relatorio(
    api_url: str,
    caminho_saida: str | Path | None = None,
    timeout: int = TIMEOUT_PADRAO,
) -> tuple[Path, int]:
    """Consulta a API, gera o CSV e retorna caminho e quantidade."""

    alvos = obter_disponibilidade(
        api_url=api_url,
        timeout=timeout,
    )

    if caminho_saida is None:
        caminho_saida = criar_caminho_saida()

    arquivo = salvar_csv(
        alvos=alvos,
        caminho_saida=caminho_saida,
    )

    return arquivo, len(alvos)


def criar_parser() -> argparse.ArgumentParser:
    """Cria os argumentos aceitos pelo script."""

    parser = argparse.ArgumentParser(
        description=(
            "Gera o relatório CSV de disponibilidade "
            "das últimas 24 horas."
        )
    )

    parser.add_argument(
        "--api-url",
        default=os.environ.get(
            "NETSONDA_API_URL",
            API_URL_PADRAO,
        ),
        help=(
            "Endereço da API REST. Se omitido, utiliza "
            "NETSONDA_API_URL ou http://127.0.0.1:5000."
        ),
    )

    parser.add_argument(
        "--saida",
        help=(
            "Caminho opcional do arquivo CSV. Se omitido, "
            "o arquivo será criado na pasta relatorios."
        ),
    )

    parser.add_argument(
        "--timeout",
        type=int,
        default=TIMEOUT_PADRAO,
        help="Tempo máximo da requisição HTTP em segundos.",
    )

    return parser


def main() -> int:
    """Executa o relatório pela linha de comando."""

    parser = criar_parser()
    argumentos = parser.parse_args()

    if argumentos.timeout <= 0:
        parser.error(
            "O timeout deve ser um número inteiro positivo."
        )

    try:
        arquivo, quantidade = gerar_relatorio(
            api_url=argumentos.api_url,
            caminho_saida=argumentos.saida,
            timeout=argumentos.timeout,
        )

    except requests.RequestException as erro:
        print(
            "Não foi possível consultar a API do NetSonda: "
            f"{erro}",
            file=sys.stderr,
        )
        return 1

    except (ValueError, OSError) as erro:
        print(
            f"Não foi possível gerar o relatório: {erro}",
            file=sys.stderr,
        )
        return 1

    print("Relatório gerado com sucesso.")
    print(f"Arquivo: {arquivo}")
    print(f"Quantidade de alvos: {quantidade}")
    print("Período consultado: últimas 24 horas.")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())