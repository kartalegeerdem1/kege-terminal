"""Türkçe bildirim metinleri. Gerçek bildirimlerde yalnızca gerçek hesaplanmış değerler kullanılır."""
from __future__ import annotations

import html
import math
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from app.analysis.context import REGIME_TR

DISCLAIMER = "Bu kısa vadeli ve belirsiz bir teknik gözlemdir.\nFiyat değiştiğinde geçerliliğini kaybedebilir."


def fmt_price(x: float | None) -> str:
    if x is None or not math.isfinite(x):
        return "—"
    d = max(2, min(8, 5 - int(math.floor(math.log10(abs(x)))))) if x else 2
    return f"{x:,.{d}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def fmt_pct(x: float | None, digits: int = 2) -> str:
    if x is None or not math.isfinite(x):
        return "—"
    s = f"{x:+.{digits}f}".replace(".", ",")
    return f"%{s}"


def fmt_time(dt: datetime | None, tz: str = "Europe/Istanbul") -> str:
    if dt is None:
        return "—"
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(ZoneInfo(tz)).strftime("%d.%m.%Y %H:%M:%S")


def signal_message(sig: dict, checked_at: datetime, base_url: str, tz: str = "Europe/Istanbul", html_mode: bool = True) -> tuple[str, str]:
    """(başlık, gövde) döndürür. `sig` Signal satırının sözlük hâlidir."""
    risk = sig.get("risk") or {}
    ctx = sig.get("context") or {}
    e = (lambda s: html.escape(str(s))) if html_mode else (lambda s: str(s))
    direction = "LONG (yükseliş)" if sig["direction"] == "LONG" else "SHORT (düşüş)"
    evidence = (sig.get("evidence") or [])[:5]
    regime = ctx.get("regime")
    regime_tr = REGIME_TR.get(regime, "Bilinmiyor") if regime else "Bilinmiyor"
    if ctx.get("flags"):
        regime_tr += " (" + ", ".join(REGIME_TR.get(f, f) for f in ctx["flags"]) + ")"
    l1 = (risk.get("loss_at_invalidation") or {}).get("1x", {})
    l2 = (risk.get("loss_at_invalidation") or {}).get("2x", {})
    rv = (sig.get("levels") or {}).get("rel_volume")
    expires = sig.get("expires_at")
    main_risk = _main_risk(sig)
    from urllib.parse import quote
    link = f"{base_url.rstrip('/')}/grafik/{quote(sig['symbol'])}?sinyal={sig.get('id', '')}"
    title = f"KEGE TERMINAL • {sig['symbol']} {sig['direction']} • {sig.get('score', 0):.0f}/100"
    b = (lambda s: f"<b>{s}</b>") if html_mode else (lambda s: s)
    lines = [
        b("KEGE TERMINAL"),
        "",
        f"Parite: {b(e(sig['symbol']))}",
        f"Teknik senaryo: {e(direction)}",
        f"Strateji: {e(sig.get('strategy_name', sig['strategy']))}",
        f"Analiz süresi: {e(sig.get('horizon_min', 10))} dakika",
        f"Teknik kalite: {sig.get('score', 0):.0f}/100 (olasılık değildir)",
        "",
        f"Gözlem fiyatı: {fmt_price(sig.get('observed_price'))}",
        f"Teyit zamanı: {fmt_time(sig.get('confirmed_at'), tz)}",
        f"Son veri kontrolü: {fmt_time(checked_at, tz)}",
        f"Geçersizlik seviyesi: {fmt_price(risk.get('invalidation'))} ({fmt_pct(-(risk.get('distance_to_invalidation_pct') or 0))})",
        f"En yakın teknik engel: {fmt_price(risk.get('obstacle'))} ({e(risk.get('obstacle_label') or '—')})",
        "",
        "Teyitler:",
        *[f"- {e(x)}" for x in evidence],
        "",
        f"Piyasa durumu: {e(regime_tr)}",
        f"Hacim oranı: {f'{rv:.2f}x' if rv else '—'}",
        f"Alış-satış farkı: {fmt_pct(risk.get('spread_pct'), 3).replace('+', '')}",
        f"Net risk/getiri: {risk.get('net_rr') if risk.get('net_rr') is not None else '—'}",
        "",
        "Varsayımsal risk (geçersizlikte başlangıç marjı kaybı, maliyetler dahil):",
        f"1x: {fmt_pct(l1.get('net_pct'))}",
        f"2x: {fmt_pct(l2.get('net_pct'))}",
        "",
        f"Temel risk: {e(main_risk)}",
        f"Geçerlilik: {fmt_time(expires, tz)} saatine kadar",
        "",
        e(DISCLAIMER),
        "",
        f'<a href="{e(link)}">Grafiği aç</a>' if html_mode else f"Grafik: {link}",
    ]
    return title, "\n".join(lines)


def _main_risk(sig: dict) -> str:
    risk = sig.get("risk") or {}
    conflicts = (sig.get("score_components") or {}).get("_conflicts") or []
    if conflicts:
        return conflicts[0]
    if (risk.get("total_cost_pct") or 0) > 0.5 * (risk.get("potential_move_pct") or 1e9):
        return "İşlem maliyetleri potansiyel hareketin önemli kısmını oluşturuyor"
    if risk.get("funding_applies"):
        return "Analiz süresinde fonlama ödemesi var"
    return "Kısa vadeli hareketler hızla tersine dönebilir; geçersizlik seviyesi aşılabilir"


def state_message(sig: dict, kind: str, tz: str = "Europe/Istanbul") -> tuple[str, str]:
    tr = {"INVALIDATED": "geçersiz oldu", "EXPIRED": "süresi doldu"}.get(kind, kind)
    title = f"KEGE TERMINAL • {sig['symbol']} {sig['direction']} {tr}"
    body = f"KEGE TERMINAL\n\n{sig['symbol']} {sig['direction']} teknik senaryosu {tr}.\nZaman: {fmt_time(datetime.now(timezone.utc), tz)}"
    return title, body
