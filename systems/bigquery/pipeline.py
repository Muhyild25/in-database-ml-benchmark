"""BigQuery is akisi: common/sql/bigquery + BigQuery ML, benchmark/runner.py ile olculur.

Asamalar:
  load     : Parquet -> raw_trips (tarih kolonlari DATETIME)
  clean    : common/sql/bigquery/01_clean_trips.sql    -> clean_trips
  cluster  : K-means (k = 8)                           -> trip_zones, zone_centroids
  features : common/sql/bigquery/02_trip_features.sql  -> zone_hour_speed, trip_features
  validate : common/sql/bigquery/03_validation.sql     (olculmez)
  train    : LINEAR_REG / RANDOM_FOREST_REGRESSOR      -> model, model_registry
  predict  : ML.PREDICT                                -> predictions
  evaluate : common/sql/bigquery/04_metrics.sql

Kullanim (depo kok klasorunden):
  python3 systems/bigquery/pipeline.py --size 1 --parquet ~/Downloads/raw_trips_S_1M.parquet --deneme --models lr
  python3 systems/bigquery/pipeline.py --size 1 --parquet ~/Downloads/raw_trips_S_1M.parquet

Ciktilar (benchmark/results/, Git'e eklenmez):
  benchmark_results_bigquery.csv  istemci suresi (runner.py)
  bigquery_job_stats.csv          BigQuery'nin kendi suresi, islenen/faturalanan bayt, slot suresi
"""
import argparse
import csv
import json
import os
import sys
import traceback
from pathlib import Path

from google.cloud import bigquery
from google.cloud.exceptions import NotFound

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from benchmark.runner import RESULTS_DIR, log_result, run_benchmark  # noqa: E402

PROJECT = "vtys-bq-benchmark"
DATASET = "nyc_taxi"
SQL_DIR = ROOT / "common" / "sql" / "bigquery"
VERSION = "BigQuery Sandbox (US)"
SIZE_LETTER = {1: "s", 2: "m", 3: "l"}
ALL_STAGES = ["load", "clean", "cluster", "features", "validate", "train", "predict", "evaluate"]
EXPECTED_CLEAN_1M = 970860

FEATURES = [
    "pickup_lat", "pickup_lon", "dropoff_lat", "dropoff_lon",
    "haversine_km", "manhattan_km", "bearing_deg",
    "pickup_hour", "pickup_dow", "is_weekend", "is_rush_hour",
    "is_jfk", "is_lga", "is_ewr", "passenger_count",
    "pickup_cluster", "dropoff_cluster", "zone_hour_avg_speed_kmh",
]
MODELS = {
    "lr": ("linear_regression", "model_type = 'LINEAR_REG'", {}),
    "rf": ("random_forest",
           "model_type = 'RANDOM_FOREST_REGRESSOR', num_parallel_tree = 10, "
           "max_tree_depth = 6, subsample = 0.8",
           {"num_parallel_tree": 10, "max_tree_depth": 6, "subsample": 0.8}),
}
STAT_COLUMNS = ["system", "size_bucket", "stage", "model_id", "run_no", "is_warmup", "job",
                "job_id", "server_sec", "bytes_processed", "bytes_billed", "slot_ms"]

LOG_LINES = []


def log(*parts):
    line = " ".join(str(p) for p in parts)
    print(line, flush=True)
    LOG_LINES.append(line)


class Pipeline:
    def __init__(self, client, args):
        self.client = client
        self.size = args.size
        self.letter = SIZE_LETTER[args.size]
        self.parquet = os.path.expanduser(args.parquet) if args.parquet else None
        self.models = args.models
        self.warmup, self.repeats = args.warmup, args.repeats
        self.system = "bigquery_deneme" if args.deneme else "bigquery"
        self.max_bytes = args.max_gb * 1e9
        self.billed_total = 0
        self.jobs = []
        self.metrics = []

    def model_id(self, key):
        return f"bigquery_{key}_{self.letter}"

    def table_id(self, name):
        return f"{PROJECT}.{DATASET}.{name}"

    def count(self, name):
        return self.client.get_table(self.table_id(name)).num_rows

    # ---------------------------------------------------------- sorgu calistirma
    def _record(self, job, label):
        self.jobs.append({
            "job": label, "job_id": job.job_id,
            "server_sec": round((job.ended - job.started).total_seconds(), 3),
            "bytes_processed": getattr(job, "total_bytes_processed", None) or 0,
            "bytes_billed": getattr(job, "total_bytes_billed", None) or 0,
            "slot_ms": getattr(job, "slot_millis", None) or 0,
        })
        self.billed_total += self.jobs[-1]["bytes_billed"]

    def sql(self, text, label):
        # Onbellek kapali: acik olsa tekrarlanan SELECT'ler hazir sonuctan doner.
        cfg = bigquery.QueryJobConfig(default_dataset=f"{PROJECT}.{DATASET}",
                                      use_query_cache=False)
        job = self.client.query(text, job_config=cfg)
        rows = [dict(r.items()) for r in job.result()]
        self._record(job, label)
        return rows

    def sql_file(self, name):
        return self.sql((SQL_DIR / name).read_text(encoding="utf-8"), name)

    # ---------------------------------------------------------- olcum sarmali
    def bench(self, stage, fn, model_id="", model_type="", notes=""):
        errors, runs = [], []

        def wrapped():
            if errors:  # hata sonrasi tekrarlar kota harcamasin
                raise RuntimeError("onceki calistirma hata verdi, atlandi")
            self.jobs = []
            try:
                last = sum(j["bytes_billed"] for j in runs[-1]) if runs else 0
                if self.billed_total + last > self.max_bytes:
                    raise RuntimeError(f"--max-gb siniri asilacakti "
                                       f"({self.billed_total / 1e9:.1f} GB harcandi)")
                meta = fn() or {}
            except Exception:
                errors.append(traceback.format_exc())
                raise
            finally:
                runs.append(self.jobs)
            meta.setdefault("bytes_processed", sum(j["bytes_processed"] for j in self.jobs))
            meta.setdefault("slot_ms", sum(j["slot_ms"] for j in self.jobs))
            return meta

        summary = run_benchmark(wrapped, system=self.system, dbms_version=VERSION,
                                size_bucket=self.size, stage=stage, model_id=model_id,
                                model_type=model_type, warmup=self.warmup,
                                repeats=self.repeats, notes=notes)
        self._write_stats(stage, model_id, runs)
        if errors:
            raise RuntimeError(f"[{stage} {model_id}] hata:\n{errors[0]}")
        server = [round(sum(j["server_sec"] for j in r), 2) for r in runs[self.warmup:]]
        billed = sum(j["bytes_billed"] for r in runs for j in r)
        log(f"  {stage:9s} {model_id:16s} medyan {summary['median_sec']} s | "
            f"istemci {summary['times']} | sunucu {server} | faturalanan {billed / 1e9:.2f} GB")
        return summary

    def _write_stats(self, stage, model_id, runs):
        path = RESULTS_DIR / f"{self.system}_job_stats.csv"
        new = not path.exists()
        with open(path, "a", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=STAT_COLUMNS)
            if new:
                w.writeheader()
            for i, jobs in enumerate(runs):
                for j in jobs:
                    w.writerow({"system": self.system, "size_bucket": self.size, "stage": stage,
                                "model_id": model_id, "is_warmup": i < self.warmup,
                                "run_no": 0 if i < self.warmup else i - self.warmup + 1, **j})

    # ---------------------------------------------------------- asamalar
    def load(self):
        stage = self.table_id("raw_trips_stage")
        cfg = bigquery.LoadJobConfig(source_format=bigquery.SourceFormat.PARQUET,
                                     write_disposition=bigquery.WriteDisposition.WRITE_TRUNCATE)
        with open(self.parquet, "rb") as f:
            job = self.client.load_table_from_file(f, stage, job_config=cfg, timeout=600)
        job.result()
        self._record(job, "parquet_load")
        self.sql(f"""CREATE OR REPLACE TABLE raw_trips AS
            SELECT * REPLACE (
              CAST(tpep_pickup_datetime AS DATETIME) AS tpep_pickup_datetime,
              CAST(tpep_dropoff_datetime AS DATETIME) AS tpep_dropoff_datetime)
            FROM raw_trips_stage WHERE size_bucket <= {self.size}""", "ctas_raw_trips")
        self.client.delete_table(stage)
        t = self.client.get_table(self.table_id("raw_trips"))
        return {"rows_processed": t.num_rows, "storage_bytes": t.num_bytes}

    def clean(self):
        self.sql_file("01_clean_trips.sql")
        t = self.client.get_table(self.table_id("clean_trips"))
        return {"rows_processed": t.num_rows, "storage_bytes": t.num_bytes}

    def cluster(self):
        mid = self.model_id("km")
        self.sql(f"""CREATE OR REPLACE MODEL {mid}
            OPTIONS (model_type = 'KMEANS', num_clusters = 8, max_iterations = 20,
                     standardize_features = TRUE, kmeans_init_method = 'KMEANS++') AS
            SELECT pickup_lat AS lat, pickup_lon AS lon FROM clean_trips WHERE split_set = 'train'
            UNION ALL
            SELECT dropoff_lat AS lat, dropoff_lon AS lon FROM clean_trips
            WHERE split_set = 'train'""", "create_model")
        self.sql(f"""CREATE OR REPLACE TABLE trip_zones AS
            SELECT p.trip_id, p.CENTROID_ID - 1 AS pickup_cluster,
                   d.CENTROID_ID - 1 AS dropoff_cluster
            FROM ML.PREDICT(MODEL {mid},
                   (SELECT trip_id, pickup_lat AS lat, pickup_lon AS lon FROM clean_trips)) p
            JOIN ML.PREDICT(MODEL {mid},
                   (SELECT trip_id, dropoff_lat AS lat, dropoff_lon AS lon FROM clean_trips)) d
              USING (trip_id)""", "trip_zones")
        self.sql(f"""CREATE OR REPLACE TABLE zone_centroids AS
            SELECT centroid_id - 1 AS cluster_id,
                   MAX(IF(feature = 'lat', numerical_value, NULL)) AS center_lat,
                   MAX(IF(feature = 'lon', numerical_value, NULL)) AS center_lon
            FROM ML.CENTROIDS(MODEL {mid}, STRUCT(FALSE AS standardize))
            GROUP BY cluster_id""", "zone_centroids")
        return {"rows_processed": self.count("trip_zones")}

    def cluster_quality(self):
        mid = self.model_id("km")
        ev = self.sql(f"SELECT * FROM ML.EVALUATE(MODEL {mid})", "ml_evaluate")[0]
        n = self.sql("SELECT 2 * COUNTIF(split_set = 'train') AS n FROM clean_trips", "count")[0]["n"]
        wcss = ev["mean_squared_distance"] * n  # standartlastirilmis koordinatlarda
        dbi = ev["davies_bouldin_index"]
        log(f"  K-means: Davies-Bouldin {dbi:.4f} | WCSS {wcss:.1f} ({n} nokta)")
        log_result({"system": self.system, "dbms_version": VERSION, "size_bucket": self.size,
                    "stage": "evaluate", "model_id": mid, "model_type": "kmeans", "iteration": 0,
                    "is_warmup": False, "rows_processed": n, "davies_bouldin": dbi, "wcss": wcss,
                    "notes": "son K-means modeli, ML.EVALUATE, sure olculmedi"})

    def features(self):
        self.sql_file("02_trip_features.sql")
        t = self.client.get_table(self.table_id("trip_features"))
        return {"rows_processed": t.num_rows, "storage_bytes": t.num_bytes}

    def validate(self):
        rows = self.sql_file("03_validation.sql")
        bad = [r for r in rows if str(r["beklenen"]) == "0" and int(r["deger"] or 0) != 0]
        with open(RESULTS_DIR / f"{self.system}_validation_{self.letter}.csv", "w",
                  newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
        for r in rows:
            log(f"  {r['kontrol']:40s} {r['deger']:>10}")
        if self.size == 1:
            n = self.count("clean_trips")
            log(f"  Temiz satir {n}, beklenen {EXPECTED_CLEAN_1M}: "
                f"{'AYNI' if n == EXPECTED_CLEAN_1M else 'FARKLI'}")
            if n != EXPECTED_CLEAN_1M:
                bad.append({"kontrol": "1M temiz satir sayisi"})
        if bad:
            raise RuntimeError(f"Dogrulama KALDI: {[r['kontrol'] for r in bad]}")
        log("  Dogrulama GECTI")

    def train(self, key):
        self.sql(f"""CREATE OR REPLACE MODEL {self.model_id(key)}
            OPTIONS ({MODELS[key][1]}, input_label_cols = ['fare_amount'],
                     data_split_method = 'NO_SPLIT') AS
            SELECT {', '.join(FEATURES)}, fare_amount
            FROM trip_features WHERE split_set = 'train'""", "create_model")
        return {}

    def register_model(self, key):
        mid, (algo, _, hp) = self.model_id(key), MODELS[key]
        new = f"""SELECT '{mid}' AS model_id, 'bigquery' AS dbms, '{algo}' AS algorithm,
            'fare_amount' AS target, {self.size} AS size_bucket, '{json.dumps(hp)}' AS hyperparams,
            COUNTIF(split_set = 'train') AS train_rows, CURRENT_DATETIME() AS trained_at,
            '{VERSION}' AS dbms_version FROM trip_features"""
        try:
            self.client.get_table(self.table_id("model_registry"))
            new = f"SELECT * FROM model_registry WHERE model_id != '{mid}' UNION ALL {new}"
        except NotFound:
            pass
        self.sql(f"CREATE OR REPLACE TABLE model_registry AS {new}", "model_registry")

    def predict(self, key):
        mid = self.model_id(key)
        self.sql(f"""CREATE OR REPLACE TABLE predictions_{mid} AS
            SELECT trip_id, '{mid}' AS model_id, predicted_fare_amount AS predicted_value,
                   fare_amount AS actual_value
            FROM ML.PREDICT(MODEL {mid},
                   (SELECT trip_id, {', '.join(FEATURES)}, fare_amount
                    FROM trip_features WHERE split_set = 'test'))""", "ml_predict")
        return {"rows_processed": self.count(f"predictions_{mid}")}

    def merge_predictions(self):
        union = " UNION ALL ".join(f"SELECT * FROM predictions_{self.model_id(k)}"
                                   for k in self.models)
        self.sql(f"CREATE OR REPLACE TABLE predictions AS {union}", "merge_predictions")

    def evaluate(self, model_id):
        self.metrics = self.sql_file("04_metrics.sql")
        r = next(x for x in self.metrics if x["model_id"] == model_id)
        return {"rows_processed": r["n"], "rmse": r["rmse"], "mae": r["mae"], "r2": r["r2"]}

    # ---------------------------------------------------------- kota
    def month_usage(self):
        try:
            gb = self.sql("""SELECT IFNULL(SUM(total_bytes_billed), 0) / 1e9 AS gb
                FROM `region-us`.INFORMATION_SCHEMA.JOBS_BY_PROJECT
                WHERE creation_time >= TIMESTAMP_TRUNC(CURRENT_TIMESTAMP(), MONTH)
                  AND job_type = 'QUERY'
                  AND IFNULL(statement_type, '') != 'SCRIPT'""", "kota")[0]["gb"]
            log(f"Bu ay faturalanan: {gb:.1f} GB / ~1100 GB (1 TiB)")
        except Exception as e:
            log(f"Aylik kota okunamadi: {type(e).__name__}: {e}")

    # ---------------------------------------------------------- calistir
    def run(self, stages):
        log(f"{VERSION} | boyut {self.letter.upper()} | {self.system} | modeller {self.models} | "
            f"isinma {self.warmup} + tekrar {self.repeats}")
        self.month_usage()
        if "load" in stages:
            self.bench("load", self.load, notes="Parquet yukleme + CTAS (internet hizi dahil)")
        if "clean" in stages:
            self.bench("clean", self.clean, notes="common/sql/bigquery/01")
        if "cluster" in stages:
            self.bench("cluster", self.cluster, model_id=self.model_id("km"),
                       model_type="kmeans", notes="BigQuery ML KMEANS k=8, seed yok")
            self.cluster_quality()
        if "features" in stages:
            self.bench("features", self.features, notes="common/sql/bigquery/02")
        if "validate" in stages:
            self.validate()
        for key in self.models:
            mid, algo = self.model_id(key), MODELS[key][0]
            if "train" in stages:
                self.bench("train", lambda k=key: self.train(k), model_id=mid, model_type=algo,
                           notes="BigQuery ML CREATE MODEL")
                self.register_model(key)
            if "predict" in stages:
                self.bench("predict", lambda k=key: self.predict(k), model_id=mid,
                           model_type=algo, notes="ML.PREDICT + CTAS")
        if "evaluate" in stages:
            self.merge_predictions()
            for key in self.models:
                self.bench("evaluate", lambda m=self.model_id(key): self.evaluate(m),
                           model_id=self.model_id(key), model_type=MODELS[key][0],
                           notes="common/sql/bigquery/04")
            base = next(r for r in self.metrics if r["model_id"] == "baseline_mean")
            log_result({"system": self.system, "dbms_version": VERSION, "size_bucket": self.size,
                        "stage": "evaluate", "model_id": "baseline_mean", "model_type": "baseline",
                        "iteration": 0, "is_warmup": False, "rows_processed": base["n"],
                        "rmse": base["rmse"], "mae": base["mae"], "r2": base["r2"],
                        "notes": "NFR-07"})
            for r in self.metrics:
                log(f"  {r['model_id']:18s} n={r['n']}  RMSE={r['rmse']:.4f}  "
                    f"MAE={r['mae']:.4f}  R2={r['r2']:.4f}")
        log(f"Bu calistirmada faturalanan: {self.billed_total / 1e9:.2f} GB")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--size", type=int, choices=[1, 2, 3], required=True)
    ap.add_argument("--parquet", help="load asamasi icin Parquet dosyasi")
    ap.add_argument("--stages", default=",".join(ALL_STAGES))
    ap.add_argument("--models", default="lr,rf")
    ap.add_argument("--warmup", type=int, default=1)
    ap.add_argument("--repeats", type=int, default=3)
    ap.add_argument("--max-gb", type=float, default=200, help="bu calistirma icin kota siniri")
    ap.add_argument("--deneme", action="store_true",
                    help="tek calistirma, sonuclar ayri dosyaya yazilir")
    args = ap.parse_args()
    stages = args.stages.split(",")
    args.models = args.models.split(",")
    if set(stages) - set(ALL_STAGES) or set(args.models) - set(MODELS):
        ap.error("gecersiz --stages veya --models")
    if "load" in stages and not (args.parquet and os.path.exists(os.path.expanduser(args.parquet))):
        ap.error("load icin gecerli bir --parquet dosyasi gerekli")
    if args.deneme:
        args.warmup, args.repeats = 0, 1
    if args.repeats < 1:
        ap.error("--repeats en az 1 olmali")

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    pipe = Pipeline(bigquery.Client(project=PROJECT), args)
    try:
        pipe.run(stages)
    finally:
        (RESULTS_DIR / f"{pipe.system}_pipeline_last.txt").write_text(
            "\n".join(LOG_LINES), encoding="utf-8")


if __name__ == "__main__":
    main()
