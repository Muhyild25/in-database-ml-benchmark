"""Sandbox feasibility test: K-means zones (k=20) on pickup and drop-off points of the 100k sample."""
from google.cloud import bigquery

PROJECT = "vtys-bq-benchmark"
DS = f"{PROJECT}.nyc_taxi"
client = bigquery.Client(project=PROJECT)


def run(label, sql):
    job = client.query(sql)
    try:
        rows = list(job.result())
    except Exception as e:
        print(f"[{label}] FAILED: {e}")
        return None
    secs = (job.ended - job.started).total_seconds()
    print(f"[{label}] {secs:.1f}s | processed {job.total_bytes_processed or 0:,} B"
          f" | billed {job.total_bytes_billed or 0:,} B | slot {job.slot_millis or 0:,} ms")
    return rows


POINTS = f"""
SELECT pickup_longitude AS lon, pickup_latitude AS lat
FROM `{DS}.trip_features_sample` WHERE split_set = 'train'
UNION ALL
SELECT dropoff_longitude AS lon, dropoff_latitude AS lat
FROM `{DS}.trip_features_sample` WHERE split_set = 'train'
"""

trained = run("train kmeans_sample", f"""
CREATE OR REPLACE MODEL `{DS}.kmeans_sample`
OPTIONS(model_type='KMEANS', num_clusters=20, kmeans_init_method='KMEANS++') AS
{POINTS}
""")

if trained is not None:
    ev = run("evaluate kmeans_sample",
             f"SELECT davies_bouldin_index AS dbi, mean_squared_distance AS msd "
             f"FROM ML.EVALUATE(MODEL `{DS}.kmeans_sample`)")
    if ev:
        print(f"  Davies-Bouldin: {ev[0].dbi:.3f} | mean squared distance: {ev[0].msd:.4f}")

    assign = run("assign test pickups", f"""
    SELECT COUNT(*) AS n, COUNT(DISTINCT CENTROID_ID) AS zones_used
    FROM ML.PREDICT(MODEL `{DS}.kmeans_sample`,
         (SELECT pickup_longitude AS lon, pickup_latitude AS lat
          FROM `{DS}.trip_features_sample` WHERE split_set = 'test'))
    """)
    if assign:
        print(f"  test pickups assigned: {assign[0].n:,} | zones used: {assign[0].zones_used} of 20")

    run("save centroids", f"""
    CREATE OR REPLACE TABLE `{DS}.zone_centroids_sample` AS
    SELECT centroid_id AS cluster_id,
           MAX(IF(feature = 'lon', numerical_value, NULL)) AS centroid_lon,
           MAX(IF(feature = 'lat', numerical_value, NULL)) AS centroid_lat
    FROM ML.CENTROIDS(MODEL `{DS}.kmeans_sample`, STRUCT(FALSE AS standardize))
    GROUP BY centroid_id
    """)
