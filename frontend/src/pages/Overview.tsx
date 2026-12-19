import { Link } from "react-router-dom";
import { useApi, useNow } from "../lib/hooks";
import { useLive } from "../lib/live";
import { ago, DIR_TR, dt, pct, price, REGIME_TR, signColor, STATE_TR, usd } from "../lib/format";
import { Badge, Card, DirBadge, Empty, ErrorBox, PageTitle, ScoreBadge, Stat } from "../components/ui";

export default function Overview() {
  const live = useLive();
  const { data, error } = useApi<any>("/overview", 5000, [live.events]);
  useNow(1000);
  const rows = Object.fromEntries(live.rows.map((r) => [r.symbol, r]));
  const btc = rows.BTCUSDT ?? data?.btc;
  const eth = rows.ETHUSDT ?? data?.eth;
  const ctx = data?.context ?? {};
  const regime = ctx.regime as string | undefined;
  const rtone = regime?.includes("BULL") ? "bull" : regime?.includes("BEAR") ? "bear" : "muted";
  return (
    <div className="space-y-4">
      <PageTitle title="Genel Bakış" sub={data ? `${data.monitored} sembol izleniyor · ${data.warm} tanesi analiz için hazır` : undefined} />
      <ErrorBox error={error} />
      {data && data.status !== "RUNNING" && (
        <div role="alert" className="rounded-md border border-warn/40 bg-warn-soft px-3 py-2 text-sm text-warn">
          Veri durumu: {data.status}. {data.status_reason}
        </div>
      )}
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        {[["BTC", btc], ["ETH", eth]].map(([n, r]: any) => (
          <Card key={n}>
            <Stat label={`${n}/USDT`} value={price(r?.price)} sub={<span className={signColor(r?.chg_15m)}>15 dk {pct(r?.chg_15m)} · 24 sa {pct(r?.chg_24h)}</span>} />
          </Card>
        ))}
        <Card>
          <Stat label="Piyasa yönü" value={regime ? <Badge tone={rtone as any}>{REGIME_TR[regime]}</Badge> : "—"}
            sub={ctx.flags?.length ? ctx.flags.map((f: string) => REGIME_TR[f]).join(", ") : `BTC ${DIR_TR[ctx.btc_direction] ?? "—"} · ETH ${DIR_TR[ctx.eth_direction] ?? "—"}`} />
        </Card>
        <Card>
          <Stat label="Piyasa genişliği (15 dk)" value={<span><span className="text-bull">{pct(ctx.breadth_up_pct, 0, false)}</span> <span className="text-dim">/</span> <span className="text-bear">{pct(ctx.breadth_down_pct, 0, false)}</span></span>} sub="yükselen / düşen" />
          {ctx.breadth_up_pct != null && (
            <div className="mt-2 flex h-1.5 overflow-hidden rounded bg-surface-2" aria-hidden>
              <div className="bg-bull" style={{ width: `${ctx.breadth_up_pct}%` }} />
              <div className="bg-bear" style={{ width: `${ctx.breadth_down_pct}%` }} />
            </div>
          )}
        </Card>
      </div>
      {ctx.conflicts?.length > 0 && (
        <div className="rounded-md border border-warn/30 bg-warn-soft/50 px-3 py-2 text-xs text-warn">Çelişen piyasa kanıtları: {ctx.conflicts.join(" · ")}</div>
      )}
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Card><Stat label="İzlenen varlık" value={data?.monitored ?? "—"} sub={`${data?.warm ?? 0} hazır`} /></Card>
        <Card><Stat label="Gelişen kurulum" value={data?.active_setups ?? "—"} sub="teyit bekleniyor" /></Card>
        <Card><Stat label="Veri bağlantısı" value={<span className={data?.ws?.market && data?.ws?.public ? "text-bull" : data?.mode === "DEMO" ? "text-warn" : "text-bear"}>
          {data?.mode === "DEMO" ? "DEMO" : data?.ws?.market && data?.ws?.public ? "Bağlı" : "Bağlı değil"}</span>} sub={`Son güncelleme: ${ago(data?.last_update_ms)}`} /></Card>
        <Card><Stat label="Bugün sanal K/Z" value={<span className={signColor(data?.paper_today?.pnl_today)}>{usd(data?.paper_today?.pnl_today)}</span>}
          sub={`${data?.paper_today?.trades_today ?? 0} işlem · bakiye ${usd(data?.paper_today?.balance, 0)}`} /></Card>
      </div>
      <Card title="Son teyitli sinyaller" right={<Link to="/sinyaller" className="text-xs text-accent">Tümü →</Link>} pad={false}>
        {!data?.latest_signals?.length ? <Empty>Henüz teyitli sinyal yok. Sistem yalnızca tüm zorunlu filtreleri geçen durumları teyit eder.</Empty> : (
          <ul className="divide-y divide-line">
            {data.latest_signals.map((s: any) => (
              <li key={s.id}>
                <Link to={`/grafik/${s.symbol}?sinyal=${s.id}`} className="flex flex-wrap items-center gap-x-3 gap-y-1 px-4 py-3 hover:bg-surface-2">
                  <span className="w-24 font-semibold">{s.symbol}</span>
                  <DirBadge dir={s.direction} />
                  <ScoreBadge score={s.score} />
                  <span className="text-xs text-muted">{s.strategy_name}</span>
                  <span className="text-xs text-dim">{STATE_TR[s.state]}</span>
                  <span className="num ml-auto text-xs text-dim">{dt(s.confirmed_at)}</span>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </Card>
      {data?.discovery && Object.keys(data.discovery).length > 0 && (
        <Card title="Keşif (evren dışı olağandışı hareket)">
          <ul className="space-y-1 text-sm">
            {Object.entries<any>(data.discovery).map(([s, d]) => (
              <li key={s} className="flex flex-wrap gap-3"><span className="font-semibold">{s}</span><span className={signColor(d.ret_5m)}>5 dk {pct(d.ret_5m)}</span><span className="text-muted">{d.status}</span></li>
            ))}
          </ul>
        </Card>
      )}
    </div>
  );
}
