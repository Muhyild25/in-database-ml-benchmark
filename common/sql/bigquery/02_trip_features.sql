-- =====================================================================
-- 02_trip_features.sql  —  BigQuery SQL: clean_trips -> zone_hour_speed, trip_features
-- BigQuery için hazır sürüm. Olduğu gibi çalıştırılabilir.
--
-- Mantık common/sql/02_trip_features.sql referans dosyasıyla BİREBİR AYNIDIR, yalnızca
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


-- ---------------------------------------------------------------------
-- 1) zone_hour_speed: bölge × saat × hafta sonu ortalama hızı
--    YALNIZCA eğitim verisinden hesaplanır (FR-09, VT-13).
--    Ortalama hız = toplam mesafe / toplam süre (km/s).
--    Mesafe olarak taksimetre mesafesi kullanılır, bu kolon modele
--    doğrudan girmez, yalnızca bu istatistikte kullanılır.
-- ---------------------------------------------------------------------
DROP TABLE IF EXISTS zone_hour_speed;

CREATE TABLE zone_hour_speed AS
SELECT
    cluster_id,
    pickup_hour,
    is_weekend,
    SUM(trip_distance_mi * 1.609344) * 3600 / SUM(trip_duration_sec) AS avg_speed_kmh,
    COUNT(*) AS trip_count
FROM (
    SELECT
        z.pickup_cluster AS cluster_id,
        -- [BigQuery'ye özel satır] Biniş saati
        EXTRACT(HOUR FROM c.pickup_datetime) AS pickup_hour,
        -- [BigQuery'ye özel satır] Haftanın günü: 1 = Pazar, 7 = Cumartesi -> hafta sonu
        CASE WHEN EXTRACT(DAYOFWEEK FROM c.pickup_datetime) IN (1, 7) THEN 1 ELSE 0 END AS is_weekend,
        c.trip_distance_mi,
        c.trip_duration_sec
    FROM clean_trips c
    JOIN trip_zones z ON z.trip_id = c.trip_id
    WHERE c.split_set = 'train'
) t
GROUP BY cluster_id, pickup_hour, is_weekend;


-- ---------------------------------------------------------------------
-- 2) trip_features: modelin girdisi
--    Yolculuk sonrası oluşan bilgiler (taksimetre mesafesi, iniş zamanı,
--    süre, bahşiş, toplam tutar vb.) bu tabloya ALINMAZ (NFR-06, VT-12).
-- ---------------------------------------------------------------------
DROP TABLE IF EXISTS trip_features;

CREATE TABLE trip_features AS
SELECT
    b.trip_id,

    -- Konumlar
    b.pickup_lat,
    b.pickup_lon,
    b.dropoff_lat,
    b.dropoff_lon,

    -- Kuş uçuşu mesafe (km), haversine formülü
    2 * 6371 * ASIN(SQRT(
          POWER(SIN((b.dropoff_lat - b.pickup_lat) * 0.017453292519943295 / 2), 2)
        + COS(b.pickup_lat  * 0.017453292519943295)
        * COS(b.dropoff_lat * 0.017453292519943295)
        * POWER(SIN((b.dropoff_lon - b.pickup_lon) * 0.017453292519943295 / 2), 2)
    )) AS haversine_km,

    -- Manhattan mesafesi (km): enlem farkı + boylam farkı, km cinsinden
    -- (New York'un ızgara sokak düzenine yaklaşım)
    ABS(b.dropoff_lat - b.pickup_lat) * 111.195
      + ABS(b.dropoff_lon - b.pickup_lon) * 84.24 AS manhattan_km,

    -- Yolculuk yönü (0–360°): 0 = kuzey, 90 = doğu, 180 = güney, 270 = batı
    CASE WHEN b.bearing_raw < 0 THEN b.bearing_raw + 360
         ELSE b.bearing_raw END AS bearing_deg,

    -- Zaman özellikleri
    b.pickup_hour,
    b.pickup_dow,
    b.is_weekend,
    CASE WHEN b.is_weekend = 0
          AND (b.pickup_hour BETWEEN 7 AND 9 OR b.pickup_hour BETWEEN 16 AND 19)
         THEN 1 ELSE 0 END AS is_rush_hour,

    -- Havalimanı bayrakları: biniş VEYA iniş noktası havalimanı kutusunda mı?
    CASE WHEN (b.pickup_lat  BETWEEN 40.620 AND 40.670 AND b.pickup_lon  BETWEEN -73.830 AND -73.750)
           OR (b.dropoff_lat BETWEEN 40.620 AND 40.670 AND b.dropoff_lon BETWEEN -73.830 AND -73.750)
         THEN 1 ELSE 0 END AS is_jfk,
    CASE WHEN (b.pickup_lat  BETWEEN 40.765 AND 40.785 AND b.pickup_lon  BETWEEN -73.890 AND -73.855)
           OR (b.dropoff_lat BETWEEN 40.765 AND 40.785 AND b.dropoff_lon BETWEEN -73.890 AND -73.855)
         THEN 1 ELSE 0 END AS is_lga,
    CASE WHEN (b.pickup_lat  BETWEEN 40.670 AND 40.710 AND b.pickup_lon  BETWEEN -74.195 AND -74.155)
           OR (b.dropoff_lat BETWEEN 40.670 AND 40.710 AND b.dropoff_lon BETWEEN -74.195 AND -74.155)
         THEN 1 ELSE 0 END AS is_ewr,

    b.passenger_count,

    -- Bölge özellikleri (K-means kümeleri)
    z.pickup_cluster,
    z.dropoff_cluster,

    -- Bölge × saat ortalama hızı. Eğitim verisinde hiç görülmemiş bir
    -- (bölge, saat, hafta sonu) birleşimi için eğitim verisinin genel
    -- ortalama hızı kullanılır (boş değer kalmasın diye).
    COALESCE(s.avg_speed_kmh, g.avg_speed_kmh) AS zone_hour_avg_speed_kmh,

    -- Hedef ve ayrım etiketleri
    b.fare_amount,
    b.split_set,
    b.size_bucket
FROM (
    -- İç sorgu: saat, gün, hafta sonu ve ham yön açısı hesaplanır
    SELECT
        c.trip_id,
        c.pickup_lat,
        c.pickup_lon,
        c.dropoff_lat,
        c.dropoff_lon,
        c.passenger_count,
        c.fare_amount,
        c.split_set,
        c.size_bucket,
        -- [BigQuery'ye özel satır] Biniş saati
        EXTRACT(HOUR FROM c.pickup_datetime) AS pickup_hour,
        -- [BigQuery'ye özel satır] Haftanın günü (0 = Pazar ... 6 = Cumartesi)
        EXTRACT(DAYOFWEEK FROM c.pickup_datetime) - 1 AS pickup_dow,
        -- [BigQuery'ye özel satır] Hafta sonu (1 = Pazar, 7 = Cumartesi)
        CASE WHEN EXTRACT(DAYOFWEEK FROM c.pickup_datetime) IN (1, 7) THEN 1 ELSE 0 END AS is_weekend,
        -- Ham yön açısı (-180 ile 180 derece arası), dışarıda 0–360'a çevrilir
        ATAN2(
            SIN((c.dropoff_lon - c.pickup_lon) * 0.017453292519943295)
              * COS(c.dropoff_lat * 0.017453292519943295),
            COS(c.pickup_lat  * 0.017453292519943295) * SIN(c.dropoff_lat * 0.017453292519943295)
              - SIN(c.pickup_lat * 0.017453292519943295) * COS(c.dropoff_lat * 0.017453292519943295)
              * COS((c.dropoff_lon - c.pickup_lon) * 0.017453292519943295)
        ) * 57.29577951308232 AS bearing_raw
    FROM clean_trips c
) b
JOIN trip_zones z
    ON z.trip_id = b.trip_id
LEFT JOIN zone_hour_speed s
    ON  s.cluster_id  = z.pickup_cluster
    AND s.pickup_hour = b.pickup_hour
    AND s.is_weekend  = b.is_weekend
CROSS JOIN (
    -- Eğitim verisinin genel ortalama hızı (yedek değer)
    SELECT SUM(trip_distance_mi * 1.609344) * 3600 / SUM(trip_duration_sec) AS avg_speed_kmh
    FROM clean_trips
    WHERE split_set = 'train'
) g;
