# KEGE TERMINAL

Binance USDⓈ-M perpetual futures **herkese açık** piyasa verisiyle çalışan, kişisel kullanım için
sürekli çalışan bir piyasa istihbaratı, teknik analiz, sinyal araştırması ve **sanal (paper) işlem** platformu.
Birincil ufuk **10 dakikadır**.

> **Bu yazılım gerçek emir göndermez.** Borsa API anahtarı, bakiye, cüzdan veya işlem yetkisi istemez,
> kullanmaz ve kullanamaz. Gerçek parayla otomatik işlem özelliği yoktur ve eklenmemelidir.
> Teknik kalite puanı (0–100) **kâr olasılığı değildir**. Hiçbir kaldıraç düzeyi güvenli değildir.

## Ne yapar

| Alan | Özet |
|---|---|
| Veri | Binance yönlendirilmiş WebSocket uç noktaları (`/market`, `/public`), REST geçmiş veri ve boşluk kurtarma, ağırlık bütçeli hız sınırı, 24 saatlik bağlantı yenileme, ping/pong, yeniden bağlanma (tam jitter'lı geri çekilme) |
| Mumlar | 1m yerel tutulur; 3m/5m/15m/1h UTC hizalı olarak 1m'den türetilir (Binance yerel mumlarıyla birebir test edildi); yalnızca **kapanmış** mumlar sinyal üretir |
| Analiz | EMA, SMA, RSI, MACD, ATR, ADX, Bollinger, VWAP, momentum, ROC, gerçekleşen volatilite, göreli hacim, OBV, taker alış/satış, CVD; salınım yapısı (HH/HL/LH/LL, BOS/CHoCH), mum formasyonları, piyasa bağlamı |
| Stratejiler | A Kırılım · B Yeniden test · C Başarısız kırılım · D Likidite süpürmesi · E Geri çekilme devamı · F Sıkışma genişlemesi (durum makinesiyle) |
| Puan | 0–100 sezgisel teknik kalite; ilişkili göstergeler bir kez sayılır; eksik veri bileşeni puandan çıkarılıp ağırlıklar yeniden dağıtılır |
| Risk | Teyit anındaki alış/satış fiyatı, en yakın engel, maliyet (komisyon+kayma+fonlama) sonrası net R/G, 1x/2x varsayımsal getiri |
| Bildirim | Telegram, Web Push (iPhone/iPad Ana Ekran uygulaması dahil), uygulama içi — Türkçe; yeniden başlatmalarda tekrar göndermez |
| Backtest | Geleceğe bakmayan simülasyon, eğitim/doğrulama/örneklem dışı ayrımı, CSV dışa aktarma |
| Sanal portföy | 10.000 sanal USDT, otomatik sanal pozisyonlar, 1x/2x simülasyon |
| Arayüz | React + TradingView Lightweight Charts, Türkçe, masaüstü/iPad/iPhone, PWA |

## Hızlı başlangıç

**Bilgisayar yoksa (iPad / iPhone):** [KEGE Mobil](web/README.md) — aynı analiz motoru tarayıcıda çalışır; sunucu gerekmez.

Docker Desktop kurulu bir bilgisayarda: **Windows** `baslat.bat`, **macOS/Linux** `./baslat.sh`.
İlk çalıştırmada yönetici hesabı oluşturulur; arayüz **http://localhost:8000** adresinde açılır.
7/24 çalıştırma ve iPhone bildirimleri için kendi sunucunuz: [SUNUCU_KURULUM.md](SUNUCU_KURULUM.md).
Docker'sız geliştirici kurulumu: [KURULUM.md](KURULUM.md).

## Belgeler

- [ACIKLAMA.md](ACIKLAMA.md) — kısa açıklama ve Defter ile birleştirme planı
- [KURULUM.md](KURULUM.md) — yerel kurulum, testler
- [SUNUCU_KURULUM.md](SUNUCU_KURULUM.md) — VPS'te 7/24 çalıştırma (Docker Compose + Caddy HTTPS), iPhone/iPad
- [TELEGRAM_KURULUM.md](TELEGRAM_KURULUM.md) — Telegram botu
- [STRATEJILER.md](STRATEJILER.md) — gösterge formülleri, stratejiler, bağlam ve puan tanımları
- [RISK_ANALIZI.md](RISK_ANALIZI.md) — maliyet, R/G, kaldıraç simülasyonu
- [BACKTEST_REHBERI.md](BACKTEST_REHBERI.md) — backtest yöntemi ve yorumlama
- [SORUN_GIDERME.md](SORUN_GIDERME.md) — HTTP 451, bağlantı, bildirim sorunları
- [DEVELOPMENT_STATUS.md](DEVELOPMENT_STATUS.md) — neyin tamamlandığı, neyin doğrulanamadığı

## Mimari

```
Binance WS (/market, /public) ─┐
Binance REST (geçmiş, boşluk) ─┼─> Tarayıcı (scanner, tek lider süreç)
                               │     ├─ mum yöneticisi (1m → 3m/5m/15m/1h)
                               │     ├─ emir defteri (diff-depth senkronu)
                               │     ├─ analiz (Frame: nedensel göstergeler)
                               │     ├─ strateji motoru (durum makinesi) → puan → red koşulları
                               │     ├─ gönderim öncesi kontrol → bildirim servisi (idempotent)
                               │     └─ sanal portföy motoru
                               └─> FastAPI (REST + WebSocket) ─> React arayüz (PWA)
Veritabanı: PostgreSQL (Docker) veya SQLite (yerel); şema Alembic ile yönetilir.
```

Tarayıcı, API ile aynı süreçte çalışır. Bir **lider kilidi** (PostgreSQL advisory lock / SQLite dosya kilidi)
ikinci bir kopyanın yinelenen bildirim üretmesini engeller; ikinci kopya `STANDBY` durumunda yalnızca API sunar.

## Modlar

- **LIVE_MARKET_DATA** — gerçek piyasa verisi, sinyal ve bildirim.
- **PAPER_TRADING** — aynı canlı veri + otomatik sanal pozisyonlar.
- **DEMO** — açıkça işaretlenmiş **sentetik** veri. Arayüzde her sayfada uyarı bandı görünür, bildirimler `[DEMO]`
  önekiyle işaretlenir, Telegram varsayılan olarak kapalıdır. DEMO verisi gerçek veriyle asla karıştırılmaz
  (veritabanında ayrı `mode` alanı, ayrı sanal hesap).

## Lisans / sorumluluk

Kişisel araştırma aracıdır; yatırım tavsiyesi değildir. Kripto vadeli işlemler yüksek risk içerir.
