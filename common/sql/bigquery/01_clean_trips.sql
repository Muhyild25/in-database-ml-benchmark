-- =====================================================================
-- 01_clean_trips.sql  —  BigQuery SQL: raw_trips -> clean_trips
-- BigQuery için hazır sürüm. Olduğu gibi çalıştırılabilir.
--
-- Mantık common/sql/01_clean_trips.sql referans dosyasıyla BİREBİR AYNIDIR, yalnızca
-- [BigQuery'ye özel satır] ile işaretli satırlar farklıdır.
-- Kurallar, sabitler ve açıklamalar için referans dosyaya bakın.
-- Kural değişirse referans dosya ve üç sistem sürümü BİRLİKTE güncellenmelidir.
--
-- Not: Tablo adları dataset öneki olmadan yazıldı. Python'dan çalıştırırken
-- QueryJobConfig(default_dataset="<proje>.<dataset>") ayarlayın. BigQuery
-- konsolunda çalıştırıyorsanız tablo adlarının önüne <dataset>. ekleyin.
-- Fiziksel tasarım (PARTITION BY / CLUSTER BY, VT-21) bu dosyada yoktur.
-- Önemli: tpep_pickup_datetime ve tpep_dropoff_datetime DATETIME tipinde
-- olmalıdır (VT-09). TIMESTAMP olarak yüklenirse DATETIME_DIFF hata verir.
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
        -- [BigQuery'ye özel satır] Yolculuk süresi (saniye)
        DATETIME_DIFF(tpep_dropoff_datetime, tpep_pickup_datetime, SECOND) AS trip_duration_sec,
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
