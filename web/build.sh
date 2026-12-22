#!/usr/bin/env bash
# KEGE Mobil statik sitesini web/dist içine üretir (GitHub Pages veya herhangi bir statik barındırma için).
set -euo pipefail
cd "$(dirname "$0")"
ROOT=..
rm -rf dist && mkdir -p dist/vendor dist/icons
cp index.html style.css app.js worker.js manifest.webmanifest dist/
cp "$ROOT"/frontend/public/icons/*.png dist/icons/
LWC="$ROOT/frontend/node_modules/lightweight-charts/dist/lightweight-charts.standalone.production.js"
[ -f "$LWC" ] || { echo "Önce: (cd frontend && npm ci)"; exit 1; }
cp "$LWC" dist/vendor/
# Sunucu sürümüyle aynı Python analiz modülleri (veritabanı/ağ kodu dahil edilmez)
(cd "$ROOT/backend" && python3 - <<'PY'
import zipfile, pathlib
files = ["app/__init__.py", "app/defaults.py", "app/market/__init__.py", "app/market/candles.py",
         "app/market/orderbook.py", "app/market/types.py", "app/market/universe.py"]
for d in ("app/analysis", "app/signals", "app/browser"):
    files += [str(p) for p in sorted(pathlib.Path(d).glob("*.py"))]
with zipfile.ZipFile("../web/dist/kege_py.zip", "w", zipfile.ZIP_DEFLATED) as z:
    for f in files:
        z.write(f)
print(len(files), "Python dosyası paketlendi")
PY
)
BUILD=$(cat dist/*.js dist/*.html dist/*.css dist/kege_py.zip | sha256sum | cut -c1-12)
sed "s/__BUILD__/$BUILD/" sw.js > dist/sw.js
touch dist/.nojekyll
echo "Hazır: web/dist (sürüm $BUILD)"
