"""Binance USDⓈ-M Futures herkese açık REST istemcisi (özel hesap uç noktası yok)."""
from __future__ import annotations

import asyncio
import logging
import random
import time
from typing import Any

import httpx

from app.market.ratelimit import WeightLimiter
from app.market.types import Candle

log = logging.getLogger(__name__)


class BinanceUnavailable(Exception):
    """API erişilemez, kısıtlı veya geçersiz veri döndürüyor."""

    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


def kline_weight(limit: int) -> int:
    if limit < 100:
        return 1
    if limit < 500:
        return 2
    if limit <= 1000:
        return 5
    return 10


class BinanceRest:
    def __init__(self, base_url: str, limiter: WeightLimiter, client: httpx.AsyncClient | None = None) -> None:
        self.base_url = base_url.rstrip("/")
        self.limiter = limiter
        self._client = client or httpx.AsyncClient(timeout=httpx.Timeout(10.0, connect=5.0))
        self.time_offset_ms = 0  # server - local
        self.last_ok_ms: int | None = None
        self.last_error: str | None = None
        self.error_count = 0
        self.request_count = 0
        self.restricted = False

    async def close(self) -> None:
        await self._client.aclose()

    async def _get(self, path: str, params: dict[str, Any] | None = None, weight: int = 1, retries: int = 3) -> Any:
        delay = 0.5
        for attempt in range(retries + 1):
            await self.limiter.acquire(weight)
            try:
                self.request_count += 1
                r = await self._client.get(f"{self.base_url}{path}", params=params)
            except (httpx.TransportError, httpx.TimeoutException) as e:
                self.error_count += 1
                self.last_error = f"Ağ hatası: {type(e).__name__}"
                if attempt == retries:
                    raise BinanceUnavailable(self.last_error) from e
                await asyncio.sleep(delay + random.uniform(0, delay))
                delay *= 2
                continue
            used = r.headers.get("x-mbx-used-weight-1m") or r.headers.get("X-MBX-USED-WEIGHT-1M")
            if used and used.isdigit():
                self.limiter.report_server_usage(int(used))
            if r.status_code == 200:
                try:
                    data = r.json()
                except ValueError as e:
                    self.error_count += 1
                    self.last_error = "Geçersiz JSON yanıtı"
                    raise BinanceUnavailable(self.last_error, 200) from e
                self.last_ok_ms = int(time.time() * 1000)
                self.last_error = None
                self.restricted = False
                return data
            self.error_count += 1
            if r.status_code in (429, 418):
                retry_after = float(r.headers.get("Retry-After", "60"))
                self.limiter.block_for(retry_after)
                self.last_error = f"Hız sınırı ({r.status_code}); {retry_after:.0f} sn bekleniyor"
                log.warning(self.last_error)
                if r.status_code == 418 or attempt == retries:
                    raise BinanceUnavailable(self.last_error, r.status_code)
                continue
            if r.status_code in (451, 403):
                self.restricted = True
                self.last_error = "Binance bu konumdan erişimi kısıtlıyor (HTTP %d). Kısıtlama aşılmaya çalışılmaz." % r.status_code
                raise BinanceUnavailable(self.last_error, r.status_code)
            if 500 <= r.status_code < 600 and attempt < retries:
                self.last_error = f"Sunucu hatası {r.status_code}"
                await asyncio.sleep(delay + random.uniform(0, delay))
                delay *= 2
                continue
            self.last_error = f"HTTP {r.status_code}: {r.text[:200]}"
            raise BinanceUnavailable(self.last_error, r.status_code)
        raise BinanceUnavailable("Bilinmeyen hata")

    # --- Uç noktalar (resmi belgeler: developers.binance.com, USDⓈ-M Futures) ---
    async def server_time(self) -> int:
        t0 = time.time() * 1000
        data = await self._get("/fapi/v1/time", weight=1)
        t1 = time.time() * 1000
        st = int(data["serverTime"])
        self.time_offset_ms = int(st - (t0 + t1) / 2)
        return st

    def now_ms(self) -> int:
        return int(time.time() * 1000) + self.time_offset_ms

    async def exchange_info(self) -> dict:
        return await self._get("/fapi/v1/exchangeInfo", weight=1)

    async def ticker_24h(self) -> list[dict]:
        return await self._get("/fapi/v1/ticker/24hr", weight=40)

    async def premium_index(self) -> list[dict]:
        return await self._get("/fapi/v1/premiumIndex", weight=10)

    async def klines(self, symbol: str, interval: str, limit: int = 500, start: int | None = None, end: int | None = None) -> list[Candle]:
        params: dict[str, Any] = {"symbol": symbol, "interval": interval, "limit": limit}
        if start is not None:
            params["startTime"] = start
        if end is not None:
            params["endTime"] = end
        rows = await self._get("/fapi/v1/klines", params, weight=kline_weight(limit))
        if not isinstance(rows, list):
            raise BinanceUnavailable("Beklenmeyen mum yanıtı")
        return [Candle.from_rest(r) for r in rows]

    async def open_interest(self, symbol: str) -> dict:
        return await self._get("/fapi/v1/openInterest", {"symbol": symbol}, weight=1)

    async def open_interest_hist(self, symbol: str, period: str = "5m", limit: int = 30) -> list[dict]:
        return await self._get("/futures/data/openInterestHist", {"symbol": symbol, "period": period, "limit": limit}, weight=1)

    async def funding_rate(self, symbol: str, limit: int = 10) -> list[dict]:
        return await self._get("/fapi/v1/fundingRate", {"symbol": symbol, "limit": limit}, weight=1)

    async def depth(self, symbol: str, limit: int = 1000) -> dict:
        w = {5: 2, 10: 2, 20: 2, 50: 2, 100: 5, 500: 10, 1000: 20}.get(limit, 20)
        return await self._get("/fapi/v1/depth", {"symbol": symbol, "limit": limit}, weight=w)
