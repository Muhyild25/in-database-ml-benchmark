"""Load the test sample Parquet into BigQuery and check it."""
from google.cloud import bigquery

PROJECT = "vtys-bq-benchmark"
TABLE = f"{PROJECT}.nyc_taxi.raw_trips_sample"

client = bigquery.Client(project=PROJECT)

job_config = bigquery.LoadJobConfig(
    source_format=bigquery.SourceFormat.PARQUET,
    write_disposition=bigquery.WriteDisposition.WRITE_TRUNCATE,
)
with open("sample_100k.parquet", "rb") as f:
    load_job = client.load_table_from_file(f, TABLE, job_config=job_config)
load_job.result()

table = client.get_table(TABLE)
print(f"loaded: {table.num_rows:,} rows | {table.num_bytes / 1e6:.1f} MB stored")
print("schema:", ", ".join(f"{s.name}:{s.field_type}" for s in table.schema))

query = f"""
SELECT split_set, COUNT(*) AS n, ROUND(AVG(fare_amount), 2) AS avg_fare
FROM `{TABLE}`
GROUP BY split_set
"""
q = client.query(query)
for row in q.result():
    print(f"{row.split_set}: {row.n:,} rows, avg fare ${row.avg_fare}")
print(f"bytes processed: {q.total_bytes_processed:,} | bytes billed: {q.total_bytes_billed:,}")
