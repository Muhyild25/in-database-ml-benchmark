-- BigQuery saklı prosedürleri: iş kuralı ve hata yönetimi veritabanının içinde.
-- Hata olursa prosedür çökmez, durum = 'HATA' ve açıklamayı OUT parametreleriyle döndürür.
-- Yalnızca okuma yapar (Sandbox'ta DML yok). Deneme: run_procedures.py

-- 1) clean_trips beklenen satır sayısında mı, geçersiz ücret var mı?
CREATE OR REPLACE PROCEDURE nyc_taxi.sp_temiz_veri_kontrol(
  IN p_beklenen INT64, OUT p_durum STRING, OUT p_mesaj STRING)
BEGIN
  DECLARE v_satir, v_gecersiz INT64;
  BEGIN
    SET (v_satir, v_gecersiz) = (
      SELECT AS STRUCT COUNT(*), COUNTIF(fare_amount IS NULL OR fare_amount <= 0)
      FROM nyc_taxi.clean_trips);

    IF v_satir != p_beklenen THEN
      RAISE USING MESSAGE = FORMAT('Satir sayisi %d, beklenen %d', v_satir, p_beklenen);
    END IF;
    IF v_gecersiz > 0 THEN
      RAISE USING MESSAGE = FORMAT('%d satirda gecersiz ucret var', v_gecersiz);
    END IF;

    SET p_durum = 'TAMAM';
    SET p_mesaj = FORMAT('%d satir, gecersiz ucret yok', v_satir);
  EXCEPTION WHEN ERROR THEN
    SET p_durum = 'HATA';
    SET p_mesaj = @@error.message;
  END;
END;

-- 2) Kayıtlı bir yolculuğun ücretini, adı verilen modelle tahmin eder.
CREATE OR REPLACE PROCEDURE nyc_taxi.sp_ucret_tahmin(
  IN p_model STRING, IN p_trip_id INT64,
  OUT p_tahmin FLOAT64, OUT p_durum STRING, OUT p_mesaj STRING)
BEGIN
  DECLARE v_tahmin FLOAT64;
  BEGIN
    -- Model adı sorguya metin olarak eklendiği için yalnızca bu biçime izin verilir (SQL injection önlemi).
    IF p_model IS NULL OR NOT REGEXP_CONTAINS(p_model, r'^bigquery_[a-z]+_[a-z]$') THEN
      RAISE USING MESSAGE = 'Gecersiz model adi';
    END IF;

    EXECUTE IMMEDIATE FORMAT("""
      SELECT predicted_fare_amount
      FROM ML.PREDICT(MODEL nyc_taxi.%s,
             (SELECT * FROM nyc_taxi.trip_features WHERE trip_id = @yolculuk))""", p_model)
    INTO v_tahmin USING p_trip_id AS yolculuk;

    IF v_tahmin IS NULL THEN
      RAISE USING MESSAGE = FORMAT('%d numarali yolculuk bulunamadi', p_trip_id);
    END IF;

    SET p_tahmin = ROUND(v_tahmin, 2);
    SET p_durum = 'TAMAM';
    SET p_mesaj = '';
  EXCEPTION WHEN ERROR THEN
    SET p_tahmin = NULL;
    SET p_durum = 'HATA';
    SET p_mesaj = @@error.message;
  END;
END;
