# Kinetica status

Owner: Hakan · Last update: 24 Dec 2026

## Done

- **Environment:** Windows 11, WSL 2, Docker Desktop 4.101. WSL limited to 8 CPUs / 10 GB, Kinetica container to 9 GB (same limits for Vertica, NFR-04).
- **Kinetica Developer Edition `7.2.3.25.20261124082910`**, CPU mode, running and reachable from Python (`gpudb` 7.2.3.16). UDFs enabled (`conf.enable_procs = TRUE`).
- **Install issue fixed:** with the default `kinetica.bat` settings the database crashed on start (proc directory group permission). Fix documented in `README.md` (set `KINETICA_USER_UID/GID` to 65432).
- **Load test on the 1M subset** (`raw_trips_S_1M.csv`, 13 columns, `trip_id` shard key):

  | Check | Result |
  | --- | --- |
  | Rows loaded | 1,000,207 / 1,000,207 |
  | Distinct `trip_id` | 1,000,207 |
  | Train / test | 800,292 / 199,915 |
  | Pickup range | 2016-01-01 … 2016-01-31 |
  | Load time (warm-up run) | 14.5 s (read 1.7 s + insert 12.8 s) |

- **Measured 1M and 3M runs, end to end in Kinetica** (`pipeline.py --size 1|2`, 1 warm-up + 3 runs each, 24 Dec 2026), Vertica stopped. All `03_validation.sql` checks = 0. `TIMESTAMPDIFF`, `HOUR`, `DAYOFWEEK` and CTAS work unchanged.

  | Rows | 1M | 3M |
  | --- | ---: | ---: |
  | Raw | 1,000,207 | 3,000,203 |
  | Clean | 970,860 | 2,912,598 |
  | Train | 776,839 | 2,329,711 |
  | Test | 194,021 | 582,887 |

  | Median (s) | 1M | 3M | 1M to 3M |
  | --- | ---: | ---: | ---: |
  | Load (13 columns) | 8.80 | 34.40 | 3.9x |
  | Clean | 2.27 | 5.95 | 2.6x |
  | K-means (k = 8) | 7.03 | 18.15 | 2.6x |
  | Features | 6.55 | 22.85 | 3.5x |
  | LR train | 4.97 | 14.38 | 2.9x |
  | RF train | 11.71 | 42.01 | 3.6x |
  | LR predict | 5.74 | 14.60 | 2.5x |
  | RF predict | 6.67 | 15.42 | 2.3x |
  | **Total** | **53.74** | **167.76** | **3.1x** |

  | Model | Metric | 1M | 3M |
  | --- | --- | ---: | ---: |
  | Linear regression | RMSE | 3.3522 | 3.3242 |
  | | MAE | 1.8957 | 1.8922 |
  | | R² | 0.8895 | 0.8908 |
  | Random forest | RMSE | 3.2741 | 3.2459 |
  | | MAE | 1.8632 | 1.8689 |
  | | R² | 0.8946 | 0.8959 |
  | Baseline (train mean) | RMSE | 10.0845 | 10.0578 |

  | K-means | 1M | 3M |
  | --- | ---: | ---: |
  | WCSS | 377,201.21 | 1,159,146.23 |
  | Davies-Bouldin (200k-point sample) | 0.7408 | 0.7595 |
  | Iterations | 11 | 20 (limit) |

  WCSS, RMSE, MAE and R² are identical in every repetition.

- **UDF overhead (KN-4), last measured run:** the model fit is only part of the UDF call; the rest includes starting Python and copying data out of the database.

  | | 1M | 3M |
  | --- | ---: | ---: |
  | RF train, whole call (median) | 11.7 s | 42.0 s |
  | RF fit only (last run) | 6.6 s | 28.3 s |

## Kinetica limitations found

- `execute_proc` needs schema-qualified table names (`ki_home.clean_trips`) when input columns are listed.
- A UDF cannot write to a replicated table; `zone_centroids` is filled through a normal staging table.
- Row order is not guaranteed between loads, so a fixed seed alone is not reproducible. The UDFs sort by `trip_id` first.

## Next

- ~10M run (`--size 3`), with memory usage.
- Kinetica section of the final report and data for the demo app.

## Notes for the comparison

- **Model inputs:** the same 18 input columns of `trip_features` are used in Vertica, Kinetica and BigQuery (checked in all three `pipeline.py` files).
- **Parameters:** K-means k = 8; random forest 10 trees, depth 6, 80 % sample. Same in all three systems. Seed 42 is applied only in Kinetica. RF uses all 8 cores (`n_jobs=-1`).
- **Timing scope:** Kinetica's `elapsed_sec` for train / predict is the whole UDF call, including starting Python and copying data out of the database. In Vertica the train / test tables are created before the timers start.
- **Load:** rows are filtered by `size_bucket` before timing starts, as in Vertica. Kinetica loads 13 columns, Vertica 22.
