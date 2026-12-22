import { useState, type ReactNode } from "react";
import { NavLink, useLocation } from "react-router-dom";
import { Activity, BarChart3, Bell, CandlestickChart, FlaskConical, Gauge, LayoutDashboard, LogOut, Menu, Settings, Wallet, X } from "lucide-react";
import { useLive } from "../lib/live";
import { ago, MODE_TR, STATUS_TR } from "../lib/format";
import { useNow } from "../lib/hooks";
import { cx } from "./ui";

export const NAV = [
  { to: "/", label: "Genel Bakış", short: "Genel", icon: LayoutDashboard },
  { to: "/piyasa", label: "Canlı Piyasa", short: "Piyasa", icon: BarChart3 },
  { to: "/grafik", label: "Grafik ve Analiz", short: "Grafik", icon: CandlestickChart },
  { to: "/sinyaller", label: "Sinyal Merkezi", short: "Sinyal", icon: Bell },
  { to: "/portfoy", label: "Sanal Portföy", short: "Portföy", icon: Wallet },
  { to: "/backtest", label: "Backtest", short: "Test", icon: FlaskConical },
  { to: "/ayarlar", label: "Ayarlar", short: "Ayarlar", icon: Settings },
  { to: "/sistem", label: "Sistem Durumu", short: "Sistem", icon: Gauge },
];

export function StatusPill() {
  const { connected, status, lastTick } = useLive();
  useNow(1000);
  const live = !!(connected && status === "RUNNING" && lastTick && Date.now() - lastTick < 5000);
  const tone = live ? "bg-bull" : status === "DEGRADED" || status === "STARTING" ? "bg-warn" : "bg-bear";
  const label = !connected ? "Sunucu bağlantısı yok" : STATUS_TR[status] ?? status;
  return (
    <span className="inline-flex items-center gap-2 text-xs text-muted" aria-live="polite">
      <span className={cx("h-2 w-2 rounded-full", tone, live && "animate-pulse")} />
      <span className="font-medium text-fg">{label}</span>
      {lastTick && <span className="hidden sm:inline">· {ago(lastTick)}</span>}
    </span>
  );
}

export function DemoBanner() {
  const { mode, signalMode } = useLive();
  if (signalMode === "TESTNET" && mode !== "DEMO") return (
    <div role="status" className="border-b border-warn/40 bg-warn-soft px-4 py-1.5 text-center text-xs font-semibold text-warn">
      BINANCE TEST AĞI — Fiyatlar gerçek piyasa fiyatı değildir; yalnızca bağlantı doğrulaması içindir.
    </div>
  );
  if (mode !== "DEMO") return null;
  return (
    <div role="status" className="border-b border-warn/40 bg-warn-soft px-4 py-1.5 text-center text-xs font-semibold text-warn">
      DEMO MODU — SENTETİK VERİ. Gösterilen fiyatlar gerçek piyasa fiyatı değildir.
    </div>
  );
}

export function Layout({ children, onLogout }: { children: ReactNode; onLogout: () => void }) {
  const { mode } = useLive();
  const [more, setMore] = useState(false);
  const loc = useLocation();
  return (
    <div className="flex h-full">
      <aside className="safe-top hidden w-56 shrink-0 flex-col border-r border-line bg-surface lg:flex">
        <div className="flex items-center gap-2 px-4 py-4">
          <Activity className="h-5 w-5 text-bull" aria-hidden />
          <span className="text-sm font-bold tracking-[0.18em]">KEGE TERMINAL</span>
        </div>
        <nav className="flex-1 space-y-0.5 px-2" aria-label="Ana menü">
          {NAV.map(({ to, label, icon: I }) => (
            <NavLink key={to} to={to} end={to === "/"}
              className={({ isActive }) => cx("flex min-h-10 items-center gap-3 rounded-md px-3 text-sm", isActive ? "bg-surface-2 text-fg" : "text-muted hover:bg-surface-2 hover:text-fg")}>
              <I className="h-4 w-4" aria-hidden /> {label}
            </NavLink>
          ))}
        </nav>
        <div className="border-t border-line p-3 text-xs text-dim">
          <div className="mb-2">Mod: <span className={cx("font-semibold", mode === "DEMO" ? "text-warn" : "text-fg")}>{MODE_TR[mode] ?? mode}</span></div>
          <button onClick={onLogout} className="inline-flex min-h-9 items-center gap-2 text-muted hover:text-fg"><LogOut className="h-4 w-4" /> Çıkış</button>
        </div>
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="safe-top safe-x sticky top-0 z-30 border-b border-line bg-bg/95 backdrop-blur">
          <div className="flex h-12 items-center justify-between gap-3 px-4">
            <span className="text-sm font-bold tracking-[0.18em] lg:hidden">KEGE</span>
            <StatusPill />
            <span className="hidden text-xs text-dim md:inline">{MODE_TR[mode] ?? ""}</span>
          </div>
          <DemoBanner />
        </header>
        <main className="safe-x flex-1 overflow-y-auto"><div className="px-3 py-4 pb-24 sm:px-5 lg:pb-6">{children}</div></main>
        <nav className="safe-bottom fixed inset-x-0 bottom-0 z-40 border-t border-line bg-surface lg:hidden" aria-label="Alt menü">
          <div className="grid grid-cols-5">
            {NAV.slice(0, 4).map(({ to, short, icon: I }) => (
              <NavLink key={to} to={to} end={to === "/"}
                className={({ isActive }) => cx("flex min-h-14 flex-col items-center justify-center gap-0.5 text-[11px]", isActive ? "text-fg" : "text-dim")}>
                <I className="h-5 w-5" aria-hidden />{short}
              </NavLink>
            ))}
            <button onClick={() => setMore(true)} className={cx("flex min-h-14 flex-col items-center justify-center gap-0.5 text-[11px]", NAV.slice(4).some((n) => loc.pathname.startsWith(n.to)) ? "text-fg" : "text-dim")}>
              <Menu className="h-5 w-5" aria-hidden />Diğer
            </button>
          </div>
        </nav>
        {more && (
          <div className="fixed inset-0 z-50 bg-black/60 lg:hidden" onClick={() => setMore(false)}>
            <div className="safe-bottom absolute inset-x-0 bottom-0 rounded-t-xl border-t border-line bg-surface p-3" onClick={(e) => e.stopPropagation()}>
              <div className="mb-2 flex items-center justify-between px-1">
                <span className="text-sm font-semibold">Menü</span>
                <button aria-label="Kapat" onClick={() => setMore(false)} className="p-2 text-muted"><X className="h-5 w-5" /></button>
              </div>
              {NAV.slice(4).map(({ to, label, icon: I }) => (
                <NavLink key={to} to={to} onClick={() => setMore(false)} className="flex min-h-12 items-center gap-3 rounded-md px-3 text-sm hover:bg-surface-2">
                  <I className="h-5 w-5 text-muted" />{label}
                </NavLink>
              ))}
              <button onClick={onLogout} className="flex min-h-12 w-full items-center gap-3 rounded-md px-3 text-sm text-muted hover:bg-surface-2"><LogOut className="h-5 w-5" />Çıkış</button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

export function Toasts() {
  const { toasts, dismiss } = useLive();
  return (
    <div className="pointer-events-none fixed right-3 top-16 z-[60] flex w-[min(380px,calc(100vw-24px))] flex-col gap-2" aria-live="assertive">
      {toasts.map((t) => (
        <div key={t.id} className="pointer-events-auto rounded-lg border border-line-strong bg-surface-2 p-3 shadow-xl">
          <div className="flex items-start justify-between gap-2">
            <div className="text-sm font-semibold">{t.title}</div>
            <button aria-label="Kapat" onClick={() => dismiss(t.id)} className="text-dim hover:text-fg"><X className="h-4 w-4" /></button>
          </div>
          <pre className="mt-1 max-h-40 overflow-hidden whitespace-pre-wrap font-sans text-xs text-muted">{t.body.slice(0, 400)}</pre>
          {t.url && <a href={t.url} className="mt-1 inline-block text-xs text-accent">Aç →</a>}
        </div>
      ))}
    </div>
  );
}
