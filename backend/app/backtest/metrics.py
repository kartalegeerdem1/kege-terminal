"""Performans metrikleri ve istatistiksel belirsizlik."""
from __future__ import annotations

import math
import statistics
from collections import defaultdict
from datetime import datetime, timezone
from zoneinfo import ZoneInfo


def wilson(wins: int, n: int, z: float = 1.96) -> tuple[float | None, float | None]:
    if n == 0:
        return None, None
    p = wins / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return round((c - h) * 100, 2), round((c + h) * 100, 2)


def mean_ci(xs: list[float], z: float = 1.96) -> tuple[float | None, float | None]:
    if len(xs) < 2:
        return None, None
    m, s = statistics.fmean(xs), statistics.stdev(xs)
    h = z * s / math.sqrt(len(xs))
    return round(m - h, 4), round(m + h, 4)


def summarize(trades: list[dict], key: str = "net_pct") -> dict:
    n = len(trades)
    if n == 0:
        return {"count": 0, "note": "Örnek yok"}
    rets = [t[key] for t in trades]
    wins = [r for r in rets if r > 0]
    losses = [r for r in rets if r <= 0]
    gp, gl = sum(wins), -sum(losses)
    max_cl = cl = 0
    for r in rets:
        cl = cl + 1 if r <= 0 else 0
        max_cl = max(max_cl, cl)
    lo, hi = wilson(len(wins), n)
    mlo, mhi = mean_ci(rets)
    return {
        "count": n, "wins": len(wins), "losses": len(losses),
        "win_rate": round(len(wins) / n * 100, 2), "win_rate_ci95": [lo, hi],
        "avg_return_pct": round(statistics.fmean(rets), 4), "avg_return_ci95": [mlo, mhi],
        "median_return_pct": round(statistics.median(rets), 4),
        "profit_factor": round(gp / gl, 3) if gl > 0 else None,
        "expectancy_pct": round(statistics.fmean(rets), 4),
        "max_consecutive_losses": max_cl,
        "avg_holding_min": round(statistics.fmean(t["holding_min"] for t in trades), 2),
        "avg_mfe_pct": round(statistics.fmean(t["mfe_pct"] for t in trades), 4),
        "avg_mae_pct": round(statistics.fmean(t["mae_pct"] for t in trades), 4),
        "ambiguous": sum(1 for t in trades if t.get("ambiguous")),
        "gross_avg_pct": round(statistics.fmean(t["gross_pct"] for t in trades), 4),
        "small_sample_warning": n < 30,
    }


def equity_curve(trades: list[dict], capital: float, margin_pct: float, leverage: float) -> dict:
    eq = capital
    peak = capital
    max_dd = 0.0
    curve = []
    for t in sorted(trades, key=lambda x: x["exit_ms"]):
        margin = eq * margin_pct / 100
        pnl = margin * leverage * t["net_pct"] / 100
        eq += pnl
        peak = max(peak, eq)
        dd = (eq / peak - 1) * 100
        max_dd = min(max_dd, dd)
        curve.append({"t": t["exit_ms"], "equity": round(eq, 2), "drawdown_pct": round(dd, 3)})
    return {"final": round(eq, 2), "return_pct": round((eq / capital - 1) * 100, 3), "max_drawdown_pct": round(max_dd, 3), "curve": curve}


def by_group(trades: list[dict], keyf) -> dict:
    g = defaultdict(list)
    for t in trades:
        g[keyf(t)].append(t)
    return {str(k): summarize(v) for k, v in sorted(g.items(), key=lambda kv: str(kv[0]))}


def hour_tr(ms: int, tz: str = "Europe/Istanbul") -> int:
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).astimezone(ZoneInfo(tz)).hour
