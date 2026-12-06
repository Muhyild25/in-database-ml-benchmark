r"""
Vertica uctan uca is akisi, ortak SQL ve ortak olcum araciyla.

  load     : CSV -> raw_trips                         (COPY FROM LOCAL)
  clean    : common/sql/vertica/01_clean_trips.sql    -> clean_trips
  cluster  : Vertica KMEANS + APPLY_KMEANS            -> trip_zones (binis+inis, standartlastirilmis)
  features : common/sql/vertica/02_trip_features.sql  -> zone_hour_speed, trip_features
  validate : common/sql/vertica/03_validation.sql     (kontrol)
  train    : LINEAR_REG ve RF_REGRESSOR               -> vertica_<lr|rf>_<s|m|l>
  predict  : PREDICT_LINEAR_REG / PREDICT_RF_REGRESSOR -> predictions
  evaluate : common/sql/vertica/04_metrics.sql        -> RMSE, MAE, R2

Kullanim (repo kokunden):
  python systems\vertica\pipeline.py --size 1 --csv data\prepared\raw_trips_S_1M.csv
  python systems\vertica\pipeline.py --size 1 --stages clean,cluster --repeats 0
"""
import argparse
import sys
import traceback
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import vertica_common as vc  # noqa: E402

sys.path.insert(0, str(vc.REPO))
from benchmark.runner import log_result, run_benchmark  # noqa: E402

SYSTEM = "vertica"
ALL_STAGES = ["load", "clean", "cluster", "features", "validate", "train", "predict", "evaluate"]
SIZE_LETTER = {1: "s", 2: "m", 3: "l"}

RAW_DDL = """
CREATE TABLE raw_trips (
    trip_id               BIGINT     NOT NULL PRIMARY KEY,
    vendor_id             INT,
    tpep_pickup_datetime  TIMESTAMP  NOT NULL,
    tpep_dropoff_datetime TIMESTAMP  NOT NULL,
    passenger_count       INT,
    trip_distance         DOUBLE PRECISION,
    pickup_longitude      DOUBLE PRECISION,
    pickup_latitude       DOUBLE PRECISION,
    ratecode_id           INT,
    store_and_fwd_flag    VARCHAR(4),
    dropoff_longitude     DOUBLE PRECISION,
    dropoff_latitude      DOUBLE PRECISION,
    payment_type          INT,
    fare_amount           DOUBLE PRECISION,
    extra                 DOUBLE PRECISION,
    mta_tax               DOUBLE PRECISION,
    tip_amount            DOUBLE PRECISION,
    tolls_amount          DOUBLE PRECISION,
    improvement_surcharge DOUBLE PRECISION,
    total_amount          DOUBLE PRECISION,
    split_set             VARCHAR(8) NOT NULL,
    size_bucket           INT        NOT NULL
)
ORDER BY size_bucket, split_set, tpep_pickup_datetime
SEGMENTED BY HASH(trip_id) ALL NODES
"""

FEATURES = (
    "pickup_lat, pickup_lon, dropoff_lat, dropoff_lon, "
    "haversine_km, manhattan_km, bearing_deg, "
    "pickup_hour, pickup_dow, is_weekend, is_rush_hour, "
    "is_jfk, is_lga, is_ewr, passenger_count, "
    "pickup_cluster, dropoff_cluster, zone_hour_avg_speed_kmh"
)


class Pipeline:
    def __init__(self, conn, size, csv_path, warmup, repeats):
        self.conn = conn
        self.size = size
        self.sz = SIZE_LETTER[size]
        self.csv_path = csv_path
        self.warmup = warmup
        self.repeats = repeats
        self.ver = vc.version(conn)
        self.lr_id = f"vertica_lr_{self.sz}"
        self.rf_id = f"vertica_rf_{self.sz}"
        self.km_id = f"vertica_kmeans_{self.sz}"

    def _bench(self, stage, fn, model_id="", model_type="", notes=""):
        return run_benchmark(
            fn,
            system=SYSTEM,
            dbms_version=self.ver,
            size_bucket=self.size,
            stage=stage,
            model_id=model_id,
            model_type=model_type,
            warmup=self.warmup,
            repeats=self.repeats,
            notes=notes,
        )

    def stage_load(self):
        def run():
            vc.drop(self.conn, "raw_trips")
            vc.sql(self.conn, RAW_DDL)
            vc.sql(
                self.conn,
                f"COPY raw_trips FROM LOCAL '{self.csv_path}' DELIMITER ',' SKIP 1 "
                "REJECTED DATA '/tmp/vertica_rejected.txt' EXCEPTIONS '/tmp/vertica_exceptions.txt'",
            )
            return {"rows_processed": vc.count(self.conn, "raw_trips")}

        self._bench("load", run)

    def stage_clean(self):
        def run():
            vc.run_sql_file(self.conn, "01_clean_trips.sql")
            return {"rows_processed": vc.count(self.conn, "clean_trips")}

        self._bench("clean", run)

    def stage_cluster(self):
        def run():
            vc.drop(self.conn, "v_coord_stats", "v_train_coords_scaled", "trip_zones")
            vc.sql(self.conn, f"DROP MODEL IF EXISTS {self.km_id}")

            # 1) Binis + inis koordinatlarindan ortalama ve standart sapma (yalnizca train)
            vc.sql(
                self.conn,
                "CREATE TABLE v_coord_stats AS "
                "SELECT AVG(lat) AS mean_lat, STDDEV_POP(lat) AS std_lat, "
                "AVG(lon) AS mean_lon, STDDEV_POP(lon) AS std_lon "
                "FROM ("
                "  SELECT pickup_lat AS lat, pickup_lon AS lon FROM clean_trips WHERE split_set = 'train' "
                "  UNION ALL "
                "  SELECT dropoff_lat AS lat, dropoff_lon AS lon FROM clean_trips WHERE split_set = 'train'"
                ") u",
            )

            # 2) Standartlastirilmis (z-score) egitim koordinatlari
            vc.sql(
                self.conn,
                "CREATE TABLE v_train_coords_scaled AS "
                "SELECT (u.lat - s.mean_lat) / NULLIF(s.std_lat, 0) AS lat_z, "
                "       (u.lon - s.mean_lon) / NULLIF(s.std_lon, 0) AS lon_z "
                "FROM ("
                "  SELECT pickup_lat AS lat, pickup_lon AS lon FROM clean_trips WHERE split_set = 'train' "
                "  UNION ALL "
                "  SELECT dropoff_lat AS lat, dropoff_lon AS lon FROM clean_trips WHERE split_set = 'train'"
                ") u CROSS JOIN v_coord_stats s",
            )

            # 3) K-means (k=8, 0-indexed) egitimi
            vc.sql(
                self.conn,
                f"SELECT KMEANS('{self.km_id}', 'v_train_coords_scaled', 'lat_z, lon_z', 8 "
                "USING PARAMETERS max_iterations=20)",
            )

            # 4) Ayni olcekleme ile binis ve inis kume ID atamasi
            vc.sql(
                self.conn,
                "CREATE TABLE trip_zones AS "
                "SELECT c.trip_id, "
                f"APPLY_KMEANS((c.pickup_lat - s.mean_lat) / NULLIF(s.std_lat, 0), "
                f"             (c.pickup_lon - s.mean_lon) / NULLIF(s.std_lon, 0) "
                f"             USING PARAMETERS model_name='{self.km_id}') AS pickup_cluster, "
                f"APPLY_KMEANS((c.dropoff_lat - s.mean_lat) / NULLIF(s.std_lat, 0), "
                f"             (c.dropoff_lon - s.mean_lon) / NULLIF(s.std_lon, 0) "
                f"             USING PARAMETERS model_name='{self.km_id}') AS dropoff_cluster "
                "FROM clean_trips c CROSS JOIN v_coord_stats s",
            )
            return {"rows_processed": vc.count(self.conn, "trip_zones")}

        self._bench("cluster", run, model_id=self.km_id, model_type="kmeans")

    def stage_features(self):
        def run():
            vc.run_sql_file(self.conn, "02_trip_features.sql")
            return {"rows_processed": vc.count(self.conn, "trip_features")}

        self._bench("features", run)

    def stage_validate(self):
        rows = vc.run_sql_file(self.conn, "03_validation.sql")
        for r in rows or []:
            print(r)

    def stage_train(self):
        vc.drop(self.conn, "trip_features_train")
        vc.sql(self.conn, "CREATE TABLE trip_features_train AS SELECT * FROM trip_features WHERE split_set = 'train'")
        n_train = vc.count(self.conn, "trip_features_train")

        def train_lr():
            vc.sql(self.conn, f"DROP MODEL IF EXISTS {self.lr_id}")
            vc.sql(self.conn, f"SELECT LINEAR_REG('{self.lr_id}', 'trip_features_train', 'fare_amount', '{FEATURES}')")
            return {"rows_processed": n_train}

        def train_rf():
            vc.sql(self.conn, f"DROP MODEL IF EXISTS {self.rf_id}")
            vc.sql(
                self.conn,
                f"SELECT RF_REGRESSOR('{self.rf_id}', 'trip_features_train', 'fare_amount', '{FEATURES}' "
                "USING PARAMETERS ntree=10, max_depth=6, sampling_size=0.8)",
            )
            return {"rows_processed": n_train}

        self._bench("train", train_lr, model_id=self.lr_id, model_type="linear_regression")
        self._bench("train", train_rf, model_id=self.rf_id, model_type="random_forest")

    def stage_predict(self):
        vc.drop(self.conn, "trip_features_test", "predictions")
        vc.sql(self.conn, "CREATE TABLE trip_features_test AS SELECT * FROM trip_features WHERE split_set = 'test'")
        vc.sql(
            self.conn,
            "CREATE TABLE predictions (trip_id BIGINT, model_id VARCHAR(64), "
            "predicted_value DOUBLE PRECISION, actual_value DOUBLE PRECISION)",
        )
        n_test = vc.count(self.conn, "trip_features_test")

        def pred_lr():
            vc.sql(
                self.conn,
                f"INSERT INTO predictions SELECT trip_id, '{self.lr_id}', "
                f"PREDICT_LINEAR_REG({FEATURES} USING PARAMETERS model_name='{self.lr_id}'), fare_amount "
                "FROM trip_features_test",
            )
            return {"rows_processed": n_test}

        def pred_rf():
            vc.sql(
                self.conn,
                f"INSERT INTO predictions SELECT trip_id, '{self.rf_id}', "
                f"PREDICT_RF_REGRESSOR({FEATURES} USING PARAMETERS model_name='{self.rf_id}'), fare_amount "
                "FROM trip_features_test",
            )
            return {"rows_processed": n_test}

        self._bench("predict", pred_lr, model_id=self.lr_id, model_type="linear_regression")
        self._bench("predict", pred_rf, model_id=self.rf_id, model_type="random_forest")

    def stage_evaluate(self):
        rows = vc.run_sql_file(self.conn, "04_metrics.sql")
        for r in rows or []:
            log_result({
                "system": SYSTEM,
                "dbms_version": self.ver,
                "size_bucket": self.size,
                "stage": "evaluate",
                "model_id": r["model_id"],
                "rmse": r["rmse"],
                "mae": r["mae"],
                "r2": r["r2"],
                "rows_processed": r["n"],
            })


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--size", type=int, default=1, choices=[1, 2, 3])
    p.add_argument("--csv", default="data/prepared/raw_trips_S_1M.csv")
    p.add_argument("--stages", default=",".join(ALL_STAGES))
    p.add_argument("--warmup", type=int, default=1)
    p.add_argument("--repeats", type=int, default=3)
    args = p.parse_args()

    conn = vc.connect()
    pipe = Pipeline(conn, args.size, args.csv, args.warmup, args.repeats)
    for st in [s.strip() for s in args.stages.split(",") if s.strip()]:
        try:
            getattr(pipe, f"stage_{st}")()
        except Exception:
            traceback.print_exc()
            sys.exit(1)
    print(f"Done at {datetime.now().isoformat(timespec='seconds')}")


if __name__ == "__main__":
    main()
