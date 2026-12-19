"""DEMO modu veri üreticisi. SENTETİK veridir; gerçek piyasa fiyatı DEĞİLDİR ve her yerde DEMO olarak etiketlenir.
Gerçek veriyle asla karıştırılmaz: sinyaller ve sanal portföy mode="DEMO" ile ayrı saklanır."""
from __future__ import annotations

import numpy as np

from app.market.types import Candle

DEMO_SYMBOLS = {
    "BTCUSDT": 100_000.0, "ETHUSDT": 3_500.0, "SOLUSDT": 180.0, "DOTUSDT": 6.5, "BNBUSDT": 650.0,
    "XRPUSDT": 2.2, "DOGEUSDT": 0.32, "ADAUSDT": 0.9, "AVAXUSDT": 38.0, "LINKUSDT": 22.0,
    "LTCUSDT": 105.0, "NEARUSDT": 5.4,
}


class DemoSymbol:
    def __init__(self, symbol: str, price: float, rng: np.random.Generator) -> None:
        self.symbol = symbol
        self.price = price
        self.rng = rng
        self.vol = 0.0009  # 1m oynaklık (log)
        self.base_qv = price * 2_000 if price > 1000 else 3_000_000.0
        self.regime_left = 0
        self.drift = 0.0
        self.squeeze = 0
        self.burst = 0
        self.agg_id = 0
        self.update_id = 1

    def _step_regime(self) -> None:
        if self.regime_left <= 0:
            r = self.rng.random()
            self.drift = self.rng.normal(0, 0.00008) if r < 0.7 else self.rng.choice([-1, 1]) * 0.00035
            self.squeeze = int(self.rng.integers(20, 50)) if r > 0.85 else 0
            self.regime_left = int(self.rng.integers(15, 90))
        self.regime_left -= 1
        if self.burst <= 0 and self.rng.random() < 0.02:
            self.burst = int(self.rng.integers(3, 7))

    def minute(self, open_time: int, ticks: int = 12) -> list[tuple[float, float]]:
        """Bir dakika içindeki (fiyat, kotasyon hacmi) adımları."""
        self._step_regime()
        vol = self.vol * (0.35 if self.squeeze > 0 else 1.0) * (2.2 if self.burst > 0 else 1.0)
        drift = self.drift * (2.5 if self.burst > 0 else 1.0)
        if self.squeeze > 0:
            self.squeeze -= 1
        qv_mult = (3.5 if self.burst > 0 else 1.0) * (0.6 if self.squeeze > 0 else 1.0)
        if self.burst > 0:
            self.burst -= 1
        steps = []
        for _ in range(ticks):
            self.price *= float(np.exp(self.rng.normal(drift / ticks, vol / np.sqrt(ticks))))
            steps.append((self.price, self.base_qv * qv_mult / ticks * float(self.rng.lognormal(0, 0.4))))
        return steps

    def candle(self, open_time: int) -> Candle:
        o = self.price
        steps = self.minute(open_time)
        ps = [o] + [p for p, _ in steps]
        qv = sum(q for _, q in steps)
        buy_bias = 0.5 + np.clip(self.drift * 300, -0.15, 0.15) + self.rng.normal(0, 0.04)
        tbq = qv * float(np.clip(buy_bias, 0.2, 0.8))
        c = Candle(open_time, o, max(ps), min(ps), ps[-1], qv / ps[-1], qv, int(qv / 2000) + 1, tbq / ps[-1], tbq, True)
        return c

    def history(self, end_open_time: int, n: int) -> list[Candle]:
        out = []
        t0 = end_open_time - (n - 1) * 60_000
        for k in range(n):
            out.append(self.candle(t0 + k * 60_000))
        return out

    def book_snapshot(self, levels: int = 200) -> dict:
        p = self.price
        tick = p * 0.00002
        spread = max(tick, p * float(self.rng.uniform(0.00002, 0.00012)))
        bid0, ask0 = p - spread / 2, p + spread / 2
        size0 = self.base_qv / p / 40
        bids = [[f"{bid0 - k * tick * 3:.8f}", f"{size0 * float(self.rng.lognormal(0, 0.6)):.6f}"] for k in range(levels)]
        asks = [[f"{ask0 + k * tick * 3:.8f}", f"{size0 * float(self.rng.lognormal(0, 0.6)):.6f}"] for k in range(levels)]
        self.update_id += 1
        return {"lastUpdateId": self.update_id, "bids": bids, "asks": asks}
