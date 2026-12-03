# Google BigQuery

Owner: Eren

- BigQuery Sandbox (no billing account) with a Python client connection
- Load the shared dataset as Parquet; build each layer with CTAS
- BigQuery ML: `CREATE MODEL` for linear regression, random forest (`RANDOM_FOREST_REGRESSOR`) and K-means

## Sandbox constraints

| Constraint | How we handle it |
| --- | --- |
| 10 GiB lifetime storage | Load Parquet only; no unnecessary intermediate tables |
| 1 TiB query quota per month | Never `SELECT *`; query only needed columns; log bytes processed per experiment |
| No DML (`INSERT`/`UPDATE`/`DELETE`) | Every transformation is a CTAS |
| Tables expire after 60 days | Run all experiments in one time window; keep load scripts re-runnable |
| Cloud hardware differs from local systems | Timings include network latency; reported separately with job statistics (bytes processed, slot time) |

First check: confirm that random forest training fits within the Sandbox quota on the 1M subset.
