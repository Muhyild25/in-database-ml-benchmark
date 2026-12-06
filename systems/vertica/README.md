# Vertica

Owner: Cem

- Rocket® Vertica (26.3 Trial / Community Edition) on Docker (`ubuntu:22.04` container)
- Load with `COPY ... FROM LOCAL` (plus `REJECTED DATA` / `EXCEPTIONS` error handling); tune projections (`ORDER BY`, `SEGMENTED BY`)
- Built-in SQL ML functions: `KMEANS`, `LINEAR_REG`, `RF_REGRESSOR`

Constraints: Trial / Community Edition allows up to 3 nodes and 1 TB; runs as a single node on one machine, so multi-node MPP scaling is not measured.

## Files

| File | What it does |
| --- | --- |
| `pipeline.py` | Runs the whole workflow and logs every stage with `benchmark/runner.py` |
| `vertica_common.py` | Connection (`vertica-python`), running `common/sql/vertica/*.sql`, SQL helpers |
| `STATUS.md` | Current setup, load, and benchmark progress |

## Setup (Windows)

1. Docker Desktop with WSL 2 (`ubuntu:22.04` container named `vertica-node`, port `5433:5433`, data folder mounted to `/data`).
   ```powershell
   docker run -d --name vertica-node --hostname vertica-node -p 5433:5433 -v "$env:USERPROFILE\Desktop\vertica-docker:/data" --cap-add SYS_NICE --cap-add SYS_RESOURCE --cap-add SYS_PTRACE ubuntu:22.04 sleep infinity
   ```
2. Inside the container, install prerequisites (`openssh-server`, `sudo`, `locales`, `python3`, `iproute2`, `procps`), generate `en_US.UTF-8`, and start SSH.
3. Extract the Rocket Vertica `.deb` package and trial license key into the mounted `vertica-docker` folder, then install inside the container:
   ```bash
   dpkg -i /data/vertica_*.deb
   apt -f install -y
   /opt/vertica/sbin/install_vertica --hosts localhost --deb /data/vertica_*.deb --license /data/<license_file> --dba-user dbadmin --failure-threshold NONE
   su - dbadmin -c "/opt/vertica/bin/admintools -t create_db -d vertica_db -s localhost"
   ```
4. `.env` in the repository root (never committed):
   ```
   VERTICA_HOST=localhost
   VERTICA_PORT=5433
   VERTICA_DB=vertica_db
   VERTICA_USER=dbadmin
   VERTICA_PASS=...
   ```
5. `pip install -r requirements.txt python-dotenv`

## Run (from the repository root)

```powershell
# 1M subset, every stage, 1 warm-up + 3 measured runs
python systems\vertica\pipeline.py --size 1 --csv data\prepared\raw_trips_S_1M.csv

# quick check of some stages without repetitions
python systems\vertica\pipeline.py --size 1 --stages clean,cluster,features,validate --repeats 0
```

Outputs (not tracked): `benchmark/results/benchmark_results_vertica.csv`, `benchmark/results/vertica_pipeline_last.txt`, `benchmark/results/vertica_validation_<s|m|l>.csv`.

## Decisions to document in the report

- **Load** uses Vertica's native `COPY ... FROM LOCAL` with `REJECTED DATA` and `EXCEPTIONS` logging for row-level error isolation.
- **Clustering (`KMEANS`)** trains on standardized (`z-score`) pickup + drop-off coordinates from `clean_trips` (`split_set = 'train'`) with `k = 8`, `max_iterations = 20`, and applies 0-indexed cluster IDs (`APPLY_KMEANS`) to both pickup and drop-off points into `trip_zones` (aligned with Kinetica and BigQuery).
- **In-Database ML** runs completely inside Vertica via `LINEAR_REG` and `RF_REGRESSOR` (`ntree = 10`, `max_depth = 6`, `sampling_size = 0.8`) using the shared 18 `FEATURES` columns and `vertica_<lr|rf>_<s|m|l>` model naming.
