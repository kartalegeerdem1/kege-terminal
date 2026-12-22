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

## Doğrulanamayan
- **Gerçek** Binance verisiyle çalışma: kod yolu test ağıyla aynıdır, ancak gerçek fiyatlarla bu ortamdan denenemedi.
- Gerçek Telegram / Web Push gönderimi: kullanıcının kimlik bilgileri gerekir.

## Kalan işler
- GitHub deposuna gönderilmeli (henüz uzak depo yok).
- 7/24 çalıştırma için kullanıcının seçeceği bir sunucu (SUNUCU_KURULUM.md).
- Defter entegrasyonu: ertelendi (Defter CLAUDE.md gereği önce plan + onay).
