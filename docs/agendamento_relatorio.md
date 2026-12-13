# Agendamento do relatório de disponibilidade

O NetSonda possui o script `scripts/relatorio_24h.py`, responsável por
consultar a API REST e gerar um relatório CSV com a disponibilidade dos
alvos nas últimas 24 horas.

## Responsabilidades

- O servidor TCP recebe as medições enviadas pelas sondas.
- A API REST consulta o banco SQLite e calcula a disponibilidade.
- O script `scripts/relatorio_24h.py` consulta a API REST.
- O cron ou o Agendador de Tarefas inicia o script no horário programado.
- A pasta `relatorios` recebe os arquivos CSV gerados.

O script não acessa diretamente a BitDogLab, o simulador ou o banco
SQLite. Todos os dados são obtidos pela rota:

```text
GET /api/disponibilidade?dias=1