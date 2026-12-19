"""Geçmiş 1m mum verisi: istek üzerine artımlı indirilir, yerelde (gün başına gzip CSV) önbelleğe alınır.

Kaynak sırası:
1. Yerel önbellek
2. Binance REST /fapi/v1/klines (ağırlık sınırına uyarak, 1500'lük parçalar)
3. Binance resmi geçmiş veri arşivi (data.binance.vision, günlük ZIP) — REST erişilemezse
Sahte veri ASLA üretilmez; eksik günler raporlanır.
"""
from __future__ import annotations

import csv
import gzip
import io
import logging
import zipfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import httpx

from app.market.binance_rest import BinanceRest, BinanceUnavailable
from app.market.types import Candle

log = logging.getLogger(__name__)
DAY = 86_400_000


def _cache_file(root: Path, symbol: str, d: date) -> Path:
    return root / "klines" / symbol / "1m" / f"{d.isoformat()}.csv.gz"


def _write(path: Path, rows: list[Candle]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with gzip.open(tmp, "wt", newline="") as fh:
        w = csv.writer(fh)
        for c in rows:
            w.writerow([c.open_time, c.open, c.high, c.low, c.close, c.volume, c.quote_volume, c.trades, c.taker_buy_base, c.taker_buy_quote])
    tmp.replace(path)


def _read(path: Path) -> list[Candle]:
    out = []
    with gzip.open(path, "rt") as fh:
        for r in csv.reader(fh):
            out.append(Candle(int(r[0]), float(r[1]), float(r[2]), float(r[3]), float(r[4]), float(r[5]), float(r[6]), int(r[7]), float(r[8]), float(r[9]), True))
    return out


def parse_archive_csv(text: str) -> list[Candle]:
    out = []
    for r in csv.reader(io.StringIO(text)):
        if not r or not r[0].isdigit():
            continue  # başlık satırı
        out.append(Candle.from_rest(r))
    return out


class HistoricalData:
    def __init__(self, cache_root: Path, rest: BinanceRest | None, archive_url: str = "https://data.binance.vision",
                 client: httpx.AsyncClient | None = None) -> None:
        self.root = cache_root
        self.rest = rest
        self.archive_url = archive_url.rstrip("/")
        self._client = client or httpx.AsyncClient(timeout=30)
        self.source_log: list[str] = []
        self._rest_down = False

    async def _from_rest(self, symbol: str, d: date) -> list[Candle] | None:
        if self.rest is None or self._rest_down:
            return None
        start = int(datetime(d.year, d.month, d.day, tzinfo=timezone.utc).timestamp() * 1000)
        out: list[Candle] = []
        cur = start
        try:
            while cur < start + DAY:
                cs = await self.rest.klines(symbol, "1m", 1500, start=cur, end=start + DAY - 1)
                if not cs:
                    break
                out.extend(cs)
                cur = cs[-1].open_time + 60_000
        except BinanceUnavailable as e:
            # Kısıtlama/erişim hatasından sonra her gün için yeniden denemeyiz (gereksiz istek ve kayıt kirliliği)
            self._rest_down = True
            self.source_log.append(f"REST kullanılamadı ({e}); bu çalıştırmada data.binance.vision arşivi kullanılacak")
            return None
        return out

    async def _from_archive(self, symbol: str, d: date) -> list[Candle] | None:
        url = f"{self.archive_url}/data/futures/um/daily/klines/{symbol}/1m/{symbol}-1m-{d.isoformat()}.zip"
        try:
            r = await self._client.get(url)
        except httpx.HTTPError as e:
            self.source_log.append(f"Arşiv hatası {d}: {type(e).__name__}")
            return None
        if r.status_code != 200:
            return None
        with zipfile.ZipFile(io.BytesIO(r.content)) as z:
            name = z.namelist()[0]
            return parse_archive_csv(z.read(name).decode())

    async def day(self, symbol: str, d: date, today: date | None = None) -> list[Candle]:
        today = today or datetime.now(timezone.utc).date()
        path = _cache_file(self.root, symbol, d)
        if path.exists():
            return _read(path)
        rows = await self._from_rest(symbol, d)
        src = "REST"
        if rows is None:
            rows = await self._from_archive(symbol, d)
            src = "arşiv"
        if rows is None:
            self.source_log.append(f"{symbol} {d}: veri bulunamadı")
            return []
        rows = [c for c in rows if c.open_time // DAY * DAY == int(datetime(d.year, d.month, d.day, tzinfo=timezone.utc).timestamp() * 1000)]
        if d < today and len(rows) >= 1440 - 5:
            _write(path, rows)  # yalnızca tamamlanmış günler önbelleğe alınır
        self.source_log.append(f"{symbol} {d}: {len(rows)} mum ({src})")
        return rows

    async def range(self, symbol: str, start: date, end: date, progress=None) -> list[Candle]:
        out: list[Candle] = []
        days = (end - start).days + 1
        for k in range(days):
            d = start + timedelta(days=k)
            out.extend(await self.day(symbol, d))
            if progress:
                progress((k + 1) / days)
        out.sort(key=lambda c: c.open_time)
        dedup: list[Candle] = []
        for c in out:
            if not dedup or c.open_time > dedup[-1].open_time:
                dedup.append(c)
        return dedup

    async def close(self) -> None:
        await self._client.aclose()
