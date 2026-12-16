"""Programa principal da BitDogLab no NetSonda.

Fluxo executado:

1. conecta a placa ao Wi-Fi;
2. abre uma conexão TCP com o servidor central;
3. autentica a sonda usando identificador e token;
4. cadastra ou atualiza os alvos;
5. executa testes TCP, DNS e HTTP;
6. atualiza matriz, LED RGB, OLED e buzzer;
7. envia cada medição como uma linha JSON;
8. repete o ciclo no intervalo configurado;
9. reconecta automaticamente após falhas.

A placa inicia a conexão com o servidor. O servidor não inicia uma
conexão com a placa.
"""

import gc
import socket
import time

try:
    import ujson as json
except ImportError:
    import json

import network

import config

from hardware import HardwareNetSonda
from testes_rede import executar_todos


TAMANHO_LEITURA_SOCKET = 256
TAMANHO_MAXIMO_RESPOSTA = 16 * 1024
TIMEOUT_SERVIDOR_SEGUNDOS = 10
ARQUIVO_ESTADO_REMOTO = "estado_remoto.json"


class LeitorLinhas:
    """Lê respostas JSON delimitadas por nova linha."""

    def __init__(self, conexao):
        self.conexao = conexao
        self.buffer = b""

    def readline(self):
        """Lê uma linha completa do socket."""

        while b"\n" not in self.buffer:
            parte = self.conexao.recv(
                TAMANHO_LEITURA_SOCKET
            )

            if not parte:
                raise OSError(
                    "O servidor encerrou a conexão."
                )

            self.buffer += parte

            if len(self.buffer) > TAMANHO_MAXIMO_RESPOSTA:
                raise OSError(
                    "A resposta ultrapassou 16 KiB."
                )

        linha, self.buffer = self.buffer.split(
            b"\n",
            1,
        )

        return linha.rstrip(b"\r")


def validar_configuracao():
    """Valida os campos essenciais do config.py."""

    campos_texto = (
        (
            "WIFI_SSID",
            config.WIFI_SSID,
        ),
        (
            "WIFI_PASSWORD",
            config.WIFI_PASSWORD,
        ),
        (
            "SONDA_IDENTIFICADOR",
            config.SONDA_IDENTIFICADOR,
        ),
        (
            "SONDA_TOKEN",
            config.SONDA_TOKEN,
        ),
        (
            "SERVIDOR_HOST",
            config.SERVIDOR_HOST,
        ),
    )

    for nome, valor in campos_texto:
        if not isinstance(valor, str) or not valor.strip():
            raise ValueError(
                "{} deve ser um texto não vazio.".format(
                    nome
                )
            )

    if config.SONDA_TOKEN == (
        "TOKEN_PRIVADO_EXCLUSIVO_DA_SONDA"
    ):
        raise ValueError(
            "Substitua o token fictício no config.py."
        )

    if not isinstance(config.SERVIDOR_PORTA, int):
        raise ValueError(
            "SERVIDOR_PORTA deve ser um número inteiro."
        )

    if (
        config.SERVIDOR_PORTA < 1
        or config.SERVIDOR_PORTA > 65535
    ):
        raise ValueError(
            "SERVIDOR_PORTA deve estar entre 1 e 65535."
        )

    if not isinstance(config.INTERVALO_SEGUNDOS, int):
        raise ValueError(
            "INTERVALO_SEGUNDOS deve ser inteiro."
        )

    if config.INTERVALO_SEGUNDOS <= 0:
        raise ValueError(
            "INTERVALO_SEGUNDOS deve ser positivo."
        )

    if not isinstance(config.ALVOS, list):
        raise ValueError(
            "ALVOS deve ser uma lista."
        )

    if len(config.ALVOS) < 4:
        raise ValueError(
            "Configure pelo menos quatro alvos."
        )

    tipos = set()

    for alvo in config.ALVOS:
        if not isinstance(alvo, dict):
            raise ValueError(
                "Cada alvo deve ser um dicionário."
            )

        tipo = alvo.get("tipo")

        if tipo:
            tipos.add(tipo)

    if len(tipos) < 2:
        raise ValueError(
            "Configure pelo menos dois tipos de alvo."
        )


def carregar_estado_remoto():
    """Combina a configuração original com alterações persistidas."""

    estado = {
        "intervalo": config.INTERVALO_SEGUNDOS,
        "alvos_adicionados": [],
        "alvos_removidos": [],
    }

    try:
        with open(ARQUIVO_ESTADO_REMOTO, "r") as arquivo:
            carregado = json.load(arquivo)

        if isinstance(carregado, dict):
            estado.update(carregado)
    except OSError:
        pass
    except Exception as erro:
        print("Estado remoto inválido, ignorado:", erro)

    removidos = [
        str(nome).lower()
        for nome in estado.get("alvos_removidos", [])
    ]

    alvos = [
        dict(alvo)
        for alvo in config.ALVOS
        if str(alvo.get("nome", "")).lower() not in removidos
    ]

    for adicionado in estado.get("alvos_adicionados", []):
        if not isinstance(adicionado, dict):
            continue

        nome = str(adicionado.get("nome", "")).lower()
        alvos = [
            alvo
            for alvo in alvos
            if str(alvo.get("nome", "")).lower() != nome
        ]
        alvos.append(dict(adicionado))

    intervalo = estado.get("intervalo", config.INTERVALO_SEGUNDOS)

    if not isinstance(intervalo, int) or intervalo < 10:
        intervalo = config.INTERVALO_SEGUNDOS

    return estado, alvos, intervalo


def salvar_estado_remoto(estado):
    """Persiste alterações para que sobrevivam ao reinício da placa."""

    with open(ARQUIVO_ESTADO_REMOTO, "w") as arquivo:
        json.dump(estado, arquivo)


def descricao_status_wifi(codigo):
    """Traduz códigos de estado do Wi-Fi."""

    estados = {
        network.STAT_IDLE: "interface ociosa",
        network.STAT_CONNECTING: "conectando",
        2: "associado, aguardando IP",
        network.STAT_WRONG_PASSWORD: "senha incorreta",
        network.STAT_NO_AP_FOUND: "rede não encontrada",
        network.STAT_CONNECT_FAIL: "falha de conexão",
        network.STAT_GOT_IP: "endereço IP recebido",
    }

    return estados.get(
        codigo,
        "estado {}".format(codigo),
    )


def conectar_wifi(
    hardware,
):
    """Conecta a placa à rede Wi-Fi configurada."""

    interface = network.WLAN(
        network.STA_IF
    )

    interface.active(True)

    if interface.isconnected():
        endereco_ip = interface.ifconfig()[0]

        print(
            "Wi-Fi já conectado. IP:",
            endereco_ip,
        )

        hardware.mostrar_mensagem(
            "NetSonda",
            "Wi-Fi conectado",
            endereco_ip,
        )

        return interface

    hardware.definir_led_rgb(
        azul=True
    )

    hardware.mostrar_mensagem(
        "NetSonda",
        "Conectando",
        "ao Wi-Fi...",
    )

    print(
        "Conectando ao Wi-Fi:",
        config.WIFI_SSID,
    )

    interface.connect(
        config.WIFI_SSID,
        config.WIFI_PASSWORD,
    )

    inicio = time.ticks_ms()
    limite_ms = 30 * 1000
    ultimo_status = None

    while not interface.isconnected():
        status = interface.status()

        if status != ultimo_status:
            print(
                "Wi-Fi:",
                descricao_status_wifi(status),
            )

            ultimo_status = status

        if status in (
            network.STAT_WRONG_PASSWORD,
            network.STAT_NO_AP_FOUND,
            network.STAT_CONNECT_FAIL,
        ):
            raise OSError(
                "Falha no Wi-Fi: {}".format(
                    descricao_status_wifi(status)
                )
            )

        if time.ticks_diff(
            time.ticks_ms(),
            inicio,
        ) >= limite_ms:
            raise OSError(
                "Tempo limite da conexão Wi-Fi excedido."
            )

        hardware.aguardar(1)

    endereco_ip = interface.ifconfig()[0]

    print(
        "Wi-Fi conectado. IP:",
        endereco_ip,
    )

    hardware.mostrar_mensagem(
        "NetSonda",
        "Wi-Fi conectado",
        endereco_ip,
    )

    return interface


def garantir_wifi(
    interface,
    hardware,
):
    """Reconecta o Wi-Fi quando necessário."""

    if interface is not None and interface.isconnected():
        return interface

    return conectar_wifi(
        hardware
    )


def obter_endereco_servidor():
    """Resolve o endereço do servidor TCP."""

    enderecos = socket.getaddrinfo(
        config.SERVIDOR_HOST,
        config.SERVIDOR_PORTA,
        0,
        socket.SOCK_STREAM,
    )

    if not enderecos:
        raise OSError(
            "O endereço do servidor não foi encontrado."
        )

    familia = enderecos[0][0]
    tipo_socket = enderecos[0][1]
    endereco = enderecos[0][-1]

    return (
        familia,
        tipo_socket,
        endereco,
    )


def conectar_servidor(
    hardware,
):
    """Abre uma conexão TCP com o servidor central."""

    hardware.mostrar_conectando()

    print(
        "Conectando ao servidor {}:{}...".format(
            config.SERVIDOR_HOST,
            config.SERVIDOR_PORTA,
        )
    )

    familia, tipo_socket, endereco = (
        obter_endereco_servidor()
    )

    conexao = socket.socket(
        familia,
        tipo_socket,
    )

    conexao.settimeout(
        TIMEOUT_SERVIDOR_SEGUNDOS
    )

    try:
        conexao.connect(endereco)

    except Exception:
        conexao.close()
        raise

    print("Conexão TCP estabelecida.")

    leitor = LeitorLinhas(
        conexao
    )

    return (
        conexao,
        leitor,
    )


def enviar_todos(
    conexao,
    dados,
):
    """Envia todos os bytes mesmo que send envie apenas uma parte."""

    total_enviado = 0

    while total_enviado < len(dados):
        quantidade = conexao.send(
            dados[total_enviado:]
        )

        if quantidade is None:
            quantidade = 0

        if quantidade <= 0:
            raise OSError(
                "Não foi possível enviar os dados."
            )

        total_enviado += quantidade


def enviar_json(
    conexao,
    mensagem,
):
    """Envia uma mensagem JSON terminada por nova linha."""

    texto = json.dumps(
        mensagem
    )

    dados = (
        texto + "\n"
    ).encode("utf-8")

    enviar_todos(
        conexao,
        dados,
    )


def receber_json(
    leitor,
):
    """Recebe e decodifica uma resposta JSON."""

    linha = leitor.readline()

    if not linha:
        raise OSError(
            "O servidor enviou uma resposta vazia."
        )

    try:
        resposta = json.loads(
            linha.decode("utf-8")
        )

    except Exception as erro:
        raise OSError(
            "Resposta JSON inválida: {}".format(erro)
        )

    if not isinstance(resposta, dict):
        raise OSError(
            "A resposta não é um objeto JSON."
        )

    return resposta


def trocar_mensagem(
    conexao,
    leitor,
    mensagem,
):
    """Envia uma mensagem e aguarda sua resposta."""

    enviar_json(
        conexao,
        mensagem,
    )

    resposta = receber_json(
        leitor
    )

    if not resposta.get("ok"):
        codigo = resposta.get(
            "codigo",
            "?",
        )

        detalhe = resposta.get(
            "erro",
            "Erro não informado.",
        )

        raise RuntimeError(
            "Servidor recusou a mensagem: "
            "{} - {}".format(
                codigo,
                detalhe,
            )
        )

    return resposta


def autenticar_sonda(
    conexao,
    leitor,
    hardware,
):
    """Envia a primeira mensagem obrigatória da conexão."""

    print(
        "Autenticando sonda:",
        config.SONDA_IDENTIFICADOR,
    )

    resposta = trocar_mensagem(
        conexao,
        leitor,
        {
            "tipo_mensagem": "autenticacao",
            "sonda": config.SONDA_IDENTIFICADOR,
            "token": config.SONDA_TOKEN,
        },
    )

    sonda_id = resposta.get(
        "sonda_id"
    )

    print(
        "Sonda autenticada. ID interno:",
        sonda_id,
    )

    hardware.mostrar_mensagem(
        "NetSonda",
        "Autenticada",
        config.SONDA_IDENTIFICADOR,
        "ID: {}".format(sonda_id),
    )

    return sonda_id


def cadastrar_alvos(
    conexao,
    leitor,
    alvos_configurados=None,
):
    """Cadastra os alvos e guarda os IDs retornados."""

    alvos_cadastrados = []

    if alvos_configurados is None:
        alvos_configurados = config.ALVOS

    for alvo_configurado in alvos_configurados:
        mensagem = {
            "tipo_mensagem": "alvo",
            "nome": alvo_configurado["nome"],
            "tipo": alvo_configurado["tipo"],
            "host": alvo_configurado["host"],
        }

        if "porta" in alvo_configurado:
            mensagem["porta"] = (
                alvo_configurado["porta"]
            )

        caminho_http = alvo_configurado.get(
            "caminho_http"
        )

        if caminho_http is None:
            caminho_http = alvo_configurado.get(
                "caminho"
            )

        if caminho_http is not None:
            mensagem["caminho_http"] = caminho_http

        resposta = trocar_mensagem(
            conexao,
            leitor,
            mensagem,
        )

        alvo = dict(
            alvo_configurado
        )

        alvo["alvo_id"] = resposta["alvo_id"]

        alvos_cadastrados.append(
            alvo
        )

        print(
            "Alvo cadastrado: {} (ID {})".format(
                alvo["nome"],
                alvo["alvo_id"],
            )
        )

    return alvos_cadastrados


def enviar_medicao(
    conexao,
    leitor,
    alvo,
    resultado,
):
    """Envia uma medição ao servidor central.

    O campo instante é omitido para que o servidor registre seu próprio
    horário UTC. Isso evita depender do relógio interno da placa.
    """

    mensagem = {
        "tipo_mensagem": "medicao",
        "alvo_id": alvo["alvo_id"],
        "sucesso": resultado["sucesso"],
        "latencia_ms": resultado["latencia_ms"],
        "codigo_resposta": resultado[
            "codigo_resposta"
        ],
        "detalhe": resultado["detalhe"],
    }

    return trocar_mensagem(
        conexao,
        leitor,
        mensagem,
    )


def mostrar_resultado(
    alvo,
    resultado,
    resposta,
):
    """Apresenta no Shell o resultado enviado."""

    if resultado["sucesso"]:
        estado = "OK"
    else:
        estado = "FALHA"

    latencia = resultado.get(
        "latencia_ms"
    )

    if latencia is None:
        latencia_texto = "-"
    else:
        latencia_texto = "{} ms".format(
            latencia
        )

    print(
        "[{}] {} | {} | {}".format(
            estado,
            alvo["nome"],
            latencia_texto,
            resultado["detalhe"],
        )
    )

    evento = resposta.get(
        "evento"
    )

    if evento == "queda":
        print(
            "  Servidor registrou uma QUEDA."
        )

    elif evento == "retorno":
        print(
            "  Servidor registrou um RETORNO."
        )


def executar_ciclo(
    conexao,
    leitor,
    alvos,
    hardware,
):
    """Executa, apresenta e envia um ciclo completo."""

    print()
    print("=" * 60)
    print("Iniciando novo ciclo de monitoramento")
    print("=" * 60)

    resultados = executar_todos(
        alvos,
        config.TIMEOUT_REDE_SEGUNDOS,
    )

    resumo_hardware = hardware.atualizar_resultados(
        resultados,
        alvos,
    )

    print(
        "Estado físico: {} OK, {} falha(s).".format(
            resumo_hardware["quantidade_ok"],
            resumo_hardware["quantidade_falha"],
        )
    )

    for alvo, resultado in zip(
        alvos,
        resultados,
    ):
        resposta = enviar_medicao(
            conexao,
            leitor,
            alvo,
            resultado,
        )

        mostrar_resultado(
            alvo,
            resultado,
            resposta,
        )

    gc.collect()

    return resultados


def confirmar_comando(
    conexao,
    leitor,
    comando_id,
    sucesso,
    resultado,
):
    """Envia ao servidor o resultado de um comando remoto."""

    trocar_mensagem(
        conexao,
        leitor,
        {
            "tipo_mensagem": "resultado_comando",
            "comando_id": comando_id,
            "sucesso": bool(sucesso),
            "resultado": str(resultado),
        },
    )


def cadastrar_um_alvo(conexao, leitor, alvo):
    """Cadastra um único alvo e devolve sua cópia com ID."""

    cadastrados = cadastrar_alvos(
        conexao,
        leitor,
        [alvo],
    )
    return cadastrados[0]


def executar_comando_remoto(
    conexao,
    leitor,
    comando,
    estado_remoto,
    alvos,
    intervalo,
    hardware,
):
    """Aplica um comando recebido e retorna o novo estado da sessão."""

    tipo = comando.get("tipo")
    parametros = comando.get("parametros") or {}
    executar_imediatamente = False

    if tipo == "intervalo":
        intervalo = int(parametros["segundos"])
        estado_remoto["intervalo"] = intervalo
        salvar_estado_remoto(estado_remoto)
        texto = "Intervalo alterado para {} segundos.".format(intervalo)

    elif tipo == "testar":
        executar_imediatamente = True
        texto = "Novo ciclo de testes solicitado."

    elif tipo == "silenciar":
        minutos = int(parametros["minutos"])
        hardware.silenciar_por(minutos)
        texto = "Buzzer silenciado por {} minutos.".format(minutos)

    elif tipo == "alvo_add":
        nome = str(parametros["nome"])
        novo = {
            "nome": nome,
            "tipo": str(parametros.get("tipo", "tcp")),
            "host": str(parametros["host"]),
            "porta": int(parametros["porta"]),
        }

        alvos = [
            alvo
            for alvo in alvos
            if str(alvo.get("nome", "")).lower() != nome.lower()
        ]

        if len(alvos) >= 25:
            raise ValueError("A placa já possui o máximo de 25 alvos.")

        alvos.append(cadastrar_um_alvo(conexao, leitor, novo))

        adicionados = estado_remoto.setdefault("alvos_adicionados", [])
        adicionados[:] = [
            alvo
            for alvo in adicionados
            if str(alvo.get("nome", "")).lower() != nome.lower()
        ]
        adicionados.append(novo)

        removidos = estado_remoto.setdefault("alvos_removidos", [])
        removidos[:] = [
            item for item in removidos if str(item).lower() != nome.lower()
        ]
        salvar_estado_remoto(estado_remoto)
        hardware.reconfigurar_quantidade_alvos(len(alvos))
        executar_imediatamente = True
        texto = "Alvo {} adicionado.".format(nome)

    elif tipo == "alvo_del":
        nome = str(parametros["nome"])
        novos_alvos = [
            alvo
            for alvo in alvos
            if str(alvo.get("nome", "")).lower() != nome.lower()
        ]

        if len(novos_alvos) == len(alvos):
            removidos_atuais = [
                str(item).lower()
                for item in estado_remoto.get("alvos_removidos", [])
            ]

            if nome.lower() in removidos_atuais:
                texto = "Alvo {} já estava removido.".format(nome)
                print("Comando remoto:", texto)
                return alvos, intervalo, False, texto

            raise ValueError("O alvo informado não existe na placa.")

        if not novos_alvos:
            raise ValueError("A placa precisa manter pelo menos um alvo.")

        alvos = novos_alvos
        adicionados = estado_remoto.setdefault("alvos_adicionados", [])
        adicionados[:] = [
            alvo
            for alvo in adicionados
            if str(alvo.get("nome", "")).lower() != nome.lower()
        ]

        removidos = estado_remoto.setdefault("alvos_removidos", [])

        if nome.lower() not in [str(item).lower() for item in removidos]:
            removidos.append(nome)

        salvar_estado_remoto(estado_remoto)
        hardware.reconfigurar_quantidade_alvos(len(alvos))
        texto = "Alvo {} removido.".format(nome)

    else:
        raise ValueError("Tipo de comando remoto desconhecido.")

    print("Comando remoto:", texto)
    return alvos, intervalo, executar_imediatamente, texto


def buscar_e_executar_comandos(
    conexao,
    leitor,
    estado_remoto,
    alvos,
    intervalo,
    hardware,
):
    """Consome todos os comandos disponíveis para a sonda."""

    executar_imediatamente = False

    while True:
        resposta = trocar_mensagem(
            conexao,
            leitor,
            {"tipo_mensagem": "buscar_comando"},
        )
        comando = resposta.get("comando")

        if not comando:
            break

        comando_id = comando.get("comando_id")

        try:
            alvos, intervalo, executar_agora, texto = executar_comando_remoto(
                conexao,
                leitor,
                comando,
                estado_remoto,
                alvos,
                intervalo,
                hardware,
            )
            executar_imediatamente = executar_imediatamente or executar_agora
            confirmar_comando(
                conexao, leitor, comando_id, True, texto
            )
        except Exception as erro:
            texto = "Falha ao executar comando: {}".format(erro)
            print(texto)
            confirmar_comando(
                conexao, leitor, comando_id, False, texto
            )

    return alvos, intervalo, executar_imediatamente


def executar_sessao(
    hardware,
    estado_remoto,
    alvos_configurados,
    intervalo_inicial,
):
    """Mantém uma sessão autenticada enquanto estiver ativa."""

    conexao = None

    try:
        conexao, leitor = conectar_servidor(
            hardware
        )

        autenticar_sonda(
            conexao,
            leitor,
            hardware,
        )

        alvos = cadastrar_alvos(
            conexao,
            leitor,
            alvos_configurados,
        )

        intervalo = intervalo_inicial

        print()
        print(
            "{} alvos preparados.".format(
                len(alvos)
            )
        )

        while True:
            executar_ciclo(
                conexao,
                leitor,
                alvos,
                hardware,
            )

            alvos, intervalo, executar_agora = buscar_e_executar_comandos(
                conexao,
                leitor,
                estado_remoto,
                alvos,
                intervalo,
                hardware,
            )

            if executar_agora:
                continue

            print(
                "Próximo ciclo em {} segundos.".format(
                    intervalo
                )
            )

            hardware.aguardar(
                intervalo
            )

    finally:
        if conexao is not None:
            try:
                conexao.close()
            except Exception:
                pass


def main():
    """Inicializa e mantém o NetSonda em funcionamento."""

    validar_configuracao()

    estado_remoto, alvos_configurados, intervalo = carregar_estado_remoto()

    hardware = HardwareNetSonda(
        quantidade_alvos=len(alvos_configurados)
    )

    interface_wifi = None

    print("=" * 60)
    print("NetSonda - BitDogLab V6.3")
    print("=" * 60)
    print(
        "Sonda:",
        config.SONDA_IDENTIFICADOR,
    )
    print(
        "Servidor: {}:{}".format(
            config.SERVIDOR_HOST,
            config.SERVIDOR_PORTA,
        )
    )
    print(
        "Intervalo:",
        intervalo,
        "segundos",
    )

    hardware.mostrar_inicializacao()

    try:
        while True:
            try:
                interface_wifi = garantir_wifi(
                    interface_wifi,
                    hardware,
                )

                estado_remoto, alvos_configurados, intervalo = (
                    carregar_estado_remoto()
                )

                if hardware.quantidade_alvos != len(alvos_configurados):
                    hardware.reconfigurar_quantidade_alvos(
                        len(alvos_configurados)
                    )

                executar_sessao(
                    hardware,
                    estado_remoto,
                    alvos_configurados,
                    intervalo,
                )

            except KeyboardInterrupt:
                raise

            except Exception as erro:
                print()
                print(
                    "Conexão ou sessão interrompida:",
                    erro,
                )

                hardware.definir_led_rgb(
                    azul=True
                )

                hardware.mostrar_mensagem(
                    "NetSonda",
                    "Sem servidor",
                    str(erro)[:16],
                    "Reconectando...",
                )

                print(
                    "Nova tentativa em {} segundos.".format(
                        config.TEMPO_RECONEXAO_SEGUNDOS
                    )
                )

                hardware.aguardar(
                    config.TEMPO_RECONEXAO_SEGUNDOS
                )

                gc.collect()

    except KeyboardInterrupt:
        print()
        print(
            "NetSonda encerrado pelo usuário."
        )

    finally:
        hardware.encerrar()


if __name__ == "__main__":
    main()
