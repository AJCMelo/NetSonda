"""API REST do servidor central NetSonda.

Este módulo disponibiliza os dados armazenados no SQLite para o painel,
o bot do Telegram e os scripts de automação.

Rotas implementadas:

GET /api/status
    Retorna o estado mais recente de cada alvo ativo.

GET ou POST /soap/status
    Retorna o mesmo estado em um envelope SOAP 1.2 com XML.

GET /api/incidentes
    Retorna o histórico de quedas.

GET /api/disponibilidade?dias=N
    Calcula a disponibilidade percentual de cada alvo no período informado.

POST /api/auditoria/comandos
    Registra os comandos recebidos pelo bot do Telegram.

A placa BitDogLab não utiliza esta API. Ela conversa exclusivamente com
o servidor TCP por meio do protocolo de linhas JSON.
"""

from __future__ import annotations

import hmac
import os
from contextlib import closing
from datetime import datetime
from datetime import timedelta
from datetime import timezone
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

from flask import Flask
from flask import Response
from flask import jsonify
from flask import request

from servidor.auditoria import registrar_comando
from servidor.banco import conectar
from servidor.banco import inicializar_banco
from servidor.comandos_sondas import enfileirar_comando
from servidor.comandos_sondas import listar_sondas


LIMITE_MAXIMO_DIAS = 3650
LIMITE_PADRAO_INCIDENTES = 100
LIMITE_MAXIMO_INCIDENTES = 1000
# Como a placa mede aproximadamente a cada 30 segundos, três ciclos
# ausentes indicam que a sonda deixou de atualizar o servidor.
LIMITE_SEM_COMUNICACAO_SEGUNDOS = 90

NAMESPACE_SOAP = "http://www.w3.org/2003/05/soap-envelope"
NAMESPACE_NETSONDA = "https://netsonda.local/soap"
NAMESPACE_XSI = "http://www.w3.org/2001/XMLSchema-instance"

ElementTree.register_namespace("soap", NAMESPACE_SOAP)
ElementTree.register_namespace("ns", NAMESPACE_NETSONDA)
ElementTree.register_namespace("xsi", NAMESPACE_XSI)


def agora_utc() -> datetime:
    """Retorna o instante atual em UTC."""

    return datetime.now(timezone.utc)


def para_iso_utc(instante: datetime) -> str:
    """Converte um datetime para texto ISO 8601 em UTC."""

    if instante.tzinfo is None:
        instante = instante.replace(tzinfo=timezone.utc)

    return instante.astimezone(timezone.utc).isoformat()


def converter_instante(instante: str) -> datetime:
    """Converte um instante ISO 8601 do banco em datetime com fuso."""

    instante_normalizado = instante.replace(
        "Z",
        "+00:00",
    )

    resultado = datetime.fromisoformat(
        instante_normalizado
    )

    if resultado.tzinfo is None:
        resultado = resultado.replace(
            tzinfo=timezone.utc
        )

    return resultado.astimezone(timezone.utc)


def validar_inteiro_positivo(
    valor: str | None,
    nome: str,
    padrao: int,
    limite_maximo: int,
) -> int:
    """Valida um parâmetro inteiro positivo recebido pela URL."""

    if valor is None:
        return padrao

    try:
        numero = int(valor)
    except (TypeError, ValueError) as erro:
        raise ValueError(
            f"O parâmetro '{nome}' deve ser um número inteiro."
        ) from erro

    if numero <= 0:
        raise ValueError(
            f"O parâmetro '{nome}' deve ser maior que zero."
        )

    if numero > limite_maximo:
        raise ValueError(
            f"O parâmetro '{nome}' deve ser menor ou igual "
            f"a {limite_maximo}."
        )

    return numero


def consultar_status(
    caminho_banco: str | Path | None = None,
    instante_referencia: datetime | None = None,
    limite_sem_comunicacao_segundos: int = (
        LIMITE_SEM_COMUNICACAO_SEGUNDOS
    ),
) -> list[dict[str, Any]]:
    """Retorna o estado mais recente de cada alvo ativo.

    Um resultado antigo não representa necessariamente o estado atual.
    Quando a última medição ultrapassa o limite configurado, o alvo é
    classificado como sem_comunicacao.

    O parâmetro instante_referencia existe principalmente para permitir
    testes automatizados com horário previsível.
    """

    referencia = instante_referencia or agora_utc()

    if referencia.tzinfo is None:
        referencia = referencia.replace(
            tzinfo=timezone.utc
        )

    referencia = referencia.astimezone(
        timezone.utc
    )

    with closing(conectar(caminho_banco)) as conexao:
        linhas = conexao.execute(
            """
            SELECT
                a.id AS alvo_id,
                a.nome AS alvo_nome,
                a.tipo,
                a.host,
                a.porta,
                a.caminho_http,
                s.id AS sonda_id,
                s.identificador AS sonda_identificador,
                m.id AS medicao_id,
                m.instante,
                m.sucesso,
                m.latencia_ms,
                m.codigo_resposta,
                m.detalhe
            FROM alvos AS a
            INNER JOIN sondas AS s
                ON s.id = a.sonda_id
            LEFT JOIN medicoes AS m
                ON m.id = (
                    SELECT m2.id
                    FROM medicoes AS m2
                    WHERE m2.alvo_id = a.id
                    ORDER BY
                        m2.instante DESC,
                        m2.id DESC
                    LIMIT 1
                )
            WHERE a.ativo = 1
              AND s.ativa = 1
            ORDER BY
                s.identificador,
                a.nome
            """
        ).fetchall()

    resultado = []

    for linha in linhas:
        possui_medicao = (
            linha["medicao_id"] is not None
        )

        idade_medicao_segundos = None

        if not possui_medicao:
            estado = "desconhecido"
            sucesso = None

        else:
            sucesso = bool(
                linha["sucesso"]
            )

            instante_medicao = converter_instante(
                linha["instante"]
            )

            idade_medicao_segundos = max(
                0.0,
                (
                    referencia
                    - instante_medicao
                ).total_seconds(),
            )

            if (
                idade_medicao_segundos
                > limite_sem_comunicacao_segundos
            ):
                estado = "sem_comunicacao"

            elif sucesso:
                estado = "online"

            else:
                estado = "offline"

        resultado.append(
            {
                "alvo_id": linha["alvo_id"],
                "alvo": linha["alvo_nome"],
                "tipo": linha["tipo"],
                "host": linha["host"],
                "porta": linha["porta"],
                "caminho_http": linha[
                    "caminho_http"
                ],
                "sonda_id": linha["sonda_id"],
                "sonda": linha[
                    "sonda_identificador"
                ],
                "estado": estado,
                "sucesso": sucesso,
                "instante": linha["instante"],
                "idade_medicao_segundos": (
                    None
                    if idade_medicao_segundos is None
                    else round(
                        idade_medicao_segundos,
                        2,
                    )
                ),
                "limite_sem_comunicacao_segundos": (
                    limite_sem_comunicacao_segundos
                ),
                "latencia_ms": linha[
                    "latencia_ms"
                ],
                "codigo_resposta": linha[
                    "codigo_resposta"
                ],
                "detalhe": linha["detalhe"],
            }
        )

    return resultado


def gerar_status_soap(
    alvos: list[dict[str, Any]],
) -> bytes:
    """Serializa o status dos alvos em um envelope SOAP 1.2.

    Os campos usam os mesmos nomes e valores entregues pela rota REST.
    Valores ausentes são representados por ``xsi:nil=\"true\"`` e valores
    booleanos são escritos como ``true`` ou ``false``.
    """

    envelope = ElementTree.Element(
        f"{{{NAMESPACE_SOAP}}}Envelope"
    )
    corpo = ElementTree.SubElement(
        envelope,
        f"{{{NAMESPACE_SOAP}}}Body",
    )
    resposta = ElementTree.SubElement(
        corpo,
        f"{{{NAMESPACE_NETSONDA}}}StatusResponse",
    )
    total = ElementTree.SubElement(
        resposta,
        f"{{{NAMESPACE_NETSONDA}}}total",
    )
    total.text = str(len(alvos))

    elemento_alvos = ElementTree.SubElement(
        resposta,
        f"{{{NAMESPACE_NETSONDA}}}alvos",
    )

    for alvo in alvos:
        elemento_alvo = ElementTree.SubElement(
            elemento_alvos,
            f"{{{NAMESPACE_NETSONDA}}}alvo",
        )

        for nome, valor in alvo.items():
            campo = ElementTree.SubElement(
                elemento_alvo,
                f"{{{NAMESPACE_NETSONDA}}}{nome}",
            )

            if valor is None:
                campo.set(
                    f"{{{NAMESPACE_XSI}}}nil",
                    "true",
                )
            elif isinstance(valor, bool):
                campo.text = "true" if valor else "false"
            else:
                campo.text = str(valor)

    return ElementTree.tostring(
        envelope,
        encoding="utf-8",
        xml_declaration=True,
    )


def consultar_incidentes(
    limite: int = LIMITE_PADRAO_INCIDENTES,
    tipo: str | None = None,
    caminho_banco: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Retorna os incidentes mais recentes."""

    if tipo is not None:
        tipo = tipo.strip().lower()

        if tipo not in {"tcp", "dns", "http"}:
            raise ValueError(
                "O filtro de tipo deve ser tcp, dns ou http."
            )

    filtro_tipo = ""
    parametros: list[Any] = []

    if tipo is not None:
        filtro_tipo = "WHERE a.tipo = ?"
        parametros.append(tipo)

    parametros.append(limite)

    with closing(conectar(caminho_banco)) as conexao:
        linhas = conexao.execute(
            f"""
            SELECT
                i.id AS incidente_id,
                i.inicio,
                i.fim,
                i.duracao_segundos,
                i.motivo,
                a.id AS alvo_id,
                a.nome AS alvo_nome,
                a.tipo,
                s.id AS sonda_id,
                s.identificador AS sonda_identificador
            FROM incidentes AS i
            INNER JOIN alvos AS a
                ON a.id = i.alvo_id
            INNER JOIN sondas AS s
                ON s.id = i.sonda_id
            {filtro_tipo}
            ORDER BY
                i.inicio DESC,
                i.id DESC
            LIMIT ?
            """,
            parametros,
        ).fetchall()

    return [
        {
            "incidente_id": linha["incidente_id"],
            "sonda_id": linha["sonda_id"],
            "sonda": linha["sonda_identificador"],
            "alvo_id": linha["alvo_id"],
            "alvo": linha["alvo_nome"],
            "tipo": linha["tipo"],
            "inicio": linha["inicio"],
            "fim": linha["fim"],
            "duracao_segundos": linha[
                "duracao_segundos"
            ],
            "motivo": linha["motivo"],
            "aberto": linha["fim"] is None,
        }
        for linha in linhas
    ]


def calcular_disponibilidade_alvo(
    medicoes: list,
    inicio_periodo: datetime,
    fim_periodo: datetime,
) -> dict[str, float | int | str | None]:
    """Calcula a disponibilidade ponderada pelo tempo.

    Cada medição define o estado do alvo até a medição seguinte.

    Uma medição anterior ao início da janela pode determinar o estado
    inicial, mas a disponibilidade somente é calculada quando existe
    pelo menos uma nova medição dentro do período solicitado.

    Isso evita declarar 100% de disponibilidade quando a sonda deixou
    de enviar resultados durante todo o período.
    """

    resultado_sem_dados = {
        "disponibilidade_percentual": None,
        "estado_periodo": "sem_dados",
        "segundos_monitorados": 0.0,
        "segundos_online": 0.0,
        "total_medicoes": 0,
    }

    if not medicoes:
        return resultado_sem_dados

    medicao_anterior = None
    medicoes_periodo = []

    for medicao in medicoes:
        instante = converter_instante(
            medicao["instante"]
        )

        if instante < inicio_periodo:
            medicao_anterior = medicao
        elif instante <= fim_periodo:
            medicoes_periodo.append(medicao)

    total_no_periodo = len(medicoes_periodo)

    if total_no_periodo == 0:
        return resultado_sem_dados

    if medicao_anterior is not None:
        cursor = inicio_periodo
        estado_atual = bool(
            medicao_anterior["sucesso"]
        )
    else:
        primeira = medicoes_periodo.pop(0)
        cursor = converter_instante(
            primeira["instante"]
        )
        estado_atual = bool(
            primeira["sucesso"]
        )

    segundos_monitorados = 0.0
    segundos_online = 0.0

    for medicao in medicoes_periodo:
        instante = converter_instante(
            medicao["instante"]
        )

        duracao = max(
            0.0,
            (instante - cursor).total_seconds(),
        )

        segundos_monitorados += duracao

        if estado_atual:
            segundos_online += duracao

        estado_atual = bool(
            medicao["sucesso"]
        )
        cursor = instante

    duracao_final = max(
        0.0,
        (fim_periodo - cursor).total_seconds(),
    )

    segundos_monitorados += duracao_final

    if estado_atual:
        segundos_online += duracao_final

    if segundos_monitorados == 0:
        percentual = None
        estado_periodo = "sem_dados"
    else:
        percentual = round(
            segundos_online
            / segundos_monitorados
            * 100,
            2,
        )
        estado_periodo = "calculado"

    return {
        "disponibilidade_percentual": percentual,
        "estado_periodo": estado_periodo,
        "segundos_monitorados": round(
            segundos_monitorados,
            2,
        ),
        "segundos_online": round(
            segundos_online,
            2,
        ),
        "total_medicoes": total_no_periodo,
    }

def consultar_disponibilidade(
    dias: int,
    caminho_banco: str | Path | None = None,
    fim_periodo: datetime | None = None,
) -> list[dict[str, Any]]:
    """Calcula a disponibilidade de cada alvo ativo."""

    fim_periodo = fim_periodo or agora_utc()
    inicio_periodo = fim_periodo - timedelta(
        days=dias
    )

    with closing(conectar(caminho_banco)) as conexao:
        alvos = conexao.execute(
            """
            SELECT
                a.id AS alvo_id,
                a.nome AS alvo_nome,
                a.tipo,
                s.id AS sonda_id,
                s.identificador AS sonda_identificador
            FROM alvos AS a
            INNER JOIN sondas AS s
                ON s.id = a.sonda_id
            WHERE a.ativo = 1
              AND s.ativa = 1
            ORDER BY
                s.identificador,
                a.nome
            """
        ).fetchall()

        resultado = []

        for alvo in alvos:
            medicoes = conexao.execute(
                """
                SELECT
                    instante,
                    sucesso
                FROM medicoes
                WHERE alvo_id = ?
                  AND instante <= ?
                ORDER BY
                    instante,
                    id
                """,
                (
                    alvo["alvo_id"],
                    para_iso_utc(fim_periodo),
                ),
            ).fetchall()

            calculo = calcular_disponibilidade_alvo(
                medicoes,
                inicio_periodo,
                fim_periodo,
            )

            resultado.append(
                {
                    "sonda_id": alvo["sonda_id"],
                    "sonda": alvo[
                        "sonda_identificador"
                    ],
                    "alvo_id": alvo["alvo_id"],
                    "alvo": alvo["alvo_nome"],
                    "tipo": alvo["tipo"],
                    "periodo_inicio": para_iso_utc(
                        inicio_periodo
                    ),
                    "periodo_fim": para_iso_utc(
                        fim_periodo
                    ),
                    **calculo,
                }
            )

    return resultado


def criar_app(
    caminho_banco: str | Path | None = None,
    api_key: str | None = None,
) -> Flask:
    """Cria e configura a aplicação Flask.

    Na execução real, a chave interna é obtida da variável de ambiente
    NETSONDA_API_KEY.

    Nos testes, uma chave fictícia pode ser fornecida diretamente pelo
    parâmetro api_key. Isso permite testar as rotas protegidas sem usar
    ou revelar a credencial verdadeira.
    """

    app = Flask(__name__)

    # O caminho pode ser diferente durante os testes automatizados.
    app.config["NETSONDA_DB_PATH"] = caminho_banco

    # Na execução real, a chave vem da variável de ambiente.
    # Nos testes, uma chave fictícia pode ser passada diretamente.
    app.config["NETSONDA_API_KEY"] = (
        api_key
        if api_key is not None
        else os.environ.get("NETSONDA_API_KEY")
    )

    inicializar_banco(caminho_banco)

    @app.after_request
    def adicionar_cabecalhos(resposta):
        """Evita que status antigos sejam mantidos no cache."""

        resposta.headers["Cache-Control"] = (
            "no-store, no-cache, must-revalidate"
        )
        return resposta

    def validar_chave_api():
        """Valida a chave interna enviada pelo cliente.

        Essa chave identifica um cliente interno, como o bot. Ela não
        substitui a autorização do usuário pelo chat_id do Telegram.
        """

        chave_configurada = app.config.get(
            "NETSONDA_API_KEY"
        )

        if not chave_configurada:
            return jsonify(
                {
                    "erro": (
                        "A chave interna da API não está "
                        "configurada no servidor."
                    ),
                    "codigo": 503,
                }
            ), 503

        chave_recebida = request.headers.get(
            "X-API-Key",
            "",
        )

        chave_correta = hmac.compare_digest(
            str(chave_recebida),
            str(chave_configurada),
        )

        if not chave_correta:
            return jsonify(
                {
                    "erro": "Chave da API inválida.",
                    "codigo": 401,
                }
            ), 401

        return None

    @app.errorhandler(404)
    def rota_nao_encontrada(_erro):
        """Retorna erro 404 no formato JSON."""

        return jsonify(
            {
                "erro": "Rota não encontrada.",
                "codigo": 404,
            }
        ), 404

    @app.get("/api/status")
    def api_status():
        """Entrega o estado mais recente de cada alvo."""

        dados = consultar_status(
            app.config["NETSONDA_DB_PATH"]
        )

        return jsonify(
            {
                "total": len(dados),
                "alvos": dados,
            }
        )

    @app.route(
        "/soap/status",
        methods=["GET", "POST"],
    )
    def soap_status():
        """Entrega em SOAP/XML o mesmo conteúdo de ``/api/status``."""

        dados = consultar_status(
            app.config["NETSONDA_DB_PATH"]
        )

        return Response(
            gerar_status_soap(dados),
            status=200,
            content_type="application/soap+xml; charset=utf-8",
        )

    @app.get("/api/incidentes")
    def api_incidentes():
        """Entrega o histórico de incidentes."""

        try:
            limite = validar_inteiro_positivo(
                request.args.get("limite"),
                "limite",
                LIMITE_PADRAO_INCIDENTES,
                LIMITE_MAXIMO_INCIDENTES,
            )
        except ValueError as erro:
            return jsonify(
                {
                    "erro": str(erro),
                    "codigo": 400,
                }
            ), 400

        try:
            dados = consultar_incidentes(
                limite=limite,
                tipo=request.args.get("tipo"),
                caminho_banco=app.config[
                    "NETSONDA_DB_PATH"
                ],
            )
        except ValueError as erro:
            return jsonify(
                {
                    "erro": str(erro),
                    "codigo": 400,
                }
            ), 400

        return jsonify(
            {
                "total": len(dados),
                "incidentes": dados,
            }
        )

    @app.get("/api/disponibilidade")
    def api_disponibilidade():
        """Entrega a disponibilidade percentual por alvo."""

        try:
            dias = validar_inteiro_positivo(
                request.args.get("dias"),
                "dias",
                1,
                LIMITE_MAXIMO_DIAS,
            )
        except ValueError as erro:
            return jsonify(
                {
                    "erro": str(erro),
                    "codigo": 400,
                }
            ), 400

        dados = consultar_disponibilidade(
            dias=dias,
            caminho_banco=app.config[
                "NETSONDA_DB_PATH"
            ],
        )

        return jsonify(
            {
                "dias": dias,
                "total": len(dados),
                "alvos": dados,
            }
        )

    @app.get("/api/sondas")
    def api_sondas():
        """Lista as sondas e o estado de comunicação."""

        dados = listar_sondas(
            caminho_banco=app.config["NETSONDA_DB_PATH"],
            limite_sem_comunicacao_segundos=(
                LIMITE_SEM_COMUNICACAO_SEGUNDOS
            ),
        )

        return jsonify(
            {
                "total": len(dados),
                "sondas": dados,
            }
        )

    @app.post("/api/comandos/sondas")
    def api_enfileirar_comando_sonda():
        """Valida e enfileira um comando remoto para uma sonda."""

        erro_chave = validar_chave_api()

        if erro_chave is not None:
            return erro_chave

        dados = request.get_json(silent=True)

        if not isinstance(dados, dict):
            return jsonify(
                {
                    "erro": "O corpo deve ser um objeto JSON.",
                    "codigo": 400,
                }
            ), 400

        try:
            comando = enfileirar_comando(
                tipo=dados.get("tipo", ""),
                parametros=dados.get("parametros", {}),
                identificador_sonda=dados.get("sonda"),
                solicitado_por=dados.get("solicitado_por"),
                caminho_banco=app.config["NETSONDA_DB_PATH"],
            )
        except ValueError as erro:
            return jsonify(
                {
                    "erro": str(erro),
                    "codigo": 400,
                }
            ), 400

        return jsonify(
            {
                "mensagem": "Comando aguardando entrega à sonda.",
                **comando,
            }
        ), 202

    @app.post("/api/auditoria/comandos")
    def api_registrar_comando():
        """Registra um comando recebido pelo bot.

        Essa rota é protegida pela chave interna da API. O bot envia a
        chave no cabeçalho X-API-Key.

        O campo autorizado informa se o usuário do Telegram pertence à
        lista de chat_ids autorizados. Mesmo as tentativas bloqueadas
        devem ser registradas.
        """

        erro_chave = validar_chave_api()

        if erro_chave is not None:
            return erro_chave

        dados = request.get_json(silent=True)

        if not isinstance(dados, dict):
            return jsonify(
                {
                    "erro": (
                        "O corpo da requisição deve ser "
                        "um objeto JSON."
                    ),
                    "codigo": 400,
                }
            ), 400

        campos_obrigatorios = {
            "chat_id",
            "comando",
            "autorizado",
        }

        campos_ausentes = sorted(
            campo
            for campo in campos_obrigatorios
            if campo not in dados
        )

        if campos_ausentes:
            return jsonify(
                {
                    "erro": (
                        "Campos obrigatórios ausentes: "
                        + ", ".join(campos_ausentes)
                        + "."
                    ),
                    "codigo": 400,
                }
            ), 400

        try:
            registro_id = registrar_comando(
                chat_id=dados["chat_id"],
                usuario=dados.get("usuario"),
                comando=dados["comando"],
                autorizado=dados["autorizado"],
                caminho_banco=app.config[
                    "NETSONDA_DB_PATH"
                ],
            )
        except ValueError as erro:
            return jsonify(
                {
                    "erro": str(erro),
                    "codigo": 400,
                }
            ), 400

        return jsonify(
            {
                "mensagem": (
                    "Comando registrado para auditoria."
                ),
                "registro_id": registro_id,
            }
        ), 201

    return app


app = criar_app()


if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=5000,
        debug=False,
    )
