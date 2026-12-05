-- =====================================================================
-- 04_metrics.sql  —  Referans SQL: test kümesinde RMSE, MAE ve R²
-- Sorumlu: Hacı Ali  ·  Gereksinimler: FR-13, NFR-07, Bölüm 7.2
--
-- Girdi: predictions tablosu (Bölüm 8.3)
--   trip_id, model_id, predicted_value, actual_value
--   Her sistem kendi tahmin adımında bu tabloyu doldurur (yalnızca test kümesi).
--
-- Çıktı: her model için bir satır
--   model_id, n (tahmin sayısı), rmse, mae, r2
--
-- Temel model (NFR-07): Her test yolculuğu için eğitim kümesinin ortalama
-- ücretini tahmin eden basit model ('baseline_mean'). Gerçek modellerin
-- RMSE'si bundan DÜŞÜK olmalıdır, değilse bir hata vardır.
--
-- Formüller (üç sistemde aynı):
--   hata  = tahmin - gerçek
--   RMSE  = karekök( ortalama(hata²) )
--   MAE   = ortalama( |hata| )
--   R²    = 1 - toplam(hata²) / toplam( (gerçek - ortalama_gerçek)² )
--
-- Not: Vertica'nın MSE/RSQUARED ve BigQuery'nin ML.EVALUATE fonksiyonları
-- da bu değerleri verir, ama karşılaştırmada üç sistemde aynı formül
-- kullanılsın diye bu SQL esas alınır (FR-13).
--
-- [SİSTEME GÖRE DEĞİŞİR] Tablo adları: BigQuery'de <dataset>.tablo_adi yazılır.
-- Bu dosyada başka lehçe farkı yoktur.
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
