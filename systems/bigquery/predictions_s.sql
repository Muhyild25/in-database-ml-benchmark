CREATE OR REPLACE TABLE predictions AS
SELECT * FROM predictions_bigquery_lr_s
UNION ALL
SELECT * FROM predictions_bigquery_rf_s;
