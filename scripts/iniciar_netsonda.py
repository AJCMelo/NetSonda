"""Inicializador dos serviços centrais do NetSonda.

Este módulo inicia e supervisiona quatro processos:

1. servidor TCP, porta 5555;
2. API REST, porta 5000;
3. servidor WebSocket, porta 8765;
4. servidor HTTP estático do painel, porta 8000.

O inicializador não executa as responsabilidades desses serviços.
Cada processo continua responsável pela sua própria função.

O bot do Telegram não é iniciado por este módulo porque ele é um
cliente administrativo opcional. Os alertas automáticos de queda,
retorno e perda de comunicação são enviados pelo servidor TCP.

A BitDogLab também não é iniciada por este módulo. Ela executa de
forma independente o arquivo main.py armazenado na própria placa.
"""

from __future__ import annotations

import logging
import socket
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence


INTERVALO_SUPERVISAO_SEGUNDOS = 0.5
TEMPO_ENCERRAMENTO_SEGUNDOS = 5.0

logger = logging.getLogger(
    "netsonda.inicializador"
)


@dataclass(frozen=True)
class DefinicaoServico:
    """Descreve um processo administrado pelo inicializador."""

    nome: str
    porta: int
    comando: tuple[str, ...]
    descricao: str


@dataclass
class ProcessoServico:
    """Relaciona a definição de um serviço ao processo iniciado."""

    definicao: DefinicaoServico
    processo: subprocess.Popen


def obter_raiz_projeto() -> Path:
    """Retorna a pasta raiz do projeto NetSonda.

    Este arquivo fica dentro de scripts/. Portanto, a pasta pai da
    pasta scripts é a raiz do projeto.
    """

    return Path(__file__).resolve().parent.parent


def montar_definicoes_servicos(
    executavel_python: str | Path | None = None,
) -> list[DefinicaoServico]:
    """Monta os quatro comandos administrados pelo inicializador."""

    python = str(
        executavel_python or sys.executable
    )

    return [
        DefinicaoServico(
            nome="Servidor TCP",
            porta=5555,
            comando=(
                python,
                "-m",
                "servidor.servidor_tcp",
            ),
            descricao=(
                "Recebe autenticação, cadastro de alvos "
                "e medições das sondas."
            ),
        ),
        DefinicaoServico(
            nome="API REST",
            porta=5000,
            comando=(
                python,
                "-m",
                "servidor.api",
            ),
            descricao=(
                "Atende o bot, os relatórios e os "
                "clientes HTTP internos."
            ),
        ),
        DefinicaoServico(
            nome="Servidor WebSocket",
            porta=8765,
            comando=(
                python,
                "-m",
                "servidor.servidor_websocket",
            ),
            descricao=(
                "Envia snapshots periódicos ao painel "
                "em tempo real."
            ),
        ),
        DefinicaoServico(
            nome="Painel HTTP",
            porta=8000,
            comando=(
                python,
                "-m",
                "http.server",
                "8000",
                "--bind",
                "0.0.0.0",
                "--directory",
                "painel",
            ),
            descricao=(
                "Disponibiliza index.html, style.css "
                "e app.js para o navegador."
            ),
        ),
    ]


def validar_estrutura_projeto(
    raiz_projeto: str | Path,
) -> None:
    """Confirma que o inicializador está na pasta do NetSonda."""

    raiz = Path(raiz_projeto)

    caminhos_obrigatorios = [
        raiz / "servidor",
        raiz / "servidor" / "api.py",
        raiz / "servidor" / "servidor_tcp.py",
        raiz
        / "servidor"
        / "servidor_websocket.py",
        raiz / "painel",
        raiz / "painel" / "index.html",
        raiz / "painel" / "style.css",
        raiz / "painel" / "app.js",
    ]

    ausentes = [
        caminho.relative_to(raiz)
        for caminho in caminhos_obrigatorios
        if not caminho.exists()
    ]

    if ausentes:
        lista = ", ".join(
            str(caminho)
            for caminho in ausentes
        )

        raise FileNotFoundError(
            "A estrutura do projeto está incompleta. "
            f"Caminhos ausentes: {lista}."
        )


def porta_esta_disponivel(
    porta: int,
    host: str = "127.0.0.1",
) -> bool:
    """Verifica se uma porta pode ser utilizada localmente.

    A função tenta associar temporariamente um socket à porta. Se isso
    falhar, provavelmente já existe outro processo utilizando a porta.
    """

    if (
        isinstance(porta, bool)
        or not isinstance(porta, int)
        or porta <= 0
        or porta > 65535
    ):
        raise ValueError(
            "A porta deve ser um inteiro entre 1 e 65535."
        )

    with socket.socket(
        socket.AF_INET,
        socket.SOCK_STREAM,
    ) as socket_teste:
        socket_teste.setsockopt(
            socket.SOL_SOCKET,
            socket.SO_REUSEADDR,
            1,
        )

        try:
            socket_teste.bind(
                (host, porta)
            )
        except OSError:
            return False

    return True


def verificar_portas_livres(
    servicos: Sequence[DefinicaoServico],
) -> None:
    """Impede a inicialização quando uma porta já está ocupada."""

    portas_ocupadas = [
        servico
        for servico in servicos
        if not porta_esta_disponivel(
            servico.porta
        )
    ]

    if not portas_ocupadas:
        return

    detalhes = "; ".join(
        (
            f"{servico.nome}: "
            f"porta {servico.porta}"
        )
        for servico in portas_ocupadas
    )

    raise RuntimeError(
        "Não foi possível iniciar o NetSonda porque "
        f"existem portas ocupadas: {detalhes}. "
        "Encerre as instâncias anteriores antes de continuar."
    )


class GerenciadorNetSonda:
    """Inicia, supervisiona e encerra os serviços centrais."""

    def __init__(
        self,
        raiz_projeto: str | Path | None = None,
        servicos: Sequence[
            DefinicaoServico
        ] | None = None,
    ) -> None:
        """Configura o gerenciador sem iniciar processos."""

        self.raiz_projeto = Path(
            raiz_projeto or obter_raiz_projeto()
        ).resolve()

        self.servicos = list(
            servicos
            or montar_definicoes_servicos()
        )

        self.processos: list[
            ProcessoServico
        ] = []

    def preparar(self) -> None:
        """Valida os arquivos e as portas antes da inicialização."""

        validar_estrutura_projeto(
            self.raiz_projeto
        )

        verificar_portas_livres(
            self.servicos
        )

    def iniciar(self) -> None:
        """Inicia cada serviço como um processo separado."""

        if self.processos:
            raise RuntimeError(
                "Os serviços já foram iniciados "
                "por este gerenciador."
            )

        logger.info(
            "Iniciando os serviços do NetSonda."
        )

        try:
            for definicao in self.servicos:
                logger.info(
                    "Iniciando %s na porta %s.",
                    definicao.nome,
                    definicao.porta,
                )

                processo = subprocess.Popen(
                    definicao.comando,
                    cwd=self.raiz_projeto,
                )

                self.processos.append(
                    ProcessoServico(
                        definicao=definicao,
                        processo=processo,
                    )
                )

                logger.info(
                    "%s iniciado com PID %s.",
                    definicao.nome,
                    processo.pid,
                )

        except Exception:
            logger.exception(
                "Falha durante a inicialização "
                "dos serviços."
            )

            self.parar()
            raise

    def verificar_processos(self) -> None:
        """Detecta se algum dos serviços foi encerrado."""

        for item in self.processos:
            codigo_saida = (
                item.processo.poll()
            )

            if codigo_saida is not None:
                raise RuntimeError(
                    f"{item.definicao.nome} foi "
                    "encerrado inesperadamente com "
                    f"o código {codigo_saida}."
                )

    def parar(self) -> None:
        """Encerra todos os processos iniciados.

        Os serviços são encerrados na ordem inversa à inicialização:
        primeiro o painel, depois o WebSocket, a API e o servidor TCP.
        """

        if not self.processos:
            return

        logger.info(
            "Encerrando os serviços do NetSonda."
        )

        for item in reversed(
            self.processos
        ):
            processo = item.processo

            if processo.poll() is not None:
                continue

            logger.info(
                "Solicitando encerramento de %s "
                "(PID %s).",
                item.definicao.nome,
                processo.pid,
            )

            processo.terminate()

        for item in reversed(
            self.processos
        ):
            processo = item.processo

            if processo.poll() is not None:
                continue

            try:
                processo.wait(
                    timeout=TEMPO_ENCERRAMENTO_SEGUNDOS
                )

            except subprocess.TimeoutExpired:
                logger.warning(
                    "%s não encerrou no prazo. "
                    "Forçando finalização.",
                    item.definicao.nome,
                )

                processo.kill()
                processo.wait()

        self.processos.clear()

        logger.info(
            "Todos os serviços administrados "
            "foram encerrados."
        )

    def executar(self) -> int:
        """Executa o ciclo completo do gerenciador."""

        try:
            self.preparar()
            self.iniciar()

            logger.info(
                "NetSonda iniciado com sucesso."
            )

            logger.info(
                "Painel disponível em "
                "http://127.0.0.1:8000"
            )

            logger.info(
                "Pressione CTRL+C para encerrar "
                "os serviços."
            )

            while True:
                self.verificar_processos()

                time.sleep(
                    INTERVALO_SUPERVISAO_SEGUNDOS
                )

        except KeyboardInterrupt:
            logger.info(
                "Encerramento solicitado pelo usuário."
            )

            return 0

        except Exception:
            logger.exception(
                "O NetSonda foi interrompido "
                "por uma falha."
            )

            return 1

        finally:
            self.parar()


def configurar_logging() -> None:
    """Configura as mensagens apresentadas no terminal."""

    logging.basicConfig(
        level=logging.INFO,
        format=(
            "%(asctime)s | %(levelname)s | "
            "%(name)s | %(message)s"
        ),
    )


def main() -> None:
    """Ponto de entrada executado por python -m."""

    configurar_logging()

    gerenciador = GerenciadorNetSonda()

    codigo_saida = gerenciador.executar()

    raise SystemExit(
        codigo_saida
    )


if __name__ == "__main__":
    main()
