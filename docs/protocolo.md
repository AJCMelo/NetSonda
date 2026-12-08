# Protocolo TCP do NetSonda

## 1. Objetivo

O protocolo define a comunicação entre as sondas de monitoramento e o servidor central do NetSonda.

Podem atuar como sondas:

- a placa BitDogLab executando MicroPython;
- o simulador `bitdoglab_sim.py`;
- uma segunda placa utilizada na demonstração.

A placa conversa somente com o servidor TCP. O bot, o painel web e os scripts de automação não acessam a placa diretamente: esses componentes utilizarão a API REST do NetSonda.

## 2. Transporte

A comunicação utiliza:

- protocolo TCP;
- mensagens no formato JSON;
- codificação UTF-8;
- uma mensagem JSON por linha;
- caractere de nova linha `\n` como delimitador.

Exemplo transmitido:

```text
{"tipo_mensagem":"autenticacao","sonda":"LAB1","token":"token-ficticio"}\n
```

O caractere `\n` marca o final de uma mensagem.

Isso é necessário porque o TCP transmite um fluxo contínuo de bytes. Uma chamada a `recv()` não corresponde obrigatoriamente a uma mensagem completa: uma mensagem pode chegar dividida em várias partes ou várias mensagens podem chegar juntas.

O servidor aceita linhas terminadas por:

- `\n`;
- `\r\n`.

Cada linha pode possuir no máximo 16 KiB.

## 3. Ordem da comunicação

Após abrir a conexão TCP, a sonda deve seguir esta ordem:

1. enviar a mensagem de autenticação;
2. aguardar a confirmação do servidor;
3. cadastrar ou atualizar seus alvos;
4. guardar os identificadores dos alvos retornados;
5. enviar as medições;
6. continuar usando a conexão enquanto ela estiver ativa;
7. reconectar e autenticar novamente se a conexão cair.

A primeira mensagem de cada conexão deve ser obrigatoriamente a autenticação.

## 4. Autenticação da sonda

### 4.1 Mensagem enviada

```json
{
    "tipo_mensagem": "autenticacao",
    "sonda": "LAB1",
    "token": "token-ficticio-da-sonda"
}
```

Campos:

| Campo | Tipo | Obrigatório | Descrição |
|---|---|---:|---|
| `tipo_mensagem` | texto | sim | Deve ser `autenticacao` |
| `sonda` | texto | sim | Identificador único da placa ou simulador |
| `token` | texto | sim | Token privado e exclusivo da sonda |

O token mostrado no exemplo é fictício. Tokens verdadeiros não podem ser enviados ao GitHub, inseridos na documentação ou exibidos em capturas de tela.

### 4.2 Resposta de sucesso

```json
{
    "ok": true,
    "tipo_mensagem": "autenticacao",
    "sonda_id": 1
}
```

### 4.3 Resposta de falha

```json
{
    "ok": false,
    "codigo": 401,
    "erro": "Sonda ou token inválido."
}
```

Após falha de autenticação, o servidor encerra a conexão.

## 5. Cadastro ou atualização de alvo

Depois da autenticação, a sonda informa os serviços que monitora.

### 5.1 Alvo TCP

```json
{
    "tipo_mensagem": "alvo",
    "nome": "Servidor TCP",
    "tipo": "tcp",
    "host": "192.168.1.10",
    "porta": 5555
}
```

### 5.2 Alvo DNS

```json
{
    "tipo_mensagem": "alvo",
    "nome": "DNS do campus",
    "tipo": "dns",
    "host": "www.ifrn.edu.br"
}
```

### 5.3 Alvo HTTP

```json
{
    "tipo_mensagem": "alvo",
    "nome": "Página institucional",
    "tipo": "http",
    "host": "www.ifrn.edu.br",
    "porta": 80,
    "caminho_http": "/"
}
```

Campos:

| Campo | Tipo | Obrigatório | Descrição |
|---|---|---:|---|
| `tipo_mensagem` | texto | sim | Deve ser `alvo` |
| `nome` | texto | sim | Nome do serviço na sonda |
| `tipo` | texto | sim | `tcp`, `dns` ou `http` |
| `host` | texto | sim | IP ou nome do host |
| `porta` | inteiro | para TCP | Porta entre 1 e 65535 |
| `caminho_http` | texto | para HTTP | Caminho solicitado; padrão `/` |

Se a mesma sonda enviar novamente um alvo com o mesmo nome, o servidor atualiza o registro existente em vez de criar uma duplicidade.

### 5.4 Resposta de sucesso

```json
{
    "ok": true,
    "tipo_mensagem": "alvo",
    "alvo_id": 3,
    "nome": "Servidor TCP"
}
```

A sonda guarda o valor de `alvo_id` para identificar as medições posteriores.

## 6. Envio de medição

### 6.1 Medição com sucesso

```json
{
    "tipo_mensagem": "medicao",
    "alvo_id": 3,
    "sucesso": true,
    "latencia_ms": 12.7,
    "codigo_resposta": 200,
    "detalhe": "Serviço disponível",
    "instante": "2026-12-07T15:30:00+00:00"
}
```

### 6.2 Medição com falha

```json
{
    "tipo_mensagem": "medicao",
    "alvo_id": 3,
    "sucesso": false,
    "latencia_ms": null,
    "codigo_resposta": null,
    "detalhe": "Conexão recusada",
    "instante": "2026-12-07T15:30:30+00:00"
}
```

Campos:

| Campo | Tipo | Obrigatório | Descrição |
|---|---|---:|---|
| `tipo_mensagem` | texto | sim | Deve ser `medicao` |
| `alvo_id` | inteiro | sim | ID retornado no cadastro do alvo |
| `sucesso` | booleano | sim | `true` para sucesso e `false` para falha |
| `latencia_ms` | número ou nulo | não | Latência em milissegundos |
| `codigo_resposta` | inteiro ou nulo | não | Código HTTP, quando aplicável |
| `detalhe` | texto ou nulo | não | Informação complementar |
| `instante` | texto ou nulo | não | Data e hora ISO 8601; o servidor usa o horário atual quando omitido |

A sonda não envia `sonda_id` na medição. O servidor utiliza a identidade associada à conexão autenticada, impedindo que uma placa envie medições em nome de outra.

### 6.3 Resposta sem mudança de estado

```json
{
    "ok": true,
    "tipo_mensagem": "medicao",
    "medicao_id": 25,
    "evento": null
}
```

### 6.4 Resposta quando ocorre uma queda

```json
{
    "ok": true,
    "tipo_mensagem": "medicao",
    "medicao_id": 26,
    "incidente_id": 4,
    "evento": "queda"
}
```

### 6.5 Resposta quando o serviço retorna

```json
{
    "ok": true,
    "tipo_mensagem": "medicao",
    "medicao_id": 27,
    "incidente_id": 4,
    "evento": "retorno"
}
```

## 7. Respostas de erro

Formato geral:

```json
{
    "ok": false,
    "codigo": 400,
    "erro": "Descrição do problema."
}
```

Códigos utilizados:

| Código | Significado no protocolo |
|---:|---|
| `400` | JSON inválido, campo ausente ou valor inválido |
| `401` | Sonda não autenticada ou token incorreto |
| `404` | Sonda ou alvo não encontrado |
| `409` | Conflito com o estado atual dos dados |
| `413` | Linha maior que o limite permitido |
| `500` | Erro interno do servidor |

Esses números seguem convenções conhecidas do HTTP para facilitar a compreensão, mas as respostas deste protocolo são mensagens JSON transmitidas por uma conexão TCP. Portanto, elas não são respostas HTTP.

## 8. Exemplo completo da sessão

Sonda envia:

```json
{"tipo_mensagem":"autenticacao","sonda":"LAB1","token":"token-ficticio"}
```

Servidor responde:

```json
{"ok":true,"tipo_mensagem":"autenticacao","sonda_id":1}
```

Sonda envia:

```json
{"tipo_mensagem":"alvo","nome":"Servidor TCP","tipo":"tcp","host":"192.168.1.10","porta":5555}
```

Servidor responde:

```json
{"ok":true,"tipo_mensagem":"alvo","alvo_id":3,"nome":"Servidor TCP"}
```

Sonda envia:

```json
{"tipo_mensagem":"medicao","alvo_id":3,"sucesso":true,"latencia_ms":12.7,"detalhe":"Serviço disponível"}
```

Servidor responde:

```json
{"ok":true,"tipo_mensagem":"medicao","medicao_id":25,"incidente_id":null,"evento":null}
```

## 9. Reconexão

Se a conexão cair, a sonda deve:

1. fechar o socket antigo;
2. aguardar alguns segundos;
3. criar uma nova conexão TCP;
4. enviar novamente a autenticação;
5. cadastrar novamente os alvos para obter seus IDs;
6. continuar enviando as medições.

O servidor não depende de IP público na placa. A própria BitDogLab inicia a conexão de saída com o servidor, o que permite seu funcionamento atrás de NAT.