"""Ek olcumler: karmasik sorgu sureleri, RAM ve disk kullanimi.

  python benchmark/ekstra_olcum.py kinetica bigquery     (yalnizca Kinetica acikken)
  python benchmark/ekstra_olcum.py vertica               (yalnizca Vertica acikken)
  python benchmark/ekstra_olcum.py ozet                  (uc sistemi yan yana yazar)

Sonuclar: benchmark/EKSTRA_OLCUM.md

Sorgular yalnizca okur ve uc sistemde birebir ayni metindir. Her sorgu 1 isinma + 3 olcum.
Hazir cevap (sonuc onbellegi) Kinetica ve BigQuery'de kapatilir.
RAM: Random Forest bir kez egitilirken konteynerin en yuksek bellegi. Deneme modelinin adi
ram_denemesi'dir, projenin modellerine ve tablolarina dokunulmaz.
"""
import json
import re
import statistics
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SONUC = REPO / "benchmark" / "results"      # commit edilmez
for k in ("vertica", "kinetica"):
    sys.path.insert(0, str(REPO / "systems" / k))

ISINMA, TEKRAR = 1, 3
TABLOLAR = ["raw_trips", "clean_trips", "trip_zones", "zone_hour_speed", "trip_features"]
GIRDILER = ("pickup_lat, pickup_lon, dropoff_lat, dropoff_lon, haversine_km, manhattan_km, bearing_deg, "
            "pickup_hour, pickup_dow, is_weekend, is_rush_hour, is_jfk, is_lga, is_ewr, passenger_count, "
            "pickup_cluster, dropoff_cluster, zone_hour_avg_speed_kmh")

# Bolge = yaklasik 1 km'lik kare. K-means bolgeleri sistemden sisteme biraz degistigi icin kullanilmadi,
# boylece uc sistemin cevaplari birebir karsilastirilabilir.
SORGULAR = {
    "S1": ("Gruplama: gun ve saate gore ortalama ucret ve mesafe", """
SELECT pickup_dow, pickup_hour, COUNT(*) AS adet, AVG(fare_amount) AS ort_ucret, AVG(haversine_km) AS ort_km
FROM trip_features
GROUP BY pickup_dow, pickup_hour
ORDER BY pickup_dow, pickup_hour"""),
    "S2": ("Iki buyuk tabloyu birlestirme: en yogun 10 rota", """
SELECT bin_lat, bin_lon, var_lat, var_lon, COUNT(*) AS adet, AVG(fare_amount) AS ort_ucret,
       SUM(mil) * 1.609344 * 3600 / SUM(saniye) AS ort_hiz
FROM (
    SELECT CAST(FLOOR(f.pickup_lat * 100) AS INT) AS bin_lat, CAST(FLOOR(f.pickup_lon * 100) AS INT) AS bin_lon,
           CAST(FLOOR(f.dropoff_lat * 100) AS INT) AS var_lat, CAST(FLOOR(f.dropoff_lon * 100) AS INT) AS var_lon,
           f.fare_amount, c.trip_distance_mi AS mil, c.trip_duration_sec AS saniye
    FROM trip_features f
    JOIN clean_trips c ON c.trip_id = f.trip_id
) t
GROUP BY bin_lat, bin_lon, var_lat, var_lon
ORDER BY adet DESC, bin_lat, bin_lon, var_lat, var_lon
LIMIT 10"""),
    "S3": ("Pencere fonksiyonu: her gun-saatin en pahali 3 yolculugu", """
SELECT pickup_dow, COUNT(*) AS adet, SUM(fare_amount) AS toplam_ucret, MIN(fare_amount) AS en_dusuk
FROM (
    SELECT pickup_dow, fare_amount,
           ROW_NUMBER() OVER (PARTITION BY pickup_dow, pickup_hour ORDER BY fare_amount DESC, trip_id) AS sira
    FROM trip_features
) t
WHERE sira <= 3
GROUP BY pickup_dow
ORDER BY pickup_dow"""),
    "S4": ("Alt sorgu + birlestirme: bolge-saat ortalamasinin 2 katindan pahali yolculuklar", """
SELECT COUNT(*) AS adet, AVG(y.fare_amount) AS ort_ucret, AVG(o.ort_ucret) AS bolge_ortalamasi
FROM (
    SELECT CAST(FLOOR(pickup_lat * 100) AS INT) AS lat_no, CAST(FLOOR(pickup_lon * 100) AS INT) AS lon_no,
           pickup_hour, fare_amount
    FROM trip_features
) y
JOIN (
    SELECT lat_no, lon_no, pickup_hour, AVG(fare_amount) AS ort_ucret
    FROM (
        SELECT CAST(FLOOR(pickup_lat * 100) AS INT) AS lat_no, CAST(FLOOR(pickup_lon * 100) AS INT) AS lon_no,
               pickup_hour, fare_amount
        FROM trip_features
    ) a
    GROUP BY lat_no, lon_no, pickup_hour
) o ON o.lat_no = y.lat_no AND o.lon_no = y.lon_no AND o.pickup_hour = y.pickup_hour
WHERE y.fare_amount > 2 * o.ort_ucret + 0.0001"""),
}


def yaz(*a):
    print(*a, flush=True)


# ------------------------------------------------------------------ RAM
_BIRIM = {"B": 1, "KIB": 2**10, "MIB": 2**20, "GIB": 2**30, "KB": 1e3, "MB": 1e6, "GB": 1e9}


def ram_gb(konteyner):
    """docker stats'in gosterdigi bellek (GiB)."""
    c = subprocess.run(["docker", "stats", "--no-stream", "--format", "{{.MemUsage}}", konteyner],
                       capture_output=True, text=True, timeout=30)
    m = re.match(r"\s*([\d.]+)\s*([A-Za-z]+)", c.stdout)
    if not m:
        raise RuntimeError(f"docker stats okunamadi: {c.stdout} {c.stderr}")
    return float(m[1]) * _BIRIM[m[2].upper()] / 2**30


class RamIzle:
    """with blogu suresince bellegi yaklasik 2 saniyede bir okur."""
    def __init__(self, konteyner):
        self.k, self.okunan, self.dur = konteyner, [], threading.Event()

    def _dongu(self):
        while not self.dur.is_set():
            try:
                self.okunan.append(ram_gb(self.k))
            except Exception as e:  # noqa: BLE001
                yaz("   (RAM okunamadi:", e, ")")
            self.dur.wait(0.3)

    def __enter__(self):
        self.t = threading.Thread(target=self._dongu, daemon=True)
        self.t.start()
        return self

    def __exit__(self, *a):
        self.dur.set()
        self.t.join(35)


def calisan_konteynerler():
    c = subprocess.run(["docker", "ps", "--format", "{{.Names}}"], capture_output=True, text=True, timeout=30)
    return set(c.stdout.split())


# ------------------------------------------------------------- sistemler
class Vertica:
    konteyner, diger = "vertica-node", "kinetica"

    def __init__(self):
        import vertica_common as vc
        self.vc, self.b = vc, vc.connect()

    def sorgu(self, q):
        return [list(r.values()) for r in self.vc.query(self.b, q)], {}

    def disk(self):
        r = self.vc.query(self.b, "SELECT anchor_table_name AS t, SUM(used_bytes) AS b FROM projection_storage GROUP BY 1")
        return {x["t"]: int(x["b"]) for x in r if x["t"] in TABLOLAR}

    def rf_egit(self):
        vc, b = self.vc, self.b
        if not int(vc.scalar(b, "SELECT COUNT(*) FROM tables WHERE table_name = 'trip_features_train'")):
            raise RuntimeError("trip_features_train tablosu yok")
        vc.sql(b, "DROP MODEL IF EXISTS ram_denemesi")
        try:
            vc.sql(b, f"SELECT RF_REGRESSOR('ram_denemesi', 'trip_features_train', 'fare_amount', '{GIRDILER}' "
                      f"USING PARAMETERS ntree=10, max_depth=6, sampling_size=0.8, mtry=18, max_breadth=64, min_leaf_size=1)")
        finally:
            vc.sql(b, "DROP MODEL IF EXISTS ram_denemesi")


class Kinetica:
    konteyner, diger = "kinetica", "vertica-node"

    def __init__(self):
        import kinetica_common as kc
        self.kc, self.db = kc, kc.connect()

    def sorgu(self, q):
        r = self.kc.check(self.db.execute_sql(q, encoding="json", options={"results_caching": "false"}), "sorgu")
        d = json.loads(r["json_encoded_response"])
        n = len(d.get("column_headers", []))
        return [list(s) for s in zip(*[d.get(f"column_{i + 1}", []) for i in range(n)])], {}

    def disk(self):
        """Tablolarin diskteki (PERSIST katmani) boyutu. Nesne adi: @tablo@surum[kolon][parca]"""
        toplam = dict.fromkeys(TABLOLAR, 0)
        for x in self.kc.query(self.db, "SELECT id, size FROM ki_catalog.ki_tiered_objects WHERE tier = 'PERSIST'"):
            t = str(x["id"]).lstrip("@").split("@")[0]
            if t in toplam:
                toplam[t] += int(x["size"])
        return toplam

    def rf_egit(self):
        kc = self.kc
        g = GIRDILER.split(", ")
        hp = {"n_estimators": 10, "max_depth": 6, "max_samples": 0.8, "seed": 42, "n_jobs": -1}
        kc.run_udf(self.db, kc.PROC_REGRESS, inputs=["trip_features"],
                   params={"phase": "train", "algorithm": "random_forest", "model_id": "ram_denemesi",
                           "features": ",".join(g), "hyperparams": json.dumps(hp)},
                   input_columns={"trip_features": ["trip_id", "fare_amount", "split_set"] + g})


class BigQuery:
    konteyner = None

    def __init__(self):
        from google.cloud import bigquery
        self.bq, self.c = bigquery, bigquery.Client(project="vtys-bq-benchmark")

    def sorgu(self, q):
        a = self.bq.QueryJobConfig(default_dataset="vtys-bq-benchmark.nyc_taxi", use_query_cache=False)
        j = self.c.query(q, job_config=a)
        s = [list(r.values()) for r in j.result(timeout=300)]
        return s, {"sunucu_sn": round((j.ended - j.started).total_seconds(), 3),
                   "okunan_mb": round((j.total_bytes_processed or 0) / 1e6, 1)}

    def disk(self):
        s, _ = self.sorgu("SELECT table_id, size_bytes FROM `vtys-bq-benchmark.nyc_taxi.__TABLES__`")
        return {t: int(b) for t, b in s if t in TABLOLAR}


SISTEMLER = {"vertica": Vertica, "kinetica": Kinetica, "bigquery": BigQuery}


# ----------------------------------------------------------------- olcum
def duz(satirlar):
    return [[None if v is None else float(v) for v in s] for s in satirlar]


def olc(ad):
    yaz(f"\n=== {ad.upper()} ===")
    sinif = SISTEMLER[ad]
    acik = calisan_konteynerler() if sinif.konteyner else set()
    if sinif.konteyner and sinif.diger in acik:
        raise SystemExit(f"Once digerini kapat: docker stop {sinif.diger}  (ikisi birden acikken olcum adil olmaz)")
    s = sinif()
    boyut = int(s.sorgu("SELECT MAX(size_bucket) AS n FROM trip_features")[0][0][0])
    satir = int(s.sorgu("SELECT COUNT(*) AS n FROM trip_features")[0][0][0])
    yaz(f"Yuklu veri: boyut {boyut}, {satir} temiz satir")
    if boyut != 3:
        raise SystemExit("10M verisi yuklu degil, olcum yapilmadi.")
    sonuc = {"sistem": ad, "zaman": datetime.now().isoformat(timespec="seconds"), "satir": satir, "sorgular": {}}
    dosya = SONUC / f"sonuc_{ad}.json"

    def kaydet():
        dosya.write_text(json.dumps(sonuc, indent=1, ensure_ascii=False), encoding="utf-8")

    for no, (aciklama, q) in SORGULAR.items():
        try:
            sureler, ek, cevap = [], [], None
            for _ in range(ISINMA + TEKRAR):
                t = time.perf_counter()
                cevap, e = s.sorgu(q)
                sureler.append(round(time.perf_counter() - t, 3))
                ek.append(e)
            med = round(statistics.median(sureler[ISINMA:]), 3)
            sonuc["sorgular"][no] = {"aciklama": aciklama, "isinma": sureler[:ISINMA], "tekrarlar": sureler[ISINMA:],
                                     "medyan": med, "ek": ek, "cevap": duz(cevap)}
            yaz(f"  {no}  medyan {med:8.3f} sn  {sureler}  {aciklama}")
        except Exception as e:  # noqa: BLE001
            sonuc["sorgular"][no] = {"aciklama": aciklama, "hata": f"{type(e).__name__}: {str(e)[:800]}"}
            yaz(f"  {no}  HATA: {type(e).__name__}: {str(e)[:300]}")
        kaydet()
    try:
        sonuc["disk"] = s.disk()
        yaz("  Disk:", sonuc["disk"])
    except Exception as e:  # noqa: BLE001
        sonuc["disk"] = {"_hata": str(e)[:500]}
        yaz("  Disk HATA:", str(e)[:300])
    kaydet()
    if sinif.konteyner:
        try:
            bos = ram_gb(sinif.konteyner)
            yaz(f"  RAM (egitimden once): {bos:.2f} GB. Random Forest egitiliyor, 1-3 dakika surebilir...")
            t = time.perf_counter()
            with RamIzle(sinif.konteyner) as r:
                s.rf_egit()
            sonuc["ram"] = {"once_gb": round(bos, 2), "tepe_gb": round(max(r.okunan), 2), "okuma": len(r.okunan),
                            "egitim_sn": round(time.perf_counter() - t, 1), "seri": [round(x, 2) for x in r.okunan]}
            yaz(f"  RAM tepe: {sonuc['ram']['tepe_gb']} GB ({len(r.okunan)} okuma)")
        except Exception as e:  # noqa: BLE001
            sonuc["ram"] = {"_hata": f"{type(e).__name__}: {str(e)[:600]}"}
            yaz("  RAM HATA:", str(e)[:300])
        kaydet()
    yaz(f"{ad} BITTI -> {dosya}")


def ayni_mi(a, b):
    return len(a) == len(b) and all(
        len(x) == len(y) and all(abs(p - q) <= 1e-6 * max(1, abs(p), abs(q)) for p, q in zip(x, y)) for x, y in zip(a, b))


def ozet():
    v = {}
    for ad in SISTEMLER:
        d = SONUC / f"sonuc_{ad}.json"
        if d.exists():
            v[ad] = json.loads(d.read_text(encoding="utf-8"))
    yaz("\nMedyan (sn)   " + "".join(f"{a:>12}" for a in v))
    for no, (aciklama, _) in SORGULAR.items():
        c = [x["sorgular"].get(no, {}) for x in v.values()]
        cevaplar = [x["cevap"] for x in c if "cevap" in x]
        ayni = all(ayni_mi(cevaplar[0], x) for x in cevaplar[1:]) if len(cevaplar) > 1 else None
        yaz(f"{no:<14}" + "".join(f"{x.get('medyan', 'HATA'):>12}" for x in c)
            + ("" if ayni is None else "   cevaplar AYNI" if ayni else "   cevaplar FARKLI") + f"   {aciklama}")
    for ad, x in v.items():
        yaz(f"{ad}: RAM {x.get('ram', '-') if 'tepe_gb' not in x.get('ram', {}) else x['ram']['tepe_gb']} | disk {x.get('disk')}")


if __name__ == "__main__":
    SONUC.mkdir(parents=True, exist_ok=True)
    istenen = sys.argv[1:]
    if not istenen or set(istenen) - set(SISTEMLER) - {"ozet"}:
        raise SystemExit(__doc__)
    for ad in istenen:
        ozet() if ad == "ozet" else olc(ad)
    yaz("HEPSI BITTI")
