# Google BigQuery

Owner: Eren

- BigQuery (US multi-region) through the Python client; training and prediction run inside the database with BigQuery ML
- The shared dataset is loaded as Parquet; every later layer is built with CTAS
- K-means, linear regression and random forest are trained with `CREATE MODEL` and used with `ML.PREDICT`

Results: [`STATUS.md`](STATUS.md)

## Files

| File | What it does |
| --- | --- |
| `pipeline.py` | Runs the whole workflow and logs every stage with `benchmark/runner.py` |
| `kmeans_zones.sql`, `lr_s.sql`, `rf_s.sql`, `predictions_s.sql` | First 1M version, run by hand; `pipeline.py` replaces them |
| `load_raw_trips.py`, `run_sql.py` | Helpers for running those files one by one |
| `rf_quota_test_100k.sql`, `sandbox_tests/` | Early Sandbox and quota tests |

Cleaning, features, validation and metrics use the shared SQL in `common/sql/bigquery/`.

## Setup

1. Create a Google Cloud project and a dataset in the US location. The names are the constants `PROJECT` and `DATASET` at the top of `pipeline.py`.
2. Log in once: `gcloud auth application-default login`. No key file is needed, and none may be committed.
3. `pip install -r requirements.txt`

To run queries from another Google account, that account needs the roles *BigQuery Job User* and *BigQuery Data Viewer*. They do not allow changing tables or training models.

## Run (from the repository root)

```bash
python3 systems/bigquery/pipeline.py --size 1 --parquet ~/Downloads/raw_trips_S_1M.parquet --deneme --models lr
python3 systems/bigquery/pipeline.py --size 1 --parquet ~/Downloads/raw_trips_S_1M.parquet
python3 systems/bigquery/pipeline.py --size 2 --parquet ~/Downloads/raw_trips_M_3M.parquet
python3 systems/bigquery/pipeline.py --size 3 --parquet ~/Downloads/raw_trips_full.parquet
```

| Option | Meaning |
| --- | --- |
| `--size 1\|2\|3` | 1M, 3M or ~10M rows |
| `--stages` | Comma-separated subset of `load,clean,cluster,features,validate,train,predict,evaluate` |
| `--models` | `lr`, `rf` or `lr,rf` |
| `--deneme` | One trial run without warm-up, written to separate files |
| `--max-gb` | Stops before a run is expected to pass this many billed GB (default 200) |

Outputs in `benchmark/results/` (not tracked by Git):

- `benchmark_results_bigquery.csv`: client-side time and accuracy, same format as the other systems
- `bigquery_job_stats.csv`: BigQuery's own time, bytes processed, bytes billed and slot time per job

The layer tables are overwritten by each run, so they hold the size that was run last. Models are kept per size (`bigquery_<km|lr|rf>_<s|m|l>`). Cluster numbers change with every K-means training, so use only the models of the size that is currently loaded.

## Constraints

| Constraint | How we handle it |
| --- | --- |
| Sandbox: 10 GiB of free storage; in our project, deleting tables did not free it | Enough for 1M and for 3M up to the features stage; a billing account was linked to finish 3M and ~10M |
| 1 TiB of free queries per month | Only the needed columns are read; billed bytes are logged per job |
| Sandbox: no DML (`INSERT` / `UPDATE` / `DELETE`) | Every transformation is a CTAS |
| Sandbox: tables expire after 60 days | The pipeline can be re-run from the Parquet files |
| Query cache would return repeated queries instantly | Turned off for all measured runs |
| Cloud hardware differs from the local systems | Reported separately, together with job statistics |
