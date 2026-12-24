"""Kinetica yardimcilari: baglanti, SQL dosyasi calistirma, UDF kaydi ve calistirma."""
import json
import os
import re
import time
from pathlib import Path

import gpudb
from dotenv import load_dotenv

HERE = Path(__file__).resolve().parent            # systems/kinetica
REPO = HERE.parents[1]                             # repo koku
SQL_DIR = REPO / "common" / "sql" / "kinetica"
UDF_DIR = HERE / "udf"
RESULTS_DIR = REPO / "benchmark" / "results"

DEFAULT_SCHEMA = "ki_home"  # sema belirtilmeden olusturulan tablolarin semasi
UDF_ENV = "udfe_ml"
PROC_KMEANS = "kin_kmeans"
PROC_REGRESS = "kin_regress"


# ---------------------------------------------------------------- baglanti
def connect():
    for p in (REPO / ".env", HERE / ".env", Path(r"C:\vtys\kinetica\.env")):
        if p.exists():
            load_dotenv(p)
            break
    return gpudb.GPUdb(host=os.environ["KINETICA_URL"],
                       username=os.environ["KINETICA_USER"],
                       password=os.environ["KINETICA_PASS"])


def version(db):
    return db.show_system_properties()["property_map"].get("version.gpudb_core_version", "")


def check(resp, what="istek"):
    st = resp.get("status_info", {}) if isinstance(resp, dict) else {}
    if st.get("status") not in (None, "OK"):
        raise RuntimeError(f"{what}: {st.get('message')}")
    return resp


# ---------------------------------------------------------------- SQL
_CTAS = re.compile(r"^\s*CREATE\s+TABLE\s+(\S+)\s+AS\s+(SELECT\b.*)$", re.I | re.S)


def sql(db, q, what="SQL"):
    """SQL calistirir. CTAS 'AS SELECT' reddedilirse 'AS ( SELECT ... )' ile tekrar dener."""
    try:
        return check(db.execute_sql(q, encoding="json"), what)
    except Exception:
        m = _CTAS.match(q)
        if not m:
            raise
        q2 = f"CREATE TABLE {m.group(1)} AS (\n{m.group(2)}\n)"
        return check(db.execute_sql(q2, encoding="json"), what + " (AS ( ) ile)")


def query(db, q):
    """SELECT sonucunu [{kolon: deger}, ...] olarak dondurur."""
    r = sql(db, q)
    d = json.loads(r["json_encoded_response"])
    heads = d.get("column_headers", [])
    cols = [d.get(f"column_{i + 1}", []) for i in range(len(heads))]
    return [dict(zip(heads, row)) for row in zip(*cols)]


def scalar(db, q):
    rows = query(db, q)
    return next(iter(rows[0].values())) if rows else None


def count(db, table):
    return int(scalar(db, f"SELECT COUNT(*) AS n FROM {table}"))


def drop(db, *tables):
    for t in tables:
        sql(db, f"DROP TABLE IF EXISTS {t}")


def split_statements(text):
    """'--' yorumlarini atar, ';' ile ayirir. (Ortak SQL'lerde yorumlarda ';' yok.)"""
    text = re.sub(r"--[^\n]*", "", text)
    return [s.strip() for s in text.split(";") if s.strip()]


def run_sql_file(db, name):
    """common/sql/kinetica/<name> dosyasini calistirir. Son ifade SELECT ise satirlarini dondurur."""
    stmts = split_statements((SQL_DIR / name).read_text(encoding="utf-8"))
    out = None
    for s in stmts:
        if re.match(r"^\s*(SELECT|WITH)\b", s, re.I):
            out = query(db, s)
        else:
            sql(db, s, what=f"{name}: {s[:60]}")
    return out


# ---------------------------------------------------------------- UDF
def setup_environment(db, log=print):
    try:
        check(db.create_environment(environment_name=UDF_ENV), "create_environment")
        log(f"UDF ortami olusturuldu: {UDF_ENV}")
    except Exception as e:
        log(f"UDF ortami zaten var: {UDF_ENV} ({str(e)[:80]})")
    t = time.perf_counter()
    check(db.alter_environment(environment_name=UDF_ENV, action="install_package",
                               value="scikit-learn"), "scikit-learn kurulumu")
    log(f"scikit-learn kuruldu/guncel ({time.perf_counter() - t:.1f} s)")


def register_proc(db, proc, filename):
    if db.has_proc(proc_name=proc).get("proc_exists"):
        check(db.delete_proc(proc_name=proc), "delete_proc")
    files = {f: (UDF_DIR / f).read_bytes() for f in (filename, "udf_common.py")}
    check(db.create_proc(proc_name=proc, execution_mode="distributed", files=files,
                         command="python", args=[filename],
                         options={"set_environment": UDF_ENV}), f"create_proc {proc}")


_COLUMN_MODE = None  # calisan bicim ilk cagrida bulunur, sonra hep o kullanilir


def _execute_proc(db, proc, inputs, outputs, params, input_columns):
    """Kinetica kolon listesinde tablo adini sema ile bekliyor (ki_home.tablo).

    Sirasiyla sema'li ad, yalin ad ve kolon listesi olmadan (tum kolonlar) denenir.
    """
    global _COLUMN_MODE
    modes = {
        "qualified": lambda t: t if "." in t else f"{DEFAULT_SCHEMA}.{t}",
        "plain": lambda t: t,
        "all_columns": lambda t: t,
    }
    order = [_COLUMN_MODE] if _COLUMN_MODE else (list(modes) if input_columns else ["plain"])
    last = None
    for mode in order:
        name = modes[mode]
        cols = {} if mode == "all_columns" else {name(t): c for t, c in input_columns.items()}
        try:
            resp = check(db.execute_proc(proc_name=proc, params=params, bin_params={},
                                         input_table_names=[name(t) for t in inputs],
                                         input_column_names=cols,
                                         output_table_names=list(outputs), options={}),
                         f"execute_proc {proc}")
        except Exception as e:
            last = e
            if "input table list" in str(e) or "not exist" in str(e) or "not found" in str(e):
                continue
            raise
        if input_columns and _COLUMN_MODE is None:
            _COLUMN_MODE = mode
            print(f"    (UDF kolon secimi: {mode})", flush=True)
        return resp
    raise last


def run_udf(db, proc, inputs, outputs=(), params=None, input_columns=None, poll=0.5):
    """execute_proc + bitene kadar bekle. Segment sonuclarini birlestirip dondurur."""
    resp = _execute_proc(db, proc, inputs, outputs, params or {}, input_columns or {})
    run_id = resp["run_id"]
    status = "running"
    while status in ("running", "none"):
        time.sleep(poll)
        st = db.show_proc_status(run_id=run_id)
        status = st["overall_statuses"].get(run_id, "none")
    results = {}
    for _, res in st.get("results", {}).get(run_id, {}).items():
        results.update(res)
    if status != "complete":
        msgs = {k: v for k, v in st.get("messages", {}).get(run_id, {}).items() if v}
        raise RuntimeError(f"UDF {proc} durum={status}: {msgs}")
    return results


def seg_sum(results, suffix):
    return sum(float(v) for k, v in results.items() if k.endswith(suffix))
