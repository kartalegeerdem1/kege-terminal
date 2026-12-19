#!/usr/bin/env bash
# Playwright uçtan uca testleri için yalıtılmış sunucu:
# geçici veritabanı, DEMO modu, Telegram/Web Push kimlik bilgisi YOK (gerçek mesaj gönderilmez).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
cd "$ROOT/backend"
PY="${PYTHON:-$ROOT/backend/.venv/bin/python}"
export APP_ENV=test DEFAULT_MODE=DEMO DATA_DIR="$TMP" DATABASE_URL="sqlite+aiosqlite:///$TMP/e2e.db" \
  TELEGRAM_BOT_TOKEN= TELEGRAM_CHAT_ID= VAPID_PUBLIC_KEY= VAPID_PRIVATE_KEY= \
  APP_BASE_URL="http://localhost:${E2E_PORT:-8765}" CORS_ORIGINS="http://localhost:${E2E_PORT:-8765}"
KEGE_ADMIN_PASSWORD="${KEGE_PASS:-E2eTestParola2026}" "$PY" -m app.cli create-admin --username "${KEGE_USER:-admin}"
# Testlerin hızlı sinyal üretebilmesi için DEMO zamanını hızlandır
"$PY" - <<'PY'
import asyncio
from app.db.session import sessionmaker
from app.db.settings_store import load_settings, save_settings
async def main():
    async with sessionmaker()() as db:
        await save_settings(db, {"demo_speed": 30})
asyncio.run(main())
PY
exec "$PY" -m uvicorn app.main:app --host 127.0.0.1 --port "${E2E_PORT:-8765}" --log-level warning
