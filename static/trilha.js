/* Trilha de recompensas: abre o mapa no nível atual e mostra o detalhe de cada nível. */
(() => {
  "use strict";
  const caixa = document.getElementById("trilha-rolagem");
  if (!caixa) return;
  const $ = (seletor, base = document) => base.querySelector(seletor);
  const atual = $(".no-atual", caixa);

  // rola só o mapa (não a página) até o nível em que a pessoa está
  function centralizar(suave) {
    if (!atual) return;
    const alvo = atual.getBoundingClientRect();
    const quadro = caixa.getBoundingClientRect();
    const topo = caixa.scrollTop + alvo.top - quadro.top - (caixa.clientHeight - alvo.height) / 2;
    caixa.scrollTo({ top: Math.max(0, topo), behavior: suave ? "smooth" : "auto" });
  }
  centralizar(false);
  // as fontes mudam a altura do desenho quando terminam de carregar
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(() => centralizar(false));
  $("#onde-estou").addEventListener("click", () => centralizar(true));

  // toque num nível: mostra o que ele libera
  const janela = $("#no-detalhe");
  function abrir(no) {
    const d = no.dataset;
    $("#no-titulo").textContent = "Nível " + d.nivel;
    $("#no-estado").textContent =
      d.estado === "feito" ? "Concluído" + (d.data ? " em " + d.data : "") + "."
      : d.estado === "atual" ? `Você está aqui. Faltam ${d.faltam} pontos para concluir.`
      : `Faltam ${d.faltam} pontos para concluir este nível.`;
    $("#no-premio").textContent = d.premio
      ? (d.estado === "feito" ? "Liberou: " : "Libera: ") + d.premio + "."
      : "Este nível não libera prêmio.";
    if (janela.showModal) janela.showModal();
  }
  caixa.addEventListener("click", (e) => { const no = e.target.closest(".no"); if (no) abrir(no); });
  caixa.addEventListener("keydown", (e) => {
    if (e.key !== "Enter" && e.key !== " ") return;
    const no = e.target.closest(".no");
    if (no) { e.preventDefault(); abrir(no); }
  });
})();
