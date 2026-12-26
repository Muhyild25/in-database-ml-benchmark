-- İki prosedürü hem doğru hem bilerek yanlış girdilerle çağırır (10M tabloları yüklüyken).
DECLARE v_yolculuk INT64 DEFAULT (
  SELECT MIN(trip_id) FROM nyc_taxi.trip_features WHERE split_set = 'test');
DECLARE d1, d2, d3, d4, d5, d6 STRING;
DECLARE m1, m2, m3, m4, m5, m6 STRING;
DECLARE t3, t4, t5, t6 FLOAT64;

CALL nyc_taxi.sp_temiz_veri_kontrol(10587159, d1, m1);
CALL nyc_taxi.sp_temiz_veri_kontrol(1, d2, m2);
CALL nyc_taxi.sp_ucret_tahmin('bigquery_lr_l', v_yolculuk, t3, d3, m3);
CALL nyc_taxi.sp_ucret_tahmin('bigquery_yok_l', v_yolculuk, t4, d4, m4);
CALL nyc_taxi.sp_ucret_tahmin('bigquery_lr_l', -1, t5, d5, m5);
CALL nyc_taxi.sp_ucret_tahmin('x; DROP TABLE clean_trips', v_yolculuk, t6, d6, m6);

SELECT * FROM UNNEST(ARRAY<STRUCT<sira INT64, deneme STRING, durum STRING, tahmin FLOAT64, mesaj STRING>>[
  (1, 'dogru satir sayisi', d1, NULL, m1),
  (2, 'yanlis satir sayisi', d2, NULL, m2),
  (3, 'dogru tahmin', d3, t3, m3),
  (4, 'olmayan model', d4, t4, m4),
  (5, 'olmayan yolculuk', d5, t5, m5),
  (6, 'SQL injection denemesi', d6, t6, m6)
]) ORDER BY sira;
