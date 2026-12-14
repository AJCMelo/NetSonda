"""Teste dos estados físicos apresentados pela BitDogLab.

Este arquivo simula resultados sem precisar derrubar serviços reais.

Ele verifica:

- quatro alvos funcionando;
- transição de OK para falha;
- matriz verde e vermelha;
- LED RGB geral;
- buzzer;
- botão A para silenciar;
- retorno dos alvos.

Este arquivo não participa da execução normal do NetSonda.
"""

from hardware import HardwareNetSonda


def criar_resultado(
    nome,
    sucesso,
):
    """Cria um resultado mínimo para o teste físico."""

    if sucesso:
        detalhe = "Serviço funcionando."
    else:
        detalhe = "Falha simulada."

    return {
        "nome": nome,
        "tipo": "tcp",
        "host": "127.0.0.1",
        "porta": 1234,
        "caminho": None,
        "sucesso": sucesso,
        "latencia_ms": 10,
        "detalhe": detalhe,
        "codigo_resposta": None,
    }


def executar():
    """Executa a sequência completa de estados."""

    hardware = HardwareNetSonda(
        quantidade_alvos=4
    )

    try:
        print("=" * 60)
        print("Teste de apresentação dos estados")
        print("=" * 60)

        hardware.mostrar_inicializacao()
        hardware.aguardar(2)

        print()
        print("Etapa 1: quatro alvos funcionando.")
        print("Esperado: quatro LEDs verdes e RGB verde.")

        resultados_ok = [
            criar_resultado(
                "Alvo 1",
                True,
            ),
            criar_resultado(
                "Alvo 2",
                True,
            ),
            criar_resultado(
                "Alvo 3",
                True,
            ),
            criar_resultado(
                "Alvo 4",
                True,
            ),
        ]

        resumo = hardware.atualizar_resultados(
            resultados_ok
        )

        print("Resumo:", resumo)
        hardware.aguardar(3)

        print()
        print("Etapa 2: alvo 2 passa de OK para falha.")
        print(
            "Esperado: segundo LED vermelho, "
            "RGB vermelho e buzzer."
        )

        resultados_falha = [
            criar_resultado(
                "Alvo 1",
                True,
            ),
            criar_resultado(
                "Alvo 2",
                False,
            ),
            criar_resultado(
                "Alvo 3",
                True,
            ),
            criar_resultado(
                "Alvo 4",
                True,
            ),
        ]

        resumo = hardware.atualizar_resultados(
            resultados_falha
        )

        print("Resumo:", resumo)

        print()
        print(
            "Pressione o botão A dentro de 15 segundos "
            "para silenciar o alarme."
        )

        hardware.aguardar(15)

        print()
        print("Etapa 3: a falha continua.")
        print(
            "Esperado: segundo LED continua vermelho, "
            "mas o buzzer permanece silencioso."
        )

        resumo = hardware.atualizar_resultados(
            resultados_falha
        )

        print("Resumo:", resumo)
        hardware.aguardar(3)

        print()
        print("Etapa 4: o alvo retorna ao normal.")
        print(
            "Esperado: quatro LEDs verdes, "
            "RGB verde e sem buzzer."
        )

        resumo = hardware.atualizar_resultados(
            resultados_ok
        )

        print("Resumo:", resumo)
        hardware.aguardar(3)

        print()
        print("TESTE DE HARDWARE CONCLUÍDO.")

    except Exception as erro:
        print()
        print("ERRO DURANTE O TESTE:", erro)

    finally:
        hardware.encerrar()
        print("Saídas físicas desligadas.")


if __name__ == "__main__":
    executar()