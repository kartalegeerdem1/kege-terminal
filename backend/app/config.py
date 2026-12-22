"""Uygulama yapılandırması. Tüm gizli değerler ortam değişkenlerinden okunur."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Genel
    app_env: str = Field("development", description="development | production | test")
    app_base_url: str = "http://localhost:8000"
    database_url: str = f"sqlite+aiosqlite:///{BASE_DIR / 'data' / 'kege.db'}"
    data_dir: Path = BASE_DIR / "data"
    cors_origins: str = "http://localhost:5173,http://localhost:8000"
    log_level: str = "INFO"
    session_ttl_hours: int = 24 * 14
    cookie_secure: bool = False
    # Yalnızca uygulama ters vekil (Caddy) arkasındaysa ve doğrudan erişilemiyorsa true yapın.
    trust_proxy_headers: bool = False
    frontend_dist: Path = BASE_DIR.parent / "frontend" / "dist"

    # Tarayıcı (scanner) süreci
    scanner_enabled: bool = True
    # DEMO | LIVE_MARKET_DATA | PAPER_TRADING (ilk açılış varsayılanı; sonra veritabanında saklanır)
    default_mode: str = "LIVE_MARKET_DATA"

    # Binance (yalnızca herkese açık piyasa verisi)
    binance_rest_url: str = "https://fapi.binance.com"
    binance_ws_market_url: str = "wss://fstream.binance.com/market"
    binance_ws_public_url: str = "wss://fstream.binance.com/public"
    binance_archive_url: str = "https://data.binance.vision"
    rest_weight_budget_per_min: int = 1200  # Binance sınırı 2400; yarısını kullan

    # Bildirimler
    telegram_bot_token: SecretStr | None = None
    telegram_chat_id: str | None = None
    vapid_public_key: str | None = None
    vapid_private_key: SecretStr | None = None
    vapid_subject: str = "mailto:admin@localhost"

    @property
    def is_testnet(self) -> bool:
        """Binance test ağı: fiyatlar gerçek piyasa fiyatı DEĞİLDİR; yalnızca bağlantı doğrulaması için."""
        return any("binancefuture.com" in u for u in (self.binance_rest_url, self.binance_ws_market_url, self.binance_ws_public_url))

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")

    @property
    def cors_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def telegram_configured(self) -> bool:
        return bool(self.telegram_bot_token and self.telegram_bot_token.get_secret_value() and self.telegram_chat_id)

    @property
    def webpush_configured(self) -> bool:
        return bool(self.vapid_public_key and self.vapid_private_key and self.vapid_private_key.get_secret_value())


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    s.data_dir.mkdir(parents=True, exist_ok=True)
    return s
