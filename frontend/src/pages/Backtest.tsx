import { useMemo, useState } from "react";
import { useApi } from "../lib/hooks";
import { api } from "../lib/api";
import { dt, num, pct, usd } from "../lib/format";
import { C, SeriesChart } from "../components/charts";
import { Badge, Button, Card, cx, Empty, ErrorBox, Field, inputCls, PageTitle, Stat, Table, td, th, Toggle } from "../components/ui";

const iso = (d: Date) => d.toISOString().slice(0, 10);
const daysAgo = (n: number) => { const d = new Date(); d.setUTCDate(d.getUTCDate() - n); return iso(d); };
const SEG_TR: Record<string, string> = { train: "Eğitim (%60)", validation: "Doğrulama (%20)", out_of_sample: "Örneklem dışı (%20)" };

export default function Backtest() {
  const [f, setF] = useState({
    symbols: "BTCUSDT", strategies: ["A", "B", "C", "D", "E", "F"], start: daysAgo(7), end: daysAgo(1), holding_min: 10, capital: 10000,
    margin_pct: 10, taker_pct: 0.05, slippage_bps: 2, spread_bps: 1, score_threshold: 70, min_net_rr: 1.0, optimize_threshold: false,
  });
  const [err, setErr] = useState<string | null>(null);
  const [sel, setSel] = useState<number | null>(null);
  const list = useApi<any>("/backtest", 3000);
  const run = useApi<any>(sel ? `/backtest/${sel}` : null, 3000, [sel]);
  const set = (k: string, v: any) => setF((x) => ({ ...x, [k]: v }));
  const submit = async () => {
    setErr(null);
    try {
      const r = await api("/backtest", { method: "POST", body: { ...f, symbols: f.symbols.split(/[ ,]+/).filter(Boolean) } });
      setSel(r.id);
      list.reload();
    } catch (e: any) { setErr(e.message); }
  };
  const res = run.data?.results;
  return (
    <div className="space-y-4">
      <PageTitle title="Backtest" sub="Geçmiş Binance verisiyle, canlı tarayıcıyla aynı strateji kodu. Geçmiş sonuçlar geleceği garanti etmez." />
      <Card title="Test ayarları">
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <Field label="Pariteler (en fazla 5)" hint="Örn. BTCUSDT, ETHUSDT"><input className={inputCls} value={f.symbols} onChange={(e) => set("symbols", e.target.value.toUpperCase())} /></Field>
          <Field label="Başlangıç (UTC)"><input type="date" className={inputCls} value={f.start} onChange={(e) => set("start", e.target.value)} /></Field>
          <Field label="Bitiş (UTC)"><input type="date" className={inputCls} value={f.end} onChange={(e) => set("end", e.target.value)} /></Field>
          <Field label="Hazır aralık">
            <div className="flex gap-1">{[7, 30, 90, 180].map((n) => <Button key={n} onClick={() => setF((x) => ({ ...x, start: daysAgo(n), end: daysAgo(1) }))}>{n} g</Button>)}</div>
          </Field>
          <Field label="Elde tutma (dk)"><input type="number" className={inputCls} value={f.holding_min} min={1} max={60} onChange={(e) => set("holding_min", +e.target.value)} /></Field>
          <Field label="Varsayımsal sermaye (USDT)"><input type="number" className={inputCls} value={f.capital} onChange={(e) => set("capital", +e.target.value)} /></Field>
          <Field label="İşlem başına marj %"><input type="number" className={inputCls} value={f.margin_pct} onChange={(e) => set("margin_pct", +e.target.value)} /></Field>
          <Field label="Taker komisyonu %" hint="Varsayımdır, gerçek oranınız değildir"><input type="number" step="0.01" className={inputCls} value={f.taker_pct} onChange={(e) => set("taker_pct", +e.target.value)} /></Field>
          <Field label="Kayma (bps, tek yön)"><input type="number" step="0.5" className={inputCls} value={f.slippage_bps} onChange={(e) => set("slippage_bps", +e.target.value)} /></Field>
          <Field label="Varsayılan spread (bps)"><input type="number" step="0.5" className={inputCls} value={f.spread_bps} onChange={(e) => set("spread_bps", +e.target.value)} /></Field>
          <Field label="Kalite eşiği"><input type="number" className={inputCls} value={f.score_threshold} onChange={(e) => set("score_threshold", +e.target.value)} /></Field>
          <Field label="Asgari net R/G"><input type="number" step="0.1" className={inputCls} value={f.min_net_rr} onChange={(e) => set("min_net_rr", +e.target.value)} /></Field>
        </div>
        <div className="mt-3 flex flex-wrap gap-2">
          {["A", "B", "C", "D", "E", "F"].map((s) => (
            <button key={s} onClick={() => set("strategies", f.strategies.includes(s) ? f.strategies.filter((x) => x !== s) : [...f.strategies, s])}
              className={cx("min-h-9 rounded border px-3 text-sm", f.strategies.includes(s) ? "border-accent/50 text-fg" : "border-line text-dim")}>Strateji {s}</button>
          ))}
        </div>
        <div className="mt-2 max-w-md"><Toggle checked={f.optimize_threshold} onChange={(v) => set("optimize_threshold", v)} label="Eşiği yalnızca eğitim döneminde seç" hint="Doğrulama ve örneklem dışı sonuçlar bağımsız raporlanır" /></div>
        <ErrorBox error={err} />
        <div className="mt-3"><Button variant="primary" onClick={submit}>Testi başlat</Button></div>
      </Card>
      <Card title="Geçmiş testler" pad={false}>
        {!list.data?.items?.length ? <Empty>Henüz test yok.</Empty> : (
          <Table><thead><tr>{["#", "Durum", "Pariteler", "Aralık", "Sinyal", "Net ort.", "Oluşturma"].map((h) => <th key={h} className={th}>{h}</th>)}</tr></thead>
            <tbody>{list.data.items.map((r: any) => (
              <tr key={r.id} onClick={() => setSel(r.id)} className={cx("cursor-pointer hover:bg-surface-2", sel === r.id && "bg-surface-2")}>
                <td className={td}>{r.id}</td>
                <td className={td}><Badge tone={r.status === "DONE" ? "bull" : r.status === "FAILED" ? "bear" : "warn"}>{r.status === "RUNNING" ? `${Math.round(r.progress * 100)}%` : r.status}</Badge></td>
                <td className={td}>{r.params.symbols.join(", ")}</td><td className={td}>{r.params.start} → {r.params.end}</td>
                <td className={td}>{r.summary?.count ?? "—"}</td><td className={td}>{pct(r.summary?.avg_return_pct, 3)}</td><td className={td}>{dt(r.created_at)}</td>
              </tr>))}</tbody></Table>
        )}
      </Card>
      {run.data && run.data.status !== "DONE" && <Card><div className="text-sm text-muted">Durum: {run.data.status} · {run.data.message} · %{Math.round((run.data.progress ?? 0) * 100)}</div></Card>}
      {res && <Results id={sel!} res={res} />}
    </div>
  );
}

function Results({ id, res }: { id: number; res: any }) {
  const s = res.summary;
  const eq = useMemo(() => [
    { name: "1x", color: C.accent, data: res.equity_1x.curve.map((p: any) => ({ t: p.t, v: p.equity })) },
    { name: "2x", color: C.warn, data: res.equity_2x.curve.map((p: any) => ({ t: p.t, v: p.equity })) },
  ], [res]);
  const Group = ({ title, g }: { title: string; g: Record<string, any> }) => (
    <Card title={title} pad={false}>
      <Table><thead><tr>{["Grup", "Sinyal", "Kazanç %", "Ort. net", "Kâr faktörü", "Maks. ardışık kayıp"].map((h) => <th key={h} className={th}>{h}</th>)}</tr></thead>
        <tbody>{Object.entries<any>(g).map(([k, v]) => (
          <tr key={k}><td className={td}>{k}</td><td className={td}>{v.count}</td><td className={td}>{pct(v.win_rate, 1, false)}</td><td className={td}>{pct(v.avg_return_pct, 3)}</td><td className={td}>{num(v.profit_factor)}</td><td className={td}>{v.max_consecutive_losses ?? "—"}</td></tr>))}</tbody></Table>
    </Card>
  );
  return (
    <div className="space-y-3">
      <Card title={`Sonuçlar #${id}`} right={<a className="text-xs text-accent" href={`/api/backtest/${id}/csv`}>CSV indir</a>}>
        {!s?.count ? <Empty>Bu ayarlarla sinyal oluşmadı.</Empty> : (
          <div className="grid grid-cols-2 gap-4 md:grid-cols-4 xl:grid-cols-6">
            <Stat label="Sinyal" value={s.count} sub={s.small_sample_warning ? "Küçük örneklem!" : `${s.ambiguous} belirsiz`} />
            <Stat label="Kazanan / kaybeden" value={`${s.wins} / ${s.losses}`} />
            <Stat label="Kazanma oranı" value={pct(s.win_rate, 1, false)} sub={`%95 GA ${num(s.win_rate_ci95[0], 0)}–${num(s.win_rate_ci95[1], 0)}`} />
            <Stat label="Ort. net getiri" value={pct(s.avg_return_pct, 3)} sub={`GA ${num(s.avg_return_ci95?.[0], 3)}…${num(s.avg_return_ci95?.[1], 3)}`} />
            <Stat label="Medyan" value={pct(s.median_return_pct, 3)} />
            <Stat label="Kâr faktörü" value={num(s.profit_factor)} />
            <Stat label="Beklenen değer" value={pct(s.expectancy_pct, 3)} sub="işlem başına, maliyet sonrası" />
            <Stat label="Maks. düşüş 1x" value={pct(res.equity_1x.max_drawdown_pct)} sub={`2x: ${pct(res.equity_2x.max_drawdown_pct)}`} />
            <Stat label="Maks. ardışık kayıp" value={s.max_consecutive_losses} />
            <Stat label="Ort. süre" value={`${num(s.avg_holding_min, 1)} dk`} />
            <Stat label="Ort. MFE / MAE" value={`${pct(s.avg_mfe_pct)} / ${pct(s.avg_mae_pct)}`} />
            <Stat label="Sermaye 1x / 2x" value={usd(res.equity_1x.final, 0)} sub={usd(res.equity_2x.final, 0)} />
          </div>
        )}
        <p className="mt-3 text-xs text-dim">Kullanılan eşik: {res.threshold_used}{res.optimization ? ` (${res.optimization.selected_on})` : ""}. Brüt ort.: {pct(res.summary_gross?.avg_return_pct, 3)}</p>
      </Card>
      {res.equity_1x.curve.length > 0 && <Card title="Sermaye eğrisi (1x mavi, 2x turuncu)"><SeriesChart series={eq} height={260} /></Card>}
      <Card title="Kronolojik bölümler" pad={false}>
        <Table><thead><tr>{["Bölüm", "Sinyal", "Kazanma %", "Ort. net", "Kâr faktörü", "Not"].map((h) => <th key={h} className={th}>{h}</th>)}</tr></thead>
          <tbody>{Object.entries<any>(res.segments).map(([k, v]) => (
            <tr key={k}><td className={td}>{SEG_TR[k]}</td><td className={td}>{v.count}</td><td className={td}>{pct(v.win_rate, 1, false)}</td><td className={td}>{pct(v.avg_return_pct, 3)}</td><td className={td}>{num(v.profit_factor)}</td><td className={td}>{v.small_sample_warning ? "Küçük örneklem" : ""}</td></tr>))}</tbody></Table>
      </Card>
      <Card title="Ufuk analizi (brüt, girişe göre)" pad={false}>
        <Table><thead><tr>{["Süre", "Sayı", "Ort. brüt", "Pozitif %"].map((h) => <th key={h} className={th}>{h}</th>)}</tr></thead>
          <tbody>{Object.entries<any>(res.horizons).map(([k, v]) => (
            <tr key={k}><td className={td}>{k} dk</td><td className={td}>{v.count}</td><td className={td}>{pct(v.avg_gross_pct, 3)}</td><td className={td}>{pct(v.positive_pct, 1, false)}</td></tr>))}</tbody></Table>
      </Card>
      <div className="grid gap-3 lg:grid-cols-2">
        <Group title="Stratejiye göre" g={res.by_strategy} />
        <Group title="Pariteye göre" g={res.by_symbol} />
        <Group title="Günün saatine göre (İstanbul)" g={res.by_hour} />
        <Group title="Yöne göre" g={res.by_direction} />
      </div>
      <Card title="Notlar ve veri kaynakları">
        <ul className="list-disc space-y-1 pl-4 text-xs text-muted">{res.notes.map((n: string) => <li key={n}>{n}</li>)}</ul>
        {res.rejected_reasons && <p className="mt-2 text-xs text-dim">Red sayıları: {Object.entries(res.rejected_reasons).map(([k, v]) => `${k}: ${v}`).join(", ")}</p>}
        {res.data_sources && <details className="mt-2 text-xs text-dim"><summary>Veri günlüğü</summary><pre className="whitespace-pre-wrap">{res.data_sources.join("\n")}</pre></details>}
      </Card>
    </div>
  );
}
