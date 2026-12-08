"""Modelo público da configuração do simulador NetSonda.

Copie este arquivo para:

    simulador/config.py

Depois substitua os valores fictícios. O arquivo config.py está
protegido pelo .gitignore e não deve ser enviado ao GitHub.
"""

SERVIDOR_HOST = "127.0.0.1"
SERVIDOR_PORTA = 5555

SONDA_IDENTIFICADOR = "LAB1"

# Nunca coloque um token verdadeiro neste arquivo de exemplo.
SONDA_TOKEN = "substitua_pelo_token_privado_da_sonda"

INTERVALO_SEGUNDOS = 30
TEMPO_RECONEXAO_SEGUNDOS = 5
TIMEOUT_TESTE_SEGUNDOS = 5

ALVOS = [
    {
        "nome": "Servidor TCP NetSonda",
        "tipo": "tcp",
        "host": "127.0.0.1",
        "porta": 5555,
    },
    {
        "nome": "Servidor HTTP local",
        "tipo": "tcp",
        "host": "127.0.0.1",
        "porta": 8000,
    },
    {
        "nome": "Resolução DNS local",
        "tipo": "dns",
        "host": "localhost",
    },
    {
        "nome": "Página HTTP local",
        "tipo": "http",
        "host": "127.0.0.1",
        "porta": 8000,
        "caminho_http": "/",
    },
]