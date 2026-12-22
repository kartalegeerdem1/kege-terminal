"""Yerel emir defteri (Binance diff depth + REST snapshot senkronizasyonu).

Binance belgelerindeki adımlar:
1. <symbol>@depth akışını aç, olayları tamponla.
2. REST /fapi/v1/depth snapshot al.
3. u < lastUpdateId olan olayları at.
4. İlk işlenen olay: U <= lastUpdateId AND u >= lastUpdateId.
5. Sonraki her olayda pu == önceki u olmalı; değilse 2. adımdan yeniden başlat.
6. Miktar mutlak değerdir; 0 ise seviyeyi sil.
"""
from __future__ import annotations

import time
from collections import deque
from dataclasses import dataclass, field


@dataclass
class BookMetrics:
    available: bool
    reason: str | None = None
    mid: float | None = None
    spread_bps: float | None = None
    bid_depth: dict[str, float | None] = field(default_factory=dict)  # bant -> USDT
    ask_depth: dict[str, float | None] = field(default_factory=dict)
    imbalance: dict[str, float | None] = field(default_factory=dict)  # (bid-ask)/(bid+ask)
    max_band_pct: float | None = None

    def to_dict(self) -> dict:
        return self.__dict__.copy()


BANDS = (0.1, 0.25, 0.5)


class LocalOrderBook:
    def __init__(self, symbol: str, max_buffer: int = 2000) -> None:
        self.symbol = symbol
        self.bids: dict[float, float] = {}
        self.asks: dict[float, float] = {}
        self.last_update_id: int | None = None
        self.synced = False
        self.buffer: deque[dict] = deque(maxlen=max_buffer)
        self.resyncs = 0
        self.last_event_ms = 0
        self.last_sync_ms = 0
        self.depth_history: deque[tuple[int, float, float]] = deque(maxlen=120)  # (ms, bid0.5, ask0.5)
        self.needs_snapshot = True
        self._await_first = False  # snapshot sonrası ilk olay henüz gelmedi

    # --- senkronizasyon ---
    def on_diff(self, ev: dict) -> bool:
        """Diff olayını işle. Yeni snapshot gerekiyorsa False döner."""
        self.last_event_ms = int(ev.get("E", time.time() * 1000))
        if not self.synced:
            self.buffer.append(ev)
            return True
        if self._await_first:
            # Snapshot tampondaki olaylardan yeniydi: ilk olay U <= lastUpdateId <= u koşulunu sağlamalı (4. adım)
            if ev["u"] < self.last_update_id:
                return True  # snapshot'tan eski olay: at
            if ev["U"] > self.last_update_id:
                self._invalidate()
                self.buffer.append(ev)
                return False
            self._await_first = False
            self._apply(ev)
            return True
        if ev["pu"] != self.last_update_id:
            self._invalidate()
            self.buffer.append(ev)
            return False
        self._apply(ev)
        return True

    def apply_snapshot(self, snap: dict) -> bool:
        lid = int(snap["lastUpdateId"])
        self.bids = {float(p): float(q) for p, q in snap["bids"] if float(q) > 0}
        self.asks = {float(p): float(q) for p, q in snap["asks"] if float(q) > 0}
        self.last_update_id = lid
        events = [e for e in self.buffer if e["u"] >= lid]
        self.buffer.clear()
        first = True
        for e in events:
            if first:
                if not (e["U"] <= lid <= e["u"]):
                    # snapshot tampondan daha yeni/eski; tekrar dene
                    self._invalidate()
                    return False
                first = False
            elif e["pu"] != self.last_update_id:
                self._invalidate()
                return False
            self._apply(e)
        self._await_first = first  # hiç olay uygulanmadıysa ilk olay 4. adım kuralıyla denetlenir
        self.synced = True
        self.needs_snapshot = False
        self.last_sync_ms = int(time.time() * 1000)
        return True

    def _invalidate(self) -> None:
        self.synced = False
        self.needs_snapshot = True
        self._await_first = False
        self.resyncs += 1
        self.bids.clear()
        self.asks.clear()

    def _apply(self, ev: dict) -> None:
        for p, q in ev["b"]:
            p, q = float(p), float(q)
            if q == 0:
                self.bids.pop(p, None)
            else:
                self.bids[p] = q
        for p, q in ev["a"]:
            p, q = float(p), float(q)
            if q == 0:
                self.asks.pop(p, None)
            else:
                self.asks[p] = q
        self.last_update_id = ev["u"]

    # --- ölçümler ---
    def sorted_levels(self) -> tuple[list[tuple[float, float]], list[tuple[float, float]]]:
        return sorted(self.bids.items(), reverse=True), sorted(self.asks.items())

    def metrics(self, now_ms: int | None = None, max_age_ms: int = 5000) -> BookMetrics:
        now_ms = now_ms or int(time.time() * 1000)
        if not self.synced:
            return BookMetrics(False, "Emir defteri senkronize değil")
        if now_ms - self.last_event_ms > max_age_ms:
            return BookMetrics(False, "Emir defteri verisi eski")
        bids, asks = self.sorted_levels()
        if not bids or not asks:
            return BookMetrics(False, "Emir defteri boş")
        bb, ba = bids[0][0], asks[0][0]
        if bb >= ba:
            self._invalidate()
            return BookMetrics(False, "Çapraz emir defteri; yeniden senkronize ediliyor")
        mid = (bb + ba) / 2
        m = BookMetrics(True, mid=mid, spread_bps=(ba - bb) / mid * 1e4)
        bid_cov = (mid - bids[-1][0]) / mid * 100
        ask_cov = (asks[-1][0] - mid) / mid * 100
        m.max_band_pct = min(bid_cov, ask_cov)
        for b in BANDS:
            key = f"{b}"
            if bid_cov < b or ask_cov < b:
                m.bid_depth[key] = m.ask_depth[key] = m.imbalance[key] = None  # bant kapsanmıyor
                continue
            lo, hi = mid * (1 - b / 100), mid * (1 + b / 100)
            bd = sum(p * q for p, q in bids if p >= lo)
            ad = sum(p * q for p, q in asks if p <= hi)
            m.bid_depth[key], m.ask_depth[key] = bd, ad
            m.imbalance[key] = (bd - ad) / (bd + ad) if bd + ad > 0 else None
        if m.bid_depth.get("0.5") is not None:
            self.depth_history.append((now_ms, m.bid_depth["0.5"], m.ask_depth["0.5"]))  # type: ignore[arg-type]
        return m

    def slippage_bps(self, side: str, notional: float) -> float | None:
        """Piyasa emriyle `notional` USDT alım/satımın ortalama dolum fiyatının en iyi fiyattan sapması (bps).
        Defter derinliği yetmezse None (ölçüm yapılamaz)."""
        if not self.synced:
            return None
        bids, asks = self.sorted_levels()
        return walk_book(asks if side == "BUY" else bids, notional)

    def liquidity_drop(self, window_ms: int = 10_000) -> float | None:
        """Son `window_ms` içinde ±%0.5 derinliğindeki yüzde düşüş (pozitif = azalma)."""
        if len(self.depth_history) < 2:
            return None
        now = self.depth_history[-1][0]
        past = [x for x in self.depth_history if now - x[0] >= window_ms]
        if not past:
            return None
        p = past[-1]
        before, after = p[1] + p[2], self.depth_history[-1][1] + self.depth_history[-1][2]
        return (1 - after / before) * 100 if before > 0 else None


def walk_book(levels: list[tuple[float, float]], notional: float) -> float | None:
    if not levels or notional <= 0:
        return 0.0 if notional <= 0 else None
    best = levels[0][0]
    remaining, cost_qty, spent = notional, 0.0, 0.0
    for p, q in levels:
        lvl = p * q
        take = min(remaining, lvl)
        spent += take
        cost_qty += take / p
        remaining -= take
        if remaining <= 1e-9:
            break
    if remaining > 1e-9:
        return None
    avg = spent / cost_qty
    return abs(avg - best) / best * 1e4
