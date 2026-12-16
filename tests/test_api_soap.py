"""Testes da rota SOAP/XML equivalente ao status REST do NetSonda."""

from __future__ import annotations

import tempfile
import unittest
from contextlib import closing
from datetime import datetime
from datetime import timezone
from pathlib import Path
from xml.etree import ElementTree

from servidor.api import NAMESPACE_NETSONDA
from servidor.api import NAMESPACE_SOAP
from servidor.api import NAMESPACE_XSI
from servidor.api import criar_app
from servidor.banco import conectar
from servidor.banco import inicializar_banco
from servidor.incidentes import registrar_resultado


class TestApiSoap(unittest.TestCase):
    """Compara a representação SOAP/XML com a resposta REST."""

    def setUp(self):
        """Cria uma API com banco temporário e um alvo monitorado."""

        self.pasta_temporaria = tempfile.TemporaryDirectory()
        self.caminho_banco = (
            Path(self.pasta_temporaria.name)
            / "teste_api_soap.db"
        )
        inicializar_banco(self.caminho_banco)

        with closing(conectar(self.caminho_banco)) as conexao:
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
                    "SOAP-TESTE",
                    "hash-ficticio",
                    "Sonda do teste SOAP",
                ),
            )
            self.sonda_id = cursor.lastrowid

            cursor = conexao.execute(
                """
                INSERT INTO alvos (
                    sonda_id,
                    nome,
                    tipo,
                    host,
                    porta,
                    ativo
                )
                VALUES (?, ?, ?, ?, ?, 1)
                """,
                (
                    self.sonda_id,
                    "API & painel <local>",
                    "tcp",
                    "127.0.0.1",
                    5000,
                ),
            )
            self.alvo_id = cursor.lastrowid
            conexao.commit()

        registrar_resultado(
            sonda_id=self.sonda_id,
            alvo_id=self.alvo_id,
            sucesso=True,
            latencia_ms=12.5,
            detalhe="Conexão TCP estabelecida.",
            instante=datetime.now(timezone.utc).isoformat(),
            caminho_banco=self.caminho_banco,
        )

        self.app = criar_app(self.caminho_banco)
        self.app.config["TESTING"] = True
        self.cliente = self.app.test_client()

    def tearDown(self):
        """Remove o banco temporário."""

        self.pasta_temporaria.cleanup()

    def analisar_xml(self, resposta):
        """Converte a resposta HTTP em uma árvore XML."""

        return ElementTree.fromstring(resposta.data)

    def localizar_resposta_status(self, raiz):
        """Localiza o elemento StatusResponse dentro do SOAP Body."""

        corpo = raiz.find(
            f"{{{NAMESPACE_SOAP}}}Body"
        )
        self.assertIsNotNone(corpo)

        resposta = corpo.find(
            f"{{{NAMESPACE_NETSONDA}}}StatusResponse"
        )
        self.assertIsNotNone(resposta)
        return resposta

    def test_get_retorna_envelope_soap_12(self):
        """GET deve entregar XML válido no padrão SOAP 1.2."""

        resposta_http = self.cliente.get("/soap/status")

        self.assertEqual(resposta_http.status_code, 200)
        self.assertIn(
            "application/soap+xml",
            resposta_http.content_type,
        )

        raiz = self.analisar_xml(resposta_http)
        self.assertEqual(
            raiz.tag,
            f"{{{NAMESPACE_SOAP}}}Envelope",
        )

        resposta_status = self.localizar_resposta_status(raiz)
        total = resposta_status.find(
            f"{{{NAMESPACE_NETSONDA}}}total"
        )
        self.assertEqual(total.text, "1")

    def test_post_soap_tambem_retorna_status(self):
        """POST representa a forma normal de chamada de um serviço SOAP."""

        requisicao = f"""<?xml version="1.0" encoding="utf-8"?>
        <soap:Envelope xmlns:soap="{NAMESPACE_SOAP}">
            <soap:Body>
                <StatusRequest xmlns="{NAMESPACE_NETSONDA}" />
            </soap:Body>
        </soap:Envelope>
        """

        resposta = self.cliente.post(
            "/soap/status",
            data=requisicao.encode("utf-8"),
            content_type="application/soap+xml; charset=utf-8",
        )

        self.assertEqual(resposta.status_code, 200)
        raiz = self.analisar_xml(resposta)
        self.localizar_resposta_status(raiz)

    def test_soap_possui_os_mesmos_dados_da_rest(self):
        """SOAP e REST devem representar o mesmo alvo e medição."""

        dados_rest = self.cliente.get("/api/status").get_json()
        resposta_soap = self.cliente.get("/soap/status")
        raiz = self.analisar_xml(resposta_soap)
        resposta_status = self.localizar_resposta_status(raiz)
        elemento_alvo = resposta_status.find(
            ".//ns:alvo",
            {"ns": NAMESPACE_NETSONDA},
        )

        alvo_rest = dados_rest["alvos"][0]

        def texto(nome):
            elemento = elemento_alvo.find(
                f"{{{NAMESPACE_NETSONDA}}}{nome}"
            )
            return elemento.text

        self.assertEqual(texto("sonda"), alvo_rest["sonda"])
        self.assertEqual(texto("alvo"), alvo_rest["alvo"])
        self.assertEqual(texto("tipo"), alvo_rest["tipo"])
        self.assertEqual(texto("estado"), alvo_rest["estado"])
        self.assertEqual(texto("sucesso"), "true")
        self.assertEqual(
            float(texto("latencia_ms")),
            alvo_rest["latencia_ms"],
        )

    def test_valores_nulos_usam_xsi_nil(self):
        """Campos ausentes devem continuar distinguíveis no XML."""

        with closing(conectar(self.caminho_banco)) as conexao:
            conexao.execute("DELETE FROM medicoes")
            conexao.commit()

        raiz = self.analisar_xml(
            self.cliente.get("/soap/status")
        )
        instante = raiz.find(
            ".//ns:instante",
            {"ns": NAMESPACE_NETSONDA},
        )

        self.assertEqual(
            instante.get(f"{{{NAMESPACE_XSI}}}nil"),
            "true",
        )

    def test_caracteres_especiais_sao_escapados(self):
        """Nomes com caracteres reservados não podem quebrar o XML."""

        resposta = self.cliente.get("/soap/status")
        texto_xml = resposta.data.decode("utf-8")

        self.assertIn(
            "API &amp; painel &lt;local&gt;",
            texto_xml,
        )
        self.analisar_xml(resposta)


if __name__ == "__main__":
    unittest.main()
