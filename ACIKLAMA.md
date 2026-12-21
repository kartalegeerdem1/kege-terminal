# KEGE TERMINAL — Kısa Açıklama

KEGE TERMINAL, Binance USDⓈ-M vadeli işlemlerinin **herkese açık** verisini sürekli izleyen kişisel bir
analiz ve araştırma aracıdır. Kısa vadeli (10 dakika) teknik kurulumları A–F stratejileriyle tarar, her adayı
0–100 arası bir **teknik kalite puanıyla** değerlendirir, maliyetler düşüldükten sonra risk/getiriyi hesaplar ve
yalnızca bütün kontrollerden geçen sinyaller için Telegram, Web Push veya uygulama içi bildirim gönderir.
Stratejiler backtest ile geçmiş veride, sanal portföyle (10.000 sanal USDT) ileriye dönük olarak sınanır.

Temel ilkeler:

- **Gerçek emir göndermez**, borsa API anahtarı veya cüzdan bağlantısı istemez.
- Puan **kazanma olasılığı değildir**; reddedilen adaylar gerekçeleriyle birlikte gösterilir.
- Eksik veri uydurulmaz; sentetik DEMO verisi gerçek veriyle karıştırılmaz.
- Varsayılan ayarlarla yapılan ilk backtest maliyetler sonrası **negatif** çıktı (bkz. BACKTEST_REHBERI.md).
  Araç bir kâr makinesi değil, fikirleri dürüstçe sınamak için bir laboratuvardır.

Kurulum için KURULUM.md, sunucuda 7/24 çalıştırmak için SUNUCU_KURULUM.md dosyasına bakın.

---

## Defter ile birleştirme

**Defter**, işlem disiplini günlüğüdür: işlemden önce plan yazılıp kilitlenir, kurallar ve ihlaller kaydedilir.
İki proje birbirini tamamlar: KEGE **"piyasada ne oluyor?"** sorusunu, Defter ise **"ben planıma uydum mu?"**
sorusunu yanıtlar. Önerilen birleştirme bu ayrımı korur.

### Temel kurallar

1. **Tek yönlü bağlantı:** veri KEGE'den Defter'e akar. Defter, KEGE'ye hiçbir komut göndermez.
2. **Açık rıza:** entegrasyon Defter'de kullanıcının kendi açtığı bir ayardır, varsayılan olarak kapalıdır.
   Defter'in "yatırım tavsiyesi yok, coin önermez" ilkesi korunur: sinyaller kullanıcının **kendi kurduğu kişisel
   aracından** gelir, Defter bunları kimseye önermez.
3. **Otomatik plan yok:** KEGE sinyali hiçbir zaman Defter'de kendiliğinden plan açmaz veya kilitlemez.
   Kararı ve kilitleme adımını her zaman kullanıcı yapar.
4. **Emir yok:** iki tarafta da emir gönderme yoktur ve eklenmez.

### Adım adım (aşamalı)

**Aşama 1 — "Defter'de planla" bağlantısı (en basit, sunucu değişikliği gerekmez)**
KEGE'deki sinyal kartına ve Telegram mesajına bir bağlantı eklenir:
`https://<defter-adresi>/plan/yeni?sembol=BTCUSDT&yon=LONG&giris=…&gecersizlik=…&hedef=…&kaynak=kege&sinyal=<id>`
Defter bu alanlarla **taslak** plan formunu doldurur. Kullanıcı inceler, düzenler, gerekçesini yazar ve kendisi kilitler.

**Aşama 2 — Güvenli sinyal kutusu (webhook)**
- KEGE'ye `DEFTER_WEBHOOK_URL` ve `DEFTER_WEBHOOK_SECRET` ortam değişkenleri eklenir. Bildirim gönderildiğinde
  aynı sinyal, gövdesi HMAC-SHA256 ile imzalanmış bir JSON olarak Defter'e de gönderilir (idempotency anahtarıyla, tekrar yok).
- Defter'de imzayı doğrulayan bir API rotası ve yalnızca okunabilir bir `signal_inbox` tablosu açılır
  (sembol, yön, seviyeler, puan, gerekçeler, maliyet sonrası R/G, KEGE bağlantısı). RLS ile yalnızca sahibi görür.
- Defter arayüzünde "Gelen sinyaller" listesi gösterilir; her satırdan Aşama 1'deki taslak plan açılabilir.

**Aşama 3 — Plan kilitlenirken piyasa anlık görüntüsü**
Plan kilitlenirken Defter, KEGE'den o sembolün o anki durumunu (bid/ask, spread, piyasa rejimi, 5m/15m/1h trend)
alır ve plana iliştirir. Böylece sonradan "hangi koşullarda karar verdim?" sorusu verilerle yanıtlanır.
KEGE tarafında bunun için kimlik doğrulamalı, salt okunur bir `GET /api/market/{sembol}` uç noktası zaten vardır;
yalnızca servisler arası bir okuma anahtarı eklenir.

**Aşama 4 — Kapanışta değerlendirme**
İşlem Defter'de kapatıldığında, plan süresince en olumlu/en olumsuz hareket (MFE/MAE) KEGE'nin 1m mumlarından
hesaplanıp işleme eklenir. Ayrıca aynı sinyalin KEGE sanal portföyündeki sonucu ile kullanıcının gerçek kaydı yan
yana gösterilir: "Sistem ne yaptı, ben ne yaptım?"

### Teknik özet

| Konu | KEGE tarafı | Defter tarafı |
|---|---|---|
| Bağlantı | Sinyal kartı + Telegram'a plan bağlantısı | Plan formu URL parametrelerini okur |
| Webhook | İmzalı POST, tekrar korumalı | İmza doğrulayan rota + `signal_inbox` tablosu (RLS) |
| Anlık görüntü | Salt okunur piyasa uç noktası | Kilitlemede snapshot alanı |
| Değerlendirme | 1m mum verisi / sanal sonuç | Kapanışta MFE/MAE ve karşılaştırma |
| Gizli bilgiler | `.env` içinde, tarayıcıya gitmez | Supabase gizli değişkenleri |

### Sıradaki adım

Defter'in çalışma kuralı gereği Defter tarafındaki her aşamadan önce kısa bir plan yazılıp onaylanmalıdır.
Önerilen başlangıç, hiçbir veritabanı değişikliği gerektirmeyen **Aşama 1**'dir.
