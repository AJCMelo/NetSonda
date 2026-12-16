# NetSonda

Sistema distribuído de monitoramento de serviços de rede desenvolvido como projeto da disciplina de Redes de Computadores do Instituto Federal de Educação, Ciência e Tecnologia do Rio Grande do Norte (IFRN) — Campus Natal-Central.

O NetSonda utiliza uma placa BitDogLab V6.3 como sonda física para testar serviços TCP, DNS e HTTP. Os resultados são enviados para um servidor central, armazenados em SQLite e disponibilizados por API REST, painel WebSocket, bot do Telegram e relatórios CSV.

![Arquitetura do NetSonda](docs/arquitetura_netsonda.png)

## Autoria

Projeto individual desenvolvido por:

**Ana Júlia Correia de Melo**

Não existem dois integrantes no desenvolvimento deste projeto. A implementação, configuração, validação da placa física, execução dos testes e apresentação são de responsabilidade da autora.

---

## Objetivo do sistema

O objetivo do NetSonda é detectar automaticamente falhas em serviços de rede e registrar:

- quando uma falha começou;
- qual serviço apresentou problema;
- qual sonda detectou a falha;
- o motivo informado pelo teste;
- quando o serviço voltou a funcionar;
- quanto tempo o incidente durou;
- quando uma sonda deixou de enviar medições;
- quando a comunicação com a sonda foi restabelecida.

Além do armazenamento dos dados, o sistema apresenta as informações por diferentes interfaces:

- painel web em tempo real;
- bot do Telegram;
- API REST;
- alertas automáticos no Telegram;
- relatórios CSV das últimas 24 horas.

---

## Visão geral da arquitetura

```mermaid
flowchart TD
    A["BitDogLab V6.3<br>MicroPython"] -->|JSON sobre TCP| B["Servidor TCP<br>porta 5555"]
    B --> C["SQLite<br>medições e incidentes"]
    C --> D["API REST<br>porta 5000"]
    C --> E["Servidor WebSocket<br>porta 8765"]
    D --> F["Bot Telegram<br>long polling"]
    D --> G["Relatório CSV<br>últimas 24 horas"]
    D --> J["Descoberta de serviços<br>consulta /api/status"]
    D --> K["SOAP/XML<br>/soap/status"]
    E --> H["Painel web<br>porta 8000"]
    B --> I["Alertas Telegram<br>queda e retorno"]
```

### Quem faz o quê

| Componente | Quem executa | O que faz | Para que serve |
|---|---|---|---|
| Firmware da placa | BitDogLab V6.3 | Testa alvos TCP, DNS e HTTP | Detectar o estado dos serviços diretamente na rede |
| Servidor TCP | Computador central | Recebe e valida as mensagens da placa | Centralizar medições de uma ou mais sondas |
| Protocolo JSON | Placa e servidor TCP | Define o formato das mensagens | Garantir que ambos interpretem os dados da mesma maneira |
| SQLite | Computador central | Armazena sondas, alvos, medições e incidentes | Manter o histórico do monitoramento |
| API REST | Computador central | Consulta o banco e entrega respostas JSON | Disponibilizar dados para bot, scripts e outras interfaces |
| Servidor WebSocket | Computador central | Envia atualizações periódicas ao painel | Atualizar o painel sem recarregar a página |
| Painel web | Navegador | Exibe estados e incidentes visualmente | Permitir acompanhamento em tempo real |
| Bot Telegram | Computador central | Processa comandos dos usuários autorizados | Permitir consultas remotas pelo Telegram |
| Módulo de alertas | Servidor TCP | Envia mensagens de queda e retorno | Avisar os administradores sem necessidade de consulta |
| Monitor de comunicação | Thread do servidor TCP | Verifica se as sondas continuam enviando medições | Detectar placas desligadas ou desconectadas |
| Relatório de 24 horas | Script executado pelo computador | Consulta a API e gera CSV | Produzir um resumo periódico de disponibilidade |
| Descoberta de serviços | Script executado pelo computador | Varre uma faixa IPv4 privada e consulta `/api/status` | Sugerir alvos ainda não cadastrados sem alterar o banco |
| Serviço SOAP/XML | API Flask | Representa o status em envelope SOAP 1.2 | Demonstrar interoperabilidade com clientes baseados em XML |
| Inicializador | Computador central | Inicia os serviços em processos separados | Simplificar a execução do sistema |
| Testes automatizados | Desenvolvedor, professor ou integração contínua | Verificam os componentes isoladamente | Detectar regressões durante o desenvolvimento |

---

## Fluxo completo de uma medição

1. A BitDogLab conecta-se à rede Wi-Fi.

2. O firmware abre uma conexão TCP com o servidor central.

3. A placa envia seu identificador e token de autenticação.

4. O servidor compara o token recebido com o hash armazenado no banco.

5. Depois da autenticação, a placa cadastra ou atualiza os seus alvos.

6. A placa executa os testes TCP, DNS e HTTP.

7. Cada resultado é enviado ao servidor em uma mensagem JSON terminada por nova linha.

8. O servidor valida a mensagem e grava a medição no SQLite.

9. Se o resultado indicar falha, o servidor abre um incidente.

10. Se já existir um incidente aberto para aquele alvo, uma nova falha não cria duplicidade.

11. Quando o alvo volta a responder, o incidente é encerrado.

12. A duração é calculada pela diferença entre o início e o fim do incidente.

13. O módulo de alertas envia a notificação correspondente pelo Telegram.

14. A API REST, o painel WebSocket, o bot e os relatórios consultam os dados armazenados.

---

## Comportamento da placa física

A implementação foi validada em uma BitDogLab V6.3 com Raspberry Pi Pico W e MicroPython.

A placa executa continuamente os seguintes tipos de teste:

### TCP

Tenta estabelecer uma conexão com o host e a porta configurados.

Esse teste confirma se existe um serviço aceitando conexões naquela porta.

### DNS

Tenta resolver um nome de domínio para um endereço IP.

Esse teste confirma se a resolução de nomes está funcionando.

### HTTP

Abre uma conexão com o servidor HTTP, envia uma requisição e interpreta o código de resposta.

Esse teste confirma tanto a conectividade TCP quanto o funcionamento da aplicação HTTP.

### Indicação física

A placa utiliza seus componentes físicos para representar o estado do monitoramento:

- cada alvo ativo ocupa exatamente uma posição na matriz, inclusive quando está em falha;
- LEDs verdes indicam alvos funcionando;
- LEDs vermelhos indicam alvos com falha;
- o LED RGB representa o estado geral;
- o buzzer é acionado quando uma nova transição de funcionamento para falha é detectada;
- o botão A silencia o alarme sonoro;
- a matriz continua indicando visualmente a falha mesmo depois que o alarme é silenciado.
- o OLED mostra nome, estado e latência do alvo selecionado;
- o joystick percorre os alvos nos dois sentidos;
- um movimento mantido no joystick produz somente uma troca até ele voltar ao centro.

Cada alvo ativo permanece representado na matriz durante todo o monitoramento. Uma falha não reduz a quantidade de alvos: ela altera somente a cor da posição correspondente. Para evitar ambiguidade, a documentação utiliza abaixo uma evidência de operação normal, na qual a quantidade mostrada no OLED coincide com as posições ativas na matriz.

### Estados registrados na placa

Os estados de operação e inicialização foram registrados diretamente na BitDogLab, sem depender do Thonny para manter o firmware em execução.

![BitDogLab monitorando um alvo específico](docs/evidencias_novas/placa_04_operacao_normal.webp)

*Em operação normal, o OLED identifica o alvo 1 de 5, informa seu estado e apresenta a latência medida. As cinco posições verdes correspondem aos cinco serviços monitorados.*

![BitDogLab conectando ao Wi-Fi](docs/evidencias_novas/placa_02_conectando_servidor.webp)

*Durante a inicialização, a placa estabelece a conexão com a rede sem fio.*

![BitDogLab conectando ao servidor TCP](docs/evidencias_novas/placa_01_conectando_wifi.webp)

*Depois do Wi-Fi, a placa abre a conexão TCP com o servidor central.*

![BitDogLab autenticada pelo NetSonda](docs/evidencias_novas/placa_03_autenticada.jpeg)

*O servidor autentica a sonda `BITDOG-01` e devolve o identificador interno 2.*

### Reconexão

Se a conexão com o servidor for perdida, o firmware:

1. fecha a conexão anterior;
2. aguarda o intervalo de nova tentativa;
3. reconecta ao Wi-Fi, se necessário;
4. abre uma nova conexão TCP;
5. autentica novamente a sonda;
6. recadastra os alvos;
7. volta a transmitir as medições.

Quando o firmware está salvo na placa como `main.py`, ele é iniciado automaticamente pelo MicroPython ao energizar a BitDogLab. Nesse caso, a operação normal não depende do Thonny.

---

## Alvos utilizados na placa física

A sonda física `BITDOG-01` foi validada com os seguintes alvos:

| Alvo | Tipo | Finalidade |
|---|---|---|
| Servidor TCP NetSonda | TCP | Verificar a porta 5555 do servidor central |
| API REST NetSonda | TCP | Verificar se a porta 5000 está acessível |
| Resolução DNS externa | DNS | Verificar a resolução de um domínio externo |
| Status HTTP NetSonda | HTTP | Consultar a rota `/api/status` da API |
| painel | TCP | Verificar a porta 8000 do painel web |

---

## Servidor TCP concorrente

O servidor TCP é iniciado pelo módulo:

```text
servidor/servidor_tcp.py
```

Sua responsabilidade é:

- escutar conexões na porta 5555;
- atender várias sondas simultaneamente;
- criar uma thread para cada cliente;
- receber mensagens separadas por nova linha;
- autenticar a sonda;
- validar o protocolo;
- cadastrar alvos;
- registrar medições;
- abrir e encerrar incidentes;
- iniciar alertas assíncronos;
- manter o monitor de comunicação das sondas.

O uso de threads impede que uma sonda bloqueie o atendimento das outras.

### Demonstração com duas conexões simultâneas

O requisito de concorrência foi validado com:

- `BITDOG-01`: BitDogLab V6.3 física, com 5 alvos;
- `LAB1`: simulador, com 4 alvos.

As duas sondas permaneceram conectadas simultaneamente à porta 5555, totalizando 9 alvos online. O simulador é permitido pelo enunciado como segunda conexão para a demonstração do servidor concorrente; ele não é apresentado como uma segunda placa real.

![Painel atualizado com a BitDogLab física e o simulador online](docs/evidencias_novas/painel_resumo_duas_sondas.webp)

*O painel apresenta simultaneamente a BitDogLab física e o simulador, com cinco e quatro alvos online, respectivamente.*

No painel, cada sonda possui seu próprio resumo. As medições são vinculadas ao respectivo `sonda_id`, impedindo que os resultados de uma conexão sejam atribuídos à outra.

O teste automatizado específico pode ser executado com:

```powershell
python -m unittest tests.test_servidor_tcp.TestServidorTCP.test_atende_duas_sondas_simultaneamente -v
```

O servidor pode ser iniciado isoladamente com:

```powershell
python -m servidor.servidor_tcp
```

---

## Protocolo de comunicação

A BitDogLab e o servidor central comunicam-se usando:

- TCP;
- mensagens JSON;
- codificação UTF-8;
- uma mensagem por linha;
- nova linha como delimitador.

A documentação detalhada está em:

```text
docs/protocolo.md
```

O protocolo possui mensagens para:

- autenticação;
- cadastro de alvo;
- envio de medição;
- respostas de sucesso;
- respostas de erro.

Exemplos de códigos de resposta:

- `200`: operação realizada;
- `400`: mensagem ou JSON inválido;
- `401`: autenticação recusada;
- `409`: conflito de estado;
- `500`: erro interno.

O token não é transmitido depois da etapa de autenticação.

---

## Banco de dados

O NetSonda utiliza SQLite.

O arquivo padrão é:

```text
dados/netsonda.db
```

Principais tabelas:

| Tabela | Responsabilidade |
|---|---|
| `sondas` | Identificadores, descrições, tokens em hash e estado das sondas |
| `alvos` | Serviços monitorados por cada sonda |
| `medicoes` | Resultados individuais dos testes |
| `incidentes` | Quedas e retornos dos alvos |
| `incidentes_sondas` | Perdas e restabelecimentos de comunicação das sondas |
| `comandos_bot` | Auditoria dos comandos recebidos pelo bot |
| `comandos_sondas` | Fila persistente de comandos remotos destinados às sondas |

O banco ativa chaves estrangeiras e possui restrições para impedir:

- tipo de alvo inválido;
- relacionamentos inconsistentes;
- mais de um incidente aberto para o mesmo alvo;
- uso de token em texto puro.

### Evidências do banco populado

Uma cópia consistente do banco foi criada com a função de backup do SQLite e validada com `PRAGMA integrity_check`. Os prints abaixo omitem valores sensíveis, como `token_hash`, `chat_id` e credenciais.

![Validação do banco SQLite pela linha de comando](docs/evidencias_novas/banco/db_00_validacao_terminal.webp)

*A consulta executada no terminal confirma a integridade do arquivo e apresenta as quantidades de registros persistidos em cada tabela funcional.*

![Estrutura do banco SQLite no DB Browser for SQLite](docs/evidencias_novas/banco/db_01_estrutura.png)

*Estrutura persistente do NetSonda, com tabelas para sondas, alvos, medições, incidentes, comunicação e comandos.*

![Consulta das duas sondas e suas quantidades de alvos](docs/evidencias_novas/banco/db_02_sondas.webp)

*Consulta SQL que comprova a BitDogLab física e o simulador ativos simultaneamente, com cinco e quatro alvos ativos.*

#### Registros produzidos pelo LAB1

O `LAB1` não representa uma segunda placa física. Ele é o simulador utilizado como segunda conexão simultânea para comprovar que o servidor TCP concorrente atende mais de um cliente ao mesmo tempo. Suas medições são persistidas normalmente e permanecem separadas das medições da `BITDOG-01` por meio do `sonda_id`.

Os quatro alvos do simulador são:

- `Página HTTP local`, testada por HTTP;
- `Resolução DNS local`, testada por DNS;
- `Servidor HTTP local`, testado por conexão TCP;
- `Servidor TCP NetSonda`, testado por conexão TCP.

![Medições dos quatro alvos do simulador LAB1](docs/evidencias_novas/banco/db_08_lab1_medicoes.png)

*O banco registra separadamente as quatro medições do ciclo do `LAB1`, incluindo instante, resultado, latência, código de resposta e detalhe. Na evidência, os quatro alvos retornaram sucesso.*

![Consulta dos alvos ativos e removidos](docs/evidencias_novas/banco/db_03_alvos.webp)

*O alvo `web` permanece no histórico como removido, enquanto somente os nove alvos ativos integram o monitoramento atual.*

![Consulta dos comandos remotos processados](docs/evidencias_novas/banco/db_04_comandos.png)

*A fila persistente registra criação, entrega, conclusão e resultado dos comandos de adição e remoção executados pela placa.*

![Consulta dos incidentes dos alvos](docs/evidencias_novas/banco/db_05_incidentes.png)

*Os incidentes armazenam início, fim, duração e motivo, incluindo timeout TCP e falha transitória de resolução DNS.*

![Consulta das medições mais recentes](docs/evidencias_novas/banco/db_06_medicoes.png)

*As medições relacionam sonda e alvo e armazenam instante, sucesso, latência, código de resposta e detalhe técnico.*

![Consulta das perdas de comunicação das sondas](docs/evidencias_novas/banco/db_07_incidentes_sondas.png)

*As interrupções de comunicação também são persistidas, permitindo comprovar o início da perda e o posterior restabelecimento.*

---

## Controle de incidentes

Um incidente de alvo é aberto quando uma medição muda para falha.

O incidente permanece aberto enquanto as medições continuarem falhando. Falhas consecutivas não criam vários incidentes para o mesmo alvo.

Quando chega uma medição de sucesso:

- o campo de término é preenchido;
- a duração é calculada;
- o incidente é considerado encerrado;
- um alerta de retorno pode ser enviado.

Essa lógica está implementada principalmente em:

```text
servidor/incidentes.py
```

---

## Monitoramento da comunicação das sondas

Além de monitorar os serviços, o NetSonda verifica se cada sonda continua enviando medições.

O monitor é implementado em:

```text
servidor/comunicacao_sondas.py
```

Ele é executado por uma thread iniciada pelo servidor TCP.

Por padrão:

- a última medição de cada sonda é consultada;
- se não houver nova medição por mais de 90 segundos, a sonda é classificada como sem comunicação;
- um incidente de comunicação é aberto;
- um alerta é enviado pelo Telegram;
- quando novas medições chegam, o incidente é encerrado;
- outro alerta informa o restabelecimento.

A API também informa a idade da medição mais recente e pode classificar os alvos como:

- `online`;
- `offline`;
- `desconhecido`;
- `sem_comunicacao`.

![Painel com a BitDogLab sem comunicação e o simulador ainda online](docs/evidencias_novas/painel_sonda_sem_comunicacao.webp)

*Com a alimentação da BitDogLab interrompida, seus cinco alvos passam para `SEM COMUNICAÇÃO`, enquanto a conexão concorrente do simulador permanece online.*

![Histórico das perdas de comunicação das sondas](docs/evidencias_novas/perdas_comunicacao_sondas.png)

*O painel registra última medição, início da perda, restabelecimento, duração e motivo de cada interrupção.*

![BitDogLab desligada para o teste de perda de comunicação](docs/evidencias_novas/placa_06_sem_alimentacao.webp)

*A interrupção física da alimentação foi utilizada para demonstrar a detecção real da ausência de medições.*

### Limitação importante

O monitor de comunicação é uma thread interna do processo `servidor.servidor_tcp`.

Ele detecta quando uma sonda deixa de transmitir, desde que o servidor TCP continue funcionando.

Ele não consegue enviar um alerta quando o próprio processo do servidor TCP é encerrado, pois a thread do monitor também é encerrada. Para detectar a indisponibilidade do servidor central seria necessário um observador externo, como:

- outra máquina;
- outro serviço de monitoramento;
- uma segunda sonda independente;
- um serviço de supervisão do sistema operacional.

Essa limitação faz parte da arquitetura atual e deve ser considerada na apresentação do projeto.

---

## Alertas pelo Telegram

Os alertas são implementados principalmente em:

```text
servidor/alertas.py
```

O servidor TCP pode enviar alertas mesmo que o processo interativo `bot.bot` não esteja executando.

Isso acontece porque existem duas responsabilidades distintas:

| Componente | Responsabilidade |
|---|---|
| `servidor/alertas.py` | Enviar notificações automáticas de queda e retorno |
| `bot/bot.py` | Receber e responder aos comandos enviados pelos usuários |

Os alertas são disparados quando ocorre:

- queda de um alvo;
- retorno de um alvo;
- perda de comunicação de uma sonda;
- restabelecimento da comunicação de uma sonda.

O envio é realizado por requisições HTTPS à Bot API do Telegram. As evidências utilizadas na documentação preservam somente as mensagens necessárias à demonstração e omitem conversas, identificadores e códigos de acesso.

---

## Bot do Telegram

O bot interativo está em:

```text
bot/bot.py
```

Ele utiliza long polling.

No long polling, o programa inicia uma conexão de saída com os servidores do Telegram e pergunta se existem novas atualizações. O Telegram mantém a requisição aberta por um período e devolve os comandos quando eles aparecem.

Como a conexão é iniciada pelo computador, o bot funciona atrás de NAT sem exigir:

- abertura de porta no roteador;
- endereço IP público;
- webhook;
- servidor HTTPS público.

### Comandos

| Comando | Função |
|---|---|
| `/start` | Apresenta o bot |
| `/ajuda` | Lista os comandos disponíveis |
| `/status` | Mostra o estado atual dos alvos |
| `/historico` | Mostra os incidentes mais recentes |
| `/historico N` | Define a quantidade de incidentes, respeitando o limite do sistema |
| `/historico TIPO [N]` | Filtra incidentes por `tcp`, `dns` ou `http` |
| `/disponibilidade DIAS` | Consulta a disponibilidade do período |
| `/sondas` | Lista as sondas e seus estados de comunicação |
| `/alvo add NOME HOST:PORTA [SONDA]` | Enfileira o cadastro de um alvo TCP |
| `/alvo del NOME [SONDA]` | Enfileira a remoção de um alvo |
| `/intervalo SEGUNDOS [SONDA]` | Altera o intervalo de testes |
| `/testar [SONDA]` | Solicita um novo ciclo imediatamente |
| `/silenciar MINUTOS [SONDA]` | Silencia remotamente o buzzer pelo período informado |

O bot somente responde aos IDs configurados como autorizados.

Para iniciar:

```powershell
python -m bot.bot
```

O bot é iniciado separadamente do inicializador principal porque é uma interface opcional. O monitoramento da placa, o banco, a API e os alertas automáticos continuam funcionando sem o bot interativo.

### Entrega dos comandos à placa

O bot não acessa a placa diretamente. O fluxo é:

1. o usuário autorizado envia o comando ao Telegram;
2. o bot valida a sintaxe e chama a API REST;
3. a API grava o comando em `comandos_sondas`;
4. a placa solicita comandos pela conexão TCP autenticada;
5. o servidor entrega o próximo comando pendente;
6. a placa executa e devolve o resultado;
7. o servidor registra conclusão, sucesso e mensagem final.

Essa fila persiste mesmo se a placa estiver temporariamente desconectada.

![Comando remoto de inclusão de alvo e alerta de queda no Telegram](docs/evidencias_novas/comando_alvo_web_telegram.webp)

*Evidência do fluxo remoto: o bot confirma o enfileiramento do comando, a placa passa a testar o alvo e o sistema envia o alerta quando o endereço configurado não responde dentro do limite.*

---

## Auditoria dos comandos

Os comandos recebidos pelo bot são registrados por uma rota protegida da API:

```text
POST /api/auditoria/comandos
```

A auditoria registra informações como:

- data e hora;
- ID do chat;
- nome do usuário;
- comando e argumentos;
- indicação de autorização.

A rota exige a chave interna `NETSONDA_API_KEY`.

A auditoria permite verificar quem utilizou o bot e quais comandos foram solicitados.

---

## API REST

A API está implementada em:

```text
servidor/api.py
```

Por padrão, ela escuta na porta 5000.

### Rotas principais

#### Estado atual

```http
GET /api/status
```

Retorna:

- sonda;
- alvo;
- tipo;
- host e porta;
- última medição;
- sucesso;
- latência;
- detalhes;
- estado;
- idade da medição;
- limite de comunicação.

#### Histórico de incidentes

```http
GET /api/incidentes
```

Aceita o parâmetro opcional:

```http
GET /api/incidentes?limite=10
```

#### Disponibilidade

```http
GET /api/disponibilidade?dias=1
```

Retorna a disponibilidade calculada para o período solicitado.

Quando não existem medições no período, a API identifica a situação como `sem_dados`, evitando representar ausência de informação como 100% de disponibilidade.

#### Auditoria

```http
POST /api/auditoria/comandos
```

Rota interna protegida pela chave da API.

#### Comunicação das sondas

```http
GET /api/sondas
```

Lista identificador, descrição, estado, quantidade de alvos, última conexão, última medição e idade da medição.

#### Comandos remotos

```http
POST /api/comandos/sondas
```

Rota protegida por `NETSONDA_API_KEY`, utilizada pelo bot para enfileirar comandos destinados às sondas.

### Início isolado

```powershell
python -m servidor.api
```

O servidor exibido pelo Flask é adequado para desenvolvimento e demonstração acadêmica. Em uma implantação de produção, seria necessário utilizar um servidor WSGI apropriado.

---

## SOAP/XML equivalente ao status REST

A rota adicional:

```http
GET /soap/status
POST /soap/status
```

reutiliza `consultar_status()`, a mesma função chamada por `GET /api/status`. Assim, JSON e XML representam a mesma fotografia do sistema.

| Característica | REST | SOAP/XML |
|---|---|---|
| Rota | `/api/status` | `/soap/status` |
| Métodos | GET | GET e POST |
| Tipo de conteúdo | `application/json` | `application/soap+xml` |
| Estrutura | Objetos e listas JSON | `Envelope`, `Body` e `StatusResponse` |
| Valor ausente | `null` | `xsi:nil="true"` |
| Fonte dos dados | `consultar_status()` | `consultar_status()` |
| Uso no projeto | Bot, scripts e integrações simples | Demonstração de interoperabilidade XML |

Exemplo resumido:

```xml
<soap:Envelope xmlns:soap="http://www.w3.org/2003/05/soap-envelope">
  <soap:Body>
    <ns:StatusResponse xmlns:ns="https://netsonda.local/soap">
      <ns:total>5</ns:total>
      <ns:alvos>...</ns:alvos>
    </ns:StatusResponse>
  </soap:Body>
</soap:Envelope>
```

A REST foi escolhida para os clientes internos por ser mais simples e leve. O SOAP/XML existe como interface equivalente para clientes que exigem XML estruturado.

---

## Painel em tempo real

O painel está localizado em:

```text
painel/
```

Arquivos principais:

| Arquivo | Responsabilidade |
|---|---|
| `painel/index.html` | Estrutura da página |
| `painel/style.css` | Aparência, cores e adaptação visual |
| `painel/app.js` | Conexão WebSocket e atualização dos dados |

O servidor WebSocket está em:

```text
servidor/servidor_websocket.py
```

Ele consulta os dados do NetSonda e envia uma fotografia atualizada do estado para os navegadores conectados.

Por padrão:

- WebSocket: porta 8765;
- atualização: aproximadamente a cada 5 segundos;
- painel HTTP: porta 8000.

O WebSocket evita que o usuário precise atualizar manualmente a página.

### Gráfico de latência

O painel possui um seletor de alvo e um gráfico SVG com as 30 medições mais recentes. O gráfico apresenta:

- nome da sonda e do alvo;
- latência em milissegundos;
- pontos de sucesso e falha;
- maior latência do período;
- horários inicial e final da série.

O histórico é incluído no snapshot WebSocket, portanto a troca de alvo não exige uma nova rota no navegador.

![Gráfico do alvo web durante a falha e após o restabelecimento](docs/evidencias_novas/comando_web_grafico_queda_retorno.webp)

*Evidência do ciclo completo: os pontos vermelhos próximos de cinco segundos representam os timeouts de `10.28.0.10:80`; depois da atualização para o endereço alcançável `192.168.0.168:8000`, os pontos passam a verdes e apresentam baixa latência.*

![Painel após o restabelecimento do alvo web](docs/evidencias_novas/comando_web_retorno_online.webp)

*Depois da correção do endereço, a BitDogLab apresenta seis alvos online e o serviço `web` volta a responder.*

![Incidente do alvo web encerrado automaticamente](docs/evidencias_novas/comando_web_incidente_encerrado.png)

*O incidente permanece registrado com início, fim, duração e motivo, mesmo depois do restabelecimento automático.*

---

## Relatório das últimas 24 horas

O relatório é gerado pelo script:

```text
scripts/relatorio_24h.py
```

Ele:

1. consulta `/api/disponibilidade?dias=1`;
2. valida a resposta da API;
3. cria um arquivo CSV;
4. usa ponto e vírgula como separador;
5. registra o estado do período;
6. informa quando não existem dados;
7. grava o arquivo em `relatorios/`.

Execução manual:

```powershell
python -m scripts.relatorio_24h
```

Os arquivos seguem o padrão:

```text
disponibilidade_24h_AAAA-MM-DD_HH-MM-SS.csv
```

Exemplos de relatórios gerados durante a validação:

```text
disponibilidade_24h_2026-12-15_15-20-21.csv
disponibilidade_24h_2026-12-15_15-15-46.csv
disponibilidade_24h_2026-12-14_20-50-02.csv
```

Esses arquivos confirmam que o relatório pode ser executado repetidamente e que cada execução produz um novo histórico.

Os relatórios gerados são ignorados pelo Git porque são dados de execução, e não código-fonte.

### Automação

O relatório foi configurado no Agendador de Tarefas do Windows para ser executado automaticamente.

A automação é realizada pelo sistema operacional, que chama o interpretador Python do ambiente virtual e executa o módulo do relatório.

A API REST precisa estar disponível no momento da execução, pois o script utiliza a API como fonte de dados.

As instruções detalhadas estão em:

```text
docs/agendamento_relatorio.md
```

---

## Descoberta de serviços na rede local

O script:

```text
scripts/descobrir_alvos.py
```

varre portas TCP em uma faixa IPv4 privada autorizada. Depois consulta `GET /api/status` para retirar da lista os pares host/porta já monitorados.

Ele não:

- acessa o SQLite diretamente;
- conversa diretamente com a placa;
- altera o banco;
- cadastra alvos automaticamente;
- aceita redes públicas;
- varre mais de 1.024 endereços por execução.

Exemplo doméstico:

```powershell
python -m scripts.descobrir_alvos `
    --rede "192.168.0.0/24" `
    --api-url "http://127.0.0.1:5000" `
    --sonda "BITDOG-01"
```

No IFRN, o script só pode ser usado na faixa de IPs do laboratório expressamente autorizada pelo professor ou pela equipe responsável.

---

## Inicializador dos serviços

O arquivo:

```text
scripts/iniciar_netsonda.py
```

inicia os componentes centrais em processos separados:

- servidor TCP;
- API REST;
- servidor WebSocket;
- servidor HTTP do painel.

Execução:

```powershell
python -m scripts.iniciar_netsonda
```

Depois da inicialização, o painel fica disponível em:

```text
http://127.0.0.1:8000
```

Para encerrar os serviços iniciados pelo script, pressione:

```text
CTRL+C
```

O bot do Telegram deve ser iniciado separadamente:

```powershell
python -m bot.bot
```

---

## Simulador

A pasta:

```text
simulador/
```

contém um simulador utilizado durante o desenvolvimento antes da integração completa da placa física.

O simulador permite:

- autenticar uma sonda virtual;
- cadastrar alvos;
- realizar testes de rede;
- enviar medições;
- validar incidentes sem depender da placa.

Execução:

```powershell
python -m simulador.bitdoglab_sim
```

A sonda `LAB1` encontrada no banco pertence a esse simulador.

Ela pode continuar aparecendo no histórico porque os dados antigos são preservados. Isso não significa que o simulador esteja atualmente em execução.

A sonda física utilizada no sistema final é identificada como:

```text
BITDOG-01
```

---

## Organização de pastas e arquivos

```text
NetSonda/
├── bot/
│   └── bot.py
├── dados/
│   └── netsonda.db
├── docs/
│   ├── agendamento_relatorio.md
│   ├── arquitetura_netsonda.png
│   ├── evidencias/
│   │   └── painel_duas_sondas.webp
│   └── protocolo.md
├── painel/
│   ├── app.js
│   ├── index.html
│   └── style.css
├── placa/
│   ├── config.example.py
│   ├── diagnostico_hardware.py
│   ├── hardware.py
│   ├── main.py
│   ├── teste_hardware_estados.py
│   ├── teste_testes_rede.py
│   ├── teste_wifi.py
│   └── testes_rede.py
├── relatorios/
├── scripts/
│   ├── cadastrar_sonda.py
│   ├── descobrir_alvos.py
│   ├── iniciar_netsonda.py
│   └── relatorio_24h.py
├── servidor/
│   ├── alertas.py
│   ├── api.py
│   ├── auditoria.py
│   ├── banco.py
│   ├── comandos_sondas.py
│   ├── comunicacao_sondas.py
│   ├── incidentes.py
│   ├── protocolo.py
│   ├── servidor_tcp.py
│   ├── servidor_websocket.py
│   └── sondas.py
├── simulador/
├── tests/
├── .env.example
├── .gitignore
├── README.md
└── requirements.txt
```

### Responsabilidade das pastas

#### `placa/`

Contém o firmware MicroPython da BitDogLab e os programas de diagnóstico do hardware.

O arquivo `main.py`, quando copiado para a placa, inicia automaticamente o monitoramento.

#### `servidor/`

Contém as regras centrais do sistema:

- banco de dados;
- autenticação;
- protocolo;
- incidentes;
- alertas;
- API;
- WebSocket;
- servidor concorrente;
- monitoramento da comunicação.

#### `bot/`

Contém a interface interativa do Telegram.

#### `painel/`

Contém a interface web exibida no navegador.

#### `scripts/`

Contém tarefas administrativas e de automação que não fazem parte diretamente do processamento de cada medição.

#### `simulador/`

Contém a implementação usada para simular uma BitDogLab no computador.

#### `tests/`

Contém os testes automatizados usados no desenvolvimento.

Esses arquivos não participam da execução normal do NetSonda. Eles existem somente para verificar o comportamento do sistema durante o desenvolvimento e a manutenção.

Os testes não são executados automaticamente pelo servidor, pela placa ou pelo bot durante o funcionamento normal.

Eles são executados manualmente:

- pela desenvolvedora;
- pelo professor durante uma avaliação;
- ou por uma ferramenta de integração contínua, caso seja configurada no futuro.

---

## Instalação no computador

### 1. Criar o ambiente virtual

```powershell
python -m venv .venv
```

### 2. Ativar o ambiente

```powershell
.venv\Scripts\Activate.ps1
```

### 3. Instalar as dependências

```powershell
python -m pip install -r requirements.txt
```

Dependências principais:

- Flask;
- Requests;
- WebSockets.

---

## Variáveis de ambiente

O projeto utiliza as seguintes variáveis:

| Variável | Responsabilidade |
|---|---|
| `TELEGRAM_BOT_TOKEN` | Autenticar o bot na Bot API do Telegram |
| `TELEGRAM_CHAT_IDS_AUTORIZADOS` | Definir os usuários que podem consultar o bot e receber alertas |
| `NETSONDA_API_URL` | Informar onde a API REST está disponível |
| `NETSONDA_API_KEY` | Proteger rotas internas, como a auditoria |

Exemplo no PowerShell:

```powershell
[Environment]::SetEnvironmentVariable(
    "NETSONDA_API_URL",
    "http://127.0.0.1:5000",
    "User"
)
```

Depois de criar ou alterar uma variável permanente, é necessário abrir um novo terminal ou carregá-la para o processo atual.

Exemplo:

```powershell
$env:NETSONDA_API_URL = [Environment]::GetEnvironmentVariable(
    "NETSONDA_API_URL",
    "User"
)
```

O arquivo `.env.example` mostra os nomes esperados, mas não contém credenciais reais.

---

## Cadastro de uma sonda

O cadastro administrativo pode ser realizado com:

```powershell
python -m scripts.cadastrar_sonda
```

Para listar sondas:

```powershell
python -m scripts.cadastrar_sonda --listar
```

Cada sonda possui:

- identificador único;
- descrição;
- token próprio;
- estado ativo ou inativo.

O token exibido no cadastro deve ser colocado no `config.py` da placa.

O banco armazena somente o hash do token.

---

## Configuração da BitDogLab

O arquivo de exemplo está em:

```text
placa/config.example.py
```

Na placa, deve existir:

```text
config.py
```

O arquivo contém configurações como:

- SSID do Wi-Fi;
- senha do Wi-Fi;
- endereço IP do servidor;
- porta TCP;
- identificador da sonda;
- token da sonda;
- intervalo entre medições;
- lista de alvos.

O `config.py` real não deve ser enviado ao Git.

Os arquivos necessários devem ser copiados para o sistema de arquivos da placa usando o Thonny ou ferramenta equivalente.

O firmware principal precisa ser salvo na placa com o nome:

```text
main.py
```

### OLED e joystick

Após cada ciclo, o OLED mostra:

- posição do alvo na lista;
- nome do alvo;
- estado `ONLINE` ou `FALHA`;
- latência em milissegundos.

O joystick seleciona o alvo anterior ou seguinte. A navegação é circular e exige que o eixo retorne ao centro antes de aceitar outro movimento, evitando saltos involuntários.

---

## Portas utilizadas

| Porta | Protocolo | Serviço |
|---:|---|---|
| 5555 | TCP | Comunicação das sondas |
| 5000 | HTTP | API REST |
| 8765 | WebSocket | Atualizações do painel |
| 8000 | HTTP | Arquivos estáticos do painel |
| 8080 | HTTP | Serviço descartável sugerido para a demonstração de queda |

O Firewall do Windows precisa permitir o acesso necessário na rede privada.

A placa e o computador devem estar:

- na mesma rede local;
- ou em redes que possuam roteamento entre si.

---

## Funcionamento atrás de NAT

O bot funciona atrás de NAT porque usa long polling e inicia conexões de saída para o Telegram.

A BitDogLab, por outro lado, precisa conseguir alcançar o endereço do servidor TCP.

Na rede local, ela utiliza o IP privado do computador, por exemplo:

```text
192.168.0.168
```

Se a placa estivesse em outra rede, seria necessário disponibilizar o servidor por algum mecanismo seguro, como:

- VPN;
- túnel;
- roteamento entre redes;
- encaminhamento de porta com proteção adicional.

Não é recomendado expor diretamente as portas do projeto na internet sem autenticação adicional, criptografia e regras de firewall.

---

## Adaptação para a rede do IFRN

Os endereços `192.168.0.168`, `192.168.0.199` e a faixa `192.168.0.0/24` pertencem ao ambiente doméstico de desenvolvimento. Eles não são valores permanentes do projeto.

No laboratório é necessário obter ou confirmar:

1. SSID destinado à BitDogLab;
2. credencial compatível com o Pico W;
3. IPv4 do computador servidor;
4. faixa CIDR autorizada para descoberta;
5. serviços do laboratório que podem ser monitorados;
6. possibilidade de comunicação entre a placa e o computador;
7. regras locais de firewall.

Depois, devem ser atualizados no `config.py` da placa:

- SSID e senha;
- endereço do servidor TCP;
- endereços dos alvos;
- nomes DNS autorizados.

O bot continua sem precisar de IP público ou porta de entrada, pois usa long polling e inicia conexões de saída para o Telegram. Essa afirmação não elimina a necessidade de permitir, na rede local, que a placa alcance a porta TCP 5555 do computador.

Para uma demonstração controlada, pode ser iniciado no PC do laboratório:

```powershell
python -m http.server 8080 --bind 0.0.0.0
```

Esse serviço pode ser encerrado e reiniciado sem derrubar o servidor central, permitindo mostrar o ciclo queda, alerta, incidente e retorno.

---

## Segurança

As principais medidas adotadas são:

- token individual por sonda;
- token armazenado somente como hash;
- comparação segura do token;
- credenciais fora do código-fonte;
- `config.py` real ignorado pelo Git;
- banco de dados ignorado pelo Git;
- relatórios gerados ignorados pelo Git;
- lista de IDs autorizados no Telegram;
- chave interna para a auditoria;
- validação das mensagens JSON;
- validação de tipos, IDs, portas e parâmetros;
- princípio do menor privilégio;
- auditoria dos comandos administrativos;
- limitação de resultados retornados.

Credenciais reais não devem aparecer:

- no README;
- em commits;
- em capturas de tela;
- em mensagens de erro publicadas;
- no código-fonte.

---

## Testes automatizados

Todos os testes podem ser executados com:

```powershell
python -m unittest discover -s tests -v
```

Durante o desenvolvimento, a suíte alcançou:

```text
128 testes executados com sucesso
```

Os testes verificam, entre outros pontos:

- criação do banco;
- chaves estrangeiras;
- restrições das tabelas;
- autenticação das sondas;
- armazenamento seguro dos tokens;
- cadastro dos alvos;
- protocolo JSON;
- concorrência do servidor TCP;
- abertura e encerramento dos incidentes;
- alertas de queda e retorno;
- perda de comunicação das sondas;
- API REST;
- auditoria;
- cálculo de disponibilidade;
- geração de relatórios;
- WebSocket;
- inicializador dos serviços;
- bot do Telegram.
- SOAP/XML equivalente à REST;
- comandos remotos e fila persistente;
- OLED e joystick;
- gráfico de latência;
- descoberta de serviços pela API REST.

Os testes utilizam bancos temporários, objetos simulados e mocks para evitar:

- alteração do banco real;
- envio de mensagens reais;
- dependência da placa física;
- dependência de serviços externos.

---

## Testes realizados com hardware físico

Além dos testes automatizados no computador, foram realizados testes reais na BitDogLab:

- LED RGB vermelho, verde e azul;
- matriz de LEDs 5 × 5;
- buzzer;
- botão A;
- conexão Wi-Fi;
- resolução DNS;
- conexão TCP;
- requisição HTTP;
- autenticação da sonda;
- cadastro dos alvos;
- envio periódico de medições;
- abertura de incidentes;
- encerramento de incidentes;
- alerta de queda;
- alerta de retorno;
- silenciamento do buzzer;
- reconexão depois da indisponibilidade;
- inicialização automática pelo `main.py`.
- seleção de alvos pelo joystick;
- nome, estado e latência no OLED;
- execução simultânea da placa física e do simulador;
- nove alvos online distribuídos entre duas conexões TCP.

Os testes físicos são importantes porque os testes automatizados do computador não substituem a validação dos componentes eletrônicos e da rede sem fio.

---

## Execução recomendada

### Serviços centrais

```powershell
python -m scripts.iniciar_netsonda
```

### Bot interativo

Em outro terminal:

```powershell
python -m bot.bot
```

### Painel

No navegador:

```text
http://127.0.0.1:8000
```

### Relatório manual

```powershell
python -m scripts.relatorio_24h
```

### Testes

```powershell
python -m unittest discover -s tests -v
```

---

## Limitações atuais

- O monitor de sondas não detecta a queda do próprio servidor TCP.
- A implantação utiliza o servidor de desenvolvimento do Flask.
- O SQLite é adequado ao tamanho acadêmico atual, mas não foi projetado para grande volume distribuído.
- O painel foi planejado para rede local e não possui autenticação própria.
- As comunicações TCP da placa não utilizam TLS.
- O agendamento do relatório depende de a API estar disponível.
- Se o computador entrar em suspensão, os serviços de monitoramento ficam indisponíveis.
- O endereço IP local pode mudar se não houver reserva DHCP ou configuração estática.
- O sistema depende da disponibilidade da rede Wi-Fi e da alimentação da placa.

---

## Correspondência com os critérios do projeto

| Critério | Implementação |
|---|---|
| Firmware da placa | Testes TCP, DNS e HTTP, LEDs, buzzer, botão, Wi-Fi e reconexão |
| Servidor TCP concorrente e protocolo | Threads por cliente e protocolo JSON documentado |
| Banco de dados | Sondas, alvos, medições, incidentes, auditoria e duração |
| API REST | Status, incidentes, disponibilidade e auditoria |
| Bot do Telegram | Alertas, `/status`, `/historico` e autorização |
| Script de automação | Relatório das últimas 24 horas em CSV |
| Segurança e organização | Segredos fora do código, token por placa, hash, validações e documentação |

### Extras implementados

| Extra | Pontos previstos | Evidência |
|---|---:|---|
| Painel em tempo real por WebSocket | 0,50 | Snapshot periódico e atualização automática do navegador |
| Comandos remotos entregues à placa por TCP | 0,50 | `/alvo`, `/intervalo`, `/testar` e `/silenciar` com fila persistente |
| OLED com nome e latência selecionados pelo joystick | 0,25 | Validação física e testes automatizados |
| SOAP/XML equivalente a `/api/status` | 0,25 | `/soap/status`, SOAP 1.2 e comparação com REST |
| Descoberta de serviços | 0,25 | Varredura privada, consulta à API e sugestões sem cadastro automático |
| Gráfico de latência por alvo | 0,25 | Série das últimas 30 medições no painel |
| **Total considerado** | **2,00** | O regulamento limita o bônus total a 2,0 |

O extra de duas placas reais não foi escolhido. A concorrência obrigatória foi demonstrada, conforme permitido no enunciado, com uma BitDogLab física e o simulador.

---

## Declaração de uso de inteligência artificial

Durante o desenvolvimento deste projeto foi utilizado o **ChatGPT/Codex, da OpenAI**, como ferramenta de apoio.

A inteligência artificial auxiliou em atividades como:

- organização das etapas do projeto;
- explicação de conceitos de redes;
- sugestão de estruturas de código;
- revisão de código;
- diagnóstico de erros;
- elaboração de casos de teste;
- melhoria da documentação;
- preparação de comandos de validação;
- explicação das responsabilidades dos componentes.

O ChatGPT/Codex é um sistema baseado em um modelo de linguagem generativo. Suas principais características relevantes para este projeto são:

- processa linguagem natural e código-fonte;
- gera respostas com base em padrões aprendidos;
- produz sugestões probabilísticas;
- pode cometer erros ou apresentar informações imprecisas;
- não possui consciência;
- não realiza julgamento humano independente;
- não substitui a validação prática;
- depende das informações, arquivos e resultados apresentados durante a interação;
- exige revisão humana antes da aplicação das sugestões.
- consegue analisar arquivos e relacionar requisitos com código;
- auxilia na criação de testes e documentação;
- não possui acesso autônomo à placa ou à rede física;
- não substitui a execução dos testes nem a observação do hardware.

A ferramenta não é considerada autora independente do projeto.

A autora foi responsável por:

- decidir quais sugestões utilizar;
- adaptar o código ao projeto;
- configurar o ambiente;
- criar e proteger as credenciais;
- executar os comandos;
- testar o sistema;
- validar a placa física;
- verificar o banco de dados;
- interpretar os resultados;
- corrigir problemas;
- realizar os commits;
- assumir responsabilidade pelo funcionamento e pela apresentação final.

O uso da inteligência artificial ocorreu como apoio técnico e educacional, com revisão e validação humana das implementações.

---

## Estado atual

O NetSonda possui uma implementação funcional integrada com:

- BitDogLab física;
- servidor TCP concorrente;
- autenticação por sonda;
- protocolo JSON;
- banco SQLite;
- controle de incidentes;
- API REST;
- alertas pelo Telegram;
- bot interativo;
- auditoria;
- relatório de 24 horas;
- monitor de comunicação;
- painel em tempo real;
- servidor WebSocket;
- inicializador dos serviços;
- testes automatizados.
- comandos remotos para as sondas;
- OLED navegável por joystick;
- SOAP/XML;
- descoberta de serviços;
- gráfico de latência;
- demonstração simultânea da placa física e do simulador;
- 128 testes automatizados aprovados.

O sistema foi validado tanto por testes automatizados quanto por testes reais com a placa física.
