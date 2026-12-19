from __future__ import annotations

from dataclasses import dataclass, field

TIMEFRAMES: dict[str, int] = {"1m": 60_000, "3m": 180_000, "5m": 300_000, "15m": 900_000, "1h": 3_600_000}


@dataclass(slots=True)
class Candle:
    open_time: int  # ms UTC
    open: float
    high: float
    low: float
    close: float
    volume: float  # base
    quote_volume: float
    trades: int
    taker_buy_base: float
    taker_buy_quote: float
    closed: bool = True

    @property
    def close_time(self) -> int:  # inclusive end as Binance (open + tf - 1)
        return self.open_time

    @classmethod
    def from_rest(cls, row: list) -> "Candle":
        return cls(
            open_time=int(row[0]), open=float(row[1]), high=float(row[2]), low=float(row[3]),
            close=float(row[4]), volume=float(row[5]), quote_volume=float(row[7]), trades=int(row[8]),
            taker_buy_base=float(row[9]), taker_buy_quote=float(row[10]), closed=True,
        )

    @classmethod
    def from_ws(cls, k: dict) -> "Candle":
        return cls(
            open_time=int(k["t"]), open=float(k["o"]), high=float(k["h"]), low=float(k["l"]),
            close=float(k["c"]), volume=float(k["v"]), quote_volume=float(k["q"]), trades=int(k["n"]),
            taker_buy_base=float(k["V"]), taker_buy_quote=float(k["Q"]), closed=bool(k["x"]),
        )

    def to_dict(self) -> dict:
        return {
            "t": self.open_time, "o": self.open, "h": self.high, "l": self.low, "c": self.close,
            "v": self.volume, "q": self.quote_volume, "n": self.trades,
            "tbq": self.taker_buy_quote, "x": self.closed,
        }


@dataclass(slots=True)
class BookTicker:
    bid: float
    bid_qty: float
    ask: float
    ask_qty: float
    event_ms: int
    recv_ms: int

    @property
    def mid(self) -> float:
        return (self.bid + self.ask) / 2

    @property
    def spread_bps(self) -> float:
        m = self.mid
        return (self.ask - self.bid) / m * 10_000 if m > 0 else float("inf")


@dataclass(slots=True)
class SymbolInfo:
    symbol: str
    base: str
    quote: str
    onboard_ms: int
    tick_size: float
    step_size: float
    underlying_type: str
    underlying_subtype: list[str] = field(default_factory=list)
