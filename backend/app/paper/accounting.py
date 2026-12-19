"""Sanal işlem muhasebesi (saf fonksiyonlar). Gerçek hesap veya borsa bağlantısı YOKTUR."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Fill:
    price: float
    slippage_cost: float  # USDT


def entry_fill(direction: str, bid: float, ask: float, notional: float, slippage_bps: float) -> Fill:
    """Alım ASK'tan, satış BID'den; üzerine tek yön kayma uygulanır."""
    if direction == "LONG":
        px = ask * (1 + slippage_bps / 1e4)
        return Fill(px, notional * slippage_bps / 1e4)
    px = bid * (1 - slippage_bps / 1e4)
    return Fill(px, notional * slippage_bps / 1e4)


def exit_fill(direction: str, bid: float, ask: float, notional: float, slippage_bps: float) -> Fill:
    if direction == "LONG":
        return Fill(bid * (1 - slippage_bps / 1e4), notional * slippage_bps / 1e4)
    return Fill(ask * (1 + slippage_bps / 1e4), notional * slippage_bps / 1e4)


def position_pnl(direction: str, entry: float, exit_: float, qty: float, taker_pct: float, funding_cost: float = 0.0) -> dict:
    sign = 1 if direction == "LONG" else -1
    gross = (exit_ - entry) * qty * sign
    fees = (entry * qty + exit_ * qty) * taker_pct / 100
    net = gross - fees - funding_cost
    return {"gross": gross, "fees": fees, "net": net, "return_pct": (exit_ - entry) / entry * 100 * sign}


def scaled_pnl(net_return_on_notional: float, margin: float, leverage: float) -> float:
    """Eşit başlangıç marjıyla farklı kaldıraçta varsayımsal net K/Z."""
    return net_return_on_notional * margin * leverage
