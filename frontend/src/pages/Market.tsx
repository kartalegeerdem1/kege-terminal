import { useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Star } from "lucide-react";
import { useLive, type Row } from "../lib/live";
import { api } from "../lib/api";
import { DIR_TR, num, pct, price, signColor } from "../lib/format";
import { Button, cx, Empty, inputCls, PageTitle, ScoreBadge, Table, td, th } from "../components/ui";

type Key = keyof Row;
const COLS: { k: Key; label: string; f: (r: Row) => React.ReactNode }[] = [
  { k: "price", label: "Fiyat", f: (r) => price(r.price) },
  { k: "chg_1m", label: "1 dk", f: (r) => <span className={signColor(r.chg_1m)}>{pct(r.chg_1m)}</span> },
  { k: "chg_3m", label: "3 dk", f: (r) => <span className={signColor(r.chg_3m)}>{pct(r.chg_3m)}</span> },
  { k: "chg_5m", label: "5 dk", f: (r) => <span className={signColor(r.chg_5m)}>{pct(r.chg_5m)}</span> },
  { k: "chg_10m", label: "10 dk", f: (r) => <span className={signColor(r.chg_10m)}>{pct(r.chg_10m)}</span> },
  { k: "chg_15m", label: "15 dk", f: (r) => <span className={signColor(r.chg_15m)}>{pct(r.chg_15m)}</span> },
  { k: "chg_24h", label: "24 sa", f: (r) => <span className={signColor(r.chg_24h)}>{pct(r.chg_24h)}</span> },
  { k: "rel_volume", label: "Göreli hacim", f: (r) => <span className={(r.rel_volume ?? 0) >= 1.5 ? "text-warn" : ""}>{r.rel_volume == null ? "—" : num(r.rel_volume) + "x"}</span> },
  { k: "trend", label: "Trend (5m)", f: (r) => <span className={r.trend === "UP" ? "text-bull" : r.trend === "DOWN" ? "text-bear" : "text-muted"}>{DIR_TR[r.trend ?? ""] ?? "—"}</span> },
  { k: "rsi", label: "RSI", f: (r) => <span className={(r.rsi ?? 50) > 70 ? "text-bear" : (r.rsi ?? 50) < 30 ? "text-bull" : ""}>{num(r.rsi, 1)}</span> },
  { k: "funding", label: "Fonlama", f: (r) => pct(r.funding == null ? null : r.funding * 100, 4) },
  { k: "oi_chg_15m", label: "OI 15 dk", f: (r) => <span className={signColor(r.oi_chg_15m)}>{pct(r.oi_chg_15m)}</span> },
  { k: "spread_bps", label: "Spread", f: (r) => (r.spread_bps == null ? "—" : num(r.spread_bps, 1) + " bps") },
  { k: "score", label: "Kalite", f: (r) => <ScoreBadge score={r.score} /> },
];

export default function Market() {
  const { rows } = useLive();
  const nav = useNavigate();
  const [q, setQ] = useState("");
  const [sort, setSort] = useState<{ k: Key; d: 1 | -1 }>({ k: "chg_15m", d: -1 });
  const [onlyFav, setOnlyFav] = useState(false);
  const [trend, setTrend] = useState("");
  const [favs, setFavs] = useState<string[]>([]);
  useEffect(() => { api("/settings").then((s: any) => setFavs(s.settings.favorites ?? [])).catch(() => {}); }, []);
  const toggleFav = async (s: string) => {
    const next = favs.includes(s) ? favs.filter((x) => x !== s) : [...favs, s];
    setFavs(next);
    await api("/settings", { method: "PUT", body: { favorites: next } }).catch(() => {});
  };
  const list = useMemo(() => {
    let r = rows.filter((x) => x.symbol.includes(q.toUpperCase()));
    if (onlyFav) r = r.filter((x) => favs.includes(x.symbol));
    if (trend) r = r.filter((x) => x.trend === trend);
    return [...r].sort((a, b) => {
      const av = a[sort.k] as any, bv = b[sort.k] as any;
      if (av == null) return 1;
      if (bv == null) return -1;
      return (av > bv ? 1 : av < bv ? -1 : 0) * sort.d;
    });
  }, [rows, q, sort, onlyFav, trend, favs]);
  const setS = (k: Key) => setSort((s) => ({ k, d: s.k === k ? (s.d === 1 ? -1 : 1) : -1 }));
  return (
    <div>
      <PageTitle title="Canlı Piyasa" sub={`${rows.length} sembol · saniyede bir güncellenir`} />
      <div className="mb-3 flex flex-wrap gap-2">
        <input aria-label="Sembol ara" placeholder="Sembol ara…" className={cx(inputCls, "max-w-48")} value={q} onChange={(e) => setQ(e.target.value)} />
        <select aria-label="Trend filtresi" className={cx(inputCls, "max-w-40")} value={trend} onChange={(e) => setTrend(e.target.value)}>
          <option value="">Tüm trendler</option><option value="UP">Yükseliş</option><option value="DOWN">Düşüş</option><option value="NEUTRAL">Nötr</option>
        </select>
        <Button variant={onlyFav ? "primary" : "default"} onClick={() => setOnlyFav(!onlyFav)}><Star className="h-4 w-4" />Favoriler</Button>
      </div>
      <div className="max-h-[calc(100vh-220px)] overflow-auto rounded-lg border border-line bg-surface">
        {!list.length ? <Empty>Gösterilecek veri yok. Veri bağlantısını Sistem Durumu sayfasından kontrol edin.</Empty> : (
          <Table>
            <thead><tr>
              <th className={th}><span className="sr-only">Favori</span></th>
              <th className={cx(th, "sticky left-0 z-20 cursor-pointer")} onClick={() => setS("symbol")}>Sembol</th>
              {COLS.map((c) => (
                <th key={c.k} className={cx(th, "cursor-pointer text-right")} onClick={() => setS(c.k)} aria-sort={sort.k === c.k ? (sort.d === 1 ? "ascending" : "descending") : undefined}>
                  {c.label}{sort.k === c.k ? (sort.d === 1 ? " ▲" : " ▼") : ""}
                </th>
              ))}
            </tr></thead>
            <tbody>
              {list.map((r) => (
                <tr key={r.symbol} className="cursor-pointer hover:bg-surface-2" onClick={() => nav(`/grafik/${r.symbol}`)}>
                  <td className={td} onClick={(e) => { e.stopPropagation(); toggleFav(r.symbol); }}>
                    <button aria-label={`${r.symbol} favori`} className="p-1"><Star className={cx("h-4 w-4", favs.includes(r.symbol) ? "fill-warn text-warn" : "text-dim")} /></button>
                  </td>
                  <td className={cx(td, "sticky left-0 bg-surface font-semibold")}>
                    {r.symbol.replace("USDT", "")}<span className="text-dim">/USDT</span>
                    {!r.warm && <span className="ml-1 text-[10px] text-warn">ısınıyor</span>}
                    {(r.data_age_ms ?? 0) > 5000 && <span className="ml-1 text-[10px] text-bear">eski veri</span>}
                  </td>
                  {COLS.map((c) => <td key={c.k} className={cx(td, "text-right")}>{c.f(r)}</td>)}
                </tr>
              ))}
            </tbody>
          </Table>
        )}
      </div>
    </div>
  );
}
