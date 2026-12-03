# Shared dataset preparation

Owner: Muhammed

Builds the dataset every system uses from the raw CSV, so all three systems work on exactly the same rows.

- Adds `trip_id`, `split_set` (80/20, seed 42) and `size_bucket` (1M / 3M / ~10M)
- Writes CSV (Vertica, Kinetica) and Parquet (BigQuery) into `data/`
