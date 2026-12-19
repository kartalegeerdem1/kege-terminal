"""Otomatik sanal portföy. Yalnızca simülasyon; borsa hesabına hiçbir bağlantı yoktur."""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.db.models import PaperAccount, PaperPosition
from app.db.session import sessionmaker
from app.paper.accounting import entry_fill, exit_fill, position_pnl

log = logging.getLogger(__name__)


class PaperEngine:
    def __init__(self, get_quote, broadcast=None) -> None:
        """get_quote(symbol) -> (bid, ask, age_ms) | None"""
        self.get_quote = get_quote
        self.broadcast = broadcast or (lambda m: None)
        self.open: dict[int, PaperPosition] = {}  # bellekteki açık pozisyonlar
        self._lock = asyncio.Lock()
        self.mode: str | None = None
        self._funding: dict[int, tuple[int, float]] = {}  # pozisyon -> (sonraki fonlama zamanı ms, son görülen oran)

    async def account(self, mode: str, starting: float = 10_000.0) -> PaperAccount:
        async with sessionmaker()() as db:
            acc = (await db.execute(select(PaperAccount).where(PaperAccount.mode == mode))).scalar_one_or_none()
            if acc is None:
                acc = PaperAccount(mode=mode, starting_balance=starting, balance=starting)
                db.add(acc)
                await db.commit()
            return acc

    async def load_open(self, mode: str) -> None:
        self.mode = mode
        acc = await self.account(mode)
        async with sessionmaker()() as db:
            rows = (await db.execute(select(PaperPosition).where(PaperPosition.account_id == acc.id, PaperPosition.status == "OPEN"))).scalars().all()
        self.open = {p.id: p for p in rows}

    async def on_signal(self, mode: str, sig: dict, settings: dict) -> PaperPosition | None:
        ps = settings["paper"]
        if not ps.get("enabled") or (sig.get("score") or 0) < ps.get("min_score", 70):
            return None
        if any(p.symbol == sig["symbol"] for p in self.open.values()) or len(self.open) >= ps.get("max_open", 5):
            return None
        await asyncio.sleep(ps.get("latency_ms", 500) / 1000)  # giriş gecikmesi simülasyonu
        q = self.get_quote(sig["symbol"])
        if q is None or q[2] is None or q[2] > settings["max_data_age_s"] * 1000:
            log.info("Sanal giriş atlandı: güncel fiyat yok (%s)", sig["symbol"])
            return None
        bid, ask, _ = q
        risk = sig.get("risk") or {}
        stop = risk.get("invalidation")
        if stop is None:
            return None
        sign = 1 if sig["direction"] == "LONG" else -1
        px_now = ask if sign > 0 else bid
        if (px_now - stop) * sign <= 0:
            return None  # gecikme sırasında geçersizlik aşıldı
        async with self._lock:
            acc = await self.account(mode, ps.get("starting_balance", 10_000.0))
            lev = float(ps.get("leverage", 1.0))
            margin = acc.balance * ps.get("margin_pct", 10.0) / 100
            if margin <= 0:
                return None
            notional = margin * lev
            fill = entry_fill(sig["direction"], bid, ask, notional, settings.get("slippage_bps", 2.0))
            qty = notional / fill.price
            now = datetime.now(timezone.utc)
            pos = PaperPosition(
                account_id=acc.id, signal_id=sig.get("id"), symbol=sig["symbol"], strategy=sig["strategy"],
                direction=sig["direction"], status="OPEN", leverage=lev, margin=margin, notional=notional,
                quantity=qty, entry_price=fill.price, stop_price=float(stop), target_price=risk.get("obstacle"),
                fees=notional * settings["fees"]["taker_pct"] / 100, slippage_cost=fill.slippage_cost,
                opened_at=now, deadline_at=now + timedelta(minutes=settings.get("horizon_minutes", 10)),
            )
            async with sessionmaker()() as db:
                db.add(pos)
                await db.commit()
            self.open[pos.id] = pos
        self.broadcast({"type": "paper", "event": "open", "symbol": pos.symbol, "id": pos.id})
        return pos

    async def on_tick(self, symbol: str, bid: float, ask: float, now: datetime, settings: dict, funding: tuple | None = None) -> None:
        now_ms = int(now.timestamp() * 1000)
        for pid, p in list(self.open.items()):
            if p.symbol != symbol:
                continue
            sign = 1 if p.direction == "LONG" else -1
            self._apply_funding(pid, p, sign, (bid + ask) / 2, now_ms, funding)
            mark = bid if sign > 0 else ask
            move = (mark - p.entry_price) / p.entry_price * 100 * sign
            p.mfe_pct = max(p.mfe_pct, move)
            p.mae_pct = min(p.mae_pct, move)
            reason = None
            if (mark - p.stop_price) * sign <= 0:
                reason = "INVALIDATION"
            elif p.target_price is not None and (mark - p.target_price) * sign >= 0:
                reason = "TARGET"
            elif now >= p.deadline_at:
                reason = "TIME_EXIT"
            if reason:
                await self.close(pid, bid, ask, reason, settings, now)

    def _apply_funding(self, pid: int, p: PaperPosition, sign: int, mid: float, now_ms: int, funding: tuple | None) -> None:
        """Pozisyon açıkken bir fonlama anı geçerse nakit akışını uygular: oran > 0 ise LONG öder, SHORT alır.
        (Gerçek borsadaki gibi lehte fonlama da kaydedilir; risk tahmininde ise yalnızca aleyhte fonlama maliyet sayılır.)"""
        prev = self._funding.get(pid)
        if prev and now_ms >= prev[0]:
            p.funding_cost = (p.funding_cost or 0.0) + p.quantity * mid * prev[1] * sign
            self._funding.pop(pid, None)
        if funding and funding[0] is not None and funding[1]:
            rate, next_ms = float(funding[0]), int(funding[1])
            if next_ms > now_ms:
                self._funding[pid] = (next_ms, rate)

    async def close(self, pid: int, bid: float, ask: float, reason: str, settings: dict, now: datetime | None = None) -> None:
        async with self._lock:
            p = self.open.pop(pid, None)
            self._funding.pop(pid, None)
            if p is None:
                return
            now = now or datetime.now(timezone.utc)
            fill = exit_fill(p.direction, bid, ask, p.notional, settings.get("slippage_bps", 2.0))
            r = position_pnl(p.direction, p.entry_price, fill.price, p.quantity, settings["fees"]["taker_pct"], p.funding_cost)
            async with sessionmaker()() as db:
                pos = await db.get(PaperPosition, pid)
                acc = await db.get(PaperAccount, p.account_id)
                pos.status = "CLOSED"
                pos.exit_price = fill.price
                pos.exit_reason = reason
                pos.fees = r["fees"]
                pos.slippage_cost = p.slippage_cost + fill.slippage_cost
                pos.funding_cost = p.funding_cost or 0.0
                pos.gross_pnl = r["gross"]
                pos.net_pnl = r["net"]
                ret_on_notional = r["net"] / p.notional
                pos.pnl_2x = ret_on_notional * p.margin * 2
                pos.mfe_pct, pos.mae_pct = p.mfe_pct, p.mae_pct
                pos.closed_at = now
                acc.balance += r["net"]
                await db.commit()
        self.broadcast({"type": "paper", "event": "close", "symbol": p.symbol, "id": pid, "reason": reason})
