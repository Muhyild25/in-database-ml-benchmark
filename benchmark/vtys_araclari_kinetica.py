"""Rapor bolum 5 (Kinetica): UDF yordami, hatali girdiyle cagri ve zamanlanmis SQL yordami.

Yalnizca rapor_ ile baslayan kucuk tablolari kullanir ve sonunda siler. Projenin tablolarina ve
modellerine dokunmaz (deneme modelinin adi: rapor_deneme). Cikti: benchmark/results/vtys_araclari_kinetica.txt
Calistirma (repo kokunden): python benchmark/vtys_araclari_kinetica.py
"""
import json
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SONUC = REPO / "benchmark" / "results"      # commit edilmez
SONUC.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(REPO / "systems" / "kinetica"))
import kinetica_common as kc  # noqa: E402

GIRDI = ["haversine_km", "pickup_hour", "is_jfk", "passenger_count"]
KOLON = {"rapor_girdi": ["trip_id", "fare_amount", "split_set"] + GIRDI}
SATIRLAR = []


def yaz(*a):
    s = " ".join(str(x) for x in a)
    print(s, flush=True)
    SATIRLAR.append(s)
    (SONUC / "vtys_araclari_kinetica.txt").write_text("\n".join(SATIRLAR) + "\n", encoding="utf-8")


def cagir(baslik, tablo="rapor_girdi", cikti=(), **params):
    """UDF'i cagirir, Kinetica'nin durumunu ve hata mesajini oldugu gibi yazar. Program durmaz."""
    p = {"phase": "train", "algorithm": "linear_regression", "model_id": "rapor_deneme",
         "features": ",".join(GIRDI), "hyperparams": "{}", **params}
    yaz(f"\n> {baslik}")
    yaz(f"  execute_proc('kin_regress', tablo={tablo}, phase={p['phase']}, algorithm={p['algorithm']}, model_id={p['model_id']})")
    try:
        ad = f"ki_home.{tablo}"
        r = kc.check(db.execute_proc(proc_name=kc.PROC_REGRESS, params=p, bin_params={}, input_table_names=[ad],
                                     input_column_names={ad: KOLON["rapor_girdi"]}, output_table_names=list(cikti),
                                     options={}), "execute_proc")
        no, durum = r["run_id"], "running"
        while durum in ("running", "none"):
            time.sleep(0.3)
            st = db.show_proc_status(run_id=no)
            durum = st["overall_statuses"].get(no, "none")
        yaz("  Durum :", durum)
        for v in st.get("messages", {}).get(no, {}).values():
            if v:
                yaz("  Mesaj :", str(v)[:500])
        for parca in (st.get("outputs", {}) or {}).get(no, {}).values():
            hata = parca.get("stderr") if isinstance(parca, dict) else parca
            satir = [x for x in (hata if isinstance(hata, list) else str(hata or "").splitlines()) if str(x).strip()]
            if satir and durum != "complete":
                yaz("  Python:", str(satir[-1])[:500])
        if durum == "complete":
            s = {}
            for v in st.get("results", {}).get(no, {}).values():
                s.update(v)
            yaz("  Sonuc :", {k: v for k, v in s.items() if k.endswith(("_rows", "_fit_ms", "_predict_ms"))})
        return durum
    except Exception as e:  # noqa: BLE001
        yaz("  Kinetica istegi reddetti:", str(e)[:600].replace("\n", " "))
        return "red"


def dene(baslik, q):
    try:
        kc.sql(db, q)
        yaz("TAMAM ", baslik)
        return True
    except Exception as e:  # noqa: BLE001
        yaz("HATA  ", baslik, "->", str(e)[:600].replace("\n", " "))
        return False


def goster(tablo):
    r = kc.query(db, f"SELECT * FROM {tablo} ORDER BY trip_id")
    yaz(f"\n{tablo}: {len(r)} satir")
    for x in r:
        yaz("   ", " | ".join(str(v) for v in x.values()))


def temizle():
    for q in ("DROP PROCEDURE rapor_kontrol",):
        try:
            kc.sql(db, q)
        except Exception:  # noqa: BLE001  yordam yoksa sorun degil
            pass
    for t in ("rapor_girdi", "rapor_tahmin", "rapor_gelen", "rapor_gecerli", "rapor_hata"):
        try:
            kc.sql(db, f"DROP TABLE IF EXISTS {t}")
        except Exception as e:  # noqa: BLE001
            yaz("Silinemedi:", t, str(e)[:200])


db = kc.connect()
yaz("Kinetica", kc.version(db))
temizle()
try:
    yaz("\n--- 1) Yordam: kayitli Python UDF'i ---")
    yaz("kin_regress kayitli mi:", db.has_proc(proc_name=kc.PROC_REGRESS).get("proc_exists"))
    kc.sql(db, f"CREATE TABLE rapor_girdi AS SELECT trip_id, fare_amount, split_set, {', '.join(GIRDI)} "
               "FROM trip_features LIMIT 20000")
    kc.sql(db, "CREATE TABLE rapor_tahmin (trip_id BIGINT NOT NULL, predicted_value DOUBLE, actual_value DOUBLE, "
               "SHARD_KEY (trip_id))")
    cagir("Dogru cagri: egitim")
    cagir("Dogru cagri: tahmin", cikti=["rapor_tahmin"], phase="predict")

    yaz("\n--- 2) Hata yakalama: ayni yordam hatali girdilerle ---")
    cagir("Olmayan algoritma", algorithm="olmayan_algoritma")
    cagir("Egitilmemis model", cikti=["rapor_tahmin"], phase="predict", model_id="egitilmemis_model")
    cagir("Olmayan tablo", tablo="olmayan_tablo")
    durum = cagir("Hatalardan sonra tekrar dogru cagri")
    yaz("  Veritabani calismaya devam ediyor:", "EVET" if durum == "complete" else "HAYIR")

    yaz("\n--- 3) Tetikleyici yerine zamanlanmis SQL yordami (30 saniyede bir) ---")
    kol = "trip_id BIGINT, passenger_count INT, fare_amount DOUBLE"
    dene("tablolar", f"CREATE TABLE rapor_gelen ({kol})")
    dene("tablolar", f"CREATE TABLE rapor_gecerli ({kol})")
    dene("tablolar", "CREATE TABLE rapor_hata (trip_id BIGINT, mesaj VARCHAR(64))")
    dene("4 yolculuk eklendi (2'si hatali)", "INSERT INTO rapor_gelen (trip_id, passenger_count, fare_amount) "
         "VALUES (1, 1, 12.5), (2, 2, 52.0), (3, 1, -8.0), (4, 9, 14.0)")
    kural = "fare_amount BETWEEN 2.5 AND 500 AND passenger_count BETWEEN 1 AND 6"
    yordam = f"""CREATE PROCEDURE rapor_kontrol
BEGIN
    INSERT INTO rapor_hata (trip_id, mesaj)
    SELECT trip_id, CASE WHEN fare_amount BETWEEN 2.5 AND 500 THEN 'Yolcu sayisi 1-6 disinda'
                         ELSE 'Ucret 2,5-500 dolar disinda' END
    FROM rapor_gelen WHERE NOT ({kural});
    INSERT INTO rapor_gecerli (trip_id, passenger_count, fare_amount)
    SELECT trip_id, passenger_count, fare_amount FROM rapor_gelen WHERE {kural};
    DELETE FROM rapor_gelen;
END
EXECUTE FOR EVERY 30 SECONDS"""
    yaz(yordam)
    if dene("CREATE PROCEDURE rapor_kontrol", yordam):
        yaz("En fazla 100 saniye bekleniyor, elle hicbir sey cagrilmiyor...")
        t = time.time()
        while time.time() - t < 100 and kc.count(db, "rapor_gelen"):
            time.sleep(2)
        if kc.count(db, "rapor_gelen"):
            yaz("Zamanlanmis calisma gorulmedi, yordam elle cagriliyor.")
            dene("EXECUTE PROCEDURE rapor_kontrol", "EXECUTE PROCEDURE rapor_kontrol")
        else:
            yaz(f"Yordam {time.time() - t:.0f} saniye sonra kendiliginden calisti.")
        for x in ("rapor_gelen", "rapor_gecerli", "rapor_hata"):
            goster(x)
except Exception as e:  # noqa: BLE001
    yaz("BEKLENMEYEN HATA:", type(e).__name__, str(e)[:800])
finally:
    temizle()
    yaz("\nrapor_ tablolari ve yordam silindi.")
yaz("BITTI")
