# Vertica status

Owner: Cem · Last update: 24 Dec 2026

## Done

- **Environment:** Windows 11 (Intel Core i5-12600HX), WSL 2, Docker Desktop `4.101.0` running `ubuntu:22.04` container (`vertica-node`) with port `5433:5433` and local `vertica-docker` volume mounted to `/data`.
- **Vertica `26.2.0-3` installed & running:** Trial license valid until `Jan 5, 2027`; `vertica_db` created and reachable from Python (`vertica-python` 1.4.0 via `127.0.0.1:5433`, `tlsmode="disable"`).
- **Install issues fixed & documented in `README.md`:**
  - `ln -sf /bin/bash /bin/sh` (Ubuntu defaults `/bin/sh` to `dash`, which `install_vertica` rejects).
  - Installed `netbase` (`/etc/protocols`) so Vertica Messenger starts cleanly.
  - Defaulted `VERTICA_HOST` to `127.0.0.1` to avoid Windows 11 `localhost` IPv6 (`::1`) hangs.
  - Materialized `v_pickup_z` / `v_dropoff_z` with `lat_z, lon_z` column names for `APPLY_KMEANS`.
- **Shared tables complete:** `zone_centroids` (8 centers, same `cluster_id` as `trip_zones`) and `model_registry` use the same columns as Kinetica and BigQuery.
- **Measured 1M run** (`pipeline.py --size 1`, 1 warm-up + 3 runs, 24 Dec 2026) on the shared benchmark machine (i5-14500HX, 16 GB RAM), Docker limited to 8 CPUs, container limited to 9 GB, Kinetica stopped. All `03_validation.sql` checks returned `0`.

  | Stage | Median (s) | Rows |
  | --- | ---: | ---: |
  | Load | 4.14 | 1,000,207 |
  | Clean | 1.15 | 970,860 |
  | K-means (k = 8) | 5.05 | 970,860 |
  | Features | 3.94 | 970,860 |
  | LR train / predict | 0.28 / 0.12 | 776,839 / 194,021 |
  | RF train / predict | 3.41 / 0.21 | 776,839 / 194,021 |

  | Model | RMSE | MAE | R² |
  | --- | ---: | ---: | ---: |
  | Linear regression | 3.3446 | 1.8860 | 0.8900 |
  | Random forest | 3.4532 | 2.0542 | 0.8827 |
  | Baseline (train mean) | 10.0845 | 6.6341 | 0.0000 |

## Vertica limitations found

- `KMEANS` and `RF_REGRESSOR` have no documented seed parameter, so metrics change slightly between runs. The train/test split itself is fixed (seed 42).
- `RF_REGRESSOR` splits on binned values (`nbins`, default 32); scikit-learn tries every split point.
- `KMEANS` can stop at the 20-iteration limit before converging (`WARNING 2005`).
- The container runs `sleep infinity`: after a restart the database must be started by hand with `admintools -t start_db`.

## Next

- 3M and ~10M runs (`raw_trips_full.csv`) before the trial license ends on 5 Jan 2027.
- Vertica section and comparison charts for the final report.
