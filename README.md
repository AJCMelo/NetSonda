# NetSonda

Sistema distribuído de monitoramento de serviços de rede utilizando BitDogLab, servidor TCP concorrente, SQLite, API REST e bot do Telegram.

## Estado do projeto

Projeto em desenvolvimento.

## Segurança e configuração de credenciais

O NetSonda não armazena tokens, senhas ou chaves diretamente no código-fonte. As credenciais reais devem ser configuradas como variáveis de ambiente no sistema operacional em que o servidor e o bot serão executados.

O arquivo `.env.example` informa somente os nomes das variáveis necessárias e utiliza valores fictícios. Ele serve como referência para quem for instalar o projeto e pode ser publicado no GitHub porque não contém credenciais verdadeiras.

As variáveis utilizadas pelo servidor e pelo bot serão:

- `TELEGRAM_BOT_TOKEN`: token fornecido pelo BotFather;
- `TELEGRAM_CHAT_IDS_AUTORIZADOS`: identificadores dos usuários autorizados;
- `NETSONDA_API_URL`: endereço da API REST do NetSonda;
- `NETSONDA_API_KEY`: chave de proteção das operações internas da API.

As credenciais reais não devem ser colocadas no arquivo `.env.example`, no código Python, na documentação, em capturas de tela ou nos commits do Git.

Na BitDogLab, que utiliza MicroPython, as configurações privadas serão armazenadas em `placa/config.py`. O repositório contém somente o modelo `placa/config.example.py`. O arquivo real `placa/config.py` está protegido pelo `.gitignore` e não deve ser publicado.

## Estrutura inicial

- `placa`: firmware MicroPython da BitDogLab;
- `simulador`: simulador usado durante o desenvolvimento;
- `servidor`: servidor TCP, banco SQLite e API REST;
- `bot`: cliente Telegram da API REST;
- `scripts`: scripts de automação;
- `painel`: painel web;
- `docs`: documentação do protocolo;
- `tests`: testes automatizados.