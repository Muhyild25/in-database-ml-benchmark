CREATE OR REPLACE MODEL bigquery_km_s
OPTIONS (
    model_type = 'KMEANS',
    num_clusters = 8,
    max_iterations = 20,
    standardize_features = TRUE,
    kmeans_init_method = 'KMEANS++'
) AS
SELECT pickup_lat AS lat, pickup_lon AS lon FROM clean_trips WHERE split_set = 'train'
UNION ALL
SELECT dropoff_lat AS lat, dropoff_lon AS lon FROM clean_trips WHERE split_set = 'train';

CREATE OR REPLACE TABLE trip_zones AS
SELECT
    p.trip_id,
    p.CENTROID_ID - 1 AS pickup_cluster,
    d.CENTROID_ID - 1 AS dropoff_cluster
FROM ML.PREDICT(MODEL bigquery_km_s,
       (SELECT trip_id, pickup_lat AS lat, pickup_lon AS lon FROM clean_trips)) p
JOIN ML.PREDICT(MODEL bigquery_km_s,
       (SELECT trip_id, dropoff_lat AS lat, dropoff_lon AS lon FROM clean_trips)) d
  USING (trip_id);

SELECT
    COUNT(*) AS trip_zones_satir,
    COUNT(DISTINCT pickup_cluster) AS kullanilan_pickup_kume,
    COUNT(DISTINCT dropoff_cluster) AS kullanilan_dropoff_kume,
    MIN(pickup_cluster) AS min_id,
    MAX(pickup_cluster) AS max_id
FROM trip_zones;

SELECT davies_bouldin_index, mean_squared_distance
FROM ML.EVALUATE(MODEL bigquery_km_s);
