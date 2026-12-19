"""Teknik göstergeler. Tüm fonksiyonlar deterministik, saf NumPy'dir ve gelecek veriye bakmaz:
çıktı[i] yalnızca girdi[0..i] kullanılarak hesaplanır. Isınma dönemindeki değerler NaN'dır.
Matematiksel tanımlar docs/STRATEJILER.md dosyasında belgelenmiştir.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

NaN = np.nan


def _nan(n: int) -> np.ndarray:
    return np.full(n, NaN, dtype=float)


def sma(x: np.ndarray, n: int) -> np.ndarray:
    out = _nan(len(x))
    if len(x) < n:
        return out
    c = np.cumsum(np.insert(x.astype(float), 0, 0.0))
    out[n - 1:] = (c[n:] - c[:-n]) / n
    return out


def _ewm_seeded(x: np.ndarray, n: int, alpha: float) -> np.ndarray:
    """Rekürsif ortalama y_i = alpha*x_i + (1-alpha)*y_{i-1}; ilk geçerli n değerin SMA'sı ile başlatılır.
    pandas ewm(adjust=False) ile vektörize edilir (C hızında)."""
    x = np.asarray(x, dtype=float)
    out = _nan(len(x))
    idx = np.flatnonzero(~np.isnan(x))
    if len(idx) < n:
        return out
    start = idx[0]
    if start + n > len(x) or np.isnan(x[start:start + n]).any():
        return out
    seed_i = start + n - 1
    y = x[seed_i:].copy()
    y[0] = float(np.mean(x[start:start + n]))
    out[seed_i:] = pd.Series(y).ewm(alpha=alpha, adjust=False, ignore_na=True).mean().to_numpy()
    return out


def ema(x: np.ndarray, n: int) -> np.ndarray:
    """EMA, alpha = 2/(n+1); ilk değer ilk n elemanın SMA'sı ile başlatılır."""
    return _ewm_seeded(x, n, 2.0 / (n + 1))


def rma(x: np.ndarray, n: int) -> np.ndarray:
    """Wilder ortalaması: alpha = 1/n, SMA ile başlatılır."""
    return _ewm_seeded(x, n, 1.0 / n)


def rsi(close: np.ndarray, n: int = 14) -> np.ndarray:
    out = _nan(len(close))
    if len(close) <= n:
        return out
    d = np.diff(close)
    gain = np.where(d > 0, d, 0.0)
    loss = np.where(d < 0, -d, 0.0)
    ag, al = rma(gain, n), rma(loss, n)
    with np.errstate(divide="ignore", invalid="ignore"):
        rs = ag / al
        r = 100 - 100 / (1 + rs)
    r = np.where((al == 0) & (ag > 0), 100.0, r)
    r = np.where((al == 0) & (ag == 0), 50.0, r)
    out[1:] = r
    return out


def macd(close: np.ndarray, fast: int = 12, slow: int = 26, signal: int = 9) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    line = ema(close, fast) - ema(close, slow)
    sig = _nan(len(close))
    valid = np.flatnonzero(~np.isnan(line))
    if len(valid) >= signal:
        sig[valid[0]:] = ema(line[valid[0]:], signal)
    return line, sig, line - sig


def true_range(h: np.ndarray, l: np.ndarray, c: np.ndarray) -> np.ndarray:
    prev = np.concatenate([[NaN], c[:-1]])
    tr = np.nanmax(np.vstack([h - l, np.abs(h - prev), np.abs(l - prev)]), axis=0)
    if len(tr):
        tr[0] = h[0] - l[0]
    return tr


def atr(h: np.ndarray, l: np.ndarray, c: np.ndarray, n: int = 14) -> np.ndarray:
    return rma(true_range(h, l, c), n)


def adx(h: np.ndarray, l: np.ndarray, c: np.ndarray, n: int = 14) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Wilder ADX. Dönüş: (adx, +DI, -DI)."""
    ln = len(c)
    if ln < 2 * n + 1:
        return _nan(ln), _nan(ln), _nan(ln)
    up = np.diff(h, prepend=NaN)
    dn = -np.diff(l, prepend=NaN)
    plus_dm = np.where((up > dn) & (up > 0), up, 0.0)
    minus_dm = np.where((dn > up) & (dn > 0), dn, 0.0)
    plus_dm[0] = minus_dm[0] = NaN
    tr = true_range(h, l, c)
    tr[0] = NaN
    atr_ = rma(tr, n)
    with np.errstate(divide="ignore", invalid="ignore"):
        pdi = 100 * rma(plus_dm, n) / atr_
        mdi = 100 * rma(minus_dm, n) / atr_
        dx = 100 * np.abs(pdi - mdi) / (pdi + mdi)
    dx = np.where((pdi + mdi) == 0, 0.0, dx)
    return rma(dx, n), pdi, mdi


def bollinger(close: np.ndarray, n: int = 20, k: float = 2.0) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """(orta, üst, alt, genişlik=(üst-alt)/orta). Popülasyon standart sapması (ddof=0)."""
    mid = sma(close, n)
    sd = _nan(len(close))
    if len(close) >= n:
        w = np.lib.stride_tricks.sliding_window_view(close.astype(float), n)
        sd[n - 1:] = w.std(axis=1)
    up, lo = mid + k * sd, mid - k * sd
    with np.errstate(divide="ignore", invalid="ignore"):
        width = (up - lo) / mid
    return mid, up, lo, width


def vwap(t_ms: np.ndarray, h: np.ndarray, l: np.ndarray, c: np.ndarray, v: np.ndarray) -> np.ndarray:
    """UTC gün başında sıfırlanan oturum VWAP'ı: Σ(tipik fiyat·hacim)/Σhacim."""
    if len(c) == 0:
        return np.array([])
    tp = (h + l + c) / 3
    day = (np.asarray(t_ms, dtype=np.int64) // 86_400_000)
    df = pd.DataFrame({"d": day, "pv": tp * v, "v": v})
    g = df.groupby("d", sort=False)
    cpv, cv = g["pv"].cumsum().to_numpy(), g["v"].cumsum().to_numpy()
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(cv > 0, cpv / cv, tp)


def momentum(close: np.ndarray, n: int = 10) -> np.ndarray:
    out = _nan(len(close))
    if len(close) > n:
        out[n:] = close[n:] - close[:-n]
    return out


def roc(close: np.ndarray, n: int = 10) -> np.ndarray:
    out = _nan(len(close))
    if len(close) > n:
        out[n:] = (close[n:] / close[:-n] - 1) * 100
    return out


def realized_vol(close: np.ndarray, n: int = 30) -> np.ndarray:
    """Son n log getirinin standart sapması (ddof=1), dönem başına (yıllıklandırılmamış), yüzde."""
    out = _nan(len(close))
    if len(close) <= n:
        return out
    r = np.diff(np.log(close))
    w = np.lib.stride_tricks.sliding_window_view(r, n)
    out[n:] = w.std(axis=1, ddof=1) * 100
    return out


def percentile_rank(x: np.ndarray, lookback: int = 120) -> np.ndarray:
    """x[i]'nin önceki `lookback` değer içindeki yüzdelik sırası (0-100); yalnızca geçmiş kullanılır."""
    x = np.asarray(x, dtype=float)
    out = _nan(len(x))
    if len(x) <= lookback:
        return out
    w = np.lib.stride_tricks.sliding_window_view(x[:-1], lookback)  # w[j] = x[j..j+L-1]
    cur = x[lookback:]
    valid = (~np.isnan(w)).sum(axis=1)
    with np.errstate(invalid="ignore"):
        less = (w < cur[:, None]).sum(axis=1)
        r = np.where((valid >= lookback // 2) & ~np.isnan(cur), 100.0 * less / np.maximum(valid, 1), np.nan)
    out[lookback:] = r
    return out


def relative_volume(v: np.ndarray, recent: int = 3, base: int = 20) -> np.ndarray:
    """Son `recent` kapanmış mumun ortalama hacmi / ondan önceki `base` mumun ortalaması."""
    v = np.asarray(v, dtype=float)
    out = _nan(len(v))
    if len(v) < recent + base:
        return out
    r = sma(v, recent)
    b = sma(v, base)
    bb = np.concatenate([np.full(recent, np.nan), b[:-recent]])
    with np.errstate(divide="ignore", invalid="ignore"):
        out = np.where(bb > 0, r / bb, np.nan)
    return out


def volume_acceleration(v: np.ndarray, n: int = 5) -> np.ndarray:
    """Hacim SMA(n)'in bir önceki değere göre yüzde değişimi."""
    m = sma(v, n)
    out = _nan(len(v))
    with np.errstate(divide="ignore", invalid="ignore"):
        out[1:] = (m[1:] / m[:-1] - 1) * 100
    return out


def obv(close: np.ndarray, v: np.ndarray) -> np.ndarray:
    if len(close) == 0:
        return np.array([])
    sign = np.sign(np.diff(close, prepend=close[0]))
    return np.cumsum(sign * v)


def taker_split(q: np.ndarray, tbq: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(alıcı agresif hacim, satıcı agresif hacim, delta) — kotasyon (USDT) cinsinden."""
    buy = tbq
    sell = q - tbq
    return buy, sell, buy - sell


def cvd(q: np.ndarray, tbq: np.ndarray) -> np.ndarray:
    """Kümülatif hacim deltası (mumlardaki taker alış/satış bilgisinden)."""
    _, _, d = taker_split(q, tbq)
    return np.cumsum(d)


def rolling_corr(a: np.ndarray, b: np.ndarray, n: int = 60) -> float:
    if len(a) < n + 1 or len(b) < n + 1:
        return NaN
    ra = np.diff(np.log(a[-(n + 1):]))
    rb = np.diff(np.log(b[-(n + 1):]))
    if ra.std() == 0 or rb.std() == 0:
        return NaN
    return float(np.corrcoef(ra, rb)[0, 1])


def last(x: np.ndarray) -> float:
    return float(x[-1]) if len(x) and not np.isnan(x[-1]) else NaN
