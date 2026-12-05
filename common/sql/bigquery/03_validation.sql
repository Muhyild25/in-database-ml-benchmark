-- =====================================================================
-- 03_validation.sql  —  BigQuery SQL: temizleme ve özellik tablolarının kontrolü
-- BigQuery için hazır sürüm. Olduğu gibi çalıştırılabilir.
--
-- Mantık common/sql/03_validation.sql referans dosyasıyla BİREBİR AYNIDIR, yalnızca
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

-- 1) trip_id tekrarı: clean_trips içinde aynı trip_id birden fazla kez var mı?
SELECT '1a_clean_trips_tekrar_trip_id' AS kontrol, COUNT(*) AS deger, '0' AS beklenen
FROM (SELECT trip_id FROM clean_trips GROUP BY trip_id HAVING COUNT(*) > 1) d

UNION ALL

-- 1) trip_id tekrarı: trip_features içinde aynı trip_id birden fazla kez var mı?
SELECT '1b_trip_features_tekrar_trip_id', COUNT(*), '0'
FROM (SELECT trip_id FROM trip_features GROUP BY trip_id HAVING COUNT(*) > 1) d

UNION ALL

-- 2) Kurala uymayan satır: clean_trips içinde 8.6 kurallarını bozan satır kaldı mı?
--    (Kurallar 01_clean_trips.sql ile aynıdır, tarife kodu ayrıca 2c'de kontrol edilir.)
SELECT '2a_clean_trips_kural_disi_satir', COUNT(*), '0'
FROM clean_trips
WHERE NOT (
        pickup_lon  BETWEEN -74.27 AND -73.69
    AND pickup_lat  BETWEEN  40.49 AND  40.92
    AND dropoff_lon BETWEEN -74.27 AND -73.69
    AND dropoff_lat BETWEEN  40.49 AND  40.92
    AND trip_duration_sec BETWEEN 60 AND 10800
    AND pickup_datetime >= '2016-01-01 00:00:00'
    AND pickup_datetime <  '2016-02-01 00:00:00'
    AND fare_amount BETWEEN 2.5 AND 500
    AND trip_distance_mi > 0 AND trip_distance_mi < 100
    AND passenger_count BETWEEN 1 AND 6
)

UNION ALL

-- 2) Boş değer: clean_trips içinde zorunlu kolonlardan biri boş mu?
SELECT '2b_clean_trips_bos_deger', COUNT(*), '0'
FROM clean_trips
WHERE trip_id IS NULL OR pickup_datetime IS NULL
   OR pickup_lat IS NULL OR pickup_lon IS NULL
   OR dropoff_lat IS NULL OR dropoff_lon IS NULL
   OR passenger_count IS NULL OR fare_amount IS NULL
   OR trip_duration_sec IS NULL OR split_set IS NULL OR size_bucket IS NULL

UNION ALL

-- 2) Tarife kodu: clean_trips'e giren bir yolculuğun ham tarife kodu 1–6 dışında mı?
SELECT '2c_clean_trips_gecersiz_tarife_kodu', COUNT(*), '0'
FROM clean_trips c
JOIN raw_trips r ON r.trip_id = c.trip_id
WHERE NOT (r.ratecode_id BETWEEN 1 AND 6)

UNION ALL

-- 2) Hız: kuş uçuşu mesafe 0 veya ortalama hız 100 km/s'nin üstünde mi?
SELECT '2d_trip_features_hiz_kurali', COUNT(*), '0'
FROM trip_features f
JOIN clean_trips c ON c.trip_id = f.trip_id
WHERE NOT (f.haversine_km > 0 AND f.haversine_km * 3600 <= 100 * c.trip_duration_sec)

UNION ALL

-- 3) Satır sayıları: üç sistemde de aynı çıkmalı (karşılaştırma için)
SELECT '3a_raw_trips_satir_sayisi', COUNT(*), 'bilgi' FROM raw_trips

UNION ALL

SELECT '3b_clean_trips_satir_sayisi', COUNT(*), 'bilgi' FROM clean_trips

UNION ALL

SELECT '3c_clean_trips_train_sayisi', COUNT(*), 'bilgi' FROM clean_trips WHERE split_set = 'train'

UNION ALL

SELECT '3d_clean_trips_test_sayisi', COUNT(*), 'bilgi' FROM clean_trips WHERE split_set = 'test'

UNION ALL

-- 4) clean_trips ile trip_features satır sayısı eşit mi? (fark 0 olmalı)
SELECT '4a_clean_eksi_features_satir_farki',
       (SELECT COUNT(*) FROM clean_trips) - (SELECT COUNT(*) FROM trip_features),
       '0'

UNION ALL

-- 4) Yetim kayıt: trip_features'ta olup clean_trips'te olmayan trip_id var mı? (FK)
SELECT '4b_trip_features_yetim_kayit', COUNT(*), '0'
FROM trip_features f
LEFT JOIN clean_trips c ON c.trip_id = f.trip_id
WHERE c.trip_id IS NULL

UNION ALL

-- 4) Eksik kayıt: clean_trips'te olup trip_features'ta olmayan trip_id var mı?
--    (Genelde trip_zones'ta eksik kayıt olduğunu gösterir.)
SELECT '4c_trip_features_eksik_kayit', COUNT(*), '0'
FROM clean_trips c
LEFT JOIN trip_features f ON f.trip_id = c.trip_id
WHERE f.trip_id IS NULL

UNION ALL

-- 4) Boş özellik: trip_features'ta küme veya bölge hızı boş kalan satır var mı?
SELECT '4d_trip_features_bos_ozellik', COUNT(*), '0'
FROM trip_features
WHERE pickup_cluster IS NULL OR dropoff_cluster IS NULL
   OR zone_hour_avg_speed_kmh IS NULL

-- Sonuçları kontrol adına göre sırala
ORDER BY kontrol;
