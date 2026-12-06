CREATE OR REPLACE MODEL bq_rf_quota_test
OPTIONS (
    model_type = 'RANDOM_FOREST_REGRESSOR',
    input_label_cols = ['fare_amount'],
    num_parallel_tree = 10,
    max_tree_depth = 6,
    data_split_method = 'NO_SPLIT'
) AS
SELECT * EXCEPT (trip_id, split_set, size_bucket)
FROM trip_features
WHERE split_set = 'train'
  AND MOD(ABS(FARM_FINGERPRINT(CAST(trip_id AS STRING))), 8) = 0;

SELECT COUNT(*) AS egitim_satiri
FROM trip_features
WHERE split_set = 'train'
  AND MOD(ABS(FARM_FINGERPRINT(CAST(trip_id AS STRING))), 8) = 0;
