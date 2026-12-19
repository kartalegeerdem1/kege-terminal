export const TZ_DEFAULT = "Europe/Istanbul";
let tz = TZ_DEFAULT;
export const setTimezone = (t: string) => { tz = t || TZ_DEFAULT; };
export const getTimezone = () => tz;

const isNum = (x: unknown): x is number => typeof x === "number" && Number.isFinite(x);

export function price(x: number | null | undefined): string {
  if (!isNum(x)) return "—";
  const a = Math.abs(x);
  const d = a >= 1000 ? 2 : a >= 100 ? 3 : a >= 1 ? 4 : a >= 0.01 ? 5 : 7;
  return x.toLocaleString("tr-TR", { minimumFractionDigits: d, maximumFractionDigits: d });
}
export function num(x: number | null | undefined, d = 2): string {
  if (!isNum(x)) return "—";
  return x.toLocaleString("tr-TR", { minimumFractionDigits: d, maximumFractionDigits: d });
}
export function pct(x: number | null | undefined, d = 2, sign = true): string {
  if (!isNum(x)) return "—";
  if (Math.abs(x) < 0.5 * 10 ** -d) x = 0;
  const s = x.toLocaleString("tr-TR", { minimumFractionDigits: d, maximumFractionDigits: d });
  return "%" + (sign && x > 0 ? "+" : "") + s;
}
export function usd(x: number | null | undefined, d = 2): string {
  if (!isNum(x)) return "—";
  return x.toLocaleString("tr-TR", { minimumFractionDigits: d, maximumFractionDigits: d }) + " USDT";
}
export function compact(x: number | null | undefined): string {
  if (!isNum(x)) return "—";
  return new Intl.NumberFormat("tr-TR", { notation: "compact", maximumFractionDigits: 1 }).format(x);
}
export function dt(x: string | number | Date | null | undefined, withDate = true): string {
  if (x === null || x === undefined || x === "") return "—";
  const d = typeof x === "string" && !/[zZ]|[+-]\d\d:?\d\d$/.test(x) ? new Date(x + "Z") : new Date(x);
  if (isNaN(d.getTime())) return "—";
  return d.toLocaleString("tr-TR", {
    timeZone: tz, hour: "2-digit", minute: "2-digit", second: "2-digit",
    ...(withDate ? { day: "2-digit", month: "2-digit", year: "numeric" } : {}),
  });
}
export function ago(ms: number | null | undefined): string {
  if (!isNum(ms)) return "—";
  const s = Math.max(0, Math.round((Date.now() - ms) / 1000));
  if (s < 60) return `${s} sn önce`;
  if (s < 3600) return `${Math.floor(s / 60)} dk önce`;
  return `${Math.floor(s / 3600)} sa önce`;
}
export function duration(sec: number | null | undefined): string {
  if (!isNum(sec)) return "—";
  const d = Math.floor(sec / 86400), h = Math.floor((sec % 86400) / 3600), m = Math.floor((sec % 3600) / 60);
  return d ? `${d} g ${h} sa` : h ? `${h} sa ${m} dk` : `${m} dk ${Math.floor(sec % 60)} sn`;
}
export const signColor = (x: number | null | undefined) => (!isNum(x) || x === 0 ? "text-muted" : x > 0 ? "text-bull" : "text-bear");

export const STATE_TR: Record<string, string> = {
  WATCHING: "İzleniyor", SETUP_DETECTED: "Kurulum tespit edildi", AWAITING_CONFIRMATION: "Teyit bekleniyor",
  CONFIRMED: "Teyit edildi", ALERTED: "Bildirildi", INVALIDATED: "Geçersiz", EXPIRED: "Süresi doldu",
  COMPLETED: "Tamamlandı", REJECTED: "Reddedildi",
};
export const REGIME_TR: Record<string, string> = {
  STRONG_BULLISH: "Güçlü yükseliş", BULLISH: "Yükseliş", NEUTRAL: "Nötr", BEARISH: "Düşüş", STRONG_BEARISH: "Güçlü düşüş",
  HIGH_VOLATILITY: "Yüksek volatilite", LOW_LIQUIDITY: "Düşük likidite", UNSTABLE: "Dengesiz piyasa",
};
export const DIR_TR: Record<string, string> = {
  UP: "Yükseliş", DOWN: "Düşüş", NEUTRAL: "Nötr", RANGE: "Yatay", UNKNOWN: "Bilinmiyor", FLAT: "Yatay",
  STRONG_UP: "Güçlü yükseliş", STRONG_DOWN: "Güçlü düşüş",
};
export const EXIT_TR: Record<string, string> = {
  INVALIDATION: "Geçersizlik", TARGET: "Teknik hedef", TIME_EXIT: "Süre doldu", RESET: "Sıfırlandı",
};
export const STATUS_TR: Record<string, string> = {
  RUNNING: "Canlı", STARTING: "Başlatılıyor", DEGRADED: "Kısmi / gecikmeli", DISCONNECTED: "Bağlantı yok",
  STOPPED: "Durduruldu", STANDBY: "Yedek örnek",
};
export const MODE_TR: Record<string, string> = {
  DEMO: "DEMO (sentetik veri)", LIVE_MARKET_DATA: "Canlı piyasa verisi", PAPER_TRADING: "Sanal işlem", BACKTEST: "Geriye dönük test",
};
