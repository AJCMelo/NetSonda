"use strict";

const INTERVALO_RECONEXAO_MS = 3000;
const PORTA_WEBSOCKET = 8765;

let websocket = null;
let temporizadorReconexao = null;
let historicosLatenciaAtuais = [];

const elementos = {
    estadoConexao: document.getElementById(
        "estado-conexao"
    ),
    conexaoTitulo: document.getElementById(
        "conexao-titulo"
    ),
    conexaoDetalhe: document.getElementById(
        "conexao-detalhe"
    ),
    mensagemErro: document.getElementById(
        "mensagem-erro"
    ),
    ultimaAtualizacao: document.getElementById(
        "ultima-atualizacao"
    ),

    resumoTotalSondas: document.getElementById(
        "resumo-total-sondas"
    ),
    resumoOnline: document.getElementById(
        "resumo-online"
    ),
    resumoOffline: document.getElementById(
        "resumo-offline"
    ),
    resumoSemComunicacao: document.getElementById(
        "resumo-sem-comunicacao"
    ),
    resumoDesconhecido: document.getElementById(
        "resumo-desconhecido"
    ),
    resumoIncidentes: document.getElementById(
        "resumo-incidentes"
    ),

    quantidadeSondas: document.getElementById(
        "quantidade-sondas"
    ),
    quantidadeAlvos: document.getElementById(
        "quantidade-alvos"
    ),
    quantidadeIncidentes: document.getElementById(
        "quantidade-incidentes"
    ),
    quantidadeIncidentesSondas: document.getElementById(
        "quantidade-incidentes-sondas"
    ),

    listaSondas: document.getElementById(
        "lista-sondas"
    ),
    tabelaAlvos: document.getElementById(
        "tabela-alvos"
    ),
    tabelaIncidentes: document.getElementById(
        "tabela-incidentes"
    ),
    tabelaIncidentesSondas: document.getElementById(
        "tabela-incidentes-sondas"
    ),
    seletorAlvoGrafico: document.getElementById(
        "seletor-alvo-grafico"
    ),
    resumoGrafico: document.getElementById(
        "resumo-grafico"
    ),
    graficoLatencia: document.getElementById(
        "grafico-latencia"
    )
};

function escaparHtml(valor) {
    if (
        valor === null
        || valor === undefined
    ) {
        return "—";
    }

    return String(valor)
        .replaceAll("&", "&amp;")
        .replaceAll("<", "&lt;")
        .replaceAll(">", "&gt;")
        .replaceAll('"', "&quot;")
        .replaceAll("'", "&#039;");
}

function pluralizar(
    quantidade,
    singular,
    plural
) {
    return quantidade === 1
        ? `${quantidade} ${singular}`
        : `${quantidade} ${plural}`;
}

function normalizarDataIso(valor) {
    if (!valor) {
        return null;
    }

    let texto = String(valor);

    const possuiFuso = (
        texto.endsWith("Z")
        || /[+-]\d{2}:\d{2}$/.test(texto)
    );

    if (
        !possuiFuso
        && texto.includes(" ")
    ) {
        texto = texto.replace(" ", "T") + "Z";
    }

    return texto;
}

function formatarDataHora(valor) {
    const valorNormalizado = normalizarDataIso(
        valor
    );

    if (!valorNormalizado) {
        return "—";
    }

    const data = new Date(
        valorNormalizado
    );

    if (Number.isNaN(data.getTime())) {
        return String(valor);
    }

    return new Intl.DateTimeFormat(
        "pt-BR",
        {
            day: "2-digit",
            month: "2-digit",
            year: "numeric",
            hour: "2-digit",
            minute: "2-digit",
            second: "2-digit"
        }
    ).format(data);
}

function formatarLatencia(valor) {
    if (
        valor === null
        || valor === undefined
    ) {
        return "—";
    }

    const numero = Number(valor);

    if (Number.isNaN(numero)) {
        return "—";
    }

    return `${numero.toLocaleString(
        "pt-BR",
        {
            minimumFractionDigits: 0,
            maximumFractionDigits: 2
        }
    )} ms`;
}

function formatarDuracao(segundos) {
    if (
        segundos === null
        || segundos === undefined
    ) {
        return "Em andamento";
    }

    let restante = Math.max(
        0,
        Math.round(Number(segundos))
    );

    if (Number.isNaN(restante)) {
        return "—";
    }

    const dias = Math.floor(
        restante / 86400
    );

    restante %= 86400;

    const horas = Math.floor(
        restante / 3600
    );

    restante %= 3600;

    const minutos = Math.floor(
        restante / 60
    );

    const segundosFinais = restante % 60;

    const partes = [];

    if (dias > 0) {
        partes.push(`${dias} d`);
    }

    if (horas > 0) {
        partes.push(`${horas} h`);
    }

    if (minutos > 0) {
        partes.push(`${minutos} min`);
    }

    if (
        segundosFinais > 0
        || partes.length === 0
    ) {
        partes.push(`${segundosFinais} s`);
    }

    return partes.join(" ");
}

function rotuloEstado(estado) {
    const rotulos = {
        online: "Online",
        offline: "Offline",
        sem_comunicacao: "Sem comunicação",
        desconhecido: "Desconhecido",
        aberto: "Aberto",
        encerrado: "Encerrado"
    };

    return rotulos[estado] || estado || "Desconhecido";
}

function criarEtiquetaEstado(
    estado,
    textoPersonalizado = null
) {
    const estadoSeguro = [
        "online",
        "offline",
        "sem_comunicacao",
        "desconhecido",
        "aberto",
        "encerrado"
    ].includes(estado)
        ? estado
        : "desconhecido";

    const texto = (
        textoPersonalizado
        || rotuloEstado(estadoSeguro)
    );

    return `
        <span class="estado estado-${estadoSeguro}">
            ${escaparHtml(texto)}
        </span>
    `;
}

function montarEndereco(alvo) {
    const host = alvo.host || "—";

    if (
        alvo.porta !== null
        && alvo.porta !== undefined
    ) {
        return `${host}:${alvo.porta}`;
    }

    return host;
}

function atualizarEstadoConexao(
    estado,
    titulo,
    detalhe
) {
    elementos.estadoConexao.classList.remove(
        "conexao-aguardando",
        "conexao-online",
        "conexao-offline"
    );

    elementos.estadoConexao.classList.add(
        `conexao-${estado}`
    );

    elementos.conexaoTitulo.textContent = titulo;
    elementos.conexaoDetalhe.textContent = detalhe;
}

function exibirErro(mensagem) {
    elementos.mensagemErro.textContent = mensagem;

    elementos.mensagemErro.classList.remove(
        "mensagem-oculta"
    );
}

function ocultarErro() {
    elementos.mensagemErro.classList.add(
        "mensagem-oculta"
    );

    elementos.mensagemErro.textContent = "";
}

function atualizarResumo(resumo) {
    elementos.resumoTotalSondas.textContent = (
        resumo.total_sondas ?? 0
    );

    elementos.resumoOnline.textContent = (
        resumo.online ?? 0
    );

    elementos.resumoOffline.textContent = (
        resumo.offline ?? 0
    );

    elementos.resumoSemComunicacao.textContent = (
        resumo.sem_comunicacao ?? 0
    );

    elementos.resumoDesconhecido.textContent = (
        resumo.desconhecido ?? 0
    );

    elementos.resumoIncidentes.textContent = (
        resumo.incidentes_abertos ?? 0
    );
}

function renderizarSondas(sondas) {
    elementos.quantidadeSondas.textContent = pluralizar(
        sondas.length,
        "sonda",
        "sondas"
    );

    if (sondas.length === 0) {
        elementos.listaSondas.innerHTML = `
            <div class="estado-vazio">
                Nenhuma sonda ativa foi encontrada.
            </div>
        `;
        return;
    }

    elementos.listaSondas.innerHTML = sondas
        .map((sonda) => {
            const semComunicacao = (
                sonda.estado_comunicacao
                === "sem_comunicacao"
            );

            const classeSonda = semComunicacao
                ? "sonda sonda-sem-comunicacao"
                : "sonda";

            return `
                <article class="${classeSonda}">
                    <div class="sonda-cabecalho">
                        <h3>
                            ${escaparHtml(sonda.sonda)}
                        </h3>

                        ${criarEtiquetaEstado(
                sonda.estado_comunicacao
            )}
                    </div>

                    <p class="sonda-medicao">
                        Última medição:
                        <strong>
                            ${escaparHtml(
                formatarDataHora(
                    sonda.ultima_medicao
                )
            )}
                        </strong>
                    </p>

                    <div class="sonda-contadores">
                        <div class="sonda-contador">
                            <strong>
                                ${escaparHtml(
                sonda.alvos_online ?? 0
            )}
                            </strong>
                            <span>Online</span>
                        </div>

                        <div class="sonda-contador">
                            <strong>
                                ${escaparHtml(
                sonda.alvos_offline ?? 0
            )}
                            </strong>
                            <span>Offline</span>
                        </div>

                        <div class="sonda-contador">
                            <strong>
                                ${escaparHtml(
                sonda
                    .alvos_sem_comunicacao
                ?? 0
            )}
                            </strong>
                            <span>Sem comunicação</span>
                        </div>

                        <div class="sonda-contador">
                            <strong>
                                ${escaparHtml(
                sonda
                    .alvos_desconhecidos
                ?? 0
            )}
                            </strong>
                            <span>Desconhecidos</span>
                        </div>
                    </div>
                </article>
            `;
        })
        .join("");
}

function renderizarAlvos(alvos) {
    elementos.quantidadeAlvos.textContent = pluralizar(
        alvos.length,
        "alvo",
        "alvos"
    );

    if (alvos.length === 0) {
        elementos.tabelaAlvos.innerHTML = `
            <tr>
                <td
                    colspan="8"
                    class="estado-vazio-tabela"
                >
                    Nenhum alvo ativo foi encontrado.
                </td>
            </tr>
        `;
        return;
    }

    elementos.tabelaAlvos.innerHTML = alvos
        .map((alvo) => `
            <tr>
                <td>
                    ${criarEtiquetaEstado(
            alvo.estado
        )}
                </td>

                <td>
                    <strong>
                        ${escaparHtml(alvo.sonda)}
                    </strong>
                </td>

                <td>
                    ${escaparHtml(alvo.alvo)}
                </td>

                <td>
                    ${escaparHtml(
            String(alvo.tipo || "—")
                .toUpperCase()
        )}
                </td>

                <td>
                    ${escaparHtml(
            montarEndereco(alvo)
        )}
                </td>

                <td>
                    ${escaparHtml(
            formatarLatencia(
                alvo.latencia_ms
            )
        )}
                </td>

                <td>
                    ${escaparHtml(
            formatarDataHora(
                alvo.instante
            )
        )}
                </td>

                <td class="texto-detalhe">
                    ${escaparHtml(alvo.detalhe)}
                </td>
            </tr>
        `)
        .join("");
}

function formatarHoraCurta(valor) {
    const valorNormalizado = normalizarDataIso(valor);

    if (!valorNormalizado) {
        return "—";
    }

    const data = new Date(valorNormalizado);

    if (Number.isNaN(data.getTime())) {
        return "—";
    }

    return new Intl.DateTimeFormat(
        "pt-BR",
        {
            hour: "2-digit",
            minute: "2-digit",
            second: "2-digit"
        }
    ).format(data);
}

function desenharGraficoLatencia(alvoId) {
    const historico = historicosLatenciaAtuais.find(
        (item) => String(item.alvo_id) === String(alvoId)
    );

    if (!historico || historico.pontos.length === 0) {
        elementos.resumoGrafico.textContent = (
            "O alvo selecionado ainda não possui medições com latência."
        );
        elementos.graficoLatencia.innerHTML = `
            <div class="estado-vazio">
                Não há pontos disponíveis para o gráfico.
            </div>
        `;
        return;
    }

    const pontos = historico.pontos;
    const larg = 1000;
    const alt = 330;
    const margem = { topo: 25, direita: 30, base: 55, esquerda: 75 };
    const larguraUtil = larg - margem.esquerda - margem.direita;
    const alturaUtil = alt - margem.topo - margem.base;
    const maiorLatencia = Math.max(
        1,
        ...pontos.map((ponto) => Number(ponto.latencia_ms) || 0)
    );
    const teto = maiorLatencia * 1.1;

    const coordenadas = pontos.map((ponto, indice) => {
        const x = pontos.length === 1
            ? margem.esquerda + larguraUtil / 2
            : margem.esquerda
            + (indice / (pontos.length - 1)) * larguraUtil;
        const y = margem.topo
            + alturaUtil
            - ((Number(ponto.latencia_ms) || 0) / teto) * alturaUtil;

        return { ...ponto, x, y };
    });

    const linhasGrade = [0, 0.25, 0.5, 0.75, 1]
        .map((proporcao) => {
            const y = margem.topo + alturaUtil * proporcao;
            const valor = teto * (1 - proporcao);
            return `
                <line class="grafico-grade"
                    x1="${margem.esquerda}" y1="${y}"
                    x2="${larg - margem.direita}" y2="${y}">
                </line>
                <text class="grafico-eixo-texto"
                    x="${margem.esquerda - 12}" y="${y + 4}"
                    text-anchor="end">
                    ${Math.round(valor)} ms
                </text>
            `;
        })
        .join("");

    const linha = coordenadas
        .map((ponto) => `${ponto.x},${ponto.y}`)
        .join(" ");

    const circulos = coordenadas
        .map((ponto) => `
            <circle
                class="${ponto.sucesso
                ? "grafico-ponto-ok"
                : "grafico-ponto-falha"}"
                cx="${ponto.x}"
                cy="${ponto.y}"
                r="5"
            >
                <title>${escaparHtml(
                    formatarDataHora(ponto.instante)
                )} — ${escaparHtml(
                    formatarLatencia(ponto.latencia_ms)
                )} — ${ponto.sucesso ? "OK" : "Falha"}</title>
            </circle>
        `)
        .join("");

    const falhas = pontos.filter((ponto) => !ponto.sucesso).length;
    elementos.resumoGrafico.textContent = (
        `${historico.sonda} — ${historico.alvo}: `
        + `${pontos.length} medições, ${falhas} falha(s), `
        + `máxima de ${formatarLatencia(maiorLatencia)}.`
    );

    elementos.graficoLatencia.innerHTML = `
        <svg viewBox="0 0 ${larg} ${alt}"
            aria-labelledby="titulo-svg-latencia">
            <title id="titulo-svg-latencia">
                Histórico de latência de ${escaparHtml(historico.alvo)}
            </title>
            ${linhasGrade}
            <polyline class="grafico-linha" points="${linha}"></polyline>
            ${circulos}
            <text class="grafico-eixo-texto"
                x="${margem.esquerda}" y="${alt - 18}"
                text-anchor="start">
                ${escaparHtml(formatarHoraCurta(pontos[0].instante))}
            </text>
            <text class="grafico-eixo-texto"
                x="${larg - margem.direita}" y="${alt - 18}"
                text-anchor="end">
                ${escaparHtml(
        formatarHoraCurta(pontos[pontos.length - 1].instante)
    )}
            </text>
        </svg>
    `;
}

function renderizarHistoricoLatencias(historicos) {
    const selecaoAnterior = elementos.seletorAlvoGrafico.value;
    historicosLatenciaAtuais = historicos;

    elementos.seletorAlvoGrafico.innerHTML = historicos.length === 0
        ? '<option value="">Sem alvos disponíveis</option>'
        : historicos
            .map((historico) => `
                <option value="${historico.alvo_id}">
                    ${escaparHtml(historico.sonda)} —
                    ${escaparHtml(historico.alvo)}
                </option>
            `)
            .join("");

    const selecaoAindaExiste = historicos.some(
        (historico) => String(historico.alvo_id) === selecaoAnterior
    );

    if (selecaoAindaExiste) {
        elementos.seletorAlvoGrafico.value = selecaoAnterior;
    }

    desenharGraficoLatencia(
        elementos.seletorAlvoGrafico.value
    );
}

function renderizarIncidentes(incidentes) {
    elementos.quantidadeIncidentes.textContent = pluralizar(
        incidentes.length,
        "incidente",
        "incidentes"
    );

    if (incidentes.length === 0) {
        elementos.tabelaIncidentes.innerHTML = `
            <tr>
                <td
                    colspan="7"
                    class="estado-vazio-tabela"
                >
                    Nenhum incidente de alvo foi registrado.
                </td>
            </tr>
        `;
        return;
    }

    elementos.tabelaIncidentes.innerHTML = incidentes
        .map((incidente) => {
            const estado = incidente.aberto
                ? "aberto"
                : "encerrado";

            return `
                <tr>
                    <td>
                        ${criarEtiquetaEstado(estado)}
                    </td>

                    <td>
                        ${escaparHtml(incidente.sonda)}
                    </td>

                    <td>
                        <strong>
                            ${escaparHtml(incidente.alvo)}
                        </strong>
                    </td>

                    <td>
                        ${escaparHtml(
                formatarDataHora(
                    incidente.inicio
                )
            )}
                    </td>

                    <td>
                        ${escaparHtml(
                formatarDataHora(
                    incidente.fim
                )
            )}
                    </td>

                    <td>
                        ${escaparHtml(
                formatarDuracao(
                    incidente
                        .duracao_segundos
                )
            )}
                    </td>

                    <td class="texto-detalhe">
                        ${escaparHtml(
                incidente.motivo
            )}
                    </td>
                </tr>
            `;
        })
        .join("");
}

function renderizarIncidentesSondas(incidentes) {
    elementos.quantidadeIncidentesSondas.textContent = (
        pluralizar(
            incidentes.length,
            "incidente",
            "incidentes"
        )
    );

    if (incidentes.length === 0) {
        elementos.tabelaIncidentesSondas.innerHTML = `
            <tr>
                <td
                    colspan="7"
                    class="estado-vazio-tabela"
                >
                    Nenhuma perda de comunicação foi registrada.
                </td>
            </tr>
        `;
        return;
    }

    elementos.tabelaIncidentesSondas.innerHTML = incidentes
        .map((incidente) => {
            const estado = incidente.aberto
                ? "aberto"
                : "encerrado";

            return `
                <tr>
                    <td>
                        ${criarEtiquetaEstado(estado)}
                    </td>

                    <td>
                        <strong>
                            ${escaparHtml(incidente.sonda)}
                        </strong>

                        <br>

                        <span class="texto-secundario">
                            ${escaparHtml(
                incidente.descricao
            )}
                        </span>
                    </td>

                    <td>
                        ${escaparHtml(
                formatarDataHora(
                    incidente.ultima_medicao
                )
            )}
                    </td>

                    <td>
                        ${escaparHtml(
                formatarDataHora(
                    incidente.inicio
                )
            )}
                    </td>

                    <td>
                        ${escaparHtml(
                formatarDataHora(
                    incidente.fim
                )
            )}
                    </td>

                    <td>
                        ${escaparHtml(
                formatarDuracao(
                    incidente
                        .duracao_segundos
                )
            )}
                    </td>

                    <td class="texto-detalhe">
                        ${escaparHtml(
                incidente.motivo
            )}
                    </td>
                </tr>
            `;
        })
        .join("");
}

function processarSnapshot(snapshot) {
    if (
        !snapshot
        || snapshot.tipo_mensagem !== "snapshot"
    ) {
        throw new Error(
            "O servidor enviou uma mensagem desconhecida."
        );
    }

    const resumo = snapshot.resumo || {};
    const sondas = snapshot.sondas || [];
    const alvos = snapshot.alvos || [];
    const incidentes = snapshot.incidentes || [];
    const incidentesSondas = (
        snapshot.incidentes_sondas || []
    );
    const historicoLatencias = (
        snapshot.historico_latencias || []
    );

    atualizarResumo(resumo);
    renderizarSondas(sondas);
    renderizarAlvos(alvos);
    renderizarIncidentes(incidentes);
    renderizarIncidentesSondas(
        incidentesSondas
    );
    renderizarHistoricoLatencias(
        historicoLatencias
    );

    elementos.ultimaAtualizacao.textContent = (
        formatarDataHora(
            snapshot.gerado_em
        )
    );

    ocultarErro();
}

function obterEnderecoWebSocket() {
    const protocolo = (
        window.location.protocol === "https:"
            ? "wss"
            : "ws"
    );

    const host = (
        window.location.hostname
        || "127.0.0.1"
    );

    return `${protocolo}://${host}:${PORTA_WEBSOCKET}`;
}

function agendarReconexao() {
    if (temporizadorReconexao !== null) {
        return;
    }

    temporizadorReconexao = window.setTimeout(
        () => {
            temporizadorReconexao = null;
            conectarWebSocket();
        },
        INTERVALO_RECONEXAO_MS
    );
}

function conectarWebSocket() {
    const endereco = obterEnderecoWebSocket();

    atualizarEstadoConexao(
        "aguardando",
        "Conectando",
        endereco
    );

    websocket = new WebSocket(
        endereco
    );

    websocket.addEventListener(
        "open",
        () => {
            atualizarEstadoConexao(
                "online",
                "WebSocket conectado",
                "Atualizações em tempo real ativas"
            );

            ocultarErro();
        }
    );

    websocket.addEventListener(
        "message",
        (evento) => {
            try {
                const snapshot = JSON.parse(
                    evento.data
                );

                processarSnapshot(
                    snapshot
                );
            } catch (erro) {
                console.error(
                    "Erro ao processar snapshot:",
                    erro
                );

                exibirErro(
                    "Foi recebida uma atualização inválida "
                    + "do servidor WebSocket."
                );
            }
        }
    );

    websocket.addEventListener(
        "close",
        () => {
            atualizarEstadoConexao(
                "offline",
                "WebSocket desconectado",
                "Nova tentativa em 3 segundos"
            );

            exibirErro(
                "O painel perdeu a conexão em tempo real. "
                + "A reconexão será tentada automaticamente."
            );

            agendarReconexao();
        }
    );

    websocket.addEventListener(
        "error",
        (erro) => {
            console.error(
                "Erro na conexão WebSocket:",
                erro
            );

            atualizarEstadoConexao(
                "offline",
                "Falha de conexão",
                endereco
            );
        }
    );
}

window.addEventListener(
    "DOMContentLoaded",
    () => {
        elementos.seletorAlvoGrafico.addEventListener(
            "change",
            () => desenharGraficoLatencia(
                elementos.seletorAlvoGrafico.value
            )
        );

        conectarWebSocket();
    }
);