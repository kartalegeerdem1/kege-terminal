import { createContext, useContext, useEffect, useRef, useState, type ReactNode } from "react";

export type Row = {
  symbol: string; price: number | null; bid: number | null; ask: number | null;
  chg_1m: number | null; chg_3m: number | null; chg_5m: number | null; chg_10m: number | null; chg_15m: number | null;
  chg_24h: number | null; rel_volume: number | null; trend: string | null; rsi: number | null; funding: number | null;
  oi_chg_15m: number | null; spread_bps: number | null; score: number | null; active_setups: number;
  data_age_ms: number | null; warm: boolean; qv_24h: number | null;
};
export type Toast = { id: number; title: string; body: string; url?: string; kind?: string };

type LiveState = {
  connected: boolean; status: string; mode: string; signalMode: string; rows: Row[]; lastTick: number | null;
  toasts: Toast[]; dismiss: (id: number) => void; events: number;
};
const Ctx = createContext<LiveState>({
  connected: false, status: "—", mode: "—", signalMode: "—", rows: [], lastTick: null, toasts: [], dismiss: () => {}, events: 0,
});

function beep() {
  try {
    const ac = new AudioContext();
    const o = ac.createOscillator();
    const g = ac.createGain();
    o.frequency.value = 880;
    g.gain.value = 0.05;
    o.connect(g).connect(ac.destination);
    o.start();
    o.stop(ac.currentTime + 0.15);
  } catch { /* ses desteklenmiyor */ }
}

export function LiveProvider({ children }: { children: ReactNode }) {
  const [connected, setConnected] = useState(false);
  const [status, setStatus] = useState("—");
  const [mode, setMode] = useState("—");
  const [signalMode, setSignalMode] = useState("—");
  const [rows, setRows] = useState<Row[]>([]);
  const [lastTick, setLastTick] = useState<number | null>(null);
  const [toasts, setToasts] = useState<Toast[]>([]);
  const [events, setEvents] = useState(0);
  const retry = useRef(0);

  useEffect(() => {
    let ws: WebSocket | null = null;
    let timer: number | undefined;
    let closed = false;
    const connect = () => {
      const proto = location.protocol === "https:" ? "wss" : "ws";
      ws = new WebSocket(`${proto}://${location.host}/api/ws`);
      ws.onopen = () => { setConnected(true); retry.current = 0; };
      ws.onclose = () => {
        setConnected(false);
        if (closed) return;
        const d = Math.min(30000, 1000 * 2 ** retry.current) * (0.5 + Math.random() / 2);
        retry.current += 1;
        timer = window.setTimeout(connect, d);
      };
      ws.onmessage = (e) => {
        const m = JSON.parse(e.data);
        if (m.type === "tick") {
          setRows(m.rows); setStatus(m.status); setMode(m.mode); if (m.signal_mode) setSignalMode(m.signal_mode); setLastTick(Date.now());
        } else if (m.type === "hello") {
          setStatus(m.status); setMode(m.mode); if (m.signal_mode) setSignalMode(m.signal_mode);
        } else if (m.type === "notification") {
          const t: Toast = { id: Date.now() + Math.random(), title: m.title, body: m.body, url: m.url, kind: m.kind };
          setToasts((x) => [t, ...x].slice(0, 4));
          if (m.sound) beep();
          setEvents((n) => n + 1);
        } else if (m.type === "signal" || m.type === "paper") {
          setEvents((n) => n + 1);
        }
      };
    };
    connect();
    return () => { closed = true; window.clearTimeout(timer); ws?.close(); };
  }, []);

  const dismiss = (id: number) => setToasts((x) => x.filter((t) => t.id !== id));
  return <Ctx.Provider value={{ connected, status, mode, signalMode, rows, lastTick, toasts, dismiss, events }}>{children}</Ctx.Provider>;
}

export const useLive = () => useContext(Ctx);
