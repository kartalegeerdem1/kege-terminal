import { useState } from "react";
import { Link } from "react-router-dom";
import { useApi } from "../lib/hooks";
import { useLive } from "../lib/live";
import { api } from "../lib/api";
import { dt, num, pct, price, REGIME_TR, STATE_TR } from "../lib/format";
import { Badge, Card, DirBadge, Empty, ErrorBox, PageTitle, ScoreBadge, Stat, Tabs } from "../components/ui";

type Tab = "developing" | "confirmed" | "invalidated" | "expired" | "completed" | "rejected";
const TABS: { id: Tab; label: string }[] = [
  { id: "developing", label: "Gelişen" }, { id: "confirmed", label: "Teyitli" }, { id: "invalidated", label: "Geçersiz" },
  { id: "expired", label: "Süresi dolan" }, { id: "completed", label: "Tamamlanan" }, { id: "rejected", label: "Reddedilen adaylar" },
];
const COMP_TR: Record<string, string> = { structure: "Yapı", volume: "Hacim", mtf: "Çoklu zaman dilimi", orderflow: "Emir akışı", context: "Piyasa bağlamı", liquidity: "Likidite/spread", risk_reward: "Risk/getiri" };

export default function Signals() {
  const [tab, setTab] = useState<Tab>("confirmed");
  const live = useLive();
  const { data, error } = useApi<any>(`/signals?tab=${tab}&limit=150`, 5000, [live.events]);
  const stats = useApi<any>("/signals-stats", 30000);
  const [open, setOpen] = useState<number | null>(null);
  const s = stats.data?.summary;
  return (
    <div className="space-y-4">
      <PageTitle title="Sinyal Merkezi" sub="Teknik kalite puanı sezgiseldir; kazanma olasılığı değildir. Ağırlık ve eşikler deneyseldir." />
      <Card title="İleriye dönük test (canlı, backtest'ten ayrı)">
        {!s?.count ? <Empty>Henüz tamamlanmış canlı sinyal yok.</Empty> : (
          <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
            <Stat label="Tamamlanan" value={s.count} sub={s.small_sample_warning ? "Küçük örneklem — dikkat" : undefined} />
            <Stat label="Pozitif oran (10 dk)" value={pct(s.win_rate, 1, false)} sub={`%95 GA: ${num(s.win_rate_ci95?.[0], 0)}–${num(s.win_rate_ci95?.[1], 0)}`} />
            <Stat label="Ort. net getiri" value={pct(s.avg_return_pct, 3)} />
            <Stat label="Kâr faktörü" value={num(s.profit_factor)} />
            <Stat label="Ort. MFE / MAE" value={`${pct(s.avg_mfe_pct, 2)} / ${pct(s.avg_mae_pct, 2)}`} />
          </div>
        )}
        <p className="mt-2 text-xs text-dim">{stats.data?.basis}</p>
      </Card>
      <Tabs value={tab} onChange={setTab} items={TABS.map((t) => ({ id: t.id, label: <>{t.label} <span className="num text-dim">{data?.counts?.[t.id] ?? ""}</span></> }))} />
      <ErrorBox error={error} />
      {!data?.items?.length ? <Empty>Bu sekmede kayıt yok.</Empty> : (
        <div className="space-y-2">
          {data.items.map((x: any) => (
            <article key={x.id} className="rounded-lg border border-line bg-surface">
              <button className="flex w-full flex-wrap items-center gap-x-3 gap-y-1 px-4 py-3 text-left" onClick={() => setOpen(open === x.id ? null : x.id)} aria-expanded={open === x.id}>
                <span className="w-24 font-semibold">{x.symbol}</span>
                <DirBadge dir={x.direction} />
                <ScoreBadge score={x.score} />
                <span className="text-sm text-muted">{x.strategy} · {x.strategy_name}</span>
                <Badge>{STATE_TR[x.state]}</Badge>
                {x.rejection_reasons?.map((r: any) => <Badge key={r.code} tone={tab === "rejected" ? "bear" : "warn"}>{r.text}</Badge>)}
                <span className="num ml-auto text-xs text-dim">{dt(x.updated_at)}</span>
              </button>
              {open === x.id && <Detail s={x} />}
            </article>
          ))}
        </div>
      )}
    </div>
  );
}

function Detail({ s }: { s: any }) {
  const [full, setFull] = useState<any>(null);
  if (!full) api(`/signals/${s.id}`).then(setFull).catch(() => {});
  const r = s.risk ?? {};
  const comp = s.score_components ?? {};
  return (
    <div className="grid gap-4 border-t border-line px-4 py-3 text-sm lg:grid-cols-3">
      <div>
        <h3 className="mb-1 text-xs font-semibold uppercase text-dim">Kanıtlar</h3>
        <ul className="list-disc space-y-0.5 pl-4 text-muted">{(s.evidence ?? []).map((e: string, i: number) => <li key={i}>{e}</li>)}</ul>
        {comp._conflicts?.length > 0 && <><h3 className="mb-1 mt-3 text-xs font-semibold uppercase text-dim">Çelişen kanıtlar</h3>
          <ul className="list-disc pl-4 text-warn">{comp._conflicts.map((c: string) => <li key={c}>{c}</li>)}</ul></>}
        <div className="mt-3 text-xs text-dim">Piyasa: {REGIME_TR[s.context?.regime] ?? "—"} · Sürüm {s.strategy_version}</div>
        <Link to={`/grafik/${s.symbol}?sinyal=${s.id}`} className="mt-2 inline-block text-xs text-accent">Grafikte göster →</Link>
      </div>
      <div>
        <h3 className="mb-1 text-xs font-semibold uppercase text-dim">Puan bileşenleri (0–1)</h3>
        {Object.entries(COMP_TR).map(([k, l]) => (
          <div key={k} className="mb-1 flex items-center gap-2 text-xs">
            <span className="w-36 text-muted">{l}</span>
            <div className="h-1.5 flex-1 rounded bg-surface-2"><div className="h-full rounded bg-accent" style={{ width: `${(comp[k] ?? 0) * 100}%` }} /></div>
            <span className="num w-10 text-right">{comp[k] == null ? "yok" : num(comp[k])}</span>
          </div>
        ))}
        <h3 className="mb-1 mt-3 text-xs font-semibold uppercase text-dim">Sonuç (ileriye dönük)</h3>
        {s.outcome?.returns_pct ? (
          <div className="num text-xs text-muted">{Object.entries<number>(s.outcome.returns_pct).map(([h, v]) => `${h} dk: ${pct(v)}`).join(" · ")}<br />
            MFE {pct(s.outcome.mfe_pct)} · MAE {pct(s.outcome.mae_pct)} · İlk bariyer: {s.outcome.first_barrier ?? "—"}</div>
        ) : <div className="text-xs text-dim">Henüz yok</div>}
      </div>
      <div>
        <h3 className="mb-1 text-xs font-semibold uppercase text-dim">Risk ve maliyet (tahmini)</h3>
        <dl className="num grid grid-cols-2 gap-x-2 gap-y-0.5 text-xs">
          <dt className="text-dim">Giriş (gerçekleştirilebilir)</dt><dd>{price(r.entry_price)}</dd>
          <dt className="text-dim">Geçersizlik</dt><dd>{price(r.invalidation)} ({pct(-(r.distance_to_invalidation_pct ?? 0))})</dd>
          <dt className="text-dim">Engel</dt><dd>{price(r.obstacle)} ({pct(r.potential_move_pct)})</dd>
          <dt className="text-dim">Spread</dt><dd>{pct(r.spread_pct, 4, false)}</dd>
          <dt className="text-dim">Kayma (gidiş-dönüş)</dt><dd>{pct(r.slippage_pct_roundtrip, 3, false)}</dd>
          <dt className="text-dim">Komisyon (varsayım)</dt><dd>{pct(r.fees_pct_roundtrip, 3, false)}</dd>
          <dt className="text-dim">Fonlama</dt><dd>{r.funding_applies ? pct(r.funding_pct, 4, false) : "Uygulanmıyor"}</dd>
          <dt className="text-dim">Brüt / net R/G</dt><dd>{num(r.gross_rr)} / {num(r.net_rr)}</dd>
          <dt className="text-dim">Geçersizlikte marj kaybı 1x</dt><dd className="text-bear">{pct(r.loss_at_invalidation?.["1x"]?.net_pct)}</dd>
          <dt className="text-dim">Geçersizlikte marj kaybı 2x</dt><dd className="text-bear">{pct(r.loss_at_invalidation?.["2x"]?.net_pct)}</dd>
        </dl>
        <p className="mt-2 text-[11px] text-dim">{r.note ?? "Gerçek kayıplar tahminleri aşabilir. Hiçbir kaldıraç güvenli değildir."}</p>
        {full?.events && <><h3 className="mb-1 mt-3 text-xs font-semibold uppercase text-dim">Durum geçmişi</h3>
          <ol className="num space-y-0.5 text-xs text-muted">{full.events.map((e: any, i: number) => <li key={i}>{dt(e.at, false)} → {STATE_TR[e.to] ?? e.to}{e.note ? ` (${e.note})` : ""}</li>)}</ol></>}
        {full?.notifications?.length > 0 && <div className="mt-2 text-xs text-dim">Bildirim: {full.notifications.map((n: any) => `${n.channel} ${n.status}`).join(", ")}</div>}
      </div>
    </div>
  );
}
