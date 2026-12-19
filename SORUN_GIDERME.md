# Sorun Giderme

Önce arayüzdeki **Sistem Durumu** sayfasına bakın: WebSocket bağlantıları, son mesaj zamanı, gecikme, REST
hataları, eksik mumlar, bildirim hataları ve veritabanı durumu burada görünür. Loglar:
`docker compose logs -f app` (Docker) veya uvicorn'u çalıştırdığınız terminal.

## "Binance bu konumdan erişimi kısıtlıyor (HTTP 451)"

Binance, bazı ülke ve bulut bölgelerinden gelen istekleri HTTP 451 ("Unavailable For Legal Reasons") ile reddeder.
Bu durumda:

- Üst çubukta **Bağlantı yok / Kısıtlı** görünür, Sistem Durumu'nda açık hata mesajı yer alır.
- Uygulama sahte veya tahmini fiyat **göstermez**; tarayıcı bekler ve periyodik olarak yeniden dener.
- Backtest, mümkünse resmî arşiv data.binance.vision'dan geçmiş veriyi kullanır.

Çözüm: uygulamayı, Binance Futures herkese açık verisine **yasal olarak** erişilebilen bir konumdaki sunucuda
çalıştırın (bkz. SUNUCU_KURULUM.md, erişim kontrol komutu). Coğrafi kısıtlamayı VPN/proxy ile aşmaya çalışmayın;
uygulama bunu yapmaz ve desteklemez.

Kontrol:

```bash
curl -s -o /dev/null -w "%{http_code}\n" https://fapi.binance.com/fapi/v1/time
```

## HTTP 429 / 418 (hız sınırı)

Uygulama REST ağırlığını dakikalık bütçeyle (varsayılan 1200/2400) sınırlar ve `Retry-After` başlığına uyar.
418 yanıtı IP'nin geçici olarak engellendiği anlamına gelir; uygulama belirtilen süre boyunca REST isteği yapmaz.
Sık görülüyorsa Ayarlar'dan izlenen evren boyutunu azaltın veya `REST_WEIGHT_BUDGET_PER_MIN` değerini düşürün.

## WebSocket sık kopuyor

- Sistem Durumu'nda yeniden bağlanma sayısını ve son hatayı kontrol edin.
- Binance bağlantıları 24 saatte bir kapatır; uygulama 23. saatte bağlantıyı kendisi yeniler (normaldir).
- 30 saniye mesaj gelmezse bağlantı ölü sayılır ve yeniden kurulur.
- Sunucunun saatinin doğru olduğundan emin olun (`timedatectl`); uygulama Binance sunucu saatine göre ofset de hesaplar.

## "Eksik mum" uyarısı

Kısa kopmalarda eksik 1m mumlar REST ile tamamlanır. REST erişilemiyorsa o sembol için sinyaller
`MISSING_CANDLES` gerekçesiyle reddedilir (eksik veriyle sinyal üretilmez).

## Telegram mesajı gelmiyor

1. `.env` içinde `TELEGRAM_BOT_TOKEN` ve `TELEGRAM_CHAT_ID` dolu mu? Ayarlar → Bildirimler "Yapılandırıldı" göstermeli.
2. Bota `/start` yazdınız mı? (Botlar önce yazmayan kullanıcıya mesaj gönderemez.)
3. `python -m app.cli test-telegram` çıktısındaki hatayı okuyun (ör. `chat not found` → yanlış chat ID; `Unauthorized` → yanlış token).
4. DEMO modunda Telegram bilinçli olarak kapalıdır.
5. Bildirim geçmişinde (Sinyaller / Bildirimler) durum `ATLANDI` ise kanal kapalı veya yapılandırılmamıştır;
   `YİNELENEN` ise aynı sinyal zaten gönderilmiştir.

## iPhone/iPad Web Push çalışmıyor

- iOS/iPadOS 16.4 veya üstü gerekir.
- Site **HTTPS** ile açılmalı ve **Ana Ekran'a eklenmiş** uygulamadan kullanılmalıdır (Safari sekmesinde çalışmaz).
- Ayarlar → Bildirimler → "Bildirimlere izin ver" düğmesine dokunun; iOS izin penceresini yalnızca dokunuşla açar.
- iOS Ayarlar → Bildirimler → KEGE altında izin açık olmalı; Odak modları bildirimleri gizleyebilir.
- Sunucuda `VAPID_PUBLIC_KEY` / `VAPID_PRIVATE_KEY` tanımlı olmalı (`python -m app.cli gen-vapid`).
  Anahtarları değiştirirseniz cihazlarda bildirimi kapatıp yeniden açın.

## Giriş yapamıyorum

- "Çok fazla başarısız deneme": aynı IP'den 15 dakikada 5 hatalı deneme sonrası 15 dakika bekleyin.
- Parolayı unuttuysanız sunucuda: `python -m app.cli reset-password` (Docker: `docker compose exec app python -m app.cli reset-password`).
- HTTPS olmadan (`http://`) erişiyorsanız `COOKIE_SECURE=false` olmalıdır; aksi halde tarayıcı oturum çerezini saklamaz.

## Sistem Durumu'nda "STANDBY"

Aynı veritabanını kullanan başka bir uygulama kopyası lider kilidini tutuyor. Bu, yinelenen bildirimleri önlemek
içindir. Yalnızca bir kopya çalıştırın; lider kapanınca bekleyen kopya kilidi alır.

## Arayüz güncellenmedi

PWA dosyaları önbelleğe alınır. Sayfayı yenileyin; Ana Ekran uygulamasında uygulamayı kapatıp yeniden açın.

## Veritabanı

- Yerelde SQLite: `backend/data/kege.db`. Bozulma şüphesinde uygulamayı durdurup yedekten geri yükleyin.
- Docker'da PostgreSQL: `docker compose exec db psql -U kege -d kege`.
- Şema her açılışta Alembic ile güncellenir; elle `python -m app.cli migrate` da çalıştırılabilir.
