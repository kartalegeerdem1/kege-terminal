#!/usr/bin/env bash
# Veritabanı yedeği. Docker Compose kurulumunda PostgreSQL dökümü, yerelde SQLite kopyası alır.
# Kullanım: scripts/backup.sh   (yedekler ./backups/ klasörüne yazılır, son 14 yedek tutulur)
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OUT="$ROOT/backups"; mkdir -p "$OUT"
TS="$(date -u +%Y%m%dT%H%M%SZ)"
cd "$ROOT"
if docker compose ps db >/dev/null 2>&1 && [ -n "$(docker compose ps -q db)" ]; then
  docker compose exec -T db pg_dump -U kege -d kege --format=custom > "$OUT/kege-$TS.dump"
  echo "PostgreSQL yedeği: $OUT/kege-$TS.dump"
elif [ -f backend/data/kege.db ]; then
  PY="${PYTHON:-backend/.venv/bin/python}"
  "$PY" -c "import sqlite3,sys; s=sqlite3.connect(sys.argv[1]); d=sqlite3.connect(sys.argv[2]); s.backup(d); d.close()" \
    backend/data/kege.db "$OUT/kege-$TS.db"
  echo "SQLite yedeği: $OUT/kege-$TS.db"
else
  echo "Yedeklenecek veritabanı bulunamadı." >&2; exit 1
fi
ls -1t "$OUT" | tail -n +15 | while read -r f; do rm -f "$OUT/$f"; done
