"""Strateji modülleri (A–F). Her biri bağımsız test edilebilir.

Ortak ilkeler:
- Tetik seviyeleri yalnızca tetik mumundan ÖNCE bilinen verilerle tanımlanır.
- Kurulum tek bir kapanmış mumla tespit edilir; teyit EN AZ bir sonraki kapanmış mumu gerektirir
  (tek büyük mum asla yeterli değildir).
- Hacim kanıtı: son 3 kapanmış 1m mumun ortalama kotasyon hacmi / önceki 20 mumun ortalaması.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from app.analysis.frame import trend_at
from app.analysis.structure import prior_range
from app.signals.base import Decision, MarketView, Setup


def fmt(x: float) -> str:
    if x == 0 or not math.isfinite(x):
        return str(x)
    d = max(2, 6 - int(math.floor(math.log10(abs(x)))))
    return f"{x:.{min(d, 8)}f}"


@dataclass
class Strategy:
    code: str = ""
    name: str = ""
    version: str = "1.0.0"
    description: str = ""
    params: dict = field(default_factory=dict)
    horizon_min: int = 10
    max_signal_age_s: int = 90
    required_data: tuple = ("1m", "5m", "15m")

    def p(self, k: str):
        return self.params[k]

    def detect(self, v: MarketView) -> list[Setup]:  # pragma: no cover - abstract
        raise NotImplementedError

    def update(self, s: Setup, v: MarketView) -> Decision:  # pragma: no cover - abstract
        raise NotImplementedError

    def info(self) -> dict:
        return {"code": self.code, "name": self.name, "version": self.version, "description": self.description,
                "params": self.params, "horizon_min": self.horizon_min, "max_signal_age_s": self.max_signal_age_s,
                "required_data": list(self.required_data), "conditions": getattr(self, "conditions", {})}


def _rv(v: MarketView) -> float:
    return v.m1.val("rv", v.i)


def _tbr(v: MarketView) -> float:
    return v.m1.val("taker_buy_ratio3", v.i)


def _new(v: MarketView, st: Strategy, direction: str, level: float, inval: float, ev: list[str], **meta) -> Setup:
    return Setup(v.symbol, st.code, st.version, direction, float(level), float(inval), int(v.m1.t[v.i]),
                 st.p("confirm_bars"), ev, meta)


# ---------------------------------------------------------------- A
@dataclass
class BreakoutStrategy(Strategy):
    code: str = "A"
    name: str = "Hacim teyitli kırılım"
    description: str = "Önceki 20 mumun aralığı, kapanışla kırılır; bir sonraki mum kapanışı seviyenin ötesinde kalır ve hacim artar."
    params: dict = field(default_factory=lambda: {"lookback": 20, "min_rv": 1.5, "min_taker": 0.52, "max_break_atr": 2.5,
                                                  "confirm_bars": 2, "inval_atr": 0.15})
    conditions: dict = field(default_factory=lambda: {
        "gereken": "Önceki 20 kapanmış 1m mumun en yüksek/en düşük seviyesi (kırılımdan önce tanımlı)",
        "tetik": "Kapanış seviyenin ötesinde, önceki kapanış seviyenin içinde",
        "teyit": "Sonraki mum(lar) seviyenin ötesinde kapanır, hacim oranı >= 1.5, taker alış/satış oranı yönle uyumlu",
        "gecersizlik": "Kapanış seviyenin içine döner veya kırılım mumunun ucunun ötesine geçer",
        "red": "Kırılım mumu > 2.5 ATR (hareket kaçtı)",
    })

    def detect(self, v: MarketView) -> list[Setup]:
        f, i = v.m1, v.i
        L = self.p("lookback")
        if i < L + 2:
            return []
        hi, lo = prior_range(f.h, f.l, i, L)
        atr = v.atr1
        if not np.isfinite(atr) or atr <= 0:
            return []
        out = []
        body = abs(f.c[i] - f.o[i])
        if f.c[i] > hi and f.c[i - 1] <= hi:
            ev = [f"Önceki {L} mumun zirvesi {fmt(hi)} kapanışla kırıldı"]
            out.append(_new(v, self, "LONG", hi, min(f.l[i], hi) - self.p("inval_atr") * atr, ev,
                            break_body_atr=body / atr, extreme=float(f.h[i])))
        if f.c[i] < lo and f.c[i - 1] >= lo:
            ev = [f"Önceki {L} mumun dibi {fmt(lo)} kapanışla kırıldı"]
            out.append(_new(v, self, "SHORT", lo, max(f.h[i], lo) + self.p("inval_atr") * atr, ev,
                            break_body_atr=body / atr, extreme=float(f.l[i])))
        return out

    def update(self, s: Setup, v: MarketView) -> Decision:
        f, i = v.m1, v.i
        c = f.c[i]
        if s.meta.get("break_body_atr", 0) > self.p("max_break_atr"):
            return Decision("invalidate", reason="MOVED_TOO_FAR")
        if (c - s.level) * s.sign <= 0:
            return Decision("invalidate", reason="NOT_CONFIRMED")
        rv, tbr = _rv(v), _tbr(v)
        flow_ok = np.isfinite(tbr) and ((tbr >= self.p("min_taker")) if s.sign > 0 else (tbr <= 1 - self.p("min_taker")))
        if s.bars_waited >= 1 and np.isfinite(rv) and rv >= self.p("min_rv") and flow_ok:
            return Decision("confirm", [
                f"{s.bars_waited} ardışık kapanış seviyenin {'üstünde' if s.sign > 0 else 'altında'}",
                f"Hacim oranı (3/20): {rv:.2f}x",
                f"Taker alış oranı (3 mum): %{tbr * 100:.0f}",
            ])
        if s.bars_waited >= s.max_bars:
            return Decision("expire", reason="LOW_VOLUME" if not (np.isfinite(rv) and rv >= self.p("min_rv")) else "NOT_CONFIRMED")
        return Decision("wait")


# ---------------------------------------------------------------- B
@dataclass
class RetestStrategy(Strategy):
    code: str = "B"
    name: str = "Kırılım sonrası yeniden test ve devam"
    description: str = "Kırılan seviye 3–12 mum sonra yeniden test edilir, seviye korunur ve fiyat kırılım yönünde devam eder."
    params: dict = field(default_factory=lambda: {"lookback": 20, "min_age": 3, "max_age": 12, "touch_atr": 0.2,
                                                  "confirm_bars": 2, "inval_atr": 0.1, "min_rv": 1.1})
    conditions: dict = field(default_factory=lambda: {
        "gereken": "3–12 mum önce kapanışla kırılan, kırılımdan önce tanımlı 20 mumluk seviye",
        "tetik": "Fiyat seviyeye 0.2 ATR yaklaşır, kapanış seviyenin doğru tarafında kalır",
        "teyit": "Sonraki mum retest mumunun ucunun ötesinde kapanır, hacim oranı >= 1.1",
        "gecersizlik": "Retest mumunun ucunun 0.1 ATR ötesi",
        "red": "Seviye arada kapanışla geri alınmışsa",
    })

    def detect(self, v: MarketView) -> list[Setup]:
        f, i = v.m1, v.i
        L, atr = self.p("lookback"), v.atr1
        if i < L + self.p("max_age") + 2 or not np.isfinite(atr) or atr <= 0:
            return []
        out = []
        for age in range(self.p("min_age"), self.p("max_age") + 1):
            k = i - age
            hi, lo = prior_range(f.h, f.l, k, L)
            seg = f.c[k:i + 1]
            if f.c[k] > hi and f.c[k - 1] <= hi and (seg >= hi - 0.25 * atr).all():
                if f.l[i] <= hi + self.p("touch_atr") * atr and f.c[i] > hi and f.c[i] >= f.o[i] - 0.1 * atr:
                    out.append(_new(v, self, "LONG", hi, f.l[i] - self.p("inval_atr") * atr,
                                    [f"{fmt(hi)} kırılımı {age} mum önce; seviye yeniden test edildi ve korundu"],
                                    trigger=float(f.h[i])))
                    break
            if f.c[k] < lo and f.c[k - 1] >= lo and (seg <= lo + 0.25 * atr).all():
                if f.h[i] >= lo - self.p("touch_atr") * atr and f.c[i] < lo and f.c[i] <= f.o[i] + 0.1 * atr:
                    out.append(_new(v, self, "SHORT", lo, f.h[i] + self.p("inval_atr") * atr,
                                    [f"{fmt(lo)} kırılımı {age} mum önce; seviye yeniden test edildi ve korundu"],
                                    trigger=float(f.l[i])))
                    break
        return out

    def update(self, s: Setup, v: MarketView) -> Decision:
        f, i = v.m1, v.i
        if (f.c[i] - s.invalidation) * s.sign <= 0 or (f.c[i] - s.level) * s.sign < 0:
            return Decision("invalidate", reason="INVALIDATED")
        rv = _rv(v)
        if (f.c[i] - s.meta["trigger"]) * s.sign > 0:
            if np.isfinite(rv) and rv >= self.p("min_rv"):
                return Decision("confirm", [f"Retest mumunun ucu ({fmt(s.meta['trigger'])}) kapanışla aşıldı",
                                            f"Hacim oranı (3/20): {rv:.2f}x"])
        if s.bars_waited >= s.max_bars:
            return Decision("expire", reason="NOT_CONFIRMED")
        return Decision("wait")


# ---------------------------------------------------------------- C
@dataclass
class FailedBreakoutStrategy(Strategy):
    code: str = "C"
    name: str = "Başarısız kırılım ve dönüş"
    description: str = "Seviye üstüne/altına kapanış yapan kırılım 1–5 mum içinde geri alınır; ters yönde teyit beklenir."
    params: dict = field(default_factory=lambda: {"lookback": 20, "max_age": 5, "confirm_bars": 2, "inval_atr": 0.1, "min_rv": 1.0})
    conditions: dict = field(default_factory=lambda: {
        "gereken": "1–5 mum önce kapanışla kırılmış 20 mumluk seviye",
        "tetik": "Kapanış seviyenin içine geri döner",
        "teyit": "Sonraki mum, geri dönüş mumunun kapanışının ötesinde ve seviyenin içinde kapanır",
        "gecersizlik": "Kırılım sırasında oluşan uç noktanın 0.1 ATR ötesi",
        "red": "Hacim oranı < 1.0",
    })

    def detect(self, v: MarketView) -> list[Setup]:
        f, i = v.m1, v.i
        L, atr = self.p("lookback"), v.atr1
        if i < L + self.p("max_age") + 2 or not np.isfinite(atr) or atr <= 0:
            return []
        out = []
        for age in range(1, self.p("max_age") + 1):
            k = i - age
            hi, lo = prior_range(f.h, f.l, k, L)
            if f.c[k] > hi and f.c[k - 1] <= hi and f.c[i] < hi and (f.c[k:i] > hi).all():
                ext = float(f.h[k:i + 1].max())
                out.append(_new(v, self, "SHORT", hi, ext + self.p("inval_atr") * atr,
                                [f"{fmt(hi)} üstündeki kırılım {age} mum içinde geri alındı (tuzak)"], trigger=float(f.c[i])))
                break
            if f.c[k] < lo and f.c[k - 1] >= lo and f.c[i] > lo and (f.c[k:i] < lo).all():
                ext = float(f.l[k:i + 1].min())
                out.append(_new(v, self, "LONG", lo, ext - self.p("inval_atr") * atr,
                                [f"{fmt(lo)} altındaki kırılım {age} mum içinde geri alındı (tuzak)"], trigger=float(f.c[i])))
                break
        return out

    def update(self, s: Setup, v: MarketView) -> Decision:
        f, i = v.m1, v.i
        # Kapanış yeniden kırılım tarafına geçerse veya uç nokta aşılırsa geçersiz
        if (f.c[i] - s.level) * s.sign < 0 or (f.c[i] - s.invalidation) * s.sign <= 0:
            return Decision("invalidate", reason="INVALIDATED")
        rv = _rv(v)
        if (f.c[i] - s.meta["trigger"]) * s.sign > 0 and np.isfinite(rv) and rv >= self.p("min_rv"):
            return Decision("confirm", [f"Dönüş sonraki mumda teyit edildi ({fmt(float(f.c[i]))})",
                                        f"Hacim oranı (3/20): {rv:.2f}x"])
        if s.bars_waited >= s.max_bars:
            return Decision("expire", reason="NOT_CONFIRMED")
        return Decision("wait")


# ---------------------------------------------------------------- D
@dataclass
class SweepStrategy(Strategy):
    code: str = "D"
    name: str = "Likidite süpürmesi ve teyitli ret"
    description: str = "Bilinen son salınım dibinin/tepesinin altına/üstüne fitil atılır, kapanış içeride kalır; sonraki mum reddi teyit eder."
    params: dict = field(default_factory=lambda: {"min_wick": 0.45, "confirm_bars": 2, "inval_atr": 0.1, "min_taker": 0.5, "max_swing_age": 120})
    conditions: dict = field(default_factory=lambda: {
        "gereken": "Teyitli (sonraki 3 mum kapanmış) salınım dibi/tepesi",
        "tetik": "Fitil seviyenin ötesine geçer, kapanış içeride; fitil mum aralığının >= %45'i",
        "teyit": "Sonraki mum süpürme mumunun kapanışının ötesinde kapanır, taker akışı yönle uyumlu",
        "gecersizlik": "Süpürme ucunun 0.1 ATR ötesi",
        "red": "Salınım noktası 120 mumdan eski",
    })

    def detect(self, v: MarketView) -> list[Setup]:
        f, i = v.m1, v.i
        atr = v.atr1
        if i < 30 or not np.isfinite(atr) or atr <= 0:
            return []
        out = []
        rng = max(f.h[i] - f.l[i], 1e-12)
        low_sw = f.last_known_swing(i - 1, "L")
        if low_sw and i - low_sw.index <= self.p("max_swing_age"):
            wick = min(f.o[i], f.c[i]) - f.l[i]
            if f.l[i] < low_sw.price < f.c[i] and wick / rng >= self.p("min_wick"):
                out.append(_new(v, self, "LONG", low_sw.price, f.l[i] - self.p("inval_atr") * atr,
                                [f"Salınım dibi {fmt(low_sw.price)} süpürüldü, kapanış üstünde (fitil %{wick / rng * 100:.0f})"],
                                trigger=float(f.c[i])))
        high_sw = f.last_known_swing(i - 1, "H")
        if high_sw and i - high_sw.index <= self.p("max_swing_age"):
            wick = f.h[i] - max(f.o[i], f.c[i])
            if f.h[i] > high_sw.price > f.c[i] and wick / rng >= self.p("min_wick"):
                out.append(_new(v, self, "SHORT", high_sw.price, f.h[i] + self.p("inval_atr") * atr,
                                [f"Salınım tepesi {fmt(high_sw.price)} süpürüldü, kapanış altında (fitil %{wick / rng * 100:.0f})"],
                                trigger=float(f.c[i])))
        return out

    def update(self, s: Setup, v: MarketView) -> Decision:
        f, i = v.m1, v.i
        if (f.c[i] - s.level) * s.sign < 0 or (f.l[i] if s.sign > 0 else f.h[i]) * s.sign < s.invalidation * s.sign:
            return Decision("invalidate", reason="INVALIDATED")
        tbr = _tbr(v)
        flow_ok = np.isfinite(tbr) and ((tbr >= self.p("min_taker")) if s.sign > 0 else (tbr <= 1 - self.p("min_taker")))
        if (f.c[i] - s.meta["trigger"]) * s.sign > 0 and flow_ok:
            return Decision("confirm", ["Ret sonraki mum kapanışıyla teyit edildi", f"Taker alış oranı (3 mum): %{tbr * 100:.0f}"])
        if s.bars_waited >= s.max_bars:
            return Decision("expire", reason="NOT_CONFIRMED")
        return Decision("wait")


# ---------------------------------------------------------------- E
@dataclass
class PullbackStrategy(Strategy):
    code: str = "E"
    name: str = "Geri çekilme sonrası trend devamı"
    description: str = "5m trend (EMA21>EMA50, ADX>=20) yönünde; 1m fiyat EMA21'e geri çekilir, sonra önceki mumun ucunu aşar."
    params: dict = field(default_factory=lambda: {"min_adx5": 20, "touch_atr": 0.15, "pull_bars": 5, "rsi_lo": 35, "rsi_hi": 58,
                                                  "confirm_bars": 2, "inval_atr": 0.1})
    conditions: dict = field(default_factory=lambda: {
        "gereken": "5m: kapanış > EMA21 > EMA50 ve ADX >= 20 (düşüş için tersi)",
        "tetik": "Son 5 mumda 1m EMA21'e dokunuş, RSI 35–58 bandında, mum önceki mumun tepesinin üstünde kapanır",
        "teyit": "Sonraki mum tetik mumunun kapanışının üstünde kapanır",
        "gecersizlik": "Geri çekilme dibinin 0.1 ATR altı",
        "red": "5m trend bozulursa",
    })

    def detect(self, v: MarketView) -> list[Setup]:
        f, i = v.m1, v.i
        atr = v.atr1
        j5 = v.htf_index("5m")
        if i < 60 or j5 < 50 or not np.isfinite(atr) or atr <= 0:
            return []
        f5 = v.frames["5m"]
        tr5, adx5 = trend_at(f5, j5), f5.val("adx", j5)
        if not np.isfinite(adx5) or adx5 < self.p("min_adx5"):
            return []
        n = self.p("pull_bars")
        e21 = f.ind["ema21"][i - n + 1:i + 1]
        rsi_seg = f.ind["rsi"][i - n + 1:i + 1]
        out = []
        if tr5 == "UP":
            touched = (f.l[i - n + 1:i + 1] <= e21 + self.p("touch_atr") * atr).any()
            rsi_ok = np.nanmin(rsi_seg) <= self.p("rsi_hi") and np.nanmin(rsi_seg) >= self.p("rsi_lo")
            if touched and rsi_ok and f.c[i] > f.h[i - 1] and f.c[i] > f.val("ema21", i):
                low = float(f.l[i - n + 1:i + 1].min())
                out.append(_new(v, self, "LONG", float(f.h[i - 1]), low - self.p("inval_atr") * atr,
                                [f"5m yükseliş trendi (ADX {adx5:.0f})", "1m EMA21'e geri çekilme sonrası önceki tepe aşıldı"],
                                trigger=float(f.c[i])))
        elif tr5 == "DOWN":
            touched = (f.h[i - n + 1:i + 1] >= e21 - self.p("touch_atr") * atr).any()
            rsi_ok = np.nanmax(rsi_seg) >= 100 - self.p("rsi_hi") and np.nanmax(rsi_seg) <= 100 - self.p("rsi_lo")
            if touched and rsi_ok and f.c[i] < f.l[i - 1] and f.c[i] < f.val("ema21", i):
                high = float(f.h[i - n + 1:i + 1].max())
                out.append(_new(v, self, "SHORT", float(f.l[i - 1]), high + self.p("inval_atr") * atr,
                                [f"5m düşüş trendi (ADX {adx5:.0f})", "1m EMA21'e tepki sonrası önceki dip kırıldı"],
                                trigger=float(f.c[i])))
        return out

    def update(self, s: Setup, v: MarketView) -> Decision:
        f, i = v.m1, v.i
        if (f.c[i] - s.invalidation) * s.sign <= 0:
            return Decision("invalidate", reason="INVALIDATED")
        j5 = v.htf_index("5m")
        if trend_at(v.frames["5m"], j5) != ("UP" if s.sign > 0 else "DOWN"):
            return Decision("invalidate", reason="INVALIDATED")
        if (f.c[i] - s.meta["trigger"]) * s.sign > 0:
            return Decision("confirm", ["Devam sonraki mum kapanışıyla teyit edildi"])
        if s.bars_waited >= s.max_bars:
            return Decision("expire", reason="NOT_CONFIRMED")
        return Decision("wait")


# ---------------------------------------------------------------- F
@dataclass
class SqueezeStrategy(Strategy):
    code: str = "F"
    name: str = "Volatilite sıkışması sonrası genişleme"
    description: str = "Bollinger genişliği son 120 mumun en dar %15'indeyken fiyat bant dışına hacimle kapanır; sonraki mum genişlemeyi teyit eder."
    params: dict = field(default_factory=lambda: {"max_rank": 15, "min_rv": 1.5, "confirm_bars": 2})
    conditions: dict = field(default_factory=lambda: {
        "gereken": "Önceki mumda Bollinger(20,2) genişlik yüzdelik sırası <= 15 (120 mum)",
        "tetik": "Kapanış üst/alt bandın dışında, hacim oranı >= 1.5",
        "teyit": "Sonraki mum tetik kapanışının ötesinde ve bant ortasının doğru tarafında kapanır",
        "gecersizlik": "Tetik anındaki bant ortası (SMA20)",
        "red": "Kapanış bant ortasına dönerse",
    })

    def detect(self, v: MarketView) -> list[Setup]:
        f, i = v.m1, v.i
        if i < 150:
            return []
        rank = f.val("bb_width_rank", i - 1)
        rv = _rv(v)
        if not (np.isfinite(rank) and rank <= self.p("max_rank") and np.isfinite(rv) and rv >= self.p("min_rv")):
            return []
        up, lo, mid = f.val("bb_up", i), f.val("bb_lo", i), f.val("bb_mid", i)
        if f.c[i] > up:
            return [_new(v, self, "LONG", up, mid, [f"Sıkışma (genişlik sırası %{rank:.0f}) sonrası üst bant dışı kapanış",
                                                    f"Hacim oranı (3/20): {rv:.2f}x"], trigger=float(f.c[i]))]
        if f.c[i] < lo:
            return [_new(v, self, "SHORT", lo, mid, [f"Sıkışma (genişlik sırası %{rank:.0f}) sonrası alt bant dışı kapanış",
                                                     f"Hacim oranı (3/20): {rv:.2f}x"], trigger=float(f.c[i]))]
        return []

    def update(self, s: Setup, v: MarketView) -> Decision:
        f, i = v.m1, v.i
        if (f.c[i] - s.invalidation) * s.sign <= 0:
            return Decision("invalidate", reason="INVALIDATED")
        if (f.c[i] - s.meta["trigger"]) * s.sign > 0:
            return Decision("confirm", ["Genişleme sonraki mum kapanışıyla teyit edildi"])
        if s.bars_waited >= s.max_bars:
            return Decision("expire", reason="NOT_CONFIRMED")
        return Decision("wait")


def all_strategies() -> dict[str, Strategy]:
    return {s.code: s for s in (BreakoutStrategy(), RetestStrategy(), FailedBreakoutStrategy(),
                                SweepStrategy(), PullbackStrategy(), SqueezeStrategy())}
