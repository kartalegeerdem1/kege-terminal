"""Geriye dönük test motoru. Canlı tarayıcıyla AYNI strateji ve puanlama kodunu kullanır.

İleriye bakma (look-ahead) önlemleri:
- Göstergeler nedensel hesaplanır; strateji yalnızca kapanmış i. mum ve öncesini görür.
- Salınım noktaları yalnızca teyit mumları kapandıktan sonra kullanılır.
- Yüksek zaman dilimi değerleri yalnızca o mum kapandıktan sonra kullanılır.
- i. mum kapanışında teyit edilen sinyal, bir SONRAKİ mumun açılışından (+yarım spread +kayma) girer.
- Aynı mumda hem geçersizlik hem hedef aşılırsa sıra bilinemez: muhafazakâr olarak ZARAR kabul edilir ve
  "belirsiz" işaretlenir.
Geçmiş emir defteri, OI ve fonlama akışı kullanılmaz (uydurulmaz); bu bileşenler puanlamadan çıkarılır ve
strateji sürümü "+bt" ekiyle ayrı etiketlenir. Taker alış oranı geçmiş mumlarda bulunduğu için kullanılır.
"""
from __future__ import annotations

import copy
from datetime import datetime, timezone

from app.analysis.frame import build_frame
from app.backtest.metrics import by_group, equity_curve, hour_tr, summarize
from app.db.settings_store import DEFAULT_SETTINGS
from app.market.candles import aggregate_series
from app.market.types import Candle
from app.signals.base import MarketView
from app.signals.engine import SignalEngine
from app.signals.strategies import all_strategies

HORIZONS = (1, 3, 5, 10, 15, 30)
WARMUP = 300


def _arrays(cs: list[Candle]) -> dict:
    import numpy as np
    return {
        "t": np.array([c.open_time for c in cs], dtype=np.int64), "o": np.array([c.open for c in cs]),
        "h": np.array([c.high for c in cs]), "l": np.array([c.low for c in cs]), "c": np.array([c.close for c in cs]),
        "v": np.array([c.volume for c in cs]), "q": np.array([c.quote_volume for c in cs]), "tbq": np.array([c.taker_buy_quote for c in cs]),
    }


def simulate_trade(f1, i: int, direction: str, stop: float, target: float | None, hold: int, spread_bps: float,
                   slip_bps: float, taker_pct: float) -> dict | None:
    """i. mum kapanışında teyit; giriş i+1 açılışında. Bariyer kontrolü mum yüksek/düşük değerleriyle."""
    n = len(f1)
    if i + 1 >= n:
        return None
    sign = 1 if direction == "LONG" else -1
    cost_one = spread_bps / 2 + slip_bps  # bps
    raw_entry = float(f1.o[i + 1])
    entry = raw_entry * (1 + sign * cost_one / 1e4)
    if (raw_entry - stop) * sign <= 0:
        return {"skipped": "Açılış geçersizlik seviyesinin ötesinde"}
    exit_px = None
    reason = "TIME_EXIT"
    ambiguous = False
    mfe = mae = 0.0
    last = min(n - 1, i + hold)
    j = i + 1
    for j in range(i + 1, last + 1):
        hi, lo, op = float(f1.h[j]), float(f1.l[j]), float(f1.o[j])
        fav = (hi if sign > 0 else lo)
        adv = (lo if sign > 0 else hi)
        mfe = max(mfe, (fav - raw_entry) / raw_entry * 100 * sign)
        mae = min(mae, (adv - raw_entry) / raw_entry * 100 * sign)
        stop_hit = (adv - stop) * sign <= 0
        tgt_hit = target is not None and (fav - target) * sign >= 0
        if stop_hit and tgt_hit:
            ambiguous = True
        if stop_hit:
            gap = (op - stop) * sign <= 0  # açılış zaten geçersizlikte
            exit_px = op if gap else stop
            reason = "INVALIDATION"
            break
        if tgt_hit:
            exit_px = target
            reason = "TARGET"
            break
    if exit_px is None:
        exit_px = float(f1.c[last])
        j = last
    exit_eff = exit_px * (1 - sign * cost_one / 1e4)
    gross = (exit_px - raw_entry) / raw_entry * 100 * sign
    net = (exit_eff - entry) / entry * 100 * sign - 2 * taker_pct
    horizons = {}
    for h in HORIZONS:
        k = i + h
        if k < n:
            horizons[str(h)] = round((float(f1.c[k]) - raw_entry) / raw_entry * 100 * sign, 4)
    return {
        "entry_ms": int(f1.t[i + 1]), "exit_ms": int(f1.t[j]) + 60_000, "entry": entry, "exit": exit_eff,
        "gross_pct": round(gross, 5), "net_pct": round(net, 5), "reason": reason, "ambiguous": ambiguous,
        "holding_min": j - i, "mfe_pct": round(mfe, 4), "mae_pct": round(mae, 4), "horizons": horizons,
    }


def run_backtest(symbol_candles: dict[str, list[Candle]], params: dict, progress=None) -> dict:
    """Saf ve deterministik: aynı veri + parametre => aynı sonuç."""
    settings = copy.deepcopy(DEFAULT_SETTINGS)
    settings["score_threshold"] = 0.0  # eşik sonradan uygulanır (eğitimde seçilebilsin diye)
    settings["fees"]["taker_pct"] = float(params.get("taker_pct", 0.05))
    settings["slippage_bps"] = float(params.get("slippage_bps", 2.0))
    settings["min_net_rr"] = float(params.get("min_net_rr", 1.0))
    hold = int(params.get("holding_min", 10))
    spread_bps = float(params.get("spread_bps", 1.0))
    strategies = {k: v for k, v in all_strategies().items() if k in params.get("strategies", list("ABCDEF"))}
    for s in strategies.values():
        s.version = s.version + "+bt"
    all_trades, signals, rejected = [], [], {}
    total = sum(max(0, len(v) - WARMUP) for v in symbol_candles.values()) or 1
    done = 0
    for sym, m1 in symbol_candles.items():
        if len(m1) < WARMUP + 50:
            continue
        frames = {"1m": build_frame("1m", _arrays(m1))}
        for tf in ("3m", "5m", "15m", "1h"):
            frames[tf] = build_frame(tf, _arrays(aggregate_series(m1, tf)))
        eng = SignalEngine(strategies, hold, spread_bps)
        f1 = frames["1m"]
        busy_until = 0
        for i in range(WARMUP, len(f1)):
            # eksik dakika kontrolü (veri boşluğu sinyali geçersiz kılar)
            gap = int(f1.t[i] - f1.t[i - 1]) != 60_000
            v = MarketView(sym, frames, i, settings, mode="BACKTEST", data_age_ms=0, book=None,
                           missing_1m=1 if gap else 0, warm=True)
            for ev in eng.on_bar(v):
                if ev.kind == "rejected":
                    for r in ev.evaluation["reasons"]:
                        rejected[r] = rejected.get(r, 0) + 1
                if ev.kind not in ("confirmed", "rejected"):
                    continue
                e = ev.evaluation
                only_score = ev.kind == "rejected" and set(e["reasons"]) == {"LOW_SCORE"}
                if ev.kind == "rejected" and not only_score:
                    continue
                tr = simulate_trade(f1, i, ev.setup.direction, ev.setup.invalidation, e["risk"]["obstacle"], hold,
                                    spread_bps, settings["slippage_bps"], settings["fees"]["taker_pct"])
                if not tr or "skipped" in tr:
                    continue
                tr.update({"symbol": sym, "strategy": ev.setup.strategy, "direction": ev.setup.direction,
                           "score": e["score"], "confirm_ms": int(f1.t[i]) + 60_000, "hour": hour_tr(int(f1.t[i]) + 60_000)})
                tr["overlaps"] = tr["entry_ms"] < busy_until
                signals.append(tr)
                if not tr["overlaps"]:
                    busy_until = tr["exit_ms"]
            done += 1
            if progress and done % 2000 == 0:
                progress(done / total)
    signals.sort(key=lambda t: t["confirm_ms"])
    return analyze_results(signals, params, rejected)


def _select(trades: list[dict], th: float) -> list[dict]:
    """Puan eşiği uygulanır ve çakışan (aynı sembolde açık pozisyon varken) sinyaller atlanır."""
    out, busy = [], {}
    for t in trades:
        if t["score"] < th:
            continue
        if t["entry_ms"] < busy.get(t["symbol"], 0):
            continue
        busy[t["symbol"]] = t["exit_ms"]
        out.append(t)
    return out


def analyze_results(signals: list[dict], params: dict, rejected: dict) -> dict:
    th = float(params.get("score_threshold", 70))
    capital = float(params.get("capital", 10_000))
    margin_pct = float(params.get("margin_pct", 10))
    n = len(signals)
    a, b = int(n * 0.6), int(n * 0.8)
    segs = {"train": signals[:a], "validation": signals[a:b], "out_of_sample": signals[b:]}
    chosen_th = th
    opt = None
    if params.get("optimize_threshold"):
        best = None
        for cand in (50, 60, 70, 80, 85, 90):
            sel = _select(segs["train"], cand)
            if len(sel) < 10:
                continue
            s = summarize(sel)
            if best is None or s["expectancy_pct"] > best[1]:
                best = (cand, s["expectancy_pct"])
        if best:
            chosen_th = float(best[0])
        opt = {"chosen_threshold": chosen_th, "selected_on": "yalnızca eğitim dönemi",
               "note": "Eşik yalnızca eğitim bölümünde seçildi; doğrulama ve örneklem dışı sonuçlar bu seçimden bağımsız değerlendirilir."}
    trades = _select(signals, chosen_th)
    seg_res = {k: summarize(_select(v, chosen_th)) for k, v in segs.items()}
    for k, v in segs.items():
        if v:
            seg_res[k]["from_ms"], seg_res[k]["to_ms"] = v[0]["confirm_ms"], v[-1]["confirm_ms"]
    horizon_stats = {}
    for h in HORIZONS:
        xs = [t["horizons"][str(h)] for t in trades if str(h) in t["horizons"]]
        if xs:
            horizon_stats[str(h)] = {"count": len(xs), "avg_gross_pct": round(sum(xs) / len(xs), 4),
                                     "positive_pct": round(sum(1 for x in xs if x > 0) / len(xs) * 100, 2)}
    return {
        "params": params, "threshold_used": chosen_th, "optimization": opt,
        "summary": summarize(trades), "summary_gross": summarize(trades, "gross_pct"),
        "equity_1x": equity_curve(trades, capital, margin_pct, 1.0),
        "equity_2x": equity_curve(trades, capital, margin_pct, 2.0),
        "segments": seg_res, "horizons": horizon_stats,
        "by_strategy": by_group(trades, lambda t: t["strategy"]),
        "by_symbol": by_group(trades, lambda t: t["symbol"]),
        "by_hour": by_group(trades, lambda t: t["hour"]),
        "by_direction": by_group(trades, lambda t: t["direction"]),
        "all_signal_count": n, "rejected_reasons": rejected,
        "trades": trades[-2000:],
        "notes": [
            "Teknik kalite puanı kazanma olasılığı değildir.",
            "Geçmiş emir defteri/OI/fonlama verisi kullanılmadı; bu bileşenler puandan çıkarıldı (strateji sürümü +bt).",
            "Giriş: teyit mumundan sonraki mumun açılışı + yarım spread + kayma. Aynı mumda iki bariyer: muhafazakâr zarar.",
            "Geçmiş performans gelecekteki sonuçları garanti etmez. Küçük örneklemlerde güven aralıkları geniştir.",
        ],
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
