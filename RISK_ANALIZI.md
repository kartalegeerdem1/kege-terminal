# Risk ve Maliyet Analizi

Her teyitli sinyal için gösterilen risk değerleri **tahminidir**. Gerçek kayıplar fiyat boşlukları, ani hareketler,
kayma ve gecikme nedeniyle daha büyük olabilir. **Hiçbir kaldıraç düzeyi güvenli değildir.**
Bu uygulama gerçek emir göndermez; tüm rakamlar varsayımsaldır.

## 1. Fiyatlar

| Değer | Tanım |
|---|---|
| Giriş fiyatı | LONG için teyit anındaki en iyi **satış (ask)**, SHORT için en iyi **alış (bid)** fiyatı |
| Orta fiyat | `(bid + ask) / 2` |
| Anında çıkış fiyatı | LONG için bid, SHORT için ask |
| Geçersizlik | Stratejinin tanımladığı seviye (bkz. STRATEJILER.md) |
| Engel / hedef | Yöndeki en yakın teknik engel: 5m/15m/1h **bilinen** salınım tepe/dipleri ve 5m VWAP. 0,1×ATR(5m)'den yakın engeller yok sayılır. 3×ATR(5m) içinde engel yoksa **ATR projeksiyonu (2×ATR 5m)** kullanılır ve açıkça öyle etiketlenir |

Spread, giriş ve anında çıkış fiyatlarının içinde olduğu için **ayrıca maliyet olarak eklenmez** (çift sayım önlenir).

## 2. Maliyetler (gidiş-dönüş, yüzde)

```
kayma         = 2 × kayma_bps / 100         (giriş + çıkış)
komisyon      = 2 × taker_%                 (varsayılan taker %0,05 → %0,10)
fonlama       = max(0, oran × yön) × 100    yalnızca ufuk içinde bir fonlama anı varsa ve aleyhteyse
toplam maliyet = kayma + komisyon + fonlama
```

- Kayma: emir defteri senkronsa, sanal pozisyon büyüklüğünde bir piyasa emrinin defteri "yürüyerek" ortalama dolum
  fiyatının en iyi fiyattan sapması ölçülür. Defter yoksa veya derinlik yetmezse ayarlardaki varsayılan (2 bps) kullanılır.
- Fonlama: pozitif oranda LONG öder, negatif oranda SHORT öder. Lehte fonlama risk tahmininde gelir sayılmaz (ihtiyatlı).
- Maker komisyonu ayarlarda tutulur ancak tüm simülasyonlar **taker (piyasa emri)** varsayar.

## 3. Risk/getiri

```
risk_%      = (giriş − geçersizlik) × yön / giriş × 100
getiri_%    = (engel − giriş) × yön / giriş × 100
brüt R/G    = getiri_% / risk_%
net R/G     = (getiri_% − toplam maliyet) / (risk_% + toplam maliyet)
```

- **Maliyetler baskın (COSTS_DOMINATE):** `getiri_% ≤ 2 × toplam maliyet` → sinyal reddedilir.
- **Düşük R/G (LOW_RR):** `net R/G < asgari` (varsayılan 1,2) → reddedilir.

## 4. Kaldıraç simülasyonu (1x / 2x)

Eşit **marjla** karşılaştırma yapılır (marj = bakiye × işlem başına marj %, varsayılan %10):

```
1x: pozisyon büyüklüğü = marj        2x: pozisyon büyüklüğü = 2 × marj
geçersizlikte marja göre kayıp ≈ −(risk_% + maliyet) × kaldıraç
engelde marja göre kazanç     ≈ (getiri_% − maliyet) × kaldıraç
```

Örnek (risk %0,40, maliyet %0,14, getiri %0,90):

| | 1x | 2x |
|---|---|---|
| Geçersizlikte marja göre | −%0,54 | −%1,08 |
| Engelde marja göre | +%0,76 | +%1,52 |

Uyarılar:

- 2x kaldıraç hem kazancı hem kaybı ve **maliyeti** ikiye katlar; kayıp ihtimalini azaltmaz.
- Tasfiye (likidasyon) fiyatı **hesaplanmaz ve gösterilmez**: gerçek tasfiye fiyatı borsanın bakım marjı
  kademelerine, hesap moduna ve bakiyeye bağlıdır; bu bilgiler olmadan verilecek bir rakam uydurma olur.
- Ayarlarda kaldıraç yalnızca 1 veya 2 seçilebilir.

## 5. Sanal portföy muhasebesi

- Başlangıç: 10.000 sanal USDT (ayarlanabilir), işlem başına marj bakiyenin %10'u.
- Giriş: sinyalden sonra ayarlanabilir gecikme (varsayılan 500 ms) beklenir, **o anki** bid/ask alınır;
  veri 5 sn'den eskiyse veya gecikme sırasında geçersizlik aşıldıysa pozisyon açılmaz.
- Dolum: ask (LONG) / bid (SHORT) + tek yön kayma; çıkışta ters taraf − kayma.
- Komisyon: giriş ve çıkış nominali × taker %.
- Fonlama: pozisyon açıkken bir fonlama anı geçerse, o andan önce görülen son oranla nakit akışı uygulanır
  (gerçek borsadaki gibi lehte fonlama da kaydedilir).
- Çıkış: geçersizlik, hedef (engel) veya ufuk süresi (varsayılan 10 dk) — hangisi önce olursa.
- Her işlem için 2x kaldıraçta eşdeğer K/Z ayrıca hesaplanır (aynı marj, iki kat nominal).
- Sanal portföy her mod için ayrı tutulur; DEMO sonuçları gerçek veri sonuçlarıyla karışmaz.

## 6. Bilinen sınırlamalar

- Ani boşluklarda (gap) gerçek dolum, geçersizlik fiyatından çok daha kötü olabilir; canlı sanal portföyde çıkış
  o anki bid/ask ile yapılır, backtestte açılış geçersizliğin ötesindeyse açılış fiyatı kullanılır.
- Emir defteri anlık görüntüsü kısa sürede değişebilir; kayma tahmini garantili değildir.
- Komisyon oranları hesabınızın VIP kademesine ve indirimlere göre farklı olabilir; Ayarlar'dan güncelleyin.
