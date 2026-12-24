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

- **Full pipeline on 1M, end to end in Kinetica** (`pipeline.py --size 1`, 1 warm-up + 3 runs, 24 Dec 2026). Clean rows = 970,860 (776,839 train / 194,021 test), all `03_validation.sql` checks = 0. `TIMESTAMPDIFF`, `HOUR`, `DAYOFWEEK` and CTAS work unchanged.

  | Stage | Median (s) |
  | --- | --- |
  | Load | 8.80 |
  | Clean | 2.27 |
  | K-means (k = 8) | 7.03 |
  | Features | 6.55 |
  | LR train / predict | 4.97 / 5.74 |
  | RF train / predict | 11.71 / 6.67 |
  | Metrics LR / RF | 0.18 / 0.13 |

  | Model | RMSE | MAE | R² |
  | --- | --- | --- | --- |
  | Random forest | 3.2741 | 1.8632 | 0.8946 |
  | Linear regression | 3.3522 | 1.8957 | 0.8895 |
  | Baseline (train mean) | 10.0845 | 6.6341 | 0.0000 |

  K-means: WCSS 377,201.21, Davies-Bouldin 0.7408 (200k-point sample), 11 iterations. WCSS, RMSE, MAE and R² are identical in every repetition.

- **UDF overhead (KN-4), last measured run:** LR training takes about 5 s as a UDF call, of which 0.33 s is the actual fit and 2.4 s is reading the data in Python. RF: 6.6 s fit out of about 11.7 s.

## Kinetica limitations found

- `execute_proc` needs schema-qualified table names (`ki_home.clean_trips`) when input columns are listed.
- A UDF cannot write to a replicated table; `zone_centroids` is filled through a normal staging table.
- Row order is not guaranteed between loads, so a fixed seed alone is not reproducible. The UDFs sort by `trip_id` first.

## Next

- 3M and ~10M runs (`raw_trips_kinetica.csv`), with memory usage.
- Kinetica section of the final report and data for the demo app.

## Open decisions (team)

- **Model inputs:** Kinetica currently uses all 18 input columns of `trip_features` (`FEATURES` in `pipeline.py`), clusters as numbers. Vertica and BigQuery must use the same list.
- **Random forest:** 10 trees, depth 6, 80 % sample, seed 42 (updated after PR #4). K-means k = 8. Kinetica uses all 8 cores (`n_jobs=-1`); check what Vertica does.
- **Timing scope:** Kinetica's `elapsed_sec` for train / predict is the whole UDF call, including starting Python and copying data out of the database.
