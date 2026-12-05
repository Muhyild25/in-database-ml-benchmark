import csv
import os
import statistics
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

RESULTS_DIR = Path(__file__).resolve().parent / "results"

BENCHMARK_COLUMNS = [
    "run_id",
    "timestamp_utc",
    "system",
    "dbms_version",
    "size_bucket",
    "stage",
    "model_id",
    "model_type",
    "iteration",
    "is_warmup",
    "elapsed_sec",
    "rows_processed",
    "storage_bytes",
    "bytes_processed",
    "slot_ms",
    "rmse",
    "mae",
    "r2",
    "davies_bouldin",
    "wcss",
    "status",
    "notes",
]

VALID_STAGES = {"load", "clean", "cluster", "features", "train", "predict", "evaluate"}


def _get_csv_path(system: str) -> Path:
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    return RESULTS_DIR / f"benchmark_results_{system.lower()}.csv"


def log_result(record: dict) -> Path:
    system = record.get("system", "unknown")
    csv_path = _get_csv_path(system)
    file_exists = csv_path.exists()

    row = {col: record.get(col, "") for col in BENCHMARK_COLUMNS}
    if not row["run_id"]:
        row["run_id"] = str(uuid.uuid4())[:8]
    if not row["timestamp_utc"]:
        row["timestamp_utc"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    if not row["status"]:
        row["status"] = "ok"

    with open(csv_path, mode="a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=BENCHMARK_COLUMNS)
        if not file_exists:
            writer.writeheader()
        writer.writerow(row)

    return csv_path


def run_benchmark(
    fn,
    *,
    system: str,
    dbms_version: str,
    size_bucket: int,
    stage: str,
    model_id: str = "",
    model_type: str = "",
    warmup: int = 1,
    repeats: int = 3,
    notes: str = "",
):
    if stage not in VALID_STAGES:
        raise ValueError(f"Geçersiz stage: {stage}. Geçerli değerler: {sorted(VALID_STAGES)}")

    measured_times = []
    last_meta = {}
    total_runs = warmup + repeats

    for i in range(1, total_runs + 1):
        is_warmup = i <= warmup
        iteration = 0 if is_warmup else i - warmup
        run_id = str(uuid.uuid4())[:8]

        start = time.perf_counter()
        status = "ok"
        error_note = notes
        meta = {}

        try:
            res = fn()
            if isinstance(res, dict):
                meta = res
        except Exception as e:
            status = "error"
            error_note = f"{notes} | {type(e).__name__}: {e}".strip(" |")

        elapsed = round(time.perf_counter() - start, 4)

        record = {
            "run_id": run_id,
            "system": system,
            "dbms_version": dbms_version,
            "size_bucket": size_bucket,
            "stage": stage,
            "model_id": model_id,
            "model_type": model_type,
            "iteration": iteration,
            "is_warmup": is_warmup,
            "elapsed_sec": elapsed,
            "rows_processed": meta.get("rows_processed", ""),
            "storage_bytes": meta.get("storage_bytes", ""),
            "bytes_processed": meta.get("bytes_processed", ""),
            "slot_ms": meta.get("slot_ms", ""),
            "rmse": meta.get("rmse", ""),
            "mae": meta.get("mae", ""),
            "r2": meta.get("r2", ""),
            "davies_bouldin": meta.get("davies_bouldin", ""),
            "wcss": meta.get("wcss", ""),
            "status": status,
            "notes": error_note,
        }
        log_result(record)

        if not is_warmup and status == "ok":
            measured_times.append(elapsed)
            last_meta = meta

    median_sec = round(statistics.median(measured_times), 4) if measured_times else None
    return {"median_sec": median_sec, "times": measured_times, "meta": last_meta}


if __name__ == "__main__":
    def _dummy_step():
        time.sleep(0.05)
        return {"rows_processed": 1000, "rmse": 3.52, "mae": 1.96, "r2": 0.879}

    summary = run_benchmark(
        _dummy_step,
        system="test_dummy",
        dbms_version="0.0",
        size_bucket=1,
        stage="evaluate",
        model_id="lr_s1",
        model_type="linear_regression",
        warmup=1,
        repeats=3,
        notes="smoke test",
    )
    print("Test tamamlandı:", summary)