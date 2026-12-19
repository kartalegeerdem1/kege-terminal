# Sunucuda 7/24 Çalıştırma (VPS + Docker Compose + HTTPS)

KEGE TERMINAL'in bilgisayarınız kapalıyken de çalışması için bir sunucuda (VPS) çalışması gerekir.
Bu belge **sizin** kiraladığınız bir sunucu için adımları anlatır; bu proje sizin adınıza sunucu kiralamaz,
alan adı satın almaz veya ücretli bir servise dağıtım yapmaz.

## 1. Gereksinimler

- Linux VPS (Ubuntu 24.04 önerilir), en az 2 vCPU, 2 GB RAM, 20 GB disk.
- **Sunucunun bulunduğu ülkeden Binance Futures herkese açık uç noktalarına erişim mümkün ve yasal olmalı.**
  Bazı bölgeler (ör. ABD ve bazı bulut sağlayıcı bölgeleri) HTTP 451 döndürür; bu durumda uygulama canlı veri alamaz.
  Kurulumdan önce sunucuda kontrol edin:

  ```bash
  curl -s -o /dev/null -w "%{http_code}\n" https://fapi.binance.com/fapi/v1/time
  ```

  `200` görmelisiniz. `451` veya `403` görürseniz farklı bir bölge seçin. Kısıtlamayı VPN/proxy ile aşmaya çalışmayın.
- Bir alan adı (ör. `kege.ornek.com`) ve DNS'te sunucunun IP'sine yönlenen bir `A` kaydı. (HTTPS ve iPhone Web Push için gereklidir.)
- Sunucuda 80 ve 443 portları açık olmalı.

## 2. Docker kurulumu

```bash
curl -fsSL https://get.docker.com | sh
```

## 3. Uygulamayı indirme ve yapılandırma

```bash
git clone <deponuzun-adresi> kege-terminal && cd kege-terminal
```

```bash
cp .env.example .env && chmod 600 .env
```

`.env` içinde en az şunları düzenleyin:

```ini
DOMAIN=kege.ornek.com
APP_BASE_URL=https://kege.ornek.com
CORS_ORIGINS=https://kege.ornek.com
POSTGRES_PASSWORD=<uzun-rastgele-parola>
```

Rastgele parola üretmek için: `openssl rand -base64 32`.

Web Push için VAPID anahtarı üretin (imaj derlendikten sonra):

```bash
docker compose run --rm --no-deps app python -m app.cli gen-vapid
```

Çıktıdaki iki satırı `.env` dosyasına ekleyin. Telegram için [TELEGRAM_KURULUM.md](TELEGRAM_KURULUM.md).

## 4. Başlatma

```bash
docker compose up -d --build
```

Üç servis başlar:

| Servis | Görev |
|---|---|
| `app` | FastAPI + tarayıcı + derlenmiş arayüz (tek süreç, lider kilidi) |
| `db` | PostgreSQL 17 (kalıcı `pgdata` hacmi) |
| `caddy` | HTTPS (Let's Encrypt sertifikası otomatik alınır/yenilenir), ters vekil |

Tüm servisler `restart: unless-stopped` ile sunucu yeniden başladığında otomatik açılır.
`app` ve `db` için sağlık kontrolleri tanımlıdır.

Yönetici hesabını oluşturun:

```bash
docker compose exec app python -m app.cli create-admin
```

Ardından `https://kege.ornek.com` adresini açın.

## 5. Durum ve loglar

```bash
docker compose ps
```

```bash
docker compose logs -f app
```

Arayüzdeki **Sistem Durumu** sayfası WebSocket bağlantılarını, veri gecikmesini, eksik mumları, REST ağırlık kullanımını,
bildirim başarısını ve veritabanı durumunu gösterir.

## 6. Güncelleme

```bash
git pull && docker compose up -d --build
```

Veritabanı şeması açılışta Alembic ile otomatik güncellenir. Güncellemeden önce yedek alın.

## 7. Yedekleme ve geri yükleme

```bash
scripts/backup.sh
```

Günlük otomatik yedek için (crontab -e):

```
17 3 * * * cd /home/<kullanici>/kege-terminal && scripts/backup.sh >> backups/backup.log 2>&1
```

Geri yükleme:

```bash
docker compose exec -T db pg_restore -U kege -d kege --clean --if-exists < backups/kege-<zaman>.dump
```

Yedekleri sunucu dışında da saklayın.

## 8. Güvenlik notları

- `.env` dosyası parolaları ve token'ları içerir: `chmod 600 .env`, git'e eklemeyin.
- Uygulama portu (8000) dışarı açılmaz; yalnızca Caddy 80/443 dinler.
- Oturum çerezleri `HttpOnly`, `Secure`, `SameSite=Strict`; durum değiştiren isteklerde CSRF belirteci zorunludur.
- Başarısız girişler IP başına 15 dakikada 5 denemeyle sınırlanır.
- `TRUST_PROXY_HEADERS=true` yalnızca uygulama Caddy arkasındayken kullanılmalıdır (compose dosyası bunu ayarlar).
- Uygulamada gerçek işlem uç noktası yoktur ve borsa API anahtarı istenmez.

## 9. iPhone / iPad'de kullanım

1. Safari'de `https://kege.ornek.com` adresini açın ve giriş yapın.
2. **Paylaş** düğmesi → **Ana Ekrana Ekle**.
3. Ana ekrandaki **KEGE** simgesinden açın (tam ekran uygulama olarak açılır).
4. **Ayarlar → Bildirimler → Bu cihaz için Web Push → Bildirimlere izin ver**.

Notlar:
- iOS/iPadOS Web Push yalnızca **iOS 16.4 ve sonrası**, **HTTPS** ve **Ana Ekran'a eklenmiş** uygulamada çalışır.
- İzin isteği yalnızca düğmeye dokunduğunuzda gösterilir (Apple kuralı).
- Web Push, Apple'ın sunucuları üzerinden iletilir; gecikme veya teslim edilmeme olabilir. Kritik bildirimler için
  Telegram'ı da açık tutmanız önerilir.

## 10. Kapatma

```bash
docker compose down
```

Veriler `pgdata` hacminde kalır. Tamamen silmek için `docker compose down -v` (geri alınamaz).
