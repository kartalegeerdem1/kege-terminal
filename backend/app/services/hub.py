"""Ön yüz WebSocket yayın merkezi (sınırlı kuyruklar; yavaş istemciler veri alımını engellemez)."""
from __future__ import annotations

import asyncio
import json


class Hub:
    def __init__(self) -> None:
        self.clients: set[asyncio.Queue] = set()

    def register(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=200)
        self.clients.add(q)
        return q

    def unregister(self, q: asyncio.Queue) -> None:
        self.clients.discard(q)

    def broadcast(self, msg: dict) -> None:
        data = json.dumps(msg, default=str, ensure_ascii=False)
        for q in list(self.clients):
            try:
                q.put_nowait(data)
            except asyncio.QueueFull:
                try:
                    q.get_nowait()
                    q.put_nowait(data)
                except Exception:
                    pass


hub = Hub()
