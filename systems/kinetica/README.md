# Kinetica

Owner: Hakan

- Kinetica Developer Edition on Docker, CPU mode
- Load only the columns the pipeline needs (memory limit: 16 GB RAM)
- Python UDFs (`create_proc` / `execute_proc`) running scikit-learn models inside the database

Constraints: in-memory, so data size is bounded by RAM; no GPU, so Kinetica's GPU acceleration is not measured; UDFs move data from the database process to Python, which adds time.

## Files

| File | What it does |
| --- | --- |
| `pipeline.py` | Runs the whole workflow and logs every stage with `benchmark/runner.py` |
| `kinetica_common.py` | Connection, running `common/sql/kinetica/*.sql`, UDF register/execute helpers |
| `udf/udf_kmeans.py` | K-means UDF (k = 8): `clean_trips` → `trip_zones`, `zone_centroids` |
| `udf/udf_regress.py` | LR / RF UDF: `trip_features` → model (train) and `predictions` (predict) |
| `udf/udf_common.py` | Small helpers used inside the UDFs |

## Setup (Windows)

1. Docker Desktop with WSL 2. Limit WSL in `%USERPROFILE%\.wslconfig`:
   ```ini
   [wsl2]
   memory=10GB
   processors=8
   swap=4GB
   ```
   then `wsl --shutdown` and restart Docker Desktop. Check: `docker info` shows 8 CPUs and ~9.7 GiB.
2. Download the Kinetica manager script and **fix the user id before the first start**:
   ```powershell
   curl.exe https://files.kinetica.com/install/kinetica.bat -o kinetica.bat
   ```
   In `kinetica.bat` change `set KINETICA_USER_UID=1000` and `set KINETICA_USER_GID=1000` to `65432`.
   With the default 1000 the database crashes on start with
   `Could not change group of proc directory '/opt/gpudb/procs/...' (Operation not permitted)`.
   The `--uid` option in the help text is not parsed by the script, so the file has to be edited.
3. `.\kinetica.bat start` and set the admin password. Then limit the container: `docker update --memory 9g --memory-swap 9g kinetica`.
   **Later starts:** do not use `kinetica.bat start` again. It looks for the latest image and recreates the container, which drops the memory limit and can change the version. Use:
   ```powershell
   docker start kinetica
   docker exec kinetica /opt/gpudb/core/bin/gpudb start
   docker exec kinetica /opt/gpudb/core/bin/gpudb wait-for-running
   ```
4. `.env` in the repository root (never committed):
   ```
   KINETICA_URL=http://localhost:9191
   KINETICA_USER=admin
   KINETICA_PASS=...
   ```
5. `pip install -r requirements.txt python-dotenv tqdm typeguard`

Tested with Kinetica `7.2.3.25.20261124082910`, `gpudb` 7.2.3.16, Python 3.13.

## Run (from the repository root)

```powershell
# once: create the UDF environment and install scikit-learn inside Kinetica
python systems\kinetica\pipeline.py --setup

# 1M subset, every stage, 1 warm-up + 3 measured runs
python systems\kinetica\pipeline.py --size 1 --csv data\prepared\raw_trips_S_1M.csv

# quick check of some stages without repetitions
python systems\kinetica\pipeline.py --size 1 --stages clean,cluster,features,validate --repeats 0
```

For 3M / ~10M use `--size 2` / `--size 3` with `data\prepared\raw_trips_kinetica.csv`; rows are filtered by `size_bucket` into a separate CSV before timing starts.

Outputs (not tracked): `benchmark/results/benchmark_results_kinetica.csv`, `kinetica_pipeline_last.txt`, `kinetica_validation_<s|m|l>.csv`.

## Decisions to document in the report

- **Load** uses the Python API (`insert_df`, 500k-row chunks), only the 13 columns in `prep/` `KINETICA_COLS`, `trip_id` as shard key.
- **UDF mode** is `distributed`. Developer Edition has one worker, so there is one data segment and one global model, same as the other systems. K-means refuses to run on more than one segment because cluster ids would differ per segment.
- **Model hand-off** between the train and predict UDF runs: the fitted model is pickled to `/tmp/kinetica_udf_models` inside the container.
- **Predict** writes to a staging table, then `INSERT INTO predictions ... SELECT` adds `model_id`.
- **Hyperparameters** (7.3): LR without regularisation, with intercept. RF 10 trees, max depth 6, `max_samples=0.8`, seed 42, all cores. K-means k = 8, 20 iterations, standardised coordinates, seed 42, `n_init=1`.
- **Features** for LR/RF: all 18 input columns of `trip_features` (see `FEATURES` in `pipeline.py`); clusters are used as numbers. Must match Vertica and BigQuery.
- **Timing**: `elapsed_sec` is the wall time of the whole UDF call (process start, data transfer, fit). The UDF's internal split (read / fit / predict / write) is in the pipeline log.
