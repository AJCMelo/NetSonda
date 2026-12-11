"""Servidor TCP concorrente do NetSonda.

O servidor recebe várias conexões simultâneas, criando uma thread para
cada BitDogLab ou simulador conectado.

As mensagens são documentos JSON delimitados por nova linha.

Na execução real, os alertas do Telegram são ativados. Nos testes, eles
permanecem desativados por padrão para impedir mensagens reais.
"""

from __future__ import annotations

import logging
import os
import socket
import threading
from pathlib import Path
from typing import Any

from servidor.banco import inicializar_banco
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


class ServidorTCP:
    """Servidor TCP concorrente baseado em threads."""

    def __init__(
        self,
        host: str = HOST_PADRAO,
        porta: int = PORTA_PADRAO,
        caminho_banco: str | Path | None = None,
        alertas_ativos: bool = False,
    ) -> None:
        """Configura o servidor sem iniciar o atendimento.

        O servidor não abre a porta durante a construção do objeto.
        A porta é aberta somente quando iniciar() é executado.

        alertas_ativos fica desabilitado por padrão para que testes
        automatizados não enviem mensagens reais pelo Telegram.
        """

        self.host = host
        self.porta = porta
        self.caminho_banco = caminho_banco
        self.alertas_ativos = alertas_ativos

        self._socket_servidor: socket.socket | None = None
        self._encerrando = threading.Event()
        self._pronto = threading.Event()

        self._clientes: set[socket.socket] = set()
        self._threads_clientes: set[threading.Thread] = set()
        self._bloqueio_clientes = threading.Lock()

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

        # Permite verificar periodicamente se o encerramento foi pedido.
        servidor.settimeout(0.5)

        self._socket_servidor = servidor

        # Quando a porta configurada é zero, o sistema escolhe uma
        # porta livre. Isso é utilizado pelos testes automatizados.
        self.porta = servidor.getsockname()[1]

        self._pronto.set()

        logger.info(
            "Servidor TCP escutando em %s:%s | alertas: %s",
            self.host,
            self.porta,
            (
                "ativos"
                if self.alertas_ativos
                else "desativados"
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
                    self._clientes.add(conexao)

                thread = threading.Thread(
                    target=self._atender_cliente,
                    args=(conexao, endereco),
                    daemon=True,
                    name=(
                        f"cliente-"
                        f"{endereco[0]}:{endereco[1]}"
                    ),
                )

                with self._bloqueio_clientes:
                    self._threads_clientes.add(thread)

                thread.start()

        finally:
            self.parar()

    def aguardar_pronto(
        self,
        timeout: float = 5.0,
    ) -> bool:
        """Aguarda o servidor começar a escutar."""

        return self._pronto.wait(timeout)

    def _enviar_resposta(
        self,
        conexao: socket.socket,
        resposta: dict[str, Any],
    ) -> None:
        """Codifica e envia uma resposta completa."""

        conexao.sendall(
            codificar_resposta(resposta)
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
                # makefile permite ler uma linha de cada vez,
                # conforme definido no protocolo do NetSonda.
                with conexao.makefile("rb") as entrada:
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
                                caminho_banco=self.caminho_banco,
                                enviar_alertas=self.alertas_ativos,
                            )

                        except ErroProtocolo as erro:
                            resposta = erro.para_resposta()

                            # Falha de autenticação e excesso de tamanho
                            # encerram a conexão por segurança.
                            fechar_conexao = (
                                erro.codigo in {401, 413}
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
                self._clientes.discard(conexao)
                self._threads_clientes.discard(
                    threading.current_thread()
                )

            logger.info(
                "Cliente desconectado: %s:%s",
                endereco[0],
                endereco[1],
            )

    def parar(self) -> None:
        """Encerra o servidor e libera as conexões abertas."""

        self._encerrando.set()
        self._pronto.clear()

        servidor = self._socket_servidor
        self._socket_servidor = None

        if servidor is not None:
            try:
                servidor.close()
            except OSError:
                pass

        with self._bloqueio_clientes:
            clientes = list(self._clientes)
            threads = list(self._threads_clientes)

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
                thread.join(timeout=2)

        logger.info(
            "Servidor TCP encerrado."
        )


def executar_servidor() -> None:
    """Executa o servidor com configurações do ambiente."""

    host = os.environ.get(
        "NETSONDA_TCP_HOST",
        HOST_PADRAO,
    )

    porta_texto = os.environ.get(
        "NETSONDA_TCP_PORT",
        str(PORTA_PADRAO),
    )

    try:
        porta = int(porta_texto)
    except ValueError as erro:
        raise RuntimeError(
            "NETSONDA_TCP_PORT deve ser um número inteiro."
        ) from erro

    # Na execução normal, os alertas ficam ativos por padrão.
    #
    # Podem ser desativados temporariamente com:
    #
    # $env:NETSONDA_ALERTAS_ATIVOS = "0"
    alertas_texto = os.environ.get(
        "NETSONDA_ALERTAS_ATIVOS",
        "1",
    ).strip().lower()

    alertas_ativos = alertas_texto in {
        "1",
        "true",
        "sim",
        "yes",
        "on",
    }

    servidor = ServidorTCP(
        host=host,
        porta=porta,
        alertas_ativos=alertas_ativos,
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