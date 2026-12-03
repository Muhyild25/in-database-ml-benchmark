# Benchmark

Owner: Muhammed

Shared script that times each pipeline stage and records model metrics for every system.

- Stages timed: load, clean, cluster, features, train, predict, evaluate
- Metrics: RMSE, MAE, R²
- Each experiment runs 3 times; the median is reported
- Results are written to `benchmark/results/` (not tracked) as `benchmark_results`, linked to models by `model_id`
