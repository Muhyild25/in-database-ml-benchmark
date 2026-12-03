# Data

Datasets are not stored in this repository. Everything in this folder except this file is ignored by git.

## Raw data

- File: `yellow_tripdata_2016-01.csv` (1.71 GB, ~10.9M rows, 19 columns)
- Source: NYC TLC Trip Record Data, Kaggle copy: https://www.kaggle.com/datasets/elemento/nyc-yellow-taxi-trip-data
- License: U.S. Government Works (public)

## Shared dataset

`prep/` produces the dataset every system uses, with three added columns:

| Column | Meaning |
| --- | --- |
| `trip_id` | Fixed unique id for each trip |
| `split_set` | `train` (80%) or `test` (20%), deterministic with seed 42 |
| `size_bucket` | Subset the row belongs to: 1M, 3M or ~10M |

Output formats: CSV (Vertica, Kinetica) and Parquet (BigQuery).
