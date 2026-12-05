-- =====================================================================
-- 04_metrics.sql  —  BigQuery SQL: test kümesinde RMSE, MAE ve R²
-- BigQuery için hazır sürüm. Olduğu gibi çalıştırılabilir.
--
-- Mantık common/sql/04_metrics.sql referans dosyasıyla BİREBİR AYNIDIR, yalnızca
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

SELECT
    p.model_id,
    COUNT(*)                                          AS n,
    SQRT(AVG(POWER(p.predicted_value - p.actual_value, 2))) AS rmse,
    AVG(ABS(p.predicted_value - p.actual_value))      AS mae,
    1 - SUM(POWER(p.predicted_value - p.actual_value, 2))
      / SUM(POWER(p.actual_value - m.mean_actual, 2)) AS r2
FROM (
    -- Gerçek modellerin tahminleri
    SELECT trip_id, model_id, predicted_value, actual_value
    FROM predictions

    UNION ALL

    -- Temel model: her test yolculuğu için eğitim kümesinin ortalama ücreti
    SELECT f.trip_id,
           'baseline_mean' AS model_id,
           tr.mean_fare     AS predicted_value,
           f.fare_amount    AS actual_value
    FROM trip_features f
    CROSS JOIN (
        SELECT AVG(fare_amount) AS mean_fare
        FROM trip_features
        WHERE split_set = 'train'
    ) tr
    WHERE f.split_set = 'test'
) p
JOIN (
    -- Her modelin kendi tahmin ettiği satırlardaki ortalama gerçek ücret (R² için)
    SELECT model_id, AVG(actual_value) AS mean_actual
    FROM (
        SELECT model_id, actual_value FROM predictions
        UNION ALL
        SELECT 'baseline_mean', fare_amount FROM trip_features WHERE split_set = 'test'
    ) a
    GROUP BY model_id
) m ON m.model_id = p.model_id
GROUP BY p.model_id
ORDER BY rmse;
