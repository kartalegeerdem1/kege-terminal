import { useEffect, useRef } from "react";
import {
  AreaSeries, CandlestickSeries, ColorType, CrosshairMode, HistogramSeries, LineSeries, LineStyle, createChart, createSeriesMarkers,
  type IChartApi, type ISeriesApi, type SeriesMarker, type Time, type UTCTimestamp,
} from "lightweight-charts";
import { getTimezone } from "../lib/format";

export const C = { bull: "#10b981", bear: "#ef4444", warn: "#f59e0b", muted: "#8f9bb0", line: "#222c3d", grid: "#161e2d", text: "#8f9bb0", accent: "#60a5fa" };

const fmtTime = (t: Time, withDate = false) => {
  const d = new Date((t as number) * 1000);
  return d.toLocaleString("tr-TR", { timeZone: getTimezone(), hour: "2-digit", minute: "2-digit", ...(withDate ? { day: "2-digit", month: "2-digit" } : {}) });
};

export function baseChart(el: HTMLElement, height?: number): IChartApi {
  return createChart(el, {
    autoSize: true,
    height,
    layout: { background: { type: ColorType.Solid, color: "transparent" }, textColor: C.text, fontSize: 11, attributionLogo: true },
    grid: { vertLines: { color: C.grid }, horzLines: { color: C.grid } },
    rightPriceScale: { borderColor: C.line },
    timeScale: { borderColor: C.line, timeVisible: true, secondsVisible: false, tickMarkFormatter: (t: Time) => fmtTime(t) },
    localization: { locale: "tr-TR", timeFormatter: (t: Time) => fmtTime(t, true) },
    crosshair: { mode: CrosshairMode.Normal },
    handleScroll: { vertTouchDrag: false },
  });
}

export type Candle = { t: number; o: number; h: number; l: number; c: number; q: number; tbq: number; x: boolean };
export type Level = { price: number; color: string; title: string; dashed?: boolean };

export function CandleChart({ candles, overlays, markers, levels, show }: {
  candles: Candle[]; overlays: Record<string, (number | null)[]>; markers: SeriesMarker<Time>[]; levels: Level[];
  show: Record<string, boolean>;
}) {
  const el = useRef<HTMLDivElement>(null);
  const chart = useRef<IChartApi | null>(null);
  const s = useRef<{ c?: ISeriesApi<"Candlestick">; v?: ISeriesApi<"Histogram">; lines: Record<string, ISeriesApi<"Line">>; mk?: any; pl: any[] }>({ lines: {}, pl: [] });
  const fitted = useRef(false);

  useEffect(() => {
    if (!el.current) return;
    const ch = baseChart(el.current);
    chart.current = ch;
    s.current.c = ch.addSeries(CandlestickSeries, { upColor: C.bull, downColor: C.bear, borderVisible: false, wickUpColor: C.bull, wickDownColor: C.bear, priceLineVisible: true });
    s.current.v = ch.addSeries(HistogramSeries, { priceScaleId: "vol", priceFormat: { type: "volume" }, lastValueVisible: false, priceLineVisible: false });
    ch.priceScale("vol").applyOptions({ scaleMargins: { top: 0.82, bottom: 0 } });
    const colors: Record<string, string> = { ema9: "#e5e7eb", ema21: "#60a5fa", ema50: "#f59e0b", ema200: "#a78bfa", vwap: "#22d3ee" };
    for (const k of Object.keys(colors)) {
      s.current.lines[k] = ch.addSeries(LineSeries, { color: colors[k], lineWidth: k === "vwap" ? 2 : 1, lineStyle: k === "vwap" ? LineStyle.Dotted : LineStyle.Solid, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false });
    }
    s.current.mk = createSeriesMarkers(s.current.c, []);
    return () => { ch.remove(); chart.current = null; fitted.current = false; };
  }, []);

  useEffect(() => {
    const cs = s.current;
    if (!cs.c || !cs.v) return;
    cs.c.setData(candles.map((k) => ({ time: (k.t / 1000) as UTCTimestamp, open: k.o, high: k.h, low: k.l, close: k.c })));
    cs.v.setData(candles.map((k) => ({ time: (k.t / 1000) as UTCTimestamp, value: k.q, color: k.c >= k.o ? "rgba(16,185,129,0.35)" : "rgba(239,68,68,0.35)" })));
    for (const [k, ser] of Object.entries(cs.lines)) {
      const vals = overlays[k] ?? [];
      const n = Math.min(vals.length, candles.length);
      const off = candles.length - n;
      ser.applyOptions({ visible: !!show[k] });
      ser.setData(vals.slice(-n).map((v, i) => (v === null ? { time: (candles[off + i].t / 1000) as UTCTimestamp } : { time: (candles[off + i].t / 1000) as UTCTimestamp, value: v })) as any);
    }
    cs.mk?.setMarkers([...markers].sort((a, b) => (a.time as number) - (b.time as number)));
    for (const p of cs.pl) cs.c.removePriceLine(p);
    cs.pl = levels.map((l) => cs.c!.createPriceLine({ price: l.price, color: l.color, lineWidth: 1, lineStyle: l.dashed ? LineStyle.Dashed : LineStyle.Solid, axisLabelVisible: true, title: l.title }));
    if (!fitted.current && candles.length) {
      chart.current?.timeScale().setVisibleLogicalRange({ from: Math.max(0, candles.length - 150), to: candles.length + 5 });
      fitted.current = true;
    }
  }, [candles, overlays, markers, levels, show]);

  return <div ref={el} className="h-full w-full" style={{ touchAction: "pan-y pinch-zoom" }} />;
}

export function SeriesChart({ series, height = 220, percent = false }: { series: { name: string; color: string; data: { t: number; v: number }[]; area?: boolean }[]; height?: number; percent?: boolean }) {
  const el = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!el.current) return;
    const ch = baseChart(el.current, height);
    for (const s of series) {
      const seen = new Set<number>();
      const data = s.data
        .map((p) => ({ time: Math.floor(p.t / 1000) as UTCTimestamp, value: p.v }))
        .sort((a, b) => a.time - b.time)
        .filter((p) => (seen.has(p.time) ? false : (seen.add(p.time), true)));
      const opts = { priceFormat: percent ? { type: "percent" as const } : undefined, priceLineVisible: false };
      const ser = s.area
        ? ch.addSeries(AreaSeries, { ...opts, lineColor: s.color, topColor: s.color + "55", bottomColor: s.color + "05", lineWidth: 2 })
        : ch.addSeries(LineSeries, { ...opts, color: s.color, lineWidth: 2 });
      ser.setData(data);
    }
    ch.timeScale().fitContent();
    return () => ch.remove();
  }, [series, height, percent]);
  return <div ref={el} style={{ height }} className="w-full" />;
}
