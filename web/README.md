# KEGE Mobil — bilgisayarsız, tarayıcıda çalışan sürüm

KEGE Mobil, KEGE TERMINAL'in iPad, iPhone veya herhangi bir tarayıcıda **sunucu olmadan** çalışan sürümüdür.
Uygulamayı açtığınızda cihazınız Binance'in **herkese açık** piyasa verisine doğrudan bağlanır. Analizi, sunucu
sürümüyle **aynı Python kodu** yapar: göstergeler, piyasa yapısı, A–F stratejileri, 0–100 kalite puanı, zorunlu red
koşulları ve maliyet sonrası risk. Bu kod tarayıcının içinde Pyodide (WebAssembly) ile çalışır.

- Gerçek emir göndermez. API anahtarı, borsa hesabı veya cüzdan bağlantısı istemez.
- Sahte fiyat üretmez. Binance erişimi kısıtlıysa (HTTP 451) bunu açıkça yazar ve durur.
- Puan bir teknik kalite ölçüsüdür, kâr olasılığı değildir. Hiçbir kaldıraç güvenli değildir.

## iPad'de açmak

1. Safari'de site adresini açın. İlk açılışta analiz motoru (~25 MB) indirilir ve 10–30 saniye sürer;
   sonraki açılışlar önbellekten gelir.
2. **Paylaş → Ana Ekrana Ekle**. Ana ekrandaki KEGE simgesinden açınca uygulama tam ekran çalışır.
3. Ayarlar → **Bildirimlere izin ver**. Sistem bildirimleri iOS'ta yalnızca Ana Ekran'a eklenmiş uygulamada çalışır.
4. Ayarlar → **Ekranı açık tut** (isteğe bağlı): izleme sırasında iPad'in kilitlenmesini engeller.

Test için Binance test ağını açmak isterseniz adresin sonuna `?ag=test` ekleyin. Test ağı verisi ayrı tutulur ve
gerçek veriyle asla karışmaz; ekranın üstünde sürekli bir uyarı görünür.

## Neler var

| Bölüm | İçerik |
|---|---|
| Piyasa | 30 sembol (5–60 arası ayarlanabilir): canlı fiyat, 15 dk değişim, 5m/15m/1h trend, hacim oranı, spread, aktif kurulumlar, piyasa bağlamı |
| Sinyaller | Gelişen, teyitli, tamamlanan, reddedilen (gerekçeli) ve geçersiz/süresi dolan kurulumlar; kanıt, çelişkiler, puan bileşenleri, 1x/2x risk, 1–30 dk ileriye dönük sonuç |
| Grafik | 1m/5m/15m/1h mumlar, EMA21/EMA50/VWAP, sinyal işaretleri, giriş/geçersizlik/engel çizgileri |
| Portföy | 10.000 sanal USDT; gecikme, kayma, komisyon ve fonlama dahil otomatik sanal işlemler; 2x karşılaştırması |
| Ayarlar | Eşikler, stratejiler, maliyet varsayımları, bildirimler, sanal portföy |
| Durum | WebSocket bağlantıları, mesaj sayıları, REST ağırlığı, bayat fiyatlar, analiz süresi |

Bildirim öncesi kontroller sunucu sürümüyle aynıdır: fiyat verisi 5 sn'den eski olamaz, sinyal 90 sn'den eski
olamaz, geçersizlik seviyesi aşılmamış olmalıdır, fiyat teyitten sonra çok uzaklaşmamış olmalıdır, taze fiyatla
maliyet sonrası R/G yeterli olmalıdır ve aynı parite/yön için yakın zamanda sinyal verilmemiş olmalıdır.

## Sınırlamalar (dürüst liste)

- **Yalnızca sayfa açıkken çalışır.** iPad'de uygulama arka plana geçince veya ekran kilitlenince Safari
  bağlantıları durdurur. Geri döndüğünüzde eksik mumlar otomatik tamamlanır, ancak aradaki süre için sinyal üretilmez.
  7/24 izleme için sunucu sürümü gerekir.
- **Telegram yok.** Bot anahtarı tarayıcıda tutulmamalıdır. Bildirimler uygulama içinde ve (Ana Ekran
  uygulamasında) sistem bildirimi olarak gelir.
- **Veriler yalnızca bu cihazda saklanır** (sinyal geçmişi, sanal portföy, ayarlar). Başka cihazla eşitlenmez.
- **Ölçülemeyen bileşenler:** açık pozisyon (OI) değişimi ve saniyelik işlem akışı dengesizliği tarayıcı sürümünde
  ölçülmez ve puandan çıkarılır (sunucu sürümünde olduğu gibi "veri yok" sayılır, uydurulmaz). Emir defteri
  derinliği Binance'in ilk 20 kademe akışından ölçülür; bu kademelerin kapsamadığı bantlar "veri yok" olarak kalır.
- Geriye dönük test (backtest) bu sürümde yoktur; sunucu sürümünü kullanın.

## Yayınlama (GitHub Pages)

`.github/workflows/pages.yml`, `main` dalına her gönderimde şunları yapar:

1. Python motor testlerini çalıştırır.
2. `web/build.sh` ile siteyi `web/dist` içine derler.
3. Siteyi GitHub Pages'e yayınlar.

Bir kez yapılacak ayar: depo **Settings → Pages → Build and deployment → Source: GitHub Actions**.
Ücretsiz GitHub hesabında Pages yalnızca **herkese açık** depolarda çalışır. Kodda gizli bilgi yoktur
(`.env` depoya girmez), ama depoyu açık yapmak sizin kararınızdır.

## Yerelde denemek

```bash
(cd frontend && npm ci) && bash web/build.sh && (cd web/dist && python3 -m http.server 8790)
```

Ardından tarayıcıda `http://localhost:8790/?ag=test` adresini açın.

Duman testi (Binance test ağı, gerçek Chromium, Playwright gerekir):

```bash
SEC=420 node web/tests/testnet-smoke.cjs
```
