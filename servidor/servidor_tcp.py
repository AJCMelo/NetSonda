"""Servidor TCP concorrente do NetSonda.

O servidor recebe várias conexões simultâneas, criando uma thread para
cada BitDogLab ou simulador conectado.

As mensagens são documentos JSON delimitados por nova linha.

Na execução real, os alertas do Telegram e o monitor de comunicação das
sondas são ativados. Nos testes, ambos permanecem desativados por padrão
para impedir mensagens reais e threads adicionais.
"""

from __future__ import annotations

import logging
import os
import socket
import threading
from pathlib import Path
from typing import Any

from servidor.banco import inicializar_banco
from servidor.comunicacao_sondas import (
    INTERVALO_VERIFICACAO_SEGUNDOS,
)
from servidor.comunicacao_sondas import (
    LIMITE_SEM_COMUNICACAO_SEGUNDOS,
)
from servidor.comunicacao_sondas import (
    MonitorComunicacaoSondas,
)
from servidor.protocolo import ErroProtocolo
from servidor.protocolo import TAMANHO_MAXIMO_LINHA
from servidor.protocolo import codificar_resposta
from servidor.protocolo import decodificar_linha
from servidor.protocolo import processar_mensagem


HOST_PADRAO = "0.0.0.0"
PORTA_PADRAO = 5555
LIMITE_CONEXOES_PENDENTES = 20


logging.basicConfig(
    level=logging.INFO,
    format=(
        "%(asctime)s | %(levelname)s | "
        "%(threadName)s | %(message)s"
    ),
)

logger = logging.getLogger(__name__)


def ler_booleano_ambiente(
    nome: str,
    padrao: bool,
) -> bool:
    """Lê uma configuração booleana do ambiente."""

    valor_padrao = (
        "1"
        if padrao
        else "0"
    )

    texto = os.environ.get(
        nome,
        valor_padrao,
    ).strip().lower()

    if texto in {
        "1",
        "true",
        "sim",
        "yes",
        "on",
    }:
        return True

    if texto in {
        "0",
        "false",
        "nao",
        "não",
        "no",
        "off",
    }:
        return False

    raise RuntimeError(
        f"{nome} deve receber um valor booleano."
    )


def ler_inteiro_positivo_ambiente(
    nome: str,
    padrao: int,
) -> int:
    """Lê uma configuração inteira positiva do ambiente."""

    texto = os.environ.get(
        nome,
        str(padrao),
    )

    try:
        valor = int(texto)
    except ValueError as erro:
        raise RuntimeError(
            f"{nome} deve ser um número inteiro."
        ) from erro

    if valor <= 0:
        raise RuntimeError(
            f"{nome} deve ser maior que zero."
        )

    return valor


class ServidorTCP:
    """Servidor TCP concorrente baseado em threads."""

    def __init__(
        self,
        host: str = HOST_PADRAO,
        porta: int = PORTA_PADRAO,
        caminho_banco: str | Path | None = None,
        alertas_ativos: bool = False,
        monitor_sondas_ativo: bool = False,
        limite_sem_comunicacao: int = (
            LIMITE_SEM_COMUNICACAO_SEGUNDOS
        ),
        intervalo_monitor_sondas: int = (
            INTERVALO_VERIFICACAO_SEGUNDOS
        ),
    ) -> None:
        """Configura o servidor sem iniciar o atendimento.

        O servidor não abre a porta durante a construção do objeto.
        A porta é aberta somente quando iniciar() é executado.

        Alertas e monitor ficam desabilitados por padrão para que os
        testes automatizados não enviem mensagens reais nem criem uma
        thread que continue sendo executada após os testes.
        """

        self.host = host
        self.porta = porta
        self.caminho_banco = caminho_banco
        self.alertas_ativos = alertas_ativos
        self.monitor_sondas_ativo = (
            monitor_sondas_ativo
        )
        self.limite_sem_comunicacao = (
            limite_sem_comunicacao
        )
        self.intervalo_monitor_sondas = (
            intervalo_monitor_sondas
        )

        self._socket_servidor: socket.socket | None = None
        self._encerrando = threading.Event()
        self._pronto = threading.Event()

        self._clientes: set[socket.socket] = set()
        self._threads_clientes: set[
            threading.Thread
        ] = set()
        self._bloqueio_clientes = threading.Lock()

        self._monitor_sondas: (
            MonitorComunicacaoSondas | None
        ) = None

    def iniciar(self) -> None:
        """Inicializa o banco e começa a aceitar conexões."""

        self.caminho_banco = inicializar_banco(
            self.caminho_banco
        )

        self._encerrando.clear()
        self._pronto.clear()

        servidor = socket.socket(
            socket.AF_INET,
            socket.SOCK_STREAM,
        )

        servidor.setsockopt(
            socket.SOL_SOCKET,
            socket.SO_REUSEADDR,
            1,
        )

        servidor.bind(
            (
                self.host,
                self.porta,
            )
        )

        servidor.listen(
            LIMITE_CONEXOES_PENDENTES
        )

        servidor.settimeout(
            0.5
        )

        self._socket_servidor = servidor

        self.porta = servidor.getsockname()[1]

        self._pronto.set()

        if self.monitor_sondas_ativo:
            self._monitor_sondas = (
                MonitorComunicacaoSondas(
                    caminho_banco=self.caminho_banco,
                    limite_segundos=(
                        self.limite_sem_comunicacao
                    ),
                    intervalo_segundos=(
                        self.intervalo_monitor_sondas
                    ),
                    alertas_ativos=self.alertas_ativos,
                )
            )

            self._monitor_sondas.iniciar()

        logger.info(
            "Servidor TCP escutando em %s:%s | "
            "alertas: %s | monitor de sondas: %s",
            self.host,
            self.porta,
            (
                "ativos"
                if self.alertas_ativos
                else "desativados"
            ),
            (
                "ativo"
                if self.monitor_sondas_ativo
                else "desativado"
            ),
        )

        try:
            while not self._encerrando.is_set():
                try:
                    conexao, endereco = servidor.accept()

                except socket.timeout:
                    continue

                except OSError:
                    if self._encerrando.is_set():
                        break

                    raise

                with self._bloqueio_clientes:
                    self._clientes.add(
                        conexao
                    )

                thread = threading.Thread(
                    target=self._atender_cliente,
                    args=(
                        conexao,
                        endereco,
                    ),
                    daemon=True,
                    name=(
                        f"cliente-"
                        f"{endereco[0]}:{endereco[1]}"
                    ),
                )

                with self._bloqueio_clientes:
                    self._threads_clientes.add(
                        thread
                    )

                thread.start()

        finally:
            self.parar()

    def aguardar_pronto(
        self,
        timeout: float = 5.0,
    ) -> bool:
        """Aguarda o servidor começar a escutar."""

        return self._pronto.wait(
            timeout
        )

    def _enviar_resposta(
        self,
        conexao: socket.socket,
        resposta: dict[str, Any],
    ) -> None:
        """Codifica e envia uma resposta completa."""

        conexao.sendall(
            codificar_resposta(
                resposta
            )
        )

    def _atender_cliente(
        self,
        conexao: socket.socket,
        endereco: tuple[str, int],
    ) -> None:
        """Atende uma conexão em uma thread independente."""

        estado: dict[str, Any] = {}

        logger.info(
            "Cliente conectado: %s:%s",
            endereco[0],
            endereco[1],
        )

        try:
            with conexao:
                with conexao.makefile(
                    "rb"
                ) as entrada:
                    while not self._encerrando.is_set():
                        linha = entrada.readline(
                            TAMANHO_MAXIMO_LINHA + 2
                        )

                        if not linha:
                            break

                        fechar_conexao = False

                        try:
                            mensagem = decodificar_linha(
                                linha
                            )

                            resposta = processar_mensagem(
                                mensagem=mensagem,
                                estado=estado,
                                caminho_banco=(
                                    self.caminho_banco
                                ),
                                enviar_alertas=(
                                    self.alertas_ativos
                                ),
                            )

                        except ErroProtocolo as erro:
                            resposta = erro.para_resposta()

                            fechar_conexao = (
                                erro.codigo in {
                                    401,
                                    413,
                                }
                            )

                            logger.warning(
                                "Erro de protocolo de %s:%s: "
                                "%s - %s",
                                endereco[0],
                                endereco[1],
                                erro.codigo,
                                erro.mensagem,
                            )

                        except Exception:
                            resposta = {
                                "ok": False,
                                "codigo": 500,
                                "erro": (
                                    "Erro interno do servidor."
                                ),
                            }

                            fechar_conexao = True

                            logger.exception(
                                "Erro interno ao atender %s:%s",
                                endereco[0],
                                endereco[1],
                            )

                        try:
                            self._enviar_resposta(
                                conexao,
                                resposta,
                            )

                        except OSError:
                            break

                        if fechar_conexao:
                            break

        except OSError as erro:
            if not self._encerrando.is_set():
                logger.warning(
                    "Erro de conexão com %s:%s: %s",
                    endereco[0],
                    endereco[1],
                    erro,
                )

        finally:
            with self._bloqueio_clientes:
                self._clientes.discard(
                    conexao
                )

                self._threads_clientes.discard(
                    threading.current_thread()
                )

            logger.info(
                "Cliente desconectado: %s:%s",
                endereco[0],
                endereco[1],
            )

    def parar(self) -> None:
        """Encerra servidor, monitor e conexões abertas."""

        self._encerrando.set()
        self._pronto.clear()

        monitor = self._monitor_sondas
        self._monitor_sondas = None

        if monitor is not None:
            monitor.parar()

        servidor = self._socket_servidor
        self._socket_servidor = None

        if servidor is not None:
            try:
                servidor.close()
            except OSError:
                pass

        with self._bloqueio_clientes:
            clientes = list(
                self._clientes
            )

            threads = list(
                self._threads_clientes
            )

        for cliente in clientes:
            try:
                cliente.shutdown(
                    socket.SHUT_RDWR
                )
            except OSError:
                pass

            try:
                cliente.close()
            except OSError:
                pass

        thread_atual = threading.current_thread()

        for thread in threads:
            if thread is not thread_atual:
                thread.join(
                    timeout=2
                )

        logger.info(
            "Servidor TCP encerrado."
        )


def executar_servidor() -> None:
    """Executa o servidor com configurações do ambiente."""

    host = os.environ.get(
        "NETSONDA_TCP_HOST",
        HOST_PADRAO,
    )

    porta = ler_inteiro_positivo_ambiente(
        "NETSONDA_TCP_PORT",
        PORTA_PADRAO,
    )

    alertas_ativos = ler_booleano_ambiente(
        "NETSONDA_ALERTAS_ATIVOS",
        True,
    )

    monitor_sondas_ativo = ler_booleano_ambiente(
        "NETSONDA_MONITOR_SONDAS_ATIVO",
        True,
    )

    limite_sem_comunicacao = (
        ler_inteiro_positivo_ambiente(
            "NETSONDA_LIMITE_SEM_COMUNICACAO",
            LIMITE_SEM_COMUNICACAO_SEGUNDOS,
        )
    )

    intervalo_monitor_sondas = (
        ler_inteiro_positivo_ambiente(
            "NETSONDA_INTERVALO_MONITOR_SONDAS",
            INTERVALO_VERIFICACAO_SEGUNDOS,
        )
    )

    servidor = ServidorTCP(
        host=host,
        porta=porta,
        alertas_ativos=alertas_ativos,
        monitor_sondas_ativo=monitor_sondas_ativo,
        limite_sem_comunicacao=(
            limite_sem_comunicacao
        ),
        intervalo_monitor_sondas=(
            intervalo_monitor_sondas
        ),
    )

    try:
        servidor.iniciar()

    except KeyboardInterrupt:
        logger.info(
            "Interrupção solicitada pelo usuário."
        )

    finally:
        servidor.parar()


if __name__ == "__main__":
    executar_servidor()