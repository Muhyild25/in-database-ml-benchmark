-- =====================================================================
-- 01_clean_trips.sql  —  Referans SQL: raw_trips -> clean_trips
-- Sorumlu: Hacı Ali  ·  Gereksinimler: Bölüm 8.6 (temizleme kuralları), 8.3 (şema)
--
-- Aşağıdaki mantık üç sistemde de BİREBİR AYNI kalmalıdır (NFR-01, NFR-08).
-- Her sistem SQL'i biraz farklı yazar (ör. iki zaman arasındaki farkı bulan
-- fonksiyonun adı Vertica, Kinetica ve BigQuery'de farklıdır). Bu yüzden
-- [SİSTEME GÖRE DEĞİŞİR] ile işaretli satırları kendi sisteminizdeki
-- karşılığıyla değiştirin, diğer satırlara dokunmayın.
-- Bu dosya Vertica söz dizimiyle yazılmıştır.
--
-- [SİSTEME GÖRE DEĞİŞİR] Yolculuk süresi (saniye):
--   Vertica  : DATEDIFF('second', tpep_pickup_datetime, tpep_dropoff_datetime)
--   Kinetica : TIMESTAMPDIFF(SECOND, tpep_pickup_datetime, tpep_dropoff_datetime)
--   BigQuery : DATETIME_DIFF(tpep_dropoff_datetime, tpep_pickup_datetime, SECOND)
--              (BigQuery'de argüman sırası terstir: önce bitiş, sonra başlangıç)
--
-- [SİSTEME GÖRE DEĞİŞİR] Tablo adları:
--   BigQuery'de tablo adının önüne dataset adı yazılır:
--   <dataset>.raw_trips, <dataset>.clean_trips
--
-- Üç sistemde de aynı çalışsın diye yapılan tercihler:
--   * Derece -> radyan dönüşümü için 0.017453292519943295 (pi/180) sabiti
--     kullanıldı, çünkü BigQuery'de RADIANS() fonksiyonu yok.
--   * CTAS içinde WITH (CTE) yerine alt sorgu kullanıldı.
--   * Hız kuralı bölme yapılmadan yazıldı: km * 3600 <= 100 * saniye
--     (yani ortalama hız <= 100 km/s). Böylece sıfıra bölme hatası olmaz.
--
-- Ham kolon adları (Muhammed ile netleştirildi, prep/ klasöründeki ortak veri):
-- trip_id (1'den başlayan tam sayı), vendor_id, tpep_pickup_datetime,
-- tpep_dropoff_datetime, passenger_count, trip_distance, pickup_longitude,
-- pickup_latitude, ratecode_id, store_and_fwd_flag, dropoff_longitude,
-- dropoff_latitude, payment_type, fare_amount, extra, mta_tax, tip_amount,
-- tolls_amount, improvement_surcharge, total_amount,
-- split_set ('train' | 'test'), size_bucket (1 | 2 | 3).
--
-- Veri boyutu filtresi: S (1M) = size_bucket = 1, M (3M) = size_bucket <= 2,
-- L (~10M) = size_bucket <= 3 (tüm satırlar).
--
-- Bu sorgu yalnızca 13 kolon kullandığı için Kinetica'nın hafif CSV'sinde
-- de çalışır: trip_id, tpep_pickup_datetime, tpep_dropoff_datetime,
-- passenger_count, trip_distance, pickup_longitude, pickup_latitude,
-- ratecode_id, dropoff_longitude, dropoff_latitude, fare_amount,
-- split_set, size_bucket.
-- =====================================================================

-- Tablo daha önce oluşturulduysa sil (sorgu tekrar tekrar çalıştırılabilsin)
DROP TABLE IF EXISTS clean_trips;

-- Aşağıdaki sorgunun sonucundan yeni clean_trips tablosunu oluştur (CTAS)
CREATE TABLE clean_trips AS
SELECT
    trip_id,
    tpep_pickup_datetime   AS pickup_datetime,
    pickup_latitude        AS pickup_lat,
    pickup_longitude       AS pickup_lon,
    dropoff_latitude       AS dropoff_lat,
    dropoff_longitude      AS dropoff_lon,
    passenger_count,
    trip_distance          AS trip_distance_mi,   -- yalnızca hız istatistiği için, model girdisi DEĞİL
    fare_amount,                                   -- hedef değişken (tahmin edilecek ücret)
    trip_duration_sec,                             -- yalnızca temizleme için, hedef DEĞİL
    split_set,
    size_bucket
FROM (
    -- İç sorgu: her ham satıra süre ve kuş uçuşu mesafe ekler
    SELECT
        r.*,
        -- [SİSTEME GÖRE DEĞİŞİR] Yolculuk süresi (saniye)
        DATEDIFF('second', tpep_pickup_datetime, tpep_dropoff_datetime) AS trip_duration_sec,
        -- Haversine formülüyle kuş uçuşu mesafe (km). 6371 = Dünya'nın yarıçapı (km)
        2 * 6371 * ASIN(SQRT(
              POWER(SIN((dropoff_latitude  - pickup_latitude)  * 0.017453292519943295 / 2), 2)
            + COS(pickup_latitude  * 0.017453292519943295)
            * COS(dropoff_latitude * 0.017453292519943295)
            * POWER(SIN((dropoff_longitude - pickup_longitude) * 0.017453292519943295 / 2), 2)
        )) AS haversine_km
    FROM raw_trips r
) t
WHERE
    -- Konum: biniş ve iniş noktası New York sınırları içinde
        pickup_longitude  BETWEEN -74.27 AND -73.69
    AND pickup_latitude   BETWEEN  40.49 AND  40.92
    AND dropoff_longitude BETWEEN -74.27 AND -73.69
    AND dropoff_latitude  BETWEEN  40.49 AND  40.92
    -- Süre: 1 dakika ile 3 saat arası
    AND trip_duration_sec BETWEEN 60 AND 10800
    -- Zaman tutarlılığı: iniş binişten sonra, biniş Ocak 2016 içinde
    AND tpep_dropoff_datetime >  tpep_pickup_datetime
    AND tpep_pickup_datetime  >= '2016-01-01 00:00:00'
    AND tpep_pickup_datetime  <  '2016-02-01 00:00:00'
    -- Ücret: 2,5 $ ile 500 $ arası
    AND fare_amount BETWEEN 2.5 AND 500
    -- Taksimetre mesafesi: 0'dan büyük, 100 milden küçük
    AND trip_distance > 0 AND trip_distance < 100
    -- Yolcu sayısı: 1 ile 6 arası
    AND passenger_count BETWEEN 1 AND 6
    -- Tarife kodu: geçerli kodlar 1 ile 6 arası
    AND ratecode_id BETWEEN 1 AND 6
    -- Hız: kuş uçuşu mesafe 0'dan büyük ve ortalama hız <= 100 km/s
    AND haversine_km > 0
    AND haversine_km * 3600 <= 100 * trip_duration_sec;
