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
- **Measured 1M, 3M and ~10M runs** (`pipeline.py --size 1|2|3`, 1 warm-up + 3 runs each, 24 Dec 2026) on the shared benchmark machine (i5-14500HX, 16 GB RAM), Docker limited to 8 CPUs, container limited to 9 GB, Kinetica stopped, default Vertica settings. All `03_validation.sql` checks returned `0`.

  | Rows | 1M | 3M | ~10M |
  | --- | ---: | ---: | ---: |
  | Raw | 1,000,207 | 3,000,203 | 10,906,858 |
  | Clean | 970,860 | 2,912,598 | 10,587,159 |
  | Train | 776,839 | 2,329,711 | 8,470,719 |
  | Test | 194,021 | 582,887 | 2,116,440 |

  | Median (s) | 1M | 3M | ~10M | 3M to ~10M |
  | --- | ---: | ---: | ---: | ---: |
  | Load (22 columns) | 4.14 | 14.75 | 49.39 | 3.3x |
  | Clean | 1.15 | 3.05 | 7.16 | 2.4x |
  | K-means (k = 8) | 5.05 | 11.22 | 168.50 | 15.0x |
  | Features | 3.94 | 11.11 | 32.95 | 3.0x |
  | LR train | 0.28 | 0.57 | 9.22 | 16.1x |
  | RF train | 3.41 | 10.95 | 86.80 | 7.9x |
  | LR predict | 0.12 | 0.35 | 1.24 | 3.6x |
  | RF predict | 0.21 | 0.64 | 2.31 | 3.6x |
  | **Total** | **18.31** | **52.64** | **357.57** | **6.8x** |

  | Model | Metric | 1M | 3M | ~10M |
  | --- | --- | ---: | ---: | ---: |
  | Linear regression | RMSE | 3.3446 | 3.3290 | 3.3338 |
  | | MAE | 1.8860 | 1.8947 | 1.8976 |
  | | R² | 0.8900 | 0.8904 | 0.8906 |
  | Random forest | RMSE | 3.4532 | 3.4019 | 3.3832 |
  | | MAE | 2.0542 | 2.0547 | 2.0254 |
  | | R² | 0.8827 | 0.8856 | 0.8874 |
  | Baseline (train mean) | RMSE | 10.0845 | 10.0578 | 10.0812 |

- **Memory:** container peak in the ~10M run was about 4.5 GB of 9 GB (read from the Docker Desktop graph).

## Findings

- From 3M to ~10M (3.6x rows) the SQL stages and prediction grow 2.4-3.6x, but K-means, LR and RF training grow 8-16x while memory stays about half used. Possible cause, **not verified yet**: the ML functions run in the `BLOBDATA` resource pool, which has its own memory cap and spills to disk.

## Vertica limitations found

- `KMEANS` and `RF_REGRESSOR` have no documented seed parameter, so metrics change slightly between runs. The train/test split itself is fixed (seed 42).
- `RF_REGRESSOR` splits on binned values (`nbins`, default 32); scikit-learn tries every split point.
- `KMEANS` can stop at the 20-iteration limit before converging (`WARNING 2005`).
- The container runs `sleep infinity`: after a restart the database must be started by hand with `admintools -t start_db`.

## Next

- Optional: check the `BLOBDATA` limit and repeat K-means and training at ~10M with a larger pool, before the trial license ends on 5 Jan 2027.
- Vertica section and comparison charts for the final report.
