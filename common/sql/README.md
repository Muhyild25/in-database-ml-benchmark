# Shared SQL rules

Owner: Hacı Ali

Reference SQL that every system translates to its own dialect. The logic must stay identical across systems; only syntax may differ.

| Template | Content |
| --- | --- |
| Cleaning | `clean_trips`: valid NYC coordinates, positive fare and distance, valid passenger count and rate code, plausible trip duration |
| Features | Haversine and Manhattan distance, pickup hour and weekday, airport flags, pickup and drop-off zones, zone × hour speed |
| Metrics | RMSE, MAE, R² on the test set |

K-means zones use k = 20, validated with the elbow method on the training set.
