import { useApi, useNow } from "../lib/hooks";
import { ago, dt, duration, MODE_TR, num, STATUS_TR } from "../lib/format";
import { Link } from "react-router-dom";
import { Badge, Card, Empty, ErrorBox, PageTitle, Stat, Table, td, th } from "../components/ui";

const N_STATUS: Record<string, [string, "bull" | "bear" | "warn" | "muted"]> = {
  SENT: ["Gönderildi", "bull"], FAILED: ["Başarısız", "bear"], SKIPPED: ["Atlandı", "muted"],
  DUPLICATE: ["Yinelenen", "warn"], PENDING: ["Bekliyor", "warn"],
};
const CHANNEL_TR: Record<string, string> = { telegram: "Telegram", webpush: "Web Push", inapp: "Uygulama içi" };

function NotificationHistory() {
  const { data } = useApi<any>("/notifications?limit=100", 10000);
  const items: any[] = data?.items ?? [];
  return (
    <Card title="Bildirim geçmişi" pad={false}>
      {!items.length ? <Empty>Henüz bildirim yok.</Empty> : (
        <div className="max-h-96 overflow-auto">
          <Table>
            <thead><tr><th className={th}>Zaman</th><th className={th}>Kanal</th><th className={th}>Durum</th><th className={th}>Başlık</th><th className={th}>Süre</th></tr></thead>
            <tbody>
              {items.map((n) => {
                const [label, tone] = N_STATUS[n.status] ?? [n.status, "muted"];
                return (
                  <tr key={n.id}>
                    <td className={`${td} num text-xs text-dim`}>{dt(n.created_at)}</td>
                    <td className={td}>{CHANNEL_TR[n.channel] ?? n.channel}</td>
                    <td className={td}><Badge tone={tone} title={n.error ?? undefined}>{label}</Badge></td>
                    <td className={`${td} max-w-[28rem] truncate`}>
                      {n.signal_id ? <Link className="text-accent hover:underline" to="/sinyaller">{n.title}</Link> : n.title}
                      {n.error && <span className="ml-2 text-xs text-warn">{n.error}</span>}
                    </td>
                    <td className={`${td} num text-xs`}>{n.latency_ms != null ? `${num(n.latency_ms, 0)} ms` : "—"}</td>
                  </tr>
                );
              })}
            </tbody>
          </Table>
        </div>
      )}
    </Card>
  );
}

export default function System() {
  const { data, error } = useApi<any>("/system", 3000);
  useNow(1000);
  const s = data?.scanner;
  const ok = (b: boolean) => (b ? <Badge tone="bull">Bağlı</Badge> : <Badge tone="bear">Bağlı değil</Badge>);
  return (
    <div className="space-y-4">
      <PageTitle title="Sistem Durumu" sub="Verinin gerçekten canlı olup olmadığını buradan doğrulayın." />
      <ErrorBox error={error} />
      {s && s.status !== "RUNNING" && <div role="alert" className="rounded-md border border-warn/40 bg-warn-soft px-3 py-2 text-sm text-warn">{STATUS_TR[s.status] ?? s.status}: {s.status_reason}</div>}
      {!s ? <Empty>Tarayıcı bilgisi yok.</Empty> : (
        <>
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <Card><Stat label="Tarayıcı" value={STATUS_TR[s.status] ?? s.status} sub={`${MODE_TR[s.mode] ?? s.mode} · ${s.is_leader ? "lider" : "yedek"}`} /></Card>
            <Card><Stat label="Son piyasa güncellemesi" value={ago(s.last_update_ms)} sub={dt(s.last_update_ms)} /></Card>
            <Card><Stat label="Analiz gecikmesi" value={`${num(s.processing.eval_p50_ms, 0)} ms`} sub={`p95 ${num(s.processing.eval_p95_ms, 0)} ms · ${s.processing.evaluations} değerlendirme`} /></Card>
            <Card><Stat label="Çalışma süresi" value={duration(s.uptime_s)} sub={s.monitoring ? (s.monitoring_until ? `bitiş ${dt(s.monitoring_until)}` : "sürekli izleme") : "izleme durdu"} /></Card>
          </div>
          <div className="grid gap-3 lg:grid-cols-2">
            {(["market", "public"] as const).map((k) => {
              const w = s.ws[k];
              return (
                <Card key={k} title={`WebSocket /${k}`} right={ok(w.connected)}>
                  <dl className="num grid grid-cols-2 gap-1 text-sm">
                    <dt className="text-dim">Akış sayısı</dt><dd>{w.streams}</dd>
                    <dt className="text-dim">Mesaj</dt><dd>{w.messages.toLocaleString("tr-TR")}</dd>
                    <dt className="text-dim">Son mesaj</dt><dd>{ago(w.last_message_ms)}</dd>
                    <dt className="text-dim">Bağlantı / yeniden bağlanma</dt><dd>{w.connects} / {w.reconnects}</dd>
                    <dt className="text-dim">Planlı yenileme</dt><dd>{w.renewals}</dd>
                    <dt className="text-dim">Kuyruk taşması</dt><dd>{w.dropped}</dd>
                    <dt className="text-dim">Olay gecikmesi p50/p95</dt><dd>{num(w.latency_p50_ms, 0)} / {num(w.latency_p95_ms, 0)} ms</dd>
                    <dt className="text-dim">Son hata</dt><dd className="text-warn">{w.last_error ?? "—"}</dd>
                  </dl>
                </Card>
              );
            })}
            <Card title="REST API" right={s.rest.restricted ? <Badge tone="bear">Kısıtlı (451)</Badge> : s.rest.last_ok_ms ? <Badge tone="bull">Erişilebilir</Badge> : <Badge tone="warn">Bilinmiyor</Badge>}>
              <dl className="num grid grid-cols-2 gap-1 text-sm">
                <dt className="text-dim">Son başarılı</dt><dd>{ago(s.rest.last_ok_ms)}</dd>
                <dt className="text-dim">İstek / hata</dt><dd>{s.rest.requests} / {s.rest.errors}</dd>
                <dt className="text-dim">Ağırlık (1 dk)</dt><dd>{s.rest.weight_used_1m}</dd>
                <dt className="text-dim">Saat farkı</dt><dd>{s.rest.time_offset_ms} ms</dd>
                <dt className="text-dim">Son hata</dt><dd className="text-warn">{s.rest.last_error ?? "—"}</dd>
              </dl>
            </Card>
            <Card title="Veri ve veritabanı">
              <dl className="num grid grid-cols-2 gap-1 text-sm">
                <dt className="text-dim">Veritabanı</dt><dd>{data.db.ok ? `Çalışıyor (${data.db.kind}, ${num(data.db.latency_ms, 1)} ms)` : "HATA"}</dd>
                <dt className="text-dim">Semboller / hazır</dt><dd>{s.symbols} / {s.warm_symbols}</dd>
                <dt className="text-dim">Eski veri (&gt;15 sn)</dt><dd className={s.stale_count ? "text-warn" : ""}>{s.stale_count}{s.stale_count ? ` (${s.stale_symbols.slice(0, 5).join(", ")})` : ""}</dd>
                <dt className="text-dim">Eksik mum / kurtarma</dt><dd>{s.candles.missing} / {s.candles.recoveries}</dd>
                <dt className="text-dim">Defter senkron / yeniden</dt><dd>{s.books.synced} / {s.books.resyncs}</dd>
                <dt className="text-dim">Aktif kurulum / takip</dt><dd>{s.signals.active_setups} / {s.signals.tracked}</dd>
              </dl>
            </Card>
            <Card title="Bildirim teslimi">
              <dl className="num grid grid-cols-2 gap-1 text-sm">
                <dt className="text-dim">Telegram</dt><dd>{s.notifications.telegram_configured ? "Yapılandırıldı" : "Yapılandırılmadı"}</dd>
                <dt className="text-dim">Web Push</dt><dd>{s.notifications.webpush_configured ? "Yapılandırıldı" : "Yapılandırılmadı"}</dd>
                <dt className="text-dim">Gönderilen / başarısız</dt><dd>{s.notifications.sent} / {s.notifications.failed}</dd>
                <dt className="text-dim">Yinelenen engellendi</dt><dd>{s.notifications.skipped_duplicate}</dd>
                <dt className="text-dim">Hazırlama+gönderim p50</dt><dd>{num(s.notifications.latency_p50_ms, 0)} ms</dd>
                <dt className="text-dim">Son hata</dt><dd className="text-warn">{s.notifications.last_error ?? "—"}</dd>
              </dl>
              <p className="mt-2 text-xs text-dim">Teslim süresi dış ağlara ve üçüncü taraf servislere bağlıdır; garanti edilmez.</p>
            </Card>
          </div>
          <NotificationHistory />
          <Card title="Uyarılar ve olaylar" pad={false}>
            {!data.events.length ? <Empty>Kayıt yok.</Empty> : (
              <ul className="max-h-96 divide-y divide-line overflow-auto text-sm">
                {data.events.map((e: any, i: number) => (
                  <li key={i} className="flex gap-3 px-4 py-2"><span className="num w-36 shrink-0 text-xs text-dim">{dt(e.at)}</span>
                    <Badge tone={e.level === "ERROR" ? "bear" : e.level === "WARN" ? "warn" : "muted"}>{e.component}</Badge><span className="text-muted">{e.message}</span></li>
                ))}
              </ul>
            )}
          </Card>
        </>
      )}
    </div>
  );
}
