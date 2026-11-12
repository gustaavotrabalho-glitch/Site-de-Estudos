/* Simulado: uma questão por vez, com barra de progresso. Se a configuração
   pedir, mostra na hora se a resposta está certa e a explicação. */
(() => {
  "use strict";
  const prova = document.getElementById("prova");
  if (!prova) return;
  const $ = (seletor, base = document) => base.querySelector(seletor);
  const $$ = (seletor, base = document) => Array.from(base.querySelectorAll(seletor));

  const naHora = prova.dataset.naHora === "1";
  const questoes = $$(".questao", prova);
  const botao = $("#prova-avancar");
  const conta = $("#prova-conta");
  const barra = $(".prova-progresso .barra i");
  let atual = 0;
  let acertos = 0;

  const escolhida = (q) => $("input:checked", q);
  const respondida = (q) => q.classList.contains("respondida");
  const ultima = () => atual === questoes.length - 1;

  function rotuloDoBotao() {
    const q = questoes[atual];
    if (naHora && !respondida(q)) return "Responder";
    return ultima() ? "Ver resultado" : "Próxima";
  }
  function atualizar() {
    const q = questoes[atual];
    conta.textContent = `Questão ${atual + 1} de ${questoes.length}`;
    const feitas = naHora ? questoes.filter(respondida).length : atual + (escolhida(q) ? 1 : 0);
    barra.style.width = Math.round((100 * feitas) / questoes.length) + "%";
    botao.textContent = rotuloDoBotao();
    botao.disabled = !escolhida(q);
  }
  function mostrar(indice) {
    atual = indice;
    questoes.forEach((q, i) => q.classList.toggle("atual", i === indice));
    atualizar();
    const primeira = $("input", questoes[indice]);
    if (primeira && !respondida(questoes[indice])) primeira.focus({ preventScroll: true });
    prova.scrollIntoView({ block: "start", behavior: "auto" });
  }

  function corrigir(q) {
    const marcada = escolhida(q);
    const certa = String(q.dataset.correta);
    const acertou = marcada.value === certa;
    q.classList.add("respondida");
    $$(".opcao", q).forEach((opcao) => {
      const valor = $("input", opcao).value;
      if (valor === certa) opcao.classList.add("certa");
      else if (opcao.contains(marcada)) opcao.classList.add("errada");
    });
    const caixa = $(".explicacao", q);
    if (caixa) {
      caixa.hidden = false;
      caixa.classList.add(acertou ? "acertou" : "errou");
      $(".explicacao-titulo", caixa).textContent = acertou ? "Certo!" : "Não foi dessa vez.";
    }
    if (acertou) {
      acertos++;
      const r = $(".opcao.certa", q).getBoundingClientRect();
      if (window.festejar) window.festejar(22, { x: r.left + r.width / 2, y: r.top + r.height / 2 });
    }
  }

  function avancar() {
    const q = questoes[atual];
    if (!escolhida(q)) return;
    if (naHora && !respondida(q)) {
      corrigir(q);
      atualizar();
      botao.focus({ preventScroll: true });
      return;
    }
    if (ultima()) {
      botao.classList.add("carregando");
      botao.disabled = true;
      prova.submit();
    } else {
      mostrar(atual + 1);
    }
  }

  prova.addEventListener("change", (e) => {
    const q = e.target.closest(".questao");
    if (!q) return;
    $$(".opcao", q).forEach((opcao) => opcao.classList.toggle("marcada", $("input", opcao).checked));
    atualizar();
  });
  botao.addEventListener("click", avancar);

  // teclado: A a F (ou 1 a 6) escolhem; Enter confirma ou avança
  document.addEventListener("keydown", (e) => {
    if (e.ctrlKey || e.metaKey || e.altKey || document.querySelector("dialog[open]")) return;
    const q = questoes[atual];
    if (e.key === "Enter") {
      if (e.target.matches && e.target.matches("a, button:not(#prova-avancar)")) return;
      e.preventDefault();
      avancar();
      return;
    }
    if (respondida(q)) return;
    const letra = e.key.toLowerCase();
    const indice = "abcdef".includes(letra) && letra.length === 1 ? "abcdef".indexOf(letra) : Number(letra) - 1;
    const opcoes = $$(".opcao input", q);
    if (Number.isInteger(indice) && indice >= 0 && indice < opcoes.length) {
      opcoes[indice].checked = true;
      opcoes[indice].dispatchEvent(new Event("change", { bubbles: true }));
      opcoes[indice].focus({ preventScroll: true });
    }
  });

  // sair no meio perde as respostas: avisa antes
  let enviando = false;
  prova.addEventListener("submit", () => { enviando = true; });
  const enviarOriginal = prova.submit.bind(prova);
  prova.submit = () => { enviando = true; enviarOriginal(); };
  addEventListener("beforeunload", (e) => {
    if (!enviando && questoes.some((q) => escolhida(q))) { e.preventDefault(); e.returnValue = ""; }
  });

  mostrar(0);
})();
