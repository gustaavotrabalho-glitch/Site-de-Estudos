/* Service worker do site de estudos. Só cuida das notificações de lembrete:
   não guarda páginas em cache, para o site nunca ficar preso numa versão antiga. */
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (evento) => evento.waitUntil(self.clients.claim()));

self.addEventListener("push", (evento) => {
  let dados = {};
  try { dados = evento.data ? evento.data.json() : {}; } catch (_) { dados = {}; }
  evento.waitUntil(self.registration.showNotification(dados.titulo || "Estudos", {
    body: dados.corpo || "",
    icon: "/static/icones/icone-192.png",
    badge: "/static/icones/icone-192.png",
    tag: "lembrete-estudos",
    data: { url: dados.url || "/" },
  }));
});

self.addEventListener("notificationclick", (evento) => {
  evento.notification.close();
  const url = (evento.notification.data && evento.notification.data.url) || "/";
  evento.waitUntil(self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((janelas) => {
    for (const janela of janelas) {
      if ("focus" in janela) return janela.focus();
    }
    return self.clients.openWindow(url);
  }));
});
