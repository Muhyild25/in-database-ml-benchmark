"""Build a small test sample (first 100k rows, 10 columns) as Parquet for BigQuery."""
from pathlib import Path

import numpy as np
import pandas as pd

SRC = Path.home() / "Downloads" / "yellow_tripdata_2016-01.csv"
OUT = Path("sample_100k.parquet")
N_ROWS = 100_000

COLUMNS = [
    "tpep_pickup_datetime", "tpep_dropoff_datetime", "passenger_count",
    "trip_distance", "pickup_longitude", "pickup_latitude", "RatecodeID",
    "dropoff_longitude", "dropoff_latitude", "fare_amount",
]

df = pd.read_csv(
    SRC,
    usecols=COLUMNS,
    nrows=N_ROWS,
    parse_dates=["tpep_pickup_datetime", "tpep_dropoff_datetime"],
)
df = df[COLUMNS]

# Temporary ids and split for this test; the shared dataset will replace them.
df.insert(0, "trip_id", np.arange(1, len(df) + 1, dtype="int64"))
rng = np.random.default_rng(42)
df["split_set"] = np.where(rng.random(len(df)) < 0.8, "train", "test")

df.to_parquet(OUT, index=False)

print(f"rows: {len(df):,} | columns: {df.shape[1]}")
print(f"file: {OUT} ({OUT.stat().st_size / 1e6:.1f} MB)")
print(df["split_set"].value_counts().to_string())
print(df.dtypes.to_string())
