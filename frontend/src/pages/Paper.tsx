import { useMemo } from "react";
import { useApi } from "../lib/hooks";
import { useLive } from "../lib/live";
import { api } from "../lib/api";
import { dt, EXIT_TR, num, pct, price, signColor, usd } from "../lib/format";
import { SeriesChart, C } from "../components/charts";
import { Button, Card, DirBadge, Empty, ErrorBox, PageTitle, Stat, Table, td, th } from "../components/ui";

export default function Paper() {
  const live = useLive();
  const { data, error, reload } = useApi<any>("/paper", 3000, [live.events]);
  const t = data?.totals;
  const eq = useMemo(() => [{ name: "Bakiye", color: C.accent, area: true, data: (data?.equity ?? []).map((p: any) => ({ t: new Date(p.t).getTime(), v: p.equity })) }], [data?.equity]);
  const dd = useMemo(() => [{ name: "Düşüş", color: C.bear, area: true, data: (data?.equity ?? []).map((p: any) => ({ t: new Date(p.t).getTime(), v: p.drawdown_pct })) }], [data?.equity]);
  const reset = async () => {
    if (!confirm("Sanal portföy sıfırlansın mı? Açık sanal pozisyonlar kapatılır.")) return;
    await api("/paper/reset", { method: "POST" });
    reload();
  };
  return (
    <div className="space-y-4">
      <PageTitle title="Sanal Portföy" sub={data?.disclaimer} right={<Button variant="danger" onClick={reset}>Sıfırla</Button>} />
      <ErrorBox error={error} />
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
        <Card><Stat label="Sanal bakiye" value={usd(data?.account?.balance)} sub={`Başlangıç ${usd(data?.account?.starting_balance, 0)}`} /></Card>
        <Card><Stat label="Net K/Z (simülasyon)" value={<span className={signColor(t?.net)}>{usd(t?.net)}</span>} sub={`${t?.count ?? 0} işlem · ${t?.wins ?? 0} kazanç`} /></Card>
        <Card><Stat label="Varsayımsal 2x" value={<span className={signColor(t?.net_2x)}>{usd(t?.net_2x)}</span>} sub="aynı marjla" /></Card>
        <Card><Stat label="İşlem maliyetleri" value={usd((t?.fees ?? 0) + (t?.slippage ?? 0))} sub={`Komisyon ${usd(t?.fees)} · kayma ${usd(t?.slippage)}`} /></Card>
        <Card><Stat label="En büyük düşüş" value={<span className="text-bear">{pct(t?.max_drawdown_pct)}</span>} /></Card>
      </div>
      <div className="grid gap-3 lg:grid-cols-2">
        <Card title="Bakiye eğrisi">{data?.equity?.length ? <SeriesChart series={eq} /> : <Empty>Kapanmış sanal işlem yok.</Empty>}</Card>
        <Card title="Düşüş (drawdown) %">{data?.equity?.length ? <SeriesChart series={dd} /> : <Empty>—</Empty>}</Card>
      </div>
      <Card title="Açık sanal pozisyonlar" pad={false}>
        {!data?.open?.length ? <Empty>Açık pozisyon yok.</Empty> : (
          <Table><thead><tr>{["Sembol", "Yön", "Strateji", "Giriş", "Anlık", "Geçersizlik", "Hedef", "Gerçekleşmemiş", "Kaldıraç", "Bitiş"].map((h) => <th key={h} className={th}>{h}</th>)}</tr></thead>
            <tbody>{data.open.map((p: any) => (
              <tr key={p.id}><td className={td}>{p.symbol}</td><td className={td}><DirBadge dir={p.direction} /></td><td className={td}>{p.strategy}</td>
                <td className={td}>{price(p.entry_price)}</td><td className={td}>{price(p.mark)}</td><td className={td}>{price(p.stop_price)}</td><td className={td}>{price(p.target_price)}</td>
                <td className={td}><span className={signColor(p.unrealized)}>{usd(p.unrealized)}</span></td><td className={td}>{p.leverage}x</td><td className={td}>{dt(p.deadline_at, false)}</td></tr>))}
            </tbody></Table>
        )}
      </Card>
      <Card title="Strateji karşılaştırması" pad={false}>
        {!data || !Object.keys(data.by_strategy).length ? <Empty>Veri yok.</Empty> : (
          <Table><thead><tr>{["Strateji", "İşlem", "Kazanç oranı", "Net K/Z", "Varsayımsal 2x"].map((h) => <th key={h} className={th}>{h}</th>)}</tr></thead>
            <tbody>{Object.entries<any>(data.by_strategy).map(([k, v]) => (
              <tr key={k}><td className={td}>{k}</td><td className={td}>{v.count}</td><td className={td}>{pct((v.wins / v.count) * 100, 1, false)}</td>
                <td className={td}><span className={signColor(v.net)}>{usd(v.net)}</span></td><td className={td}><span className={signColor(v.net_2x)}>{usd(v.net_2x)}</span></td></tr>))}
            </tbody></Table>
        )}
      </Card>
      <Card title="İşlem günlüğü (kapanan)" pad={false}>
        {!data?.closed?.length ? <Empty>Kapanan işlem yok.</Empty> : (
          <div className="max-h-[480px] overflow-auto"><Table><thead><tr>{["Kapanış", "Sembol", "Yön", "Strateji", "Giriş", "Çıkış", "Neden", "Brüt", "Net", "2x", "MFE", "MAE"].map((h) => <th key={h} className={th}>{h}</th>)}</tr></thead>
            <tbody>{data.closed.map((p: any) => (
              <tr key={p.id}><td className={td}>{dt(p.closed_at)}</td><td className={td}>{p.symbol}</td><td className={td}><DirBadge dir={p.direction} /></td><td className={td}>{p.strategy}</td>
                <td className={td}>{price(p.entry_price)}</td><td className={td}>{price(p.exit_price)}</td><td className={td}>{EXIT_TR[p.exit_reason] ?? p.exit_reason}</td>
                <td className={td}><span className={signColor(p.gross_pnl)}>{num(p.gross_pnl)}</span></td><td className={td}><span className={signColor(p.net_pnl)}>{num(p.net_pnl)}</span></td>
                <td className={td}><span className={signColor(p.pnl_2x)}>{num(p.pnl_2x)}</span></td><td className={td}>{pct(p.mfe_pct)}</td><td className={td}>{pct(p.mae_pct)}</td></tr>))}
            </tbody></Table></div>
        )}
      </Card>
    </div>
  );
}
