"""Risk ve işlem maliyeti analizi (doğrusal USDT marjlı sözleşmeler).

fiyat_getirisi = (çıkış - giriş) / giriş ; kısa yönde işaret ters çevrilir.
Maliyetler nominal (notional) üzerinden hesaplanır:
- Spread: giriş alış için ASK, satış için BID fiyatından yapılır; çıkışta karşı taraf kullanılır.
  Böylece spread maliyeti gerçekleştirilebilir fiyatların içindedir — ayrıca eklenmez (çift sayım yok).
  Bilgi amaçlı spread maliyeti ayrıca raporlanır.
- Kayma (slippage): defter derinliğinden ölçülür, ölçülemezse varsayılan bps kullanılır; giriş+çıkış.
- Komisyon: varsayılan taker oranı × nominal × 2 (gidiş-dönüş). Kullanıcının gerçek oranı DEĞİLDİR.
- Fonlama: analiz süresi içinde fonlama anı varsa |oran| × nominal (yön lehine olsa bile maliyet olarak
  muhafazakâr şekilde yalnızca aleyhte ise eklenir).
"""
from __future__ import annotations

import math


def price_return(entry: float, exit_: float, direction: str) -> float:
    r = (exit_ - entry) / entry
    return r if direction == "LONG" else -r


def compute_risk(direction: str, bid: float, ask: float, invalidation: float, obstacle: float | None,
                 atr: float | None, taker_pct: float, slippage_bps: float, funding_rate: float | None = None,
                 next_funding_ms: int | None = None, now_ms: int | None = None, horizon_min: int = 10,
                 obstacle_label: str | None = None) -> dict:
    sign = 1 if direction == "LONG" else -1
    entry = ask if sign > 0 else bid
    exit_side_ref = bid if sign > 0 else ask  # anında çıkılırsa
    mid = (bid + ask) / 2
    dist_inv = (entry - invalidation) * sign  # fiyat birimi, pozitif olmalı
    reward = ((obstacle - entry) * sign) if obstacle is not None else None
    risk_pct = dist_inv / entry * 100 if dist_inv > 0 else None
    reward_pct = reward / entry * 100 if reward is not None else None

    spread_pct = (ask - bid) / mid * 100
    slip_pct_rt = 2 * slippage_bps / 100  # bps -> % ; giriş + çıkış
    fee_pct_rt = 2 * taker_pct
    funding_pct = 0.0
    funding_applies = False
    if funding_rate is not None and next_funding_ms and now_ms and 0 <= next_funding_ms - now_ms <= horizon_min * 60_000:
        funding_applies = True
        # LONG pozitif oranda öder; SHORT negatif oranda öder
        pay = funding_rate * 100 * sign
        funding_pct = max(0.0, pay)
    cost_pct = slip_pct_rt + fee_pct_rt + funding_pct  # spread fiyatın içinde

    gross_rr = (reward_pct / risk_pct) if (reward_pct is not None and risk_pct and reward_pct > 0) else None
    net_reward = (reward_pct - cost_pct) if reward_pct is not None else None
    net_risk = (risk_pct + cost_pct) if risk_pct is not None else None
    net_rr = (net_reward / net_risk) if (net_reward is not None and net_risk and net_risk > 0) else None

    def margin_loss(lev: float) -> dict:
        if risk_pct is None:
            return {"leverage": lev, "gross_pct": None, "net_pct": None}
        return {"leverage": lev, "gross_pct": round(-risk_pct * lev, 4), "net_pct": round(-(risk_pct + cost_pct) * lev, 4)}

    def margin_gain(lev: float) -> dict:
        if reward_pct is None:
            return {"leverage": lev, "gross_pct": None, "net_pct": None}
        return {"leverage": lev, "gross_pct": round(reward_pct * lev, 4), "net_pct": round((reward_pct - cost_pct) * lev, 4)}

    return {
        "direction": direction,
        "entry_price": entry, "mid_price": mid, "immediate_exit_price": exit_side_ref,
        "invalidation": invalidation, "obstacle": obstacle, "obstacle_label": obstacle_label,
        "distance_to_invalidation_pct": _r(risk_pct), "potential_move_pct": _r(reward_pct),
        "atr": atr, "atr_pct": _r(atr / entry * 100) if atr else None,
        "spread_pct": _r(spread_pct), "slippage_pct_roundtrip": _r(slip_pct_rt), "slippage_bps_one_way": slippage_bps,
        "fees_pct_roundtrip": _r(fee_pct_rt), "funding_pct": _r(funding_pct), "funding_applies": funding_applies,
        "total_cost_pct": _r(cost_pct),
        "gross_rr": _r(gross_rr), "net_rr": _r(net_rr),
        "loss_at_invalidation": {"1x": margin_loss(1.0), "2x": margin_loss(2.0)},
        "gain_at_obstacle": {"1x": margin_gain(1.0), "2x": margin_gain(2.0)},
        "costs_dominate": bool(reward_pct is not None and reward_pct <= 2 * cost_pct),
        "note": "Tahminidir; gerçek kayıplar boşluklar, kayma ve gecikme nedeniyle daha büyük olabilir. Hiçbir kaldıraç güvenli değildir.",
    }


def _r(x):
    return None if x is None or (isinstance(x, float) and not math.isfinite(x)) else round(float(x), 6)


def nearest_obstacle(direction: str, entry: float, frames: dict, close_ms: int, atr5: float | None) -> tuple[float | None, str | None]:
    """Yöndeki en yakın teknik engel: 5m/15m/1h bilinen salınım noktaları ve VWAP.
    Hiçbiri 3×ATR(5m) içinde değilse ATR projeksiyonu (2×ATR5m) kullanılır ve etiketlenir."""
    sign = 1 if direction == "LONG" else -1
    cands: list[tuple[float, str]] = []
    for tf in ("5m", "15m", "1h"):
        f = frames.get(tf)
        if f is None or len(f) == 0:
            continue
        j = f.index_at_close(close_ms)
        if j < 0:
            continue
        kind = "H" if sign > 0 else "L"
        for s in f.known_swings(j)[-40:]:
            if s.kind == kind and (s.price - entry) * sign > 0:
                cands.append((s.price, f"{tf} {'direnç' if sign > 0 else 'destek'}"))
        vw = f.val("vwap", j)
        if tf == "5m" and math.isfinite(vw) and (vw - entry) * sign > 0:
            cands.append((vw, "VWAP"))
    min_gap = (atr5 or 0) * 0.1
    cands = [c for c in cands if (c[0] - entry) * sign > min_gap]
    if cands:
        best = min(cands, key=lambda c: abs(c[0] - entry))
        if atr5 is None or abs(best[0] - entry) <= 3 * atr5:
            return best
    if atr5 and math.isfinite(atr5):
        return entry + sign * 2 * atr5, "ATR projeksiyonu (2×ATR 5m)"
    return None, None
