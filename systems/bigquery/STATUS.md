# BigQuery status

Owner: Eren · Last update: 26 Dec 2026

## Done

- **Environment:** BigQuery, US multi-region, Python client on a MacBook Air. All computation runs in Google Cloud, so the client machine affects only the upload and network time.
- **Measured 1M, 3M and ~10M runs** (`pipeline.py --size 1|2|3`, 1 warm-up + 3 runs each, 24 Dec 2026), query cache off. All `03_validation.sql` checks passed. Clean, train and test row counts are the same as Vertica and Kinetica at every size.

  | Rows | 1M | 3M | ~10M |
  | --- | ---: | ---: | ---: |
  | Raw | 1,000,207 | 3,000,203 | 10,906,858 |
  | Clean | 970,860 | 2,912,598 | 10,587,159 |
  | Train | 776,839 | 2,329,711 | 8,470,719 |
  | Test | 194,021 | 582,887 | 2,116,440 |

  | Median (s), client side | 1M | 3M | ~10M | 3M to ~10M |
  | --- | ---: | ---: | ---: | ---: |
  | Load (Parquet, includes upload) | 38.30 | 93.74 | 252.28 | 2.7x |
  | Clean | 5.73 | 6.84 | 7.39 | 1.1x |
  | K-means (k = 8) | 99.84 | 122.73 | 162.81 | 1.3x |
  | Features | 14.64 | 10.25 | 10.24 | 1.0x |
  | LR train | 39.41 | 26.73 | 45.18 | 1.7x |
  | RF train | 174.08 | 306.52 | 430.69 | 1.4x |
  | LR predict | 3.83 | 3.77 | 3.89 | 1.0x |
  | RF predict | 3.69 | 3.57 | 3.44 | 1.0x |
  | **Total** | **379.52** | **574.15** | **915.92** | **1.6x** |

  | Model | Metric | 1M | 3M | ~10M |
  | --- | --- | ---: | ---: | ---: |
  | Linear regression | RMSE | 3.3479 | 3.3274 | 3.3368 |
  | | MAE | 1.8878 | 1.8964 | 1.9010 |
  | | R² | 0.8898 | 0.8906 | 0.8904 |
  | Random forest | RMSE | 3.3763 | 3.3296 | 3.3462 |
  | | MAE | 1.8977 | 1.8895 | 1.9005 |
  | | R² | 0.8879 | 0.8904 | 0.8898 |
  | Baseline (train mean) | RMSE | 10.0845 | 10.0578 | 10.0812 |

  | K-means (last model of each size) | 1M | 3M | ~10M |
  | --- | ---: | ---: | ---: |
  | WCSS (standardized coordinates) | 399,885 | 1,240,084 | 4,513,709 |
  | Davies-Bouldin | 0.7832 | 0.8821 | 0.8541 |

- **Demo app:** live prediction works against the ~10M models (`bigquery_km_l`, `bigquery_lr_l`, `bigquery_rf_l`), also with billing disabled again.

## Findings

- **SQL stages and prediction barely grow with the data.** From 1M to ~10M (10.9x rows) cleaning goes from 5.7 to 7.4 s, and features and prediction do not get slower. The work itself does grow: cleaning uses 13, 41 and 121 slot-seconds. BigQuery spreads it over more workers.
- **Small data is expensive in time.** `CREATE MODEL` time grows much less than the data, which points to a large fixed cost, so 1M training is slow compared with the local systems.
- **Load is mostly upload.** At ~10M the median is 252 s on the client, but about 31 s on BigQuery's side.
- **The first 1M random forest run was an outlier:** 1,072.7 s in the warm-up, then 207.5, 173.0 and 174.1 s. The warm-up is not part of the median.

## Cost

- 1M, and 3M up to the features stage, ran in the free Sandbox. The first 3M training attempt then stopped with a storage quota error (10 GiB). Its 4 rows have `status = error` in the CSV and are excluded.
- A billing account was linked to finish 3M training and all of ~10M. Estimated cost is about 4 USD at list price before tax. Billing is disabled again (checked 26 Dec).

## BigQuery limitations found

- K-means and random forest have no seed parameter, so metrics change slightly between runs. The train/test split itself is fixed (seed 42).
- `CENTROID_ID` starts at 1; the pipeline subtracts 1 so that clusters are 0-7 as in the other systems.
- BigQuery ML splits the training data by default; `data_split_method = 'NO_SPLIT'` is set because the split already exists in `split_set`.
- The `dbms_version` column in the CSV says "BigQuery Sandbox (US)" for every run, including those made with billing linked.

## Notes for the comparison

- **Parameters:** same 18 inputs, K-means k = 8 with at most 20 iterations, random forest 10 trees, depth 6, 80 % sample. Other random forest settings are BigQuery ML defaults.
- **Timing scope:** train and predict read `trip_features` and filter `split_set` inside the measured query. In Vertica the train / test tables are created before the timers start.
- **Hardware:** cloud, not the shared benchmark machine. Times are shown separately and are not a one-to-one comparison with Vertica and Kinetica.

## Next

- All required 1M / 3M / ~10M measurements are done.
- Merge the BigQuery section into the final report.
