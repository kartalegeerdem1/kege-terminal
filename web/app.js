// KEGE Mobil — tarayıcıda çalışan KEGE TERMINAL.
// Veri doğrudan bu cihazdan Binance'in HERKESE AÇIK uç noktalarından gelir. Gerçek emir yoktur, API anahtarı istenmez.
// Analiz (göstergeler, stratejiler, puan, red koşulları, risk) worker.js içinde sunucu sürümüyle aynı Python koduyla yapılır.
{
  // ------------------------------------------------------------------ yapılandırma
  const TESTNET = new URLSearchParams(location.search).get("ag") === "test";
  const NET = TESTNET
    ? { rest: "https://testnet.binancefuture.com", ws: "wss://fstream.binancefuture.com", label: "TEST AĞI" }
    : { rest: "https://fapi.binance.com", ws: "wss://fstream.binance.com", label: "CANLI" };
  const P = TESTNET ? "kege.t." : "kege.m."; // test ağı verisi gerçek veriyle asla karışmaz
  const HIST = { "1m": 720, "3m": 400, "5m": 400, "15m": 400, "1h": 400 };
  const TF_MS = { "1m": 60e3, "3m": 180e3, "5m": 300e3, "15m": 900e3, "1h": 3600e3 };
  const HORIZONS = [1, 3, 5, 10, 15, 30];

  const DEFAULTS = {
    universe_size: 30, always_include: ["BTCUSDT", "ETHUSDT", "SOLUSDT", "DOTUSDT"], watchlist: [],
    min_quote_volume_24h: 20e6, max_spread_bps: 8, min_depth_usdt: 25000,
    score_threshold: 70, alert_threshold: 85, min_net_rr: 1.2, max_chase_atr: 1.5,
    max_data_age_s: 5, alert_expiry_s: 90, max_move_since_confirm_atr: 0.5, horizon_minutes: 10,
    strategies: { A: true, B: true, C: true, D: true, E: true, F: true },
    fees: { maker_pct: 0.02, taker_pct: 0.05 }, slippage_bps: 2,
    notifications: { inapp: true, sound: true, system: true, cooldown_min: 15 },
    paper: { enabled: true, starting_balance: 10000, margin_pct: 10, leverage: 1, latency_ms: 500, min_score: 70, max_open: 5 },
  };
  const STRAT = { A: "Hacim teyitli kırılım", B: "Yeniden test ve devam", C: "Başarısız kırılım", D: "Likidite süpürmesi", E: "Geri çekilme devamı", F: "Sıkışma sonrası genişleme" };
  const STATE_TR = {
    SETUP_DETECTED: "Kurulum", AWAITING_CONFIRMATION: "Teyit bekleniyor", CONFIRMED: "Teyitli", ALERTED: "Bildirildi",
    INVALIDATED: "Geçersiz", EXPIRED: "Süresi doldu", COMPLETED: "Tamamlandı", REJECTED: "Reddedildi",
  };
  const REGIME_TR = { STRONG_BULLISH: "Güçlü yükseliş", BULLISH: "Yükseliş", NEUTRAL: "Nötr", BEARISH: "Düşüş", STRONG_BEARISH: "Güçlü düşüş" };
  const FLAG_TR = { HIGH_VOLATILITY: "Yüksek volatilite", LOW_LIQUIDITY: "Düşük likidite", UNSTABLE: "Kararsız" };
  const DIR_TR = { STRONG_UP: "Güçlü yükseliş", UP: "Yükseliş", FLAT: "Yatay", NEUTRAL: "Yatay", DOWN: "Düşüş", STRONG_DOWN: "Güçlü düşüş", UNKNOWN: "Belirsiz" };
  const EXIT_TR = { INVALIDATION: "Geçersizlik", TARGET: "Hedef", TIME_EXIT: "Süre doldu", MANUAL: "Elle" };

  // ------------------------------------------------------------------ yardımcılar
  const $ = (s) => document.querySelector(s);
  const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
  const isNum = (x) => typeof x === "number" && isFinite(x);
  const nf = (d) => new Intl.NumberFormat("tr-TR", { minimumFractionDigits: d, maximumFractionDigits: d });
  const num = (x, d = 2) => (isNum(x) ? nf(d).format(x) : "—");
  const price = (x) => {
    if (!isNum(x)) return "—";
    const a = Math.abs(x), d = a >= 1000 ? 2 : a >= 10 ? 3 : a >= 1 ? 4 : a >= 0.01 ? 5 : 7;
    return nf(d).format(x);
  };
  const pct = (x, d = 2) => (isNum(x) ? (x > 0 ? "+" : "") + nf(d).format(Math.abs(x) < 0.5 * 10 ** -d ? 0 : x) + "%" : "—");
  const tone = (x) => (!isNum(x) || x === 0 ? "" : x > 0 ? "up" : "down");
  const tfmt = new Intl.DateTimeFormat("tr-TR", { timeZone: "Europe/Istanbul", hour: "2-digit", minute: "2-digit", second: "2-digit" });
  const dfmt = new Intl.DateTimeFormat("tr-TR", { timeZone: "Europe/Istanbul", day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });
  const clock = (ms) => (ms ? tfmt.format(new Date(ms)) : "—");
  const when = (ms) => (ms ? dfmt.format(new Date(ms)) : "—");
  const ago = (ms) => {
    if (!ms) return "—";
    const s = Math.max(0, Math.round((Date.now() - ms) / 1000));
    return s < 60 ? `${s} sn önce` : s < 3600 ? `${Math.floor(s / 60)} dk önce` : `${Math.floor(s / 3600)} sa önce`;
  };
  const base = (s) => s.replace(/USDT$/, "");
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const load = (k, d) => { try { const v = localStorage.getItem(P + k); return v ? JSON.parse(v) : d; } catch { return d; } };
  const save = (k, v) => { try { localStorage.setItem(P + k, JSON.stringify(v)); } catch {} };
  const merge = (a, b) => {
    const o = structuredClone(a);
    for (const [k, v] of Object.entries(b || {})) o[k] = v && typeof v === "object" && !Array.isArray(v) && typeof o[k] === "object" ? merge(o[k], v) : v;
    return o;
  };

  // ------------------------------------------------------------------ durum
  let settings = merge(DEFAULTS, load("settings", {}));
  let signals = load("signals", []); // en yeni başta
  let paper = load("paper", null) || { balance: settings.paper.starting_balance, start: settings.paper.starting_balance, open: [], closed: [], reset_at: Date.now() };
  const S = {
    phase: "boot", progress: "Başlatılıyor…", error: null, restricted: false, running: load("running", true),
    symbols: [], warm: new Set(), quotes: {}, depth: {}, mark: {}, live: {}, summary: {}, context: {},
    lastAlert: {}, evalMs: [], lastClose: null, restWeight: null, restErrors: 0, timeOffset: 0, excluded: 0,
    paperPending: new Set(), toasts: [], chartSym: "BTCUSDT", chartTf: "1m", sigTab: "gelisen", started: Date.now(),
  };

  // ------------------------------------------------------------------ Python çalışanı
  const worker = new Worker("worker.js");
  const pending = new Map();
  let seq = 0;
  let pyReadyResolve;
  const pyReady = new Promise((r) => (pyReadyResolve = r));
  worker.onmessage = (ev) => {
    const m = ev.data;
    if (m.type === "progress") { S.progress = m.text; render(); return; }
    if (m.type === "ready") { pyReadyResolve(); return; }
    if (m.type === "fatal") { S.error = "Analiz motoru yüklenemedi: " + m.error; S.phase = "error"; render(); return; }
    const p = pending.get(m.id);
    if (!p) return;
    pending.delete(m.id);
    if (m.ok) { if (p.track) { S.evalMs.push(m.ms); if (S.evalMs.length > 300) S.evalMs.shift(); } p.res(m.result); }
    else p.rej(new Error(m.error));
  };
  const py = (method, ...args) => new Promise((res, rej) => { const id = ++seq; pending.set(id, { res, rej }); worker.postMessage({ id, method, args }); });
  const pyTracked = (method, ...args) => new Promise((res, rej) => { const id = ++seq; pending.set(id, { res, rej, track: true }); worker.postMessage({ id, method, args }); });
  const pySettings = () => py("set_settings", JSON.stringify(settings));

  // ------------------------------------------------------------------ Binance REST (herkese açık)
  async function rest(path, params = {}, tries = 4) {
    const url = NET.rest + path + (Object.keys(params).length ? "?" + new URLSearchParams(params) : "");
    for (let a = 0; a < tries; a++) {
      let r;
      try {
        const ctl = new AbortController(); const to = setTimeout(() => ctl.abort(), 15000);
        r = await fetch(url, { signal: ctl.signal }); clearTimeout(to);
      } catch (e) {
        S.restErrors++;
        await sleep(Math.random() * 1000 * 2 ** a);
        continue;
      }
      const w = r.headers.get("x-mbx-used-weight-1m");
      if (w) S.restWeight = +w;
      if (r.ok) return r.json();
      S.restErrors++;
      if (r.status === 451 || r.status === 403) {
        S.restricted = true;
        throw new Error("Binance bu konumdan erişimi kısıtlıyor (HTTP " + r.status + "). Kısıtlama aşılmaya çalışılmaz.");
      }
      if (r.status === 429 || r.status === 418) {
        const ra = +(r.headers.get("retry-after") || 30);
        await sleep(Math.min(ra, 120) * 1000);
        continue;
      }
      if (r.status >= 500) { await sleep(Math.random() * 1000 * 2 ** a); continue; }
      throw new Error("Binance yanıtı: HTTP " + r.status);
    }
    throw new Error(TESTNET ? "Binance test ağına ulaşılamadı. İnternet bağlantınızı kontrol edin."
      : "Binance'e ulaşılamadı. İnternet bağlantısı yok ya da Binance bu ağdan/konumdan erişimi kısıtlıyor olabilir (kısıtlama aşılmaya çalışılmaz; sahte fiyat gösterilmez).");
  }
  const now = () => Date.now() + S.timeOffset;

  // ------------------------------------------------------------------ WebSocket (yönlendirilmiş uç noktalar)
  class Stream {
    constructor(route, onMsg) { this.route = route; this.onMsg = onMsg; this.streams = []; this.ws = null; this.msgs = 0; this.reconnects = 0; this.last = 0; this.since = 0; this.err = null; this.retry = 0; this.stopped = true; }
    start(streams) { this.streams = streams; this.stopped = false; this.open(); }
    stop() { this.stopped = true; clearTimeout(this.timer); if (this.ws) { this.ws.onclose = null; this.ws.close(); } this.ws = null; }
    get connected() { return this.ws && this.ws.readyState === 1; }
    open() {
      if (this.stopped || !this.streams.length) return;
      const ws = new WebSocket(`${NET.ws}/${this.route}/stream?streams=${this.streams.join("/")}`);
      this.ws = ws;
      ws.onopen = () => { this.since = Date.now(); this.last = Date.now(); this.retry = 0; this.err = null; };
      ws.onmessage = (e) => { this.msgs++; this.last = Date.now(); try { const m = JSON.parse(e.data); if (m.stream) this.onMsg(m.stream, m.data); } catch {} };
      ws.onerror = () => { this.err = "Bağlantı hatası"; };
      ws.onclose = () => {
        if (this.stopped) return;
        this.reconnects++;
        const d = Math.random() * Math.min(60000, 1000 * 2 ** this.retry++); // tam jitter'lı geri çekilme
        this.timer = setTimeout(() => this.open(), d);
      };
    }
    check() {
      if (this.stopped) return;
      const silent = this.connected && Date.now() - this.last > 30000; // 30 sn mesaj yok: ölü bağlantı
      const old = this.connected && Date.now() - this.since > 23 * 3600e3; // Binance 24 sa'te keser; önce yenile
      if (silent || old) { this.ws.close(); }
      else if (!this.ws || this.ws.readyState === 3) { clearTimeout(this.timer); this.open(); }
    }
  }
  const wsMarket = new Stream("market", onMarket);
  const wsPublic = new Stream("public", onPublic);

  function onMarket(stream, d) {
    if (stream === "!markPrice@arr@1s") {
      for (const x of d) S.mark[x.s] = { r: +x.r, T: +x.T, p: +x.p };
      return;
    }
    if (stream.endsWith("@kline_1m")) {
      const k = d.k, s = d.s;
      S.live[s] = { t: +k.t, o: +k.o, h: +k.h, l: +k.l, c: +k.c, x: k.x };
      if (k.x) enqueueClose(s, k);
    }
  }
  function onPublic(stream, d) {
    if (stream.endsWith("@bookTicker")) { S.quotes[d.s] = { b: +d.b, a: +d.a, t: Date.now() }; return; }
    if (stream.includes("@depth20")) S.depth[d.s] = { bids: d.b, asks: d.a, u: d.u, E: Date.now() };
  }
  function subscribe() {
    const syms = S.symbols.map((s) => s.toLowerCase());
    wsMarket.stop(); wsPublic.stop();
    if (!S.running || !syms.length) return;
    wsMarket.start(["!markPrice@arr@1s", ...syms.map((s) => s + "@kline_1m")]);
    wsPublic.start([...syms.map((s) => s + "@bookTicker"), ...syms.map((s) => s + "@depth20@500ms")]);
  }

  // ------------------------------------------------------------------ evren ve ısınma
  async function setupUniverse() {
    S.progress = "Binance sembolleri alınıyor…"; render();
    const t = await rest("/fapi/v1/time");
    S.timeOffset = t.serverTime - Date.now();
    const [info, tick] = await Promise.all([rest("/fapi/v1/exchangeInfo"), rest("/fapi/v1/ticker/24hr")]);
    S.tickers = Object.fromEntries(tick.map((x) => [x.symbol, x]));
    const r = JSON.parse(await py("rank", JSON.stringify(info), JSON.stringify(tick), now()));
    S.excluded = r.excluded;
    const gone = S.symbols.filter((s) => !r.chosen.includes(s));
    for (const s of gone) { await py("drop", s); S.warm.delete(s); delete S.summary[s]; }
    const fresh = r.chosen.filter((s) => !S.symbols.includes(s));
    S.symbols = r.chosen;
    subscribe(); // akış hemen başlar; kapanan mumlar ısınma bitince işlenir
    let done = 0;
    const queue = [...fresh];
    const runner = async () => {
      while (queue.length) {
        const s = queue.shift();
        try { await warm(s); } catch (e) { console.warn(s, e); }
        done++; S.progress = `Geçmiş mumlar yükleniyor: ${done}/${fresh.length}`; render();
      }
    };
    await Promise.all([runner(), runner(), runner(), runner()]);
    S.lastUniverse = Date.now();
  }
  async function warm(s) {
    const n = now();
    let res;
    for (const [tf, lim] of Object.entries(HIST)) {
      const rows = await rest("/fapi/v1/klines", { symbol: s, interval: tf, limit: lim });
      res = JSON.parse(await py("load_history", s, tf, JSON.stringify(rows), n));
    }
    if (res.warm) S.warm.add(s); else S.warm.delete(s);
    // sunucu sürümündeki gibi: geçmiş yüklenince son kapanmış mum hemen analiz edilir
    closeChain = closeChain.then(() => analyzeNow(s)).catch((e) => console.warn("analiz", s, e));
  }

  // ------------------------------------------------------------------ kapanan mumlar → analiz
  let closeChain = Promise.resolve();
  function enqueueClose(s, k) {
    closeChain = closeChain.then(() => processClose(s, k)).catch((e) => console.warn("analiz", s, e));
  }
  async function processClose(s, k) {
    if (!S.symbols.includes(s)) return;
    const r = JSON.parse(await py("on_kline", s, JSON.stringify(k), now()));
    if (r.gap) {
      const span = (r.gap[1] - r.gap[0]) / 60000 + 1;
      if (span > 300) await warm(s); // uzun kesinti (ör. iPad uykusu): geçmişi yeniden yükle
      else {
        const rows = await rest("/fapi/v1/klines", { symbol: s, interval: "1m", startTime: r.gap[0], endTime: r.gap[1] + 59999, limit: Math.min(1000, span + 2) });
        await py("insert_recovered", s, JSON.stringify(rows));
      }
    }
    if (r.incomplete && r.incomplete.length) {
      // akış başlamadan önce yarım kalan üst zaman dilimi kovaları: Binance'in kendi mumu kullanılır
      for (const [tf, b] of JSON.parse(await py("incomplete", s))) {
        try {
          const rows = await rest("/fapi/v1/klines", { symbol: s, interval: tf, startTime: b, endTime: b + TF_MS[tf] - 1, limit: 2 });
          const row = rows.find((x) => x[0] === b);
          if (row) await py("set_native", s, tf, JSON.stringify(row));
        } catch {}
      }
    }
    if (!r.closed || !S.running) return;
    await analyzeNow(s);
  }
  async function analyzeNow(s) {
    if (!S.symbols.includes(s)) return;
    const q = S.quotes[s], m = S.mark[s];
    const market = { bid: q?.b ?? null, ask: q?.a ?? null, quote_ms: q?.t ?? null, depth: S.depth[s] ?? null, funding: m?.r ?? null, next_funding: m?.T ?? null, now_ms: Date.now() };
    const out = JSON.parse(await pyTracked("analyze", s, JSON.stringify(market)));
    if (!out.ok) return;
    S.summary[s] = out.summary;
    S.context = out.context || S.context;
    S.lastClose = Date.now();
    for (const e of out.events) await onEvent(e);
    if (S.chartSym === s && view() === "grafik") drawChart(false);
  }

  // ------------------------------------------------------------------ sinyaller
  const sigByKey = (k) => signals.find((x) => x.key === k);
  function upsert(e, patch) {
    let s = sigByKey(e.key);
    if (!s) {
      s = { key: e.key, symbol: e.symbol, strategy: e.strategy, name: e.strategy_name || STRAT[e.strategy], version: e.version + (TESTNET ? "+test" : ""),
        direction: e.direction, level: e.level, invalidation: e.invalidation, created: Date.now(), evidence: [], reasons: [] };
      signals.unshift(s);
      if (signals.length > 400) signals.length = 400;
    }
    Object.assign(s, patch);
    persist();
    return s;
  }
  async function onEvent(e) {
    const common = { evidence: e.evidence || [] };
    if (e.kind === "detected") return upsert(e, { ...common, state: "SETUP_DETECTED", price0: e.price });
    if (e.kind === "invalidated" || e.kind === "expired")
      return upsert(e, { state: e.kind === "invalidated" ? "INVALIDATED" : "EXPIRED", reasons: e.reason ? [{ code: e.reason, text: e.reason_tr }] : [], closed: Date.now() });
    const ev = { ...common, score: e.score, class_label: e.class_label, components: e.components, conflicts: e.conflicts, risk: e.risk, observed: e.observed_price, atr: e.atr };
    if (e.kind === "rejected") return upsert(e, { ...ev, state: "REJECTED", reasons: e.reasons, closed: Date.now() });
    if (e.kind === "confirmed") {
      const s = upsert(e, { ...ev, state: "CONFIRMED", confirmed: Date.now(), track: { mfe: 0, mae: 0, marks: {}, hit: null } });
      await preSend(s);
    }
  }
  // Göndermeden hemen önce: veri yaşı, süre, geçersizlik, kaçan hareket, taze fiyatla maliyet sonrası R/G, tekrar.
  async function preSend(s) {
    const st = settings, q = S.quotes[s.symbol], reasons = [];
    if (!q || Date.now() - q.t > st.max_data_age_s * 1000) reasons.push("STALE_DATA");
    if (Date.now() - s.confirmed > st.alert_expiry_s * 1000) reasons.push("SIGNAL_TOO_OLD");
    let fresh = null;
    if (!reasons.length) {
      const sign = s.direction === "LONG" ? 1 : -1, px = sign > 0 ? q.a : q.b;
      if ((px - s.invalidation) * sign <= 0) reasons.push("INVALIDATED");
      if (s.atr && Math.abs(px - (s.observed ?? px)) > st.max_move_since_confirm_atr * s.atr) reasons.push("MOVED_TOO_FAR");
      const m = S.mark[s.symbol], r0 = s.risk || {};
      fresh = JSON.parse(await py("fresh_risk", s.direction, q.b, q.a, s.invalidation, r0.obstacle ?? null, r0.atr ?? null, r0.slippage_bps_one_way ?? null, m?.r ?? null, m?.T ?? null, now(), r0.obstacle_label ?? null));
      if (fresh.net_rr == null || fresh.net_rr < st.min_net_rr) reasons.push("LOW_RR");
      if (fresh.costs_dominate) reasons.push("COSTS_DOMINATE");
    }
    const k = s.symbol + ":" + s.direction;
    const activeSame = signals.some((x) => x !== s && x.state === "ALERTED" && !x.done && x.symbol === s.symbol && x.direction === s.direction);
    if (activeSame || Date.now() - (S.lastAlert[k] || 0) < st.notifications.cooldown_min * 60000) reasons.push("DUPLICATE");
    const TR = { STALE_DATA: "Fiyat verisi bayat", SIGNAL_TOO_OLD: "Sinyal çok eski", INVALIDATED: "Geçersizlik seviyesi aşıldı", MOVED_TOO_FAR: "Fiyat teyitten sonra çok uzaklaştı", LOW_RR: "Maliyet sonrası R/G yetersiz", COSTS_DOMINATE: "Maliyetler potansiyel hareketi aşıyor", DUPLICATE: "Aynı yönde yakın zamanda sinyal var" };
    if (reasons.length) {
      Object.assign(s, { state: "REJECTED", reasons: reasons.map((c) => ({ code: c, text: TR[c] })), closed: Date.now() });
      persist(); return;
    }
    if (fresh) { s.risk = fresh; s.observed = fresh.entry_price; }
    if ((s.score ?? 0) >= st.alert_threshold) {
      s.state = "ALERTED"; s.alerted = Date.now(); S.lastAlert[k] = Date.now();
      alertUser(s);
    }
    persist();
    if (st.paper.enabled && (s.score ?? 0) >= st.paper.min_score) paperOpen(s);
  }

  // Sonuç takibi: 1/3/5/10/15/30 dk yönlü getiri, MFE/MAE, hedef mi geçersizlik mi önce.
  function trackOutcomes() {
    for (const s of signals) {
      if (!(s.state === "CONFIRMED" || s.state === "ALERTED") || s.done || !s.track) continue;
      const q = S.quotes[s.symbol]; if (!q) continue;
      const sign = s.direction === "LONG" ? 1 : -1, entry = s.risk?.entry_price; if (!entry) continue;
      const exitPx = sign > 0 ? q.b : q.a, mv = ((exitPx - entry) / entry) * 100 * sign, mins = (Date.now() - s.confirmed) / 60000;
      const t = s.track;
      t.mfe = Math.max(t.mfe, mv); t.mae = Math.min(t.mae, mv);
      for (const h of HORIZONS) if (mins >= h && t.marks[h] == null) t.marks[h] = mv;
      if (!t.hit) {
        if ((exitPx - s.invalidation) * sign <= 0) t.hit = "INVALIDATION";
        else if (s.risk?.obstacle && (exitPx - s.risk.obstacle) * sign >= 0) t.hit = "TARGET";
      }
      if (t.hit === "INVALIDATION" && mins < settings.horizon_minutes) { s.state = "INVALIDATED"; s.done = true; s.closed = Date.now(); s.reasons = [{ code: "INVALIDATED", text: "Fiyat geçersizlik seviyesine ulaştı" }]; }
      else if (mins >= 30) { s.state = "COMPLETED"; s.done = true; s.closed = Date.now(); }
    }
  }

  // ------------------------------------------------------------------ sanal portföy (yalnızca simülasyon)
  async function paperOpen(s) {
    const ps = settings.paper;
    if (paper.open.some((p) => p.symbol === s.symbol) || paper.open.length >= ps.max_open) return;
    if (S.paperPending.has(s.symbol)) return;
    S.paperPending.add(s.symbol);
    try { await sleep(ps.latency_ms); } finally { S.paperPending.delete(s.symbol); } // giriş gecikmesi simülasyonu
    if (paper.open.some((p) => p.symbol === s.symbol) || paper.open.length >= ps.max_open) return;
    const q = S.quotes[s.symbol];
    if (!q || Date.now() - q.t > settings.max_data_age_s * 1000) return;
    const sign = s.direction === "LONG" ? 1 : -1, slip = settings.slippage_bps / 1e4;
    const px = sign > 0 ? q.a : q.b;
    if ((px - s.invalidation) * sign <= 0) return; // gecikmede geçersizlik aşıldı
    const margin = paper.balance * ps.margin_pct / 100; if (margin <= 0) return;
    const lev = ps.leverage === 2 ? 2 : 1, notional = margin * lev, entry = px * (1 + sign * slip), qty = notional / entry;
    paper.open.push({ id: s.key, symbol: s.symbol, strategy: s.strategy, direction: s.direction, score: s.score, leverage: lev, margin, notional, qty, entry,
      stop: s.invalidation, target: s.risk?.obstacle ?? null, opened: Date.now(), deadline: Date.now() + settings.horizon_minutes * 60000, mfe: 0, mae: 0, funding: 0, fundingAt: null });
    persist(); toast(`Sanal pozisyon açıldı: ${base(s.symbol)} ${s.direction === "LONG" ? "LONG" : "SHORT"} · ${price(entry)}`, "info");
  }
  function paperTick() {
    for (const p of [...paper.open]) {
      const q = S.quotes[p.symbol]; if (!q) continue;
      const sign = p.direction === "LONG" ? 1 : -1, mark = sign > 0 ? q.b : q.a, mv = ((mark - p.entry) / p.entry) * 100 * sign;
      p.mfe = Math.max(p.mfe, mv); p.mae = Math.min(p.mae, mv);
      const m = S.mark[p.symbol]; // fonlama: pozisyon açıkken fonlama anı geçerse nakit akışı uygulanır
      if (p.fundingAt && Date.now() + S.timeOffset >= p.fundingAt.T) { p.funding += p.qty * ((q.a + q.b) / 2) * p.fundingAt.r * sign; p.fundingAt = null; }
      if (m && m.T > now()) p.fundingAt = { T: m.T, r: m.r };
      let reason = null;
      if ((mark - p.stop) * sign <= 0) reason = "INVALIDATION";
      else if (p.target != null && (mark - p.target) * sign >= 0) reason = "TARGET";
      else if (Date.now() >= p.deadline) reason = "TIME_EXIT";
      if (reason) paperClose(p, q, reason);
    }
  }
  function paperClose(p, q, reason) {
    const sign = p.direction === "LONG" ? 1 : -1, slip = settings.slippage_bps / 1e4, taker = settings.fees.taker_pct / 100;
    const exit = sign > 0 ? q.b * (1 - slip) : q.a * (1 + slip);
    const gross = (exit - p.entry) * p.qty * sign, fees = (p.entry * p.qty + exit * p.qty) * taker, net = gross - fees - p.funding;
    paper.balance += net;
    paper.open = paper.open.filter((x) => x !== p);
    paper.closed.unshift({ ...p, exit, reason, closed: Date.now(), gross, fees, net, pnl2x: (net / p.notional) * p.margin * 2, ret: (net / p.margin) * 100 });
    if (paper.closed.length > 300) paper.closed.length = 300;
    persist();
    toast(`Sanal pozisyon kapandı: ${base(p.symbol)} ${EXIT_TR[reason]} · ${net >= 0 ? "+" : ""}${num(net)} USDT`, net >= 0 ? "up" : "down");
  }

  // ------------------------------------------------------------------ bildirim
  let audio = null;
  addEventListener("pointerdown", () => { try { audio ||= new AudioContext(); if (audio.state === "suspended") audio.resume(); } catch {} }, { capture: true });
  function beep() {
    if (!audio || !settings.notifications.sound) return;
    try { const o = audio.createOscillator(), g = audio.createGain(); o.frequency.value = 880; g.gain.value = 0.08; o.connect(g).connect(audio.destination); o.start(); o.stop(audio.currentTime + 0.18); } catch {}
  }
  function alertUser(s) {
    const r = s.risk || {}, dir = s.direction === "LONG" ? "LONG" : "SHORT";
    const title = `${TESTNET ? "[TEST AĞI] " : ""}${base(s.symbol)} ${dir} · ${s.name} · ${num(s.score, 0)}/100`;
    const body = `Giriş ${price(r.entry_price)} · Geçersizlik ${price(s.invalidation)} · ${r.obstacle_label || "Hedef"} ${price(r.obstacle)} · Net R/G ${num(r.net_rr)} · Puan kâr olasılığı değildir.`;
    if (settings.notifications.inapp) toast(title + " — " + body, s.direction === "LONG" ? "up" : "down", 15000);
    beep();
    if (settings.notifications.system && "Notification" in self && Notification.permission === "granted") {
      navigator.serviceWorker?.ready.then((reg) => reg.showNotification(title, { body, tag: s.key, icon: "icon-192.png" })).catch(() => {});
    }
  }
  function toast(text, kind = "info", ms = 6000) {
    const t = { id: Math.random(), text, kind };
    S.toasts.push(t); renderToasts();
    setTimeout(() => { S.toasts = S.toasts.filter((x) => x !== t); renderToasts(); }, ms);
  }

  let saveTimer = null;
  function persist() {
    clearTimeout(saveTimer);
    saveTimer = setTimeout(() => { save("signals", signals); save("paper", paper); }, 1000);
  }

  // ------------------------------------------------------------------ arayüz
  const VIEWS = { piyasa: "Piyasa", sinyaller: "Sinyaller", grafik: "Grafik", portfoy: "Portföy", ayarlar: "Ayarlar", durum: "Durum" };
  const view = () => (VIEWS[location.hash.slice(1)] ? location.hash.slice(1) : "piyasa");

  function status() {
    if (S.phase === "error") return ["Hata", "down"];
    if (!S.running) return ["Durduruldu", ""];
    if (S.phase !== "live") return ["Başlatılıyor", "warn"];
    if (!wsMarket.connected || !wsPublic.connected) return ["Bağlantı yok", "down"];
    const stale = S.symbols.filter((s) => !S.quotes[s] || Date.now() - S.quotes[s].t > 15000).length;
    if (stale > S.symbols.length * 0.2) return ["Kısmi / gecikmeli", "warn"];
    return ["Canlı", "up"];
  }

  function renderShell() {
    const [st, cls] = status();
    $("#status").innerHTML = `<span class="dot ${cls}"></span>${esc(st)}<span class="muted"> · ${esc(NET.label)} · ${S.symbols.length} sembol</span>`;
    $("#net").hidden = !TESTNET;
    for (const a of document.querySelectorAll("nav a")) a.classList.toggle("on", a.getAttribute("href") === "#" + view());
  }
  function render() {
    renderShell();
    const v = view(), el = $("#main");
    if (S.phase === "boot" || S.phase === "error") { el.innerHTML = bootView(); return; }
    const html = { piyasa: marketView, sinyaller: signalsView, grafik: chartShell, portfoy: paperView, ayarlar: settingsView, durum: systemView }[v]();
    if (v === "grafik") { if (!$("#chart")) { el.innerHTML = html; drawChart(true); } else updateChartHead(); return; }
    if (v === "ayarlar" && $("#settings-form")) return; // form açıkken yeniden çizme
    el.innerHTML = html;
  }
  function bootView() {
    return `<section class="boot"><h1>KEGE Mobil</h1>
      <p>Kripto vadeli piyasasını bu cihazda canlı tarayan teknik analiz aracı. Veri doğrudan Binance'in herkese açık uç noktalarından gelir; gerçek emir gönderilmez, API anahtarı istenmez.</p>
      ${S.error ? `<p class="err" role="alert">${esc(S.error)}</p><button id="retry">Tekrar dene</button>${TESTNET ? "" : ` <a href="?ag=test">Test ağıyla dene</a>`}` : `<p class="progress" role="status"><span class="spin"></span>${esc(S.progress)}</p>
      <p class="muted small">İlk açılışta analiz motoru (~25 MB) indirilir; sonraki açılışlar önbellekten daha hızlıdır.</p>`}</section>`;
  }

  function trendCell(t) {
    const m = { UP: ["▲", "up"], DOWN: ["▼", "down"], NEUTRAL: ["■", "muted"], UNKNOWN: ["·", "muted"] }[t] || ["·", "muted"];
    return `<span class="${m[1]}" title="${esc(t || "")}">${m[0]}</span>`;
  }
  function contextBar() {
    const c = S.context || {};
    if (!isNum(c.coverage_pct) || S.warm.size < Math.min(4, S.symbols.length)) return `<div class="ctx muted">Piyasa bağlamı hesaplanıyor…</div>`;
    const flags = (c.flags || []).map((f) => `<span class="chip warn">${esc(FLAG_TR[f] || f)}</span>`).join("");
    return `<div class="ctx"><div><span class="muted">Piyasa</span> <b>${esc(REGIME_TR[c.regime] || "—")}</b></div>
      <div><span class="muted">BTC</span> ${esc(DIR_TR[c.btc_direction] || c.btc_direction || "—")}</div><div><span class="muted">ETH</span> ${esc(DIR_TR[c.eth_direction] || c.eth_direction || "—")}</div>
      <div><span class="muted">Yükselen</span> ${isNum(c.breadth_up_pct) ? num(c.breadth_up_pct, 0) + "%" : "—"}</div>${flags}
      ${(c.conflicts || []).map((x) => `<span class="chip">${esc(x)}</span>`).join("")}</div>`;
  }
  function marketView() {
    const rows = S.symbols.map((s) => {
      const q = S.quotes[s], sm = S.summary[s] || {}, live = S.live[s], px = q ? (q.a + q.b) / 2 : live?.c;
      const act = (sm.active || []).map((a) => `<span class="chip ${a.direction === "LONG" ? "up" : "down"}">${a.strategy} ${a.direction === "LONG" ? "↑" : "↓"}</span>`).join("");
      const spread = q ? ((q.a - q.b) / ((q.a + q.b) / 2)) * 1e4 : null;
      return `<tr data-s="${esc(s)}"><td class="sym"><b>${esc(base(s))}</b>${S.warm.has(s) ? "" : ' <span class="muted small">ısınıyor</span>'}</td>
        <td class="r num">${price(px)}</td><td class="r num ${tone(sm.chg_15m)}">${pct(sm.chg_15m)}</td>
        <td class="c">${trendCell(sm.trend_5m)}${trendCell(sm.trend_15m)}${trendCell(sm.trend_1h)}</td>
        <td class="r num">${isNum(sm.rv_1m) ? num(sm.rv_1m) + "×" : "—"}</td><td class="r num">${isNum(spread) ? num(spread, 1) : "—"}</td><td>${act}</td></tr>`;
    }).join("");
    return `<h1>Piyasa</h1>${contextBar()}
      <div class="scroll"><table class="tbl"><thead><tr><th>Sembol</th><th class="r">Fiyat</th><th class="r">15 dk</th><th class="c" title="5m · 15m · 1h trend">Trend</th><th class="r">Hacim oranı</th><th class="r">Spread (bps)</th><th>Kurulum</th></tr></thead>
      <tbody>${rows || `<tr><td colspan="7" class="muted">Semboller yükleniyor…</td></tr>`}</tbody></table></div>
      <p class="muted small">Trend: 5m · 15m · 1h (kapanış ile EMA21/EMA50 düzeni). Hacim oranı: son 3 / önceki 20 mum. Satıra dokunun: grafik.</p>`;
  }

  function riskBlock(s) {
    const r = s.risk || {};
    if (!r.entry_price) return "";
    const l1 = r.loss_at_invalidation?.["1x"], l2 = r.loss_at_invalidation?.["2x"], g1 = r.gain_at_obstacle?.["1x"], g2 = r.gain_at_obstacle?.["2x"];
    return `<dl class="kv">
      <dt>Giriş (${s.direction === "LONG" ? "ask" : "bid"})</dt><dd class="num">${price(r.entry_price)}</dd>
      <dt>Geçersizlik</dt><dd class="num">${price(s.invalidation)} <span class="muted">(${num(r.distance_to_invalidation_pct)}%)</span></dd>
      <dt>${esc(r.obstacle_label || "Engel")}</dt><dd class="num">${price(r.obstacle)} <span class="muted">(${num(r.potential_move_pct)}%)</span></dd>
      <dt>Toplam maliyet</dt><dd class="num">${num(r.total_cost_pct, 3)}%${r.funding_applies ? " <span class=\"muted\">(fonlama dahil)</span>" : ""}</dd>
      <dt>Net R/G</dt><dd class="num"><b>${num(r.net_rr)}</b> <span class="muted">brüt ${num(r.gross_rr)}</span></dd>
      <dt>Geçersizlikte marja göre</dt><dd class="num down">1x ${num(l1?.net_pct)}% · 2x ${num(l2?.net_pct)}%</dd>
      <dt>Engelde marja göre</dt><dd class="num up">1x ${num(g1?.net_pct)}% · 2x ${num(g2?.net_pct)}%</dd></dl>
      <p class="muted small">Tahminidir; boşluk, kayma ve gecikmeyle kayıp daha büyük olabilir. Hiçbir kaldıraç güvenli değildir.</p>`;
  }
  function sigCard(s) {
    const t = s.track, dir = s.direction === "LONG";
    const comps = s.components ? Object.entries(s.components).filter(([k]) => !k.startsWith("_")).map(([k, v]) => `<span class="chip">${esc({ structure: "Yapı", volume: "Hacim", mtf: "Çoklu ZD", orderflow: "Akış", context: "Bağlam", liquidity: "Likidite", risk_reward: "R/G" }[k] || k)} ${v == null ? "veri yok" : num(v * 100, 0)}</span>`).join("") : "";
    const outcome = t ? `<div class="small">Sonuç: ${HORIZONS.map((h) => `${h} dk <b class="${tone(t.marks[h])}">${t.marks[h] == null ? "…" : pct(t.marks[h])}</b>`).join(" · ")} · MFE ${pct(t.mfe)} · MAE ${pct(t.mae)}${t.hit ? " · İlk: " + (t.hit === "TARGET" ? "hedef" : "geçersizlik") : ""}</div>` : "";
    return `<article class="card"><header><b>${esc(base(s.symbol))}</b> <span class="chip ${dir ? "up" : "down"}">${dir ? "LONG" : "SHORT"}</span>
      <span>${esc(s.name)}</span><span class="chip">${esc(STATE_TR[s.state] || s.state)}</span>
      ${isNum(s.score) ? `<span class="score" title="Teknik kalite puanı; kazanma olasılığı değildir">${num(s.score, 0)}/100</span>` : ""}
      <span class="muted small">${when(s.confirmed || s.created)}</span></header>
      ${s.reasons?.length ? `<p class="reasons">${s.reasons.map((r) => esc(r.text || r.code)).join(" · ")}</p>` : ""}
      ${s.evidence?.length ? `<ul class="ev">${s.evidence.slice(0, 6).map((x) => `<li>${esc(x)}</li>`).join("")}</ul>` : ""}
      ${s.conflicts?.length ? `<p class="small warn">Çelişen: ${s.conflicts.map(esc).join(" · ")}</p>` : ""}
      ${comps ? `<div class="comps">${comps}</div>` : ""}
      ${riskBlock(s)}${outcome}
      <a class="small" href="#grafik" data-chart="${esc(s.symbol)}">Grafikte göster →</a></article>`;
  }
  function signalsView() {
    const tabs = {
      gelisen: ["Gelişen", (s) => s.state === "SETUP_DETECTED" || s.state === "AWAITING_CONFIRMATION"],
      teyitli: ["Teyitli", (s) => s.state === "CONFIRMED" || s.state === "ALERTED"],
      tamamlanan: ["Tamamlanan", (s) => s.state === "COMPLETED" || (s.state === "INVALIDATED" && s.track)],
      reddedilen: ["Reddedilen", (s) => s.state === "REJECTED"],
      gecmis: ["Geçersiz / süresi dolan", (s) => (s.state === "INVALIDATED" && !s.track) || s.state === "EXPIRED"],
    };
    // gelişen kurulumların güncel durumu motordan gelir
    const activeKeys = new Set();
    for (const sm of Object.values(S.summary)) for (const a of sm.active || []) activeKeys.add(sm.symbol + ":" + a.strategy + ":" + a.direction);
    for (const s of signals) if ((s.state === "SETUP_DETECTED" || s.state === "AWAITING_CONFIRMATION") && !activeKeys.has(s.symbol + ":" + s.strategy + ":" + s.direction) && Date.now() - s.created > 5 * 60000) { s.state = "EXPIRED"; s.reasons = [{ code: "EXPIRED", text: "İzleme yeniden başladı" }]; }
    const cur = tabs[S.sigTab] ? S.sigTab : "gelisen";
    const list = signals.filter(tabs[cur][1]);
    const done = signals.filter((s) => s.track && s.done && s.track.marks[10] != null);
    const wins = done.filter((s) => s.track.marks[10] > 0).length;
    return `<h1>Sinyaller</h1>
      <div class="tabs" role="tablist">${Object.entries(tabs).map(([k, [l, f]]) => `<button role="tab" aria-selected="${k === cur}" data-tab="${k}">${l} <span class="muted">${signals.filter(f).length}</span></button>`).join("")}</div>
      <p class="muted small">İleriye dönük sonuç (10 dk, gerçekleştirilebilir fiyat, maliyetler hariç yönlü hareket): ${done.length} sinyal, ${done.length ? num((wins / done.length) * 100, 0) + "% olumlu" : "henüz yok"}. Puan bir kâr olasılığı değildir.</p>
      ${list.length ? list.slice(0, 80).map(sigCard).join("") : `<p class="empty">Bu sekmede kayıt yok.</p>`}`;
  }

  function paperView() {
    const ps = settings.paper, closed = paper.closed, wins = closed.filter((p) => p.net > 0).length, total = closed.reduce((a, p) => a + p.net, 0), t2 = closed.reduce((a, p) => a + p.pnl2x, 0);
    const openRows = paper.open.map((p) => {
      const q = S.quotes[p.symbol], sign = p.direction === "LONG" ? 1 : -1, mark = q ? (sign > 0 ? q.b : q.a) : null;
      const un = mark ? (mark - p.entry) * p.qty * sign : null;
      return `<tr><td><b>${esc(base(p.symbol))}</b> <span class="${sign > 0 ? "up" : "down"}">${p.direction}</span></td><td class="r num">${price(p.entry)}</td><td class="r num">${price(mark)}</td>
        <td class="r num ${tone(un)}">${num(un)}</td><td class="r num">${price(p.stop)}</td><td class="r num">${price(p.target)}</td><td class="r">${Math.max(0, Math.ceil((p.deadline - Date.now()) / 60000))} dk</td>
        <td><button class="sm" data-close="${esc(p.id)}">Kapat</button></td></tr>`;
    }).join("");
    const closedRows = closed.slice(0, 60).map((p) => `<tr><td>${when(p.closed)}</td><td><b>${esc(base(p.symbol))}</b> ${p.direction} · ${p.strategy}</td><td class="r num">${price(p.entry)} → ${price(p.exit)}</td><td>${EXIT_TR[p.reason] || p.reason}</td>
      <td class="r num ${tone(p.net)}">${num(p.net)}</td><td class="r num ${tone(p.pnl2x)}">${num(p.pnl2x)}</td><td class="r num">${pct(p.mfe)} / ${pct(p.mae)}</td></tr>`).join("");
    return `<h1>Sanal Portföy</h1>
      <div class="stats"><div><span>Bakiye</span><b class="num">${num(paper.balance)} USDT</b></div><div><span>Toplam net</span><b class="num ${tone(total)}">${num(total)}</b></div>
      <div><span>2x eşdeğeri</span><b class="num ${tone(t2)}">${num(t2)}</b></div><div><span>İşlem / kazanan</span><b class="num">${closed.length} / ${closed.length ? num((wins / closed.length) * 100, 0) + "%" : "—"}</b></div></div>
      <p class="muted small">Yalnızca simülasyon: ${num(ps.margin_pct, 0)}% marj, ${ps.leverage}x, ${ps.latency_ms} ms gecikme, kayma ${settings.slippage_bps} bps, taker %${settings.fees.taker_pct}. En az ${ps.min_score} puanlı teyitli sinyallerde otomatik açılır.</p>
      <h2>Açık pozisyonlar</h2><div class="scroll"><table class="tbl"><thead><tr><th>Pozisyon</th><th class="r">Giriş</th><th class="r">Anlık</th><th class="r">K/Z</th><th class="r">Geçersizlik</th><th class="r">Hedef</th><th class="r">Kalan</th><th></th></tr></thead><tbody>${openRows || `<tr><td colspan="8" class="muted">Açık pozisyon yok.</td></tr>`}</tbody></table></div>
      <h2>Kapanan işlemler</h2><div class="scroll"><table class="tbl"><thead><tr><th>Zaman</th><th>İşlem</th><th class="r">Fiyat</th><th>Çıkış</th><th class="r">Net (USDT)</th><th class="r">2x</th><th class="r">MFE / MAE</th></tr></thead><tbody>${closedRows || `<tr><td colspan="7" class="muted">Henüz işlem yok.</td></tr>`}</tbody></table></div>
      <p><button id="paper-reset" class="danger">Sanal portföyü sıfırla</button></p>`;
  }

  function settingsView() {
    const st = settings, n = st.notifications, p = st.paper;
    const field = (id, label, val, attrs = "") => `<label class="f"><span>${label}</span><input id="${id}" value="${esc(val)}" inputmode="decimal" ${attrs}></label>`;
    const tog = (id, label, on) => `<label class="t"><input type="checkbox" id="${id}" ${on ? "checked" : ""}><span>${label}</span></label>`;
    const perm = "Notification" in self ? Notification.permission : "unsupported";
    return `<h1>Ayarlar</h1><form id="settings-form">
      <fieldset><legend>İzleme</legend>
        <p><button type="button" id="toggle-run" class="${S.running ? "danger" : "primary"}">${S.running ? "İzlemeyi durdur" : "İzlemeyi başlat"}</button>
        <button type="button" id="wake">${S.wake ? "Ekran açık tutuluyor" : "Ekranı açık tut"}</button></p>
        <p class="muted small">iPad'de uygulama arka plana geçince veya ekran kilitlenince Safari bağlantıyı durdurur; izleme yalnızca sayfa açıkken sürer. Döndüğünüzde eksik mumlar otomatik tamamlanır.</p>
        ${field("universe_size", "İzlenen sembol sayısı (5–60)", st.universe_size)}
        ${field("watchlist", "Ek semboller (virgülle, ör. ARBUSDT, WLDUSDT)", st.watchlist.join(", "), 'inputmode="text" autocapitalize="characters"')}
        ${field("min_quote_volume_24h", "Asgari 24 sa hacim (USDT)", st.min_quote_volume_24h)}</fieldset>
      <fieldset><legend>Sinyal kalitesi</legend>
        ${field("score_threshold", "Teyit eşiği (0–100)", st.score_threshold)}${field("alert_threshold", "Bildirim eşiği (0–100)", st.alert_threshold)}
        ${field("min_net_rr", "Asgari net R/G", st.min_net_rr)}${field("max_spread_bps", "Azami spread (bps)", st.max_spread_bps)}
        ${field("min_depth_usdt", "Asgari derinlik ±%0,5 (USDT)", st.min_depth_usdt)}
        <div class="row">${Object.entries(STRAT).map(([k, v]) => tog("s_" + k, `${k} · ${v}`, st.strategies[k])).join("")}</div></fieldset>
      <fieldset><legend>Maliyet varsayımları</legend>${field("taker_pct", "Taker komisyonu %", st.fees.taker_pct)}${field("slippage_bps", "Kayma (bps)", st.slippage_bps)}</fieldset>
      <fieldset><legend>Bildirimler</legend>
        ${tog("n_inapp", "Uygulama içi uyarı", n.inapp)}${tog("n_sound", "Ses", n.sound)}${tog("n_system", "Sistem bildirimi (Ana Ekran uygulaması)", n.system)}
        ${field("cooldown_min", "Aynı parite/yön bekleme süresi (dk)", n.cooldown_min)}
        <p><button type="button" id="perm">Bildirimlere izin ver</button> <span class="muted small">Durum: ${esc({ granted: "izin verildi", denied: "reddedildi", default: "sorulmadı", unsupported: "bu tarayıcıda yok — Ana Ekran'a ekleyin" }[perm])}</span>
        <button type="button" id="test-alert">Test uyarısı</button></p>
        <p class="muted small">Telegram bu sürümde yok: bot anahtarı tarayıcıda tutulmamalıdır. Telegram için sunucu sürümünü kullanın.</p></fieldset>
      <fieldset><legend>Sanal portföy</legend>
        ${tog("p_enabled", "Uygun sinyallerde otomatik sanal pozisyon aç", p.enabled)}
        ${field("margin_pct", "İşlem başına marj %", p.margin_pct)}
        <label class="f"><span>Simülasyon kaldıracı</span><select id="leverage"><option value="1" ${p.leverage === 1 ? "selected" : ""}>1x</option><option value="2" ${p.leverage === 2 ? "selected" : ""}>2x</option></select></label>
        ${field("min_score", "Asgari kalite puanı", p.min_score)}${field("max_open", "Azami açık pozisyon", p.max_open)}</fieldset>
      <p class="actions"><button type="submit" class="primary">Kaydet</button> <span id="saved" role="status" class="muted"></span></p></form>
      <fieldset><legend>iPad / iPhone</legend><p class="small">Safari'de Paylaş → <b>Ana Ekrana Ekle</b>. Ana ekrandaki simgeden açınca tam ekran çalışır ve sistem bildirimleri açılabilir.</p></fieldset>
      <p><button id="wipe" class="danger">Tüm sinyal kayıtlarını sil</button></p>`;
  }
  function readSettings() {
    const v = (id) => $("#" + id).value.trim(), f = (id, lo, hi) => { const x = parseFloat(v(id).replace(",", ".")); if (!isFinite(x) || x < lo || x > hi) throw new Error(`${$("#" + id).closest("label").querySelector("span").textContent}: ${lo}–${hi} arası olmalı`); return x; };
    const c = (id) => $("#" + id).checked;
    const wl = v("watchlist").toUpperCase().split(/[\s,]+/).filter(Boolean);
    for (const s of wl) if (!/^[A-Z0-9\u3400-\u9fff]{2,24}$/.test(s)) throw new Error("Geçersiz sembol: " + s);
    return merge(settings, {
      universe_size: Math.round(f("universe_size", 5, 60)), watchlist: wl, min_quote_volume_24h: f("min_quote_volume_24h", 0, 1e11),
      score_threshold: f("score_threshold", 0, 100), alert_threshold: f("alert_threshold", 0, 100), min_net_rr: f("min_net_rr", 0, 10),
      max_spread_bps: f("max_spread_bps", 0.1, 100), min_depth_usdt: f("min_depth_usdt", 0, 1e9),
      strategies: Object.fromEntries(Object.keys(STRAT).map((k) => [k, c("s_" + k)])),
      fees: { ...settings.fees, taker_pct: f("taker_pct", 0, 1) }, slippage_bps: f("slippage_bps", 0, 100),
      notifications: { inapp: c("n_inapp"), sound: c("n_sound"), system: c("n_system"), cooldown_min: f("cooldown_min", 0, 1440) },
      paper: { ...settings.paper, enabled: c("p_enabled"), margin_pct: f("margin_pct", 0.1, 100), leverage: +$("#leverage").value === 2 ? 2 : 1, min_score: f("min_score", 0, 100), max_open: Math.round(f("max_open", 1, 20)) },
    });
  }

  function systemView() {
    const ev = [...S.evalMs].sort((a, b) => a - b), p50 = ev[ev.length >> 1], p95 = ev[Math.floor(ev.length * 0.95)];
    const ws = (w, name) => `<tr><td>${name}</td><td>${w.connected ? '<span class="up">bağlı</span>' : '<span class="down">bağlı değil</span>'}</td><td class="r num">${w.streams.length}</td><td class="r num">${w.msgs.toLocaleString("tr-TR")}</td><td class="r num">${w.reconnects}</td><td>${ago(w.last)}</td></tr>`;
    const stale = S.symbols.filter((s) => !S.quotes[s] || Date.now() - S.quotes[s].t > 15000);
    return `<h1>Durum</h1>
      ${S.restricted ? `<p class="err">Binance bu konumdan erişimi kısıtlıyor (HTTP 451). Uygulama sahte fiyat göstermez; erişimin mümkün olduğu bir ağdan açın.</p>` : ""}
      <div class="stats"><div><span>Ağ</span><b>${esc(NET.label)}</b></div><div><span>Isınan semboller</span><b class="num">${S.warm.size} / ${S.symbols.length}</b></div>
      <div><span>Son mum kapanışı</span><b>${clock(S.lastClose)}</b></div><div><span>Analiz süresi</span><b class="num">${isNum(p50) ? num(p50, 0) + " ms" : "—"}</b><small>p95 ${isNum(p95) ? num(p95, 0) : "—"} ms</small></div></div>
      <div class="scroll"><table class="tbl"><thead><tr><th>Akış</th><th>Durum</th><th class="r">Akış sayısı</th><th class="r">Mesaj</th><th class="r">Yeniden bağlanma</th><th>Son mesaj</th></tr></thead><tbody>${ws(wsMarket, "/market")}${ws(wsPublic, "/public")}</tbody></table></div>
      <dl class="kv"><dt>REST ağırlık (1 dk)</dt><dd class="num">${S.restWeight ?? "ölçülemedi"} / 2400</dd><dt>REST hataları</dt><dd class="num">${S.restErrors}</dd>
      <dt>Bayat fiyat (15 sn+)</dt><dd>${stale.length ? stale.map(base).map(esc).join(", ") : "yok"}</dd><dt>Saat farkı (Binance)</dt><dd class="num">${S.timeOffset} ms</dd>
      <dt>Elenen semboller</dt><dd class="num">${S.excluded}</dd><dt>Evren güncellemesi</dt><dd>${when(S.lastUniverse)}</dd><dt>Açık süre</dt><dd>${ago(S.started).replace(" önce", "")}</dd></dl>
      <p class="muted small">Tarayıcı sürümü: emir defteri derinliği Binance'in ilk 20 kademe akışından ölçülür (kapsanmayan bantlar "veri yok"); açık pozisyon (OI) ve saniyelik işlem akışı bileşenleri ölçülmez ve puandan çıkarılır. Telegram ve 7/24 izleme için sunucu sürümü gerekir.</p>`;
  }

  // ------------------------------------------------------------------ grafik
  let chart = null, cs = null, lines = {}, markersApi = null, priceLines = [];
  const IST = 3 * 3600; // Türkiye UTC+3 (yaz saati yok)
  function chartShell() {
    const opts = S.symbols.map((s) => `<option ${s === S.chartSym ? "selected" : ""}>${esc(s)}</option>`).join("");
    return `<h1>Grafik</h1><div class="chartbar"><select id="csym" aria-label="Sembol">${opts}</select>
      <div class="seg">${["1m", "5m", "15m", "1h"].map((tf) => `<button data-tf="${tf}" class="${tf === S.chartTf ? "on" : ""}">${tf}</button>`).join("")}</div>
      <span id="chead" class="num"></span></div><div id="chart"></div>
      <p class="muted small">EMA21 (mavi), EMA50 (turuncu), VWAP (gri, UTC gün başı). Kesik çizgiler: son sinyalin giriş / geçersizlik / engel seviyeleri. Saatler İstanbul.</p><div id="csigs"></div>`;
  }
  function updateChartHead() {
    const s = S.chartSym, q = S.quotes[s], sm = S.summary[s] || {};
    const el = $("#chead"); if (!el) return;
    el.innerHTML = `${price(q ? (q.a + q.b) / 2 : sm.close)} <span class="${tone(sm.chg_15m)}">${pct(sm.chg_15m)} 15dk</span> · RSI ${num(sm.rsi_1m, 0)} · ADX5m ${num(sm.adx_5m, 0)}${sm.patterns?.length ? " · " + sm.patterns.map(esc).join(", ") : ""}`;
    const live = S.live[s];
    if (cs && live && S.chartTf === "1m") cs.update({ time: live.t / 1000 + IST, open: live.o, high: live.h, low: live.l, close: live.c });
  }
  async function drawChart(rebuild) {
    const el = $("#chart"); if (!el || !window.LightweightCharts) return;
    const L = window.LightweightCharts;
    if (rebuild || !chart) {
      chart?.remove();
      const dark = true;
      chart = L.createChart(el, { autoSize: true, layout: { background: { color: "transparent" }, textColor: dark ? "#c9d1d9" : "#1f2328", attributionLogo: true },
        grid: { vertLines: { color: dark ? "#1d232b" : "#eef1f4" }, horzLines: { color: dark ? "#1d232b" : "#eef1f4" } }, timeScale: { timeVisible: true, secondsVisible: false }, rightPriceScale: { borderVisible: false } });
      cs = chart.addSeries(L.CandlestickSeries, { upColor: "#16a34a", downColor: "#dc2626", borderVisible: false, wickUpColor: "#16a34a", wickDownColor: "#dc2626" });
      lines = { ema21: chart.addSeries(L.LineSeries, { color: "#3b82f6", lineWidth: 1, priceLineVisible: false, lastValueVisible: false }),
        ema50: chart.addSeries(L.LineSeries, { color: "#f59e0b", lineWidth: 1, priceLineVisible: false, lastValueVisible: false }),
        vwap: chart.addSeries(L.LineSeries, { color: "#8b949e", lineWidth: 1, lineStyle: 2, priceLineVisible: false, lastValueVisible: false }) };
      markersApi = L.createSeriesMarkers(cs, []);
      priceLines = [];
    }
    const d = JSON.parse(await py("frames_for_chart", S.chartSym, S.chartTf, 300));
    if (!$("#chart")) return;
    cs.setData(d.candles.map((c) => ({ time: c.t / 1000 + IST, open: c.o, high: c.h, low: c.l, close: c.c })));
    for (const k of ["ema21", "ema50", "vwap"]) lines[k].setData((d[k] || []).map(([t, v]) => ({ time: t / 1000 + IST, value: v })));
    const sigs = signals.filter((s) => s.symbol === S.chartSym && s.setup_bar_ms !== undefined || s.symbol === S.chartSym).slice(0, 20);
    const t0 = d.candles[0]?.t || 0;
    const tfms = TF_MS[S.chartTf];
    markersApi.setMarkers(sigs.filter((s) => (s.confirmed || s.created) >= t0).map((s) => ({
      time: Math.floor((s.confirmed || s.created) / tfms) * tfms / 1000 - 60 + IST, position: s.direction === "LONG" ? "belowBar" : "aboveBar",
      color: s.state === "REJECTED" ? "#8b949e" : s.direction === "LONG" ? "#16a34a" : "#dc2626", shape: s.direction === "LONG" ? "arrowUp" : "arrowDown",
      text: `${s.strategy}${isNum(s.score) ? " " + Math.round(s.score) : ""}` })).sort((a, b) => a.time - b.time));
    for (const pl of priceLines) cs.removePriceLine(pl);
    priceLines = [];
    const last = sigs.find((s) => s.risk?.entry_price && ["CONFIRMED", "ALERTED"].includes(s.state));
    if (last) {
      const add = (p, color, title) => isNum(p) && priceLines.push(cs.createPriceLine({ price: p, color, lineWidth: 1, lineStyle: 2, axisLabelVisible: true, title }));
      add(last.risk.entry_price, "#3b82f6", "Giriş"); add(last.invalidation, "#dc2626", "Geçersizlik"); add(last.risk.obstacle, "#16a34a", last.risk.obstacle_label || "Engel");
    }
    updateChartHead();
    $("#csigs").innerHTML = sigs.filter((s) => s.score != null).slice(0, 5).map(sigCard).join("");
  }

  // ------------------------------------------------------------------ olaylar
  document.addEventListener("click", async (e) => {
    const t = e.target.closest("button, tr[data-s], a[data-chart]");
    if (!t) return;
    if (t.matches("tr[data-s]")) { S.chartSym = t.dataset.s; location.hash = "grafik"; return; }
    if (t.matches("a[data-chart]")) { S.chartSym = t.dataset.chart; if (view() === "grafik") drawChart(true); return; }
    if (t.dataset.tab) { S.sigTab = t.dataset.tab; render(); return; }
    if (t.dataset.tf) { S.chartTf = t.dataset.tf; document.querySelectorAll(".seg button").forEach((b) => b.classList.toggle("on", b === t)); drawChart(true); return; }
    if (t.dataset.close) { const p = paper.open.find((x) => x.id === t.dataset.close), q = p && S.quotes[p.symbol]; if (p && q) paperClose(p, q, "MANUAL"); render(); return; }
    if (t.id === "retry") return location.reload();
    if (t.id === "paper-reset") { if (t.dataset.sure) { paper = { balance: settings.paper.starting_balance, start: settings.paper.starting_balance, open: [], closed: [], reset_at: Date.now() }; persist(); render(); } else { t.dataset.sure = 1; t.textContent = "Emin misiniz? Tekrar dokunun"; } return; }
    if (t.id === "wipe") { if (t.dataset.sure) { signals = []; persist(); toast("Sinyal kayıtları silindi"); } else { t.dataset.sure = 1; t.textContent = "Emin misiniz? Tekrar dokunun"; } return; }
    if (t.id === "toggle-run") { S.running = !S.running; save("running", S.running); subscribe(); $("#main").innerHTML = ""; render(); return; }
    if (t.id === "perm") { try { await Notification.requestPermission(); } catch {} $("#main").innerHTML = ""; render(); return; }
    if (t.id === "test-alert") { alertUser({ key: "test", symbol: "TESTUSDT", direction: "LONG", name: "Test", score: 0, invalidation: 0, risk: {} }); return; }
    if (t.id === "wake") {
      try { S.wakeLock = await navigator.wakeLock.request("screen"); S.wake = true; S.wakeLock.addEventListener("release", () => { S.wake = false; }); } catch { toast("Bu cihaz ekranı açık tutmayı desteklemiyor"); }
      $("#main").innerHTML = ""; render(); return;
    }
  });
  document.addEventListener("submit", async (e) => {
    if (e.target.id !== "settings-form") return;
    e.preventDefault();
    try {
      const prev = settings, next = readSettings();
      settings = next; save("settings", settings); await pySettings();
      $("#saved").textContent = "Ayarlar kaydedildi.";
      if (prev.universe_size !== next.universe_size || prev.min_quote_volume_24h !== next.min_quote_volume_24h || prev.watchlist.join() !== next.watchlist.join()) {
        $("#saved").textContent = "Kaydedildi; izlenen semboller güncelleniyor…";
        setupUniverse().catch((x) => toast(x.message, "down"));
      }
    } catch (x) { $("#saved").textContent = x.message; }
  });
  document.addEventListener("change", (e) => { if (e.target.id === "csym") { S.chartSym = e.target.value; drawChart(true); } });
  addEventListener("hashchange", () => { $("#main").innerHTML = ""; chart?.remove(); chart = null; render(); scrollTo(0, 0); });
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState !== "visible") return;
    wsMarket.check(); wsPublic.check();
    if (S.wake && S.wakeLock?.released) navigator.wakeLock?.request("screen").then((l) => (S.wakeLock = l)).catch(() => {});
  });
  function renderToasts() {
    $("#toasts").innerHTML = S.toasts.map((t) => `<div class="toast ${t.kind}" role="status">${esc(t.text)}</div>`).join("");
  }

  // ------------------------------------------------------------------ başlatma
  async function boot() {
    try {
      if ("serviceWorker" in navigator) navigator.serviceWorker.register("sw.js").catch(() => {});
      render();
      await pyReady;
      await pySettings();
      await setupUniverse();
      S.phase = "live";
      $("#main").innerHTML = "";
      render();
    } catch (e) {
      S.phase = "error"; S.error = e.message; render();
    }
  }
  setInterval(() => {
    if (S.phase !== "live") return;
    wsMarket.check(); wsPublic.check();
    trackOutcomes(); paperTick();
    const v = view();
    if (v === "grafik") updateChartHead(); else if (v !== "ayarlar") render(); else renderShell();
    if (Date.now() - (S.lastUniverse || 0) > 60 * 60000) { S.lastUniverse = Date.now(); setupUniverse().catch(() => {}); }
  }, 1000);
  boot();
}
