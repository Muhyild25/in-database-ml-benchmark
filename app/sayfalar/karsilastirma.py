"""Sayfa 1: Hangi veritabanı daha hızlı, hangisi daha doğru? Kayıtlı ölçümleri gösterir."""
import json

import plotly.graph_objects as go
import streamlit as st

from ortak import (ADIMLAR, MODEL, SARI, SISTEM_ADI, VERI, YAZI, adim_sureleri, grafik_ayari, kart_basligi, kivilcim, lejant,
                   logo, olcumler, ozet_karti, renk, sayfa_basligi, sn, tr)

veri = olcumler()
boyutlar = veri["boyutlar"]
YEREL = ["vertica", "kinetica"]

with sayfa_basligi("Sistem Karşılaştırması", "Vertica, Kinetica ve BigQuery performans analizi"):
    with st.container(key="boyut"):
        secim = st.segmented_control("Veri boyutu", list(boyutlar), default="1", required=True,
                                     label_visibility="collapsed", format_func=lambda b: boyutlar[b]["ad"])
boyut = boyutlar[secim]

# ------------------------------------------------------------------ özet kartları
toplam = {s: [sum(veri[s]["sure"][b].values()) for b in boyutlar] for s in SISTEM_ADI}
sira = list(boyutlar).index(secim)
hizli, yavas = sorted(YEREL, key=lambda s: toplam[s][sira])
hatalar = {(s, m): h for s in SISTEM_ADI for m, h in veri[s]["hata"][secim].items()}
dogru, dogru_model = min(hatalar, key=lambda a: hatalar[a]["mae"])
gecerli = [b["temiz"] / b["ham"] * 100 for b in boyutlar.values()]

k1, k2, k3 = st.columns(3, gap="small")
with k1:
    ozet_karti(f"En hızlı sistem ({boyut['ad']})", SISTEM_ADI[hizli],
               f"{SISTEM_ADI[yavas]}'dan {tr(toplam[yavas][sira] / toplam[hizli][sira], 1)} kat hızlı",
               sn(toplam[hizli][sira]), renk(hizli), "#04222a" if hizli == "vertica" else "#fff",
               kivilcim(toplam[hizli], renk(hizli)))
with k2:
    en_dogru = hatalar[dogru, dogru_model]
    ozet_karti(f"En düşük hata ({boyut['ad']})", SISTEM_ADI[dogru],
               f"{MODEL[dogru_model]}, RMSE {tr(en_dogru['rmse'])} $", f"MAE {tr(en_dogru['mae'])} $", renk(dogru), "#fff",
               kivilcim([veri[dogru]["hata"][b][dogru_model]["mae"] for b in boyutlar], renk(dogru)))
with k3:
    ozet_karti(f"Temizlenen veri ({boyut['ad']})", tr(boyut["temiz"], 0),
               f"{tr(boyut['ham'] - boyut['temiz'], 0)} satır ayıklandı", f"%{tr(gecerli[sira], 1)} geçerli",
               "#f7b928", "#1a1503", kivilcim([b["temiz"] for b in boyutlar.values()], SARI))

uclu = {s: adim_sureleri(veri, s, secim) for s in SISTEM_ADI}


def eksen_adi(fig, ad="saniye"):
    """Soldaki sayıların birimini yazar."""
    fig.update_yaxes(title=dict(text=ad, standoff=16, font=dict(size=12)), automargin=True)
    return fig


def kisa_sure(v):
    return tr(v, 1) if v < 100 else tr(v, 0)


# ------------------------------------------------- üç sistem yan yana ve ölçeklenme
sol, sag = st.columns(2, gap="small")
with sol.container(key="kart-uclu", height="stretch"):
    kart_basligi(f"Üç veritabanı yan yana ({boyut['ad']})", "view_column", "saniye", cizgili=False)
    satirlar = "".join(f"<tr><td>{ad}</td>" + "".join(f'<td class="s">{kisa_sure(uclu[s][k])}</td>' for s in uclu) + "</tr>"
                       for k, (ad, _) in ADIMLAR.items())
    toplamlar = "".join(f'<td class="s"><b>{kisa_sure(sum(d.values()))}</b></td>' for d in uclu.values())
    st.html('<div class="tablo"><table><thead><tr><th>Adım</th>'
            + "".join(f'<th class="s">{logo(s, kucuk=True)}{SISTEM_ADI[s]}</th>' for s in uclu)
            + f"</tr></thead><tbody>{satirlar}<tr><td><b>Toplam</b></td>{toplamlar}</tr></tbody></table></div>")

with sag.container(key="kart-buyume", height="stretch"):
    kart_basligi("Ölçeklenme (sn)", sag=lejant(SISTEM_ADI), cizgili=False)
    fig = go.Figure()
    for s, saydam in (("bigquery", None), ("kinetica", "rgba(155,81,238,"), ("vertica", "rgba(20,174,203,")):
        # BigQuery başka bir donanımda (bulutta) çalıştığı için kesik çizgiyle gösterilir
        dolgu = {} if saydam is None else dict(
            fill="tozeroy", fillgradient=dict(type="vertical", colorscale=[[0, saydam + "0)"], [1, saydam + "0.38)"]]))
        fig.add_scatter(name=SISTEM_ADI[s], x=[b["ad"] for b in boyutlar.values()], y=toplam[s], mode="lines+markers",
                        line=dict(color=renk(s), width=2.5, shape="spline", smoothing=0.7, dash=None if saydam else "dash"),
                        marker=dict(size=9), cliponaxis=False, customdata=[sn(v) for v in toplam[s]],
                        hovertemplate="%{x} yolculuk<br>" + SISTEM_ADI[s] + ": %{customdata}<extra></extra>", **dolgu)
        for b, v in zip(boyutlar.values(), toplam[s]):
            fig.add_annotation(x=b["ad"], y=v, text=f"<b>{sn(v)}</b>", showarrow=False, yshift=-18 if s == "vertica" else 18,
                               xshift={"1M": 28, "10M": -28}.get(b["ad"], 0), font=dict(size=12, color=YAZI),
                               bgcolor="#1f2a38", bordercolor="#34414f", borderpad=2)
    grafik_ayari(fig, 300)
    fig.update_xaxes(range=[-0.08, 2.08])
    fig.update_yaxes(range=[-110, 1010], tickvals=[0, 200, 400, 600, 800])
    st.plotly_chart(eksen_adi(fig), config={"displayModeBar": False})
buyume = {s: t[-1] / t[0] for s, t in toplam.items()}
veri_kati = boyutlar["3"]["ham"] / boyutlar["1"]["ham"]
st.caption(f"1M'den 10M'ye çıkınca veri {tr(veri_kati, 0)} kat büyüyor. Toplam süre Vertica'da {tr(buyume['vertica'], 1)}, Kinetica'da "
           f"{tr(buyume['kinetica'], 1)}, BigQuery'de {tr(buyume['bigquery'], 1)} kat artıyor. Kesik çizgi, BigQuery'nin bulutta çalıştığını gösterir. Süreler üç ölçümün ortancası. Regresyon ve "
           "Forest, o modelin eğitimi ile tahmininin toplamıdır.")

# ------------------------------------------------------------------ aşama süreleri
sol, sag = st.columns(2, gap="small")
with sol.container(key="kart-sure", height="stretch"):
    kart_basligi("Vertica ve Kinetica Aşama Süreleri", sag=lejant(YEREL), cizgili=False)
    fig = go.Figure()
    for s in YEREL:
        y = list(uclu[s].values())
        fig.add_bar(name=SISTEM_ADI[s], x=[ad for ad, _ in ADIMLAR.values()], y=y, marker=dict(color=renk(s), cornerradius=4),
                    text=[kisa_sure(v) for v in y], textposition="outside", cliponaxis=False,
                    textfont=dict(size=12, color=YAZI), hovertemplate="%{x}<br>" + SISTEM_ADI[s] + ": %{text} sn<extra></extra>")
    fig.update_layout(barmode="group", bargap=0.28, bargroupgap=0.06)
    st.plotly_chart(eksen_adi(grafik_ayari(fig, 270)), config={"displayModeBar": False})

with sag.container(key="kart-bigquery", height="stretch"):
    kart_basligi("BigQuery Aşama Süreleri", sag=lejant(["bigquery"]), cizgili=False)
    y = list(uclu["bigquery"].values())
    fig = go.Figure(go.Bar(x=[ad for ad, _ in ADIMLAR.values()], y=y, marker=dict(color=renk("bigquery"), cornerradius=4), width=0.55,
                           text=[kisa_sure(v) for v in y], textposition="outside", cliponaxis=False,
                           textfont=dict(size=12, color=YAZI), hovertemplate="%{x}: %{text} sn<extra></extra>"))
    st.plotly_chart(eksen_adi(grafik_ayari(fig, 270)), config={"displayModeBar": False})
st.caption("Süreler saniye. Vertica ve Kinetica aynı bilgisayarda çalıştı, BigQuery ise Google'ın bulutunda, bambaşka bir donanımda. Bu yüzden süreler "
           "birebir karşılaştırılamaz. BigQuery'nin yükleme süresine dosyanın internetten gönderilmesi de dahil.")

# ---------------------------------------------- karmaşık sorgular, bellek ve disk (yalnızca 10M'de ölçüldü)
ek = json.loads((VERI / "ek_olcumler.json").read_text(encoding="utf-8"))


def uclu_cubuk(adlar, degerler, birim):
    """Üç sistemi yan yana çubuklarla gösterir. Ölçülemeyen değerin (None) yerinde "bulutta" yazar."""
    fig = go.Figure()
    for s in SISTEM_ADI:
        y = degerler[s]
        fig.add_bar(name=SISTEM_ADI[s], x=adlar, y=[v or 0 for v in y], marker=dict(color=renk(s), cornerradius=4),
                    text=["bulutta" if v is None else tr(v, 2 if v < 1 else 1) for v in y], textposition="outside", cliponaxis=False,
                    textfont=dict(size=12, color=YAZI), hovertemplate="%{x}<br>" + SISTEM_ADI[s] + ": %{text} " + birim + "<extra></extra>")
    fig.update_layout(barmode="group", bargap=0.28, bargroupgap=0.06)
    return eksen_adi(grafik_ayari(fig, 270), "saniye" if birim == "sn" else birim)


sol, sag = st.columns(2, gap="small")
with sol.container(key="kart-sorgu", height="stretch"):
    kart_basligi("Karmaşık sorgu (10M, sn)", sag=lejant(SISTEM_ADI), cizgili=False)
    st.plotly_chart(uclu_cubuk(list(ek["sorgu_adi"].values()),
                               {s: [ek[s]["sorgu"][k] for k in ek["sorgu_adi"]] for s in SISTEM_ADI}, "sn"),
                    config={"displayModeBar": False})
with sag.container(key="kart-kaynak", height="stretch"):
    kart_basligi("Bellek ve disk (10M, GB)", sag=lejant(SISTEM_ADI), cizgili=False)
    st.plotly_chart(uclu_cubuk(["RAM (en yüksek)", "Disk"], {s: [ek[s]["ram"], ek[s]["disk"]] for s in SISTEM_ADI}, "GB"),
                    config={"displayModeBar": False})
st.caption("Bu iki kart yalnızca 10M veride ölçüldü, üstteki veri boyutu düğmesinden etkilenmez. Üç sisteme aynı SQL gönderildi ve üçü de aynı "
           "cevabı verdi. Süreler üç ölçümün ortancası, BigQuery'de internette geçen zaman da dahil. RAM, Random Forest eğitilirken görülen en "
           "yüksek değer. BigQuery bulutta çalıştığı için RAM'i ölçülemez. Disk, beş tablonun toplamı. Vertica 22, Kinetica 13 kolon yükledi. "
           "BigQuery'ninki kendi bildirdiği tablo boyutudur, birebir karşılaştırılamaz.")

# ---------------------------------------------------------------- doğruluk tablosu
with st.container(key="kart-dogruluk"):
    kart_basligi("Model doğruluk metrikleri", "table_chart", f"{tr(boyut['test'], 0)} test yolculuğunda", cizgili=False)
    en_iyi = {o: (max if o == "r2" else min)(h[o] for h in hatalar.values()) for o in ("rmse", "mae", "r2")}

    def hucre(h, olcu):
        yazi = tr(h[olcu], 3) if olcu == "r2" else f"{tr(h[olcu])} $"
        return f'<td class="s{" iyi" if h[olcu] == en_iyi[olcu] else ""}">{yazi}</td>'

    satirlar = "".join(f"<tr><td>{logo(s, kucuk=True)}{SISTEM_ADI[s]}</td><td>{MODEL[m]}</td>"
                       f"{hucre(h, 'rmse')}{hucre(h, 'mae')}{hucre(h, 'r2')}</tr>" for (s, m), h in hatalar.items())
    st.html('<div class="tablo"><table><thead><tr><th>Sistem</th><th>Model</th><th class="s">RMSE</th><th class="s">MAE</th>'
            f'<th class="s">R²</th></tr></thead><tbody>{satirlar}<tr class="soluk"><td>Temel model</td>'
            f'<td>Hep ortalama ücreti söyler</td><td class="s">{tr(veri["temel_model_rmse"][secim])} $</td>'
            f'<td class="s">{tr(veri["temel_model_mae"][secim])} $</td><td class="s">0,000</td></tr></tbody></table></div>')
st.caption(f"Neden {tr(boyut['test'], 0)}? {boyut['ad']} veride temizlikten sonra {tr(boyut['temiz'], 0)} yolculuk kaldı. Yüzde 80'iyle "
           f"modeller eğitildi. Kalan yüzde 20'si, yani {tr(boyut['test'], 0)} yolculuk, modeller hiç görmeden sınav için ayrıldı.")
st.caption("MAE, tahminin gerçek ücretten ortalama kaç dolar saptığıdır. RMSE büyük hataları öne çıkarır. "
           "İkisinde de küçük olan iyidir. R² 1'e ne kadar yakınsa o kadar iyidir. Sarı olanlar en iyisi.")
