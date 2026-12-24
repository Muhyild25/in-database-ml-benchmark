"""Vertica yardimcilari: baglanti, SQL dosyasi calistirma ve sorgu araclari."""
import os
import re
from pathlib import Path

import vertica_python
from dotenv import load_dotenv

HERE = Path(__file__).resolve().parent            # systems/vertica
REPO = HERE.parents[1]                             # repo koku
SQL_DIR = REPO / "common" / "sql" / "vertica"
RESULTS_DIR = REPO / "benchmark" / "results"


def connect():
    for p in (REPO / ".env", HERE / ".env"):
        if p.exists():
            load_dotenv(p)
            break
    return vertica_python.connect(
        host=os.environ.get("VERTICA_HOST", "127.0.0.1"),
        port=int(os.environ.get("VERTICA_PORT", "5433")),
        database=os.environ.get("VERTICA_DB", "vertica_db"),
        user=os.environ.get("VERTICA_USER", "dbadmin"),
        password=os.environ.get("VERTICA_PASS", ""),
        autocommit=True,
        tlsmode="disable",
    )


def version(conn):
    with conn.cursor() as cur:
        cur.execute("SELECT version()")
        row = cur.fetchone()
        return row[0] if row else ""


def sql(conn, q):
    with conn.cursor() as cur:
        cur.execute(q)


def query(conn, q):
    with conn.cursor("dict") as cur:
        cur.execute(q)
        return cur.fetchall()


def scalar(conn, q):
    with conn.cursor() as cur:
        cur.execute(q)
        row = cur.fetchone()
        return row[0] if row else None


def count(conn, table):
    return int(scalar(conn, f"SELECT COUNT(*) FROM {table}"))


def drop(conn, *tables):
    for t in tables:
        sql(conn, f"DROP TABLE IF EXISTS {t} CASCADE")


def split_statements(text):
    text = re.sub(r"--[^\n]*", "", text)
    return [s.strip() for s in text.split(";") if s.strip()]


def run_sql_file(conn, name):
    stmts = split_statements((SQL_DIR / name).read_text(encoding="utf-8"))
    out = None
    for s in stmts:
        if re.match(r"^\s*(SELECT|WITH)\b", s, re.I):
            out = query(conn, s)
        else:
            sql(conn, s)
    return out
