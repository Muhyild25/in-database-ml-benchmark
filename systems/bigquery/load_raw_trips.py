import os
import sys
from google.cloud import bigquery

PROJECT = "vtys-bq-benchmark"
DATASET = "nyc_taxi"
STAGE = f"{PROJECT}.{DATASET}.raw_trips_stage"
TARGET = f"{PROJECT}.{DATASET}.raw_trips"

path = os.path.expanduser(sys.argv[1] if len(sys.argv) > 1 else "~/Downloads/raw_trips_S_1M.parquet")
max_bucket = int(sys.argv[2]) if len(sys.argv) > 2 else None

client = bigquery.Client(project=PROJECT)


def run(sql, label):
    job = client.query(sql)
    rows = list(job.result())
    mb = (job.total_bytes_billed or 0) / 1e6
    print(f"[{label}] faturalanan: {mb:.1f} MB")
    return rows


print(f"Yükleniyor: {path}")
job_config = bigquery.LoadJobConfig(
    source_format=bigquery.SourceFormat.PARQUET,
    write_disposition=bigquery.WriteDisposition.WRITE_TRUNCATE,
)
with open(path, "rb") as f:
    client.load_table_from_file(f, STAGE, job_config=job_config).result()

stage = client.get_table(STAGE)
types = {f.name: f.field_type for f in stage.schema}
print(f"Ara tablo: {stage.num_rows} satır")
print("Yüklenen tarih tipleri:", types["tpep_pickup_datetime"], types["tpep_dropoff_datetime"])

where = f"WHERE size_bucket <= {max_bucket}" if max_bucket else ""
run(f"""
CREATE OR REPLACE TABLE `{TARGET}` AS
SELECT * REPLACE (
  CAST(tpep_pickup_datetime AS DATETIME) AS tpep_pickup_datetime,
  CAST(tpep_dropoff_datetime AS DATETIME) AS tpep_dropoff_datetime
)
FROM `{STAGE}`
{where}
""", "CTAS raw_trips")

client.delete_table(STAGE)
print("Ara tablo silindi.")

target = client.get_table(TARGET)
print(f"\nraw_trips: {target.num_rows} satır, {target.num_bytes / 1e6:.1f} MB")
for f in target.schema:
    print(f"  {f.name}: {f.field_type}")

r = run(f"""
SELECT
  COUNTIF(split_set = 'train') AS train,
  COUNTIF(split_set = 'test') AS test,
  MIN(size_bucket) AS min_bucket,
  MAX(size_bucket) AS max_bucket,
  MIN(tpep_pickup_datetime) AS min_pickup,
  MAX(tpep_pickup_datetime) AS max_pickup
FROM `{TARGET}`
""", "kontrol")[0]
print(dict(r.items()))
