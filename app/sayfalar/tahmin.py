"""Sayfa 2: Seçilen yolculuğun ücretini üç veritabanına canlı sorar."""
import json
import queue
import threading
import time
from datetime import datetime
from html import escape
from math import asin, cos, radians, sin, sqrt

import plotly.graph_objects as go
import streamlit as st

import veritabanlari as vt
from ortak import (KIRMIZI, MODEL, SARI, SISTEM_ADI, VERI, kart_basligi, kivilcim, logo, olcumler, renk,
                   sayfa_basligi, sn, stil, tr)

YERLER = {   # enlem, boylam
    "Times Square": (40.7580, -73.9855), "Central Park (güney girişi)": (40.7681, -73.9819),
    "Grand Central": (40.7527, -73.9772), "Empire State": (40.7484, -73.9857),
    "Wall Street": (40.7060, -74.0088), "Harlem": (40.8079, -73.9454),
    "Brooklyn Köprüsü (Brooklyn ayağı)": (40.7003, -73.9897),
    "JFK Havalimanı": (40.6413, -73.7781), "LaGuardia Havalimanı": (40.7769, -73.8740),
    "Newark Havalimanı": (40.6895, -74.1745),
}
GUNLER = {"Pazartesi": 1, "Salı": 2, "Çarşamba": 3, "Perşembe": 4, "Cuma": 5, "Cumartesi": 6, "Pazar": 0}
KAYIT = VERI / "kayitli_tahminler.json"

BEKLEME_SN = 90   # bir veritabanı bu sürede cevap vermezse beklenmez

TUR = {"vertica": "Kendi bilgisayarımızda", "kinetica": "Kendi bilgisayarımızda", "bigquery": "Google'ın bulutunda"}

sayfa_basligi("Canlı Ücret Tahmini", "NYC Yellow Taxi, veritabanı içi modellerin karşılaştırması").html(
    '<div class="haplar"><span class="hap">Veri: <b>Ocak 2016</b></span><span class="hap">Mod: <b>Canlı tahmin</b></span></div>')

sol, sag = st.columns(2, gap="small")
with sol.container(key="kart-form", height="stretch"):
    kart_basligi("Tahmin parametreleri", "tune")
    c1, c2 = st.columns(2)
    binis = c1.selectbox("Biniş noktası", list(YERLER), key="binis")
    varis = c2.selectbox("Varış noktası", [y for y in YERLER if y != binis], index=6, key="varis")
    c1, c2, c3 = st.columns(3)
    gun = c1.selectbox("Gün", list(GUNLER), index=4, key="gun")
    saat = c2.selectbox("Saat", range(24), index=8, format_func=lambda s: f"{s:02d}:00", key="saat")
    yolcu = c3.selectbox("Yolcu sayısı", range(1, 7), key="yolcu")
    sistemler = st.pills("Sorulacak veritabanları", list(SISTEM_ADI), default=list(SISTEM_ADI),
                         selection_mode="multi", format_func=SISTEM_ADI.get)
    bas = st.button("Tahmin Et", type="primary", icon=":material/local_taxi:", width="stretch", disabled=not sistemler)

(a, b), (c, d) = YERLER[binis], YERLER[varis]
ra, rb, rc, rd = map(radians, (a, b, c, d))
mesafe = 2 * 6371 * asin(sqrt(sin((rc - ra) / 2) ** 2 + cos(ra) * cos(rc) * sin((rd - rb) / 2) ** 2))   # yalnızca haritada yazar
yogun = GUNLER[gun] not in (0, 6) and (7 <= saat <= 9 or 16 <= saat <= 19)   # modeldeki is_rush_hour ile aynı kural

with sag.container(key="kart-harita", height="stretch"):
    kart_basligi("Rota ve NYC haritası", sag=f"Kuş uçuşu: <b>{tr(mesafe, 1)} km</b>")
    harita = go.Figure()
    # Parlayan çizgi: üstte ince ve parlak, altta kalın ve saydam
    for kalinlik, saydamlik in ((14, 0.16), (8, 0.28), (3.5, 1)):
        harita.add_scattermap(lat=[a, c], lon=[b, d], mode="lines", line=dict(width=kalinlik, color=SARI), opacity=saydamlik, hoverinfo="skip")
    harita.add_scattermap(lat=[a, c], lon=[b, d], mode="markers", marker=dict(size=30, color=[SARI, KIRMIZI], opacity=0.3), hoverinfo="skip")
    harita.add_scattermap(lat=[a, c], lon=[b, d], mode="markers", marker=dict(size=15, color=[SARI, KIRMIZI]),
                          text=[f"Biniş: {binis}", f"Varış: {varis}"], hoverinfo="text")
    fark = max(abs(a - c) * 1.6, abs(b - d))
    yakinlik = next((z for sinir, z in [(0.02, 12.7), (0.05, 11.7), (0.1, 10.8), (0.25, 9.8)] if fark < sinir), 9)
    harita.update_layout(map=dict(style="carto-darkmatter", center=dict(lat=(a + c) / 2, lon=(b + d) / 2), zoom=yakinlik),
                         height=322, margin=dict(l=0, r=0, t=0, b=0), showlegend=False, paper_bgcolor="rgba(0,0,0,0)")
    st.plotly_chart(harita, config={"displayModeBar": False, "scrollZoom": True})
    with st.container(key="etiketler"):
        yogun_etiket = f'<span class="cerceveli" style="--renk:{SARI};--acik:{SARI}">Yoğun saat</span>' if yogun else ""
        st.html(f'<div class="etiketler"><span class="cerceveli" style="--renk:{SARI};--acik:{SARI}">Biniş: {binis}</span>'
                f'<span class="cerceveli" style="--renk:{KIRMIZI};--acik:#ff8f80">Varış: {varis}</span>{yogun_etiket}</div>')

yolculuk = {"binis": YERLER[binis], "varis": YERLER[varis], "saat": saat, "gun": GUNLER[gun], "yolcu": yolcu}
anahtar = f"{binis}|{varis}|{gun}|{saat}|{yolcu}"


def kayitlar():
    try:
        return json.loads(KAYIT.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def kaydet(yeni):
    """Canlı cevapları saklar: sunumda bir veritabanı kapanırsa aynı yolculuğun son cevabı gösterilir."""
    hepsi = kayitlar()
    for s, c in yeni.items():
        hepsi.setdefault(anahtar, {})[s] = {**c, "zaman": datetime.now().strftime("%d.%m.%Y %H:%M")}
    KAYIT.write_text(json.dumps(hepsi, ensure_ascii=False, indent=1), encoding="utf-8")


def kart(yer, sistem, cevap, durum=""):
    """Bir veritabanının kartı. cevap yoksa durum yazısı gösterilir."""
    def ciz(govde, sinif=""):
        yer.html(f'<div class="kutu vt {sinif}" {stil(sistem)}><div class="kim">{logo(sistem)}<span><b>{SISTEM_ADI[sistem]}</b>'
                 f'<small>{TUR[sistem]}</small></span></div>{govde}</div>')

    if cevap is None:
        ciz(f'<div class="mesaj">{durum}</div>', "soruluyor" if durum == "Cevap bekleniyor..." else "")
        return
    kayitli = kayitlar().get(anahtar, {}).get(sistem) if "hata" in cevap else None
    if "hata" in cevap and not kayitli:
        ciz(f'<div class="mesaj">{escape(cevap["hata"])}</div><div class="not">Ayrıntısı aşağıdaki sorgu bölümünde.</div>')
        return
    c = kayitli or cevap
    olcum, boyut = olcumler(), str(c["boyut"])
    govde = '<div class="iki">'
    for m, ad in MODEL.items():
        h = olcum[sistem]["hata"].get(boyut, {}).get(m)
        mae = f"MAE {tr(h['mae'])} $" if h else ""
        govde += f'<div><span>{ad}</span><b>{tr(c["ucret"][m])} $</b><span>{mae}</span></div>'
    govde += "</div>"
    if kayitli:
        govde += (f'<div class="not"><b>Kayıtlı cevap</b>, {kayitli["zaman"]}. Şu an canlı cevap yok: {escape(cevap["hata"])}</div>')
    # İki ayrı süre: bu tıklamadaki tek yolculuk (canlı) ve test verisinin tamamı (kayıtlı ölçüm)
    sureler = {b: sum(v[f"predict_{m}"] for m in MODEL) for b, v in olcum[sistem]["sure"].items()}
    toplu = f"{tr(olcum['boyutlar'][boyut]['test'], 0)} test yolculuğunda <b>{sn(sureler[boyut])}</b>"
    canli = f'<span class="cerceveli">Bu tahmin {sn(c["sure"])} sürdü</span>' if "sure" in c else ""
    govde += (f'<div class="altlik">{canli}<div class="toplu"><span>{toplu}</span>'
              f'{kivilcim(list(sureler.values()), renk(sistem), g=46)}</div></div>')
    ciz(govde)


def sorgu_bolumu(cevaplar):
    """Veritabanlarında çalışan sorgular, cevap alınamadıysa nedeni."""
    with st.expander("Çalışan SQL sorgusunu görüntüle", icon=":material/terminal:"):
        gosterilecek = [s for s in SISTEM_ADI if s in cevaplar]
        for s, sekme in zip(gosterilecek, st.tabs([SISTEM_ADI[s] for s in gosterilecek])):
            c = cevaplar[s]
            sekme.code(c.get("sorgu") or c["teknik"], language="sql" if "sorgu" in c else None, wrap_lines="sorgu" not in c)


yerler = {s: y.empty() for s, y in zip(SISTEM_ADI, st.columns(3, gap="small"))}
if bas:
    st.session_state["cevap"] = (anahtar, {})
    for s in SISTEM_ADI:
        kart(yerler[s], s, None, "Cevap bekleniyor..." if s in sistemler else "Bu sefer sorulmadı")
    # Hepsine aynı anda sorulur, cevabı gelen hemen gösterilir
    gelen, bekleyen, bitis = queue.Queue(), set(sistemler), time.monotonic() + BEKLEME_SN
    for s in sistemler:
        threading.Thread(target=lambda s=s: gelen.put((s, vt.tahmin_al(s, yolculuk))), daemon=True).start()
    while bekleyen:
        try:
            s, cevap = gelen.get(timeout=max(bitis - time.monotonic(), 0.1))
        except queue.Empty:
            for s in bekleyen:
                gelen.put((s, {"hata": "Cevap çok gecikti", "teknik": f"{BEKLEME_SN} saniyede cevap gelmedi"}))
            continue
        if s not in bekleyen:
            continue
        bekleyen.discard(s)
        st.session_state["cevap"][1][s] = cevap
        kart(yerler[s], s, cevap)
    canli = {s: c for s, c in st.session_state["cevap"][1].items() if "hata" not in c}
    if canli:
        kaydet(canli)
    sorgu_bolumu(st.session_state["cevap"][1])
elif st.session_state.get("cevap", ("",))[0] == anahtar:
    # Sayfa yeniden çizildiğinde aynı yolculuğun cevapları kaybolmasın
    cevaplar = st.session_state["cevap"][1]
    for s in SISTEM_ADI:
        kart(yerler[s], s, cevaplar.get(s), "Bu sefer sorulmadı")
    sorgu_bolumu(cevaplar)
else:
    for s in SISTEM_ADI:
        kart(yerler[s], s, None, "Tahmin Et'e basınca sorulacak")

st.caption("**Bu tahmin**, tek yolculuğun gönderilip iki modelin cevabının gelmesine kadar geçen süredir ve her basışta değişir. "
           "Kinetica'da Python'un açılmasını, BigQuery'de internette geçen zamanı da içerir. Asıl hız karşılaştırması bu değil, "
           "altındaki toplu süredir: test için ayrılan yolculukların hepsini tahmin etme süresi. O ve MAE, tekrarlı ölçümlerden gelir. Canlı tahmin yalnızca gösterim amaçlıdır, "
           "performans ölçümlerine dahil edilmemiştir.")
st.caption("Modeller Ocak 2016 verisiyle eğitildi, tahminler bugünün taksi fiyatı değildir. Haritadaki çizgi kuş uçuşu yoldur, "
           "verimizde taksinin hangi sokaklardan geçtiği yok.")
