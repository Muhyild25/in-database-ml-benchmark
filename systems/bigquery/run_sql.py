import sys
from google.cloud import bigquery

PROJECT = "vtys-bq-benchmark"
DATASET = "nyc_taxi"

sql_path = sys.argv[1]
with open(sql_path) as f:
    sql = f.read()

client = bigquery.Client(project=PROJECT)
cfg = bigquery.QueryJobConfig(default_dataset=f"{PROJECT}.{DATASET}")

job = client.query(sql, job_config=cfg)
job.result()

children = sorted(client.list_jobs(parent_job=job.job_id), key=lambda j: j.created)
if not children:
    children = [job]

for c in children:
    mb = (c.total_bytes_billed or 0) / 1e6
    line = f"- {c.statement_type} | {mb:.1f} MB"
    if c.ddl_target_table and c.statement_type in ("CREATE_TABLE_AS_SELECT", "CREATE_TABLE"):
        t = client.get_table(c.ddl_target_table)
        line += f" | {t.table_id}: {t.num_rows} satır"
    print(line)
    if c.statement_type == "SELECT":
        for row in list(c.result())[:50]:
            print("   ", dict(row.items()))

total_mb = (job.total_bytes_billed or 0) / 1e6
secs = (job.ended - job.started).total_seconds()
print(f"\nToplam: {secs:.1f} sn | {total_mb:.1f} MB faturalandı")
