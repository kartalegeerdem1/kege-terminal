"""Teknik kalite puanı (0–100) ve zorunlu red koşulları.

ÖNEMLİ: Puan sezgisel bir teknik kalite ölçüsüdür; KAZANMA OLASILIĞI DEĞİLDİR.
Ağırlıklar ve eşikler deneyseldir; geriye dönük ve ileriye dönük testlerle değerlendirilmelidir.

İlişkili göstergeler bağımsız teyit sayılmaz: her bileşen bir "aile"den tek puan alır
(ör. göreli hacim / hacim ivmesi / OBV aynı hacim ailesindedir ve birlikte en fazla 1.0 alır).
"""
from __future__ import annotations

import math

import numpy as np

from app.analysis.frame import structure_trend, trend_at
from app.signals.base import MarketView, Setup
from app.signals.risk import compute_risk, nearest_obstacle

CLASSES = [(85, "HIGH", "Yüksek teknik kalite"), (70, "WATCHLIST", "İzleme listesi"), (50, "DEVELOPING", "Gelişen"), (0, "WEAK", "Zayıf")]


def classify(score: float) -> tuple[str, str]:
    for th, code, tr in CLASSES:
        if score >= th:
            return code, tr
    return "WEAK", "Zayıf"


def _clip(x: float) -> float:
    return float(min(1.0, max(0.0, x))) if math.isfinite(x) else 0.0


def components(s: Setup, v: MarketView, net_rr: float | None) -> tuple[dict, list[str], list[str]]:
    """Bileşen puanları (0..1), olumlu kanıtlar, çelişen kanıtlar."""
    f, i, sg = v.m1, v.i, s.sign
    want = "UP" if sg > 0 else "DOWN"
    ev, conflicts = [], []
    comp: dict[str, float | None] = {}

    # 1) Yapı
    st1 = structure_trend(f, i)
    j5 = v.htf_index("5m")
    st5 = structure_trend(v.frames["5m"], j5) if j5 >= 0 else "RANGE"
    x = 0.3  # tanımlı seviye (her strateji bir seviye kullanır)
    if st1 == want:
        x += 0.3
        ev.append(f"1m yapı {'yükselen tepe/dip' if sg > 0 else 'alçalan tepe/dip'}")
    elif st1 not in ("RANGE",):
        conflicts.append("1m yapı ters yönde")
    if st5 == want:
        x += 0.4
        ev.append(f"5m yapı yönle uyumlu")
    elif st5 not in ("RANGE",):
        x -= 0.2
        conflicts.append("5m yapı ters yönde")
    comp["structure"] = _clip(x)

    # 2) Hacim ailesi (göreli hacim baskın; ivme/OBV yalnızca destekleyici, toplam ≤ 1)
    rv = f.val("rv", i)
    accel = f.val("vol_accel", i)
    obv = f.ind["obv"]
    obv_ok = i >= 10 and (obv[i] - obv[i - 10]) * sg > 0
    x = _clip((rv - 1.0) / 2.0) * 0.75 if math.isfinite(rv) else 0.0
    x += 0.15 if (math.isfinite(accel) and accel > 0) else 0.0
    x += 0.10 if obv_ok else 0.0
    comp["volume"] = _clip(x)
    if math.isfinite(rv):
        ev.append(f"Hacim oranı {rv:.2f}x (son 3 / önceki 20 mum)")

    # 3) Çoklu zaman dilimi uyumu
    x = 0.0
    for tf, w in (("5m", 0.4), ("15m", 0.35), ("1h", 0.25)):
        j = v.htf_index(tf)
        tr = trend_at(v.frames[tf], j) if tf in v.frames and j >= 0 else "UNKNOWN"
        if tr == want:
            x += w
        elif tr in ("UP", "DOWN"):
            conflicts.append(f"{tf} trend ters yönde")
    comp["mtf"] = _clip(x)
    if x >= 0.75:
        ev.append("5m/15m/1h trendleri büyük ölçüde uyumlu")

    # 4) Emir akışı (mevcut verilerle; eksik alt bileşenler yeniden ağırlıklandırılır)
    parts: list[tuple[float, float]] = []
    tbr = f.val("taker_buy_ratio3", i)
    if math.isfinite(tbr):
        parts.append((0.4, _clip(((tbr - 0.5) * sg) / 0.15)))
    if v.flow_imbalance_60s is not None:
        parts.append((0.3, _clip((v.flow_imbalance_60s * sg) / 0.3)))
        if v.flow_imbalance_60s * sg > 0.15:
            ev.append(f"Son 60 sn agresif {'alış' if sg > 0 else 'satış'} baskın (%{abs(v.flow_imbalance_60s) * 100:.0f} dengesizlik)")
    if v.book and v.book.get("available") and v.book.get("imbalance", {}).get("0.25") is not None:
        parts.append((0.1, _clip(0.5 + v.book["imbalance"]["0.25"] * sg)))  # tek defter görüntüsü: düşük ağırlık
    if v.oi_change_15m is not None:
        move = (f.c[i] / f.c[max(0, i - 15)] - 1) * sg
        parts.append((0.2, 1.0 if (v.oi_change_15m > 0 and move > 0) else 0.4 if v.oi_change_15m <= 0 else 0.2))
    comp["orderflow"] = _clip(sum(w * x for w, x in parts) / sum(w for w, _ in parts)) if parts else None

    # 5) Piyasa bağlamı (BTC korelasyonu düşükse bağlamın etkisi azalır)
    ctx = v.context or {}
    reg = ctx.get("regime")
    if reg:
        bull = reg in ("BULLISH", "STRONG_BULLISH")
        bear = reg in ("BEARISH", "STRONG_BEARISH")
        agree = 1.0 if (bull and sg > 0) or (bear and sg < 0) else 0.0 if (bull or bear) else 0.5
        corr = v.relative.get("corr_btc")
        w = abs(corr) if corr is not None else 1.0
        x = agree * w + 0.5 * (1 - w)
        if ctx.get("flags"):
            x *= 0.6
        comp["context"] = _clip(x)
        if agree == 0.0:
            conflicts.append("Genel piyasa ters yönde")
    else:
        comp["context"] = None

    # 6) Likidite ve spread
    max_spread = v.settings.get("max_spread_bps", 8.0)
    if v.bid and v.ask:
        spread_bps = (v.ask - v.bid) / ((v.ask + v.bid) / 2) * 1e4
        x = _clip(1 - spread_bps / max_spread) * 0.5 if max_spread > 0 else 0.0
        if v.book and v.book.get("available") and v.book["bid_depth"].get("0.5") is not None:
            depth = min(v.book["bid_depth"]["0.5"], v.book["ask_depth"]["0.5"])
            need = v.settings.get("min_depth_usdt", 25_000)
            x += (_clip(depth / (5 * need)) if need > 0 else 1.0) * 0.5  # eşik 0: derinlik şartı yok
        else:
            x = x * 2 * 0.7  # derinlik ölçülemedi: yalnız spread, ihtiyatlı
        comp["liquidity"] = _clip(x)
    else:
        comp["liquidity"] = None

    # 7) Risk/getiri
    comp["risk_reward"] = _clip((net_rr - 1.0) / 2.0) if net_rr is not None else 0.0
    return comp, ev, conflicts


def total_score(comp: dict, weights: dict) -> float:
    """Eksik (None) bileşenler hesaptan çıkarılır, kalan ağırlıklar 100'e ölçeklenir."""
    num = den = 0.0
    for k, w in weights.items():
        x = comp.get(k)
        if x is None:
            continue
        num += w * x
        den += w
    return round(100 * num / den, 1) if den > 0 else 0.0


def evaluate(s: Setup, v: MarketView, horizon_min: int = 10, assumed_spread_bps: float = 1.0) -> dict:
    """Teyit edilen bir kurulumu puanlar, riskleri hesaplar ve zorunlu red koşullarını uygular."""
    st = v.settings
    f, i = v.m1, v.i
    reasons: list[str] = []
    atr1 = v.atr1
    j5 = v.htf_index("5m")
    atr5 = v.frames["5m"].val("atr", j5) if j5 >= 0 else float("nan")

    if v.bid and v.ask:
        bid, ask = v.bid, v.ask
    else:  # geriye dönük test: kapanış etrafında varsayılan spread
        c = float(f.c[i])
        half = c * assumed_spread_bps / 2 / 1e4
        bid, ask = c - half, c + half
    entry = ask if s.sign > 0 else bid
    obstacle, obs_label = nearest_obstacle(s.direction, entry, v.frames, v.close_ms, atr5 if math.isfinite(atr5) else None)
    slip = v.slippage_bps if v.slippage_bps is not None else st.get("slippage_bps", 2.0)
    risk = compute_risk(s.direction, bid, ask, s.invalidation, obstacle, atr1 if math.isfinite(atr1) else None,
                        st["fees"]["taker_pct"], slip, v.funding_rate, v.next_funding_ms, v.close_ms, horizon_min, obs_label)
    comp, ev, conflicts = components(s, v, risk["net_rr"])
    score = total_score(comp, st["score_weights"])

    # --- zorunlu red koşulları (puandan bağımsız) ---
    if not v.warm:
        reasons.append("NOT_WARM")
    if v.missing_1m > 0:
        reasons.append("MISSING_CANDLES")
    if v.mode != "BACKTEST":
        if v.data_age_ms is None or v.data_age_ms > st["max_data_age_s"] * 1000:
            reasons.append("STALE_DATA")
        if v.book is not None and not v.book.get("available"):
            reasons.append("BOOK_UNRELIABLE")
        if v.bid and v.ask and (v.ask - v.bid) / ((v.ask + v.bid) / 2) * 1e4 > st["max_spread_bps"]:
            reasons.append("SPREAD_TOO_HIGH")
        if v.book and v.book.get("available"):
            d = v.book["bid_depth"].get("0.5"), v.book["ask_depth"].get("0.5")
            if d[0] is not None and min(d) < st["min_depth_usdt"]:
                reasons.append("LOW_LIQUIDITY")
    if risk["distance_to_invalidation_pct"] is None:
        reasons.append("INVALIDATED")
    if risk["costs_dominate"]:
        reasons.append("COSTS_DOMINATE")
    if risk["net_rr"] is None or risk["net_rr"] < st["min_net_rr"]:
        reasons.append("LOW_RR")
    # Kurulum seviyesinden bu yana fiyat çok uzaklaştı mı?
    if math.isfinite(atr1) and atr1 > 0 and abs(entry - s.level) / atr1 > st.get("max_chase_atr", 1.5):
        reasons.append("MOVED_TOO_FAR")
    # Tek mumluk sıçrama: son 3 mumun hacminin >%80'i ve hareketin çoğu tek mumda
    q3 = f.q[i - 2:i + 1]
    rng3 = (f.h[i - 2:i + 1] - f.l[i - 2:i + 1])
    if q3.sum() > 0 and q3.max() / q3.sum() > 0.8 and math.isfinite(atr1) and rng3.max() > 3.0 * atr1:
        reasons.append("SINGLE_SPIKE")
    # Kritik çelişki: 15m ve 1h birlikte ters yönde VE piyasa güçlü ters rejimde
    crit = sum(1 for c in conflicts if c.startswith(("15m", "1h")))
    reg = (v.context or {}).get("regime")
    if crit >= 2 and ((s.sign > 0 and reg == "STRONG_BEARISH") or (s.sign < 0 and reg == "STRONG_BULLISH")):
        reasons.append("CONFLICT")
    if score < st["score_threshold"]:
        reasons.append("LOW_SCORE")

    code, label = classify(score)
    return {
        "score": score, "class": code, "class_label": label,
        "components": comp, "evidence": ev, "conflicts": conflicts,
        "reasons": reasons, "risk": risk,
        "observed_price": float(v.price),
    }
