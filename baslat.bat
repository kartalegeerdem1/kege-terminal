@echo off
chcp 65001 >nul
REM KEGE TERMINAL'i bu bilgisayarda baslatir (Docker Desktop gerekir).
cd /d "%~dp0"
where docker >nul 2>nul || (echo Docker bulunamadi. https://www.docker.com/products/docker-desktop adresinden kurun. & pause & exit /b 1)
echo KEGE TERMINAL derleniyor ve baslatiliyor (ilk seferde birkac dakika surebilir)...
docker compose -f docker-compose.local.yml up -d --build || (pause & exit /b 1)
echo Uygulamanin acilmasi bekleniyor...
for /l %%i in (1,1,60) do (
  docker compose -f docker-compose.local.yml exec -T app python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8000/healthz',timeout=2)" >nul 2>nul && goto ready
  timeout /t 2 /nobreak >nul
)
:ready
docker compose -f docker-compose.local.yml exec -T app python -m app.cli has-admin >nul 2>nul
if errorlevel 1 (
  echo.
  echo Ilk kurulum: yonetici hesabi olusturun - parola en az 12 karakter, buyuk/kucuk harf ve rakam.
  docker compose -f docker-compose.local.yml exec app python -m app.cli create-admin
)
echo.
echo Hazir: http://localhost:8000
findstr /r /c:"^TELEGRAM_BOT_TOKEN=..*" .env >nul 2>nul || echo Telegram bildirimleri icin: telegram-kur.bat dosyasini calistirin.
start http://localhost:8000
pause
