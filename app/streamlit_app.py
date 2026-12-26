"""NYC taksi ücreti demosu. Çalıştırma (repo kök klasöründen): streamlit run app/streamlit_app.py"""
from pathlib import Path

import streamlit as st

from durum import durumlar
from ortak import SISTEM_ADI

st.set_page_config(page_title="NYC Taxi ML", page_icon="🚕", layout="wide")
st.html(Path(__file__).with_name("stil.css"))

SAYFALAR = [
    st.Page("sayfalar/karsilastirma.py", title="Karşılaştırma", icon=":material/bar_chart:", default=True),
    st.Page("sayfalar/tahmin.py", title="Ücret Tahmini", icon=":material/local_taxi:"),
]
acik = st.navigation(SAYFALAR, position="hidden")

with st.sidebar:
    st.html('<div class="marka"><span class="ik">local_taxi</span><span><b>NYC Taxi ML</b>'
            '<span>In-Database ML Benchmark</span></span></div>')
    for i, sayfa in enumerate(SAYFALAR):
        with st.container(key="menu-acik" if sayfa.title == acik.title else f"menu-{i}"):
            st.page_link(sayfa)
    with st.container(key="durum"):
        satirlar = "".join(f'<div class="{"acik" if d else ""}"><i></i>{SISTEM_ADI[s]} <em>{"Çevrimiçi" if d else "Çevrimdışı"}</em></div>'
                           for s, d in durumlar().items())
        st.html(f'<div class="durum"><b>Veritabanı durumları</b>{satirlar}</div>')

acik.run()
