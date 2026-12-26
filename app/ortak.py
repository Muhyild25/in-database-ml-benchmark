"""Sayfaların ortak kullandığı renkler, adlar ve küçük yardımcılar."""
import base64
import json
from pathlib import Path

import streamlit as st

APP = Path(__file__).resolve().parent
VERI = APP / "data"

SISTEM_ADI = {"vertica": "Vertica", "kinetica": "Kinetica", "bigquery": "BigQuery"}
MODEL = {"lr": "Doğrusal regresyon", "rf": "Random Forest"}
# Sayfadaki bütün süreler bu adımlarla gösterilir: kısa ad, ölçüm dosyasındaki karşılığı.
# Regresyon ve Forest, o modelin eğitimi ile tahmininin toplamıdır.
ADIMLAR = {"load": ("Yükleme", ["load"]), "clean": ("Temizleme", ["clean"]), "cluster": ("K-means", ["cluster"]),
           "features": ("Özellikler", ["features"]), "lr": ("Regresyon", ["train_lr", "predict_lr"]),
           "rf": ("Forest", ["train_rf", "predict_rf"])}
# Her sistemin rengi bütün sayfalarda aynıdır. acik: koyu zeminde okunan yazı tonu
_RENK = {"vertica": "#14aecb", "kinetica": "#9b51ee", "bigquery": "#10b07a"}
_ACIK = {"vertica": "#5cd3ea", "kinetica": "#c9a2fa", "bigquery": "#4fdcab"}
SARI, KIRMIZI, YAZI, SOLUK = "#facc15", "#f8604c", "#f3f5f8", "#9ba7b6"


def renk(sistem):
    return _RENK[sistem]


def tr(sayi, basamak=2):
    """1234.5 -> 1.234,50"""
    return f"{sayi:,.{basamak}f}".replace(",", "_").replace(".", ",").replace("_", ".")


def sn(saniye):
    """Süreyi okunur biçimde yazar."""
    if saniye < 1:
        return f"{tr(saniye, 2)} sn"
    if saniye < 10:
        return f"{tr(saniye, 1)} sn"
    return f"{tr(saniye, 0)} sn"


def olcumler():
    """Üç sistemin kayıtlı ölçümleri. Eren, Cem ve Hakan'ın ölçüm dosyalarından hesaplandı."""
    return json.loads((VERI / "olcumler.json").read_text(encoding="utf-8"))


def adim_sureleri(veri, sistem, boyut):
    """Bir sistemin ADIMLAR'daki süreleri, sırayla."""
    d = veri[sistem]["sure"][boyut]
    return {k: sum(d[a] for a in parcalar) for k, (_, parcalar) in ADIMLAR.items()}


def grafik_ayari(fig, yukseklik):
    fig.update_layout(
        height=yukseklik, margin=dict(l=0, r=8, t=16, b=0), separators=",.", showlegend=False,
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font=dict(size=13, color=SOLUK, family="Inter, sans-serif"),
        hoverlabel=dict(font_size=13, bgcolor="#1f2a38", bordercolor="#34414f", font_color=YAZI))
    fig.update_xaxes(showgrid=False, zeroline=False, linecolor="#34414f")
    fig.update_yaxes(gridcolor="#2a3543", griddash="dash", zeroline=False)
    return fig


# ------------------------------------------------------------ kart parçaları (HTML)
def stil(sistem):
    return f'style="--renk:{renk(sistem)};--acik:{_ACIK[sistem]}"'


def logo(sistem, kucuk=False):
    """Sistemin baş harfi. Şirketlerin gerçek logoları kullanılmaz."""
    return f'<span class="logo{" kucuk" if kucuk else ""}" {stil(sistem)}>{SISTEM_ADI[sistem][0]}</span>'


def kart_basligi(metin, simge=None, sag="", cizgili=True):
    ik = f'<span class="ik">{simge}</span>' if simge else ""
    st.html(f'<div class="kb{" cizgili" if cizgili else ""}"><span>{ik}{metin}</span><small>{sag}</small></div>')


def lejant(sistemler):
    return "".join(f'<u {stil(s)}><i></i>{SISTEM_ADI[s]}</u>' for s in sistemler)


def kivilcim(degerler, cizgi_rengi, g=70, y=22):
    """Küçük çizgi grafik. Süs değildir: 1M, 3M ve 10M'deki gerçek değerleri çizer."""
    if len(degerler) < 2:
        return ""
    alt, ust = min(degerler), max(degerler)
    nokta = [(3 + i * (g - 6) / (len(degerler) - 1), y - 4 - (d - alt) / ((ust - alt) or 1) * (y - 8))
             for i, d in enumerate(degerler)]
    yol = " ".join(f"{x:.1f},{k:.1f}" for x, k in nokta)
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{g}" height="{y}" viewBox="0 0 {g} {y}"><polyline points="{yol}" fill="none" '
           f'stroke="{cizgi_rengi}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>'
           f'<circle cx="{nokta[-1][0]:.1f}" cy="{nokta[-1][1]:.1f}" r="2.5" fill="{cizgi_rengi}"/></svg>')
    return f'<img class="kivilcim" alt="" src="data:image/svg+xml;base64,{base64.b64encode(svg.encode()).decode()}">'


def ozet_karti(ust, deger, alt, rozet, rozet_rengi, rozet_yazisi="#fff", cizim=""):
    st.html(f'<div class="kutu ozet"><div class="ust"><span>{ust}</span><span class="rozet" '
            f'style="--renk:{rozet_rengi};--yazi:{rozet_yazisi}">{rozet}</span></div>'
            f'<div class="deger">{deger}</div><div class="alt"><span>{alt}</span>{cizim}</div></div>')


def sayfa_basligi(baslik, metin):
    """Sayfa başlığını yazar, sağ taraftaki boş yeri döndürür."""
    with st.container(key="baslik"):
        sol, sag = st.columns([5, 3], vertical_alignment="center")
    sol.html(f'<div class="sayfa"><h1>{baslik}</h1><p>{metin}</p></div>')
    return sag
