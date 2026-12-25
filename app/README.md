# Demo uygulaması

Sorumlu: Hacı Ali

İki sayfalık Streamlit uygulaması:

1. **Karşılaştırma:** Kayıtlı ölçümlere göre hangi veritabanı daha hızlı, hangisi daha doğru.
2. **Ücret tahmini:** Seçilen yolculuğu Vertica, Kinetica ve BigQuery'ye canlı sorar, cevapları yan yana gösterir. Her veritabanı iki modeliyle de cevap verir.

1 her bilgisayarda çalışır. 2 için veritabanları açık olmalıdır. Biri kapalıysa sayfa çökmez, onun kartında nedeni yazar.

## Çalıştırma (repo kök klasöründen)

```
pip install streamlit plotly python-dotenv
python -m streamlit run app/streamlit_app.py
```

İlk açılışta terminal e-posta sorarsa boş bırakıp Enter'a basın. Harita için internet gerekir.

## Canlı tahmin için (Hakan'ın bilgisayarı)

1. `pip install vertica-python gpudb google-cloud-bigquery db-dtypes`
2. **Vertica ve Kinetica açık olmalı**, ikisinde de 1M veriyle `pipeline.py --size 1` en az bir kez çalışmış olmalı. Şifreler repo kökündeki `.env` dosyasından okunur (`VERTICA_...`, `KINETICA_...`).
3. **BigQuery:** Eren'in yetki verdiği Google hesabıyla bir kez `gcloud auth application-default login`. Gereken yetkiler: BigQuery Job User, BigQuery Data Viewer.

Uygulama hangi veri boyutu yüklüyse (1M, 3M, 10M) o boyutun modelini kendisi seçer. Tablolar yeniden yüklenirse uygulamayı kapatıp açın.

Kinetica'da yalnızca `demo_` ile başlayan beş küçük tablo oluşturulur ve tahminden sonra silinir. Vertica ve BigQuery'de tablo oluşturulmaz.

## Sunum için yedek

Her canlı cevap `app/data/kayitli_tahminler.json` dosyasına yazılır. Sunumda bir veritabanı cevap vermezse, aynı yolculuk daha önce sorulduysa kayıtlı cevap gösterilir ve kayıtlı olduğu belirtilir. Sunumdan önce göstereceğiniz yolculukları bir kez deneyin.

## Ölçümler hakkında sorulursa

- Her adım bir kez ısınma için, sonra üç kez ölçüldü. Gösterilen süre üç ölçümün ortancası.
- Vertica ve Kinetica aynı bilgisayarda (i5-14500HX, 16 GB RAM), aynı sınırlarla (8 çekirdek, 9 GB) ve sırayla çalıştı.
- Kinetica'da modeller Python koduyla çalışıyor. Süreye Python'un açılması ve verinin ona kopyalanması da dahil.
- Yüklemede Vertica 22, Kinetica 13 kolon aldı. Kinetica veriyi bellekte tuttuğu için yalnızca gerekenler yüklendi.
- BigQuery'nin yükleme süresine dosyanın internetten gönderilmesi de dahil.
- BigQuery'nin 1M Random Forest eğitimi ısınmada 1.073 sn, sonraki üç ölçümde 173-207 sn sürdü. Isınma sayılmadı.
- Kinetica'nın Random Forest eğitimi üç boyutta da, bellek kullanımı azaltıldıktan sonraki ikinci ölçümdür.

Neden 8 bölge seçildiği `notebooks/elbow_k_secimi.ipynb` dosyasında.

## Dosyalar

| Dosya | Ne yapar |
| --- | --- |
| `streamlit_app.py` | Uygulamayı başlatır |
| `sayfalar/` | İki sayfa |
| `veritabanlari.py` | Üç veritabanına bağlanıp tahmin alır |
| `ortak.py` | Renkler, adlar, ölçüm dosyasını okuma |
| `durum.py` | Sol menüdeki "çevrimiçi" bilgisi: veritabanının kapısı açık mı diye bakar |
| `stil.css`, `static/` | Görünüm ve yazı tipleri |
| `data/olcumler.json` | Üç sistemin ölçümleri (`benchmark_results_*.csv` dosyalarından hesaplandı) |

Kartlardaki "Bu tahmin ... sürdü" yazısı o tıklamada ölçülür (bağlanma hariç). Asıl hız karşılaştırması tekrarlı ölçümlerdir.

Canlı tahmin yalnızca gösterim amaçlıdır, performans ölçümlerine dahil değildir.
