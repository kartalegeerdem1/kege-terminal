// KEGE Mobil servis çalışanı: uygulama kabuğunu ve Python çalışma ortamını önbelleğe alır.
// Piyasa verisi (Binance) ASLA önbelleğe alınmaz: eski fiyat canlı fiyat gibi gösterilmez.
const VERSION = "__BUILD__";
const SHELL = "kege-shell-" + VERSION;
const RUNTIME = "kege-pyodide-v0.27.7";
const FILES = ["./", "index.html", "style.css", "app.js", "worker.js", "kege_py.zip", "manifest.webmanifest",
  "vendor/lightweight-charts.standalone.production.js", "icons/icon-192.png", "icons/apple-touch-icon.png"];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(SHELL).then((c) => c.addAll(FILES)).then(() => self.skipWaiting()));
});
self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys().then((ks) => Promise.all(ks.filter((k) => k !== SHELL && k !== RUNTIME).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});
self.addEventListener("fetch", (e) => {
  const u = new URL(e.request.url);
  if (e.request.method !== "GET") return;
  if (u.hostname === "cdn.jsdelivr.net" && u.pathname.startsWith("/pyodide/v0.27.7/")) {
    // sürümü sabit, değişmez dosyalar: önce önbellek
    e.respondWith(caches.open(RUNTIME).then(async (c) => (await c.match(e.request)) || fetch(e.request).then((r) => { if (r.ok) c.put(e.request, r.clone()); return r; })));
    return;
  }
  if (u.origin === location.origin) {
    // uygulama dosyaları: önce ağ (güncel sürüm), çevrimdışıysa önbellek
    e.respondWith(fetch(e.request).then((r) => { if (r.ok) caches.open(SHELL).then((c) => c.put(e.request, r.clone())); return r; })
      .catch(() => caches.match(e.request, { ignoreSearch: true })));
  }
  // diğer her şey (Binance) tarayıcıya bırakılır
});
self.addEventListener("notificationclick", (e) => {
  e.notification.close();
  e.waitUntil(self.clients.matchAll({ type: "window" }).then((cs) => (cs[0] ? cs[0].focus() : self.clients.openWindow("./#sinyaller"))));
});
