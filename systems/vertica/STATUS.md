# Vertica status

Owner: Cem · Last update: 6 Dec 2026

## Done

- **Environment:** Windows 11, WSL 2, Docker Desktop `4.101.0` running `ubuntu:22.04` container (`vertica-node`) with port `5433:5433` and local `vertica-docker` volume mounted to `/data`.
- **Container prerequisites:** `openssh-server`, `sudo`, `locales` (`en_US.UTF-8`), `python3`, `iproute2`, `procps` installed; `sshd` running.
- **License & installer:** Rocket® Vertica trial license key (valid until `Jan 5, 2027`) received; `Vertica-26.3-trial.amd64.zip` download in progress.
- **Dataset staged:** `raw_trips_S_1M.csv` verified inside container at `/data/raw_trips_S_1M.csv`.
- **Pipeline alignment:** `pipeline.py` updated to match Kinetica & BigQuery: standardized (`z-score`) pickup + drop-off coordinates for `KMEANS` (`k = 8`, 0-indexed), shared 18 `FEATURES`, `RF_REGRESSOR` (`ntree = 10`, `max_depth = 6`, `sampling_size = 0.8`), and `vertica_<lr|rf>_<s|m|l>` `model_id` convention.

## Next

| When | Task |
| --- | --- |
| 6–7 Dec | Complete `.deb` install inside `vertica-node`, create `vertica_db`, and verify `COPY` load on `raw_trips_S_1M.csv` (1,000,207 rows) |
| 7–9 Dec | First end-to-end 1M run: verify `01_clean_trips.sql` (970,860 clean rows), `KMEANS`, `02_trip_features.sql`, and `03_validation.sql` (all checks = 0) |
| 10–12 Dec | Measured 1M runs (1 warm-up + 3 repeats) for `load`, `clean`, `cluster`, `features`, `train`, `predict`, `evaluate` |
| 13–16 Dec | Scale up to 3M and ~10M (`raw_trips_full.csv`), measure storage/projection footprint |
| 17–19 Dec | Finalize Vertica comparison charts and report sections |

## Open decisions (team)

- **Aligned:** 18 `FEATURES` columns, numeric 0-indexed clusters, `KMEANS` trained on standardized pickup + drop-off coordinates, `RF_REGRESSOR` (`10` trees, depth `6`, `0.8` sample), and `vertica_<lr|rf>_<s|m|l>` naming.
- **Container resource parity:** Apply matching CPU/RAM limits (`docker update --memory 9g --memory-swap 9g vertica-node`) before measured benchmark runs (NFR-04).
