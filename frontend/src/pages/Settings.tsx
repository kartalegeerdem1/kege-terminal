import { useEffect, useState } from "react";
import { useApi } from "../lib/hooks";
import { api } from "../lib/api";
import { dt, MODE_TR, setTimezone } from "../lib/format";
import { disablePush, enablePush, pushSupport } from "../lib/push";
import { Badge, Button, Card, ErrorBox, Field, inputCls, PageTitle, Toggle } from "../components/ui";

const W_TR: Record<string, string> = { structure: "Piyasa yapısı", volume: "Hacim teyidi", mtf: "Çoklu zaman dilimi", orderflow: "Emir akışı", context: "Piyasa bağlamı", liquidity: "Likidite ve spread", risk_reward: "Risk/getiri" };
const STRAT_TR: Record<string, string> = { A: "A · Hacim teyitli kırılım", B: "B · Kırılım sonrası retest", C: "C · Başarısız kırılım", D: "D · Likidite süpürmesi", E: "E · Geri çekilme sonrası devam", F: "F · Sıkışma sonrası genişleme" };

export default function SettingsPage() {
  const { data, error, reload } = useApi<any>("/settings");
  const [s, setS] = useState<any>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [dur, setDur] = useState("0");
  const [custom, setCustom] = useState(3);
  useEffect(() => { if (data) setS(structuredClone(data.settings)); }, [data]);
  if (!s) return <div className="text-sm text-dim">{error ?? "Yükleniyor…"}</div>;
  const up = (path: string, v: any) => setS((x: any) => {
    const n = structuredClone(x);
    const k = path.split(".");
    let o = n;
    for (const p of k.slice(0, -1)) o = o[p];
    o[k[k.length - 1]] = v;
    return n;
  });
  const flash = (m: string) => { setMsg(m); setErr(null); window.setTimeout(() => setMsg(null), 4000); };
  const save = async () => {
    try {
      const body = { ...s };
      delete body.mode; delete body.monitoring; delete body.always_include;
      await api("/settings", { method: "PUT", body });
      setTimezone(s.timezone);
      flash("Ayarlar kaydedildi."); reload();
    } catch (e: any) { setErr(e.message); }
  };
  const monitor = async (action: "start" | "stop") => {
    const h = dur === "custom" ? custom : Number(dur);
    try { await api("/monitor", { method: "POST", body: { action, duration_hours: action === "start" && h > 0 ? h : null } }); flash(action === "start" ? "İzleme başlatıldı." : "İzleme durduruldu."); reload(); }
    catch (e: any) { setErr(e.message); }
  };
  const setMode = async (mode: string) => {
    if (mode === "DEMO" && !confirm("DEMO modunda sentetik veri kullanılır ve gerçek piyasa izlenmez. Devam edilsin mi?")) return;
    try { await api("/mode", { method: "POST", body: { mode } }); flash(`Mod: ${MODE_TR[mode]}`); reload(); } catch (e: any) { setErr(e.message); }
  };
  const test = async (channel: string) => {
    try { const r = await api("/notifications/test", { method: "POST", body: { channel } }); r.result === "SENT" ? flash("Test bildirimi gönderildi.") : setErr(`Gönderilemedi: ${r.error ?? r.result}`); }
    catch (e: any) { setErr(e.message); }
  };
  const push = async (on: boolean) => {
    try { if (on) flash(await enablePush(data.vapid_public_key)); else { await disablePush(); flash("Bu cihazda Web Push kapatıldı."); } }
    catch (e: any) { setErr(e.message); }
  };
  const n = s.notifications, p = s.paper;
  const pushErr = pushSupport();
  return (
    <div className="space-y-4 pb-10">
      <PageTitle title="Ayarlar" right={<Button variant="primary" onClick={save}>Kaydet</Button>} />
      {msg && <div role="status" className="rounded-md border border-bull/40 bg-bull-soft px-3 py-2 text-sm text-bull">{msg}</div>}
      <ErrorBox error={err} />
      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Çalışma modu ve izleme">
          <div className="mb-3 flex flex-wrap gap-2">
            {["LIVE_MARKET_DATA", "PAPER_TRADING", "DEMO"].map((m) => (
              <Button key={m} variant={data.mode === m ? "primary" : "default"} onClick={() => setMode(m)}>{MODE_TR[m]}</Button>
            ))}
          </div>
          <p className="mb-3 text-xs text-dim">DEMO verisi gerçek verilerle karışmaz; sinyaller ve sanal portföy ayrı tutulur. Gerçek emir hiçbir modda gönderilmez.</p>
          <div className="mb-2 text-sm">Durum: {s.monitoring.running ? <Badge tone="bull">İzleniyor</Badge> : <Badge tone="bear">Durduruldu</Badge>}
            {s.monitoring.until && <span className="ml-2 text-xs text-muted">bitiş: {dt(s.monitoring.until)}</span>}</div>
          <div className="flex flex-wrap items-end gap-2">
            <Field label="Süre">
              <select className={inputCls} value={dur} onChange={(e) => setDur(e.target.value)}>
                <option value="0">Sürekli</option><option value="1">1 saat</option><option value="6">6 saat</option><option value="12">12 saat</option><option value="24">24 saat</option><option value="custom">Özel</option>
              </select>
            </Field>
            {dur === "custom" && <Field label="Saat"><input type="number" min={0.25} step={0.25} className={inputCls} value={custom} onChange={(e) => setCustom(+e.target.value)} /></Field>}
            <Button variant="primary" onClick={() => monitor("start")}>Başlat</Button>
            <Button variant="danger" onClick={() => monitor("stop")}>Durdur</Button>
          </div>
        </Card>
        <Card title="Bildirimler">
          <div className="mb-2 flex flex-wrap gap-2 text-xs">
            Telegram: {data.telegram_configured ? <Badge tone="bull">Yapılandırıldı</Badge> : <Badge tone="warn">Yapılandırılmadı (.env)</Badge>}
            Web Push: {data.webpush_configured ? <Badge tone="bull">Sunucu hazır</Badge> : <Badge tone="warn">VAPID anahtarı yok</Badge>}
          </div>
          <Toggle checked={n.telegram} onChange={(v) => up("notifications.telegram", v)} label="Telegram" />
          <Toggle checked={n.webpush} onChange={(v) => up("notifications.webpush", v)} label="Web Push" />
          <Toggle checked={n.inapp} onChange={(v) => up("notifications.inapp", v)} label="Uygulama içi" />
          <Toggle checked={n.sound} onChange={(v) => up("notifications.sound", v)} label="Uygulama içi ses" />
          <Toggle checked={n.invalidation} onChange={(v) => up("notifications.invalidation", v)} label="Geçersiz olma bildirimi" hint="Varsayılan kapalı" />
          <Toggle checked={n.expiration} onChange={(v) => up("notifications.expiration", v)} label="Süre dolma bildirimi" hint="Varsayılan kapalı" />
          <Field label="Aynı parite/yön için bekleme süresi (dk)"><input type="number" className={inputCls} value={n.cooldown_min} onChange={(e) => up("notifications.cooldown_min", +e.target.value)} /></Field>
          <div className="mt-3 flex flex-wrap gap-2">
            <Button onClick={() => test("telegram")}>Telegram testi</Button>
            <Button onClick={() => test("inapp")}>Uygulama içi test</Button>
            <Button onClick={() => test("webpush")}>Web Push testi</Button>
          </div>
          <div className="mt-3 border-t border-line pt-3">
            <div className="mb-2 text-sm">Bu cihaz için Web Push</div>
            {pushErr && <p className="mb-2 text-xs text-warn">{pushErr}</p>}
            <div className="flex gap-2">
              <Button variant="primary" disabled={!!pushErr || !data.webpush_configured} onClick={() => push(true)}>Bildirimlere izin ver</Button>
              <Button onClick={() => push(false)} disabled={!!pushErr}>Kapat</Button>
            </div>
          </div>
        </Card>
        <Card title="İzlenen evren">
          <Field label={`İzlenen sembol sayısı: ${s.universe_size}`} hint="10–100; BTC, ETH, SOL, DOT her zaman dahil">
            <input type="range" min={10} max={100} step={5} className="w-full" value={s.universe_size} onChange={(e) => up("universe_size", +e.target.value)} />
          </Field>
          <div className="mt-3"><Field label="Özel izleme listesi (evrene eklenir)" hint="Virgülle ayırın, örn. ARBUSDT, OPUSDT">
            <input className={inputCls} value={s.watchlist.join(", ")} onChange={(e) => up("watchlist", e.target.value.toUpperCase().split(/[ ,]+/).filter(Boolean))} />
          </Field></div>
          <div className="mt-3 grid grid-cols-2 gap-3">
            <Field label="Asgari 24 sa hacim (USDT)"><input type="number" className={inputCls} value={s.min_quote_volume_24h} onChange={(e) => up("min_quote_volume_24h", +e.target.value)} /></Field>
            <Field label="Azami spread (bps)"><input type="number" step="0.5" className={inputCls} value={s.max_spread_bps} onChange={(e) => up("max_spread_bps", +e.target.value)} /></Field>
            <Field label="Asgari derinlik ±%0,5 (USDT)"><input type="number" className={inputCls} value={s.min_depth_usdt} onChange={(e) => up("min_depth_usdt", +e.target.value)} /></Field>
            <Field label="Saat dilimi"><input className={inputCls} value={s.timezone} onChange={(e) => up("timezone", e.target.value)} /></Field>
          </div>
        </Card>
        <Card title="Sinyal kalitesi">
          <div className="grid grid-cols-2 gap-3">
            <Field label="Teyit eşiği (0–100)"><input type="number" className={inputCls} value={s.score_threshold} onChange={(e) => up("score_threshold", +e.target.value)} /></Field>
            <Field label="Bildirim eşiği (0–100)"><input type="number" className={inputCls} value={s.alert_threshold} onChange={(e) => up("alert_threshold", +e.target.value)} /></Field>
            <Field label="Asgari net R/G"><input type="number" step="0.1" className={inputCls} value={s.min_net_rr} onChange={(e) => up("min_net_rr", +e.target.value)} /></Field>
            <Field label="Azami veri yaşı (sn)"><input type="number" className={inputCls} value={s.max_data_age_s} onChange={(e) => up("max_data_age_s", +e.target.value)} /></Field>
            <Field label="Bildirim geçerliliği (sn)"><input type="number" className={inputCls} value={s.alert_expiry_s} onChange={(e) => up("alert_expiry_s", +e.target.value)} /></Field>
            <Field label="Teyitten sonra azami hareket (ATR)"><input type="number" step="0.1" className={inputCls} value={s.max_move_since_confirm_atr} onChange={(e) => up("max_move_since_confirm_atr", +e.target.value)} /></Field>
          </div>
          <p className="my-3 text-xs text-dim">Puan sezgiseldir, kazanma olasılığı değildir. Eşikleri yalnızca daha fazla bildirim almak için düşürmeyin.</p>
          <div className="space-y-1">{Object.keys(W_TR).map((k) => (
            <div key={k} className="flex items-center gap-2 text-sm"><span className="w-40 text-muted">{W_TR[k]}</span>
              <input type="number" aria-label={W_TR[k]} className={inputCls + " max-w-20"} value={s.score_weights[k]} onChange={(e) => up(`score_weights.${k}`, +e.target.value)} /></div>
          ))}</div>
        </Card>
        <Card title="Stratejiler">
          {Object.keys(STRAT_TR).map((k) => <Toggle key={k} checked={s.strategies[k]} onChange={(v) => up(`strategies.${k}`, v)} label={STRAT_TR[k]} />)}
        </Card>
        <Card title="Risk ve maliyet varsayımları">
          <div className="grid grid-cols-2 gap-3">
            <Field label="Maker komisyonu %"><input type="number" step="0.005" className={inputCls} value={s.fees.maker_pct} onChange={(e) => up("fees.maker_pct", +e.target.value)} /></Field>
            <Field label="Taker komisyonu %"><input type="number" step="0.005" className={inputCls} value={s.fees.taker_pct} onChange={(e) => up("fees.taker_pct", +e.target.value)} /></Field>
            <Field label="Varsayılan kayma (bps)" hint="Defter derinliği ölçülemezse"><input type="number" step="0.5" className={inputCls} value={s.slippage_bps} onChange={(e) => up("slippage_bps", +e.target.value)} /></Field>
          </div>
          <p className="mt-2 text-xs text-dim">Bunlar varsayımdır; gerçek komisyon oranlarınız farklı olabilir.</p>
        </Card>
        <Card title="Sanal portföy">
          <Toggle checked={p.enabled} onChange={(v) => up("paper.enabled", v)} label="Uygun sinyallerde otomatik sanal pozisyon aç" />
          <div className="grid grid-cols-2 gap-3">
            <Field label="Başlangıç bakiyesi (sanal USDT)"><input type="number" className={inputCls} value={p.starting_balance} onChange={(e) => up("paper.starting_balance", +e.target.value)} /></Field>
            <Field label="İşlem başına marj %"><input type="number" className={inputCls} value={p.margin_pct} onChange={(e) => up("paper.margin_pct", +e.target.value)} /></Field>
            <Field label="Simülasyon kaldıracı" hint="1x muhafazakâr varsayılan; hiçbir kaldıraç güvenli değildir">
              <select className={inputCls} value={p.leverage} onChange={(e) => up("paper.leverage", +e.target.value)}><option value={1}>1x</option><option value={2}>2x</option></select>
            </Field>
            <Field label="Giriş/çıkış gecikmesi (ms)"><input type="number" className={inputCls} value={p.latency_ms} onChange={(e) => up("paper.latency_ms", +e.target.value)} /></Field>
            <Field label="Asgari kalite puanı"><input type="number" className={inputCls} value={p.min_score} onChange={(e) => up("paper.min_score", +e.target.value)} /></Field>
            <Field label="Azami açık pozisyon"><input type="number" className={inputCls} value={p.max_open} onChange={(e) => up("paper.max_open", +e.target.value)} /></Field>
          </div>
        </Card>
        <Card title="iPhone / iPad Ana Ekran'a ekleme">
          <ol className="list-decimal space-y-1 pl-5 text-sm text-muted">
            <li>Siteyi Safari'de HTTPS adresiyle açın.</li>
            <li>Paylaş düğmesine (kare ve yukarı ok) dokunun.</li>
            <li>"Ana Ekrana Ekle"yi seçin, adı "KEGE" bırakıp "Ekle"ye dokunun.</li>
            <li>Ana Ekran'daki KEGE simgesinden açın ve giriş yapın.</li>
            <li>Bu sayfada "Bildirimlere izin ver"e dokunun (iOS/iPadOS 16.4+ gerekir).</li>
          </ol>
          <p className="mt-2 text-xs text-dim">Tarama sunucuda çalışır; telefon veya iPad kapalıyken de sürer. Bildirimler için sunucunun sürekli açık olması gerekir.</p>
        </Card>
      </div>
    </div>
  );
}
