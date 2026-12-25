"""Kinetica Python UDF: ucret regresyonu (FR-10, FR-11, FR-12).

params:
  phase       : train | predict
  algorithm   : linear_regression | random_forest
  model_id    : ornegin kinetica_lr_s
  features    : virgulle ayrilmis ozellik kolonlari (trip_features)
  hyperparams : JSON
  model_dir   : modelin train -> predict arasinda saklandigi klasor (konteyner ici)

Girdi  : trip_features (trip_id, ozellikler, fare_amount, split_set)
Cikti  : yalnizca predict'te: (trip_id, predicted_value, actual_value)

Distributed modda her veri segmenti kendi modelini egitir (KN-3). Tek segmentte
(Developer Edition, tek isci) bu tek global modele esittir.
"""
import json
import os
import pickle
import time

import numpy as np
from kinetica_proc import ProcData
from sklearn.ensemble import RandomForestRegressor
from sklearn.linear_model import LinearRegression

from udf_common import read_col, seg_prefix, write_columns

t0 = time.perf_counter()
proc_data = ProcData()
p = proc_data.params
phase = p["phase"]
algorithm = p["algorithm"]
model_id = p["model_id"]
features = p["features"].split(",")
hp = json.loads(p.get("hyperparams", "{}"))
model_dir = p.get("model_dir", "/tmp/kinetica_udf_models")

seg = seg_prefix(proc_data)
segnum = proc_data.request_info.get("data_segment_number", "0")
model_path = os.path.join(model_dir, f"{model_id}_seg{segnum}.pkl")

tin = proc_data.input_data[0]
n = tin.size
r = proc_data.results


def build_model():
    if algorithm == "linear_regression":
        return LinearRegression(fit_intercept=hp.get("fit_intercept", True))
    if algorithm == "random_forest":
        return RandomForestRegressor(
            n_estimators=hp.get("n_estimators", 10),
            max_depth=hp.get("max_depth", 6),
            max_samples=hp.get("max_samples", 0.8),
            bootstrap=True,
            random_state=hp.get("seed", 42),
            n_jobs=hp.get("n_jobs", -1),
        )
    raise ValueError(f"Bilinmeyen algoritma: {algorithm}")


if n > 0:
    split = read_col(tin, "split_set", object)
    # Kinetica satir sirasini garanti etmez. Bootstrap ornegi seed ile sabit kalsin diye trip_id'ye gore sirala.
    ids = read_col(tin, "trip_id", np.int64)
    order = np.argsort(ids, kind="stable")
    sel = order[split[order] == ("train" if phase == "train" else "test")]
    test_ids = ids[sel] if phase == "predict" else None
    del split, order, ids  # 10M satirda yaklasik 1 GB
    # Kolon kolon doldur: tum tabloyu ayrica bellekte tutmadan (10M satirda RAM siniri 9 GB)
    # scikit-learn random forest veriyi zaten float32'ye cevirir. Bastan float32 vermek ikinci kopyayi onler.
    x_type = np.float32 if algorithm == "random_forest" else np.float64
    X = np.empty((len(sel), len(features)), dtype=x_type)
    for j, f in enumerate(features):
        X[:, j] = read_col(tin, f, np.float64)[sel]
    y = read_col(tin, "fare_amount", np.float64)[sel]
    t_read = time.perf_counter()

    if phase == "train":
        model = build_model()
        model.fit(X, y)
        t_fit = time.perf_counter()
        os.makedirs(model_dir, mode=0o777, exist_ok=True)
        with open(model_path, "wb") as f:
            pickle.dump(model, f)
        r[f"{seg}_train_rows"] = str(len(sel))
        r[f"{seg}_fit_ms"] = str(round((t_fit - t_read) * 1000))
        if algorithm == "linear_regression":
            r[f"{seg}_intercept"] = repr(float(model.intercept_))
            r[f"{seg}_coef"] = json.dumps(dict(zip(features, map(float, model.coef_))))
        else:
            r[f"{seg}_importances"] = json.dumps(
                dict(zip(features, map(float, model.feature_importances_))))
    elif phase == "predict":
        trip_id = test_ids
        with open(model_path, "rb") as f:
            model = pickle.load(f)
        t_load = time.perf_counter()
        pred = model.predict(X)
        t_fit = time.perf_counter()
        write_columns(proc_data.output_data[0], {
            "trip_id": trip_id, "predicted_value": pred.astype(np.float64), "actual_value": y})
        r[f"{seg}_test_rows"] = str(len(sel))
        r[f"{seg}_load_model_ms"] = str(round((t_load - t_read) * 1000))
        r[f"{seg}_predict_ms"] = str(round((t_fit - t_load) * 1000))
        r[f"{seg}_write_ms"] = str(round((time.perf_counter() - t_fit) * 1000))
    else:
        raise ValueError(f"Bilinmeyen phase: {phase}")
    r[f"{seg}_read_ms"] = str(round((t_read - t0) * 1000))
else:
    if phase == "predict":
        proc_data.output_data[0].size = 0

import sklearn
r[f"{seg}_sklearn"] = sklearn.__version__
proc_data.complete()
