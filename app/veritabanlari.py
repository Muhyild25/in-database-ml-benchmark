"""Üç veritabanından canlı ücret tahmini alır.

Arayüz hiçbir tahmin hesabı yapmaz. Yolculuğu veritabanına gönderir, veritabanı
  1) biniş ve varış noktasının bölgesini bulur (K-means, k = 8),
  2) modelin 18 girdisini hesaplar (common/sql/02_trip_features.sql ile aynı formüller),
  3) kendi içindeki iki modelle (doğrusal regresyon ve Random Forest) ücreti tahmin eder.

Bağlantı bilgileri ekibin kendi kodundan gelir:
  Vertica  : systems/vertica/vertica_common.py   (repo kökündeki .env)
  Kinetica : systems/kinetica/kinetica_common.py (repo kökündeki .env)
  BigQuery : gcloud auth application-default login
"""
import os
import re
import sys
import threading
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
for klasor in ("vertica", "kinetica"):
    sys.path.insert(0, str(REPO / "systems" / klasor))

BQ_PROJE = os.environ.get("BQ_PROJECT", "vtys-bq-benchmark")
BQ_DATASET = os.environ.get("BQ_DATASET", "nyc_taxi")

BOYUT_HARFI = {1: "s", 2: "m", 3: "l"}
MODEL_ADI = {"lr": "linear_regression", "rf": "random_forest"}

# Modelin 18 girdisi, üç sistemin pipeline.py dosyalarındaki sırayla aynı
GIRDILER = [
    "pickup_lat", "pickup_lon", "dropoff_lat", "dropoff_lon",
    "haversine_km", "manhattan_km", "bearing_deg",
    "pickup_hour", "pickup_dow", "is_weekend", "is_rush_hour",
    "is_jfk", "is_lga", "is_ewr", "passenger_count",
    "pickup_cluster", "dropoff_cluster", "zone_hour_avg_speed_kmh",
]

# Eğitim verisinin genel ortalama hızı: bölge-saat kaydı yoksa kullanılan yedek değer
YEDEK_HIZ_SQL = """SELECT SUM(trip_distance_mi * 1.609344) * 3600 / SUM(trip_duration_sec) AS hiz
FROM clean_trips WHERE split_set = 'train'"""

_bilgi = {}                  # her sistem için bir kez okunan bilgiler (yüklü veri boyutu vb.)
_kilit = threading.Lock()


def _girdi_sql(kaynak, bolgeler, yedek_hiz):
    """18 girdiyi hesaplayan SELECT. Formüller 02_trip_features.sql ile aynıdır.

    kaynak   : tek satırlık yolculuk (konum, saat, gün, yolcu sayısı)
    bolgeler : pickup_cluster ve dropoff_cluster kolonlarını veren kaynak
    """
    r = "0.017453292519943295"

    def kutu(la1, la2, lo1, lo2):
        return (f"CASE WHEN (y.pickup_lat BETWEEN {la1} AND {la2} AND y.pickup_lon BETWEEN {lo1} AND {lo2})\n"
                f"           OR (y.dropoff_lat BETWEEN {la1} AND {la2} AND y.dropoff_lon BETWEEN {lo1} AND {lo2})\n"
                f"         THEN 1 ELSE 0 END")

    aci = (f"ATAN2(SIN((y.dropoff_lon - y.pickup_lon) * {r}) * COS(y.dropoff_lat * {r}),\n"
           f"          COS(y.pickup_lat * {r}) * SIN(y.dropoff_lat * {r})\n"
           f"          - SIN(y.pickup_lat * {r}) * COS(y.dropoff_lat * {r}) * COS((y.dropoff_lon - y.pickup_lon) * {r})\n"
           f"    ) * 57.29577951308232")
    return f"""SELECT
    y.pickup_lat, y.pickup_lon, y.dropoff_lat, y.dropoff_lon,
    2 * 6371 * ASIN(SQRT(POWER(SIN((y.dropoff_lat - y.pickup_lat) * {r} / 2), 2)
      + COS(y.pickup_lat * {r}) * COS(y.dropoff_lat * {r})
      * POWER(SIN((y.dropoff_lon - y.pickup_lon) * {r} / 2), 2))) AS haversine_km,
    ABS(y.dropoff_lat - y.pickup_lat) * 111.195
      + ABS(y.dropoff_lon - y.pickup_lon) * 84.24 AS manhattan_km,
    {aci}
      + CASE WHEN SIN((y.dropoff_lon - y.pickup_lon) * {r}) < 0 THEN 360 ELSE 0 END AS bearing_deg,
    y.pickup_hour, y.pickup_dow, y.is_weekend,
    CASE WHEN y.is_weekend = 0 AND (y.pickup_hour BETWEEN 7 AND 9 OR y.pickup_hour BETWEEN 16 AND 19)
         THEN 1 ELSE 0 END AS is_rush_hour,
    {kutu('40.620', '40.670', '-73.830', '-73.750')} AS is_jfk,
    {kutu('40.765', '40.785', '-73.890', '-73.855')} AS is_lga,
    {kutu('40.670', '40.710', '-74.195', '-74.155')} AS is_ewr,
    y.passenger_count, b.pickup_cluster, b.dropoff_cluster,
    COALESCE(s.avg_speed_kmh, {yedek_hiz!r}) AS zone_hour_avg_speed_kmh
FROM {kaynak} y
CROSS JOIN {bolgeler} b
LEFT JOIN zone_hour_speed s
    ON s.cluster_id = b.pickup_cluster
    AND s.pickup_hour = y.pickup_hour
    AND s.is_weekend = y.is_weekend"""


def _yolculuk_sql(y, ondalik):
    """Seçilen yolculuğu tek satırlık SELECT'e çevirir (değerler sabit listelerden gelir)."""
    return (f"SELECT CAST({float(y['binis'][0])!r} AS {ondalik}) AS pickup_lat, "
            f"CAST({float(y['binis'][1])!r} AS {ondalik}) AS pickup_lon,\n"
            f"         CAST({float(y['varis'][0])!r} AS {ondalik}) AS dropoff_lat, "
            f"CAST({float(y['varis'][1])!r} AS {ondalik}) AS dropoff_lon,\n"
            f"         {int(y['saat'])} AS pickup_hour, {int(y['gun'])} AS pickup_dow, "
            f"{int(y['gun'] in (0, 6))} AS is_weekend, {int(y['yolcu'])} AS passenger_count")


# ---------------------------------------------------------------------- Vertica
def vertica_sorgusu(y, boyut, yedek_hiz):
    # match_by_pos: kolonlar modele adıyla değil sırasıyla bağlanır (varsayılan ada göredir)
    h = BOYUT_HARFI[boyut]
    # Vertica modeli saati ondalikli tiple egitildi (EXTRACT(HOUR) boyle verir), tam sayi kabul etmez
    kolonlar = ", ".join("CAST(pickup_hour AS DOUBLE PRECISION)" if g == "pickup_hour" else g for g in GIRDILER)
    kume = (f"APPLY_KMEANS((y.{{0}}_lat - k.mean_lat) / k.std_lat, (y.{{0}}_lon - k.mean_lon) / k.std_lon\n"
            f"           USING PARAMETERS model_name = 'vertica_kmeans_{h}', match_by_pos = 'true')")
    return f"""WITH yolculuk AS (
  {_yolculuk_sql(y, 'DOUBLE PRECISION')}
),
bolge AS (
  SELECT {kume.format('pickup')} AS pickup_cluster,
         {kume.format('dropoff')} AS dropoff_cluster
  FROM yolculuk y CROSS JOIN v_coord_stats k
),
girdi AS (
{_girdi_sql('yolculuk', 'bolge', yedek_hiz)}
)
SELECT PREDICT_LINEAR_REG({kolonlar}
       USING PARAMETERS model_name = 'vertica_lr_{h}', match_by_pos = 'true') AS ucret_lr,
       PREDICT_RF_REGRESSOR({kolonlar}
       USING PARAMETERS model_name = 'vertica_rf_{h}', match_by_pos = 'true') AS ucret_rf,
       pickup_cluster, dropoff_cluster, haversine_km
FROM girdi"""


def vertica_tahmin(y):
    import vertica_common as vc
    baglanti = vc.connect()
    try:
        if "vertica" not in _bilgi:
            _bilgi["vertica"] = (int(vc.scalar(baglanti, "SELECT MAX(size_bucket) FROM trip_features")),
                                 float(vc.scalar(baglanti, YEDEK_HIZ_SQL)))
        boyut, hiz = _bilgi["vertica"]
        sorgu = vertica_sorgusu(y, boyut, hiz)
        bas = time.perf_counter()
        satir = vc.query(baglanti, sorgu)[0]
        return _sonuc(satir, sorgu, boyut, time.perf_counter() - bas)
    finally:
        baglanti.close()


# --------------------------------------------------------------------- BigQuery
def bigquery_sorgusu(y, boyut, yedek_hiz):
    h = BOYUT_HARFI[boyut]

    def kume(yer):
        return (f"(SELECT CENTROID_ID - 1 FROM ML.PREDICT(MODEL bigquery_km_{h},\n"
                f"           (SELECT {yer}_lat AS lat, {yer}_lon AS lon FROM yolculuk)))")

    return f"""WITH yolculuk AS (
  {_yolculuk_sql(y, 'FLOAT64')}
),
bolge AS (
  SELECT {kume('pickup')} AS pickup_cluster,
         {kume('dropoff')} AS dropoff_cluster
),
girdi AS (
{_girdi_sql('yolculuk', 'bolge', yedek_hiz)}
)
SELECT
  (SELECT predicted_fare_amount FROM ML.PREDICT(MODEL bigquery_lr_{h}, (SELECT * FROM girdi))) AS ucret_lr,
  (SELECT predicted_fare_amount FROM ML.PREDICT(MODEL bigquery_rf_{h}, (SELECT * FROM girdi))) AS ucret_rf,
  pickup_cluster, dropoff_cluster, haversine_km
FROM girdi"""


def bigquery_tahmin(y):
    from google.cloud import bigquery
    istemci = bigquery.Client(project=BQ_PROJE)
    ayar = bigquery.QueryJobConfig(default_dataset=f"{BQ_PROJE}.{BQ_DATASET}")

    def calistir(sorgu):
        return [dict(s.items()) for s in istemci.query(sorgu, job_config=ayar).result(timeout=60)]

    if "bigquery" not in _bilgi:
        _bilgi["bigquery"] = (int(calistir("SELECT MAX(size_bucket) AS n FROM trip_features")[0]["n"]),
                              float(calistir(YEDEK_HIZ_SQL)[0]["hiz"]))
    boyut, hiz = _bilgi["bigquery"]
    sorgu = bigquery_sorgusu(y, boyut, hiz)
    bas = time.perf_counter()
    satir = calistir(sorgu)[0]
    return _sonuc(satir, sorgu, boyut, time.perf_counter() - bas)


# --------------------------------------------------------------------- Kinetica
KINETICA_TABLOLARI = ("demo_yolculuk", "demo_bolge", "demo_girdi", "demo_tahmin_lr", "demo_tahmin_rf")


def kinetica_sorgulari(y, yedek_hiz, olcek):
    """Kinetica'da model bir Python UDF'i olduğu için iş birkaç adımda yapılır.

    Yalnızca demo_ ile başlayan küçük tablolar oluşturulur, ekibin tablolarına yazılmaz.
    olcek: eğitim koordinatlarının ortalaması ve standart sapması (K-means ölçeklemesi)
    """
    ort_lat, std_lat, ort_lon, std_lon = olcek
    kolonlar = "pickup_lat, pickup_lon, dropoff_lat, dropoff_lon, pickup_hour, pickup_dow, is_weekend, passenger_count"
    degerler = [float(y["binis"][0]), float(y["binis"][1]), float(y["varis"][0]), float(y["varis"][1]),
                int(y["saat"]), int(y["gun"]), int(y["gun"] in (0, 6)), int(y["yolcu"])]
    tam_sayi = {"pickup_hour", "pickup_dow", "is_weekend", "is_rush_hour", "is_jfk", "is_lga", "is_ewr",
                "passenger_count", "pickup_cluster", "dropoff_cluster"}
    girdi_ddl = ", ".join(f"{g} {'INT' if g in tam_sayi else 'DOUBLE'}" for g in GIRDILER)

    def en_yakin(yer):   # standartlaştırılmış uzaklığa göre en yakın bölge merkezi
        lat, lon = (float(v) for v in y[yer])
        return (f"SELECT cluster_id FROM zone_centroids\n"
                f"ORDER BY POWER((center_lat - ({lat!r})) / {std_lat!r}, 2)"
                f" + POWER((center_lon - ({lon!r})) / {std_lon!r}, 2)\nLIMIT 1")

    return {
        "hazirlik": [f"DROP TABLE IF EXISTS {t}" for t in KINETICA_TABLOLARI] + [
            "CREATE TABLE demo_yolculuk (pickup_lat DOUBLE, pickup_lon DOUBLE, dropoff_lat DOUBLE, dropoff_lon DOUBLE, "
            "pickup_hour INT, pickup_dow INT, is_weekend INT, passenger_count INT)",
            "CREATE TABLE demo_bolge (pickup_cluster INT, dropoff_cluster INT)",
            f"CREATE TABLE demo_girdi (trip_id BIGINT NOT NULL, fare_amount DOUBLE, split_set VARCHAR(8) NOT NULL, "
            f"{girdi_ddl}, SHARD_KEY (trip_id))"] + [
            f"CREATE TABLE demo_tahmin_{m} (trip_id BIGINT NOT NULL, predicted_value DOUBLE, actual_value DOUBLE, "
            f"SHARD_KEY (trip_id))" for m in MODEL_ADI],
        "yolculuk": f"INSERT INTO demo_yolculuk ({kolonlar})\nVALUES ({', '.join(repr(d) for d in degerler)})",
        "binis_bolgesi": en_yakin("binis"),
        "varis_bolgesi": en_yakin("varis"),
        "bolge": "INSERT INTO demo_bolge (pickup_cluster, dropoff_cluster) VALUES ({0}, {1})",
        "girdi": (f"INSERT INTO demo_girdi (trip_id, fare_amount, split_set, {', '.join(GIRDILER)})\n"
                  f"SELECT 1 AS trip_id, 0.0 AS fare_amount, 'test' AS split_set, t.* FROM (\n"
                  f"{_girdi_sql('demo_yolculuk', 'demo_bolge', yedek_hiz)}\n) t"),
    }


def kinetica_tahmin(y):
    import kinetica_common as kc
    import json
    db = kc.connect()
    if "kinetica" not in _bilgi:
        boyut = int(kc.scalar(db, "SELECT MAX(size_bucket) AS n FROM trip_features"))
        hiz = float(kc.scalar(db, YEDEK_HIZ_SQL))
        o = kc.query(db, """SELECT AVG(lat) AS a, STDDEV_POP(lat) AS b, AVG(lon) AS c, STDDEV_POP(lon) AS d FROM (
            SELECT pickup_lat AS lat, pickup_lon AS lon FROM clean_trips WHERE split_set = 'train'
            UNION ALL
            SELECT dropoff_lat AS lat, dropoff_lon AS lon FROM clean_trips WHERE split_set = 'train') u""")[0]
        _bilgi["kinetica"] = (boyut, hiz, tuple(float(v) for v in o.values()))
    boyut, hiz, olcek = _bilgi["kinetica"]
    s = kinetica_sorgulari(y, hiz, olcek)
    model_id = {m: f"kinetica_{m}_{BOYUT_HARFI[boyut]}" for m in MODEL_ADI}
    try:
        for q in s["hazirlik"]:
            kc.sql(db, q)
        bas = time.perf_counter()   # boş tabloların kurulması sayılmaz, yolculuğun gönderilmesiyle başlar
        kc.sql(db, s["yolculuk"])
        bolge = s["bolge"].format(int(kc.scalar(db, s["binis_bolgesi"])), int(kc.scalar(db, s["varis_bolgesi"])))
        kc.sql(db, bolge)
        kc.sql(db, s["girdi"])
        # Hakan'ın regresyon UDF'i: modeli Kinetica'nın içinde yükler ve tahmin eder
        ucret = {}
        for m, algoritma in MODEL_ADI.items():
            kc.run_udf(db, kc.PROC_REGRESS, inputs=["demo_girdi"], outputs=[f"demo_tahmin_{m}"],
                       params={"phase": "predict", "algorithm": algoritma, "model_id": model_id[m],
                               "features": ",".join(GIRDILER), "hyperparams": json.dumps({})},
                       input_columns={"demo_girdi": ["trip_id", "fare_amount", "split_set"] + GIRDILER}, poll=0.2)
            ucret[f"ucret_{m}"] = kc.scalar(db, f"SELECT predicted_value FROM demo_tahmin_{m}")
        satir = {**kc.query(db, "SELECT pickup_cluster, dropoff_cluster, haversine_km FROM demo_girdi")[0], **ucret}
        sure = time.perf_counter() - bas
    finally:
        kc.drop(db, *KINETICA_TABLOLARI)
    gosterilen = ";\n\n".join([
        s["yolculuk"], "-- Biniş bölgesi\n" + s["binis_bolgesi"], "-- Varış bölgesi\n" + s["varis_bolgesi"],
        bolge, s["girdi"],
        "-- Eğitilmiş model Kinetica'nın içinde çalışan Python fonksiyonuyla (UDF) kullanılır\n"
        + "\n".join(f"EXECUTE_PROC {kc.PROC_REGRESS}(phase = predict, model_id = {i})" for i in model_id.values())])
    return _sonuc(satir, gosterilen, boyut, sure)


# ------------------------------------------------------------------------ ortak
SISTEMLER = {"vertica": vertica_tahmin, "kinetica": kinetica_tahmin, "bigquery": bigquery_tahmin}


def _sonuc(satir, sorgu, boyut, sure):
    """sure: yolculuğun gönderilmesinden iki modelin cevabının gelmesine kadar geçen saniye (bağlanma hariç)"""
    return {"ucret": {m: float(satir[f"ucret_{m}"]) for m in MODEL_ADI}, "binis_bolgesi": int(satir["pickup_cluster"]),
            "varis_bolgesi": int(satir["dropoff_cluster"]), "mesafe_km": float(satir["haversine_km"]),
            "sorgu": sorgu, "boyut": boyut, "sure": sure}


def tahmin_al(sistem, yolculuk):
    """Hata olsa da istisna fırlatmaz: sayfa çökmesin, diğer sistemler çalışmaya devam etsin."""
    try:
        return SISTEMLER[sistem](yolculuk)
    except Exception as e:  # noqa: BLE001
        with _kilit:
            _bilgi.pop(sistem, None)   # veritabanı yeniden yüklenmiş olabilir, bilgiyi tazele
        return {"hata": aciklama(e), "teknik": f"{type(e).__name__}: {str(e)[:600]}"}


def aciklama(e):
    """Hatayı herkesin anlayacağı bir cümleye çevirir."""
    m = f"{type(e).__name__} {e}".lower()
    if isinstance(e, ModuleNotFoundError):
        return f"Gerekli kütüphane kurulu değil: {e.name}"
    if isinstance(e, KeyError) and "KINETICA" in str(e):
        return ".env dosyasında Kinetica bilgileri yok"
    if "credentials" in m or "reauth" in m:
        return "Google hesabıyla giriş yapılmamış"
    if "403" in m or "access denied" in m or "permission" in m:
        return "Bu hesabın yetkisi yok"
    if re.search(r"password|authentication|unauthorized|401", m):
        return "Kullanıcı adı ya da şifre yanlış"
    if re.search(r"refused|timed? ?out|unreachable|unavailable|connection|connect|resolve", m):
        return "Bağlanılamadı, veritabanı açık mı?"
    if re.search(r"not found|does not exist|no such file|not exist|bulunamad", m):
        return "Tablo ya da eğitilmiş model bulunamadı"
    return "Beklenmeyen bir hata oldu"
