#!/usr/bin/env bash
# KEGE TERMINAL - Telegram bildirim kurulumu (bir kez çalıştırın). Önce ./baslat.sh ile uygulamayı kurun.
set -euo pipefail
cd "$(dirname "$0")"
command -v docker >/dev/null || { echo "Docker bulunamadı. Önce Docker'ı kurun ve ./baslat.sh'i çalıştırın."; exit 1; }
touch .env && chmod 600 .env
docker compose -f docker-compose.local.yml run --rm --user "$(id -u):$(id -g)" -v "$PWD:/host" app \
  python -m app.cli telegram-setup --env /host/.env
echo "Uygulama yeni ayarlarla yeniden başlatılıyor..."
docker compose -f docker-compose.local.yml up -d
echo "Tamam. Teyitli sinyaller artık Telegram'a gelecek (bilgisayar açık ve uygulama çalışırken)."
