"""Administração das sondas do NetSonda.

Este script permite:

1. Cadastrar uma nova sonda com identificador e token próprios;
2. Armazenar somente o hash do token no banco de dados;
3. Listar as sondas cadastradas;
4. Converter os horários UTC do banco para o horário local do computador.

Exemplos de execução:

    python -m scripts.cadastrar_sonda

    python -m scripts.cadastrar_sonda --listar
"""

from __future__ import annotations

import argparse
import getpass
import sqlite3
from contextlib import closing
from datetime import datetime
from datetime import timezone

from servidor.banco import conectar
from servidor.banco import inicializar_banco
from servidor.sondas import cadastrar_sonda


def formatar_horario_local(valor: str | None) -> str:
    """Converte um horário UTC do banco para o fuso local do computador.

    O banco do NetSonda mantém os horários em UTC. Isso evita divergências
    caso o servidor, as sondas e os administradores estejam em fusos
    horários diferentes.

    A conversão para o horário local acontece somente no momento da
    apresentação dos dados.

    Args:
        valor: horário armazenado no banco em formato ISO 8601 ou no
        formato padrão do SQLite.

    Returns:
        Horário convertido e formatado ou "-" quando não houver valor.
    """

    if not valor:
        return "-"

    try:
        # Aceita tanto:
        # 2026-12-08 14:48:21
        # como:
        # 2026-12-08T14:48:21+00:00
        momento = datetime.fromisoformat(valor)

        # O CURRENT_TIMESTAMP do SQLite grava o horário em UTC, mas não
        # acrescenta explicitamente "+00:00". Portanto, quando o horário
        # não possui fuso, informamos ao Python que ele representa UTC.
        if momento.tzinfo is None:
            momento = momento.replace(tzinfo=timezone.utc)

        # Converte UTC para o fuso configurado no Windows.
        momento_local = momento.astimezone()

        return momento_local.strftime("%d/%m/%Y %H:%M:%S")

    except (TypeError, ValueError):
        # Evita que um valor antigo ou inesperado impeça a listagem.
        return str(valor)


def solicitar_token() -> str:
    """Solicita e confirma o token privado da nova sonda.

    O getpass oculta o token durante a digitação. Nenhum caractere,
    asterisco ou ponto será mostrado no terminal.
    """

    token = getpass.getpass(
        "Digite o token privado da sonda: "
    )

    confirmacao = getpass.getpass(
        "Digite novamente o mesmo token: "
    )

    if not token:
        raise ValueError(
            "O token da sonda não pode estar vazio."
        )

    if token != confirmacao:
        raise ValueError(
            "Os tokens informados são diferentes."
        )

    return token


def executar_cadastro() -> None:
    """Solicita os dados e cadastra uma nova sonda."""

    print()
    print("Cadastro de sonda do NetSonda")
    print("-----------------------------------")

    identificador = input(
        "Identificador da sonda (exemplo: LAB1): "
    ).strip()

    descricao = input(
        "Descrição da sonda: "
    ).strip()

    if not descricao:
        descricao = None

    token = solicitar_token()

    sonda_id = cadastrar_sonda(
        identificador=identificador,
        token=token,
        descricao=descricao,
    )

    print()
    print("Sonda cadastrada com sucesso.")
    print(f"ID interno: {sonda_id}")
    print(f"Identificador: {identificador}")
    print("O banco armazenou somente o hash do token.")


def listar_sondas() -> None:
    """Lista as sondas cadastradas sem revelar seus tokens."""

    inicializar_banco()

    with closing(conectar()) as conexao:
        sondas = conexao.execute(
            """
            SELECT
                id,
                identificador,
                descricao,
                ativa,
                criada_em,
                ultima_conexao
            FROM sondas
            ORDER BY id
            """
        ).fetchall()

    print()
    print("Sondas cadastradas")
    print("-" * 70)

    if not sondas:
        print("Nenhuma sonda foi cadastrada.")
        print("-" * 70)
        return

    for sonda in sondas:
        estado = (
            "ativa"
            if sonda["ativa"] == 1
            else "inativa"
        )

        descricao = sonda["descricao"] or "-"

        print(f"ID: {sonda['id']}")
        print(f"Identificador: {sonda['identificador']}")
        print(f"Descrição: {descricao}")
        print(f"Estado: {estado}")

        print(
            "Criada em:",
            formatar_horario_local(
                sonda["criada_em"]
            ),
        )

        print(
            "Última conexão:",
            formatar_horario_local(
                sonda["ultima_conexao"]
            ),
        )

        print("-" * 70)


def criar_analisador_argumentos() -> argparse.ArgumentParser:
    """Configura os argumentos aceitos pelo script."""

    analisador = argparse.ArgumentParser(
        description=(
            "Cadastra ou lista as sondas do NetSonda."
        )
    )

    analisador.add_argument(
        "--listar",
        action="store_true",
        help="lista as sondas cadastradas",
    )

    return analisador


def main() -> None:
    """Ponto de entrada do script administrativo."""

    analisador = criar_analisador_argumentos()
    argumentos = analisador.parse_args()

    try:
        inicializar_banco()

        if argumentos.listar:
            listar_sondas()
        else:
            executar_cadastro()

    except sqlite3.IntegrityError as erro:
        mensagem = str(erro).lower()

        if (
            "sondas.identificador" in mensagem
            or "unique constraint" in mensagem
        ):
            print()
            print(
                "Erro: já existe uma sonda com esse "
                "identificador."
            )
        else:
            print()
            print(
                "Erro de integridade do banco de dados:",
                erro,
            )

    except ValueError as erro:
        print()
        print(f"Erro: {erro}")

    except KeyboardInterrupt:
        print()
        print()
        print("Operação cancelada pelo usuário.")

    except Exception as erro:
        print()
        print(
            "Não foi possível concluir a operação:",
            erro,
        )


if __name__ == "__main__":
    main()