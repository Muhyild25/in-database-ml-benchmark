"""Kinetica Python UDF: K-means bolgeleme (FR-08, VT-13).

Girdi  : clean_trips (trip_id, pickup_lat, pickup_lon, dropoff_lat, dropoff_lon, split_set)
Cikti 0: trip_zones     (trip_id, pickup_cluster, dropoff_cluster)
Cikti 1: zone_centroids (cluster_id, center_lat, center_lon)

Kurallar (Gereksinim 7.3, common/sql/README.md):
- Yalnizca egitim kumesinin binis VE inis noktalariyla egitilir.
- Koordinatlar standartlastirilir, k = 8, en fazla 20 iterasyon, seed = 42.
- Model tum yolculuklara (train + test) uygulanir.
"""
import time

import numpy as np
from kinetica_proc import ProcData
from sklearn.cluster import KMeans
from sklearn.metrics import davies_bouldin_score
from sklearn.preprocessing import StandardScaler

from udf_common import read_col, seg_prefix, write_columns

t0 = time.perf_counter()
proc_data = ProcData()
p = proc_data.params
K = int(p.get("k", "8"))
MAX_ITER = int(p.get("max_iter", "20"))
SEED = int(p.get("seed", "42"))
DB_SAMPLE = int(p.get("db_sample", "200000"))

info = proc_data.request_info
seg = seg_prefix(proc_data)
if int(info.get("data_segment_count", "1")) > 1:
    # Farkli segmentler farkli kume numaralari uretirdi, tek global model sart.
    raise RuntimeError("K-means tek veri segmenti bekliyor, data_segment_count="
                       + info.get("data_segment_count", "?"))

tin = proc_data.input_data[0]
n = tin.size
trip_id = read_col(tin, "trip_id", np.int64)
plat = read_col(tin, "pickup_lat", np.float64)
plon = read_col(tin, "pickup_lon", np.float64)
dlat = read_col(tin, "dropoff_lat", np.float64)
dlon = read_col(tin, "dropoff_lon", np.float64)
train = read_col(tin, "split_set", object) == "train"
# Kinetica satir sirasini garanti etmez. Seed'in ayni sonucu vermesi icin sabit sira sart (NFR-02).
order = np.argsort(trip_id, kind="stable")
trip_id, plat, plon, dlat, dlon, train = (a[order] for a in (trip_id, plat, plon, dlat, dlon, train))
t_read = time.perf_counter()

pick = np.column_stack([plat, plon])
drop = np.column_stack([dlat, dlon])
train_pts = np.vstack([pick[train], drop[train]])

scaler = StandardScaler().fit(train_pts)
km = KMeans(n_clusters=K, max_iter=MAX_ITER, n_init=1, random_state=SEED)
km.fit(scaler.transform(train_pts))
t_fit = time.perf_counter()

p_cl = km.predict(scaler.transform(pick)).astype(np.int32)
d_cl = km.predict(scaler.transform(drop)).astype(np.int32)
t_pred = time.perf_counter()

write_columns(proc_data.output_data[0], {
    "trip_id": trip_id, "pickup_cluster": p_cl, "dropoff_cluster": d_cl})
centers = scaler.inverse_transform(km.cluster_centers_)
write_columns(proc_data.output_data[1], {
    "cluster_id": np.arange(K, dtype=np.int32),
    "center_lat": centers[:, 0], "center_lon": centers[:, 1]})
t_write = time.perf_counter()

# Davies-Bouldin, egitim noktalarindan seed'li ornekle (tam veride O(n) ama yavas)
rng = np.random.default_rng(SEED)
idx = rng.choice(len(train_pts), size=min(DB_SAMPLE, len(train_pts)), replace=False)
dbi = davies_bouldin_score(scaler.transform(train_pts[idx]), km.labels_[idx])

r = proc_data.results
r[f"{seg}_rows"] = str(n)
r[f"{seg}_train_points"] = str(len(train_pts))
r[f"{seg}_wcss"] = repr(float(km.inertia_))
r[f"{seg}_davies_bouldin"] = repr(float(dbi))
r[f"{seg}_n_iter"] = str(int(km.n_iter_))
r[f"{seg}_read_ms"] = str(round((t_read - t0) * 1000))
r[f"{seg}_fit_ms"] = str(round((t_fit - t_read) * 1000))
r[f"{seg}_assign_ms"] = str(round((t_pred - t_fit) * 1000))
r[f"{seg}_write_ms"] = str(round((t_write - t_pred) * 1000))
proc_data.complete()
