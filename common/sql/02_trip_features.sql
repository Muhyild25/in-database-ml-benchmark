-- =====================================================================
-- 02_trip_features.sql  —  Referans SQL: clean_trips -> zone_hour_speed, trip_features
-- Sorumlu: Hacı Ali  ·  Gereksinimler: Bölüm 8.3 (trip_features), FR-05, FR-09,
--                       NFR-06 / VT-12 / VT-13 (veri sızıntısını önleme)
--
-- Aşağıdaki mantık üç sistemde de BİREBİR AYNI kalmalıdır (NFR-01, NFR-08).
-- Her sistem SQL'i biraz farklı yazar (ör. iki zaman arasındaki farkı bulan
-- fonksiyonun adı Vertica, Kinetica ve BigQuery'de farklıdır). Bu yüzden
-- [SİSTEME GÖRE DEĞİŞİR] ile işaretli satırları kendi sisteminizdeki
-- karşılığıyla değiştirin, diğer satırlara dokunmayın.
-- Bu dosya Vertica söz dizimiyle yazılmıştır.
--
-- ÇALIŞMA SIRASI
--   1) 01_clean_trips.sql            -> clean_trips
--   2) Sisteme özel K-means adımı    -> trip_zones   (aşağıya bakın)
--   3) Bu dosya                      -> zone_hour_speed, trip_features
--
-- ÖN KOŞUL: trip_zones tablosu (her sistem kendi K-means adımıyla üretir)
--   Kolonlar: trip_id, pickup_cluster, dropoff_cluster
--   * K-means YALNIZCA eğitim kümesinin (split_set = 'train') biniş ve iniş
--     koordinatlarıyla eğitilir (VT-13). Koordinatlar standartlaştırılır,
--     k = 8, maksimum iterasyon = 20, seed = 42 (Bölüm 7.3). k = 8, dirsek
--     analizi sonucunda ekip kararıyla seçildi (notebooks/elbow_k_secimi.ipynb).
--   * Eğitilen model, TÜM yolculuklara (train + test) uygulanır: biniş
--     noktası -> pickup_cluster, iniş noktası -> dropoff_cluster.
--   * Vertica: KMEANS + APPLY_KMEANS · Kinetica: Python UDF (scikit-learn
--     KMeans) · BigQuery: CREATE MODEL (KMEANS) + ML.PREDICT
--
-- VERİ BOYUTU: Her deneyde raw_trips yalnızca o boyutun satırlarını içerir
--   (S: size_bucket = 1, M: size_bucket <= 2, L: tümü). Bu yüzden bu dosyada
--   ayrıca size_bucket filtresi yoktur.
--
-- [SİSTEME GÖRE DEĞİŞİR] Biniş saati (0–23):
--   Vertica  : EXTRACT(HOUR FROM pickup_datetime)
--   Kinetica : HOUR(pickup_datetime)
--   BigQuery : EXTRACT(HOUR FROM pickup_datetime)
--
-- [SİSTEME GÖRE DEĞİŞİR] Haftanın günü (1 = Pazar ... 7 = Cumartesi):
--   Vertica  : DAYOFWEEK(pickup_datetime)
--   Kinetica : DAYOFWEEK(pickup_datetime)
--   BigQuery : EXTRACT(DAYOFWEEK FROM pickup_datetime)
--   Üç sistemde de 1 = Pazar. pickup_dow bundan 1 çıkarılarak 0–6 yapılır
--   (0 = Pazar, 6 = Cumartesi).
--
-- [SİSTEME GÖRE DEĞİŞİR] Tablo adları: BigQuery'de <dataset>.tablo_adi yazılır.
--
-- Kinetica'daki HOUR() ve DAYOFWEEK() Kinetica kurulumunda bir kez
-- denenip doğrulanmalıdır.
--
-- SABİTLER
--   0.017453292519943295 = pi/180 (derece -> radyan)
--   57.29577951308232    = 180/pi (radyan -> derece)
--   6371                 = Dünya'nın yarıçapı (km)
--   111.195              = 1 derece enlem ≈ 111,195 km
--   84.24                = 1 derece boylam ≈ 111,195 × cos(40,75°) km
--                          (40,75° New York'un enlemi)
--   1.609344             = 1 mil = 1,609344 km
--
-- HAVALİMANI KUTULARI (biniş VEYA iniş noktası kutunun içindeyse 1)
--   JFK : enlem 40.620 – 40.670 · boylam -73.830 – -73.750
--   LGA : enlem 40.765 – 40.785 · boylam -73.890 – -73.855
--   EWR : enlem 40.670 – 40.710 · boylam -74.195 – -74.155
--
-- YOĞUN SAAT: hafta içi 07:00–09:59 veya 16:00–19:59
--   (rapordaki "07–10 ve 16–20" aralıkları, bitiş saatleri hariç)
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
        -- [SİSTEME GÖRE DEĞİŞİR] Biniş saati
        EXTRACT(HOUR FROM c.pickup_datetime) AS pickup_hour,
        -- [SİSTEME GÖRE DEĞİŞİR] Haftanın günü: 1 = Pazar, 7 = Cumartesi -> hafta sonu
        CASE WHEN DAYOFWEEK(c.pickup_datetime) IN (1, 7) THEN 1 ELSE 0 END AS is_weekend,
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
        -- [SİSTEME GÖRE DEĞİŞİR] Biniş saati
        EXTRACT(HOUR FROM c.pickup_datetime) AS pickup_hour,
        -- [SİSTEME GÖRE DEĞİŞİR] Haftanın günü (0 = Pazar ... 6 = Cumartesi)
        DAYOFWEEK(c.pickup_datetime) - 1 AS pickup_dow,
        -- [SİSTEME GÖRE DEĞİŞİR] Hafta sonu (1 = Pazar, 7 = Cumartesi)
        CASE WHEN DAYOFWEEK(c.pickup_datetime) IN (1, 7) THEN 1 ELSE 0 END AS is_weekend,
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
