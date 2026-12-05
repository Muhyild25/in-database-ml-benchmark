# BigQuery Sandbox feasibility tests

First-week check that the full pipeline runs in BigQuery Sandbox, run on 3 Dec 2026 before the shared dataset was ready.

- **Data:** first 100,000 rows of `yellow_tripdata_2016-01.csv`, 10 columns (see requirements 3.2), temporary `trip_id` and 80/20 `split_set` (seed 42)
- **Cleaning and features:** temporary rules; they will be replaced by the shared rules in `common/sql/`
- **Caveat:** the first 100k rows all come from the early hours of 1 Jan 2016, so accuracy numbers are not representative

| Script | Step |
| --- | --- |
| `prepare_sample.py` | Read sample and 10 columns from the raw CSV, write Parquet |
| `load_sample.py` | Load Parquet into `nyc_taxi.raw_trips_sample` |
| `rf_quota_test.py` | CTAS cleaning and features, train and evaluate LR and RF |
| `kmeans_test.py` | K-means zones (k = 20) on pickup and drop-off points, save centroids |

## Results

After cleaning: 96,953 rows (77,676 train / 19,277 test).

| Model | Training time | Billed bytes | Test result |
| --- | --- | --- | --- |
| Linear regression | 18.7 s | 10 MB | RMSE 3.85, MAE 2.17, R² 0.856 |
| Random forest (50 trees, depth 10) | 1,178.8 s | **57.2 GB** | RMSE 3.52, MAE 1.96, R² 0.879 |
| K-means (k = 20) | 80.7 s | 10 MB | Davies-Bouldin 0.887 |

CTAS cleaning and feature steps took about 2 s each. Every query is billed at least 10 MB.

## Findings

1. **Random forest does not fit the Sandbox quota with the current settings.** 7.6 MB of training data was billed as 57 GB, because tree training rescans the data for every tree and depth level. Assuming linear scaling, one RF run would bill roughly 570 GB at 1M rows, 1.7 TB at 3M and 5.7 TB at ~10M, against a monthly quota of 1 TiB. Proposal: agree on smaller shared RF settings for all three systems (e.g., 10 trees, depth 6, `data_split_method='NO_SPLIT'`) and report the sizes that do not fit as a BigQuery constraint (BQ-2).
2. **Linear regression and K-means are cheap.** Both stay at the 10 MB minimum on this sample.
3. **Tables expire after 60 days** (constraint BQ-4), visible as the expiration time in the console.
4. **K-means found the airports on its own:** two of the 20 centroids are at Newark (EWR) and JFK, supporting the airport flags in the feature set.
