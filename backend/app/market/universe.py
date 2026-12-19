"""İzlenen evren: aktif kripto USDT sürekli (perpetual) sözleşmeleri, 24s hacme göre sıralı."""
from __future__ import annotations

from app.market.types import SymbolInfo

STABLES = {"USDT", "USDC", "BUSD", "TUSD", "FDUSD", "USDP", "DAI", "USDE", "PYUSD", "USD1", "RLUSD", "EUR", "EURI", "AEUR", "XUSD", "BFUSD"}
# Kripto olmayan dayanak türleri (Binance exchangeInfo underlyingType)
NON_CRYPTO_TYPES = {"INDEX", "EQUITY", "COMMODITY", "PREMARKET", "TRADFI", "STOCK"}
NON_CRYPTO_SUBTYPES = {"Index", "Stock", "Commodity", "Equity", "TradFi", "Metal", "Pre-Market", "Forex"}
ALWAYS = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "DOTUSDT"]


def parse_exchange_info(info: dict) -> list[SymbolInfo]:
    out = []
    for s in info.get("symbols", []):
        tick = step = 0.0
        for f in s.get("filters", []):
            if f.get("filterType") == "PRICE_FILTER":
                tick = float(f["tickSize"])
            elif f.get("filterType") == "LOT_SIZE":
                step = float(f["stepSize"])
        out.append(SymbolInfo(
            symbol=s["symbol"], base=s.get("baseAsset", ""), quote=s.get("quoteAsset", ""),
            onboard_ms=int(s.get("onboardDate", 0)), tick_size=tick, step_size=step,
            underlying_type=s.get("underlyingType", ""), underlying_subtype=list(s.get("underlyingSubType") or []),
        ))
        out[-1].__dict__["status"] = s.get("status")  # type: ignore[index]
        out[-1].__dict__["contract_type"] = s.get("contractType")  # type: ignore[index]
    return out


def eligible(info: dict, now_ms: int, min_history_days: float = 3.0) -> dict[str, dict]:
    """Uygun sembolleri ve red gerekçelerini döndürür: {symbol: {"ok": bool, "reason": str|None}}."""
    res: dict[str, dict] = {}
    for s in info.get("symbols", []):
        sym = s["symbol"]
        reason = None
        if s.get("contractType") != "PERPETUAL":
            reason = "Sürekli sözleşme değil"
        elif s.get("status") != "TRADING":
            reason = "Aktif değil / listeden çıkmış"
        elif s.get("quoteAsset") != "USDT":
            reason = "USDT kotasyonlu değil"
        elif s.get("baseAsset", "").upper() in STABLES:
            reason = "Stabil coin çifti"
        elif (s.get("underlyingType") or "").upper() in NON_CRYPTO_TYPES:
            reason = "Kripto dışı dayanak (endeks/hisse/emtia)"
        elif set(s.get("underlyingSubType") or []) & NON_CRYPTO_SUBTYPES:
            reason = "Kripto dışı alt tür"
        elif now_ms - int(s.get("onboardDate", 0)) < min_history_days * 86_400_000:
            reason = "Yetersiz geçmiş"
        res[sym] = {"ok": reason is None, "reason": reason}
    return res


def rank_universe(info: dict, tickers: list[dict], now_ms: int, size: int, always: list[str] | None = None,
                  min_quote_volume: float = 20_000_000.0, spreads_bps: dict[str, float] | None = None,
                  max_spread_bps: float = 8.0) -> tuple[list[str], dict[str, str]]:
    """Uygun semboller arasından 24s kotasyon hacmine göre ilk `size` sembol + her zaman dahil olanlar."""
    always = always or ALWAYS
    elig = eligible(info, now_ms)
    vol = {t["symbol"]: float(t.get("quoteVolume", 0) or 0) for t in tickers}
    excluded: dict[str, str] = {}
    cands = []
    for sym, e in elig.items():
        if not e["ok"]:
            excluded[sym] = e["reason"]
            continue
        if vol.get(sym, 0) < min_quote_volume:
            excluded[sym] = "Aşırı düşük likidite (24s hacim)"
            continue
        if spreads_bps and spreads_bps.get(sym, 0) > max_spread_bps * 2:
            excluded[sym] = "Aşırı spread"
            continue
        cands.append(sym)
    cands.sort(key=lambda s: vol.get(s, 0), reverse=True)
    chosen: list[str] = []
    for s in always:
        if elig.get(s, {}).get("ok") and s not in chosen:
            chosen.append(s)
    for s in cands:
        if len(chosen) >= size:
            break
        if s not in chosen:
            chosen.append(s)
    return chosen, excluded
