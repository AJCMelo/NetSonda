"""Testes de integração do servidor TCP concorrente."""

import json
import socket
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from servidor.banco import inicializar_banco
from servidor.servidor_tcp import ServidorTCP
from servidor.sondas import cadastrar_sonda


class TestServidorTCP(unittest.TestCase):
    """Testa o servidor usando clientes TCP reais."""

    def setUp(self):
        """Cria banco, sondas e servidor em porta temporária."""

        self.pasta_temporaria = tempfile.TemporaryDirectory()

        self.banco = (
            Path(self.pasta_temporaria.name)
            / "teste_servidor_tcp.db"
        )

        inicializar_banco(self.banco)

        self.token_lab1 = "token-ficticio-lab1"
        self.token_lab2 = "token-ficticio-lab2"

        cadastrar_sonda(
            identificador="LAB1",
            token=self.token_lab1,
            descricao="Primeira sonda de teste",
            caminho_banco=self.banco,
        )

        cadastrar_sonda(
            identificador="LAB2",
            token=self.token_lab2,
            descricao="Segunda sonda de teste",
            caminho_banco=self.banco,
        )

        # Porta zero solicita ao Windows uma porta livre.
        self.servidor = ServidorTCP(
            host="127.0.0.1",
            porta=0,
            caminho_banco=self.banco,
        )

        self.thread_servidor = threading.Thread(
            target=self.servidor.iniciar,
            daemon=True,
            name="servidor-teste",
        )

        self.thread_servidor.start()

        servidor_pronto = self.servidor.aguardar_pronto(
            timeout=5
        )

        self.assertTrue(
            servidor_pronto,
            "O servidor TCP não iniciou a tempo.",
        )

    def tearDown(self):
        """Encerra o servidor antes de apagar o banco."""

        self.servidor.parar()
        self.thread_servidor.join(timeout=5)
        self.pasta_temporaria.cleanup()

    def abrir_cliente(self):
        """Abre uma conexão com o servidor de teste."""

        cliente = socket.create_connection(
            (
                "127.0.0.1",
                self.servidor.porta,
            ),
            timeout=5,
        )

        cliente.settimeout(5)
        return cliente

    def enviar_json(
        self,
        arquivo,
        mensagem,
    ):
        """Envia uma mensagem e retorna a resposta JSON."""

        linha = (
            json.dumps(
                mensagem,
                ensure_ascii=False,
                separators=(",", ":"),
            )
            + "\n"
        )

        arquivo.write(
            linha.encode("utf-8")
        )

        arquivo.flush()

        resposta = arquivo.readline()

        self.assertTrue(
            resposta,
            "O servidor não enviou resposta.",
        )

        return json.loads(
            resposta.decode("utf-8")
        )

    def test_fluxo_completo_de_uma_sonda(self):
        """Autentica, cadastra alvo e registra uma falha."""

        with self.abrir_cliente() as cliente:
            with cliente.makefile("rwb") as arquivo:
                autenticacao = self.enviar_json(
                    arquivo,
                    {
                        "tipo_mensagem": "autenticacao",
                        "sonda": "LAB1",
                        "token": self.token_lab1,
                    },
                )

                self.assertTrue(
                    autenticacao["ok"]
                )

                alvo = self.enviar_json(
                    arquivo,
                    {
                        "tipo_mensagem": "alvo",
                        "nome": "Servidor web",
                        "tipo": "tcp",
                        "host": "127.0.0.1",
                        "porta": 8000,
                    },
                )

                self.assertTrue(alvo["ok"])

                medicao = self.enviar_json(
                    arquivo,
                    {
                        "tipo_mensagem": "medicao",
                        "alvo_id": alvo["alvo_id"],
                        "sucesso": False,
                        "latencia_ms": None,
                        "detalhe": "Conexão recusada",
                        "instante": (
                            "2026-12-08T12:00:00+00:00"
                        ),
                    },
                )

                self.assertTrue(medicao["ok"])

                self.assertEqual(
                    medicao["evento"],
                    "queda",
                )

    def test_token_incorreto_encerra_conexao(self):
        """Falha de autenticação retorna 401 e fecha a conexão."""

        with self.abrir_cliente() as cliente:
            with cliente.makefile("rwb") as arquivo:
                resposta = self.enviar_json(
                    arquivo,
                    {
                        "tipo_mensagem": "autenticacao",
                        "sonda": "LAB1",
                        "token": "token-incorreto",
                    },
                )

                self.assertFalse(resposta["ok"])

                self.assertEqual(
                    resposta["codigo"],
                    401,
                )

                # Depois da resposta 401, o servidor encerra o fluxo.
                proxima_linha = arquivo.readline()

                self.assertEqual(
                    proxima_linha,
                    b"",
                )

    def test_json_invalido_nao_derruba_servidor(self):
        """Um erro 400 permite corrigir e autenticar em seguida."""

        with self.abrir_cliente() as cliente:
            with cliente.makefile("rwb") as arquivo:
                arquivo.write(
                    b'{"tipo_mensagem":}\n'
                )

                arquivo.flush()

                erro = json.loads(
                    arquivo.readline().decode("utf-8")
                )

                self.assertFalse(erro["ok"])
                self.assertEqual(erro["codigo"], 400)

                autenticacao = self.enviar_json(
                    arquivo,
                    {
                        "tipo_mensagem": "autenticacao",
                        "sonda": "LAB1",
                        "token": self.token_lab1,
                    },
                )

                self.assertTrue(
                    autenticacao["ok"]
                )

    def test_atende_duas_sondas_simultaneamente(self):
        """Duas conexões devem ser atendidas ao mesmo tempo."""

        barreira = threading.Barrier(2)

        def executar_cliente(
            identificador,
            token,
        ):
            with self.abrir_cliente() as cliente:
                with cliente.makefile("rwb") as arquivo:
                    barreira.wait(timeout=5)

                    autenticacao = self.enviar_json(
                        arquivo,
                        {
                            "tipo_mensagem": (
                                "autenticacao"
                            ),
                            "sonda": identificador,
                            "token": token,
                        },
                    )

                    alvo = self.enviar_json(
                        arquivo,
                        {
                            "tipo_mensagem": "alvo",
                            "nome": (
                                f"Alvo de {identificador}"
                            ),
                            "tipo": "dns",
                            "host": "localhost",
                        },
                    )

                    return (
                        autenticacao,
                        alvo,
                    )

        with ThreadPoolExecutor(
            max_workers=2
        ) as executor:
            futuro_lab1 = executor.submit(
                executar_cliente,
                "LAB1",
                self.token_lab1,
            )

            futuro_lab2 = executor.submit(
                executar_cliente,
                "LAB2",
                self.token_lab2,
            )

            resultado_lab1 = futuro_lab1.result(
                timeout=10
            )

            resultado_lab2 = futuro_lab2.result(
                timeout=10
            )

        self.assertTrue(
            resultado_lab1[0]["ok"]
        )

        self.assertTrue(
            resultado_lab1[1]["ok"]
        )

        self.assertTrue(
            resultado_lab2[0]["ok"]
        )

        self.assertTrue(
            resultado_lab2[1]["ok"]
        )

        self.assertNotEqual(
            resultado_lab1[0]["sonda_id"],
            resultado_lab2[0]["sonda_id"],
        )


if __name__ == "__main__":
    unittest.main()