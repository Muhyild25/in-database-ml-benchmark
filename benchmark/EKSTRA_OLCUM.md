# Extra measurements: complex queries, memory and disk

Owner: Hakan · 26 Dec 2026 · ~10M data (10,587,159 clean rows)

Script: `benchmark/ekstra_olcum.py`. Vertica and Kinetica ran on the same machine, one at a time (the other container stopped). BigQuery ran from the same machine over the internet.

## Complex queries

The same SQL text is sent to all three systems. 1 warm-up + 3 measured runs, median in seconds. Result caching is turned off in Kinetica and BigQuery. All three systems returned the same answers.

| Query | Vertica | Kinetica | BigQuery |
| --- | ---: | ---: | ---: |
| S1: group by day and hour | 0.093 | **0.049** | 2.155 |
| S2: join of two large tables, top 10 routes | 3.364 | **0.820** | 2.355 |
| S3: window function, top 3 fares per day and hour | **0.346** | 0.759 | 3.073 |
| S4: subquery + join, fares above 2x the zone-hour average | 0.990 | **0.443** | 1.739 |

- First (warm-up) runs: Vertica 0.46 / 4.69 / 0.38 / 1.02 s, Kinetica 1.61 / 5.14 / 0.77 / 0.62 s, BigQuery 1.95 / 2.55 / 3.48 / 1.84 s.
- BigQuery times include the network. Time on the server (median): 0.39 / 0.59 / 1.58 / 0.24 s.
- Zones in S2 and S4 are fixed grid cells (0.01 degree), not the K-means zones, because K-means zones differ slightly between systems.

## Memory (`docker stats`)

| GB | Vertica | Kinetica | BigQuery |
| --- | ---: | ---: | ---: |
| Before training | 1.30 | 3.19 | not measurable (cloud) |
| Peak during one random forest training | 3.02 | 6.52 | not measurable (cloud) |

One training run per system, sampled about every 2 seconds, so short peaks can be missed.

## Disk

| GB | Vertica | Kinetica | BigQuery |
| --- | ---: | ---: | ---: |
| `raw_trips` | 0.43 | 1.09 | 1.85 |
| `clean_trips` | 0.29 | 1.01 | 1.00 |
| `trip_zones` | 0.03 | 0.17 | 0.25 |
| `trip_features` | 0.57 | 1.50 | 1.85 |
| **Total (with `zone_hour_speed`)** | **1.32** | **3.77** | **4.96** |

- Sources: Vertica `projection_storage`, Kinetica `ki_catalog.ki_tiered_objects` (PERSIST tier), BigQuery `__TABLES__.size_bytes`. BigQuery reports its own table size, so it is not directly comparable with the other two.
- `raw_trips` has 22 columns in Vertica and 13 in Kinetica.
