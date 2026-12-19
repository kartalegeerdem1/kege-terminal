import { lazy, Suspense, useCallback, useEffect, useState } from "react";
import { BrowserRouter, Route, Routes } from "react-router-dom";
import { api } from "./lib/api";
import { LiveProvider } from "./lib/live";
import { setTimezone } from "./lib/format";
import { Layout, Toasts } from "./components/Layout";
import Login from "./pages/Login";

const Overview = lazy(() => import("./pages/Overview"));
const Market = lazy(() => import("./pages/Market"));
const ChartPage = lazy(() => import("./pages/ChartPage"));
const Signals = lazy(() => import("./pages/Signals"));
const Paper = lazy(() => import("./pages/Paper"));
const Backtest = lazy(() => import("./pages/Backtest"));
const SettingsPage = lazy(() => import("./pages/Settings"));
const System = lazy(() => import("./pages/System"));

type Me = { authenticated: boolean; username?: string; admin_exists: boolean };

export default function App() {
  const [me, setMe] = useState<Me | null>(null);
  const refresh = useCallback(async () => {
    try { setMe(await api<Me>("/auth/me")); } catch { setMe({ authenticated: false, admin_exists: true }); }
  }, []);
  useEffect(() => {
    refresh();
    const h = () => setMe((m) => (m ? { ...m, authenticated: false } : m));
    window.addEventListener("kege:unauthorized", h);
    return () => window.removeEventListener("kege:unauthorized", h);
  }, [refresh]);
  useEffect(() => {
    if (me?.authenticated) api("/settings").then((s: any) => setTimezone(s.settings.timezone)).catch(() => {});
  }, [me?.authenticated]);

  if (!me) return <div className="grid h-full place-items-center text-sm text-dim">Yükleniyor…</div>;
  if (!me.authenticated) return <Login adminExists={me.admin_exists} onDone={refresh} />;
  const logout = async () => { try { await api("/auth/logout", { method: "POST" }); } finally { refresh(); } };
  return (
    <BrowserRouter>
      <LiveProvider>
        <Layout onLogout={logout}>
          <Suspense fallback={<div className="py-10 text-center text-sm text-dim">Yükleniyor…</div>}>
            <Routes>
              <Route path="/" element={<Overview />} />
              <Route path="/piyasa" element={<Market />} />
              <Route path="/grafik" element={<ChartPage />} />
              <Route path="/grafik/:symbol" element={<ChartPage />} />
              <Route path="/sinyaller" element={<Signals />} />
              <Route path="/portfoy" element={<Paper />} />
              <Route path="/backtest" element={<Backtest />} />
              <Route path="/ayarlar" element={<SettingsPage />} />
              <Route path="/sistem" element={<System />} />
              <Route path="*" element={<div className="py-10 text-center text-sm text-dim">Sayfa bulunamadı.</div>} />
            </Routes>
          </Suspense>
        </Layout>
        <Toasts />
      </LiveProvider>
    </BrowserRouter>
  );
}
