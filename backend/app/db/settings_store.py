"""Kalıcı kullanıcı ayarları (veritabanında JSON)."""
from __future__ import annotations

import copy
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Setting

DEFAULT_SETTINGS: dict[str, Any] = {
    "mode": None,  # None => config.default_mode
    "monitoring": {"running": True, "until": None},  # until: ISO UTC veya None (sürekli)
    "universe_size": 50,
    "always_include": ["BTCUSDT", "ETHUSDT", "SOLUSDT", "DOTUSDT"],
    "watchlist": [],
    "favorites": [],
    "min_quote_volume_24h": 20_000_000.0,
    "max_spread_bps": 8.0,
    "min_depth_usdt": 25_000.0,
    "score_threshold": 70.0,
    "alert_threshold": 85.0,
    "score_weights": {
        "structure": 20, "volume": 20, "mtf": 15, "orderflow": 15,
        "context": 10, "liquidity": 10, "risk_reward": 10,
    },
    "strategies": {"A": True, "B": True, "C": True, "D": True, "E": True, "F": True},
    "horizon_minutes": 10,
    "max_data_age_s": 5.0,
    "alert_expiry_s": 90,
    "max_move_since_confirm_atr": 0.5,
    "max_chase_atr": 1.5,
    "min_net_rr": 1.2,
    "fees": {"maker_pct": 0.02, "taker_pct": 0.05},
    "slippage_bps": 2.0,
    "notifications": {
        "telegram": True, "webpush": True, "inapp": True, "sound": False,
        "invalidation": False, "expiration": False, "cooldown_min": 15,
    },
    "paper": {
        "enabled": True, "starting_balance": 10_000.0, "margin_pct": 10.0,
        "leverage": 1.0, "latency_ms": 500, "min_score": 70.0, "max_open": 5,
    },
    "timezone": "Europe/Istanbul",
}


def _merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


async def load_settings(db: AsyncSession) -> dict[str, Any]:
    row = await db.get(Setting, "user")
    return _merge(DEFAULT_SETTINGS, row.value if row else {})


async def save_settings(db: AsyncSession, patch: dict[str, Any]) -> dict[str, Any]:
    row = await db.get(Setting, "user")
    current = row.value if row else {}
    merged = _merge(current, patch)
    if row:
        row.value = merged
    else:
        db.add(Setting(key="user", value=merged))
    await db.commit()
    return _merge(DEFAULT_SETTINGS, merged)
