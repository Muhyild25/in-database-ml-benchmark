# Kinetica status

Owner: Hakan · Last update: 25 Dec 2026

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

- **Measured 1M, 3M and ~10M runs, end to end in Kinetica** (`pipeline.py --size 1|2|3`, 1 warm-up + 3 runs each, 24-25 Dec 2026), Vertica stopped. All `03_validation.sql` checks = 0. `TIMESTAMPDIFF`, `HOUR`, `DAYOFWEEK` and CTAS work unchanged. Clean, train and test row counts are the same as Vertica at every size.

  | Rows | 1M | 3M | ~10M |
  | --- | ---: | ---: | ---: |
  | Raw | 1,000,207 | 3,000,203 | 10,906,858 |
  | Clean | 970,860 | 2,912,598 | 10,587,159 |
  | Train | 776,839 | 2,329,711 | 8,470,719 |
  | Test | 194,021 | 582,887 | 2,116,440 |

  | Median (s) | 1M | 3M | ~10M | 3M to ~10M |
  | --- | ---: | ---: | ---: | ---: |
  | Load (13 columns) | 8.80 | 34.40 | 95.03 | 2.8x |
  | Clean | 2.27 | 5.95 | 19.56 | 3.3x |
  | K-means (k = 8) | 7.03 | 18.15 | 37.72 | 2.1x |
  | Features | 6.55 | 22.85 | 54.95 | 2.4x |
  | LR train | 4.97 | 14.38 | 39.51 | 2.7x |
  | RF train | 9.60 | 31.59 | 110.77 | 3.5x |
  | LR predict | 5.74 | 14.60 | 34.96 | 2.4x |
  | RF predict | 6.67 | 15.42 | 36.58 | 2.4x |
  | **Total** | **51.63** | **157.34** | **429.08** | **2.7x** |

  | Model | Metric | 1M | 3M | ~10M |
  | --- | --- | ---: | ---: | ---: |
  | Linear regression | RMSE | 3.3522 | 3.3242 | 3.3310 |
  | | MAE | 1.8957 | 1.8922 | 1.8961 |
  | | R² | 0.8895 | 0.8908 | 0.8908 |
  | Random forest | RMSE | 3.2741 | 3.2459 | 3.2521 |
  | | MAE | 1.8632 | 1.8689 | 1.8779 |
  | | R² | 0.8946 | 0.8959 | 0.8959 |
  | Baseline (train mean) | RMSE | 10.0845 | 10.0578 | 10.0812 |

  | K-means | 1M | 3M | ~10M |
  | --- | ---: | ---: | ---: |
  | WCSS | 377,201.21 | 1,159,146.23 | 4,105,552.16 |
  | Davies-Bouldin (200k-point sample) | 0.7408 | 0.7595 | 0.7430 |
  | Iterations | 11 | 20 (limit) | 15 |

  WCSS, RMSE, MAE and R² are identical in every repetition.

- **Random forest training was measured twice at every size; the table uses the second measurement.** In the first ~10M run the three repetitions took 332.4, 148.3 and 295.6 s (median 295.6 s). A later attempt did not finish one run in over 11 minutes, with the container at 8.93 of 9 GB and 2.3 TB of disk reads, so the UDF was short of memory. The UDF now gives scikit-learn `float32` input (it converts to `float32` anyway) and frees unused arrays. After this change and a database restart, RF training was measured again (1 warm-up + 3 runs):

  | RF train, median (s) | 1M | 3M | ~10M |
  | --- | ---: | ---: | ---: |
  | First measurement (old UDF) | 11.71 | 42.01 | 295.6 |
  | Second measurement (new UDF) | 9.60 | 31.59 | 110.77 |

  The difference is not only the code change: the database was also restarted, and on the day of the second 1M / 3M measurement some unchanged stages (for example load and features at 3M) were faster too. All other stages in the table were measured with the old UDF at all three sizes.
- **Accuracy after the UDF change:** the new ~10M model was used for a new predict + evaluate run: RMSE 3.2521, MAE 1.8779, R² 0.8959, the same as the first model. The 1M / 3M RF metrics come from the first models and were not evaluated again.
- **UDF overhead (KN-4)** (1M / 3M values are from the first measurement, ~10M from the second)**:** the model fit is only part of the UDF call; the rest includes starting Python and copying data out of the database.

  | | 1M | 3M | ~10M |
  | --- | ---: | ---: | ---: |
  | RF train, whole call (median) | 11.7 s | 42.0 s | 110.8 s |
  | RF fit only (last run) | 6.6 s | 28.3 s | 87.8 s |

## Kinetica limitations found

- `execute_proc` needs schema-qualified table names (`ki_home.clean_trips`) when input columns are listed.
- A UDF cannot write to a replicated table; `zone_centroids` is filled through a normal staging table.
- Row order is not guaranteed between loads, so a fixed seed alone is not reproducible. The UDFs sort by `trip_id` first.
- Memory is the limit at ~10M: the database tables and the UDF share the same 9 GB, because the UDF copies its input out of the database.

## Next

- All required 1M / 3M / ~10M measurements are done.
- Kinetica section of the final report and data for the demo app.

## Notes for the comparison

- **Model inputs:** the same 18 input columns of `trip_features` are used in Vertica, Kinetica and BigQuery (checked in all three `pipeline.py` files).
- **Parameters:** K-means k = 8; random forest 10 trees, depth 6, 80 % sample. Same in all three systems. Seed 42 is applied only in Kinetica. RF uses all 8 cores (`n_jobs=-1`).
- **Timing scope:** Kinetica's `elapsed_sec` for train / predict is the whole UDF call, including starting Python and copying data out of the database. In Vertica the train / test tables are created before the timers start.
- **Load:** rows are filtered by `size_bucket` before timing starts, as in Vertica. Kinetica loads 13 columns, Vertica 22.
