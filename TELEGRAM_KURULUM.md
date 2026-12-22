# Telegram Bildirimlerini Etkinleştirme

KEGE TERMINAL, Telegram'a yalnızca **mesaj gönderir**; bot üzerinden komut almaz veya işlem yapmaz.
Bot belirteci (token) yalnızca sunucuda, ortam değişkeninde tutulur; tarayıcıya hiçbir zaman gönderilmez.

## En kolay yol: kurulum sihirbazı

Önce `baslat.bat` (Windows) veya `./baslat.sh` ile uygulamayı bir kez kurun. Sonra:

1. Telegram'da **@BotFather**'a `/newbot` yazın, bota bir ad ve `bot` ile biten bir kullanıcı adı verin.
2. Proje klasöründe **`telegram-kur.bat`** (Windows) veya `./telegram-kur.sh` dosyasını çalıştırın.
3. BotFather'ın verdiği anahtarı yapıştırın (ekranda görünmez), Enter'a basın.
4. Sihirbazın gösterdiği bağlantıdan bota **BAŞLAT** deyin, sihirbaza dönüp Enter'a basın.

Sihirbaz chat ID'yi kendisi bulur, Telegram'a bir test mesajı gönderir, ayarları `.env` dosyasına yazar ve uygulamayı
yeniden başlatır. Anahtar ekrana veya loglara yazılmaz; yalnızca bu bilgisayardaki `.env` dosyasında durur (depoya girmez).

Aşağıdaki adımlar aynı işi elle yapmak içindir.

## 1. Bot oluşturma (BotFather)

1. Telegram'da **@BotFather** hesabını açın (mavi onay işaretli resmî hesap).
2. `/newbot` yazın.
3. Bot için bir görünen ad girin (ör. `KEGE Terminal`).
4. `bot` ile biten benzersiz bir kullanıcı adı girin (ör. `kege_terminal_ozel_bot`).
5. BotFather size şu biçimde bir **token** verir: `123456789:AA...`.
   Bu token botun parolasıdır: kimseyle paylaşmayın, ekran görüntüsüne koymayın, git'e eklemeyin.

## 2. Bota ilk mesajı gönderme

Telegram botları, kullanıcı önce yazmadan mesaj gönderemez.

1. Botunuzun sayfasını açın (BotFather'ın verdiği `t.me/...` bağlantısı).
2. **Başlat** düğmesine basın veya `/start` yazın.

## 3. Chat ID'yi öğrenme

Tarayıcıda aşağıdaki adresi açın (`<TOKEN>` yerine kendi token'ınızı yazın):

```
https://api.telegram.org/bot<TOKEN>/getUpdates
```

Yanıtta `"chat":{"id":123456789,...}` kısmındaki sayı sizin **chat ID**'nizdir.
Boş yanıt (`"result":[]`) alırsanız bota tekrar `/start` yazıp sayfayı yenileyin.

Grup kullanmak isterseniz botu gruba ekleyin, grupta bir mesaj yazın; grup ID'si eksi işaretiyle başlar (ör. `-100...`).

## 4. Ortam değişkenleri

Yerel kurulumda `backend/.env`, Docker kurulumunda kök dizindeki `.env` dosyasına ekleyin:

```ini
TELEGRAM_BOT_TOKEN=123456789:AA...
TELEGRAM_CHAT_ID=123456789
```

Uygulamayı yeniden başlatın (Docker: `docker compose up -d`).

## 5. Test

Komut satırından:

```bash
cd backend && .venv/bin/python -m app.cli test-telegram
```

Docker:

```bash
docker compose exec app python -m app.cli test-telegram
```

veya arayüzde **Ayarlar → Bildirimler → Telegram testi**. Telegram'da "KEGE TERMINAL — Test bildirimi başarılı" mesajını görmelisiniz.

## Nasıl çalışır

- Bildirimler yalnızca gönderim öncesi kontrollerin tümünden geçen **teyitli** sinyaller için gönderilir
  (veri ≤ 5 sn taze, teyitten ≤ 90 sn, geçersizleşmemiş, hareket kaçmamış, maliyet sonrası R/G yeterli, tekrar değil).
- Her bildirimin benzersiz bir **idempotency anahtarı** vardır; uygulama yeniden başlasa bile aynı sinyal ikinci kez gönderilmez.
- Aynı parite ve yön için bekleme süresi varsayılan 15 dakikadır (Ayarlar'dan değiştirilebilir).
- Geçersizleşme / süre dolma bildirimleri isteğe bağlıdır (varsayılan kapalı).
- DEMO modunda Telegram varsayılan olarak **kapalıdır**; sentetik sinyallerin gerçek sanılmasını önler.
- Telegram'a ulaşılamazsa hata Sistem Durumu sayfasında ve bildirim geçmişinde `BAŞARISIZ` olarak görünür;
  token loglara yazılmaz (log filtresi gizler).

## Token sızarsa

BotFather'da `/revoke` ile token'ı iptal edip yenisini alın, `.env` dosyasını güncelleyip uygulamayı yeniden başlatın.
