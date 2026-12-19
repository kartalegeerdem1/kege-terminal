# Göstergeler, Stratejiler, Piyasa Bağlamı ve Kalite Puanı

Bu belge, uygulamadaki her hesaplamanın **tam tanımını** verir. Kaynak kod: `backend/app/analysis/` ve `backend/app/signals/`.

> **Teknik kalite puanı (0–100) bir kazanma olasılığı değildir.** 90 puan "%90 kâr ihtimali" anlamına gelmez.
> Ağırlıklar ve eşikler deneyseldir; yalnızca geriye dönük ve ileriye dönük testlerle değerlendirilebilir.

## 1. Genel kurallar

- Tüm göstergeler yalnızca **kapanmış** mumlarla hesaplanır. Açık (devam eden) mum sinyal üretmez.
- Hesaplamalar nedenseldir: `i` anındaki değer yalnızca `0..i` verisini kullanır (testlerle doğrulanır:
  geleceğe ait veriler değiştirildiğinde geçmiş değerler değişmez).
- 3m/5m/15m/1h mumları 1m mumlardan UTC hizalı türetilir. Üst zaman dilimi değeri, ancak o mum **kapandıktan sonra**
  1m analizine dahil edilir (ör. 10:05'te kapanan 5m mumu, 10:05:00 sonrasında kapanan 1m mumlarından itibaren görünür).
- Salınım (swing) noktaları her iki yanda `k=3` mum gerektirir; bu nedenle bir salınım `i` mumunda oluşsa da
  ancak `i+3` mumu kapandıktan sonra **bilinir** ve kullanılır.
- Eksik veri asla uydurulmaz; eksik bileşen "veri yok" olarak işaretlenir.

## 2. Gösterge tanımları

`c` kapanış, `h` en yüksek, `l` en düşük, `v` hacim (baz varlık), `q` kotasyon hacmi (USDT), `tbq` taker alış kotasyon hacmi.

| Gösterge | Tanım |
|---|---|
| SMA(n) | Son `n` değerin aritmetik ortalaması |
| EMA(n) | `y_i = α·x_i + (1−α)·y_{i−1}`, `α = 2/(n+1)`; ilk değer ilk `n` elemanın SMA'sı |
| RMA(n) (Wilder) | Aynı özyineleme, `α = 1/n`, SMA ile başlatılır |
| RSI(14) | `Δ = c_i − c_{i−1}`; `AG = RMA(max(Δ,0))`, `AL = RMA(max(−Δ,0))`; `RSI = 100 − 100/(1 + AG/AL)`; `AL=0` ise 100 (AG>0) veya 50 (ikisi de 0) |
| MACD(12,26,9) | `çizgi = EMA12(c) − EMA26(c)`, `sinyal = EMA9(çizgi)`, `histogram = çizgi − sinyal` |
| True Range | `max(h−l, |h−c_{i−1}|, |l−c_{i−1}|)`; ilk mumda `h−l` |
| ATR(14) | `RMA14(TR)` |
| ADX(14) | Wilder: `+DM = h_i−h_{i−1}` (yalnız `> −DM` ve `>0` ise), `−DM = l_{i−1}−l_i` (simetrik); `±DI = 100·RMA(±DM)/ATR`; `DX = 100·|+DI−−DI|/(+DI+−DI)`; `ADX = RMA14(DX)` |
| Bollinger(20,2) | `orta = SMA20`, `σ` popülasyon std (ddof=0), `üst/alt = orta ± 2σ`, `genişlik = (üst−alt)/orta` |
| VWAP | UTC gün başında sıfırlanır: `Σ(tipik·v)/Σv`, `tipik = (h+l+c)/3` |
| Momentum(10) | `c_i − c_{i−10}` |
| ROC(10) | `100·(c_i/c_{i−10} − 1)` |
| Gerçekleşen volatilite(30) | Son 30 log getirinin std'si (ddof=1), yüzde, yıllıklandırılmamış |
| Yüzdelik sıra(120) | `x_i`'nin önceki 120 değer içindeki yüzdelik konumu (0–100); yalnız geçmiş kullanılır |
| Göreli hacim | Son 3 kapanmış mumun ortalama hacmi / ondan önceki 20 mumun ortalama hacmi |
| Hacim ivmesi | `SMA5(v)`'nin bir önceki değere göre yüzde değişimi |
| OBV | `c` artarsa `+v`, düşerse `−v`, eşitse 0; kümülatif |
| Taker ayrımı | alıcı agresif = `tbq`, satıcı agresif = `q − tbq`, delta = fark |
| CVD | Mum bazlı deltanın kümülatif toplamı (mum taker alanlarından; tik verisi değildir) |
| Taker alış oranı(3) | Son 3 mumda `Σtbq / Σq` |
| Akış dengesizliği (60 sn) | aggTrade akışından: `(agresif alış − agresif satış)/(toplam)` son 60 saniye |
| BTC korelasyonu | Son 60 1m log getirisi için Pearson korelasyonu |

## 3. Piyasa yapısı

- **Salınım tepe/dip:** `h_i`, `[i−3, i+3]` penceresinin tek en yüksek değeriyse tepe (dip için simetrik).
- **Etiketler:** her yeni tepe öncekinden yüksekse HH, değilse LH; dip için HL / LL.
- **Yapısal trend:** son 4 etiketin en az 3'ü HH/HL ise `UP`, LH/LL ise `DOWN`, aksi halde `RANGE`.
- **BOS (yapı kırılımı):** trend `UP` iken kapanış son bilinen tepenin üstünde (aşağı için simetrik).
- **CHoCH (karakter değişimi):** trend `DOWN` iken kapanış son bilinen tepenin üstünde (veya tersi).
- **Destek/direnç bölgeleri:** son 30 bilinen salınım fiyatı 0,35×ATR toleransla kümelenir; dokunma sayısı bölgenin gücüdür.
- **Konsolidasyon:** son 20 mumun aralığı `< 3×ATR`.
- **Ema trendi (`trend_at`):** `c > EMA21 > EMA50` → UP; `c < EMA21 < EMA50` → DOWN; aksi NEUTRAL.

## 4. Mum formasyonları (yalnız destekleyici kanıt)

Gövde `|c−o|`, aralık `h−l`, üst fitil `h−max(o,c)`, alt fitil `min(o,c)−l`.

| Formasyon | Koşul |
|---|---|
| Doji | gövde/aralık ≤ 0,10 |
| Çekiç | alt fitil ≥ 2×gövde, üst fitil ≤ 0,25×aralık, gövde/aralık < 0,4 |
| Kayan yıldız | üst fitil ≥ 2×gövde, alt fitil ≤ 0,25×aralık, gövde/aralık < 0,4 |
| Pin bar | bir fitil ≥ 0,6×aralık |
| Yutan (boğa) | önceki düşüş, mevcut yükseliş; `c ≥ önceki o`, `o ≤ önceki c`, gövde daha büyük (ayı için simetrik) |
| İç / dış mum | aralık öncekinin içinde / dışında |
| Güçlü momentum mumu | gövde ≥ 1,2×ATR ve gövde/aralık ≥ 0,7 |
| Fitil reddi | ilgili fitil ≥ 0,5×aralık ve kapanış aralığın diğer yarısında |

Formasyonlar tek başına sinyal üretmez.

## 5. Piyasa bağlamı motoru

- **BTC ve ETH yönü:** 5m `c > EMA21 > EMA50` → +1, tersi → −1; ayrıca ADX ≥ 25 ve 15 dk değişim aynı yönde |≥%0,3| ise ±2.
- **Genişlik:** izlenen evrende son 15 dakikada yükselenlerin oranı. >%65 → +1, <%35 → −1.
- **Yön puanı** = BTC + ETH + genişlik (−5..+5): ≥ +4 GÜÇLÜ YÜKSELİŞ, ≥ +2 YÜKSELİŞ, ≤ −4 GÜÇLÜ DÜŞÜŞ, ≤ −2 DÜŞÜŞ, aksi NÖTR.
- **Uyarı bayrakları:** veri kapsaması < %60 → KARARSIZ; medyan 1m ATR% yüzdelik sırası ≥ 90 → YÜKSEK VOLATİLİTE;
  medyan göreli hacim < 0,4 → DÜŞÜK LİKİDİTE.
- Çelişen kanıtlar (ör. BTC yukarı, ETH aşağı) gizlenmez, ayrı listelenir.
- Göreli metrikler (her parite): BTC'ye ve ETH'ye göre 15 dk göreli getiri (yüzde puan farkı), 60 dakikalık BTC korelasyonu.

## 6. Stratejiler

Her strateji bir durum makinesi kullanır:

```
WATCHING → SETUP_DETECTED → AWAITING_CONFIRMATION → CONFIRMED → ALERTED → COMPLETED
                         ↘ INVALIDATED / EXPIRED          ↘ REJECTED (zorunlu red koşulu)
```

Bir kurulum **en az bir sonraki kapanmış mumla** teyit edilmeden sinyal olmaz. `confirm_bars` süresinde teyit gelmezse
EXPIRED olur. Her stratejinin bir sürümü vardır (`1.0.0`); backtestte `+bt` eki, geçmiş emir defteri/OI/fonlama
verisinin kullanılmadığını belirtir.

### A — Hacim teyitli kırılım (`lookback=20, min_rv=1.5, min_taker=0.52, max_break_atr=2.5, confirm_bars=2`)
- **Seviye:** kırılım mumundan **önceki** 20 kapanmış 1m mumun en yüksek/en düşük değeri.
- **Tetik:** kapanış seviyenin ötesinde, önceki kapanış seviyenin içinde.
- **Teyit:** sonraki mum seviyenin ötesinde kapanır, göreli hacim ≥ 1,5, son 3 mum taker alış oranı ≥ 0,52 (short için ≤ 0,48).
- **Geçersizlik:** kapanış seviyenin içine döner; geçersizlik fiyatı kırılım mumunun ucunun 0,15 ATR ötesi.
- **Red:** kırılım mumu gövdesi > 2,5 ATR (hareket kaçtı).

### B — Kırılım sonrası yeniden test (`min_age=3, max_age=12, touch_atr=0.2, min_rv=1.1`)
- **Gereken:** 3–12 mum önce kapanışla kırılmış, kırılımdan önce tanımlı 20 mumluk seviye; arada seviye kapanışla geri alınmamış.
- **Tetik:** fiyat seviyeye 0,2 ATR yaklaşır, kapanış doğru tarafta.
- **Teyit:** sonraki mum retest mumunun ucunun ötesinde kapanır, göreli hacim ≥ 1,1.
- **Geçersizlik:** retest mumunun ucunun 0,1 ATR ötesi veya kapanışın seviyenin içine dönmesi.

### C — Başarısız kırılım ve dönüş (`max_age=5, min_rv=1.0`)
- **Gereken:** 1–5 mum önce kapanışla kırılmış 20 mumluk seviye.
- **Tetik:** kapanış seviyenin içine geri döner (ters yönde kurulum).
- **Teyit:** sonraki mum dönüş mumunun kapanışının ötesinde ve seviyenin içinde kapanır, göreli hacim ≥ 1,0.
- **Geçersizlik:** kırılım ucunun 0,1 ATR ötesi veya seviyenin yeniden kırılması.

### D — Likidite süpürmesi (`min_wick=0.45, min_taker=0.5, max_swing_age=120`)
- **Gereken:** **bilinen** (teyitli) son salınım dibi/tepesi, en fazla 120 mum yaşında.
- **Tetik:** fitil seviyenin ötesine geçer, kapanış içeride; ilgili fitil mum aralığının ≥ %45'i.
- **Teyit:** sonraki mum süpürme mumunun kapanışının ötesinde kapanır, taker akışı yönle uyumlu.
- **Geçersizlik:** süpürme ucunun 0,1 ATR ötesi.

### E — Geri çekilme sonrası trend devamı (`min_adx5=20, touch_atr=0.15, pull_bars=5, rsi 35–58`)
- **Gereken:** 5m `c > EMA21 > EMA50` ve ADX ≥ 20 (short için tersi).
- **Tetik:** son 5 mumda 1m EMA21'e 0,15 ATR içinde dokunuş, RSI 35–58 bandında (short için 42–65), mum önceki mumun tepesinin üstünde ve EMA21 üstünde kapanır.
- **Teyit:** sonraki mum tetik mumunun kapanışının ötesinde kapanır.
- **Geçersizlik:** geri çekilme ucunun 0,1 ATR ötesi veya 5m trendin bozulması.

### F — Volatilite sıkışması sonrası genişleme (`max_rank=15, min_rv=1.5`)
- **Gereken:** önceki mumda Bollinger genişliğinin 120 mumluk yüzdelik sırası ≤ 15.
- **Tetik:** kapanış üst/alt bandın dışında, göreli hacim ≥ 1,5.
- **Teyit:** sonraki mum tetik kapanışının ötesinde kapanır.
- **Geçersizlik:** tetik anındaki bant ortası (SMA20).

Her parite için strateji+yön başına aynı anda yalnızca bir aktif kurulum tutulur.

## 7. Teknik kalite puanı (0–100)

Bileşenler 0..1 arasında puanlanır, ağırlıklı ortalaması 100'e ölçeklenir. Varsayılan ağırlıklar
(Ayarlar'dan değiştirilebilir): yapı 20, hacim 20, çoklu zaman dilimi 15, emir akışı 15, bağlam 10, likidite 10, R/G 10.

**Çift sayım önlenir:** ilişkili göstergeler aynı aileden tek puan alır (ör. göreli hacim, hacim ivmesi ve OBV
"hacim" ailesinde toplam ≤ 1). **Eksik bileşen** (ör. emir defteri yok) puana 0 olarak katılmaz; hesaptan çıkarılır ve
kalan ağırlıklar yeniden ölçeklenir. Hangi bileşenin eksik olduğu sinyal ayrıntısında gösterilir.

| Bileşen | Hesap |
|---|---|
| Yapı | 0,3 (tanımlı seviye) + 0,3 (1m yapı yönle uyumlu) + 0,4 (5m yapı uyumlu) − 0,2 (5m ters) |
| Hacim | `0,75·clip((göreli hacim − 1)/2)` + 0,15 (hacim ivmesi > 0) + 0,10 (10 mumluk OBV yönle uyumlu) |
| Çoklu zaman dilimi | 5m 0,40 + 15m 0,35 + 1h 0,25 (her biri `trend_at` yönle aynıysa) |
| Emir akışı | Mevcut alt bileşenlerin ağırlıklı ortalaması: taker alış oranı (0,4), 60 sn akış dengesizliği (0,3), ±%0,25 defter dengesizliği (0,1, tek anlık görüntü olduğu için düşük), OI değişimi+fiyat uyumu (0,2) |
| Bağlam | Rejim yönle uyumlu 1 / ters 0 / nötr 0,5; BTC korelasyonu `w=|ρ|` ile karıştırılır: `uyum·w + 0,5·(1−w)`; uyarı bayrağı varsa ×0,6 |
| Likidite | `0,5·(1 − spread/azami spread)` + `0,5·clip(±%0,5 derinlik / (5×asgari derinlik))`; derinlik ölçülemezse yalnız spread, ×0,7 |
| R/G | `clip((net R/G − 1)/2)` |

**Sınıflar:** 85–100 Yüksek teknik kalite · 70–84 İzleme listesi · 50–69 Gelişen · 0–49 Zayıf.
Varsayılan teyit eşiği 70, bildirim eşiği 85'tir. Eşikler yalnızca daha fazla bildirim üretmek için düşürülmemelidir.

## 8. Zorunlu red koşulları (puandan bağımsız)

Puan ne olursa olsun aşağıdakilerden biri varsa sinyal **reddedilir** ve gerekçe saklanır (Sinyaller → Reddedilen adaylar):

| Kod | Anlamı |
|---|---|
| NOT_WARM | Gösterge ısınması için yeterli geçmiş yok |
| MISSING_CANDLES | Kurtarılamamış eksik 1m mum |
| STALE_DATA | Fiyat verisi 5 sn'den eski |
| BOOK_UNRELIABLE | Emir defteri senkronize değil |
| SPREAD_TOO_HIGH | Spread azami değerin üstünde (varsayılan 8 bps) |
| LOW_LIQUIDITY | ±%0,5 derinlik asgari değerin altında (varsayılan 25.000 USDT) |
| INVALIDATED | Giriş fiyatı geçersizlik seviyesinin yanlış tarafında |
| COSTS_DOMINATE | Potansiyel hareket ≤ 2× toplam maliyet |
| LOW_RR | Maliyet sonrası net R/G < asgari (varsayılan 1,2) |
| MOVED_TOO_FAR | Giriş, kurulum seviyesinden > 1,5 ATR uzakta |
| SINGLE_SPIKE | Son 3 mumun hacminin > %80'i tek mumda ve o mumun aralığı > 3 ATR |
| CONFLICT | 15m ve 1h birlikte ters yönde **ve** piyasa güçlü ters rejimde |
| LOW_SCORE | Puan teyit eşiğinin altında |

Gönderimden hemen önce ek kontroller: `SIGNAL_TOO_OLD` (teyitten > 90 sn), taze fiyatla `INVALIDATED`,
`MOVED_TOO_FAR` (teyit fiyatından > 0,5 ATR), taze fiyatla yeniden hesaplanan `LOW_RR` / `COSTS_DOMINATE`, `DUPLICATE`
(aynı parite+yönde aktif uyarı veya bekleme süresi).

## 9. Sonuç takibi

Teyitli her sinyal için 1, 3, 5, 10, 15 ve 30. dakikalarda yönlü getiri, en olumlu (MFE) ve en olumsuz (MAE) hareket,
hedef/geçersizlik hangisinin önce görüldüğü kaydedilir. Bu ileriye dönük test istatistikleri Sinyaller sayfasında
backtest sonuçlarından **ayrı** gösterilir.
