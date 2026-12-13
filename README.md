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

## Arquitetura e responsabilidades das pastas

A arquitetura do NetSonda separa a coleta das medições, o processamento no servidor, o acesso aos dados e os recursos de desenvolvimento.

### `placa`

Contém o firmware MicroPython executado na BitDogLab real.

A placa testa os alvos de rede, apresenta o estado nos LEDs e no display, controla o buzzer e envia os resultados ao servidor por uma conexão TCP.

O arquivo privado `placa/config.py` guarda as configurações reais da placa e não deve ser enviado ao GitHub. O repositório contém apenas o modelo `placa/config.example.py`.

### `simulador`

Contém o simulador da BitDogLab usado durante o desenvolvimento.

O simulador executa os mesmos tipos de teste de rede da placa e utiliza o mesmo protocolo TCP em linhas JSON. Ele permite desenvolver e testar o servidor mesmo quando a placa física não estiver disponível.

Na apresentação final, o sistema deve ser demonstrado com a BitDogLab real.

### `servidor`

Contém os componentes centrais do NetSonda.

Suas principais responsabilidades são:

- receber várias conexões TCP simultaneamente;
- autenticar cada sonda por identificador e token;
- processar as mensagens do protocolo JSON;
- armazenar sondas, alvos, medições e incidentes no SQLite;
- detectar quedas e retornos;
- enviar alertas pelo Telegram;
- disponibilizar os dados pela API REST;
- registrar a auditoria dos comandos do bot.

A placa conversa diretamente somente com o servidor TCP. O bot, o painel e os scripts não acessam a placa.

### `bot`

Contém o cliente do Telegram usado pelos administradores.

O bot consulta o NetSonda por meio da API REST e não acessa diretamente a placa nem o banco SQLite. Ele utiliza long polling, fazendo somente conexões de saída para o Telegram.

Por esse motivo, o bot funciona atrás de NAT e dentro da rede do campus sem precisar de IP público, redirecionamento de portas ou regra de entrada no firewall.

Somente os `chat_id` configurados como autorizados podem executar comandos. Tentativas de usuários não autorizados são ignoradas e registradas para auditoria.

### `scripts`

Contém os scripts de administração e automação.

Entre suas responsabilidades estão o cadastro administrativo de sondas e a futura geração do relatório de disponibilidade das últimas 24 horas, que poderá ser agendado pelo `cron`.

Os scripts que precisam consultar o estado do sistema devem utilizar a API REST.

### `painel`

Contém a interface web do NetSonda.

O painel apresentará o estado dos alvos, os incidentes e a disponibilidade. Ele consultará o servidor pela API REST e receberá atualizações em tempo real pelo WebSocket.

O painel não acessa diretamente a placa nem o banco SQLite.

### `docs`

Contém a documentação complementar do projeto.

Nessa pasta ficam a especificação do protocolo TCP em linhas JSON, diagramas da arquitetura e outros documentos técnicos necessários para compreender e reproduzir o sistema.

### `dados`

Contém o banco SQLite gerado durante a execução.

O arquivo do banco guarda as sondas, os alvos, as medições, os incidentes e os registros de auditoria do bot.

Os arquivos reais do banco são gerados localmente e estão protegidos pelo `.gitignore`, portanto não são enviados ao GitHub.

### `relatorios`

Recebe os relatórios gerados pelos scripts de automação.

O conteúdo gerado durante a execução não é enviado ao GitHub. Apenas o arquivo `.gitkeep` mantém a pasta presente no repositório.

### `backups`

Recebe as cópias de segurança produzidas pelos scripts de backup.

Os arquivos de backup são gerados localmente e não são enviados ao GitHub.

### `tests`

### `tests`

Contém os testes automatizados do projeto.

Os arquivos dessa pasta não participam da execução normal do NetSonda. Eles existem somente para verificar, durante o desenvolvimento, se cada componente apresenta o comportamento esperado.

Os testes não são executados pelo servidor TCP, pela API REST, pela placa, pelo simulador ou pelo bot. Eles são iniciados separadamente por um desenvolvedor, integrante da equipe, professor ou processo de integração contínua.

No estágio atual do projeto, a execução é feita manualmente no terminal, a partir da pasta principal do NetSonda:

```powershell
python -m unittest discover -s tests -v
```

O módulo `unittest` procura dentro da pasta `tests` os arquivos cujo nome começa com `test_` e executa os casos de teste encontrados.

Os testes de banco utilizam arquivos SQLite temporários e dados controlados. Esses arquivos são eliminados depois dos testes, evitando alterações no banco real localizado em `dados/netsonda.db`.

Quando necessário, serviços externos e envios de mensagens são simulados. Dessa forma, os testes podem verificar o comportamento do código sem depender de uma conexão real com o Telegram e sem enviar alertas durante cada execução.

Um resultado `OK` indica que todos os comportamentos verificados continuam funcionando. Um resultado `FAILED` ou `ERROR` indica que algum comportamento esperado deixou de funcionar ou que ocorreu uma falha durante a execução.

Os testes automatizados não substituem a demonstração do sistema em funcionamento com servidor, simulador ou placa real. Eles complementam a demonstração, fornecendo evidências de que as regras internas foram verificadas.

Eles podem ser executados com:

```powershell
python -m unittest discover -s tests -v

## Relatório automático de disponibilidade

O script `scripts/relatorio_24h.py` consulta a API REST e gera um
relatório CSV com a disponibilidade dos alvos nas últimas 24 horas.

Execução manual:

```powershell
python -m scripts.relatorio_24h