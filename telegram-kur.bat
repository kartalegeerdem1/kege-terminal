@echo off
chcp 65001 >nul
REM KEGE TERMINAL - Telegram bildirim kurulumu (bir kez calistirin). Once baslat.bat ile uygulamayi kurun.
cd /d "%~dp0"
where docker >nul 2>nul || (echo Docker bulunamadi. Once Docker Desktop'i kurun ve baslat.bat'i calistirin. & pause & exit /b 1)
echo Telegram kurulum sihirbazi aciliyor...
docker compose -f docker-compose.local.yml run --rm -v "%cd%:/host" app python -m app.cli telegram-setup --env /host/.env
if errorlevel 1 (pause & exit /b 1)
echo.
echo Uygulama yeni ayarlarla yeniden baslatiliyor...
docker compose -f docker-compose.local.yml up -d || (pause & exit /b 1)
echo.
echo Tamam. Teyitli sinyaller artik Telegram'a gelecek (bilgisayar acik ve uygulama calisirken).
pause
