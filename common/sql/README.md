# Ortak SQL kuralları

Sorumlu: Hacı Ali

Üç sistemde (Vertica, Kinetica, BigQuery) **birebir aynı mantıkla** çalışan temizleme, özellik çıkarımı, kontrol ve metrik SQL'leri. Kurallar Gereksinim Analizi v2.0'a (Bölüm 8.3, 8.6, 7.3) dayanır.

## Klasör yapısı

```
common/sql/
├── 01_clean_trips.sql      ← referans dosyalar (açıklamalı)
├── 02_trip_features.sql
├── 03_validation.sql
├── 04_metrics.sql
├── sistem_farklari.md      ← üç sistem arasındaki SQL farkları (NFR-08)
├── vertica/    01 … 04     ← Cem: olduğu gibi çalıştırılır
├── kinetica/   01 … 04     ← Hakan: olduğu gibi çalıştırılır
└── bigquery/   01 … 04     ← Eren: olduğu gibi çalıştırılır
```

Herkes **kendi sisteminin klasöründeki** dosyaları kullanır. Sistem dosyaları referans dosyalarla aynı mantığa sahiptir; yalnızca `[Vertica'ya özel satır]`, `[Kinetica'ya özel satır]`, `[BigQuery'ye özel satır]` ile işaretli satırlar farklıdır.

## Dosyalar

| Dosya | Ne yapar | Oluşturduğu tablo |
|---|---|---|
| `01_clean_trips.sql` | Bozuk kayıtları eler (Bölüm 8.6'daki 8 kural) | `clean_trips` |
| `02_trip_features.sql` | Bölge × saat hızını ve model özelliklerini hesaplar | `zone_hour_speed`, `trip_features` |
| `03_validation.sql` | Tekrar, kural dışı satır, boş değer ve satır sayısı kontrolleri | (yalnızca sonuç döner) |
| `04_metrics.sql` | Test kümesinde RMSE, MAE, R² ve temel model karşılaştırması | (yalnızca sonuç döner) |

## Çalıştırma sırası

1. `01_clean_trips.sql`
2. **Sisteme özel K-means adımı** → `trip_zones` tablosu
3. `02_trip_features.sql`
4. `03_validation.sql` → `beklenen = 0` olan bütün satırlar 0 çıkmalı
5. **Sisteme özel LR ve RF eğitimi + tahmin** → `predictions` tablosu
6. `04_metrics.sql`

## Her sistemin üretmesi gereken iki tablo

**`trip_zones`** (K-means sonucu)

| Kolon | Açıklama |
|---|---|
| `trip_id` | Yolculuk kimliği |
| `pickup_cluster` | Biniş noktasının kümesi |
| `dropoff_cluster` | İniş noktasının kümesi |

- K-means **yalnızca eğitim kümesinin** (`split_set = 'train'`) biniş ve iniş koordinatlarıyla eğitilir.
- Koordinatlar standartlaştırılır, **k = 8**, en fazla 20 iterasyon, seed = 42 (Bölüm 7.3).
- k = 8, dirsek analizi sonucunda ekip kararıyla seçildi (raporun ilk sürümünde 20 idi). Analiz: `notebooks/elbow_k_secimi.ipynb`.
- Eğitilen model **tüm yolculuklara** (train + test) uygulanır.

**`predictions`** (Bölüm 8.3)

| Kolon | Açıklama |
|---|---|
| `trip_id` | Test yolculuğunun kimliği |
| `model_id` | Modelin adı (ör. `vertica_lr_s`) |
| `predicted_value` | Tahmin edilen ücret |
| `actual_value` | Gerçek ücret (`fare_amount`) |

## Veri boyutu

SQL'lerde boyut filtresi yoktur. Her deneyde `raw_trips` tablosuna **yalnızca o boyutun satırları** yüklenir:

| Deney | Yüklenecek satırlar |
|---|---|
| S (~1M) | `size_bucket = 1` |
| M (~3M) | `size_bucket <= 2` |
| L (~10M) | tüm satırlar |

## Raporda tanımlı olmayan, ekip onayı bekleyen kararlar

- **Havalimanı kutuları** (biniş veya iniş noktası kutunun içindeyse 1):
  - JFK: enlem 40,620–40,670 · boylam −73,830 … −73,750
  - LGA: enlem 40,765–40,785 · boylam −73,890 … −73,855
  - EWR: enlem 40,670–40,710 · boylam −74,195 … −74,155
- **Yoğun saat:** hafta içi 07:00–09:59 ve 16:00–19:59.
- **Eksik bölge-saat hızı:** Eğitim verisinde hiç görülmemiş bir (bölge, saat, hafta sonu) birleşimi için eğitim verisinin genel ortalama hızı kullanılır.
- **`trip_zones` tablosu:** Bölüm 8.2'deki tablo listesinde yoktur. K-means sonucunu ortak SQL'e bağlamak için eklendi.

## Kural değişirse

Bir kural ya da formül değişirse **dört yer birlikte** güncellenir: referans dosya ve `vertica/`, `kinetica/`, `bigquery/` klasörlerindeki karşılığı. Aksi hâlde sistemler farklı veriyle çalışır ve karşılaştırma geçersiz olur (NFR-01).

## Test durumu

- Temizleme kuralları 20.000 rastgele kayıtta bağımsız bir Python uygulamasıyla karşılaştırıldı, sonuçlar birebir aynı çıktı.
- Bütün zincir (01 → K-means → 02 → 03 → 04) Muhammed'in 1M verisinde (`raw_trips_S_1M.csv`) SQLite'ta çalıştırıldı:
  - 1.000.207 ham satırdan **970.860** satır temiz kaldı (776.839 train, 194.021 test).
  - `03_validation.sql` içindeki 14 kontrolün hepsi geçti.
  - `04_metrics.sql` sonuçları scikit-learn'ün hesabıyla virgülden sonra 4 haneye kadar aynı çıktı.
  - Havalimanı kutuları: resmî JFK tarifesiyle (`ratecode_id = 2`) yapılan yolculukların %96'sı `is_jfk = 1`, Newark tarifesiyle (`ratecode_id = 3`) yapılanların %94'ü `is_ewr = 1` çıktı.
- Vertica, Kinetica ve BigQuery'de **henüz çalıştırılmadı**. İlk denemede hata çıkarsa önce sisteme özel işaretli satırlara bakın. Her sistemde 1M veride temiz satır sayısı **970.860** çıkmalıdır.
