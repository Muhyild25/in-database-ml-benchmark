"""Sol menüdeki "çevrimiçi" bilgisi: veritabanının kapısı gerçekten açık mı diye bakar.

Yalnızca bağlantı noktasını yoklar, giriş yapmaz ve sorgu çalıştırmaz.
"""
import os
import socket
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlparse

import streamlit as st

REPO = Path(__file__).resolve().parents[1]


def _ayarlar(sistem):
    """Ekibin bağlantı kodunun baktığı .env dosyaları, aynı sırayla."""
    try:
        from dotenv import dotenv_values
    except ModuleNotFoundError:
        return dict(os.environ)
    yollar = [REPO / ".env", REPO / "systems" / sistem / ".env"]
    if sistem == "kinetica":
        yollar.append(Path(r"C:\vtys\kinetica\.env"))
    dosya = next((y for y in yollar if y.exists()), None)
    return {**(dotenv_values(dosya) if dosya else {}), **os.environ}


def _acik_mi(adres, kapi):
    try:
        with socket.create_connection((adres, int(kapi)), timeout=0.6):
            return True
    except (OSError, ValueError):
        return False


def _vertica():
    a = _ayarlar("vertica")
    return _acik_mi(a.get("VERTICA_HOST") or "127.0.0.1", a.get("VERTICA_PORT") or 5433)


def _kinetica():
    url = urlparse(_ayarlar("kinetica").get("KINETICA_URL") or "http://127.0.0.1:9191")
    return _acik_mi(url.hostname or "127.0.0.1", url.port or (443 if url.scheme == "https" else 80))


def _bigquery():
    """Google hesabıyla giriş yapılmış mı ve internet var mı?"""
    klasor = Path(os.environ["APPDATA"]) if os.name == "nt" and "APPDATA" in os.environ else Path.home() / ".config"
    giris = Path(os.environ.get("GOOGLE_APPLICATION_CREDENTIALS")
                 or klasor / "gcloud" / "application_default_credentials.json")
    return giris.exists() and _acik_mi("bigquery.googleapis.com", 443)


@st.cache_data(ttl=15, show_spinner=False)
def durumlar():
    isler = {"vertica": _vertica, "kinetica": _kinetica, "bigquery": _bigquery}
    with ThreadPoolExecutor(3) as havuz:
        return dict(zip(isler, havuz.map(lambda f: f(), isler.values())))
