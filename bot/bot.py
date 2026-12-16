"""Bot do Telegram do NetSonda.

Responsabilidades deste módulo:

- consultar o Telegram por long polling;
- aceitar comandos somente de chat_ids autorizados;
- registrar todos os comandos na auditoria pela API REST;
- consultar status e incidentes pela API REST;
- responder aos administradores pelo Telegram.

O bot não acessa diretamente a BitDogLab nem o banco SQLite. Todas as
consultas e registros são feitos por meio da API REST do NetSonda.

O long polling utiliza somente conexões de saída. Por isso, o bot pode
funcionar atrás de NAT e dentro da rede do campus sem IP público,
webhook ou abertura de portas no firewall.
"""

from __future__ import annotations

import logging
import os
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from typing import Mapping

import requests


LOGGER = logging.getLogger(__name__)

TAMANHO_MAXIMO_MENSAGEM = 4096
LIMITE_PADRAO_HISTORICO = 10
LIMITE_MAXIMO_HISTORICO = 50


@dataclass(frozen=True)
class ConfiguracaoBot:
    """Configurações necessárias para executar o bot."""

    token: str
    chat_ids_autorizados: frozenset[str]
    api_url: str
    api_key: str
    timeout_long_polling: int = 30
    timeout_http: int = 40


def ler_chat_ids_autorizados(
    valor: str | None,
) -> frozenset[str]:
    """Converte a variável de ambiente em chat_ids válidos.

    Os IDs devem ser separados por vírgulas. IDs negativos são aceitos
    porque grupos e supergrupos do Telegram podem utilizá-los.
    """

    if not valor:
        return frozenset()

    resultado = set()

    for item in valor.split(","):
        chat_id = item.strip()

        if not chat_id:
            continue

        parte_numerica = (
            chat_id[1:]
            if chat_id.startswith("-")
            else chat_id
        )

        if not parte_numerica.isdigit():
            LOGGER.warning(
                "Um chat_id configurado foi ignorado "
                "porque não é numérico."
            )
            continue

        resultado.add(chat_id)

    return frozenset(resultado)


def carregar_configuracao(
    ambiente: Mapping[str, str] | None = None,
) -> ConfiguracaoBot:
    """Carrega e valida as variáveis de ambiente do bot."""

    ambiente = ambiente if ambiente is not None else os.environ

    token = ambiente.get(
        "TELEGRAM_BOT_TOKEN",
        "",
    ).strip()

    api_url = ambiente.get(
        "NETSONDA_API_URL",
        "http://127.0.0.1:5000",
    ).strip().rstrip("/")

    api_key = ambiente.get(
        "NETSONDA_API_KEY",
        "",
    ).strip()

    chat_ids = ler_chat_ids_autorizados(
        ambiente.get(
            "TELEGRAM_CHAT_IDS_AUTORIZADOS"
        )
    )

    erros = []

    if not token:
        erros.append("TELEGRAM_BOT_TOKEN")

    if not chat_ids:
        erros.append(
            "TELEGRAM_CHAT_IDS_AUTORIZADOS"
        )

    if not api_url:
        erros.append("NETSONDA_API_URL")

    if not api_key:
        erros.append("NETSONDA_API_KEY")

    if erros:
        raise RuntimeError(
            "Configurações ausentes ou inválidas: "
            + ", ".join(erros)
            + "."
        )

    return ConfiguracaoBot(
        token=token,
        chat_ids_autorizados=chat_ids,
        api_url=api_url,
        api_key=api_key,
    )


class ClienteTelegram:
    """Cliente mínimo da Telegram Bot API."""

    def __init__(
        self,
        token: str,
        sessao: requests.Session | None = None,
        timeout_http: int = 40,
    ) -> None:
        """Configura a URL da Bot API e a sessão HTTP."""

        if not token:
            raise ValueError(
                "O token do Telegram é obrigatório."
            )

        self._url_base = (
            f"https://api.telegram.org/bot{token}"
        )

        self._sessao = sessao or requests.Session()
        self._timeout_http = timeout_http

    def executar_metodo(
        self,
        metodo: str,
        dados: dict[str, Any] | None = None,
        timeout: int | None = None,
    ) -> Any:
        """Executa um método da Telegram Bot API."""

        resposta = self._sessao.post(
            f"{self._url_base}/{metodo}",
            json=dados or {},
            timeout=timeout or self._timeout_http,
        )

        resposta.raise_for_status()
        conteudo = resposta.json()

        if not conteudo.get("ok"):
            descricao = conteudo.get(
                "description",
                "Erro desconhecido da Bot API.",
            )

            raise RuntimeError(
                f"Telegram recusou a operação: {descricao}"
            )

        return conteudo.get("result")

    def obter_atualizacoes(
        self,
        offset: int | None,
        timeout_long_polling: int,
    ) -> list[dict[str, Any]]:
        """Aguarda novas mensagens pelo método getUpdates."""

        dados: dict[str, Any] = {
            "timeout": timeout_long_polling,
            "allowed_updates": ["message"],
        }

        if offset is not None:
            dados["offset"] = offset

        resultado = self.executar_metodo(
            "getUpdates",
            dados=dados,
            timeout=timeout_long_polling + 10,
        )

        if not isinstance(resultado, list):
            raise RuntimeError(
                "O Telegram retornou atualizações inválidas."
            )

        return resultado

    def enviar_mensagem(
        self,
        chat_id: str | int,
        texto: str,
    ) -> None:
        """Envia uma mensagem de texto para um chat."""

        texto = texto.strip()

        if not texto:
            return

        for parte in dividir_mensagem(texto):
            self.executar_metodo(
                "sendMessage",
                dados={
                    "chat_id": chat_id,
                    "text": parte,
                },
            )


class ClienteApiNetSonda:
    """Cliente HTTP da API REST do NetSonda."""

    def __init__(
        self,
        api_url: str,
        api_key: str,
        sessao: requests.Session | None = None,
        timeout_http: int = 10,
    ) -> None:
        """Configura o endereço e a chave interna da API."""

        if not api_url:
            raise ValueError(
                "A URL da API é obrigatória."
            )

        if not api_key:
            raise ValueError(
                "A chave interna da API é obrigatória."
            )

        self._api_url = api_url.rstrip("/")
        self._api_key = api_key
        self._sessao = sessao or requests.Session()
        self._timeout_http = timeout_http

    def consultar_status(self) -> dict[str, Any]:
        """Consulta o estado atual dos alvos."""

        resposta = self._sessao.get(
            f"{self._api_url}/api/status",
            timeout=self._timeout_http,
        )

        resposta.raise_for_status()
        return resposta.json()

    def consultar_incidentes(
        self,
        limite: int,
        tipo: str | None = None,
    ) -> dict[str, Any]:
        """Consulta os incidentes mais recentes."""

        resposta = self._sessao.get(
            f"{self._api_url}/api/incidentes",
            params={
                "limite": limite,
                **({"tipo": tipo} if tipo else {}),
            },
            timeout=self._timeout_http,
        )

        resposta.raise_for_status()
        return resposta.json()

    def consultar_disponibilidade(
        self,
        dias: int,
    ) -> dict[str, Any]:
        """Consulta a disponibilidade dos alvos no período."""

        resposta = self._sessao.get(
            f"{self._api_url}/api/disponibilidade",
            params={"dias": dias},
            timeout=self._timeout_http,
        )
        resposta.raise_for_status()
        return resposta.json()

    def consultar_sondas(self) -> dict[str, Any]:
        """Consulta as sondas cadastradas e sua comunicação."""

        resposta = self._sessao.get(
            f"{self._api_url}/api/sondas",
            timeout=self._timeout_http,
        )
        resposta.raise_for_status()
        return resposta.json()

    def enviar_comando_sonda(
        self,
        tipo: str,
        parametros: dict[str, Any],
        sonda: str | None,
        solicitado_por: str | None,
    ) -> dict[str, Any]:
        """Enfileira um comando remoto por uma rota protegida."""

        resposta = self._sessao.post(
            f"{self._api_url}/api/comandos/sondas",
            headers={"X-API-Key": self._api_key},
            json={
                "tipo": tipo,
                "parametros": parametros,
                "sonda": sonda,
                "solicitado_por": solicitado_por,
            },
            timeout=self._timeout_http,
        )
        resposta.raise_for_status()
        return resposta.json()

    def registrar_auditoria(
        self,
        chat_id: str | int,
        usuario: str | None,
        comando: str,
        autorizado: bool,
    ) -> dict[str, Any]:
        """Registra um comando na auditoria pela API."""

        resposta = self._sessao.post(
            (
                f"{self._api_url}"
                "/api/auditoria/comandos"
            ),
            headers={
                "X-API-Key": self._api_key,
            },
            json={
                "chat_id": str(chat_id),
                "usuario": usuario,
                "comando": comando,
                "autorizado": autorizado,
            },
            timeout=self._timeout_http,
        )

        resposta.raise_for_status()
        return resposta.json()


def dividir_mensagem(
    texto: str,
    tamanho_maximo: int = TAMANHO_MAXIMO_MENSAGEM,
) -> list[str]:
    """Divide mensagens que excedem o limite do Telegram."""

    if len(texto) <= tamanho_maximo:
        return [texto]

    partes = []
    restante = texto

    while restante:
        if len(restante) <= tamanho_maximo:
            partes.append(restante)
            break

        posicao = restante.rfind(
            "\n",
            0,
            tamanho_maximo,
        )

        if posicao <= 0:
            posicao = tamanho_maximo

        partes.append(
            restante[:posicao].rstrip()
        )

        restante = restante[posicao:].lstrip()

    return partes


def extrair_comando(
    texto: str,
) -> tuple[str | None, list[str]]:
    """Extrai o comando e seus argumentos.

    O Telegram pode entregar comandos como /status ou
    /status@NomeDoBot. A menção ao bot é removida.
    """

    if not isinstance(texto, str):
        return None, []

    texto = texto.strip()

    if not texto.startswith("/"):
        return None, []

    partes = texto.split()

    comando = partes[0].lower()

    if "@" in comando:
        comando = comando.split("@", 1)[0]

    return comando, partes[1:]


def obter_nome_usuario(
    mensagem: dict[str, Any],
) -> str | None:
    """Obtém um nome identificável do remetente."""

    remetente = mensagem.get("from")

    if not isinstance(remetente, dict):
        return None

    username = remetente.get("username")

    if isinstance(username, str) and username.strip():
        return username.strip()

    nomes = [
        remetente.get("first_name"),
        remetente.get("last_name"),
    ]

    nome_completo = " ".join(
        nome.strip()
        for nome in nomes
        if isinstance(nome, str) and nome.strip()
    )

    return nome_completo or None


def formatar_instante(
    valor: str | None,
) -> str:
    """Converte um instante ISO para horário local."""

    if not valor:
        return "-"

    try:
        instante = datetime.fromisoformat(
            valor.replace("Z", "+00:00")
        )

        return instante.astimezone().strftime(
            "%d/%m/%Y %H:%M:%S"
        )

    except (TypeError, ValueError):
        return str(valor)


def formatar_status(
    dados: dict[str, Any],
) -> str:
    """Transforma o JSON de status em mensagem legível."""

    alvos = dados.get("alvos", [])

    if not isinstance(alvos, list) or not alvos:
        return (
            "Nenhum alvo ativo foi encontrado no NetSonda."
        )

    linhas = ["📡 STATUS DO NETSONDA", ""]

    for alvo in alvos:
        estado = alvo.get(
            "estado",
            "desconhecido",
        )

        if estado == "online":
            icone = "🟢"
        elif estado == "offline":
            icone = "🔴"
        elif estado == "sem_comunicacao":
            icone = "🟠"
        else:
            icone = "⚪"

        nome = alvo.get("alvo", "Alvo sem nome")
        sonda = alvo.get("sonda", "Sonda desconhecida")
        tipo = str(
            alvo.get("tipo", "-")
        ).upper()

        latencia = alvo.get("latencia_ms")

        if latencia is None:
            texto_latencia = "-"
        else:
            texto_latencia = f"{latencia:.2f} ms"

        linhas.extend(
            [
                f"{icone} {nome}",
                f"Sonda: {sonda}",
                f"Tipo: {tipo}",
                f"Estado: {estado}",
                f"Latência: {texto_latencia}",
                (
                    "Última medição: "
                    + formatar_instante(
                        alvo.get("instante")
                    )
                ),
                "",
            ]
        )

    return "\n".join(linhas).rstrip()


def formatar_duracao(
    segundos: float | int | None,
) -> str:
    """Converte uma duração em texto legível."""

    if segundos is None:
        return "em andamento"

    total = max(0, int(round(segundos)))

    horas, restante = divmod(total, 3600)
    minutos, segundos_restantes = divmod(
        restante,
        60,
    )

    partes = []

    if horas:
        partes.append(f"{horas} h")

    if minutos:
        partes.append(f"{minutos} min")

    if segundos_restantes or not partes:
        partes.append(f"{segundos_restantes} s")

    return " ".join(partes)


def formatar_historico(
    dados: dict[str, Any],
) -> str:
    """Transforma o histórico em mensagem legível."""

    incidentes = dados.get("incidentes", [])

    if not isinstance(incidentes, list) or not incidentes:
        return "Nenhum incidente foi encontrado."

    linhas = ["📋 HISTÓRICO DE INCIDENTES", ""]

    for incidente in incidentes:
        aberto = bool(
            incidente.get("aberto")
        )

        icone = "🔴" if aberto else "🟢"
        situacao = "ABERTO" if aberto else "ENCERRADO"

        linhas.extend(
            [
                (
                    f"{icone} {incidente.get('alvo', '-')}"
                ),
                (
                    "Sonda: "
                    f"{incidente.get('sonda', '-')}"
                ),
                f"Situação: {situacao}",
                (
                    "Início: "
                    + formatar_instante(
                        incidente.get("inicio")
                    )
                ),
                (
                    "Fim: "
                    + formatar_instante(
                        incidente.get("fim")
                    )
                ),
                (
                    "Duração: "
                    + formatar_duracao(
                        incidente.get(
                            "duracao_segundos"
                        )
                    )
                ),
                (
                    "Motivo: "
                    f"{incidente.get('motivo') or '-'}"
                ),
                "",
            ]
        )

    return "\n".join(linhas).rstrip()


def formatar_disponibilidade(dados: dict[str, Any]) -> str:
    """Transforma a disponibilidade da API em mensagem curta."""

    alvos = dados.get("alvos", [])
    dias = dados.get("dias", "-")

    if not isinstance(alvos, list) or not alvos:
        return "Nenhum alvo foi encontrado para o período."

    linhas = [f"📊 DISPONIBILIDADE — {dias} DIA(S)", ""]

    for alvo in alvos:
        percentual = alvo.get("disponibilidade_percentual")

        if percentual is None:
            texto = "sem dados"
        else:
            texto = f"{float(percentual):.2f}%"

        linhas.extend(
            [
                f"• {alvo.get('alvo', '-')}",
                f"  Sonda: {alvo.get('sonda', '-')}",
                f"  Disponibilidade: {texto}",
                f"  Medições: {alvo.get('total_medicoes', 0)}",
                "",
            ]
        )

    return "\n".join(linhas).rstrip()


def formatar_sondas(dados: dict[str, Any]) -> str:
    """Transforma a lista de sondas em mensagem legível."""

    sondas = dados.get("sondas", [])

    if not isinstance(sondas, list) or not sondas:
        return "Nenhuma sonda ativa foi encontrada."

    linhas = ["🛰️ SONDAS DO NETSONDA", ""]

    for sonda in sondas:
        estado = sonda.get("estado", "desconhecido")
        icone = "🟢" if estado == "online" else "🟠"
        linhas.extend(
            [
                f"{icone} {sonda.get('identificador', '-')}",
                f"Descrição: {sonda.get('descricao') or '-'}",
                f"Estado: {estado}",
                f"Alvos ativos: {sonda.get('total_alvos', 0)}",
                (
                    "Última medição: "
                    + formatar_instante(sonda.get("ultima_medicao"))
                ),
                "",
            ]
        )

    return "\n".join(linhas).rstrip()


def validar_dias(argumentos: list[str]) -> int:
    """Valida o período do comando /disponibilidade."""

    if len(argumentos) != 1:
        raise ValueError("Uso correto: /disponibilidade DIAS.")

    try:
        dias = int(argumentos[0])
    except ValueError as erro:
        raise ValueError("A quantidade de dias deve ser inteira.") from erro

    if dias < 1 or dias > 3650:
        raise ValueError("A quantidade de dias deve estar entre 1 e 3650.")

    return dias


def interpretar_historico(
    argumentos: list[str],
) -> tuple[int, str | None]:
    """Aceita /historico, /historico N e /historico TIPO [N]."""

    if not argumentos:
        return LIMITE_PADRAO_HISTORICO, None

    primeiro = argumentos[0].lower()

    if primeiro in {"tcp", "dns", "http"}:
        limite = validar_limite_historico(argumentos[1:])
        return limite, primeiro

    return validar_limite_historico(argumentos), None


def separar_host_porta(valor: str) -> tuple[str, int]:
    """Separa HOST:PORTA usado em /alvo add."""

    if ":" not in valor:
        raise ValueError("Informe o destino no formato HOST:PORTA.")

    host, porta_texto = valor.rsplit(":", 1)

    if not host.strip():
        raise ValueError("O host do alvo não pode ficar vazio.")

    try:
        porta = int(porta_texto)
    except ValueError as erro:
        raise ValueError("A porta do alvo deve ser inteira.") from erro

    if porta < 1 or porta > 65535:
        raise ValueError("A porta deve estar entre 1 e 65535.")

    return host.strip(), porta


def interpretar_comando_remoto(
    comando: str,
    argumentos: list[str],
) -> tuple[str, dict[str, Any], str | None]:
    """Valida a sintaxe Telegram e cria o comando destinado à placa."""

    if comando == "/alvo":
        if not argumentos:
            raise ValueError(
                "Use /alvo add NOME HOST:PORTA [SONDA] ou "
                "/alvo del NOME [SONDA]."
            )

        acao = argumentos[0].lower()

        if acao == "add" and len(argumentos) in {3, 4}:
            host, porta = separar_host_porta(argumentos[2])
            sonda = argumentos[3] if len(argumentos) == 4 else None
            return (
                "alvo_add",
                {
                    "nome": argumentos[1],
                    "tipo": "tcp",
                    "host": host,
                    "porta": porta,
                },
                sonda,
            )

        if acao == "del" and len(argumentos) in {2, 3}:
            sonda = argumentos[2] if len(argumentos) == 3 else None
            return "alvo_del", {"nome": argumentos[1]}, sonda

        raise ValueError(
            "Use /alvo add NOME HOST:PORTA [SONDA] ou "
            "/alvo del NOME [SONDA]."
        )

    if comando == "/intervalo":
        if len(argumentos) not in {1, 2}:
            raise ValueError("Use /intervalo SEGUNDOS [SONDA].")

        try:
            segundos = int(argumentos[0])
        except ValueError as erro:
            raise ValueError("O intervalo deve ser inteiro.") from erro

        if segundos < 10 or segundos > 3600:
            raise ValueError("O intervalo deve ficar entre 10 e 3600 segundos.")

        sonda = argumentos[1] if len(argumentos) == 2 else None
        return "intervalo", {"segundos": segundos}, sonda

    if comando == "/testar":
        if len(argumentos) > 1:
            raise ValueError("Use /testar [SONDA].")

        return "testar", {}, argumentos[0] if argumentos else None

    if comando == "/silenciar":
        if len(argumentos) not in {1, 2}:
            raise ValueError("Use /silenciar MINUTOS [SONDA].")

        try:
            minutos = int(argumentos[0])
        except ValueError as erro:
            raise ValueError("A duração deve ser inteira.") from erro

        if minutos < 1 or minutos > 1440:
            raise ValueError("A duração deve ficar entre 1 e 1440 minutos.")

        sonda = argumentos[1] if len(argumentos) == 2 else None
        return "silenciar", {"minutos": minutos}, sonda

    raise ValueError("Comando remoto desconhecido.")


def mensagem_ajuda() -> str:
    """Retorna a lista de comandos permitidos."""

    return (
        "🤖 NETSONDA\n\n"
        "Comandos disponíveis:\n"
        "/status - mostra o estado atual dos alvos\n"
        "/historico - mostra os 10 incidentes mais recentes\n"
        "/historico N - mostra até N incidentes, máximo 50\n"
        "/historico TIPO [N] - filtra por tcp, dns ou http\n"
        "/disponibilidade DIAS - calcula a disponibilidade\n"
        "/sondas - mostra as sondas e sua comunicação\n\n"
        "Comandos enviados à placa:\n"
        "/alvo add NOME HOST:PORTA [SONDA]\n"
        "/alvo del NOME [SONDA]\n"
        "/intervalo SEGUNDOS [SONDA]\n"
        "/testar [SONDA]\n"
        "/silenciar MINUTOS [SONDA]\n"
        "/ajuda - mostra esta mensagem"
    )


def validar_limite_historico(
    argumentos: list[str],
) -> int:
    """Valida o limite opcional do comando /historico."""

    if not argumentos:
        return LIMITE_PADRAO_HISTORICO

    if len(argumentos) != 1:
        raise ValueError(
            "Uso correto: /historico ou /historico N."
        )

    try:
        limite = int(argumentos[0])
    except ValueError as erro:
        raise ValueError(
            "O limite do histórico deve ser um número inteiro."
        ) from erro

    if limite < 1 or limite > LIMITE_MAXIMO_HISTORICO:
        raise ValueError(
            "O limite do histórico deve estar entre 1 e 50."
        )

    return limite


class ProcessadorBot:
    """Processa atualizações recebidas do Telegram."""

    def __init__(
        self,
        telegram: ClienteTelegram,
        api: ClienteApiNetSonda,
        chat_ids_autorizados: frozenset[str],
    ) -> None:
        """Recebe os clientes e a lista de autorização."""

        self.telegram = telegram
        self.api = api
        self.chat_ids_autorizados = (
            chat_ids_autorizados
        )

    def registrar_auditoria(
        self,
        chat_id: str,
        usuario: str | None,
        texto: str,
        autorizado: bool,
    ) -> None:
        """Registra o comando sem interromper o bot em caso de erro."""

        try:
            self.api.registrar_auditoria(
                chat_id=chat_id,
                usuario=usuario,
                comando=texto,
                autorizado=autorizado,
            )

        except Exception:
            LOGGER.exception(
                "Não foi possível registrar o comando "
                "na auditoria."
            )

    def processar_atualizacao(
        self,
        atualizacao: dict[str, Any],
    ) -> None:
        """Processa uma atualização entregue pelo Telegram."""

        mensagem = atualizacao.get("message")

        if not isinstance(mensagem, dict):
            return

        texto = mensagem.get("text")

        if not isinstance(texto, str):
            return

        comando, argumentos = extrair_comando(texto)

        # Mensagens comuns não são comandos e são ignoradas.
        if comando is None:
            return

        chat = mensagem.get("chat")

        if not isinstance(chat, dict):
            return

        chat_id_bruto = chat.get("id")

        if chat_id_bruto is None:
            return

        chat_id = str(chat_id_bruto)
        usuario = obter_nome_usuario(mensagem)

        autorizado = (
            chat_id in self.chat_ids_autorizados
        )

        # Todos os comandos são auditados, inclusive bloqueados.
        self.registrar_auditoria(
            chat_id=chat_id,
            usuario=usuario,
            texto=texto.strip(),
            autorizado=autorizado,
        )

        if not autorizado:
            LOGGER.warning(
                "Comando ignorado de chat_id não autorizado."
            )
            return

        try:
            if comando in {"/start", "/ajuda"}:
                resposta = mensagem_ajuda()

            elif comando == "/status":
                dados = self.api.consultar_status()
                resposta = formatar_status(dados)

            elif comando == "/historico":
                limite, tipo = interpretar_historico(
                    argumentos
                )

                dados = self.api.consultar_incidentes(
                    limite,
                    tipo=tipo,
                )

                resposta = formatar_historico(dados)

            elif comando == "/disponibilidade":
                dias = validar_dias(argumentos)
                dados = self.api.consultar_disponibilidade(dias)
                resposta = formatar_disponibilidade(dados)

            elif comando == "/sondas":
                if argumentos:
                    raise ValueError("Uso correto: /sondas.")

                dados = self.api.consultar_sondas()
                resposta = formatar_sondas(dados)

            elif comando in {
                "/alvo",
                "/intervalo",
                "/testar",
                "/silenciar",
            }:
                tipo, parametros, sonda = interpretar_comando_remoto(
                    comando,
                    argumentos,
                )
                dados = self.api.enviar_comando_sonda(
                    tipo=tipo,
                    parametros=parametros,
                    sonda=sonda,
                    solicitado_por=usuario or chat_id,
                )
                resposta = (
                    "✅ Comando aceito e aguardando a placa.\n"
                    f"Sonda: {dados.get('sonda', '-')}\n"
                    f"Comando: {dados.get('tipo', tipo)}\n"
                    f"ID: {dados.get('comando_id', '-')}"
                )

            else:
                resposta = (
                    "Comando não reconhecido.\n\n"
                    + mensagem_ajuda()
                )

        except ValueError as erro:
            resposta = f"⚠️ {erro}"

        except requests.RequestException:
            LOGGER.exception(
                "Falha de comunicação com a API REST."
            )

            resposta = (
                "⚠️ Não foi possível consultar o NetSonda. "
                "Verifique se a API REST está em execução."
            )

        except Exception:
            LOGGER.exception(
                "Erro inesperado ao processar o comando."
            )

            resposta = (
                "⚠️ Ocorreu um erro interno ao processar "
                "o comando."
            )

        self.telegram.enviar_mensagem(
            chat_id=chat_id,
            texto=resposta,
        )


def executar_bot(
    configuracao: ConfiguracaoBot | None = None,
) -> None:
    """Executa continuamente o long polling."""

    configuracao = (
        configuracao or carregar_configuracao()
    )

    telegram = ClienteTelegram(
        token=configuracao.token,
        timeout_http=configuracao.timeout_http,
    )

    api = ClienteApiNetSonda(
        api_url=configuracao.api_url,
        api_key=configuracao.api_key,
    )

    processador = ProcessadorBot(
        telegram=telegram,
        api=api,
        chat_ids_autorizados=(
            configuracao.chat_ids_autorizados
        ),
    )

    offset = None

    LOGGER.info(
        "Bot iniciado com long polling. "
        "Usuários autorizados: %d.",
        len(configuracao.chat_ids_autorizados),
    )

    while True:
        try:
            atualizacoes = telegram.obter_atualizacoes(
                offset=offset,
                timeout_long_polling=(
                    configuracao.timeout_long_polling
                ),
            )

            for atualizacao in atualizacoes:
                update_id = atualizacao.get(
                    "update_id"
                )

                try:
                    processador.processar_atualizacao(
                        atualizacao
                    )
                finally:
                    if isinstance(update_id, int):
                        offset = update_id + 1

        except requests.RequestException:
            LOGGER.exception(
                "Falha de conexão com o Telegram. "
                "Nova tentativa em 5 segundos."
            )
            time.sleep(5)

        except RuntimeError:
            LOGGER.exception(
                "O Telegram recusou ou retornou uma "
                "resposta inválida. Nova tentativa em "
                "5 segundos."
            )
            time.sleep(5)

        except KeyboardInterrupt:
            LOGGER.info("Bot encerrado pelo usuário.")
            break

        except Exception:
            LOGGER.exception(
                "Erro inesperado no long polling. "
                "Nova tentativa em 5 segundos."
            )
            time.sleep(5)


def configurar_logging() -> None:
    """Configura as mensagens exibidas no terminal."""

    logging.basicConfig(
        level=logging.INFO,
        format=(
            "%(asctime)s | %(levelname)s | "
            "%(threadName)s | %(message)s"
        ),
    )


if __name__ == "__main__":
    configurar_logging()
    executar_bot()
