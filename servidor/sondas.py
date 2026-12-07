"""Cadastro, autenticação e gerenciamento das sondas do NetSonda.

Cada BitDogLab ou simulador possui um identificador e um token próprio.
O token verdadeiro não é armazenado no banco: somente seu hash SHA-256.
"""

from __future__ import annotations

import hashlib
import hmac
from contextlib import closing
from datetime import datetime
from datetime import timezone
from pathlib import Path

from servidor.banco import conectar


TIPOS_ALVO = {
    "tcp",
    "dns",
    "http",
}


def agora_utc() -> str:
    """Retorna o instante atual em UTC no formato ISO 8601."""

    return datetime.now(timezone.utc).isoformat()


def gerar_hash_token(token: str) -> str:
    """Calcula o hash SHA-256 de um token.

    O token verdadeiro pertence à configuração privada da placa e
    não deve ser gravado no banco, no código ou no GitHub.
    """

    if not isinstance(token, str) or not token.strip():
        raise ValueError(
            "O token da sonda não pode estar vazio."
        )

    return hashlib.sha256(
        token.encode("utf-8")
    ).hexdigest()


def cadastrar_sonda(
    identificador: str,
    token: str,
    descricao: str | None = None,
    caminho_banco: str | Path | None = None,
) -> int:
    """Cadastra uma nova sonda e retorna seu ID numérico."""

    if not isinstance(identificador, str):
        raise ValueError(
            "O identificador da sonda deve ser um texto."
        )

    identificador = identificador.strip()

    if not identificador:
        raise ValueError(
            "O identificador da sonda não pode estar vazio."
        )

    token_hash = gerar_hash_token(token)

    with closing(conectar(caminho_banco)) as conexao:
        try:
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
                    identificador,
                    token_hash,
                    descricao,
                ),
            )

            conexao.commit()
            return cursor.lastrowid

        except Exception:
            conexao.rollback()
            raise


def autenticar_sonda(
    identificador: str,
    token: str,
    caminho_banco: str | Path | None = None,
) -> int | None:
    """Autentica uma sonda e retorna seu ID.

    Retorna None quando:

    - a sonda não existe;
    - a sonda está inativa;
    - o token está incorreto ou vazio.
    """

    if not isinstance(identificador, str):
        return None

    identificador = identificador.strip()

    if (
        not identificador
        or not isinstance(token, str)
        or not token.strip()
    ):
        return None

    token_recebido_hash = gerar_hash_token(token)

    with closing(conectar(caminho_banco)) as conexao:
        sonda = conexao.execute(
            """
            SELECT
                id,
                token_hash
            FROM sondas
            WHERE identificador = ?
              AND ativa = 1
            """,
            (identificador,),
        ).fetchone()

        if sonda is None:
            return None

        token_correto = hmac.compare_digest(
            sonda["token_hash"],
            token_recebido_hash,
        )

        if not token_correto:
            return None

        conexao.execute(
            """
            UPDATE sondas
            SET ultima_conexao = ?
            WHERE id = ?
            """,
            (
                agora_utc(),
                sonda["id"],
            ),
        )

        conexao.commit()
        return sonda["id"]


def validar_alvo(
    nome: str,
    tipo: str,
    host: str,
    porta: int | None,
) -> tuple[str, str, str]:
    """Valida e normaliza os dados básicos de um alvo."""

    if not isinstance(nome, str) or not nome.strip():
        raise ValueError(
            "O nome do alvo não pode estar vazio."
        )

    if not isinstance(tipo, str):
        raise ValueError(
            "O tipo do alvo deve ser um texto."
        )

    tipo = tipo.strip().lower()

    if tipo not in TIPOS_ALVO:
        raise ValueError(
            "O tipo deve ser tcp, dns ou http."
        )

    if not isinstance(host, str) or not host.strip():
        raise ValueError(
            "O host do alvo não pode estar vazio."
        )

    if porta is not None:
        if (
            not isinstance(porta, int)
            or isinstance(porta, bool)
            or porta < 1
            or porta > 65535
        ):
            raise ValueError(
                "A porta deve estar entre 1 e 65535."
            )

    if tipo == "tcp" and porta is None:
        raise ValueError(
            "Um alvo TCP precisa informar a porta."
        )

    return (
        nome.strip(),
        tipo,
        host.strip(),
    )


def cadastrar_ou_atualizar_alvo(
    sonda_id: int,
    nome: str,
    tipo: str,
    host: str,
    porta: int | None = None,
    caminho_http: str | None = None,
    caminho_banco: str | Path | None = None,
) -> int:
    """Cadastra ou atualiza um alvo pertencente à sonda.

    A combinação sonda + nome identifica unicamente um alvo. Se o alvo
    já existir, seus dados são atualizados sem criar uma duplicidade.
    """

    if (
        not isinstance(sonda_id, int)
        or isinstance(sonda_id, bool)
        or sonda_id <= 0
    ):
        raise ValueError(
            "sonda_id deve ser um número inteiro positivo."
        )

    nome, tipo, host = validar_alvo(
        nome,
        tipo,
        host,
        porta,
    )

    if tipo == "http":
        caminho_http = caminho_http or "/"

        if not caminho_http.startswith("/"):
            caminho_http = "/" + caminho_http
    else:
        caminho_http = None

    with closing(conectar(caminho_banco)) as conexao:
        try:
            sonda = conexao.execute(
                """
                SELECT id
                FROM sondas
                WHERE id = ?
                  AND ativa = 1
                """,
                (sonda_id,),
            ).fetchone()

            if sonda is None:
                raise ValueError(
                    "A sonda não existe ou está inativa."
                )

            conexao.execute(
                """
                INSERT INTO alvos (
                    sonda_id,
                    nome,
                    tipo,
                    host,
                    porta,
                    caminho_http,
                    ativo
                )
                VALUES (?, ?, ?, ?, ?, ?, 1)
                ON CONFLICT (sonda_id, nome)
                DO UPDATE SET
                    tipo = excluded.tipo,
                    host = excluded.host,
                    porta = excluded.porta,
                    caminho_http = excluded.caminho_http,
                    ativo = 1
                """,
                (
                    sonda_id,
                    nome,
                    tipo,
                    host,
                    porta,
                    caminho_http,
                ),
            )

            alvo = conexao.execute(
                """
                SELECT id
                FROM alvos
                WHERE sonda_id = ?
                  AND nome = ?
                """,
                (
                    sonda_id,
                    nome,
                ),
            ).fetchone()

            conexao.commit()
            return alvo["id"]

        except Exception:
            conexao.rollback()
            raise