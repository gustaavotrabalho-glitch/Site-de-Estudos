/* Configuração: controles deslizantes, prévia de quando o curso termina
   e ativação dos lembretes neste aparelho. */
(() => {
  "use strict";
  const form = document.getElementById("form-config");
  if (!form) return;
  const $ = (seletor, base = document) => base.querySelector(seletor);
  const $$ = (seletor, base = document) => Array.from(base.querySelectorAll(seletor));
  const avisar = window.avisar || (() => {});
  const virgula = (n) => String(n).replace(".", ",");

  /* ---------------------------------------------------------------- deslizante e número andam juntos */
  $$("input[type='range'][data-par]", form).forEach((faixa) => {
    const numero = document.getElementById(faixa.dataset.par);
    faixa.addEventListener("input", () => { numero.value = faixa.value; previsao(); });
    numero.addEventListener("input", () => { if (numero.value) faixa.value = numero.value; previsao(); });
  });

  /* ---------------------------------------------------------------- prévia */
  const fim = $("#previa-fim");
  const textoMeta = $("#previa-meta");
  const usarHoras = $("#usar-horas");
  const meta = $("#meta_data");
  let espera = null, pedido = 0;

  function previsao() {
    clearTimeout(espera);
    espera = setTimeout(async () => {
      const dados = new URLSearchParams();
      dados.set("horas_dia", $("#horas_dia").value);
      dados.set("fator", $("#fator").value);
      $$("input[name='dias']:checked", form).forEach((d) => dados.append("dias", d.value));
      if ($("input[name='fator_auto']", form).checked) dados.set("fator_auto", "1");
      if (meta.value) dados.set("meta_data", meta.value);
      const meu = ++pedido;
      try {
        const resposta = await fetch(form.dataset.previsao + "?" + dados);
        if (!resposta.ok || meu !== pedido) return;
        mostrar(await resposta.json());
      } catch (_) { /* sem rede: mantém a última prévia */ }
    }, 250);
  }

  function plural(n, um, varios) { return n === 1 ? um : varios; }
  function mostrar(r) {
    usarHoras.hidden = true;
    if (!r.fim) {
      fim.textContent = "Não há vídeos pendentes.";
      textoMeta.textContent = "";
      return;
    }
    fim.innerHTML = "Com isso você termina em <b></b>, em " + r.dias_estudo + " " + plural(r.dias_estudo, "dia", "dias") + " de estudo.";
    $("b", fim).textContent = r.fim_texto;
    if (!r.meta) { textoMeta.textContent = ""; return; }
    const d = r.meta.dias;
    if (d > 0) {
      textoMeta.textContent = `São ${d} ${plural(d, "dia", "dias")} depois da meta.` +
        (r.meta.horas ? ` Para chegar a tempo: ${r.meta.horas_texto} h por dia.` : " Nem com 16 h por dia dá para chegar nessa data.");
      if (r.meta.horas) {
        usarHoras.hidden = false;
        usarHoras.textContent = `Usar ${r.meta.horas_texto} h por dia`;
        usarHoras.dataset.horas = r.meta.horas;
      }
    } else if (d < 0) {
      textoMeta.textContent = `São ${-d} ${plural(-d, "dia", "dias")} antes da meta.`;
    } else {
      textoMeta.textContent = "Exatamente no dia da meta.";
    }
  }
  usarHoras.addEventListener("click", () => {
    const horas = usarHoras.dataset.horas;
    $("#horas_dia").value = horas;
    const faixa = $("input[data-par='horas_dia']", form);
    faixa.value = horas;
    previsao();
    avisar(`Carga ajustada para ${virgula(horas)} h por dia. Falta salvar.`, "info");
  });
  $("#limpar-meta").addEventListener("click", () => { meta.value = ""; previsao(); });
  form.addEventListener("change", previsao);

  /* ---------------------------------------------------------------- lembretes (notificações) */
  const bloco = $("#lembretes");
  const ativar = $("#push-ativar");
  if (!bloco || !ativar) return;
  const testar = $("#push-testar");
  const desativar = $("#push-desativar");
  const estado = $("#push-estado");
  const suportado = "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;

  const paraBytes = (texto) => {
    const base = (texto + "=".repeat((4 - (texto.length % 4)) % 4)).replace(/-/g, "+").replace(/_/g, "/");
    return Uint8Array.from(atob(base), (c) => c.charCodeAt(0));
  };
  const postar = (url, corpo) => fetch(url, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(corpo || {}),
  });

  async function inscricaoAtual() {
    const registro = await navigator.serviceWorker.getRegistration("/");
    return registro ? registro.pushManager.getSubscription() : null;
  }
  async function refletir() {
    if (!suportado) {
      ativar.disabled = true;
      estado.textContent = "Este navegador não permite notificações neste modo. No iPhone e no iPad, instale o site como aplicativo e abra por ele.";
      return;
    }
    const inscricao = await inscricaoAtual().catch(() => null);
    ativar.hidden = Boolean(inscricao);
    testar.hidden = desativar.hidden = !inscricao;
    if (inscricao) estado.textContent = "Lembretes ativados neste aparelho. Defina a hora acima e salve.";
  }

  ativar.addEventListener("click", async () => {
    ativar.classList.add("carregando");
    try {
      const permissao = await Notification.requestPermission();
      if (permissao !== "granted") {
        avisar("As notificações estão bloqueadas para este site. Libere nas permissões do navegador.", "erro");
        return;
      }
      const registro = await navigator.serviceWorker.register(bloco.dataset.sw, { scope: "/" });
      await navigator.serviceWorker.ready;
      const chave = await (await fetch(bloco.dataset.chave)).json();
      const inscricao = await registro.pushManager.subscribe({
        userVisibleOnly: true, applicationServerKey: paraBytes(chave.chave),
      });
      const resposta = await postar(bloco.dataset.inscrever, inscricao.toJSON());
      if (!resposta.ok) throw new Error("servidor");
      avisar("Lembretes ativados neste aparelho.", "ok");
      if (!$("#lembrete_hora").value) avisar("Falta escolher a hora do lembrete e salvar.", "info");
    } catch (_) {
      avisar("Não consegui ativar os lembretes neste aparelho.", "erro");
    } finally {
      ativar.classList.remove("carregando");
      refletir();
    }
  });
  testar.addEventListener("click", async () => {
    try {
      const r = await (await postar(bloco.dataset.teste)).json();
      avisar(r.ok ? "Teste enviado. A notificação deve chegar em instantes." : "O envio de teste falhou.", r.ok ? "ok" : "erro");
    } catch (_) { avisar("O envio de teste falhou.", "erro"); }
  });
  desativar.addEventListener("click", async () => {
    try {
      const inscricao = await inscricaoAtual();
      if (inscricao) {
        await postar(bloco.dataset.cancelar, { endpoint: inscricao.endpoint });
        await inscricao.unsubscribe();
      }
      avisar("Lembretes desativados neste aparelho.", "ok");
    } catch (_) { avisar("Não consegui desativar os lembretes.", "erro"); }
    refletir();
  });
  refletir();
})();
