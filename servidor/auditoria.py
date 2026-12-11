"""Registro de auditoria dos comandos do bot do NetSonda.

Todo comando recebido pelo bot deve ser registrado, independentemente
de o usuário estar autorizado ou não.

O token do Telegram, a chave da API e outras credenciais nunca devem
ser armazenados nesta tabela.
"""

from __future__ import annotations

from contextlib import closing
from pathlib import Path
from typing import Any

from servidor.banco import conectar


def normalizar_texto_opcional(
    valor: str | None,
) -> str | None:
    """Remove espaços de um texto opcional."""

    if valor is None:
        return None

    if not isinstance(valor, str):
        raise ValueError(
            "O valor opcional deve ser um texto."
        )

    valor = valor.strip()

    return valor or None


def validar_chat_id(chat_id: str | int) -> str:
    """Valida e normaliza o identificador do chat."""

    if isinstance(chat_id, bool):
        raise ValueError(
            "O chat_id informado é inválido."
        )

    if isinstance(chat_id, int):
        chat_id = str(chat_id)

    if not isinstance(chat_id, str):
        raise ValueError(
            "O chat_id deve ser um texto ou número inteiro."
        )

    chat_id = chat_id.strip()

    if not chat_id:
        raise ValueError(
            "O chat_id não pode estar vazio."
        )

    texto_numerico = (
        chat_id[1:]
        if chat_id.startswith("-")
        else chat_id
    )

    if not texto_numerico.isdigit():
        raise ValueError(
            "O chat_id deve conter somente números."
        )

    return chat_id


def validar_comando(comando: str) -> str:
    """Valida o texto do comando recebido."""

    if not isinstance(comando, str):
        raise ValueError(
            "O comando deve ser um texto."
        )

    comando = comando.strip()

    if not comando:
        raise ValueError(
            "O comando não pode estar vazio."
        )

    if len(comando) > 1000:
        raise ValueError(
            "O comando não pode ultrapassar 1000 caracteres."
        )

    return comando


def registrar_comando(
    chat_id: str | int,
    usuario: str | None,
    comando: str,
    autorizado: bool,
    caminho_banco: str | Path | None = None,
) -> int:
    """Registra um comando e retorna o ID da auditoria."""

    chat_id_normalizado = validar_chat_id(chat_id)
    comando_normalizado = validar_comando(comando)
    usuario_normalizado = normalizar_texto_opcional(
        usuario
    )

    if not isinstance(autorizado, bool):
        raise ValueError(
            "O campo autorizado deve ser verdadeiro ou falso."
        )

    with closing(conectar(caminho_banco)) as conexao:
        try:
            cursor = conexao.execute(
                """
                INSERT INTO comandos_bot (
                    chat_id,
                    usuario,
                    comando,
                    autorizado
                )
                VALUES (?, ?, ?, ?)
                """,
                (
                    chat_id_normalizado,
                    usuario_normalizado,
                    comando_normalizado,
                    int(autorizado),
                ),
            )

            conexao.commit()
            return cursor.lastrowid

        except Exception:
            conexao.rollback()
            raise


def listar_comandos(
    limite: int = 50,
    caminho_banco: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Retorna os comandos mais recentes para auditoria."""

    if (
        not isinstance(limite, int)
        or isinstance(limite, bool)
        or limite < 1
        or limite > 1000
    ):
        raise ValueError(
            "O limite deve estar entre 1 e 1000."
        )

    with closing(conectar(caminho_banco)) as conexao:
        linhas = conexao.execute(
            """
            SELECT
                id,
                chat_id,
                usuario,
                comando,
                autorizado,
                instante
            FROM comandos_bot
            ORDER BY
                instante DESC,
                id DESC
            LIMIT ?
            """,
            (limite,),
        ).fetchall()

    return [
        {
            "id": linha["id"],
            "chat_id": linha["chat_id"],
            "usuario": linha["usuario"],
            "comando": linha["comando"],
            "autorizado": bool(
                linha["autorizado"]
            ),
            "instante": linha["instante"],
        }
        for linha in linhas
    ]