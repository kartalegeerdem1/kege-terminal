// KEGE Mobil duman testi — Binance TEST AĞI üzerinde gerçek tarayıcıda uçtan uca çalıştırır.
// Yalnızca bu test tarayıcısında eşikler 0'a çekilir (teyit -> bildirim -> sanal pozisyon yolunu görmek için);
// uygulamanın varsayılan ayarları değişmez. Kullanım: (cd web/dist && python3 -m http.server 8790) & SEC=420 node web/tests/testnet-smoke.cjs
const { chromium, devices } = require("playwright");
(async () => {
  const b = await chromium.launch({ proxy: { server: process.env.HTTPS_PROXY, bypass: "localhost,127.0.0.1" } });
  const ctx = await b.newContext({ ...devices["iPad Pro 11 landscape"], ignoreHTTPSErrors: true });
  await ctx.addInitScript(() => {
    if (!localStorage.getItem("kege.t.settings")) localStorage.setItem("kege.t.settings", JSON.stringify({
      score_threshold: 0, alert_threshold: 0, min_net_rr: 0, max_spread_bps: 1000, min_depth_usdt: 0, max_chase_atr: 100,
      notifications: { cooldown_min: 0 }, paper: { min_score: 0, max_open: 10 } }));
  });
  const page = await ctx.newPage();
  const errs = [];
  page.on("pageerror", (e) => errs.push("pageerror: " + e.message));
  page.on("console", (m) => { if (m.type() === "error" || m.type() === "warning") errs.push(m.type() + ": " + m.text().slice(0, 300)); });
  await page.goto((process.env.BASE || "http://localhost:8790") + "/?ag=test#sinyaller");
  await page.waitForFunction(() => document.querySelector("#status")?.innerText.startsWith("Canlı"), null, { timeout: 180000 });
  const toasts = new Set();
  for (let s = 0; s < (+process.env.SEC || 420); s += 5) {
    await page.waitForTimeout(5000);
    for (const t of await page.locator(".toast").allInnerTexts()) toasts.add(t);
    const st = await page.evaluate(() => {
      const sg = JSON.parse(localStorage.getItem("kege.t.signals") || "[]"), p = JSON.parse(localStorage.getItem("kege.t.paper") || "null");
      return { states: sg.reduce((a, s) => (a[s.state] = (a[s.state] || 0) + 1, a), {}), open: p?.open.length, closed: p?.closed.length, bal: p?.balance,
        rej: sg.filter((s) => s.state === "REJECTED").flatMap((s) => s.reasons.map((r) => r.code)).reduce((a, c) => (a[c] = (a[c] || 0) + 1, a), {}) };
    });
    if (s % 60 === 0) console.log(s + "s", JSON.stringify(st));
    if (st.closed >= 2) break;
  }
  console.log("bildirimler:\n" + [...toasts].slice(0, 12).join("\n"));
  for (const v of ["portfoy", "sinyaller"]) { await page.evaluate((v) => (location.hash = v), v); await page.waitForTimeout(1200);  }
  console.log("hatalar:\n" + ([...new Set(errs)].slice(0, 20).join("\n") || "yok"));
  if (errs.length) process.exitCode = 1;
  await b.close();
})();
