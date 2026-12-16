"""Testes do inicializador dos serviços do NetSonda.

Os processos são simulados. Este teste não inicia o servidor TCP,
a API REST, o WebSocket nem o painel HTTP.

Este arquivo não participa da execução normal do NetSonda. Ele é
executado separadamente pelo desenvolvedor, professor ou ferramenta
de integração contínua.
"""

from __future__ import annotations

import socket
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock
from unittest.mock import patch

from scripts.iniciar_netsonda import DefinicaoServico
from scripts.iniciar_netsonda import GerenciadorNetSonda
from scripts.iniciar_netsonda import montar_definicoes_servicos
from scripts.iniciar_netsonda import porta_esta_disponivel
from scripts.iniciar_netsonda import validar_estrutura_projeto
from scripts.iniciar_netsonda import verificar_portas_livres


class TestInicializadorNetSonda(unittest.TestCase):
    """Testa a configuração e o controle dos serviços."""

    def criar_estrutura_projeto(
        self,
        raiz: Path,
    ) -> None:
        """Cria somente os arquivos exigidos pelo inicializador."""

        servidor = raiz / "servidor"
        painel = raiz / "painel"

        servidor.mkdir(
            parents=True
        )

        painel.mkdir(
            parents=True
        )

        (
            servidor / "api.py"
        ).write_text(
            "",
            encoding="utf-8",
        )

        (
            servidor / "servidor_tcp.py"
        ).write_text(
            "",
            encoding="utf-8",
        )

        (
            servidor
            / "servidor_websocket.py"
        ).write_text(
            "",
            encoding="utf-8",
        )

        (
            painel / "index.html"
        ).write_text(
            "",
            encoding="utf-8",
        )

        (
            painel / "style.css"
        ).write_text(
            "",
            encoding="utf-8",
        )

        (
            painel / "app.js"
        ).write_text(
            "",
            encoding="utf-8",
        )

    def test_monta_quatro_servicos(
        self,
    ):
        """O inicializador deve conhecer os quatro serviços."""

        servicos = montar_definicoes_servicos(
            executavel_python="python-teste"
        )

        self.assertEqual(
            len(servicos),
            4,
        )

        self.assertEqual(
            [servico.porta for servico in servicos],
            [
                5555,
                5000,
                8765,
                8000,
            ],
        )

        self.assertEqual(
            servicos[0].comando,
            (
                "python-teste",
                "-m",
                "servidor.servidor_tcp",
            ),
        )

        self.assertEqual(
            servicos[2].comando,
            (
                "python-teste",
                "-m",
                "servidor.servidor_websocket",
            ),
        )

        self.assertEqual(
            servicos[3].comando,
            (
                "python-teste",
                "-m",
                "http.server",
                "8000",
                "--bind",
                "0.0.0.0",
                "--directory",
                "painel",
            ),
        )

    def test_valida_estrutura_completa(
        self,
    ):
        """Uma estrutura completa deve ser aceita."""

        with tempfile.TemporaryDirectory() as pasta:
            raiz = Path(pasta)

            self.criar_estrutura_projeto(
                raiz
            )

            validar_estrutura_projeto(
                raiz
            )

    def test_rejeita_estrutura_incompleta(
        self,
    ):
        """Arquivos ausentes devem impedir a inicialização."""

        with tempfile.TemporaryDirectory() as pasta:
            raiz = Path(pasta)

            with self.assertRaises(
                FileNotFoundError
            ):
                validar_estrutura_projeto(
                    raiz
                )

    def test_detecta_porta_livre_e_ocupada(
        self,
    ):
        """A função deve reconhecer uma porta em uso."""

        with socket.socket(
            socket.AF_INET,
            socket.SOCK_STREAM,
        ) as servidor:
            servidor.bind(
                ("127.0.0.1", 0)
            )

            servidor.listen()

            porta = servidor.getsockname()[1]

            self.assertFalse(
                porta_esta_disponivel(
                    porta
                )
            )

        self.assertTrue(
            porta_esta_disponivel(
                porta
            )
        )

    @patch(
        "scripts.iniciar_netsonda."
        "porta_esta_disponivel"
    )
    def test_rejeita_lista_com_porta_ocupada(
        self,
        porta_disponivel,
    ):
        """Uma porta ocupada deve interromper a preparação."""

        porta_disponivel.return_value = False

        servicos = [
            DefinicaoServico(
                nome="Serviço de teste",
                porta=9999,
                comando=(
                    "python",
                    "-m",
                    "teste",
                ),
                descricao="Teste",
            )
        ]

        with self.assertRaises(
            RuntimeError
        ):
            verificar_portas_livres(
                servicos
            )

    @patch(
        "scripts.iniciar_netsonda."
        "subprocess.Popen"
    )
    def test_inicia_todos_os_processos(
        self,
        popen,
    ):
        """Cada definição deve produzir um processo separado."""

        processo_um = Mock()
        processo_um.pid = 101
        processo_um.poll.return_value = None

        processo_dois = Mock()
        processo_dois.pid = 102
        processo_dois.poll.return_value = None

        popen.side_effect = [
            processo_um,
            processo_dois,
        ]

        servicos = [
            DefinicaoServico(
                nome="Serviço 1",
                porta=9001,
                comando=("python", "servico1"),
                descricao="Primeiro",
            ),
            DefinicaoServico(
                nome="Serviço 2",
                porta=9002,
                comando=("python", "servico2"),
                descricao="Segundo",
            ),
        ]

        gerenciador = GerenciadorNetSonda(
            raiz_projeto=Path.cwd(),
            servicos=servicos,
        )

        gerenciador.iniciar()

        self.assertEqual(
            popen.call_count,
            2,
        )

        self.assertEqual(
            len(gerenciador.processos),
            2,
        )

        popen.assert_any_call(
            ("python", "servico1"),
            cwd=Path.cwd().resolve(),
        )

        popen.assert_any_call(
            ("python", "servico2"),
            cwd=Path.cwd().resolve(),
        )

    def test_parar_encerra_processos(
        self,
    ):
        """O gerenciador deve encerrar todos os filhos ativos."""

        processo = Mock()
        processo.pid = 123

        processo.poll.side_effect = [
            None,
            None,
        ]

        servico = DefinicaoServico(
            nome="Serviço",
            porta=9000,
            comando=("python", "servico"),
            descricao="Teste",
        )

        gerenciador = GerenciadorNetSonda(
            raiz_projeto=Path.cwd(),
            servicos=[servico],
        )

        from scripts.iniciar_netsonda import ProcessoServico

        gerenciador.processos.append(
            ProcessoServico(
                definicao=servico,
                processo=processo,
            )
        )

        gerenciador.parar()

        processo.terminate.assert_called_once()
        processo.wait.assert_called_once()

        self.assertEqual(
            gerenciador.processos,
            [],
        )


if __name__ == "__main__":
    unittest.main()
