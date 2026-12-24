# Vertica status

Owner: Cem · Last update: 6 Dec 2026

## Done

- **Environment:** Windows 11 (Intel Core i5-12600HX), WSL 2, Docker Desktop `4.101.0` running `ubuntu:22.04` container (`vertica-node`) with port `5433:5433` and local `vertica-docker` volume mounted to `/data`.
- **Vertica `26.2.0-3` installed & running:** Trial license valid until `Jan 5, 2027`; `vertica_db` created and reachable from Python (`vertica-python` 1.4.0 via `127.0.0.1:5433`, `tlsmode="disable"`).
- **Install issues fixed & documented in `README.md`:**
  - `ln -sf /bin/bash /bin/sh` (Ubuntu defaults `/bin/sh` to `dash`, which `install_vertica` rejects).
  - Installed `netbase` (`/etc/protocols`) so Vertica Messenger starts cleanly.
  - Defaulted `VERTICA_HOST` to `127.0.0.1` to avoid Windows 11 `localhost` IPv6 (`::1`) hangs.
  - Materialized `v_pickup_z` / `v_dropoff_z` with `lat_z, lon_z` column names for `APPLY_KMEANS`.
- **1M end-to-end warm-up run completed (`raw_trips_S_1M.csv`):** All `03_validation.sql` checks returned `0`.

  | Stage / Model | Elapsed (s) | Rows | RMSE | MAE | R² |
  | --- | ---: | ---: | ---: | ---: | ---: |
  | `load` (`COPY FROM LOCAL`) | 3.01 | 1,000,207 | — | — | — |
  | `clean` (`01_clean_trips.sql`) | 0.99 | 970,860 | — | — | — |
  | `cluster` (`vertica_kmeans_s`) | 3.25 | 970,860 | — | — | — |
  | `features` (`02_trip_features.sql`) | 2.73 | 970,860 | — | — | — |
  | `train` (`vertica_lr_s`) | 0.43 | 776,839 | — | — | — |
  | `train` (`vertica_rf_s`) | 1.27 | 776,839 | — | — | — |
  | `predict` (`vertica_lr_s` / `vertica_rf_s`) | 0.16 / 0.16 | 194,021 | — | — | — |
  | `evaluate` (`vertica_lr_s`) | — | 194,021 | 3.35 | 1.89 | 0.8898 |
  | `evaluate` (`vertica_rf_s`) | — | 194,021 | 3.47 | 2.07 | 0.8819 |
  | `evaluate` (`baseline_mean`) | — | 194,021 | 10.08 | 6.63 | ~0.00 |

## Next

| When | Task |
| --- | --- |
| 7–12 Dec | Apply matching container CPU/RAM limits (`NFR-04`) and run measured 1M benchmark (`1` warm-up + `3` repeats) |
| 13–16 Dec | Scale up to 3M and ~10M (`raw_trips_full.csv`), measure storage/projection footprint |
| 17–19 Dec | Finalize Vertica comparison charts and final report sections |
