"""Criação e acesso ao banco SQLite do NetSonda.

Este módulo centraliza o caminho do banco, abre conexões com integridade
referencial habilitada e cria as tabelas utilizadas pelo projeto.
"""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path


# Pasta principal do projeto NetSonda.
RAIZ_PROJETO = Path(__file__).resolve().parent.parent

# Local padrão do banco de dados.
CAMINHO_PADRAO = RAIZ_PROJETO / "dados" / "netsonda.db"


# Estrutura SQL utilizada para criar as tabelas e os índices.
ESQUEMA_SQL = """
CREATE TABLE IF NOT EXISTS sondas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    identificador TEXT NOT NULL UNIQUE,
    token_hash TEXT NOT NULL,
    descricao TEXT,
    ativa INTEGER NOT NULL DEFAULT 1 CHECK (ativa IN (0, 1)),
    criada_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    ultima_conexao TEXT
);

CREATE TABLE IF NOT EXISTS alvos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sonda_id INTEGER NOT NULL,
    nome TEXT NOT NULL,
    tipo TEXT NOT NULL CHECK (tipo IN ('tcp', 'dns', 'http')),
    host TEXT NOT NULL,
    porta INTEGER CHECK (
        porta IS NULL OR porta BETWEEN 1 AND 65535
    ),
    caminho_http TEXT,
    ativo INTEGER NOT NULL DEFAULT 1 CHECK (ativo IN (0, 1)),
    criado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

    FOREIGN KEY (sonda_id)
        REFERENCES sondas(id)
        ON DELETE CASCADE,

    UNIQUE (sonda_id, nome)
);

CREATE TABLE IF NOT EXISTS medicoes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sonda_id INTEGER NOT NULL,
    alvo_id INTEGER NOT NULL,
    instante TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    sucesso INTEGER NOT NULL CHECK (sucesso IN (0, 1)),
    latencia_ms REAL CHECK (
        latencia_ms IS NULL OR latencia_ms >= 0
    ),
    codigo_resposta INTEGER,
    detalhe TEXT,

    FOREIGN KEY (sonda_id)
        REFERENCES sondas(id)
        ON DELETE CASCADE,

    FOREIGN KEY (alvo_id)
        REFERENCES alvos(id)
        ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS incidentes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sonda_id INTEGER NOT NULL,
    alvo_id INTEGER NOT NULL,
    inicio TEXT NOT NULL,
    fim TEXT,
    duracao_segundos REAL CHECK (
        duracao_segundos IS NULL
        OR duracao_segundos >= 0
    ),
    motivo TEXT,

    FOREIGN KEY (sonda_id)
        REFERENCES sondas(id)
        ON DELETE CASCADE,

    FOREIGN KEY (alvo_id)
        REFERENCES alvos(id)
        ON DELETE CASCADE,

    CHECK (
        (
            fim IS NULL
            AND duracao_segundos IS NULL
        )
        OR
        (
            fim IS NOT NULL
            AND duracao_segundos IS NOT NULL
        )
    )
);

CREATE TABLE IF NOT EXISTS incidentes_sondas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sonda_id INTEGER NOT NULL,
    inicio TEXT NOT NULL,
    fim TEXT,
    duracao_segundos REAL CHECK (
        duracao_segundos IS NULL
        OR duracao_segundos >= 0
    ),
    ultima_medicao TEXT,
    motivo TEXT NOT NULL,

    FOREIGN KEY (sonda_id)
        REFERENCES sondas(id)
        ON DELETE CASCADE,

    CHECK (
        (
            fim IS NULL
            AND duracao_segundos IS NULL
        )
        OR
        (
            fim IS NOT NULL
            AND duracao_segundos IS NOT NULL
        )
    )
);

CREATE TABLE IF NOT EXISTS comandos_bot (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id TEXT NOT NULL,
    usuario TEXT,
    comando TEXT NOT NULL,
    autorizado INTEGER NOT NULL CHECK (
        autorizado IN (0, 1)
    ),
    instante TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS comandos_sondas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sonda_id INTEGER NOT NULL,
    tipo TEXT NOT NULL CHECK (
        tipo IN (
            'alvo_add',
            'alvo_del',
            'intervalo',
            'testar',
            'silenciar'
        )
    ),
    parametros_json TEXT NOT NULL DEFAULT '{}',
    solicitado_por TEXT,
    criado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    entregue_em TEXT,
    concluido_em TEXT,
    sucesso INTEGER CHECK (sucesso IN (0, 1)),
    resultado TEXT,

    FOREIGN KEY (sonda_id)
        REFERENCES sondas(id)
        ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_medicoes_alvo_instante
    ON medicoes (alvo_id, instante);

CREATE INDEX IF NOT EXISTS idx_incidentes_alvo_inicio
    ON incidentes (alvo_id, inicio);

CREATE INDEX IF NOT EXISTS idx_incidentes_sondas_inicio
    ON incidentes_sondas (sonda_id, inicio);

CREATE INDEX IF NOT EXISTS idx_comandos_sondas_fila
    ON comandos_sondas (sonda_id, concluido_em, entregue_em, id);

CREATE UNIQUE INDEX IF NOT EXISTS idx_incidente_aberto_por_sonda
    ON incidentes_sondas (sonda_id)
    WHERE fim IS NULL;    

CREATE UNIQUE INDEX IF NOT EXISTS idx_incidente_aberto_por_alvo
    ON incidentes (alvo_id)
    WHERE fim IS NULL;
"""


def obter_caminho_banco(
    caminho: str | Path | None = None,
) -> Path:
    """Determina o caminho do arquivo SQLite.

    Ordem de prioridade:

    1. Caminho recebido como argumento;
    2. Variável de ambiente NETSONDA_DB_PATH;
    3. Caminho padrão dados/netsonda.db.
    """

    if caminho is not None:
        return Path(caminho).expanduser().resolve()

    caminho_configurado = os.environ.get("NETSONDA_DB_PATH")

    if caminho_configurado:
        return Path(caminho_configurado).expanduser().resolve()

    return CAMINHO_PADRAO


def conectar(
    caminho: str | Path | None = None,
) -> sqlite3.Connection:
    """Abre uma conexão SQLite preparada para o NetSonda."""

    arquivo = obter_caminho_banco(caminho)

    # Cria a pasta dados caso ela ainda não exista.
    arquivo.parent.mkdir(parents=True, exist_ok=True)

    # O timeout ajuda quando diferentes threads tentam gravar no banco.
    conexao = sqlite3.connect(
        arquivo,
        timeout=10,
    )

    # Permite acessar as colunas pelos respectivos nomes.
    conexao.row_factory = sqlite3.Row

    # O SQLite não ativa chaves estrangeiras automaticamente.
    conexao.execute("PRAGMA foreign_keys = ON")

    # Aguarda até 10 segundos caso o banco esteja momentaneamente ocupado.
    conexao.execute("PRAGMA busy_timeout = 10000")

    return conexao


def inicializar_banco(
    caminho: str | Path | None = None,
) -> Path:
    """Cria as tabelas e os índices do NetSonda.

    O uso de CREATE TABLE IF NOT EXISTS permite executar essa função
    várias vezes sem apagar os dados existentes.
    """

    arquivo = obter_caminho_banco(caminho)
    conexao = conectar(arquivo)

    try:
        conexao.executescript(ESQUEMA_SQL)
        conexao.commit()
    finally:
        # Garante a liberação do arquivo do banco, inclusive após erro.
        conexao.close()

    return arquivo


def listar_tabelas(
    caminho: str | Path | None = None,
) -> list[str]:
    """Retorna os nomes das tabelas criadas pela aplicação."""

    conexao = conectar(caminho)

    try:
        linhas = conexao.execute(
            """
            SELECT name
            FROM sqlite_master
            WHERE type = 'table'
              AND name NOT LIKE 'sqlite_%'
            ORDER BY name
            """
        ).fetchall()
    finally:
        # Libera o arquivo SQLite após a consulta.
        conexao.close()

    return [linha["name"] for linha in linhas]

if __name__ == "__main__":
    banco = inicializar_banco()

    print(f"Banco inicializado em: {banco}")
    print(
        "Tabelas:",
        ", ".join(listar_tabelas(banco)),
    )
