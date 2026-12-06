# Sistemler arası SQL farkları

Gereksinim: **NFR-08 (Taşınabilirlik)** — SQL lehçe farkları belgelenmeli, iş mantığı üç sistemde aynı kalmalıdır.

Bu belge, `common/sql/` dosyalarında üç sistem arasında farklı yazılan her şeyi bir arada gösterir. Burada listelenmeyen her satır üç sistemde birebir aynıdır.

## 1. Fonksiyon farkları

| İşlem | Vertica | Kinetica | BigQuery | Kullanıldığı dosya |
|---|---|---|---|---|
| İki zaman arasındaki fark (saniye) | `DATEDIFF('second', başlangıç, bitiş)` | `TIMESTAMPDIFF(SECOND, başlangıç, bitiş)` | `DATETIME_DIFF(bitiş, başlangıç, SECOND)` | 01 |
| Saat (0–23) | `EXTRACT(HOUR FROM t)` | `HOUR(t)` | `EXTRACT(HOUR FROM t)` | 02 |
| Haftanın günü (1 = Pazar … 7 = Cumartesi) | `DAYOFWEEK(t)` | `DAYOFWEEK(t)` | `EXTRACT(DAYOFWEEK FROM t)` | 02 |
| Tablo adı | `clean_trips` | `clean_trips` | `<dataset>.clean_trips` veya varsayılan dataset | hepsi |

Dikkat: BigQuery'nin `DATETIME_DIFF` fonksiyonunda argüman sırası **terstir**: önce bitiş, sonra başlangıç.

## 2. Veri tipi farkları (Bölüm 8.5)

| Mantıksal tip | Vertica | Kinetica | BigQuery |
|---|---|---|---|
| Tam sayı (kimlik) | INTEGER (64 bit) | LONG / BIGINT | INT64 |
| Küçük tam sayı / bayrak (0/1) | INTEGER | INT | INT64 |
| Ondalık (koordinat, ücret) | FLOAT (64 bit) | DOUBLE | FLOAT64 |
| Tarih-saat (saat dilimsiz) | TIMESTAMP | DATETIME / TIMESTAMP | **DATETIME** |
| Kısa metin | VARCHAR(n) | VARCHAR(n) | STRING |

BigQuery'de tarih kolonları **DATETIME** olmalıdır (VT-09). `STRING` ya da `TIMESTAMP` olarak yüklenirse `DATETIME_DIFF` hata verir. Parquet'ten yüklerken kolon tipi kontrol edilmelidir.

`raw_trips_full.parquet` ve `raw_trips_S_1M.parquet` dosyalarındaki tarih kolonları `timestamp[us]` tipinde güncellenmiştir. BigQuery'de yükleme sonrası tipin `DATETIME` olduğu doğrulanmalıdır; gerekirse dönüşüm `01_clean_trips.sql` içinde değil, `raw_trips` tablosu oluşturulurken yapılmalıdır. Böylece `01_clean_trips.sql` üç sistemde aynı kalır.

## 3. Bilerek kaçınılan farklar

Bazı fonksiyonlar bir sistemde olup diğerinde olmadığı ya da farklı çalıştığı için hiç kullanılmadı. Böylece fark yaratacak satır sayısı en aza indirildi:

| Kaçınılan | Neden | Yerine kullanılan |
|---|---|---|
| `RADIANS()` | BigQuery'de yok | `× 0.017453292519943295` (π/180) |
| `DEGREES()` | Tutarlılık için | `× 57.29577951308232` (180/π) |
| Ondalık sayıda `MOD()` | BigQuery'de FLOAT64 ile çalışmaz | `CASE WHEN açı < 0 THEN açı + 360 ...` |
| CTAS içinde `WITH` (CTE) | Sistemler arasında desteği farklı olabilir | Alt sorgu (`FROM ( ... ) t`) |
| Hız için bölme | Sıfıra bölme riski | `km * 3600 <= 100 * saniye` |
| `GROUP BY 1, 2` (sıra numarası) | Her sistemde desteklenmeyebilir | Kolon adlarıyla `GROUP BY` |
| Yorum satırında `;` | Komutları `;` ile bölen araçlarda hata verir | Virgül |

Üç sistemde aynı çalıştığı varsayılan fonksiyonlar: `SIN`, `COS`, `ASIN`, `ATAN2(y, x)`, `SQRT`, `POWER`, `ABS`, `AVG`, `SUM`, `COUNT`, `COALESCE`, `CASE`, `BETWEEN`, `UNION ALL`, `LEFT JOIN`, `CROSS JOIN`.

## 4. Tablo oluşturma ve silme

| İşlem | Vertica | Kinetica | BigQuery |
|---|---|---|---|
| Tablo silme | `DROP TABLE IF EXISTS t` | `DROP TABLE IF EXISTS t` | `DROP TABLE IF EXISTS t` |
| Sorgudan tablo (CTAS) | `CREATE TABLE t AS SELECT ...` | `CREATE TABLE t AS SELECT ...` (bazı sürümlerde `AS ( SELECT ... )`) | `CREATE TABLE t AS SELECT ...` |
| INSERT / UPDATE / DELETE | Var | Var | **Sandbox'ta yok** (BQ-3) |

Bu yüzden bütün katmanlar üç sistemde de CTAS ile oluşturulur (VT-03).

## 5. Makine öğrenmesi söz dizimi (Bölüm 6)

Bu kısım ortak SQL'lerde yoktur, her sistemin kendi adımıdır. Karşılaştırma için burada listelenmiştir.

| Görev | Vertica | Kinetica | BigQuery |
|---|---|---|---|
| Eğitim | `LINEAR_REG`, `RF_REGRESSOR`, `KMEANS` | Python UDF (scikit-learn), `create_proc` + `execute_proc` | `CREATE MODEL ... OPTIONS(model_type = ...)` |
| Tahmin | `PREDICT_LINEAR_REG`, `PREDICT_RF_REGRESSOR`, `APPLY_KMEANS` | UDF çıktı tablosu | `ML.PREDICT` |
| Değerlendirme | `MSE`, `RSQUARED` | UDF içinde | `ML.EVALUATE` |

Karşılaştırmada üç sistemde de aynı formül kullanılsın diye metrikler sistemin kendi fonksiyonlarıyla değil, `04_metrics.sql` ile hesaplanır (FR-13).

BigQuery ML'ye özel notlar:

- **Seed yok:** `KMEANS` ve `RANDOM_FOREST_REGRESSOR` için BigQuery ML'de seed parametresi bulunmuyor, bu yüzden seed = 42 BigQuery'de uygulanamıyor. K-means `kmeans_init_method = 'KMEANS++'` ile, RF `subsample = 0.8` ile çalışır. Tekrarlanan eğitimlerde sonuçlar çok az farklı çıkabilir.
- **Küme numaraları:** `ML.PREDICT` küme numarasını 1'den başlatır (`CENTROID_ID`). Diğer iki sistemle aynı olsun diye `trip_zones` oluşturulurken `CENTROID_ID - 1` yazılır (0–7).
- **Standartlaştırma:** K-means'te `standardize_features = TRUE` kullanılır, ölçekleme parametreleri modelin içinde saklanır ve `ML.PREDICT` aynı ölçeklemeyi uygular.
- **Kendi ayrımı kapalı:** Train/test ayrımı `split_set` kolonuyla yapıldığı için LR ve RF'de `data_split_method = 'NO_SPLIT'` kullanılır.

## 6. Doğrulanması gerekenler

- [ ] Kinetica: `TIMESTAMPDIFF`, `HOUR`, `DAYOFWEEK` ve CTAS söz dizimi (Hakan)
- [x] Parquet dosyasında tarih kolonlarının tarih tipinde kaydedilmesi (Muhammed)
- [x] BigQuery: tarih kolonlarının DATETIME tipinde yüklendiği (Eren). Parquet'teki `timestamp[us]` kolonlar BigQuery'ye `TIMESTAMP` olarak yükleniyor. `systems/bigquery/load_raw_trips.py` bunları `raw_trips` oluşturulurken `CAST(... AS DATETIME)` ile çeviriyor, saat kayması yok. 1M veride 01–04 dosyaları değişiklik yapılmadan çalıştı: 970.860 temiz satır, 03'teki bütün kontroller 0.
- [ ] Vertica: dosyaların değişiklik yapılmadan çalıştığı (Cem)

Doğrulandıkça bu listeyi güncelleyin. Bir fonksiyon beklenenden farklı çalışırsa tablo 1'e not düşün.
