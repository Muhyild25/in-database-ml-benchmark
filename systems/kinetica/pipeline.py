r"""
Kinetica uctan uca is akisi (Gereksinim 2.3), ortak SQL ve ortak olcum araciyla.

  load     : CSV -> raw_trips                          (Python API, yalnizca 13 kolon, KN-1)
  clean    : common/sql/kinetica/01_clean_trips.sql    -> clean_trips
  cluster  : K-means UDF                               -> trip_zones, zone_centroids
  features : common/sql/kinetica/02_trip_features.sql  -> zone_hour_speed, trip_features
  validate : common/sql/kinetica/03_validation.sql     (olcum degil, kontrol)
  train    : LR ve RF UDF (scikit-learn)               -> model_registry
  predict  : LR ve RF UDF                              -> predictions
  evaluate : common/sql/kinetica/04_metrics.sql        -> RMSE, MAE, R2 (+ baseline)

Her olculen asama benchmark/runner.py ile 1 isinma + 3 tekrar calisir (7.4).
Sonuclar: benchmark/results/benchmark_results_kinetica.csv
Ozet log: benchmark/results/kinetica_pipeline_last.txt

Kullanim (repo kokunden):
  python systems\kinetica\pipeline.py --setup                 # ilk kez: scikit-learn kur
  python systems\kinetica\pipeline.py --size 1 --csv C:\vtys\kinetica\data\raw_trips_S_1M.csv
  python systems\kinetica\pipeline.py --size 1 --stages clean,cluster --repeats 0   # hizli deneme
"""
import argparse
import json
import sys
import time
import traceback
from datetime import datetime
from pathlib import Path

import pandas as pd
import gpudb

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kinetica_common as kc  # noqa: E402

sys.path.insert(0, str(kc.REPO))
from benchmark.runner import log_result, run_benchmark  # noqa: E402

SYSTEM = "kinetica"
ALL_STAGES = ["load", "clean", "cluster", "features", "validate", "train", "predict", "evaluate"]
SIZE_LETTER = {1: "s", 2: "m", 3: "l"}

RAW_COLUMNS = [
    "trip_id", "tpep_pickup_datetime", "tpep_dropoff_datetime", "passenger_count",
    "trip_distance", "pickup_longitude", "pickup_latitude", "ratecode_id",
    "dropoff_longitude", "dropoff_latitude", "fare_amount", "split_set", "size_bucket",
]
RAW_DDL = """
CREATE TABLE raw_trips (
    trip_id               BIGINT     NOT NULL,
    tpep_pickup_datetime  DATETIME   NOT NULL,
    tpep_dropoff_datetime DATETIME   NOT NULL,
    passenger_count       INT,
    trip_distance         DOUBLE,
    pickup_longitude      DOUBLE,
    pickup_latitude       DOUBLE,
    ratecode_id           INT,
    dropoff_longitude     DOUBLE,
    dropoff_latitude      DOUBLE,
    fare_amount           DOUBLE,
    split_set             VARCHAR(8) NOT NULL,
    size_bucket           INT        NOT NULL,
    SHARD_KEY (trip_id)
)"""

# trip_features'taki model girdileri (trip_id, hedef ve etiketler haric)
FEATURES = [
    "pickup_lat", "pickup_lon", "dropoff_lat", "dropoff_lon",
    "haversine_km", "manhattan_km", "bearing_deg",
    "pickup_hour", "pickup_dow", "is_weekend", "is_rush_hour",
    "is_jfk", "is_lga", "is_ewr", "passenger_count",
    "pickup_cluster", "dropoff_cluster", "zone_hour_avg_speed_kmh",
]
MODELS = {  # Gereksinim 7.3, PR #4 ile guncellendi
    "lr": ("linear_regression", {"fit_intercept": True}),
    "rf": ("random_forest", {"n_estimators": 10, "max_depth": 6, "max_samples": 0.8,
                             "seed": 42, "n_jobs": -1}),
}
KMEANS = {"k": "8", "max_iter": "20", "seed": "42"}

LOG_LINES = []


def log(*a):
    s = " ".join(str(x) for x in a)
    print(s, flush=True)
    LOG_LINES.append(s)


def sized_csv(csv_path, size):
    """Yalnizca size_bucket <= size satirlarini iceren CSV'nin yolunu dondurur.

    Vertica ile ayni kural: suzme yuklemeden ONCE yapilir, olculen sureye dahil DEGILDIR.
    Dosyada fazla satir yoksa (ornegin raw_trips_S_1M.csv) dosyanin kendisi kullanilir.
    """
    src = Path(csv_path)
    if size == 3:
        return src

    def bucket(line):
        return int(line.rstrip().rsplit(b",", 1)[1])

    with open(src, "rb") as f:
        header = f.readline()
        if header.rstrip().rsplit(b",", 1)[-1] != b"size_bucket":
            raise ValueError(f"{src}: son kolon size_bucket olmali")
        if all(bucket(line) <= size for line in f if line.strip()):
            return src

    out = src.with_name(f"{src.stem}_size{size}.csv")
    if out.exists() and out.stat().st_mtime >= src.stat().st_mtime:
        return out
    log(f"CSV suzuluyor (size_bucket <= {size}): {out}")
    tmp = out.with_suffix(".tmp")
    with open(src, "rb") as f, open(tmp, "wb") as g:
        g.write(f.readline())
        g.writelines(line for line in f if line.strip() and bucket(line) <= size)
    tmp.replace(out)
    return out


class Pipeline:
    def __init__(self, db, size, csv_path, warmup, repeats, models=None):
        self.models = models or list(MODELS)
        self.db, self.size, self.csv = db, size, csv_path
        self.warmup, self.repeats = warmup, repeats
        self.letter = SIZE_LETTER[size]
        self.version = kc.version(db)
        self.last = {}  # son calistirmanin ek bilgileri (UDF sonuclari vb.)

    # ---------------------------------------------------------- olcum sarmali
    def bench(self, stage, fn, model_id="", model_type="", notes=""):
        errors, runs = [], []

        def wrapped():
            t = time.perf_counter()
            try:
                meta = fn()
                runs.append((round(time.perf_counter() - t, 3), meta))
                return meta
            except Exception:
                errors.append(traceback.format_exc())
                raise

        summary = run_benchmark(wrapped, system=SYSTEM, dbms_version=self.version,
                                size_bucket=self.size, stage=stage, model_id=model_id,
                                model_type=model_type, warmup=self.warmup,
                                repeats=self.repeats, notes=notes)
        if errors:
            raise RuntimeError(f"[{stage} {model_id}] hata:\n{errors[-1]}")
        med = summary["median_sec"]
        log(f"  {stage:9s} {model_id:16s} medyan {med if med is not None else '-'} s "
            f"| isinma {[r[0] for r in runs[:self.warmup]]} | tekrarlar {summary['times']} "
            f"| {runs[-1][1] if runs else {}}")
        return summary

    # ---------------------------------------------------------- asamalar
    def load(self):
        db = self.db
        kc.drop(db, "raw_trips")
        kc.sql(db, RAW_DDL, "raw_trips DDL")
        table = gpudb.GPUdbTable(name="raw_trips", db=db)
        read_s = ins_s = 0.0
        rows = 0
        reader = pd.read_csv(self.csv, usecols=RAW_COLUMNS, chunksize=500_000,
                             dtype={"split_set": "string", "tpep_pickup_datetime": "string",
                                    "tpep_dropoff_datetime": "string"})
        while True:
            t = time.perf_counter()
            try:
                df = next(reader)[RAW_COLUMNS]
            except StopIteration:
                break
            read_s += time.perf_counter() - t
            t = time.perf_counter()
            if len(df):
                table.insert_df(df, batch_size=50_000)
            ins_s += time.perf_counter() - t
            rows += len(df)
        self.last["load"] = f"read_s={read_s:.2f}; insert_s={ins_s:.2f}"
        return {"rows_processed": kc.count(db, "raw_trips")}

    def clean(self):
        kc.run_sql_file(self.db, "01_clean_trips.sql")
        return {"rows_processed": kc.count(self.db, "clean_trips")}

    def cluster(self):
        db = self.db
        kc.drop(db, "trip_zones", "zone_centroids", "zone_centroids_stage")
        kc.sql(db, """CREATE TABLE trip_zones (
            trip_id BIGINT NOT NULL, pickup_cluster INT NOT NULL, dropoff_cluster INT NOT NULL,
            SHARD_KEY (trip_id))""")
        # UDF replicated tabloya yazamaz (E/Eepc:187): once normal ara tablo, sonra aktarim
        for ddl in ("CREATE TABLE zone_centroids_stage", "CREATE REPLICATED TABLE zone_centroids"):
            kc.sql(db, ddl + " (cluster_id INT NOT NULL, center_lat DOUBLE, center_lon DOUBLE)")
        res = kc.run_udf(db, kc.PROC_KMEANS, inputs=["clean_trips"],
                         outputs=["trip_zones", "zone_centroids_stage"], params=KMEANS,
                         input_columns={"clean_trips": ["trip_id", "pickup_lat", "pickup_lon",
                                                        "dropoff_lat", "dropoff_lon", "split_set"]})
        kc.sql(db, """INSERT INTO zone_centroids (cluster_id, center_lat, center_lon)
                      SELECT cluster_id, center_lat, center_lon FROM zone_centroids_stage""")
        kc.drop(db, "zone_centroids_stage")
        self.last["cluster"] = res
        return {"rows_processed": kc.count(db, "trip_zones"),
                "wcss": kc.seg_sum(res, "_wcss"),
                "davies_bouldin": kc.seg_sum(res, "_davies_bouldin")}

    def features(self):
        kc.run_sql_file(self.db, "02_trip_features.sql")
        return {"rows_processed": kc.count(self.db, "trip_features")}

    def validate(self):
        rows = kc.run_sql_file(self.db, "03_validation.sql")
        bad = [r for r in rows if str(r.get("beklenen")) == "0" and float(r.get("deger") or 0) != 0]
        out = kc.RESULTS_DIR / f"kinetica_validation_{self.letter}.csv"
        kc.RESULTS_DIR.mkdir(parents=True, exist_ok=True)
        pd.DataFrame(rows).to_csv(out, index=False)
        for r in rows:
            flag = "" if str(r.get("beklenen")) != "0" else ("OK" if float(r["deger"] or 0) == 0 else "HATA")
            log(f"  {r['kontrol']:40s} {r['deger']:>10} {flag}")
        clean_n = next((int(float(r["deger"])) for r in rows if r["kontrol"].startswith("3b_")), None)
        if self.size == 1:
            log(f"  1M icin beklenen temiz satir 970860 -> Kinetica {clean_n} "
                f"{'AYNI' if clean_n == 970860 else 'FARKLI'}")
        log(f"  Dogrulama: {'GECTI' if not bad else f'{len(bad)} kontrol KALDI'} ({out.name})")

    def model_id(self, key):
        return f"kinetica_{key}_{self.letter}"

    def regress_params(self, key, phase):
        algo, hp = MODELS[key]
        return {"phase": phase, "algorithm": algo, "model_id": self.model_id(key),
                "features": ",".join(FEATURES), "hyperparams": json.dumps(hp)}

    def train(self, key):
        cols = ["trip_id", "fare_amount", "split_set"] + FEATURES
        res = kc.run_udf(self.db, kc.PROC_REGRESS, inputs=["trip_features"],
                         params=self.regress_params(key, "train"),
                         input_columns={"trip_features": cols})
        self.last[f"train_{key}"] = res
        return {"rows_processed": int(kc.seg_sum(res, "_train_rows"))}

    def predict(self, key):
        db, mid = self.db, self.model_id(key)
        stage = f"predictions_stage_{key}"
        kc.drop(db, stage)
        kc.sql(db, f"""CREATE TABLE {stage} (trip_id BIGINT NOT NULL, predicted_value DOUBLE,
                       actual_value DOUBLE, SHARD_KEY (trip_id))""")
        cols = ["trip_id", "fare_amount", "split_set"] + FEATURES
        res = kc.run_udf(db, kc.PROC_REGRESS, inputs=["trip_features"], outputs=[stage],
                         params=self.regress_params(key, "predict"),
                         input_columns={"trip_features": cols})
        kc.sql(db, f"DELETE FROM predictions WHERE model_id = '{mid}'")
        kc.sql(db, f"""INSERT INTO predictions (trip_id, model_id, predicted_value, actual_value)
                       SELECT trip_id, '{mid}', predicted_value, actual_value FROM {stage}""")
        kc.drop(db, stage)
        self.last[f"predict_{key}"] = res
        return {"rows_processed": int(kc.seg_sum(res, "_test_rows"))}

    def evaluate(self, model_id):
        rows = kc.run_sql_file(self.db, "04_metrics.sql")
        for x in rows:  # DECIMAL sonuclar metin gelebilir
            x.update({k: float(x[k]) for k in ("rmse", "mae", "r2")})
        self.last["metrics"] = rows
        r = next(x for x in rows if x["model_id"] == model_id)
        return {"rows_processed": int(r["n"]), "rmse": r["rmse"], "mae": r["mae"], "r2": r["r2"]}

    # ---------------------------------------------------------- yardimci tablolar
    def ensure_tables(self):
        db = self.db
        if not db.has_table(table_name="predictions")["table_exists"]:
            kc.sql(db, """CREATE TABLE predictions (
                trip_id BIGINT NOT NULL, model_id VARCHAR(32) NOT NULL,
                predicted_value DOUBLE, actual_value DOUBLE, SHARD_KEY (trip_id))""")
        if not db.has_table(table_name="model_registry")["table_exists"]:
            kc.sql(db, """CREATE REPLICATED TABLE model_registry (
                model_id VARCHAR(32) NOT NULL, dbms VARCHAR(16), algorithm VARCHAR(32),
                target VARCHAR(16), size_bucket INT, hyperparams VARCHAR(256),
                train_rows BIGINT, trained_at DATETIME, dbms_version VARCHAR(64))""")

    def register_model(self, key, train_rows):
        algo, hp = MODELS[key]
        mid = self.model_id(key)
        kc.sql(self.db, f"DELETE FROM model_registry WHERE model_id = '{mid}'")
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        kc.sql(self.db, f"""INSERT INTO model_registry VALUES ('{mid}', 'kinetica', '{algo}',
            'fare_amount', {self.size}, '{json.dumps(hp)}', {train_rows}, '{now}',
            '{self.version}')""")

    # ---------------------------------------------------------- calistir
    def run(self, stages):
        log(f"Kinetica {self.version} | boyut {self.letter.upper()} | CSV {self.csv} | "
            f"isinma {self.warmup} + tekrar {self.repeats}")
        self.ensure_tables()
        if "load" in stages:
            self.csv = sized_csv(self.csv, self.size)
            self.bench("load", self.load, notes="python insert_df, 13 kolon")
            log(f"    {self.last.get('load')}")
        if "clean" in stages:
            self.bench("clean", self.clean, notes="common/sql/kinetica/01")
        if "cluster" in stages:
            self.bench("cluster", self.cluster, model_id=f"kinetica_km_{self.letter}",
                       model_type="kmeans", notes=f"UDF scikit-learn KMeans k={KMEANS['k']}")
            log(f"    UDF: {self.last.get('cluster')}")
        if "features" in stages:
            self.bench("features", self.features, notes="common/sql/kinetica/02")
        if "validate" in stages:
            log("Dogrulama (03_validation.sql):")
            self.validate()
        for key in self.models:
            mid, (algo, _) = self.model_id(key), MODELS[key]
            if "train" in stages:
                s = self.bench("train", lambda k=key: self.train(k), model_id=mid, model_type=algo,
                               notes="UDF scikit-learn")
                self.register_model(key, int(kc.seg_sum(self.last[f"train_{key}"], "_train_rows")))
                log(f"    UDF: {self.last.get(f'train_{key}')}")
            if "predict" in stages:
                self.bench("predict", lambda k=key: self.predict(k), model_id=mid,
                           model_type=algo, notes="UDF + INSERT predictions")
        if "evaluate" in stages:
            for key in self.models:
                mid, (algo, _) = self.model_id(key), MODELS[key]
                self.bench("evaluate", lambda m=mid: self.evaluate(m), model_id=mid,
                           model_type=algo, notes="common/sql/kinetica/04")
            log("Metrikler (04_metrics.sql):")
            for r in self.last.get("metrics", []):
                log(f"  {r['model_id']:18s} n={r['n']}  RMSE={r['rmse']:.4f}  "
                    f"MAE={r['mae']:.4f}  R2={r['r2']:.4f}")
            base = next((r for r in self.last.get("metrics", [])
                         if r["model_id"] == "baseline_mean"), None)
            if base:
                log_result({"system": SYSTEM, "dbms_version": self.version,
                            "size_bucket": self.size, "stage": "evaluate",
                            "model_id": "baseline_mean", "model_type": "baseline",
                            "iteration": 0, "is_warmup": False, "elapsed_sec": "",
                            "rows_processed": base["n"], "rmse": base["rmse"],
                            "mae": base["mae"], "r2": base["r2"], "notes": "NFR-07"})
                for r in self.last["metrics"]:
                    if r["model_id"] != "baseline_mean":
                        ok = r["rmse"] < base["rmse"]
                        log(f"  NFR-07 {r['model_id']}: {'GECTI' if ok else 'KALDI'}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--size", type=int, default=1, choices=[1, 2, 3])
    ap.add_argument("--csv", default=None, help="raw_trips_kinetica.csv ya da raw_trips_S_1M.csv")
    ap.add_argument("--stages", default=",".join(ALL_STAGES))
    ap.add_argument("--models", default=",".join(MODELS), help="lr,rf ya da yalnizca biri")
    ap.add_argument("--warmup", type=int, default=1)
    ap.add_argument("--repeats", type=int, default=3)
    ap.add_argument("--setup", action="store_true", help="UDF ortami + scikit-learn kur, cik")
    args = ap.parse_args()

    db = kc.connect()
    if args.setup:
        kc.setup_environment(db, log)
        kc.register_proc(db, kc.PROC_KMEANS, "udf_kmeans.py")
        kc.register_proc(db, kc.PROC_REGRESS, "udf_regress.py")
        log("UDF'ler kaydedildi: kin_kmeans, kin_regress")
        return

    stages = [s.strip() for s in args.stages.split(",") if s.strip()]
    unknown = set(stages) - set(ALL_STAGES)
    if unknown:
        raise SystemExit(f"Bilinmeyen asama: {unknown}")
    models = [m.strip() for m in args.models.split(",") if m.strip()]
    if not models or set(models) - set(MODELS):
        raise SystemExit(f"Bilinmeyen model: {args.models}")
    csv = args.csv
    if "load" in stages and not csv:
        cands = [kc.REPO / "data" / "prepared" / "raw_trips_kinetica.csv",
                 kc.REPO / "data" / "prepared" / "raw_trips_S_1M.csv",
                 Path(r"C:\vtys\kinetica\data\raw_trips_S_1M.csv")]
        csv = next((str(c) for c in cands if c.exists()), None)
        if not csv:
            raise SystemExit("CSV bulunamadi, --csv ile verin.")
    # UDF kodu her calistirmada guncel kaydedilir
    kc.register_proc(db, kc.PROC_KMEANS, "udf_kmeans.py")
    kc.register_proc(db, kc.PROC_REGRESS, "udf_regress.py")
    Pipeline(db, args.size, csv, args.warmup, args.repeats, models).run(stages)


if __name__ == "__main__":
    try:
        main()
        log("BITTI")
    except SystemExit:
        raise
    except Exception:
        log("HATA:\n" + traceback.format_exc())
        sys.exit(1)
    finally:
        kc.RESULTS_DIR.mkdir(parents=True, exist_ok=True)
        (kc.RESULTS_DIR / "kinetica_pipeline_last.txt").write_text(
            "\n".join(LOG_LINES) + "\n", encoding="utf-8")
