/* Comportamentos comuns a todas as páginas: tema, avisos, comemorações,
   confirmações, estado "carregando", busca, dicas e pequenos controles. */
(() => {
  "use strict";
  const raiz = document.documentElement;
  const menosMovimento = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const $ = (seletor, base = document) => base.querySelector(seletor);
  const $$ = (seletor, base = document) => Array.from(base.querySelectorAll(seletor));
  const semAcento = (texto) => texto.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
  const icone = (nome, tam = 22) =>
    `<svg class="ic" width="${tam}" height="${tam}" viewBox="0 0 24 24" aria-hidden="true"><use href="#i-${nome}"/></svg>`;

  /* ---------------------------------------------------------------- tema */
  const escuroNoAparelho = matchMedia("(prefers-color-scheme: dark)");
  const temaEscolhido = () => raiz.getAttribute("data-tema") || "auto";
  const estaEscuro = () => temaEscolhido() === "escuro" || (temaEscolhido() === "auto" && escuroNoAparelho.matches);

  function refletirTema() {
    const meta = $('meta[name="theme-color"]');
    if (meta) meta.content = getComputedStyle(raiz).getPropertyValue("--fundo").trim() || "#f3ead9";
    $$("button[data-tema]").forEach((b) => {
      const ligado = b.dataset.tema === temaEscolhido();
      b.classList.toggle("ligado", ligado);
      b.setAttribute("aria-pressed", ligado);
    });
  }
  function aplicarTema(tema) {
    try {
      if (tema === "auto") localStorage.removeItem("tema"); else localStorage.setItem("tema", tema);
    } catch (_) { /* navegação privada: vale só para esta página */ }
    if (tema === "auto") raiz.removeAttribute("data-tema"); else raiz.setAttribute("data-tema", tema);
    refletirTema();
  }
  $$("[data-tema-alterna]").forEach((b) => b.addEventListener("click", () => aplicarTema(estaEscuro() ? "claro" : "escuro")));
  $$("button[data-tema]").forEach((b) => b.addEventListener("click", () => aplicarTema(b.dataset.tema)));
  escuroNoAparelho.addEventListener("change", refletirTema);
  refletirTema();

  /* ---------------------------------------------------------------- avisos */
  const caixaAvisos = $("#avisos");
  function fecharAviso(aviso) {
    if (aviso.classList.contains("saindo")) return;
    aviso.classList.add("saindo");
    setTimeout(() => aviso.remove(), menosMovimento ? 0 : 260);
  }
  function prepararAviso(aviso) {
    const fecha = $(".aviso-fecha", aviso);
    if (fecha) fecha.addEventListener("click", () => fecharAviso(aviso));
    // erro fica até a pessoa fechar; o resto some sozinho
    if (!aviso.classList.contains("aviso-erro")) setTimeout(() => fecharAviso(aviso), 5500);
  }
  window.avisar = (texto, tipo = "info") => {
    if (!caixaAvisos) return;
    const aviso = document.createElement("div");
    aviso.className = `aviso aviso-${tipo}`;
    const nomes = { erro: "alerta", ok: "check-circulo", conquista: "trofeu" };
    aviso.innerHTML = `${icone(nomes[tipo] || "info")}<span></span>` +
      `<button type="button" class="aviso-fecha" aria-label="Fechar aviso">${icone("x", 16)}</button>`;
    $("span", aviso).textContent = texto;
    caixaAvisos.appendChild(aviso);
    prepararAviso(aviso);
  };
  $$(".aviso").forEach(prepararAviso);

  /* ---------------------------------------------------------------- confete */
  function confete(quantidade = 60, origem) {
    if (menosMovimento) return;
    const tela = document.createElement("canvas");
    tela.id = "confete";
    document.body.appendChild(tela);
    const ctx = tela.getContext("2d");
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const largura = (tela.width = innerWidth * dpr);
    const altura = (tela.height = innerHeight * dpr);
    const cores = ["#d9774f", "#2f6f73", "#f2b94b", "#fffaf1", "#9c4a2c"];
    const x0 = (origem ? origem.x : innerWidth / 2) * dpr;
    const y0 = (origem ? origem.y : innerHeight * 0.34) * dpr;
    const pecas = Array.from({ length: quantidade }, () => {
      const angulo = Math.random() * Math.PI * 2;
      const forca = (4 + Math.random() * 9) * dpr;
      return {
        x: x0, y: y0, vx: Math.cos(angulo) * forca, vy: Math.sin(angulo) * forca - 6 * dpr,
        giro: Math.random() * 6.28, vGiro: (Math.random() - 0.5) * 0.4,
        tam: (6 + Math.random() * 7) * dpr, cor: cores[Math.floor(Math.random() * cores.length)],
        redondo: Math.random() < 0.3,
      };
    });
    const total = 115;
    let quadro = 0;
    (function passo() {
      ctx.clearRect(0, 0, largura, altura);
      for (const p of pecas) {
        p.vy += 0.32 * dpr; p.vx *= 0.985; p.x += p.vx; p.y += p.vy; p.giro += p.vGiro;
        ctx.save();
        ctx.translate(p.x, p.y);
        ctx.rotate(p.giro);
        ctx.globalAlpha = Math.max(0, 1 - quadro / total);
        ctx.fillStyle = p.cor;
        ctx.strokeStyle = "#3b2f2a";
        ctx.lineWidth = 1.2 * dpr;
        ctx.beginPath();
        if (p.redondo) ctx.arc(0, 0, p.tam / 2, 0, 6.28);
        else ctx.rect(-p.tam / 2, -p.tam / 3, p.tam, p.tam * 0.66);
        ctx.fill();
        ctx.stroke();
        ctx.restore();
      }
      if (++quadro < total) requestAnimationFrame(passo); else tela.remove();
    })();
  }
  window.festejar = confete;

  // o servidor marca os avisos de comemoração com data-tipo
  const tipos = $$(".aviso").map((a) => a.dataset.tipo);
  const dialogoFesta = $("#festa");
  if (tipos.includes("festa-total") || tipos.includes("festa-dia")) {
    if (dialogoFesta && dialogoFesta.showModal) {
      if (tipos.includes("festa-total")) {
        $("#festa-titulo").textContent = "Curso concluído!";
        $("#festa-texto").textContent = "Você assistiu a todos os vídeos. Parabéns pela constância.";
      }
      dialogoFesta.showModal();
    }
    confete(140);
    setTimeout(() => confete(90, { x: innerWidth * 0.2, y: innerHeight * 0.5 }), 350);
    setTimeout(() => confete(90, { x: innerWidth * 0.8, y: innerHeight * 0.5 }), 600);
  } else if (tipos.includes("nivel")) {
    confete(120);  // nível da trilha concluído
  } else if (tipos.includes("nivel")) {
    confete(120);  // nível da trilha concluído
  } else if (tipos.includes("festa") || tipos.includes("conquista")) {
    confete(tipos.includes("conquista") ? 80 : 45);
  }
  if ($("[data-festejar]")) setTimeout(() => confete(110), 500);

  /* ---------------------------------------------------------------- números que contam */
  if (!menosMovimento) {
    $$("[data-conta]").forEach((el) => {
      const alvo = Number(el.dataset.conta);
      if (!Number.isFinite(alvo) || alvo < 2) return;
      const inicio = performance.now();
      const duracao = 750;
      (function passo(agora) {
        const t = Math.min(1, (agora - inicio) / duracao);
        el.textContent = Math.round(alvo * (1 - Math.pow(1 - t, 3)));
        if (t < 1) requestAnimationFrame(passo);
      })(inicio);
    });
  }

  /* ---------------------------------------------------------------- janelas (dialog) */
  document.addEventListener("click", (e) => {
    const abre = e.target.closest("[data-abre]");
    if (abre) {
      const janela = document.getElementById(abre.dataset.abre);
      if (janela && janela.showModal && !janela.open) janela.showModal();
      return;
    }
    const fecha = e.target.closest("[data-fecha]");
    if (fecha) { const janela = fecha.closest("dialog"); if (janela) janela.close(); return; }
    // toque fora da janela (no fundo escurecido) fecha
    if (e.target instanceof HTMLDialogElement && e.target.open) {
      const r = e.target.getBoundingClientRect();
      const fora = e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
      if (fora) e.target.close();
    }
  });

  /* ---------------------------------------------------------------- formulários */
  const janelaConfirma = $("#confirma");
  let formAguardando = null;
  function mostrarCobertura(texto) {
    const cobertura = document.createElement("div");
    cobertura.className = "cobertura";
    cobertura.setAttribute("role", "alert");
    const modelo = $("#modelo-carregando");
    cobertura.innerHTML = (modelo ? modelo.innerHTML : "") +
      '<p></p><span class="pontos" aria-hidden="true"><i></i><i></i><i></i></span>';
    $("p", cobertura).textContent = texto;
    document.body.appendChild(cobertura);
  }
  document.addEventListener("submit", (e) => {
    const form = e.target;
    if (!(form instanceof HTMLFormElement)) return;
    if (form.dataset.confirma && form.dataset.confirmado !== "1" && janelaConfirma && janelaConfirma.showModal) {
      e.preventDefault();
      formAguardando = { form, botao: e.submitter };
      $("#confirma-texto").textContent = form.dataset.confirma;
      $("#confirma-sim").textContent = form.dataset.confirmaBotao || "Confirmar";
      janelaConfirma.showModal();
      return;
    }
    if (form.dataset.enviando === "1") { e.preventDefault(); return; }  // segundo clique
    if (form.dataset.carregando) {
      form.dataset.enviando = "1";
      const botao = e.submitter || $("button:not([type='button'])", form);
      if (botao) {
        // não desabilita: o navegador deixaria de enviar o valor do botão
        botao.classList.add("carregando");
        botao.setAttribute("aria-busy", "true");
        botao.dataset.rotulo = botao.textContent.trim();
        const textos = Array.from(botao.childNodes).filter((n) => n.nodeType === 3 && n.textContent.trim());
        textos.forEach((n, i) => { n.textContent = i === 0 ? form.dataset.carregando : ""; });
      }
      if (form.dataset.carregandoTela) mostrarCobertura(form.dataset.carregando);
    }
  });
  if (janelaConfirma) {
    $("#confirma-sim").addEventListener("click", () => {
      janelaConfirma.close();
      if (!formAguardando) return;
      const { form, botao } = formAguardando;
      formAguardando = null;
      form.dataset.confirmado = "1";
      if (form.requestSubmit) form.requestSubmit(botao || undefined); else form.submit();
    });
  }
  // ao voltar pelo botão do navegador, a página pode reaparecer no estado "carregando"
  addEventListener("pageshow", (e) => {
    if (!e.persisted) return;
    $$(".cobertura").forEach((c) => c.remove());
    $$("form[data-enviando]").forEach((f) => { delete f.dataset.enviando; delete f.dataset.confirmado; });
    $$(".botao.carregando").forEach((b) => {
      b.classList.remove("carregando");
      b.removeAttribute("aria-busy");
      const textos = Array.from(b.childNodes).filter((n) => n.nodeType === 3);
      if (textos.length && b.dataset.rotulo) textos[textos.length - 1].textContent = b.dataset.rotulo;
    });
  });

  /* ---------------------------------------------------------------- busca e filtros */
  // <input data-filtra=".linha" data-abre-pai="details.curso" data-vazio="#id">
  $$("input[data-filtra]").forEach((campo) => {
    const itens = $$(campo.dataset.filtra);
    const vazio = campo.dataset.vazio ? $(campo.dataset.vazio) : null;
    const pais = campo.dataset.abrePai ? $$(campo.dataset.abrePai) : [];
    const abertosAntes = new Map(pais.map((p) => [p, p.open]));
    campo.filtrar = () => {
      const termo = semAcento(campo.value.trim());
      const extra = campo.filtroExtra;
      let visiveis = 0;
      itens.forEach((el) => {
        const texto = el.dataset.busca || semAcento(el.textContent);
        const mostra = (!termo || texto.includes(termo)) && (!extra || extra(el));
        el.hidden = !mostra;
        if (mostra) visiveis++;
      });
      pais.forEach((p) => {
        const tem = itens.some((el) => !el.hidden && p.contains(el));
        p.hidden = Boolean(termo) && !tem;
        p.open = termo ? tem : abertosAntes.get(p);
      });
      if (vazio) vazio.hidden = visiveis > 0;
    };
    campo.addEventListener("input", campo.filtrar);
  });
  // Caderno: botões "Tudo / Com dúvida / Com código"
  const filtrosNota = $$("[data-filtro-nota]");
  filtrosNota.forEach((botao) => botao.addEventListener("click", () => {
    filtrosNota.forEach((b) => { b.classList.toggle("ligado", b === botao); b.setAttribute("aria-pressed", b === botao); });
    const campo = $("#busca-caderno");
    const classe = botao.dataset.filtroNota;
    campo.filtroExtra = classe ? (el) => el.classList.contains("com-" + classe) : null;
    campo.filtrar();
  }));

  /* ---------------------------------------------------------------- Cronograma: faixa dos dias */
  $$("[data-abre-dia]").forEach((link) => link.addEventListener("click", () => {
    const dia = document.getElementById(link.dataset.abreDia);
    if (dia) dia.open = true;
  }));

  /* ---------------------------------------------------------------- Histórico: gráfico de vídeos ou horas */
  const grafico = $("#grafico");
  function desenharGrafico(modo) {
    $$(".col", grafico).forEach((col) => {
      const altura = Number(col.dataset[modo === "seg" ? "altSeg" : "altN"]);
      const valor = Number(col.dataset[modo]);
      $("i", col).style.height = altura + "%";
      col.classList.toggle("zero", !valor);
      $(".col-valor", col).textContent = modo === "seg" ? col.dataset.rotSeg : (valor || "");
    });
  }
  if (grafico) {
    desenharGrafico("n");
    $$("[data-grafico]").forEach((botao) => botao.addEventListener("click", () => {
      $$("[data-grafico]").forEach((b) => { b.classList.toggle("ligado", b === botao); b.setAttribute("aria-pressed", b === botao); });
      desenharGrafico(botao.dataset.grafico);
    }));
  }

  // no celular o calendário de constância rola de lado: começa mostrando as semanas mais recentes
  const mapaRola = $(".mapa-rola");
  if (mapaRola) mapaRola.scrollLeft = mapaRola.scrollWidth;

  /* ---------------------------------------------------------------- dica flutuante (data-dica) */
  let dica = null;
  function mostrarDica(alvo) {
    esconderDica();
    dica = document.createElement("div");
    dica.className = "dica-flutuante";
    dica.textContent = alvo.dataset.dica;
    document.body.appendChild(dica);
    const r = alvo.getBoundingClientRect();
    const metade = dica.offsetWidth / 2;
    const x = Math.min(Math.max(r.left + r.width / 2, metade + 6), innerWidth - metade - 6);
    dica.style.left = x + "px";
    dica.style.top = Math.max(r.top, dica.offsetHeight + 12) + "px";
  }
  function esconderDica() { if (dica) { dica.remove(); dica = null; } }
  document.addEventListener("pointerover", (e) => { const a = e.target.closest && e.target.closest("[data-dica]"); if (a) mostrarDica(a); });
  document.addEventListener("pointerout", (e) => { if (e.target.closest && e.target.closest("[data-dica]")) esconderDica(); });
  document.addEventListener("focusin", (e) => { if (e.target.matches && e.target.matches("[data-dica]")) mostrarDica(e.target); });
  document.addEventListener("focusout", esconderDica);
  addEventListener("scroll", esconderDica, { passive: true, capture: true });

  /* ---------------------------------------------------------------- mostrar a senha */
  $$("[data-mostra-senha]").forEach((botao) => botao.addEventListener("click", () => {
    const campo = document.getElementById(botao.dataset.mostraSenha);
    const mostrar = campo.type === "password";
    campo.type = mostrar ? "text" : "password";
    botao.setAttribute("aria-pressed", mostrar);
    botao.setAttribute("aria-label", mostrar ? "Esconder a senha" : "Mostrar a senha");
    campo.focus();
  }));
})();
