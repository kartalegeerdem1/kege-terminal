#!/usr/bin/env bash
# KEGE TERMINAL'i bu bilgisayarda başlatır (Docker gerekir). İlk çalıştırmada yönetici hesabı oluşturulur.
set -euo pipefail
cd "$(dirname "$0")"
command -v docker >/dev/null || { echo "Docker bulunamadı. https://www.docker.com/products/docker-desktop adresinden kurun."; exit 1; }
DC="docker compose -f docker-compose.local.yml"
echo "KEGE TERMINAL derleniyor ve başlatılıyor (ilk seferde birkaç dakika sürebilir)..."
$DC up -d --build
echo "Uygulamanın açılması bekleniyor..."
for i in $(seq 1 60); do
  if $DC exec -T app python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8000/healthz',timeout=2)" >/dev/null 2>&1; then break; fi
  sleep 2
done
if ! $DC exec -T app python -m app.cli has-admin >/dev/null 2>&1; then
  echo
  echo "İlk kurulum: yönetici hesabı oluşturun (parola en az 12 karakter, büyük/küçük harf ve rakam)."
  $DC exec app python -m app.cli create-admin
fi
echo
echo "Hazır: http://localhost:8000"
grep -qE "^TELEGRAM_BOT_TOKEN=.+" .env 2>/dev/null || echo "Telegram bildirimleri için: ./telegram-kur.sh"
echo "Durdurmak için: docker compose -f docker-compose.local.yml down"
