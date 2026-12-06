CREATE OR REPLACE MODEL bigquery_rf_s
OPTIONS (
    model_type = 'RANDOM_FOREST_REGRESSOR',
    input_label_cols = ['fare_amount'],
    num_parallel_tree = 10,
    max_tree_depth = 6,
    subsample = 0.8,
    data_split_method = 'NO_SPLIT'
) AS
SELECT * EXCEPT (trip_id, split_set, size_bucket)
FROM trip_features
WHERE split_set = 'train';

CREATE OR REPLACE TABLE predictions_bigquery_rf_s AS
SELECT
    trip_id,
    'bigquery_rf_s' AS model_id,
    predicted_fare_amount AS predicted_value,
    fare_amount AS actual_value
FROM ML.PREDICT(MODEL bigquery_rf_s,
       (SELECT * FROM trip_features WHERE split_set = 'test'));

SELECT
    COUNT(*) AS tahmin_sayisi,
    SQRT(AVG(POW(predicted_value - actual_value, 2))) AS rmse_on_kontrol,
    AVG(ABS(predicted_value - actual_value)) AS mae_on_kontrol
FROM predictions_bigquery_rf_s;
