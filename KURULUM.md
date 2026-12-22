# Yerel Kurulum

## En kolay yol: kendi bilgisayarınızda tek komut (önerilen)

Alan adı, sunucu veya ücretli hizmet gerekmez. Bilgisayarınız açık olduğu sürece çalışır.

1. [Docker Desktop](https://www.docker.com/products/docker-desktop) kurun ve açın.
2. Proje klasöründe:
   - **Windows:** `baslat.bat` dosyasına çift tıklayın.
   - **macOS / Linux:** terminalde `./baslat.sh`
3. İlk çalıştırmada yönetici kullanıcı adı ve parolası sorulur (parola en az 12 karakter, büyük/küçük harf ve rakam).
4. Tarayıcıda **http://localhost:8000** açılır.

Telefondan erişim: telefon ve bilgisayar aynı Wi-Fi'deyken `http://<bilgisayarın-IP-adresi>:8000`
(IP'yi Windows'ta `ipconfig`, macOS'ta Sistem Ayarları → Ağ altında görürsünüz). Bu durumda proje klasöründe bir `.env`
dosyası oluşturup şunu ekleyin, sonra betiği yeniden çalıştırın:

```ini
CORS_ORIGINS=http://localhost:8000,http://192.168.1.20:8000
APP_BASE_URL=http://192.168.1.20:8000
```

**Telegram bildirimleri:** `telegram-kur.bat` (Windows) veya `./telegram-kur.sh` dosyasını çalıştırın. Sihirbaz bot anahtarını
sorar, chat ID'yi kendisi bulur, `.env` dosyasına yazar ve test mesajı gönderir (ayrıntı: TELEGRAM_KURULUM.md).
Bu kurulum HTTPS kullanmadığı için tarayıcı Web Push çalışmaz; bildirimler Telegram ile gelir.

### Windows bilgisayarda 7/24 çalıştırma

Uygulama, bilgisayar açık ve Docker Desktop çalışırken sürekli tarar; iPad veya telefon kapalıyken de Telegram'a sinyal gönderir.

1. **Uykuyu kapatın:** Ayarlar → Sistem → Güç (ve pil) → Ekran ve uyku → "Takılıyken, cihazı şu süreden sonra uyku moduna al": **Hiçbir zaman**.
   Ekranın kapanması sorun değildir; yalnızca bilgisayar uyumamalıdır.
2. **Docker Desktop açılışta başlasın:** Docker Desktop → Settings → General → **Start Docker Desktop when you sign in to your computer**.
3. Uygulama `restart: unless-stopped` ile kurulur: bilgisayar yeniden başlayıp Docker açıldığında KEGE kendiliğinden çalışır.
   Windows güncellemesinden sonra bilgisayar oturum açılmadan beklerse Docker başlamaz; oturum açmanız yeterlidir.
4. Kontrol: Telegram'a test mesajı için `docker compose -f docker-compose.local.yml exec app python -m app.cli test-telegram`
   veya arayüzde Ayarlar → Bildirimler → Telegram testi.

Durdurmak: `docker compose -f docker-compose.local.yml down` · Veriler `kege_local` Docker hacminde kalır.

## Geliştirici kurulumu (Docker olmadan)

## Gereksinimler

- Python 3.12
- Node.js 22 (npm ile)
- (İsteğe bağlı) [uv](https://docs.astral.sh/uv/) — Python paketlerini hızlı kurar; yoksa `pip` kullanılabilir
- Binance Futures herkese açık uç noktalarına erişimin **yasal ve teknik olarak mümkün** olduğu bir ağ.
  Bulunduğunuz konum Binance tarafından kısıtlanıyorsa (HTTP 451) uygulama canlı veri alamaz;
  kısıtlama aşılmaya çalışılmaz. Bkz. [SORUN_GIDERME.md](SORUN_GIDERME.md).

## 1. Arka uç (backend)

```bash
cd backend
uv venv .venv --python 3.12
uv pip install -r requirements-dev.txt
```

`uv` yoksa:

```bash
cd backend && python3.12 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
```

### Ortam değişkenleri (isteğe bağlı)

Yerelde hiçbir değişken zorunlu değildir: veritabanı `backend/data/kege.db` (SQLite) olarak oluşturulur.
Telegram veya Web Push kullanacaksanız `backend/.env` dosyası oluşturun (bu dosya git'e eklenmez):

```ini
APP_ENV=development
APP_BASE_URL=http://localhost:8000
COOKIE_SECURE=false
TELEGRAM_BOT_TOKEN=
TELEGRAM_CHAT_ID=
VAPID_PUBLIC_KEY=
VAPID_PRIVATE_KEY=
VAPID_SUBJECT=mailto:siz@ornek.com
```

Tüm değişkenlerin açıklaması: kök dizindeki `.env.example`.

### Yönetici hesabı

Uygulama tek kullanıcılıdır. Parola koda yazılmaz; ilk hesabı siz oluşturursunuz
(en az 12 karakter, büyük/küçük harf ve rakam):

```bash
cd backend && .venv/bin/python -m app.cli create-admin
```

Parolayı değiştirmek: `.venv/bin/python -m app.cli reset-password` (tüm oturumlar kapatılır).

## 2. Ön yüz (frontend)

```bash
cd frontend && npm ci && npm run build
```

Derlenen dosyalar `frontend/dist` klasörüne yazılır ve arka uç tarafından sunulur.

## 3. Çalıştırma

```bash
cd backend && .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Tarayıcıda **http://localhost:8000** adresini açın ve oluşturduğunuz hesapla giriş yapın.
Veritabanı şeması açılışta otomatik güncellenir (Alembic).

İlk açılışta mod `LIVE_MARKET_DATA`'dır. Binance'e erişilemiyorsa Sistem Durumu sayfasında
açık bir hata görürsünüz; sahte fiyat **gösterilmez**. Arayüzü sentetik veriyle denemek için:

```bash
cd backend && DEFAULT_MODE=DEMO .venv/bin/uvicorn app.main:app --port 8000
```

(veya Ayarlar → Çalışma modu → DEMO). DEMO modunda her sayfada "SENTETİK VERİ" uyarısı görünür.

### Geliştirme modu (canlı yeniden yükleme)

```bash
cd backend && .venv/bin/uvicorn app.main:app --reload --port 8000
```

```bash
cd frontend && npm run dev
```

Vite geliştirme sunucusu http://localhost:5173 adresindedir ve `/api` isteklerini 8000 portuna yönlendirir.

## 4. Testler

### Arka uç birim/bütünleşme testleri

```bash
cd backend && .venv/bin/python -m pytest -q
```

Testler gerçek Binance arşiv verisi (`tests/fixtures`, data.binance.vision) kullanır; ağ erişimi gerekmez.
Testler **gerçek Telegram mesajı göndermez** (Telegram değişkenleri test sırasında boşaltılır).

### Uçtan uca arayüz testleri (Playwright)

```bash
cd frontend && npm run build && npx playwright test --trace off
```

`scripts/e2e-server.sh` geçici bir veritabanıyla, DEMO modunda yalıtılmış bir sunucu başlatır
(port 8765). Testler masaüstü (1440×900), iPad yatay/dikey ve iPhone 13 görünümlerinde çalışır.
Playwright tarayıcısı kurulu değilse bir kez `npx playwright install chromium` çalıştırın.

## 5. Yedekleme

```bash
scripts/backup.sh
```

Yerelde SQLite veritabanının tutarlı bir kopyasını, Docker kurulumunda PostgreSQL dökümünü `backups/` klasörüne yazar.
