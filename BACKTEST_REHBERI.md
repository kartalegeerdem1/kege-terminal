# Backtest Rehberi

Backtest, canlı tarayıcıyla **aynı** gösterge, strateji, puan ve red kodunu geçmiş 1m mumlar üzerinde çalıştırır.

## 1. Veri

- Kaynak: önce Binance REST (`/fapi/v1/klines`); erişilemezse (ör. HTTP 451) resmî arşiv **data.binance.vision**
  (`data/futures/um/daily/klines/<SEMBOL>/1m/`). Kullanılan kaynak sonuç sayfasında listelenir.
- İndirilen günler veri klasöründe (`DATA_DIR/cache`, yerelde `backend/data/cache/`) sıkıştırılmış olarak önbelleğe alınır.
- Üst zaman dilimleri 1m'den türetilir (canlıyla aynı yöntem).
- **Kullanılmayan veriler:** geçmiş emir defteri derinliği, geçmiş açık pozisyon (OI) ve geçmiş fonlama.
  Bunlar uydurulmaz; ilgili puan bileşenleri hesaptan çıkarılır ve strateji sürümü `+bt` ekiyle işaretlenir.
  Spread, kullanıcı tarafından girilen sabit bir varsayımdır (varsayılan 1 bps).
- En fazla 186 günlük aralık; bitiş tarihi bugünden önce olmalıdır (tamamlanmış günler).

## 2. Simülasyon kuralları (geleceğe bakmama)

1. Her 1m mum kapanışında yalnızca o ana kadar **kapanmış** veriler kullanılır. Salınım noktaları sağdaki 3 mum
   kapanmadan bilinmez; üst zaman dilimi mumları kapanmadan kullanılmaz.
2. Kurulum, sonraki mumlarla teyit edilir (canlıdaki durum makinesiyle aynı).
3. **Giriş:** teyit mumundan **sonraki** mumun açılışı + yarım spread + kayma.
4. **Çıkış:** geçersizlik veya engel (hedef) mum yüksek/düşük değerleriyle kontrol edilir; hiçbiri olmazsa
   tutma süresi (varsayılan 10 dk) sonunda kapanış. Çıkışa yarım spread + kayma uygulanır, iki yönde taker komisyonu düşülür.
5. **Aynı mumda hem hedef hem geçersizlik** görülürse mum içi sıra bilinemez → **zarar** varsayılır ve işlem "belirsiz" olarak sayılır.
6. Açılış zaten geçersizliğin ötesindeyse (boşluk) çıkış açılış fiyatından yapılır.
7. Aynı sembolde açık bir işlem varken yeni sinyal atlanır (çakışma yok).

Bu kurallar `tests/test_backtest.py` içinde test edilir: geleceğe ait mumlar değiştirildiğinde geçmiş sinyaller
değişmez, aynı girdiyle sonuçlar birebir aynıdır.

## 3. Eğitim / doğrulama / örneklem dışı

Sinyaller zaman sırasına göre **%60 eğitim, %20 doğrulama, %20 örneklem dışı** bölünür.

"Eşiği optimize et" seçilirse puan eşiği (50, 60, 70, 80, 85, 90 adayları) **yalnızca eğitim bölümünde** en yüksek
beklentiyi veren değer olarak seçilir (en az 10 işlem şartıyla). Doğrulama ve örneklem dışı sonuçlar bu seçimden
bağımsızdır; asıl değerlendirilmesi gereken **örneklem dışı** sonuçtur. Eğitimde iyi, örneklem dışında kötü sonuç
aşırı uyum (overfitting) işaretidir.

## 4. Raporlanan metrikler

| Metrik | Tanım |
|---|---|
| İşlem sayısı, kazanç/kayıp | Net getirisi > 0 olan işlemler kazanç sayılır |
| Kazanma oranı + %95 GA | Wilson güven aralığı |
| Ortalama net getiri + %95 GA | Nominale göre %, normal yaklaşım |
| Medyan getiri, beklenti | |
| Kâr faktörü | Toplam kazanç / toplam kayıp |
| Art arda en fazla kayıp | |
| Ortalama MFE / MAE | En olumlu / en olumsuz hareket (giriş fiyatına göre %) |
| Brüt ortalama | Maliyetler öncesi; maliyetlerin etkisini görmek için |
| Ufuk istatistikleri | 1, 3, 5, 10, 15, 30 dk sonraki yönlü getiri |
| Kırılımlar | Stratejiye, sembole, saate (İstanbul), yöne göre |
| Sermaye eğrisi | 1x ve 2x (eşit marj) |
| Red gerekçeleri | Hangi zorunlu red koşulunun kaç kez tetiklendiği |

30'dan az işlemli gruplar "küçük örneklem" olarak işaretlenir. Tüm işlemler CSV olarak indirilebilir.

## 5. Örnek gerçek çalıştırma (bu geliştirme ortamında yapıldı)

BTCUSDT, ETHUSDT, SOLUSDT · 2026-11-01 → 2026-12-10 · 1m arşiv verisi (sembol başına 57.600 mum) ·
varsayılan maliyetler (taker %0,05, kayma 2 bps, spread 1 bps) · eşik yalnız eğitimde seçildi (60):

| Bölüm | İşlem | Kazanma oranı (%95 GA) | Ort. net getiri | Kâr faktörü |
|---|---|---|---|---|
| Eğitim | 204 | %27,9 (22,2–34,5) | −%0,139 | 0,44 |
| Doğrulama | 73 | %49,3 (38,2–60,5) | −%0,017 | 0,93 |
| Örneklem dışı | 62 | %25,8 (16,6–37,9) | −%0,184 | 0,48 |

Tüm işlemlerde brüt ortalama +%0,029, net ortalama −%0,121: **varsayılan ayarlarla stratejiler bu dönemde maliyetleri
karşılayamamıştır.** Bu sonuç gizlenmemeli, eşikler yalnızca sonucu güzelleştirmek için gevşetilmemelidir. Platformun
amacı tam olarak bu tür değerlendirmeyi mümkün kılmaktır; canlı ileriye dönük test sonuçlarıyla birlikte izlenmelidir.

## 6. Yorumlama uyarıları

- Geçmiş performans gelecekteki sonuçları garanti etmez.
- Teknik kalite puanı kazanma olasılığı değildir; puan ile getiri arasındaki ilişki backtestte ayrıca incelenmelidir.
- Backtestte emir defteri/OI/fonlama bileşenleri olmadığından puanlar canlı puanlarla birebir karşılaştırılamaz.
- Mum içi fiyat yolu bilinmediğinden sonuçlar yaklaşık ve ihtiyatlıdır.
