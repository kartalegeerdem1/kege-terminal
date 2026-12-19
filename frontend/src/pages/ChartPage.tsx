import { useMemo, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";
import type { SeriesMarker, Time } from "lightweight-charts";
import { useApi } from "../lib/hooks";
import { useLive } from "../lib/live";
import { compact, DIR_TR, dt, num, pct, price, signColor, STATE_TR } from "../lib/format";
import { C, CandleChart, type Level } from "../components/charts";
import { Badge, Card, cx, DirBadge, Empty, ErrorBox, inputCls, ScoreBadge } from "../components/ui";

const TFS = ["1m", "3m", "5m", "15m", "1h"] as const;
const OVS: [string, string][] = [["ema9", "EMA 9"], ["ema21", "EMA 21"], ["ema50", "EMA 50"], ["ema200", "EMA 200"], ["vwap", "VWAP"]];

export default function ChartPage() {
  const { symbol: sp } = useParams();
  const [qs] = useSearchParams();
  const nav = useNavigate();
  const { rows } = useLive();
  const symbol = (sp ?? "BTCUSDT").toUpperCase();
  const sid = qs.get("sinyal");
  const [tf, setTf] = useState<(typeof TFS)[number]>("1m");
  const [show, setShow] = useState<Record<string, boolean>>({ ema9: false, ema21: true, ema50: true, ema200: false, vwap: true });
  const [showSR, setShowSR] = useState(true);
  const candles = useApi<any>(`/candles/${symbol}?tf=${tf}&limit=500`, 4000);
  const detail = useApi<any>(`/market/${symbol}`, 2000);
  const book = useApi<any>(`/orderbook/${symbol}?levels=15`, 2000);
  const sigs = useApi<any>(`/signals?tab=confirmed&symbol=${symbol}&limit=30`, 15000);
  const done = useApi<any>(`/signals?tab=completed&symbol=${symbol}&limit=30`, 30000);
  const sel = useApi<any>(sid ? `/signals/${sid}` : null);

  const cs = useMemo(() => {
    if (!candles.data) return [];
    const arr = [...candles.data.candles];
    if (candles.data.live) arr.push(candles.data.live);
    return arr;
  }, [candles.data]);

  const markers = useMemo<SeriesMarker<Time>[]>(() => {
    const all = [...(sigs.data?.items ?? []), ...(done.data?.items ?? [])];
    if (sel.data && !all.some((x) => x.id === sel.data.id)) all.push(sel.data);
    const t0 = cs[0]?.t ?? 0;
    const size = { "1m": 60e3, "3m": 180e3, "5m": 300e3, "15m": 900e3, "1h": 3600e3 }[tf];
    return all.filter((s) => s.confirmed_at && new Date(s.confirmed_at + (s.confirmed_at.endsWith("Z") ? "" : "Z")).getTime() >= t0).map((s) => {
      const t = new Date(s.confirmed_at + (s.confirmed_at.endsWith("Z") || s.confirmed_at.includes("+") ? "" : "Z")).getTime();
      const b = Math.floor((t - 60_000) / size) * size;
      return { time: (b / 1000) as Time, position: s.direction === "LONG" ? "belowBar" : "aboveBar", color: s.direction === "LONG" ? C.bull : C.bear,
        shape: s.direction === "LONG" ? "arrowUp" : "arrowDown", text: `${s.strategy} ${Math.round(s.score ?? 0)}` } as SeriesMarker<Time>;
    });
  }, [sigs.data, done.data, sel.data, cs, tf]);

  const levels = useMemo<Level[]>(() => {
    const out: Level[] = [];
    if (showSR && candles.data?.swings) {
      const last = cs[cs.length - 1]?.c ?? 0;
      const hs = candles.data.swings.filter((s: any) => s.kind === "H" && s.price > last).sort((a: any, b: any) => a.price - b.price).slice(0, 2);
      const ls = candles.data.swings.filter((s: any) => s.kind === "L" && s.price < last).sort((a: any, b: any) => b.price - a.price).slice(0, 2);
      hs.forEach((s: any) => out.push({ price: s.price, color: "rgba(239,68,68,0.55)", title: "Direnç", dashed: true }));
      ls.forEach((s: any) => out.push({ price: s.price, color: "rgba(16,185,129,0.55)", title: "Destek", dashed: true }));
    }
    for (const s of detail.data?.setups ?? []) {
      out.push({ price: s.level, color: C.accent, title: `${s.strategy} seviye`, dashed: true });
      out.push({ price: s.invalidation, color: C.warn, title: `${s.strategy} geçersizlik` });
    }
    const S = sel.data;
    if (S?.risk?.invalidation) out.push({ price: S.risk.invalidation, color: C.warn, title: "Geçersizlik" });
    if (S?.risk?.obstacle) out.push({ price: S.risk.obstacle, color: C.muted, title: "Teknik engel", dashed: true });
    return out;
  }, [candles.data, detail.data, sel.data, showSR, cs]);

  const a = detail.data?.analysis;
  const t1 = a?.tf?.[tf] ?? {};
  const flow = detail.data?.flow;
  const bk = detail.data?.book;
  const S = sel.data;
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <select aria-label="Sembol" className={cx(inputCls, "w-40")} value={symbol} onChange={(e) => nav(`/grafik/${e.target.value}`)}>
          {(rows.length ? rows.map((r) => r.symbol) : [symbol]).sort().map((s) => <option key={s}>{s}</option>)}
        </select>
        <div className="flex rounded-md border border-line-strong" role="group" aria-label="Zaman dilimi">
          {TFS.map((x) => (
            <button key={x} onClick={() => setTf(x)} className={cx("min-h-9 min-w-11 px-2 text-sm", tf === x ? "bg-surface-2 text-fg" : "text-muted")}>{x}</button>
          ))}
        </div>
        <div className="flex flex-wrap gap-1">
          {OVS.map(([k, l]) => (
            <button key={k} onClick={() => setShow((s) => ({ ...s, [k]: !s[k] }))} className={cx("min-h-9 rounded border px-2 text-xs", show[k] ? "border-accent/50 text-fg" : "border-line text-dim")}>{l}</button>
          ))}
          <button onClick={() => setShowSR(!showSR)} className={cx("min-h-9 rounded border px-2 text-xs", showSR ? "border-accent/50 text-fg" : "border-line text-dim")}>Destek/Direnç</button>
        </div>
        <span className="num ml-auto text-lg font-semibold">{price(rows.find((r) => r.symbol === symbol)?.price)}</span>
      </div>
      <ErrorBox error={candles.error} />
      <div className="grid gap-3 xl:grid-cols-[1fr_340px]">
        <div className="h-[52vh] min-h-[320px] rounded-lg border border-line bg-surface p-1 md:h-[60vh]">
          {cs.length ? <CandleChart candles={cs} overlays={candles.data?.overlays ?? {}} markers={markers} levels={levels} show={show} /> : <Empty>Mum verisi yok.</Empty>}
        </div>
        <div className="space-y-3">
          {S && (
            <Card title="Seçili teknik senaryo">
              <div className="mb-2 flex flex-wrap items-center gap-2"><DirBadge dir={S.direction} /><ScoreBadge score={S.score} /><Badge>{STATE_TR[S.state]}</Badge></div>
              <div className="text-sm font-medium">{S.strategy_name}</div>
              <ul className="mt-2 list-disc space-y-0.5 pl-4 text-xs text-muted">{(S.evidence ?? []).map((e: string, i: number) => <li key={i}>{e}</li>)}</ul>
              <dl className="num mt-2 grid grid-cols-2 gap-x-3 gap-y-1 text-xs">
                <dt className="text-dim">Gözlem fiyatı</dt><dd>{price(S.observed_price)}</dd>
                <dt className="text-dim">Geçersizlik</dt><dd className="text-warn">{price(S.risk?.invalidation)}</dd>
                <dt className="text-dim">Teknik engel</dt><dd>{price(S.risk?.obstacle)} <span className="text-dim">{S.risk?.obstacle_label}</span></dd>
                <dt className="text-dim">Net R/G</dt><dd>{num(S.risk?.net_rr)}</dd>
                <dt className="text-dim">Teyit</dt><dd>{dt(S.confirmed_at)}</dd>
              </dl>
            </Card>
          )}
          <Card title={`Analiz (${tf})`}>
            {!a ? <Empty>Analiz bekleniyor…</Empty> : (
              <dl className="num grid grid-cols-2 gap-x-3 gap-y-1 text-xs">
                <dt className="text-dim">Trend</dt><dd className={t1.trend === "UP" ? "text-bull" : t1.trend === "DOWN" ? "text-bear" : ""}>{DIR_TR[t1.trend] ?? "—"}</dd>
                <dt className="text-dim">Yapı (HH/HL)</dt><dd>{DIR_TR[t1.structure_trend] ?? "—"}</dd>
                <dt className="text-dim">RSI 14</dt><dd>{num(t1.rsi, 1)}</dd>
                <dt className="text-dim">MACD hist.</dt><dd className={signColor(t1.macd_hist)}>{num(t1.macd_hist, 5)}</dd>
                <dt className="text-dim">ADX 14</dt><dd>{num(t1.adx, 1)}</dd>
                <dt className="text-dim">ATR 14</dt><dd>{price(t1.atr)} ({pct(t1.atr_pct, 3, false)})</dd>
                <dt className="text-dim">Bollinger gen. sırası</dt><dd>{pct(t1.bb_width_rank, 0, false)}</dd>
                <dt className="text-dim">Volatilite yüzdelik</dt><dd>{pct(t1.vol_rank, 0, false)}</dd>
                <dt className="text-dim">Göreli hacim (3/20)</dt><dd>{t1.rv == null ? "—" : num(t1.rv) + "x"}</dd>
                <dt className="text-dim">Taker alış (3 mum)</dt><dd>{pct(t1.taker_buy_ratio3 == null ? null : t1.taker_buy_ratio3 * 100, 0, false)}</dd>
                <dt className="text-dim">ROC 10</dt><dd className={signColor(t1.roc)}>{pct(t1.roc)}</dd>
                <dt className="text-dim">BTC korelasyonu</dt><dd>{num(a.relative?.corr_btc)}</dd>
                <dt className="text-dim">BTC'ye göre güç (15 dk)</dt><dd className={signColor(a.relative?.rs_btc_15m)}>{pct(a.relative?.rs_btc_15m)}</dd>
                <dt className="text-dim">Formasyon</dt><dd>{a.patterns?.join(", ") || "—"}</dd>
              </dl>
            )}
          </Card>
          <Card title="Gelişen kurulumlar">
            {!detail.data?.setups?.length ? <Empty>Bu sembolde aktif kurulum yok.</Empty> : detail.data.setups.map((s: any, i: number) => (
              <div key={i} className="mb-2 rounded border border-line p-2 text-xs">
                <div className="mb-1 flex items-center gap-2"><DirBadge dir={s.direction} /><span className="font-medium">Strateji {s.strategy}</span><span className="text-dim">{STATE_TR[s.state]} · {s.bars_waited} mum</span></div>
                <ul className="list-disc pl-4 text-muted">{s.evidence.map((e: string, k: number) => <li key={k}>{e}</li>)}</ul>
                <div className="num mt-1 text-dim">Seviye {price(s.level)} · Geçersizlik {price(s.invalidation)}</div>
              </div>
            ))}
          </Card>
        </div>
      </div>
      <div className="grid gap-3 md:grid-cols-2">
        <Card title="Alış / satış baskısı (agresif emirler)">
          {!flow ? <Empty>Veri yok</Empty> : (
            <div className="space-y-3 text-xs">
              {[["Son 60 sn", flow.buy_60s, flow.sell_60s, flow.imbalance_60s], ["Son 5 dk", flow.buy_5m, flow.sell_5m, flow.imbalance_5m]].map(([l, b, s, im]: any) => {
                const tot = (b ?? 0) + (s ?? 0);
                return (
                  <div key={l}>
                    <div className="mb-1 flex justify-between"><span className="text-muted">{l}</span><span className={signColor(im)}>Dengesizlik {pct(im == null ? null : im * 100, 0)}</span></div>
                    <div className="flex h-2 overflow-hidden rounded bg-surface-2">
                      <div className="bg-bull" style={{ width: tot ? `${(b / tot) * 100}%` : "0%" }} />
                      <div className="bg-bear" style={{ width: tot ? `${(s / tot) * 100}%` : "0%" }} />
                    </div>
                    <div className="num mt-0.5 flex justify-between text-dim"><span>Alış {compact(b)} USDT</span><span>Satış {compact(s)} USDT</span></div>
                  </div>
                );
              })}
              <dl className="num grid grid-cols-2 gap-1">
                <dt className="text-dim">Fonlama</dt><dd>{pct(detail.data.funding_rate == null ? null : detail.data.funding_rate * 100, 4)}</dd>
                <dt className="text-dim">Açık pozisyon değ. 15 dk</dt><dd className={signColor(detail.data.oi_chg_15m)}>{pct(detail.data.oi_chg_15m)}</dd>
              </dl>
            </div>
          )}
        </Card>
        <Card title="Emir defteri ve likidite">
          {!bk?.available ? <Empty>{bk?.reason ?? "Emir defteri verisi yok"} — ölçüm yapılmadı.</Empty> : (
            <div className="grid grid-cols-2 gap-3 text-xs">
              <div className="num">
                {(book.data?.asks ?? []).slice(0, 8).reverse().map(([p, q]: number[]) => <Lvl key={p} p={p} q={q} side="a" max={maxQ(book.data)} />)}
                <div className="my-1 border-t border-line pt-1 text-center text-dim">Spread {num(bk.spread_bps, 2)} bps</div>
                {(book.data?.bids ?? []).slice(0, 8).map(([p, q]: number[]) => <Lvl key={p} p={p} q={q} side="b" max={maxQ(book.data)} />)}
              </div>
              <dl className="num space-y-1">
                {["0.1", "0.25", "0.5"].map((b) => (
                  <div key={b}><dt className="text-dim">±%{b.replace(".", ",")} derinlik</dt>
                    <dd>{bk.bid_depth[b] == null ? "Ölçülemiyor" : <><span className="text-bull">{compact(bk.bid_depth[b])}</span> / <span className="text-bear">{compact(bk.ask_depth[b])}</span> <span className={signColor(bk.imbalance[b])}>({pct(bk.imbalance[b] * 100, 0)})</span></>}</dd></div>
                ))}
                <div><dt className="text-dim">Tahmini kayma (10.000 USDT alış)</dt><dd>{detail.data?.slippage_bps?.["10000"]?.buy == null ? "Ölçülemiyor" : num(detail.data.slippage_bps["10000"].buy, 2) + " bps"}</dd></div>
                <div><dt className="text-dim">Likidite değişimi (10 sn)</dt><dd className={(detail.data?.liquidity_drop_10s_pct ?? 0) > 40 ? "text-bear" : ""}>{detail.data?.liquidity_drop_10s_pct == null ? "—" : pct(-detail.data.liquidity_drop_10s_pct)}</dd></div>
                <p className="pt-1 text-[11px] text-dim">Defterdeki büyük emirler iptal edilebilir; tek bir defter görüntüsü yön tahmini değildir.</p>
              </dl>
            </div>
          )}
        </Card>
      </div>
    </div>
  );
}

const maxQ = (b: any) => Math.max(1, ...[...(b?.bids ?? []), ...(b?.asks ?? [])].slice(0, 16).map(([p, q]: number[]) => p * q));
function Lvl({ p, q, side, max }: { p: number; q: number; side: "a" | "b"; max: number }) {
  return (
    <div className="relative flex justify-between px-1 py-px">
      <div className={cx("absolute inset-y-0 right-0", side === "a" ? "bg-bear/15" : "bg-bull/15")} style={{ width: `${Math.min(100, ((p * q) / max) * 100)}%` }} />
      <span className={cx("relative", side === "a" ? "text-bear" : "text-bull")}>{price(p)}</span>
      <span className="relative text-muted">{compact(p * q)}</span>
    </div>
  );
}
