"""Rapor bolum 5: Vertica'da sakli yordam, tetikleyici ve hata yakalama ornegi.

Yalnizca 'rapor' semasinda calisir (her calistirmada silinip yeniden kurulur), projenin tablolarina dokunmaz.
Cikti: benchmark/results/vtys_araclari_vertica.txt
Calistirma (repo kokunden): python benchmark/vtys_araclari_vertica.py
"""
import sys
import time
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")
REPO = Path(__file__).resolve().parents[1]
SONUC = REPO / "benchmark" / "results"      # commit edilmez
SONUC.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(REPO / "systems" / "vertica"))
import vertica_common as vc  # noqa: E402

SATIRLAR = []


def yaz(*a):
    s = " ".join(str(x) for x in a)
    print(s, flush=True)
    SATIRLAR.append(s)
    (SONUC / "vtys_araclari_vertica.txt").write_text("\n".join(SATIRLAR) + "\n", encoding="utf-8")


TABLOLAR = """
CREATE TABLE rapor.gelen_yolculuk (
    trip_id INT, pickup_datetime TIMESTAMP, dropoff_datetime TIMESTAMP,
    pickup_lat FLOAT, pickup_lon FLOAT, passenger_count INT, fare_amount FLOAT);
CREATE TABLE rapor.gecerli_yolculuk (
    trip_id INT, pickup_datetime TIMESTAMP, dropoff_datetime TIMESTAMP,
    pickup_lat FLOAT, pickup_lon FLOAT, passenger_count INT, fare_amount FLOAT);
CREATE TABLE rapor.hata_kaydi (kayit_zamani TIMESTAMP, trip_id INT, mesaj VARCHAR(500))"""

YORDAM_KONTROL = """
CREATE OR REPLACE PROCEDURE rapor.yolculuk_kontrol()
LANGUAGE PLvSQL AS $$
DECLARE
    v_mesaj VARCHAR(500);
BEGIN
    -- 1) Kurallara uymayan yolculuklari nedeniyle birlikte kayda al
    PERFORM INSERT INTO rapor.hata_kaydi
        SELECT SYSDATE, trip_id,
               CASE WHEN fare_amount NOT BETWEEN 2.5 AND 500 THEN 'Ucret 2,5-500 dolar disinda'
                    WHEN passenger_count NOT BETWEEN 1 AND 6 THEN 'Yolcu sayisi 1-6 disinda'
                    WHEN dropoff_datetime <= pickup_datetime THEN 'Inis binisten once'
                    ELSE 'Konum New York disinda' END
        FROM rapor.gelen_yolculuk
        WHERE fare_amount NOT BETWEEN 2.5 AND 500
           OR passenger_count NOT BETWEEN 1 AND 6
           OR dropoff_datetime <= pickup_datetime
           OR pickup_lat NOT BETWEEN 40.49 AND 40.92
           OR pickup_lon NOT BETWEEN -74.27 AND -73.69;
    -- 2) Uyanlari temiz tabloya aktar
    PERFORM INSERT INTO rapor.gecerli_yolculuk
        SELECT * FROM rapor.gelen_yolculuk
        WHERE fare_amount BETWEEN 2.5 AND 500
          AND passenger_count BETWEEN 1 AND 6
          AND dropoff_datetime > pickup_datetime
          AND pickup_lat BETWEEN 40.49 AND 40.92
          AND pickup_lon BETWEEN -74.27 AND -73.69;
    -- 3) Islenen satirlari gelen kutusundan sil
    PERFORM DELETE FROM rapor.gelen_yolculuk;
    PERFORM COMMIT;
EXCEPTION
    WHEN OTHERS THEN
        GET STACKED DIAGNOSTICS v_mesaj = MESSAGE_TEXT;
        PERFORM INSERT INTO rapor.hata_kaydi VALUES (SYSDATE, NULL, v_mesaj);
        PERFORM COMMIT;
END;
$$"""

YORDAM_EKLE = """
CREATE OR REPLACE PROCEDURE rapor.yolculuk_ekle(p_id INT, p_binis VARCHAR, p_inis VARCHAR,
    p_lat FLOAT, p_lon FLOAT, p_yolcu INT, p_ucret VARCHAR)
LANGUAGE PLvSQL AS $$
DECLARE
    v_mesaj VARCHAR(500);
BEGIN
    PERFORM INSERT INTO rapor.gelen_yolculuk
        SELECT p_id, p_binis::TIMESTAMP, p_inis::TIMESTAMP, p_lat, p_lon, p_yolcu, p_ucret::FLOAT;
    PERFORM COMMIT;
EXCEPTION
    WHEN OTHERS THEN
        -- Hata programi durdurmaz: nedeni kayda alinir
        GET STACKED DIAGNOSTICS v_mesaj = MESSAGE_TEXT;
        PERFORM INSERT INTO rapor.hata_kaydi VALUES (SYSDATE, p_id, v_mesaj);
        PERFORM COMMIT;
END;
$$"""

TETIKLEYICI = ["CREATE SCHEDULE rapor.her_dakika USING CRON '* * * * *'",
               "CREATE TRIGGER rapor.yolculuk_tetik ON SCHEDULE rapor.her_dakika "
               "EXECUTE PROCEDURE rapor.yolculuk_kontrol() AS DEFINER"]

ORNEK = [
    "1, '2016-01-15 08:10:00', '2016-01-15 08:25:00', 40.7580, -73.9855, 1, '12.5'",
    "2, '2016-01-15 09:00:00', '2016-01-15 09:40:00', 40.6413, -73.7781, 2, '52'",
    "3, '2016-01-15 10:00:00', '2016-01-15 10:12:00', 40.7527, -73.9772, 1, '-8'",
    "4, '2016-01-15 11:00:00', '2016-01-15 11:20:00', 40.7484, -73.9857, 9, '14'",
    "5, '2016-01-15 12:30:00', '2016-01-15 12:05:00', 40.7060, -74.0088, 1, '10'",
    "6, '2016-01-15 13:00:00', '2016-01-15 13:15:00', 40.7681, -73.9819, 1, 'on dolar'",
]


def calistir(b, baslik, q):
    try:
        vc.sql(b, q)
        yaz("TAMAM ", baslik)
        return True
    except Exception as e:  # noqa: BLE001
        yaz("HATA  ", baslik, "->", str(e)[:600].replace("\n", " "))
        return False


def goster(b, tablo, sira):
    r = vc.query(b, f"SELECT * FROM rapor.{tablo} ORDER BY {sira}")
    yaz(f"\n{tablo}: {len(r)} satir")
    for x in r:
        yaz("   ", " | ".join(str(v) for v in x.values()))


def adet(b, t):
    return int(vc.scalar(b, f"SELECT COUNT(*) FROM rapor.{t}"))


b = vc.connect()
yaz(vc.version(b))
for q in ("DROP TRIGGER IF EXISTS rapor.yolculuk_tetik", "DROP SCHEDULE IF EXISTS rapor.her_dakika",
          "DROP SCHEMA IF EXISTS rapor CASCADE"):
    try:
        vc.sql(b, q)
    except Exception:  # noqa: BLE001  ilk calistirmada sema henuz yok
        pass
calistir(b, "sema", "CREATE SCHEMA rapor")
for t in TABLOLAR.split(";"):
    calistir(b, t.strip().split("(")[0].strip(), t.strip())
calistir(b, "sakli yordam: yolculuk_kontrol", YORDAM_KONTROL)
calistir(b, "sakli yordam: yolculuk_ekle", YORDAM_EKLE)

yaz("\n--- COPY + REJECTED DATA: 5 satirlik dosyada 3 bozuk satir ---")
BOZUK = """101,2016-01-15 08:10:00,1,12.5
102,tarih degil,1,9.0
103,2016-01-15 09:30:00,iki,14.0
104,2016-01-15 10:00:00,2,on dolar
105,2016-01-15 11:00:00,3,22.0
"""
calistir(b, "tablo", "CREATE TABLE rapor.yuklenen (trip_id INT, pickup_datetime TIMESTAMP, passenger_count INT, fare_amount FLOAT)")
KOPYA = "COPY rapor.yuklenen FROM STDIN DELIMITER ',' REJECTED DATA AS TABLE rapor.reddedilen"
try:
    with b.cursor() as c:
        c.copy(KOPYA, BOZUK)
    yaz("TAMAM ", KOPYA)
    goster(b, "yuklenen", "trip_id")
    r = vc.query(b, "SELECT row_number, rejected_data, rejected_reason FROM rapor.reddedilen ORDER BY row_number")
    yaz(f"\nreddedilen: {len(r)} satir")
    for x in r:
        yaz("   ", " | ".join(str(v).strip() for v in x.values()))
except Exception as e:  # noqa: BLE001
    yaz("HATA  ", KOPYA, "->", str(e)[:600].replace("\n", " "))

yaz("\n--- Hata yakalama: 6 yolculuk ekleniyor, 6. yolculugun ucreti 'on dolar' ---")
for i, o in enumerate(ORNEK, 1):
    calistir(b, f"CALL rapor.yolculuk_ekle({o})", f"CALL rapor.yolculuk_ekle({o})")
goster(b, "gelen_yolculuk", "trip_id")
goster(b, "hata_kaydi", "kayit_zamani, trip_id")

yaz("\n--- Tetikleyici: her dakika yolculuk_kontrol() ---")
kuruldu = all([calistir(b, q, q) for q in TETIKLEYICI])
if kuruldu:
    yaz("En fazla 150 saniye bekleniyor, elle hicbir sey cagrilmiyor...")
    t = time.time()
    while time.time() - t < 150 and adet(b, "gelen_yolculuk"):
        time.sleep(3)
    if adet(b, "gelen_yolculuk"):
        yaz("Tetikleyici bu surede calismadi, yordam elle cagriliyor.")
        calistir(b, "CALL rapor.yolculuk_kontrol()", "CALL rapor.yolculuk_kontrol()")
    else:
        yaz(f"Tetikleyici {time.time() - t:.0f} saniye sonra kendiliginden calisti.")
else:
    calistir(b, "CALL rapor.yolculuk_kontrol()", "CALL rapor.yolculuk_kontrol()")
goster(b, "gelen_yolculuk", "trip_id")
goster(b, "gecerli_yolculuk", "trip_id")
goster(b, "hata_kaydi", "kayit_zamani, trip_id")

yaz("\n--- Tetikleyici kaldiriliyor (surekli calismasin) ---")
calistir(b, "DROP TRIGGER", "DROP TRIGGER rapor.yolculuk_tetik")
calistir(b, "DROP SCHEDULE", "DROP SCHEDULE rapor.her_dakika")
b.close()
yaz("BITTI")
