import os
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

# --- AYARLAR (Repo yapısına uygun) ---
INPUT_CSV = os.path.join("data", "yellow_tripdata_2016-01.csv")
OUTPUT_DIR = os.path.join("data", "prepared")
CHUNK_SIZE = 500_000
SEED = 42

TOTAL_EST_ROWS = 10_906_858
P_S = 1_000_000 / TOTAL_EST_ROWS   # ~%9.17 -> size_bucket = 1
P_M = 3_000_000 / TOTAL_EST_ROWS   # ~%27.51 -> size_bucket <= 2

RENAME_MAP = {
    "VendorID": "vendor_id",
    "RatecodeID": "ratecode_id",
}

DATETIME_COLS = [
    "tpep_pickup_datetime",
    "tpep_dropoff_datetime",
]

KINETICA_COLS = [
    "trip_id",
    "tpep_pickup_datetime",
    "tpep_dropoff_datetime",
    "passenger_count",
    "trip_distance",
    "pickup_longitude",
    "pickup_latitude",
    "ratecode_id",
    "dropoff_longitude",
    "dropoff_latitude",
    "fare_amount",
    "split_set",
    "size_bucket",
]


def main():
    if not os.path.exists(INPUT_CSV):
        raise FileNotFoundError(f"Ham veri bulunamadı: {os.path.abspath(INPUT_CSV)}")

    os.makedirs(OUTPUT_DIR, exist_ok=True)

    full_csv_path = os.path.join(OUTPUT_DIR, "raw_trips_full.csv")
    kinetica_csv_path = os.path.join(OUTPUT_DIR, "raw_trips_kinetica.csv")
    parquet_path = os.path.join(OUTPUT_DIR, "raw_trips_full.parquet")
    sample_1m_csv_path = os.path.join(OUTPUT_DIR, "raw_trips_S_1M.csv")

    rng = np.random.default_rng(SEED)
    current_id = 1
    parquet_writer = None
    first_chunk = True

    total_rows = 0
    count_s = 0
    count_m = 0
    count_train = 0

    print(f"İşlem başlıyor: {INPUT_CSV}")

    reader = pd.read_csv(
        INPUT_CSV,
        chunksize=CHUNK_SIZE,
        parse_dates=DATETIME_COLS,
    )

    for i, chunk in enumerate(reader):
        n = len(chunk)

        # 1. Kolon adlarını snake_case yap
        chunk = chunk.rename(columns=RENAME_MAP)
        chunk.columns = [c.strip().lower() for c in chunk.columns]

        # BigQuery Parquet uyumluluğu için mikrosaniye hassasiyeti
        for col in DATETIME_COLS:
            chunk[col] = chunk[col].astype("datetime64[us]")

        # 2. Benzersiz trip_id
        chunk.insert(0, "trip_id", np.arange(current_id, current_id + n, dtype=np.int64))
        current_id += n

        # 3. Deterministik split_set (%80 train / %20 test)
        r_split = rng.random(n)
        chunk["split_set"] = np.where(r_split < 0.8, "train", "test")

        # 4. Deterministik size_bucket (1: S ~1M, 2: M ~3M, 3: L Tümü)
        r_size = rng.random(n)
        chunk["size_bucket"] = np.where(r_size < P_S, 1, np.where(r_size < P_M, 2, 3)).astype(np.int16)

        total_rows += n
        count_s += int((chunk["size_bucket"] == 1).sum())
        count_m += int((chunk["size_bucket"] <= 2).sum())
        count_train += int((chunk["split_set"] == "train").sum())

        mode = "w" if first_chunk else "a"
        chunk.to_csv(full_csv_path, mode=mode, header=first_chunk, index=False)
        chunk[KINETICA_COLS].to_csv(kinetica_csv_path, mode=mode, header=first_chunk, index=False)

        s_chunk = chunk[chunk["size_bucket"] == 1]
        s_chunk.to_csv(sample_1m_csv_path, mode=mode, header=first_chunk, index=False)

        table = pa.Table.from_pandas(chunk, preserve_index=False)
        if parquet_writer is None:
            parquet_writer = pq.ParquetWriter(parquet_path, table.schema, compression="snappy")
        parquet_writer.write_table(table)

        first_chunk = False
        print(f"Parça {i+1} tamamlandı | Toplam satır: {total_rows:,}")

    if parquet_writer is not None:
        parquet_writer.close()

    print("\n--- TAMAMLANDI ---")
    print(f"Toplam satır (L) : {total_rows:,}")
    print(f"Boyut S (<=1)    : {count_s:,}")
    print(f"Boyut M (<=2)    : {count_m:,}")
    print(f"Train oranı      : %{count_train / total_rows * 100:.2f}")
    print(f"Çıktı klasörü    : {os.path.abspath(OUTPUT_DIR)}")


if __name__ == "__main__":
    main()