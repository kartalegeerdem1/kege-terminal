"""Piyasa bağlamı motoru: BTC/ETH yönü, genişlik, volatilite, hacim, korelasyon.

Sınıflandırma (şeffaf kurallar, STRATEJILER.md'de belgelenmiştir):
- Önce "uyarı" rejimleri: Veri kapsaması < %60 => UNSTABLE; medyan 1m ATR% yüzdelik sırası >= 90 => HIGH_VOLATILITY;
  medyan göreli hacim < 0.4 => LOW_LIQUIDITY.
- Yön puanı (-4..+4) = BTC yönü (+/-1, güçlü ise +/-2) + ETH yönü (aynı) ;
  genişlik (yükselenlerin oranı) > %65 ise +1, < %35 ise -1 eklenir (en fazla ±5).
  >= +4 STRONG_BULLISH, >= +2 BULLISH, <= -4 STRONG_BEARISH, <= -2 BEARISH, aksi NEUTRAL.
- Çelişen kanıtlar (ör. BTC yukarı, ETH aşağı) `conflicts` listesinde açıkça döner.
"""
from __future__ import annotations

import math
import statistics

from app.analysis import indicators as ind


def direction_of(snap5: dict, chg15: float | None) -> tuple[str, int]:
    """5m EMA21/EMA50 düzeni ve 15 dk değişimden kısa vadeli yön: (etiket, puan -2..+2)."""
    if not snap5 or not snap5.get("ema21") or not snap5.get("ema50"):
        return "UNKNOWN", 0
    c, e21, e50 = snap5["close"], snap5["ema21"], snap5["ema50"]
    adx = snap5.get("adx") or 0
    score = 0
    if c > e21 > e50:
        score = 1
    elif c < e21 < e50:
        score = -1
    if score and adx >= 25 and chg15 is not None and abs(chg15) >= 0.3 and math.copysign(1, chg15) == score:
        score *= 2
    label = {2: "STRONG_UP", 1: "UP", 0: "FLAT", -1: "DOWN", -2: "STRONG_DOWN"}[score]
    return label, score


def market_context(states: dict, analyses: dict) -> dict:
    btc, eth = analyses.get("BTCUSDT", {}), analyses.get("ETHUSDT", {})
    btc_dir, bs = direction_of(btc.get("tf", {}).get("5m", {}), btc.get("chg_15m"))
    eth_dir, es = direction_of(eth.get("tf", {}).get("5m", {}), eth.get("chg_15m"))
    ups = downs = total = 0
    vol_ranks, relvols = [], []
    for sym, a in analyses.items():
        ch = a.get("chg_15m")
        if ch is None:
            continue
        total += 1
        ups += ch > 0
        downs += ch < 0
        s1 = a.get("tf", {}).get("1m", {})
        if s1.get("vol_pct_rank") is not None:
            vol_ranks.append(s1["vol_pct_rank"])
        if s1.get("rel_volume") is not None:
            relvols.append(s1["rel_volume"])
    breadth_up = ups / total * 100 if total else None
    breadth_down = downs / total * 100 if total else None
    coverage = total / max(1, len(states)) * 100 if states else 0
    med_vol = statistics.median(vol_ranks) if vol_ranks else None
    med_rv = statistics.median(relvols) if relvols else None

    score = bs + es
    if breadth_up is not None:
        score += 1 if breadth_up > 65 else -1 if breadth_up < 35 else 0
    if score >= 4:
        regime = "STRONG_BULLISH"
    elif score >= 2:
        regime = "BULLISH"
    elif score <= -4:
        regime = "STRONG_BEARISH"
    elif score <= -2:
        regime = "BEARISH"
    else:
        regime = "NEUTRAL"
    flags = []
    if coverage < 60:
        flags.append("UNSTABLE")
    if med_vol is not None and med_vol >= 90:
        flags.append("HIGH_VOLATILITY")
    if med_rv is not None and med_rv < 0.4:
        flags.append("LOW_LIQUIDITY")

    conflicts = []
    if bs * es < 0:
        conflicts.append("BTC ve ETH kısa vadede zıt yönde")
    if breadth_up is not None and bs > 0 and breadth_up < 40:
        conflicts.append("BTC yükselirken piyasanın çoğu düşüyor")
    if breadth_up is not None and bs < 0 and breadth_up > 60:
        conflicts.append("BTC düşerken piyasanın çoğu yükseliyor")
    return {
        "regime": regime, "flags": flags, "score": score,
        "btc_direction": btc_dir, "eth_direction": eth_dir,
        "breadth_up_pct": breadth_up, "breadth_down_pct": breadth_down,
        "median_vol_rank": med_vol, "median_rel_volume": med_rv,
        "coverage_pct": coverage, "conflicts": conflicts, "symbols": total,
    }


def relative_metrics(sym_close, btc_close, eth_close) -> dict:
    out = {"corr_btc": None, "rs_btc_15m": None, "rs_eth_15m": None}
    if btc_close is not None and len(sym_close) > 61 and len(btc_close) > 61:
        r = ind.rolling_corr(sym_close, btc_close, 60)
        out["corr_btc"] = None if math.isnan(r) else round(r, 3)
    for key, ref in (("rs_btc_15m", btc_close), ("rs_eth_15m", eth_close)):
        if ref is not None and len(sym_close) > 15 and len(ref) > 15:
            out[key] = round(((sym_close[-1] / sym_close[-16]) - (ref[-1] / ref[-16])) * 100, 4)
    return out


REGIME_TR = {
    "STRONG_BULLISH": "Güçlü yükseliş", "BULLISH": "Yükseliş", "NEUTRAL": "Nötr",
    "BEARISH": "Düşüş", "STRONG_BEARISH": "Güçlü düşüş",
    "HIGH_VOLATILITY": "Yüksek volatilite", "LOW_LIQUIDITY": "Düşük likidite", "UNSTABLE": "Dengesiz piyasa",
}
