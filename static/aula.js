/* Página da aula: player com retomada, tempo assistido, anotações e código
   com salvamento automático, minutos marcados, dúvida, atalhos e Python no navegador. */
(() => {
  "use strict";
  const raiz = document.getElementById("aula");
  if (!raiz) return;
  const $ = (seletor, base = document) => base.querySelector(seletor);
  const id = Number(raiz.dataset.id);
  const inicio = Number(raiz.dataset.inicio) || 0;
  const urlSalvar = raiz.dataset.urlSalvar;
  const video = $("#video");
  const avisar = window.avisar || (() => {});

  /* ---------------------------------------------------------------- player do YouTube */
  let player = null, pronto = false, tocou = false, relogio = null, ultimoTique = 0, acumulado = 0;

  // posição atual do vídeo; só vale depois que ele tocou nesta visita
  const posicaoAtual = () => {
    try { return pronto && tocou ? Math.floor(player.getCurrentTime()) : null; } catch (_) { return null; }
  };

  function enviarTempo(forcar) {
    const pos = posicaoAtual();
    const seg = Math.floor(acumulado);
    if (seg < 1 && !(forcar && pos !== null)) return;
    acumulado -= seg;
    fetch(raiz.dataset.urlAssistido, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ item_id: id, seg, pos }), keepalive: true,
    }).catch(() => {});
  }

  function aoMudarEstado(e) {
    const E = window.YT.PlayerState;
    if (e.data === E.PLAYING) {
      tocou = true;
      const chip = $("#chip-retoma");
      if (chip) chip.hidden = true;
      if (!relogio) {
        ultimoTique = performance.now();
        // mede pelo relógio, e não por contagem: em aba de fundo o navegador atrasa os tiques
        relogio = setInterval(() => {
          const agora = performance.now();
          acumulado += Math.min((agora - ultimoTique) / 1000, 90);
          ultimoTique = agora;
          if (acumulado >= 15) enviarTempo();
        }, 1000);
      }
    } else {
      if (relogio) {
        acumulado += Math.min((performance.now() - ultimoTique) / 1000, 90);
        clearInterval(relogio);
        relogio = null;
      }
      if (e.data === E.PAUSED || e.data === E.ENDED) enviarTempo(true);
      if (e.data === E.ENDED) {
        const botao = $("#btn-concluir");
        if (botao) { botao.classList.add("pulsa"); botao.focus({ preventScroll: true }); }
      }
    }
  }

  window.onYouTubeIframeAPIReady = () => {
    const variaveis = { rel: 0, playsinline: 1, origin: location.origin };
    if (inicio > 0) variaveis.start = inicio;
    player = new window.YT.Player("player", {
      videoId: raiz.dataset.video, playerVars: variaveis,
      events: {
        // a capa sai um instante depois, quando o player já desenhou a própria imagem
        onReady: () => { pronto = true; setTimeout(() => video.classList.add("pronto"), 700); },
        onStateChange: aoMudarEstado,
        onError: () => video.classList.add("pronto"),
      },
    });
  };
  const api = document.createElement("script");
  api.src = "https://www.youtube.com/iframe_api";
  api.onerror = () => avisar("Não consegui carregar o player do YouTube. Confira a internet.", "erro");
  document.head.appendChild(api);

  addEventListener("pagehide", () => enviarTempo(true));
  document.addEventListener("visibilitychange", () => { if (document.hidden) enviarTempo(true); });

  function irPara(segundos) {
    if (!pronto) { avisar("O vídeo ainda está carregando.", "info"); return; }
    player.seekTo(segundos, true);
    player.playVideo();
    video.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }
  function avancar(segundos) {
    if (!pronto) return;
    player.seekTo(Math.max(0, player.getCurrentTime() + segundos), true);
  }
  function tocarOuPausar() {
    if (!pronto) return;
    if (player.getPlayerState() === window.YT.PlayerState.PLAYING) player.pauseVideo(); else player.playVideo();
  }

  /* ---------------------------------------------------------------- salvamento automático */
  function criarSalvador(campo, chave, indicador) {
    let espera = null, salvo = campo.value, parado = false;
    async function salvar(saindo) {
      clearTimeout(espera);
      espera = null;
      const valor = campo.value;
      if (valor === salvo || parado) return true;
      indicador.textContent = "Salvando…";
      indicador.classList.remove("falhou");
      try {
        const resposta = await fetch(urlSalvar, {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ [chave]: valor }),
          keepalive: Boolean(saindo) && valor.length < 30000,  // o navegador limita o tamanho nesse modo
        });
        if (resposta.status === 401) {
          parado = true;
          indicador.textContent = "Sessão encerrada: abra o site de novo para salvar.";
          indicador.classList.add("falhou");
          return false;
        }
        if (!resposta.ok) throw new Error(String(resposta.status));
        salvo = valor;
        indicador.textContent = "Salvo às " + new Date().toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" });
        return true;
      } catch (_) {
        indicador.textContent = "Não salvou. Tentando de novo…";
        indicador.classList.add("falhou");
        espera = setTimeout(salvar, 5000);
        return false;
      }
    }
    campo.addEventListener("input", () => {
      indicador.classList.remove("falhou");
      indicador.textContent = "Digitando…";
      clearTimeout(espera);
      espera = setTimeout(salvar, 900);
    });
    campo.addEventListener("blur", () => salvar());
    addEventListener("pagehide", () => salvar(true));
    return { salvar };
  }

  const notas = $("#notas");
  const codigo = $("#codigo");
  criarSalvador(notas, "notas", $("#salvo-notas"));
  const salvadorCodigo = criarSalvador(codigo, "codigo", $("#salvo-codigo"));

  /* ---------------------------------------------------------------- painel lateral */
  const separadores = Array.from(document.querySelectorAll(".separadores [role='tab']"));
  function mostrarPainel(nome) {
    separadores.forEach((botao) => {
      const ativo = botao.id === "sep-" + nome;
      botao.setAttribute("aria-selected", ativo);
      document.getElementById(botao.getAttribute("aria-controls")).hidden = !ativo;
    });
    try { sessionStorage.setItem("painel-aula", nome); } catch (_) { /* sem armazenamento */ }
    if (nome === "fila") {
      const atual = $(".fila .atual");
      if (atual) atual.scrollIntoView({ block: "nearest" });
    }
  }
  separadores.forEach((botao) => botao.addEventListener("click", () => mostrarPainel(botao.id.replace("sep-", ""))));
  try { if (sessionStorage.getItem("painel-aula") === "fila") mostrarPainel("fila"); } catch (_) { /* sem armazenamento */ }

  /* ---------------------------------------------------------------- minutos marcados */
  const caixaMomentos = $("#momentos");
  const relogioTexto = (s) => {
    const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), seg = s % 60;
    return (h ? h + ":" + String(m).padStart(2, "0") : m) + ":" + String(seg).padStart(2, "0");
  };
  function desenharMomentos() {
    const vistos = new Set();
    caixaMomentos.textContent = "";
    for (const m of notas.value.matchAll(/\[(\d{1,2}):(\d{2})(?::(\d{2}))?\]/g)) {
      const seg = m[3] ? +m[1] * 3600 + +m[2] * 60 + +m[3] : +m[1] * 60 + +m[2];
      if (vistos.has(seg)) continue;
      vistos.add(seg);
      const botao = document.createElement("button");
      botao.type = "button";
      botao.textContent = m[0].slice(1, -1);
      botao.title = "Ir para este ponto do vídeo";
      botao.addEventListener("click", () => irPara(seg));
      caixaMomentos.appendChild(botao);
    }
  }
  function marcarMomento() {
    let pos = 0;
    try { if (pronto) pos = Math.floor(player.getCurrentTime()) || 0; } catch (_) { pos = 0; }
    const ini = notas.selectionStart, fim = notas.selectionEnd;
    const antes = notas.value.slice(0, ini);
    const quebra = antes && !antes.endsWith("\n") ? "\n" : "";  // a marca começa numa linha nova
    notas.setRangeText(`${quebra}[${relogioTexto(pos)}] `, ini, fim, "end");
    notas.dispatchEvent(new Event("input", { bubbles: true }));
    mostrarPainel("notas");
    notas.focus();
  }
  notas.addEventListener("input", desenharMomentos);
  $("#btn-momento").addEventListener("click", marcarMomento);
  desenharMomentos();

  /* ---------------------------------------------------------------- dúvida */
  const btnDuvida = $("#btn-duvida");
  btnDuvida.addEventListener("click", async () => {
    const marcar = btnDuvida.getAttribute("aria-pressed") !== "true";
    try {
      const resposta = await fetch(urlSalvar, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ duvida: marcar }),
      });
      if (!resposta.ok) throw new Error(String(resposta.status));
      btnDuvida.setAttribute("aria-pressed", marcar);
      btnDuvida.classList.toggle("ligado", marcar);
      $("span", btnDuvida).textContent = marcar ? "Com dúvida" : "Tenho dúvida";
      avisar(marcar ? "Marcada com dúvida. Ela aparece na tela Hoje e no Caderno." : "Marca de dúvida removida.", "ok");
    } catch (_) {
      avisar("Não consegui salvar a marca de dúvida.", "erro");
    }
  });

  /* ---------------------------------------------------------------- editor de código */
  let soltarTab = false;  // depois de Esc, o Tab volta a mudar o foco (para quem navega pelo teclado)
  codigo.addEventListener("focus", () => { soltarTab = false; });
  codigo.addEventListener("keydown", (e) => {
    if (e.key === "Escape") { soltarTab = true; return; }
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    const ini = codigo.selectionStart, fim = codigo.selectionEnd;
    if (e.key === "Tab" && !soltarTab) {
      e.preventDefault();
      if (e.shiftKey) {
        const comeco = codigo.value.lastIndexOf("\n", ini - 1) + 1;
        const recuo = /^ {1,4}/.exec(codigo.value.slice(comeco));
        if (recuo) {
          codigo.setRangeText("", comeco, comeco + recuo[0].length, "start");
          codigo.setSelectionRange(Math.max(comeco, ini - recuo[0].length), Math.max(comeco, fim - recuo[0].length));
        }
      } else {
        codigo.setRangeText("    ", ini, fim, "end");
      }
      codigo.dispatchEvent(new Event("input", { bubbles: true }));
    } else if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      const linha = codigo.value.slice(0, ini).split("\n").pop();
      let recuo = /^[ \t]*/.exec(linha)[0];
      if (/:\s*(#.*)?$/.test(linha)) recuo += "    ";  // depois de "if x:" a próxima linha já vem recuada
      codigo.setRangeText("\n" + recuo, ini, fim, "end");
      codigo.dispatchEvent(new Event("input", { bubbles: true }));
    }
  });

  /* ---------------------------------------------------------------- Python no navegador (Pyodide) */
  const saida = $("#console");
  const btnExecutar = $("#btn-executar");
  const btnLimpar = $("#btn-limpar");
  let python = null, estilo = {};

  // cores do terminal (aula 11 do curso): \033[1;31;43m e companhia
  const CORES = ["#8a7a6f", "#ff7b6b", "#7fd49a", "#f2c94c", "#7fb0ff", "#d7a1ff", "#63d6dd", "#f3ead9"];
  function aplicarCodigos(codigos) {
    for (const c of (codigos || "0").split(";").map(Number)) {
      if (c === 0) estilo = {};
      else if (c === 1) estilo.negrito = true;
      else if (c === 3) estilo.italico = true;
      else if (c === 4) estilo.sublinhado = true;
      else if (c === 7) estilo.inverso = true;
      else if (c >= 30 && c <= 37) estilo.cor = CORES[c - 30];
      else if (c >= 90 && c <= 97) estilo.cor = CORES[c - 90];
      else if (c >= 40 && c <= 47) estilo.fundo = CORES[c - 40];
      else if (c === 39) delete estilo.cor;
      else if (c === 49) delete estilo.fundo;
    }
  }
  function escrever(texto, tipo) {
    const partes = String(texto).split(/\x1b\[([0-9;]*)m/);
    partes.forEach((parte, i) => {
      if (i % 2) { aplicarCodigos(parte); return; }
      if (!parte) return;
      const trecho = document.createElement("span");
      if (tipo && tipo !== "saida") trecho.className = tipo;
      let cor = estilo.cor, fundo = estilo.fundo;
      if (estilo.inverso) [cor, fundo] = [fundo || "#2b211d", cor || "#f3ead9"];
      if (cor) trecho.style.color = cor;
      if (fundo) { trecho.style.background = fundo; if (!cor) trecho.style.color = "#2b211d"; }
      if (estilo.negrito) trecho.style.fontWeight = "700";
      if (estilo.italico) trecho.style.fontStyle = "italic";
      if (estilo.sublinhado) trecho.style.textDecoration = "underline";
      trecho.textContent = parte;
      saida.appendChild(trecho);
    });
  }
  // o nome não pode começar com dois sublinhados: dentro de uma classe o Python o renomearia
  globalThis.saidaDoPython = escrever;

  const PREPARO = `
import sys, builtins, js

class _Saida:
    def __init__(self, tipo):
        self.tipo = tipo
    def write(self, texto):
        js.saidaDoPython(str(texto), self.tipo)
        return len(texto)
    def flush(self):
        pass
    def isatty(self):
        return True

sys.stdout = _Saida("saida")
sys.stderr = _Saida("erro")

def _entrada(mensagem=""):
    resposta = js.prompt(str(mensagem))
    if resposta is None:
        raise KeyboardInterrupt
    print(str(mensagem) + str(resposta))
    return str(resposta)

builtins.input = _entrada

def _executar(codigo):
    """Roda o programa da pessoa num espaço limpo e mostra o erro só com as linhas dela."""
    import linecache, traceback
    nome = "<programa>"
    linecache.cache[nome] = (len(codigo), None, codigo.splitlines(True), nome)
    espaco = {"__name__": "__main__"}
    try:
        exec(compile(codigo, nome, "exec"), espaco)
    except KeyboardInterrupt:
        sys.stderr.write("Programa interrompido.\\n")
    except SystemExit:
        pass
    except BaseException:
        tipo, valor, rastro = sys.exc_info()
        # tb_next pula o quadro desta função; erro de sintaxe não tem quadro do programa
        sys.stderr.write("".join(traceback.format_exception(tipo, valor, rastro.tb_next)))
`;

  function carregarPython() {
    if (!python) {
      python = new Promise((resolver, rejeitar) => {
        const base = raiz.dataset.pyodide;
        const s = document.createElement("script");
        s.src = base + "pyodide.js";
        s.onerror = () => rejeitar(new Error("Não consegui baixar o Python. Confira a internet e tente de novo."));
        s.onload = () => {
          globalThis.loadPyodide({ indexURL: base })
            .then((py) => { py.runPython(PREPARO); resolver(py); })
            .catch(rejeitar);
        };
        document.head.appendChild(s);
      });
      python.catch(() => { python = null; });  // deixa tentar de novo
    }
    return python;
  }

  async function executar() {
    if (btnExecutar.classList.contains("carregando")) return;
    btnExecutar.classList.add("carregando");
    saida.hidden = false;
    btnLimpar.hidden = false;
    saida.textContent = "";
    estilo = {};
    try {
      // salva antes: se o programa entrar em laço infinito, a aba trava e o código não se perde
      await salvadorCodigo.salvar();
      if (!python) escrever("Preparando o Python (só na primeira vez)…\n", "sistema");
      const py = await carregarPython();
      saida.textContent = "";
      // deixa o navegador desenhar a tela antes de o programa ocupar o processador
      await new Promise((r) => setTimeout(r, 30));
      // os erros do programa são tratados no Python (função _executar) e saem no console da página
      const rodar = py.globals.get("_executar");
      try {
        rodar(codigo.value);
      } finally {
        rodar.destroy();
      }
      if (!saida.textContent) escrever("(o programa terminou sem mostrar nada)\n", "sistema");
    } catch (erro) {
      // só chega aqui o que não é erro do programa: falha ao baixar ou ao iniciar o Python
      escrever(String((erro && erro.message) || erro) + "\n", "erro");
    } finally {
      estilo = {};
      btnExecutar.classList.remove("carregando");
      saida.scrollTop = saida.scrollHeight;
    }
  }
  btnExecutar.addEventListener("click", executar);
  btnLimpar.addEventListener("click", () => { saida.textContent = ""; saida.hidden = true; btnLimpar.hidden = true; });

  /* ---------------------------------------------------------------- atalhos de teclado */
  document.addEventListener("keydown", (e) => {
    if (e.altKey && e.code === "KeyM" && !e.ctrlKey && !e.metaKey) { e.preventDefault(); marcarMomento(); return; }
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    const alvo = e.target;
    if (document.querySelector("dialog[open]")) return;
    if (alvo.matches && alvo.matches("input, textarea, select, [contenteditable]")) return;
    const emBotao = alvo.matches && alvo.matches("button, a, summary");
    const clicar = (seletor) => { const el = $(seletor); if (el) el.click(); };
    switch (e.key.toLowerCase()) {
      case " ": if (emBotao) return; e.preventDefault(); tocarOuPausar(); break;
      case "k": tocarOuPausar(); break;
      case "j": avancar(-10); break;
      case "l": avancar(10); break;
      case "c": clicar("#btn-concluir"); break;
      case "n": clicar("#btn-proxima"); break;
      case "p": clicar("#btn-anterior"); break;
      case "a": e.preventDefault(); mostrarPainel("notas"); notas.focus(); break;
      case "d": btnDuvida.click(); break;
      case "?": { const janela = $("#atalhos"); if (janela && janela.showModal) janela.showModal(); break; }
      default: break;
    }
  });
})();
