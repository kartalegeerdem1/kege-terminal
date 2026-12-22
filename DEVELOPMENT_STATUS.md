# Geliştirme Durumu (2026-12-22)

## Tamamlanan ve test edilen
- Backend (FastAPI): veri alımı (yönlendirilmiş WS /market ve /public, REST, hız sınırı), mum yönetimi, göstergeler,
  yapı, formasyonlar, piyasa bağlamı, A–F stratejileri ve durum makinesi, puan, zorunlu red koşulları, risk/maliyet,
  bildirimler (Telegram/Web Push/uygulama içi, idempotent), gönderim öncesi kontroller, sanal portföy (fonlama dahil),
  backtest (arşiv yedeği), kimlik doğrulama/CSRF/hız sınırı, lider kilidi.
- pytest: 76 test geçti. Playwright: 22 geçti, 6 bilinçli atlandı (masaüstü, iPad yatay/dikey, iPhone 13).
- Docker: sunucu kurulumu (app + PostgreSQL + Caddy HTTPS) ve yerel kurulum (`docker-compose.local.yml`,
  `baslat.sh` / `baslat.bat`) bu ortamda ayağa kaldırılıp doğrulandı.
- Gerçek backtest (BTC/ETH/SOL, 2026-11-01→12-10, arşiv verisi): maliyetler sonrası negatif (bkz. BACKTEST_REHBERI.md).

## Binance test ağıyla canlı doğrulama
Bu geliştirme ortamı gerçek Binance Futures'a erişemiyor (HTTP 451), ancak Binance test ağına
(`testnet.binancefuture.com`, `wss://fstream.binancefuture.com`) erişebiliyor. Test ağı aynı API'yi ve aynı
yönlendirilmiş `/market` ve `/public` uç noktalarını kullanır; fiyatları gerçek piyasa fiyatı **değildir**.
Test ağı adresleri yapılandırıldığında uygulama sinyalleri `TESTNET` modunda ayrı saklar, her sayfada uyarı bandı
gösterir ve Telegram'ı kapatır.

Test ağında doğrulananlar: 50 sembollük evren seçimi, geçmiş veri ısınması, iki WebSocket rotasında ~200 akış
(p95 gecikme < 100 ms), kesintisiz 1m mum kapanışları (eksik mum 0), 50 emir defterinin senkronu, sinyal durum
makinesi ve red gerekçeleri, sanal işlem modu.

Bu koşuda bulunup düzeltilen hatalar (her biri için test eklendi):
1. Evren yüklenmeden önce OI döngüsü beklemeden dönüyor ve sunucuyu tamamen kilitliyordu.
2. Snapshot tampondaki olaylardan yeniyse emir defteri sürekli yeniden senkron oluyordu (dakikada ~30 → 0).
3. Eşzamanlı keşif doğrulamaları 10 sembol sınırını aşıyordu (25 sembol eklenmişti).
4. Çince karakterli semboller (Binance'te gerçekten var) ayarlarda/backtestte reddediliyordu; bildirim bağlantısı kodlanmıyordu.
5. Durum "Canlı" iken eski hata gerekçesi ekranda kalıyordu.

Test ağına özgü: `openInterestHist` uç noktası test ağında yok (301); bu yalnızca OI geçmişini etkiler.

## KEGE Mobil (tarayıcı sürümü, `web/`)
Sunucusuz sürüm: Binance herkese açık REST/WS doğrudan tarayıcıdan; analiz sunucuyla aynı Python modülleri
(Pyodide 0.27.7, Web Worker içinde). Veritabanı yerine cihaz depolaması. Ayar varsayılanları `app/defaults.py`
modülüne taşındı (veritabanı bağımsız); motor katmanı `app/browser/engine.py`.

Doğrulama (gerçek Chromium, Binance test ağı, iPad yatay/dikey + iPhone profilleri):
- Açılış → canlı: ~18 sn (Python ortamı + 30 sembol × 5 zaman dilimi geçmişi).
- Analiz süresi sembol başına p50 ~50 ms, p95 ~90 ms (Node'da Pyodide: p50 45 ms).
- 6 dk kesintisiz çalışma: konsol hatası yok; kurulum → geçersiz/süresi doldu/reddedildi akışları gerekçeli.
- Eşikler yalnızca test tarayıcısında 0'a çekilerek teyit → ön kontrol → bildirim → sanal pozisyon açma/kapama
  (hedef, geçersizlik) yolu çalıştırıldı.
- Ayar kaydı ve sayfa yeniden açıldığında kalıcılık.

Bu çalışmada bulunup düzeltilen hatalar:
1. `min_depth_usdt = 0` (sunucu API'si de izin veriyor) puanlamada sıfıra bölme hatası veriyordu; `max_spread_bps` için de korundu. Test eklendi.
2. Tarayıcı sürümünde 500 ms giriş gecikmesi sırasında aynı sembolde ikinci sanal pozisyon açılabiliyordu.

## Doğrulanamayan
- **Gerçek** Binance verisiyle çalışma: kod yolu test ağıyla aynıdır, ancak gerçek fiyatlarla bu ortamdan denenemedi.
- Gerçek Telegram / Web Push gönderimi: kullanıcının kimlik bilgileri gerekir.
- KEGE Mobil'in gerçek Binance (fapi.binance.com) ile ve gerçek iPad Safari'de çalışması: bu ortamdan ana ağ
  HTTP 451 döndürüyor; yalnızca test ağı ve Chromium'un iPad/iPhone öykünmesi denendi.

## Kalan işler
- GitHub deposuna gönderilmeli (henüz uzak depo yok).
- 7/24 çalıştırma için kullanıcının seçeceği bir sunucu (SUNUCU_KURULUM.md).
- Defter entegrasyonu: ertelendi (Defter CLAUDE.md gereği önce plan + onay).
