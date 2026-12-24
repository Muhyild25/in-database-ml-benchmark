# Vertica

Owner: Cem

- Rocket® Vertica (`26.2.0-3` Trial / Community Edition) on Docker (`ubuntu:22.04` container)
- Load with `COPY ... FROM LOCAL` (plus `REJECTED DATA` / `EXCEPTIONS` error handling); tune projections (`ORDER BY`, `SEGMENTED BY`)
- Built-in SQL ML functions: `KMEANS`, `LINEAR_REG`, `RF_REGRESSOR`

Constraints: Trial / Community Edition allows up to 3 nodes and 1 TB; runs as a single node on one machine, so multi-node MPP scaling is not measured.

## Files

| File | What it does |
| --- | --- |
| `pipeline.py` | Runs the whole workflow and logs every stage with `benchmark/runner.py` |
| `vertica_common.py` | Connection (`vertica-python`), running `common/sql/vertica/*.sql`, SQL helpers |
| `STATUS.md` | Current setup, load, validation, and benchmark progress |

## Setup (Windows)

1. Docker Desktop with WSL 2 (`ubuntu:22.04` container named `vertica-node`, port `5433:5433`, data folder mounted to `/data`).
   ```powershell
   docker run -d --name vertica-node --hostname vertica-node -p 5433:5433 -v "$env:USERPROFILE\Desktop\vertica-docker:/data" --cap-add SYS_NICE --cap-add SYS_RESOURCE --cap-add SYS_PTRACE ubuntu:22.04 sleep infinity
   ```
2. Inside the container, install prerequisites (including `netbase` for `/etc/protocols` and `ln -sf /bin/bash /bin/sh` so Vertica sees `bash` instead of `dash`), generate `en_US.UTF-8`, and start SSH:
   ```bash
   apt update && apt install -y openssh-server sudo locales python3 iproute2 procps netbase
   locale-gen en_US.UTF-8
   ln -sf /bin/bash /bin/sh
   service ssh start
   ```
3. Extract the Rocket Vertica `.deb` package and trial license key into `vertica-docker`, then install and create `vertica_db`:
   ```bash
   dpkg -i /data/vertica_*.deb
   apt -f install -y
   LIC=$(ls /data/license-* | head -n 1)
   /opt/vertica/sbin/install_vertica --hosts localhost --deb /data/vertica_*.deb --license "$LIC" --dba-user dbadmin --failure-threshold NONE
   su - dbadmin -c "/opt/vertica/bin/admintools -t create_db -d vertica_db -s localhost"
   ```
4. Optional `.env` in the repository root (never committed; defaults already point to `127.0.0.1:5433`, `vertica_db`, `dbadmin`, empty password):
   ```
   VERTICA_HOST=127.0.0.1
   VERTICA_PORT=5433
   VERTICA_DB=vertica_db
   VERTICA_USER=dbadmin
   VERTICA_PASS=
   ```
   Note: `127.0.0.1` is used instead of `localhost` on Windows 11 to avoid IPv6 (`::1`) connection hangs, and `tlsmode="disable"` is set in `vertica_common.py`.
5. `pip install -r requirements.txt python-dotenv vertica-python`

## Run (from the repository root)

```powershell
# 1M subset, every stage, 1 warm-up + 3 measured runs
python systems\vertica\pipeline.py --size 1 --csv data\prepared\raw_trips_S_1M.csv

# quick check without repetitions
python systems\vertica\pipeline.py --size 1 --csv data\prepared\raw_trips_S_1M.csv --repeats 0
```

Outputs (not tracked): `benchmark/results/benchmark_results_vertica.csv`.

## Decisions to document in the report

- **Load** uses Vertica's native `COPY ... FROM LOCAL` with `REJECTED DATA` and `EXCEPTIONS` logging for row-level error isolation.
- **Clustering (`KMEANS`)** trains on standardized (`z-score`) pickup + drop-off coordinates from `clean_trips` (`split_set = 'train'`) with `k = 8`, `max_iterations = 20`, and applies 0-indexed cluster IDs (`APPLY_KMEANS` via `v_pickup_z` / `v_dropoff_z` column projections) into `trip_zones` (aligned with Kinetica and BigQuery). The centers are written to `zone_centroids` in latitude / longitude; this is part of the measured `cluster` time.
- **In-Database ML** runs completely inside Vertica via `LINEAR_REG` and `RF_REGRESSOR` (`ntree = 10`, `max_depth = 6`, `sampling_size = 0.8`, and `mtry = 18`, `max_breadth = 64`, `min_leaf_size = 1` to match the scikit-learn defaults used by Kinetica) using the shared 18 `FEATURES` columns and `vertica_<lr|rf>_<s|m|l>` model naming.
- **Model registry:** each trained model is recorded in `model_registry` (not part of the measured time).
- **Data size:** `--size 1` / `--size 2` load only rows with `size_bucket <= size`. `COPY` cannot filter rows, so a filtered CSV is written next to the source once, before timing starts.
- **Timing scope:** the train / test tables are created before the train and predict timers start; in Kinetica this split happens inside the measured UDF call.
