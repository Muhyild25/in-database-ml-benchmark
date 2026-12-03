# In-Database ML Benchmark: Vertica, Kinetica and Google BigQuery

Benchmarking in-database machine learning on three database systems with the same problem: predicting the fare of a New York City yellow taxi trip at the moment the passenger gets in.

> **Status:** In progress. Requirements analysis v2.0 completed (1 Nov 2026); report 1 due 6 Dec 2026, final due 20 Dec 2026.
> Course project for *Database Management Systems* (Veri Tabanı Yönetim Sistemleri), Computer Engineering, Eskişehir Osmangazi University.

## Why

Training a model usually means exporting data out of the database first. In-database ML keeps cleaning, feature engineering, training and prediction inside the database, which matters when the data is large: one month of NYC taxi data is already ~10.9 million rows.

The three systems take very different approaches to the same idea:

| | Vertica | Kinetica | Google BigQuery |
| --- | --- | --- | --- |
| Architecture | Columnar MPP analytics database | In-memory, vectorized analytics database | Serverless cloud data warehouse |
| Edition | Community Edition (free) | Developer Edition (free) | BigQuery Sandbox (free) |
| Runs on | Local Docker container | Local Docker container (CPU mode) | Google Cloud |
| ML approach | Built-in SQL ML functions | Python UDF (scikit-learn) | BigQuery ML (`CREATE MODEL`) |

This project measures how each approach performs in speed, accuracy and usability.

## Problem

- **Target:** `fare_amount` (USD), e.g. "this trip will cost about $15".
- **Inputs:** only what is known at pickup: pickup and drop-off location, date and time, passenger count.
- **No leakage:** information created after the trip (metered distance, tip, total amount) is never used as a model input.

## Workflow

The same logical pipeline runs in all three systems. Every layer is created from the previous one with `CREATE TABLE ... AS SELECT` (CTAS); raw data is never modified.

```mermaid
flowchart LR
    A["raw_trips<br/>~10.9M rows"] --> B["clean_trips<br/>filtered"]
    B --> C["zone_centroids<br/>K-means, k = 20"]
    C --> D["zone_hour_speed<br/>zone × hour"]
    B --> E["trip_features<br/>model input"]
    C --> E
    D --> E
    E --> F["Linear Regression<br/>Random Forest"]
    F --> G["predictions"]
    G --> H["benchmark_results<br/>time + RMSE, MAE, R²"]
```

1. **Load** the raw CSV into `raw_trips` with a shared schema.
2. **Clean** invalid and extreme records with SQL filters into `clean_trips`.
3. **Cluster** pickup and drop-off coordinates into zones with K-means (training set only).
4. **Engineer features** (distance, time, zone and zone speed) into `trip_features`.
5. **Train** linear regression and random forest regression for the fare.
6. **Predict and evaluate** on the test set: RMSE, MAE, R².
7. **Record** the duration and result of every stage in `benchmark_results`.

## Experiment design

| Dimension | Values |
| --- | --- |
| Systems | Vertica, Kinetica, BigQuery |
| Data size | 1M, 3M, ~10M rows |
| Tasks | Linear regression, random forest, K-means |
| Repetitions | 3 per experiment, median reported |

3 systems × 3 sizes × 3 tasks = 27 experiments, 81 measured runs in total.

Shared rules so results are comparable:

- Every row has a fixed `trip_id`; the 80/20 train/test split is deterministic (seed 42), so the same trip is in the same set on every system.
- `size_bucket` marks which subset (1M / 3M / ~10M) a row belongs to.
- Cleaning and feature rules are written once in `common/sql/` and translated to each system's SQL dialect.
- Hyperparameters are aligned as closely as each system allows; differences are documented.

## Data

- **Dataset:** NYC Yellow Taxi Trip Data, `yellow_tripdata_2016-01.csv` (1.71 GB, ~10.9M rows, 19 columns)
- **Source:** [NYC TLC Trip Record Data](https://www.nyc.gov/site/tlc/about/tlc-trip-record-data.page), via the [Kaggle copy](https://www.kaggle.com/datasets/elemento/nyc-yellow-taxi-trip-data)
- **License:** U.S. Government Works (public)

Data is not stored in this repository. See [`data/README.md`](data/README.md).

## Repository structure

```
.
├── prep/            # shared dataset: trip_id, split_set, size_bucket (CSV + Parquet)
├── common/sql/      # reference SQL: cleaning, features, metrics (system-independent)
├── systems/
│   ├── vertica/     # Docker setup, COPY load, projections, SQL ML functions
│   ├── kinetica/    # Docker (CPU) setup, Python UDFs with scikit-learn
│   └── bigquery/    # Sandbox setup, Parquet load, BigQuery ML
├── benchmark/       # shared timing and metrics script; results/ is not tracked
├── app/             # Streamlit demo: results and sample fare prediction
├── notebooks/       # exploration and analysis
├── docs/            # design notes and phase summaries
└── data/            # local datasets (not tracked)
```

## Environment

- Local systems (Vertica, Kinetica) run on the same machine: Intel Core i5-14500HX, 16 GB RAM, Windows, Docker. Both containers get the same CPU/RAM limits, and only the system being measured is running.
- BigQuery runs in Google Cloud, so its timings include network latency and are reported separately from the local systems.
- Client side: Python 3, `vertica-python`, `gpudb`, `google-cloud-bigquery`, Jupyter, Git.

```bash
pip install -r requirements.txt
```

Setup instructions for each system are in its folder under `systems/`.

## Results

Will be added after the benchmark runs.

## Team

| Member | Responsibility |
| --- | --- |
| Muhammed Yıldırım (coordinator) | Shared dataset, repository, benchmark script |
| Cem Bakan | Vertica |
| Hakan Dal | Kinetica |
| Eren Güler | Google BigQuery |
| Hacı Ali Erden | Shared SQL rules, K-means validation, demo app |

Instructors: Prof. Dr. Ahmet Yazıcı, Dr. Elif Değirmenci Benzer
