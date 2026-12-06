# Vertica status

Owner: Cem · Last update: 6 Dec 2026

## Done

- **Environment:** Windows 11, WSL 2, Docker Desktop `4.101.0` running `ubuntu:22.04` container (`vertica-node`) with port `5433:5433` and local `vertica-docker` volume mounted to `/data`.
- **Container prerequisites:** `openssh-server`, `sudo`, `locales` (`en_US.UTF-8`), `python3`, `iproute2`, `procps` installed; `sshd` running.
- **License & installer:** Rocket® Vertica trial license key (valid until `Jan 5, 2027`) received; `Vertica-26.3-trial.amd64.zip` download in progress.
- **Dataset staged:** `raw_trips_S_1M.csv` verified inside container at `/data/raw_trips_S_1M.csv`.
- **Pipeline code:** `vertica_common.py` and `pipeline.py` drafted to integrate `common/sql/vertica/*.sql` and `benchmark/runner.py`.

## Next

| When | Task |
| --- | --- |
| 6–7 Dec | Complete `.deb` install inside `vertica-node`, create `vertica_db`, and verify `COPY` load on `raw_trips_S_1M.csv` (1,000,207 rows) |
| 7–9 Dec | First end-to-end 1M run: verify `01_clean_trips.sql` (970,860 clean rows), `KMEANS`, `02_trip_features.sql`, and `03_validation.sql` (all checks = 0) |
| 10–12 Dec | Measured 1M runs (1 warm-up + 3 repeats) for `load`, `clean`, `cluster`, `features`, `train`, `predict`, `evaluate` |
| 13–16 Dec | Scale up to 3M and ~10M (`raw_trips_full.csv`), measure storage/projection footprint |
| 17–19 Dec | Finalize Vertica comparison charts and report sections |

## Open decisions (team)

- **Model inputs:** Align the exact 18 `FEATURES` columns from `trip_features` across Vertica, Kinetica, and BigQuery.
- **Random forest:** Match `ntree = 10`, `max_depth = 6`, `sampling_size = 0.8` in Vertica `RF_REGRESSOR` with Kinetica and BigQuery.
- **Container resource parity:** Apply matching CPU/RAM limits (`docker update --memory 9g --memory-swap 9g vertica-node`) before measured benchmark runs (NFR-04).
