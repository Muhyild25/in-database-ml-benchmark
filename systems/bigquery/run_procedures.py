"""Saklı prosedürleri oluşturur ve hata yakalamayı dener.

Kullanım (depo kök klasöründen): python3 systems/bigquery/run_procedures.py
"""
from pathlib import Path

from google.cloud import bigquery

HERE = Path(__file__).resolve().parent
EXPECTED = ["TAMAM", "HATA", "TAMAM", "HATA", "HATA", "HATA"]


def main():
    client = bigquery.Client(project="vtys-bq-benchmark")
    client.query((HERE / "procedures.sql").read_text(encoding="utf-8")).result()
    print("Prosedürler oluşturuldu: sp_temiz_veri_kontrol, sp_ucret_tahmin\n")

    job = client.query((HERE / "procedures_test.sql").read_text(encoding="utf-8"))
    rows = list(job.result())
    for r in rows:
        tahmin = "" if r["tahmin"] is None else f"{r['tahmin']:.2f} $ "
        print(f"{r['sira']}. {r['deneme']:24s} {r['durum']:6s} {tahmin}{r['mesaj']}")

    ok = [r["durum"] for r in rows] == EXPECTED
    print(f"\nSonuç: {'BEKLENDİĞİ GİBİ' if ok else 'BEKLENENDEN FARKLI'} | "
          f"{(job.total_bytes_billed or 0) / 1e9:.2f} GB")


if __name__ == "__main__":
    main()
