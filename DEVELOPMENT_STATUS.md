# Geliştirme Durumu (2026-12-19)

## Tamamlanan ve test edilen
- Backend (FastAPI): veri alımı (yönlendirilmiş WS /market ve /public, REST, hız sınırı), mum yönetimi, göstergeler,
  yapı, formasyonlar, piyasa bağlamı, A–F stratejileri ve durum makinesi, puan, zorunlu red koşulları, risk/maliyet,
  bildirimler (Telegram/Web Push/uygulama içi, idempotent), gönderim öncesi kontroller, sanal portföy (fonlama dahil),
  backtest (arşiv yedeği), kimlik doğrulama/CSRF/hız sınırı, lider kilidi.
- pytest: 74 test geçti.
- Arayüz (React, Türkçe, PWA): tüm sayfalar. Playwright: 22 geçti, 6 bilinçli atlandı (masaüstü, iPad yatay/dikey, iPhone 13).
- Docker imajı derlendi; docker compose (app + PostgreSQL + Caddy HTTPS) ayağa kalktı, giriş, Postgres lider kilidi
  (ikinci kopya STANDBY), yeniden başlatma doğrulandı.
- Gerçek backtest (BTC/ETH/SOL, 2026-11-01→12-10, arşiv verisi): maliyetler sonrası negatif (bkz. BACKTEST_REHBERI.md).
- Belgeler: README, KURULUM, TELEGRAM_KURULUM, SUNUCU_KURULUM, STRATEJILER, RISK_ANALIZI, BACKTEST_REHBERI, SORUN_GIDERME.

## Doğrulanamayan (bu ortamdan)
- Canlı Binance bağlantısı: bu geliştirme ortamı HTTP 451 alıyor. Canlı akış yalnızca birim testleri ve DEMO modunda sınandı.
- Gerçek Telegram / Web Push gönderimi: kullanıcının kimlik bilgileri gerekir.

## Kalan işler
- Son eklenen "Bildirim geçmişi" kartından (System.tsx) sonra Playwright testleri yeniden çalıştırılmalı.
- Sonuç raporu (spec §26) kullanıcıya verilmeli.
- Defter entegrasyonu: ertelendi (Defter CLAUDE.md gereği önce plan + onay).
