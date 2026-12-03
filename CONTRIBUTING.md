# Team workflow

## Who works where

| Folder | Owner |
| --- | --- |
| `prep/`, `benchmark/` | Muhammed |
| `systems/vertica/` | Cem |
| `systems/kinetica/` | Hakan |
| `systems/bigquery/` | Eren |
| `common/sql/`, `app/` | Hacı Ali |
| `docs/` | Everyone |

Anyone can work anywhere; the owner reviews changes in their folder.

## First milestone

Each system runs the full pipeline end to end on the **1M** subset before anyone moves to 3M or ~10M.

## Branches

- `main` always runs. Do not push unfinished work directly to it.
- Work on a branch named after you and the task: `eren/bigquery-load`, `cem/vertica-docker`.
- Open a pull request into `main`; at least one teammate looks at it before merging.

## Commits

Short, present-tense messages in English that say what changed:

```
Add Parquet load script for BigQuery
Create clean_trips with shared filter rules in Vertica
Fix split_set seed in dataset preparation
```

Commit small and often.

## Never commit

- Data files (`*.csv`, `*.parquet`); `data/` is ignored
- Credentials: Google service account JSON files, `.env`, passwords, API keys
- Benchmark output files (`benchmark/results/` is ignored)

If you are unsure whether a file should be committed, ask in the group first.
