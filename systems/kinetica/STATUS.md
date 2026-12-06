# Kinetica status

Owner: Hakan · Last update: 6 Dec 2026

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

- **Pipeline code** (`pipeline.py`, `udf/`): load → `common/sql/kinetica/01` → K-means UDF → `02` → `03` validation → LR / RF UDFs → `04` metrics, every stage timed with `benchmark/runner.py` (1 warm-up + 3 runs). UDFs tested locally against a mock of `kinetica_proc`. **Not yet run end to end in Kinetica.**

## Next

| When | Task |
| --- | --- |
| 7–9 Dec | First full run on 1M. Check clean rows = 970,860 and all `03_validation.sql` checks = 0. Confirm `TIMESTAMPDIFF`, `HOUR`, `DAYOFWEEK`, CTAS in Kinetica and tick them in `common/sql/sistem_farklari.md` |
| 10–12 Dec | Measured runs on 1M (warm-up + 3). Agree on the model input columns with Vertica and BigQuery |
| 13–16 Dec | 3M and ~10M (`raw_trips_kinetica.csv`), memory usage, UDF data transfer cost (KN-4) |
| 17–19 Dec | Results for the comparison tables and the demo app, Kinetica section of the final report |

## Open decisions (team)

- **Model inputs:** Kinetica currently uses all 18 input columns of `trip_features` (`FEATURES` in `pipeline.py`), clusters as numbers. Vertica and BigQuery must use the same list.
- **Random forest:** 10 trees, depth 6, 80 % sample, seed 42 (updated after PR #4). K-means k = 8. Kinetica uses all 8 cores (`n_jobs=-1`); check what Vertica does.
- **Timing scope:** Kinetica's `elapsed_sec` for train / predict is the whole UDF call, including starting Python and copying data out of the database.
