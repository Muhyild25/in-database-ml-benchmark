# Benchmark

Sorumlu: Muhammed

Vertica, Kinetica ve BigQuery için her işlem aşamasının süresini ölçen ve standart metrikleri kaydeden ortak ölçüm aracı (`benchmark/runner.py`).

- **Ölçülen aşamalar:** `load`, `clean`, `cluster`, `features`, `train`, `predict`, `evaluate`
- **Model metrikleri:** `rmse`, `mae`, `r2`, `davies_bouldin`, `wcss`
- **Kaynak ve ortam alanları:** `dbms_version`, `rows_processed`, `storage_bytes`, `bytes_processed`, `slot_ms`
- **Ölçüm protokolü:** Her deney `1 ısınma (warm-up) + 3 ölçüm` şeklinde çalışır; 3 ölçümün medyanı raporlanır.
- **Çıktı:** Sonuçlar `benchmark/results/benchmark_results_<sistem>.csv` dosyasına yazılır (Git ile takip edilmez) ve modellere `model_id` üzerinden bağlanır.

## Şema (`benchmark_results`)

`run_id`, `timestamp_utc`, `system`, `dbms_version`, `size_bucket`, `stage`, `model_id`, `model_type`, `iteration`, `is_warmup`, `elapsed_sec`, `rows_processed`, `storage_bytes`, `bytes_processed`, `slot_ms`, `rmse`, `mae`, `r2`, `davies_bouldin`, `wcss`, `status`, `notes`

## Kullanım Örneği

```python
from benchmark.runner import run_benchmark

def evaluate_lr():
    # Sisteme özel sorgu / değerlendirme kodunu buraya yaz
    return {
        "rows_processed": 200_000,
        "bytes_processed": 10_485_760,
        "slot_ms": 4200,
        "rmse": 3.85,
        "mae": 2.17,
        "r2": 0.856,
    }

summary = run_benchmark(
    evaluate_lr,
    system="bigquery",
    dbms_version="sandbox",
    size_bucket=1,
    stage="evaluate",
    model_id="bq_lr_s1",
    model_type="linear_regression",
    warmup=1,
    repeats=3,
)
print(summary)
```

Tek seferlik manuel kayıt (örneğin depolama boyutu eklemek) için doğrudan `log_result(record_dict)` fonksiyonunu çağırabilirsiniz.