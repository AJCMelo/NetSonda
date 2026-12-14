"""Modelo público de configuração da BitDogLab.

Este arquivo pode ser publicado no GitHub porque contém somente valores
fictícios.

Para utilizar uma placa real:

1. copie este arquivo para config.py;
2. substitua os valores fictícios pelos valores verdadeiros;
3. nunca publique config.py.

O arquivo config.py está protegido pelo .gitignore.
"""


# ---------------------------------------------------------
# Rede Wi-Fi
# ---------------------------------------------------------

WIFI_SSID = "NOME_DA_REDE_WIFI"
WIFI_PASSWORD = "SENHA_DA_REDE_WIFI"


# ---------------------------------------------------------
# Identificação da sonda
# ---------------------------------------------------------

SONDA_IDENTIFICADOR = "BITDOG-01"

# Este token é exclusivo da placa.
# Não use o token do Telegram.
SONDA_TOKEN = "TOKEN_PRIVADO_EXCLUSIVO_DA_SONDA"


# ---------------------------------------------------------
# Servidor central
# ---------------------------------------------------------

# Endereço IPv4 do computador que executa o NetSonda.
# Não use 127.0.0.1 na placa.
SERVIDOR_HOST = "192.168.0.168"

SERVIDOR_PORTA = 5555


# ---------------------------------------------------------
# Funcionamento da sonda
# ---------------------------------------------------------

INTERVALO_SEGUNDOS = 30

TIMEOUT_REDE_SEGUNDOS = 5

TEMPO_RECONEXAO_SEGUNDOS = 5


# ---------------------------------------------------------
# Alvos monitorados
# ---------------------------------------------------------

ALVOS = [
    {
        "nome": "Servidor TCP NetSonda",
        "tipo": "tcp",
        "host": "192.168.0.168",
        "porta": 5555,
    },
    {
        "nome": "API REST NetSonda",
        "tipo": "tcp",
        "host": "192.168.0.168",
        "porta": 5000,
    },
    {
        "nome": "Resolucao DNS externa",
        "tipo": "dns",
        "host": "example.com",
    },
    {
        "nome": "Status HTTP NetSonda",
        "tipo": "http",
        "host": "192.168.0.168",
        "porta": 5000,
        "caminho": "/api/status",
    },
]