"""Sandbox feasibility test: clean -> features -> LR and RF in BigQuery ML on the 100k sample.

Cleaning and feature rules here are temporary; the shared SQL rules will replace them.
"""
from google.cloud import bigquery

PROJECT = "vtys-bq-benchmark"
DS = f"{PROJECT}.nyc_taxi"
client = bigquery.Client(project=PROJECT)


def run(label, sql):
    job = client.query(sql)
    try:
        rows = list(job.result())
    except Exception as e:  # report and continue, so one failing model does not stop the test
        print(f"[{label}] FAILED: {e}")
        return None
    secs = (job.ended - job.started).total_seconds()
    print(f"[{label}] {secs:.1f}s | processed {job.total_bytes_processed or 0:,} B"
          f" | billed {job.total_bytes_billed or 0:,} B | slot {job.slot_millis or 0:,} ms")
    return rows


run("clean", f"""
CREATE OR REPLACE TABLE `{DS}.clean_trips_sample` AS
SELECT trip_id, split_set, tpep_pickup_datetime, passenger_count,
       pickup_longitude, pickup_latitude, dropoff_longitude, dropoff_latitude, fare_amount
FROM `{DS}.raw_trips_sample`
WHERE fare_amount BETWEEN 2.5 AND 200
  AND trip_distance > 0
  AND passenger_count BETWEEN 1 AND 6
  AND RatecodeID BETWEEN 1 AND 6
  AND pickup_longitude  BETWEEN -74.3 AND -73.7 AND pickup_latitude  BETWEEN 40.5 AND 41.0
  AND dropoff_longitude BETWEEN -74.3 AND -73.7 AND dropoff_latitude BETWEEN 40.5 AND 41.0
  AND TIMESTAMP_DIFF(tpep_dropoff_datetime, tpep_pickup_datetime, SECOND) BETWEEN 60 AND 10800
""")

run("features", f"""
CREATE OR REPLACE TABLE `{DS}.trip_features_sample` AS
SELECT trip_id, split_set, fare_amount,
       ST_DISTANCE(ST_GEOGPOINT(pickup_longitude, pickup_latitude),
                   ST_GEOGPOINT(dropoff_longitude, dropoff_latitude)) / 1000 AS haversine_km,
       EXTRACT(HOUR FROM tpep_pickup_datetime) AS pickup_hour,
       EXTRACT(DAYOFWEEK FROM tpep_pickup_datetime) AS pickup_dow,
       passenger_count,
       pickup_longitude, pickup_latitude, dropoff_longitude, dropoff_latitude
FROM `{DS}.clean_trips_sample`
""")

n = run("count", f"SELECT split_set, COUNT(*) AS n FROM `{DS}.trip_features_sample` GROUP BY split_set")
if n:
    print("  rows after cleaning:", {r.split_set: r.n for r in n})

FEATURES = """fare_amount, haversine_km, pickup_hour, pickup_dow, passenger_count,
              pickup_longitude, pickup_latitude, dropoff_longitude, dropoff_latitude"""

MODELS = {
    "lr_sample": "model_type='LINEAR_REG', input_label_cols=['fare_amount']",
    "rf_sample": "model_type='RANDOM_FOREST_REGRESSOR', input_label_cols=['fare_amount'], "
                 "num_parallel_tree=50, max_tree_depth=10",
}

for name, opts in MODELS.items():
    trained = run(f"train {name}", f"""
    CREATE OR REPLACE MODEL `{DS}.{name}` OPTIONS({opts}) AS
    SELECT {FEATURES} FROM `{DS}.trip_features_sample` WHERE split_set = 'train'
    """)
    if trained is None:
        continue
    ev = run(f"evaluate {name}", f"""
    SELECT mean_absolute_error AS mae, SQRT(mean_squared_error) AS rmse, r2_score AS r2
    FROM ML.EVALUATE(MODEL `{DS}.{name}`,
         (SELECT {FEATURES} FROM `{DS}.trip_features_sample` WHERE split_set = 'test'))
    """)
    if ev:
        r = ev[0]
        print(f"  {name}: RMSE {r.rmse:.2f} | MAE {r.mae:.2f} | R2 {r.r2:.3f}")
