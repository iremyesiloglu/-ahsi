# Düzce Erişilebilirlik POC

Düzce sokak görsellerinden kaldırımla ilgili dört sınıfı tespit eden YOLO tabanlı bir kanıt çalışması:

- `curb_ramp`
- `missing_ramp`
- `obstacle`
- `surface_problem`

## Veri durumu

- `data/ground_truth_150`: yalnızca Düzce'ye ait 68 başlangıç kaydı. Bunlardan 16
  görsel etiketli toplam 57 kutu içerir (`obstacle` 27, `missing_ramp` 16,
  `surface_problem` 11, `curb_ramp` 3); 46 görsel bilinçli boş negatif örnektir.
  Eskiden 6 karede tüm kareyi kaplayan sahte `obstacle` etiketleri (güven 0,25)
  vardı; bu 6 etiket dosyası `data/ground_truth_150/quarantine_pseudo_labels/`
  klasörüne taşındı ve `results/detections.json` içindeki 6 sahte kutu silindi
  (60 değil 54 sorun bulgusu, 3 rampa bilgisi). 68 kaydın 67'sinin GPS koordinatı
  vardır; eskiden GPS'siz olan 7 tespitli kare Düzce Merkez'e taşındı (3'ü aynı
  Mapillary kimliğine ve aynı görsel dosyasına sahip genişletilmiş metadata'dan,
  4'ü Mapillary Graph API görüntü sorgusundan). Eski 79 Sakarya kaydı (görseller,
  etiketler, metadata ve tespitler) `data/legacy_sakarya/` altında arşivlendi;
  uygulama bu kayıtları yüklemez ve göstermez.
- `data/heldout_eval`: 16 etiketli Düzce karesi ve 57 kutudan oluşan çapraz
  doğrulama havuzu. `scripts/train_duzce_cv.py` bu kareleri 4 katlı çapraz
  doğrulamaya ve son modelin eğitimine kullanır; ayrı, hiç dokunulmamış bir test
  kümesi artık yoktur. Dürüst ölçüm, her karenin hiç görmediği kat modeliyle
  puanlandığı kat dışı (out-of-fold) tahminlerden gelir.
- `data/external_finetune_yolo`: 290 dış görsel (kaynaklar ve lisanslar: `docs/egitim_verisi_kaynaklari.md`)
  ile eski birleşik eğitim kümesinin hazırlığı (371 eğitim / 51 doğrulama görseli).
  İçindeki 6 Düzce pozitifi yukarıda anlatılan sahte etiketli karelerin kopyasıdır;
  `runs/train/accessibility_combined` temel modelini üretmek için kullanıldı, yeni
  CV betiği bu kopyaları kullanmaz ve temel modeli `runs/train/accessibility_combined`
  ağırlıklarından başlatır.
- `data/expanded_coverage`: engelli erişimi açısından öncelikli sağlık ve tedavi
  birimleri (fizyoterapi, ergoterapi, odyoloji, ortez/protez dahil),
  sosyal tesis/engelli derneği, park, kamu hizmeti, toplu taşıma durağı, yaya
  geçidi, okul/anaokulu, cami/ibadet yeri, pazar/süpermarket/AVM, spor
  tesisi/fitness/oyun alanı, erişilebilir tuvalet/otopark ve erişilebilir
  spor/su tesislerine 300 m yakınında, 2025-01-01 sonrası çekilmiş Mapillary
  kareleri (**489 kare**; tümü 18 Temmuz 2025 tarihli). İlçe dağılımı: Düzce
  Merkez 271, Çilimli 104, Akçakoca 90, Gümüşova 24; Cumayeri, Gölyaka, Kaynaşlı
  ve Yığılca için bu tarih aralığında uygun kare yoktur (0). Konum türü dağılımı:
  toplu taşıma 163, ibadet yeri 143, okul 48, alışveriş 39, sağlık 34, spor 33,
  park 24, kamu hizmeti 5. Mapillary'de Düzce için 2026 tarihli kare yoktur;
  hedef yıl 2026'dır ama bulunabilen en güncel kareler 18 Temmuz 2025 tarihlidir.
  Kural gereği 2025-01-01 öncesi ve çekim tarihi bilinmeyen kareler uygulamada
  gösterilmez; eski metadata `metadata_before_2025-01-01.json` arşivindedir.
  Paketteki `results/inference_results.json` dosyasında 489 karenin analizi
  hazırdır: iki adımlı taramada 111 bulgu (65 `surface_problem`, 46 `obstacle`).
  Bunların 34'ü gözle işaretlenmiş bir sorunun üzerindedir. İkinci adım bu karelerin
  etiketleriyle de eğitildiği için bu sayı başarı ölçümü değildir; ölçüm aşağıdaki
  "İki adımlı tespit" bölümündedir. Yalnızca YOLO aynı karelerde 5 bulgu veriyordu
  ve hiçbiri kaldırım sorunu değildi. Paneldeki **Konum ara** özelliğiyle canlı eklenen
  kareler `data/place_queries/` altında tutulur; bu taban sayılara dahil değildir.
- Model eğitimi ve ölçümü için kullanılan 16 etiketli Düzce karesi (2019–2020
  tarihli) haritada, galeride ve bulgu kuyruğunda görünmez; yalnızca veri kümesi
  dosyalarında kalır.
- Önceki rastgele yol örneklemesinden kalan 343 kayıt
  `data/expanded_coverage/legacy_random_metadata.json` arşivine taşındı; görsel
  dosyaları silinmedi, arayüzde gösterilmez.
- Uygulama API'si, haritası ve yeni görüntü toplama aracı yalnızca Düzce kapsamındadır.
- `results/label_validation.json` yalnızca Düzce etiketlerinin doğrulama çıktısını içerir.

## Komutlar

```powershell
venv\Scripts\python.exe scripts\validate_labels.py
# 4 katlı çapraz doğrulama (kat 0-3) + tüm etiketli karelerle son modeli eğit ve yayına kopyala
venv\Scripts\python.exe scripts\train_duzce_cv.py
# tek kat eğitmek veya yalnızca kat dışı ölçüm + son modeli üretmek için:
venv\Scripts\python.exe scripts\train_duzce_cv.py --only-fold 0
venv\Scripts\python.exe scripts\train_duzce_cv.py --final
# yayındaki model: önceki kat ağırlıklarından 6 epoch daha, zor negatiflerle (önce --only-fold 0..3, sonra --final; runs\old_cv içinde önceki eğitimin fold0..3.pt ve final.pt dosyaları olmalı)
venv\Scripts\python.exe scripts\train_duzce_cv.py --final --epochs 6 --stage-one-dir runs\old_cv
# isteğe bağlı: bir ağırlığı Ultralytics val ile sınıf bazlı ölç (son model kendi eğitim kümesinde yanıltıcı sonuç verir)
venv\Scripts\python.exe scripts\evaluate_model.py --weights runs\train\accessibility_finetune\weights\best.pt --data-dir data\heldout_eval --imgsz 640
venv\Scripts\python.exe scripts\generate_map.py
venv\Scripts\python.exe -m pytest tests
```

`scripts/train_duzce_cv.py` 16 etiketli Düzce karesini sıralı adlar üzerinden
round-robin 4 kata böler. Her katta temel model (`runs/train/accessibility_combined/weights/best.pt`,
epoch 29) omurga katmanları dondurularak (`freeze=10`) diğer 3 kattaki 12 pozitif
karenin 4 tekrarı ve 46 boş negatifle 25 epoch boyunca CPU'da ince ayarlanır
(AdamW, lr0 0,001, cosine, mosaic, yatay çevirme, ölçek 0,5, imgsz 640, batch 8,
seed 42). Katın kendi 4 karesi eğitimde hiç görülmez. Dört katın kat dışı
tahminleri birleştirilerek 16 karenin tamamı için dürüst precision, recall,
mAP@0.5, mAP@0.5:0.95 ve 0,10 güven eşiğindeki kutu/doğru tespit sayıları
`results/fine_tune_metrics.json` dosyasına yazılır. Ardından aynı tarifle 16
etiketli karenin tamamı + 46 negatif + 41 zor negatif üzerinde son model eğitilir ve uygulamanın
okuduğu `runs/train/accessibility_finetune/weights/best.pt` yoluna kopyalanır.
Son model ölçüm kümesini de gördüğü için dürüst tahmin kat dışı (CV) sonuçlarıdır;
ayrı, dokunulmamış test kümesi yoktur. `--only-fold N` yalnızca o katı eğitir,
`--final` katları yeniden eğitmeden mevcut kat ağırlıklarından ölçümü hesaplar ve
son modeli üretir. Eski `scripts/train_finetune.py` yalnızca temel modelin
hazırlık betiği olarak durur. `scripts/evaluate_model.py` herhangi bir ağırlığı
herhangi bir Düzce etiket klasöründe Ultralytics `val` ölçümüyle değerlendirir ve
sınıf başına sonuçları da yazar; sınıf o derlemde hiç yoksa sıfır gösterir.

### İki adımlı tespit

1. **YOLO** (dört sınıf) kareyi tarar.
2. **Kaldırım kontrolü** (`backend/sidewalk_check.py`) önce karede kaldırım olup
   olmadığına bakar. Kaldırım varsa YOLO'nun `obstacle` ve `surface_problem`
   kutularını doğrular veya eler, sonra yol kenarını parça parça tarayıp YOLO'nun
   kaçırdığı engel ve bozuk zemini ekler. Eklenen kutu sorunun yaklaşık yeridir.
   Rampa sınıflarına dokunmaz. Kararı yine çalışan verir.

Görsel özellikleri DINOv2-small (Meta, Apache-2.0) çıkarır. Üstündeki küçük
sınıflandırıcılar Project Sidewalk doğrulama fotoğrafları ve gözle işaretlenmiş Düzce
kareleriyle (`results/sidewalk_labels.json`: 797 kare, 79 sorun) eğitilir. Bu etiketleri
tek kişi koydu; ekip onayı bekliyor. 308 eski kare (2019-2020) yalnızca eğitimdedir,
haritada görünmez.

Ölçüm (`results/sidewalk_check_metrics.json`), Temmuz 2025 tarihli 323 karede ve 45
gerçek sorunda yapıldı; her kareyi, onu eğitimde görmemiş sınıflandırıcı puanladı:

| Yöntem | Bulgu | Doğru bulgu | Yakalanan sorun |
|---|---|---|---|
| Yalnızca YOLO | 4 | 0 | 0 / 45 |
| İki adım, hiç görülmemiş yol | 47 | 9 (%19) | 10 / 45 (%22) |
| İki adım, yakını görülmüş yol | 43 | 10 (%23) | 13 / 45 (%29) |

Yani yeni bir yolda beş bulgudan yaklaşık dördü yanlıştır ve sorunların çoğu kaçar.
Kaldırım süzgeci 100 kaldırımlı karenin 67'sini geçirir. Kaldırım olup olmadığı belirsiz
166 kare ölçüme girmedi. Eşikler aynı ölçüme bakılarak seçildiği için sonuç biraz
iyimser olabilir. `missing_ramp` için Düzce'de ikinci adım yoktur.

Vatandaş fotoğrafındaki tür önerisi Project Sidewalk'un ayrı test fotoğraflarında
(1860 adet, üç tür) %84 doğrudur. Düzce'de vatandaş fotoğrafıyla ölçülmedi.

Eğitim (DINOv2 ağırlığı ve Project Sidewalk fotoğrafları ayrıca indirilir; betik
`safetensors` paketini ister, uygulamanın çalışması için gerekmez):

```powershell
venv\Scripts\python.exe scripts\train_sidewalk_check.py --dinov2 <model.safetensors> --project-sidewalk <klasör> --old-frames <klasör>
```

`runs/train/sidewalk_check/model.pt` yoksa uygulama yalnızca YOLO ile çalışır.

`results/map.html` dosyasını tarayıcıda açarak örnek noktaları görüntüleyebilirsiniz.

### Düzce ilçelerinde ek görüntü toplama

Mapillary erişim belirtecini proje kökündeki `.env` dosyasına
`MAPILLARY_ACCESS_TOKEN` adıyla ekleyin ve şu komutu çalıştırın:

```powershell
venv\Scripts\python.exe scripts\fetch_expanded_coverage.py --per-district 400 --replace --since 2025-01-01 --poi-radius 300
```

Komut Nominatim'den Düzce'nin sekiz ilçe sınırını, OpenStreetMap'ten toplu taşıma
duraklarını, sağlık tesislerini (hastane, klinik, doktor, dişçi, eczane,
rehabilitasyon, fizyoterapi/ergoterapi/odyoloji/ortez-protez gibi tedavi
birimleri), sosyal tesisleri ve engelli dernekleri/özel eğitim okullarını,
erişilebilir tuvalet, engelli otoparkı, erişilebilir spor merkezi ve havuzları,
yaya geçitlerini, kamu hizmeti binalarını (belediye, toplum merkezi, kütüphane,
postane, üniversite, kamu ofisi), parkları, okul/anaokullarını, cami/ibadet
yerlerini, pazar/süpermarket/AVM'leri ve spor tesisi/fitness/oyun alanlarını
alır; ayrıca en az üç uygun vatandaş bildiriminin bulunduğu yaklaşık 500
metrelik hücreleri önceliklendirir. Bu hücreler yalnızca yerelde hesaplanır;
bu komut tekil bildirim koordinatlarını dış servislere göndermez. Her öncelik noktasının
varsayılan 150 m (`--poi-radius` ile değiştirilebilir; paketteki 489 kare
`--poi-radius 300` ile toplandı) yakınındaki küçük Mapillary
alanlarından ilçe başına hedefe kadar örnekler. Kare seçimi güncelliğe göre
yapılır: `--since` (varsayılan `2025-01-01`) tarihinden önce çekilmiş veya çekim
tarihi bilinmeyen kareler aday bile sayılmaz; en güncel çekim günü önce gelir,
aynı gün içinde yaya çekimi (`on_foot: true`) varsa öne alınır, yoksa araç çekimi
de kabul edilir. Mapillary'nin `on_foot` alanı Düzce'de neredeyse tamamen `false`
olduğundan varsayılan sıralama güncel gün → yaya → mesafedir. `--replace`
mevcut `metadata.json` dosyasını `metadata_before_<tarih>.json` olarak arşivler ve
metadata'yı yalnızca yeni ölçütlerle yeniden kurar; `images/` klasöründeki eski
görsel dosyaları silmez (eski iş emirlerinin "önce" kareleri diskte kalır, ancak
veri kümesine ve haritaya girmez). `--poi-cache-dir` Overpass sonuçlarını
`pois-<İlçe>.json` dosyalarında önbelleğe alır. Kareler `data/expanded_coverage/`
altında tutulur; bu veriler etiketli eğitim kümesine veya mevcut `detections.json`
dosyasına eklenmez. Yeni kareler panelde gri görünür ve yalnızca yetkili kullanıcı
seçili bir ilçe, konum türü veya alanı analiz ettirdiğinde analiz edilmiş sayılır.
Model bulguları saha doğrulaması gerektirir. Görsel kaynağı Mapillary
katkıcılarıdır. Eski rastgele örneklem kayıtları
`legacy_random_metadata.json` arşivindedir; arayüzde gösterilmez.
Nominatim/Overpass istekleri Mapillary erişim belirteci olmadan ayrı bir oturumla
gönderilir.

## Ana uygulama: FastAPI + HTML/JavaScript inceleme paneli

```powershell
venv\Scripts\python.exe -m pip install -r requirements.txt
venv\Scripts\python.exe -m uvicorn backend.main:app --host 0.0.0.0 --port 8502
```

Arayüz: `http://localhost:8502` — giriş ekranı, belediye paneli
(**Bugün / Harita / Bulgular / İş emirleri / Bildirimler**, yöneticide ayrıca **Kullanıcılar**) ve ayrı bir vatandaş bildirim formu
(`/citizen-report.html`). Sekmelerdeki sayılar `GET /api/overview` adresinden
gelir: **Bulgular** bekleyen bulguları, **İş emirleri** açık iş emirlerini,
**Bildirimler** yeni vatandaş bildirimlerini gösterir.

### Senaryo

Uygulama adresi açıldığında vatandaş için üç seçenek (**Sorun bildir**,
**Bildirimimi takip et**, **Yakınımdaki sorunlar**) ve belediye çalışanı girişi
görünür. Giriş yapan çalışan **Bugün** ekranıyla başlar: kendisine gelen işler,
geciken ve bugün bitecek işler, yeni bildirimler ve incelenecek bulgular. Her satır
ilgili kaydı açar.

1. **Haritadan yer seç.** Harita sekmesinde Düzce'nin sekiz ilçesi tıklanabilir
   alanlar olarak görünür. İlçeye tıklanınca o ilçenin görselleri haritanın üstünde
   açılan tam ekran bir pencerede listelenir; sayfa kaymaz. **Haritaya dön** veya
   **Esc** ile haritaya dönülür. Seçili ilçenin içinde bir noktaya ya da herhangi bir
   görsel noktasına tıklanınca yalnızca o noktanın yaklaşık 300 m çevresindeki
   (600 m kenarlı kare) görseller, yakından uzağa sıralı açılır. Orada görsel yoksa
   **En yakın görsellere git** düğmesi çıkar. **Alan çiz** ile dikdörtgen de
   çizilebilir. **İlçe** ve **Konum türü** listeleri aynı seçimi yapar; listeden
   seçince pencere **Görselleri aç** düğmesiyle açılır. **Seçimi temizle** hepsini
   sıfırlar. Nokta renkleri: onaylı sorun (kırmızı), incelenecek bulgu (turuncu),
   bulgu yok (yeşil), analiz bekliyor (gri), vatandaş bildirimi (mavi).
   - **Görsel penceresi:** İlk 24 görsel gösterilir, **Daha fazla göster** 24'erli
     artırır. Arama, durum filtresi ve sıralama **Filtrele ve sırala** altındadır.
     Analiz edilmemiş görsel varsa **Bekleyen N görseli analiz et** düğmesi görünür.
   - **Konum ara ve canlı fotoğraf:** Seçim çubuğunun altındaki **Konum ara**
     kutusuna mahalle, cadde, kurum veya yer adı yazıp **Konum bul** (veya Enter)
     denir. Adres OpenStreetMap Nominatim ile yalnızca Düzce içinde aranır ve en
     fazla 5 sonuç ilçesiyle listelenir (sonuçlar 10 dakika bellekte önbelleğe
     alınır, Nominatim istekleri 1,1 saniyeden kısa aralıkla gönderilmez).
     Sonuç seçilince harita o noktaya uçar, **aranan konum** iğnesi ve adı
     yerleşir; yönetici/incelemeci oturumunda sistem Mapillary Graph API'den o
     noktaya en yakın sokak fotoğrafını hemen indirir. Önce 150 m, bulunamazsa
     600 m, 1,5 km ve 2,5 km yarıçapındaki alan taranır (her istekte 2.000 adaya
     kadar sonuç istenir); seçilen kare aranan noktaya 500 m'den uzaksa panel bunu
     "aranan noktaya 1,8 km" mesafesiyle ve "aranan noktanın hemen çevresinde
     Mapillary çekimi yok" notuyla açıkça söyler. Sunucu her yarıçapta 2025-01-01
     ve sonrasında çekilmiş kareleri tercih eder: yakın çevrede yalnızca eski kare
     varsa daha geniş yarıçaptaki güncel kare seçilir, eski kare ancak hiç güncel
     kare yoksa gösterilir. Seçilen kare 2026 tarihli değilse panel sarı notla
     ("Mapillary’de bu noktanın 2026 tarihli karesi yok; gösterilen en güncel kare
     … tarihli") bunu açıkça söyler. Fotoğraf
     `data/place_queries/images/place-<mapillary_id>.jpg` dosyasına ve
     `data/place_queries/metadata.json` kaydına yazılır; kare anında haritaya,
     galeriye ve inceleme kayıtlarına **analiz bekliyor** durumuyla katılır,
     **Kareyi incele** ile açılır, **Analiz et** ile modellenir;
     analizden sonra bulgu onaylama ve iş emri akışı diğer karelerle aynıdır.
     Aranan noktanın çevresi haritada seçili hâle gelir; oradaki mevcut görseller
     **Görselleri aç** ile listelenir. Aynı
     Mapillary kimliği veri kümesinde varsa, noktaya 40 m'den yakın bir kare
     zaten arşivdeyse veya aynı konum 60 m içinde daha önce sorgulandıysa yeni
     kopya eklenmez; panel **Veri kümesinde zaten var** der. Mapillary erişim
     anahtarı sunucudaki `.env` dosyasından `MAPILLARY_ACCESS_TOKEN` adıyla
     okunur; anahtar yoksa veya kare indirilemezse panel hatayı ve
     **Tekrar dene** düğmesini gösterir. Yalnızca görüntüleme yetkisi olan
     kullanıcı arama yapıp yakındaki kareleri görebilir, canlı fotoğraf
     çekilemez. Sorguyla eklenen kareler `data/` altında çalışma zamanı verisi
     olarak tutulur (git'e girmez) ve taban veri kümesi sayılarına (489 nokta)
     dahil değildir. Görsel kaynağı Mapillary katkıcıları, adres verisi
     OpenStreetMap katkıcılarıdır.
2. **Görseli aç ve analiz et.** Görsele tıklanınca aynı pencerede büyük açılır ve
   önce kutusuz gösterilir. **Analiz et** düğmesine basınca bulgular ve karar paneli
   gelir. Görsel daha önce analiz edilmemişse model o anda çalışır; edilmişse
   kayıtlı sonuç gösterilir, çünkü yeniden analiz bulgu kimliklerini değiştirip
   verilmiş kararları koparırdı. **Önceki / Sonraki** görseller arasında geçer,
   **Kutuları gizle/göster** kutuları kapatıp açar. Görsele basınca veya
   **Tam ekran aç** düğmesiyle kare tüm ekranda açılır; sürükleyerek gezilir, fare
   tekerleği, iki parmak veya çift tıklamayla **%800**'e kadar yakınlaştırılır.
   **Analiz et** burada da vardır. İlçe, koordinat, tarih ve dosya adı
   **Görsel bilgileri** altındadır.
3. **Bulguya karar ver.** Karar paneli görselin yanındadır. **Bulgular** sekmesi
   bütün bulguları yüksek etki önce olacak şekilde listeler (haritada seçim varsa
   yalnızca oradakileri): **Bekleyen / Elendi / İş emrinde / Tümü**. Karttaki
   **İncele** düğmesi görseli bulgusuyla birlikte açar.
   - **Onayla:** Bulgu onaylanır; isteğe bağlı saha notu yazılabilir. Onaylanan
     bulgu için aynı panelde **İş emri oluştur** düğmesi görünür. Kararı kimin, ne
     zaman verdiği panelde "Onaylayan" veya "Eleyen" satırında yazar.
   - **İş emri penceresi:** Solda sorunun fotoğrafı (model bulgusunda kutuyla
     işaretli), kaynağı, çekim tarihi ve konumu durur. Sağda dört soru vardır:
     **Ne yapılacak?** (iş türü, başlık, ekibe açıklama), **Kime gidecek?** (birim,
     çalışan, saha ekibi), **Nerede?** (adres), **Ne zamana kadar?** (son tarih,
     öncelik). Sorun türüne göre iş türü, birim, başlık ve açıklama önerilir;
     hepsi değiştirilebilir ve elle yazılan metnin üzerine yazılmaz. Alt satır işin
     kime gideceğini gösterir. Seçilen çalışan işi **Bugün** ekranında görür;
     uygulama e-posta veya SMS göndermez. Birim adları örnektir. Geçmiş tarih kabul
     edilmez. **Konumdan bul** adresi OpenStreetMap'ten getirir.
   - **Ele:** Eleme nedeni seçilir (Yanlış sınıf / Kutu konumu hatalı / Arka plan /
     gölge / Diğer). Bulgu **Elendi** sekmesine geçer; **Geri al** ile kuyruğa
     dönebilir.
   - **Beklet:** Onaylı bulguyu yeniden "İnceleme bekliyor" durumuna alır.
   - İş emri oluşturulan bulgu **İş emrinde** sekmesine geçer; panelde
     **İş emrine git** düğmesi görünür. Aynı bulgu için ikinci iş emri açılamaz.
4. **İş emirlerini takip et.** Model bulgusu veya vatandaş bildiriminden açılan tüm iş
   emirleri tek listede toplanır. Sekmeler **Tümü / Açık / Geciken / Bugün bitecek /
   Atandı / Çalışma sürüyor / Tamamlandı**; **Kime gitti** listesi birime veya
   "Bana gelenler"e göre süzer. Kartta fotoğraf, tarihi, iş emri numarası, ne
   yapılacağı, kime gittiği, yeri, son tarihi, vatandaşın açıklaması ve **Durum
   geçmişi** (kim, ne zaman, neyi değiştirdi) bulunur; tarihi geçen iş "gecikti" diye işaretlenir.
   Kartta sıradaki tek adım düğme olarak durur: **Çalışmayı başlat**, sonra **İşi
   tamamla**. Diğer alanlar **Bilgileri düzenle** altından değişir. İş
   tamamlanırken yapılan işin yazılması zorunludur, "sonra" fotoğrafı aynı
   pencereden eklenebilir. Ekip fotoğrafı ilk fotoğrafla yan yana gösterilir ve
   **Sorun giderildi** kararı verilebilir. Mapillary anahtarı tanımlıysa ayrıca
   **Yeni fotoğrafla doğrula**
   düğmesi aynı noktanın güncel Mapillary sokak fotoğrafını getirir, ilk kareyle
   yan yana gösterir ve **Sorun giderildi** / **Sorun devam ediyor** kararını
   kaydeder; "devam ediyor" iş emrini yeniden **Çalışma sürüyor** durumuna alır.
   Doğrulama karesi iş emrinin tamamlanmasından önce çekilmişse **Sorun giderildi**
   seçilemez (sunucu 409 döner); yalnızca **Sorun devam ediyor** kaydedilebilir.
   Model bulgusu iş emirlerindeki **Kareyi incele** düğmesi ilgili kareyi açar.
   **Bildirimler** sekmesi vatandaş bildirimlerini durumlarına göre listeler: yeni bildirim
   için doğrudan **İş emri oluştur** denebilir ya da bildirim **İncelemeye al** veya
   **Uygun değil** yapılır. Her bildirim kartında vatandaşa verilen takip
   kodu görünür.

Örnek sunum akışı: giriş yap → haritada bir ilçeye veya noktaya tıkla → görseli
aç → **Analiz et** → **Onayla** → **İş emri oluştur** → **İş emirleri** sekmesinde
durumu **Çalışma sürüyor** ve **Tamamlandı** yap → **İş emirlerini CSV indir**.

### Sabit kurallar

- Model yalnızca Düzce + açık kaynak birleşik veriyle eğitilen YOLO ağırlığı
  (`runs/train/accessibility_finetune/weights/best.pt`) ile çalışır ve güven eşiği
  sabittir: **0.10** (`CONFIDENCE`). Arayüzde eşik değiştirici yoktur. Bu ağırlık
  `scripts/train_duzce_cv.py --final` ile 16 etiketli Düzce karesi (4 kez tekrar)
  ve 46 boş negatif ile 41 zor negatif üzerinde, temel model
  `runs/train/accessibility_combined/weights/best.pt` (epoch 29) omurgası
  dondurularak ince ayarlanır. Eski 6 sahte pozitif kare artık eğitimde yoktur.
- Analiz iki yolla yapılır: seçili ilçe, konum türü veya alandaki **analiz
  edilmemiş** kareler `POST /api/infer/region` ile 25'lik paketler hâlinde
  işlenir; sunucu her paketteki kareleri önce görsel boyutuna göre gruplar,
  aynı boyuttaki kareleri 8'lik parçalar (`REGION_BATCH_SIZE`) hâlinde tek
  Ultralytics çağrısında çalıştırır ve sonuçları bir kez diske yazar. Farklı
  en-boy oranındaki kareler aynı çağrıya karıştırılmaz; çünkü CPU'da karışık
  parti kareleri 640×640 tuvale doldurup yavaşlatır. Isınmış modelde 40 kare
  yaklaşık 1,2 saniyede işlenir (kare başına ~35 ms); ilk soğuk çağrı model
  yüklemesiyle birlikte yaklaşık 7 saniyedir (önceki soğuk ölçüm ~9 saniye).
  Tek bir analiz edilmemiş kare açıldığında **Analiz et** düğmesi o
  kareyi `POST /api/infer` ile analiz eder. İki yol da aynı sabit güven eşiğini
  ve aynı ölçek ayarını kullanır, daha önce analiz edilmiş kareyi yeniden analiz
  etmez ve bulgu üretmek otomatik onay değildir. İlerleme görsel penceresinde ve
  bildirimde gösterilir.
- Seçim filtreleri sunucuda da uygulanır: `GET /api/images`,
  `GET /api/review/summary` ve `POST /api/infer/region` `bbox`, `district` ve
  `category` parametrelerini alır. İlçe, adına göre değil `district_boundaries.json`
  içindeki ilçe poligonuna nokta-dahil testiyle belirlenir; ilçelerin dikdörtgen
  sınırları birbirine karıştığı için kutu yaklaşımı kullanılmaz.
  `GET /api/districts` ilçe sınır geometrisini, kutu sınırlarını, kare sayısını ve
  konum türü dağılımını döndürür. `GET /api/work-orders/export.csv` da `district`
  ve `bbox` ile süzülebilir.
- Erişilebilirlik etkisi: `missing_ramp` ve `obstacle` → Yüksek, `surface_problem`
  → Orta, `curb_ramp` → Bilgi.
- `curb_ramp` olumlu bilgi sınıfıdır; bulgu kuyruğuna girmez ve iş emri oluşturmaz.
  Karede yalnızca rampa bilgisi varsa panel bunu açıkça söyler.
- Analiz sonuçları `results/inference_results.json`, inceleme kararları
  `results/review_status.json` dosyasında tutulur; kaynak `results/detections.json`
  ve etiketler değiştirilmez. Modelin bulgu üretmemesi o yerde sorun olmadığını
  kanıtlamaz; uygulama doğrulanmış belediye envanteri veya rota planlayıcısı değildir.
- Kayıtlı model ölçümleri (`results/fine_tune_metrics.json`, 4 katlı çapraz
  doğrulama, 16 etiketli Düzce karesi / 57 kutu, 640 px): her kare, eğitimde hiç
  görmediği kat modeliyle puanlandı (güven 0,001'de tüm kutular sıralanır, 101
  noktalı AP, yalnızca gerçek kutusu olan sınıflar ortalanır).

  | Ölçüm (kat dışı) | Önceki model | Zor negatiflerle |
  | --- | --- | --- |
  | mAP@0.5 | 0,135 | 0,154 |
  | mAP@0.5:0.95 | 0,054 | 0,067 |
  | Precision / recall (en iyi F1) | %19,0 / %31,6 | %30,2 / %22,2 |
  | 0,10 eşiğinde kutu / doğru kutu (57 gerçek kutu) | 16 / 6 | 34 / 9 |
  | `surface_problem` mAP@0.5 | 0,318 | 0,427 |
  | `missing_ramp` mAP@0.5 | 0,147 | 0,139 |
  | `obstacle` mAP@0.5 | 0,076 | 0,052 |
  | `curb_ramp` mAP@0.5 | 0,000 | 0,000 |
  | Eğitimde görülmeyen güncel karelerde bulgu (dört katın toplamı) | 294 | 28 |

  mAP farkı 16 karelik küme için küçüktür ve kesin iyileşme kanıtı sayılmaz. Açık
  değişiklik, güncel yol karelerindeki bulguların azalmasıdır. Model hâlâ zayıftır:
  57 gerçek kutudan 0,10 eşiğinde yalnızca 9'unu bulur. Sistem "insan onaylı karar
  desteği" olarak sunulur; her bulgu saha doğrulaması gerektirir.
- **Zor negatifler:** `results/hard_negatives.json`, önceki modelin sorun sandığı
  ama gözle bakıldığında kaldırım sorunu görülmeyen 41 kareyi listeler. Bu
  değerlendirmeyi yapay zekâ yardımcısı yaptı; proje ekibinin karelere bakıp
  onaylaması gerekir. Kareler çekim zamanına göre iki gruba ayrıldı ve her kat,
  eğitiminde kullanmadığı grupta ölçüldü. Son model iki grubu da gördüğü için 489
  karedeki 5 bulgu bağımsız bir ölçüm değildir.
- Klavye: açık görselde `←` / `→` bulgular arasında geçer; alan çizimi sırasında
  `Escape` çizimi iptal eder.
- **Özeti indir (CSV)** seçili ilçe/konum türü/alanın sınıf dağılımını
  (Kapsam, Güven eşiği, Bulgu sınıfı, Toplam, Onaylı, Bekleyen, Hatalı)
  `duzce_bolge_tarama_ozeti.csv` olarak indirir. **İş emirlerini CSV indir**
  (`GET /api/work-orders/export.csv`) seçili durum sekmesi, ilçe veya harita
  alanına göre 20 sütunlu, UTF-8 (BOM'lu) dosya üretir. Sütunlar noktalı virgülle
  ayrılır ve koordinatlar virgüllü ondalıkla yazılır; dosya Türkçe Excel'de çift
  tıklamayla düzgün açılır. Son sütun
  **Çözüm doğrulaması** kararını ("Sorun giderildi" / "Sorun devam ediyor" ve
  tarih) taşır.

### Vatandaş bildirimleri ve iş emirleri (ayrıntılar)

- Oturum açma sayfasındaki **Sorun bildir** bağlantısı herkese açık
  formu açar (`/citizen-report.html`). Vatandaş haritada nokta seçebilir veya konum
  izniyle mevcut konumunu alabilir; sorun türü, açıklama ve JPEG/PNG/WebP fotoğraf
  gönderir.
- **Yakınımdaki sorunlar** (`GET /api/public/problems`) yalnızca belediyenin onayladığı
  bulguları ve iş emri açılmış sorunları gösterir: tür, durum, konum, ilçe ve hedef
  tarih. Fotoğraf, açıklama, takip kodu ve kişi adı bu listede yoktur; incelenmemiş
  bildirimler de görünmez.
- Fotoğraf 5 MB ile sınırlıdır, sunucuda JPEG'e dönüştürülür ve kamera metadata'sı
  yeniden kaydedilmez. Konum ve fotoğraf belediye kullanıcılarına özeldir; anonim
  form iletişim bilgisi toplamaz.
- Bildirim kartındaki **Fotoğraf için model önerisi al** düğmesi fotoğraftaki sorun
  türünü tahmin eder ve vatandaşın seçimiyle karşılaştırır. Emin değilse bunu yazar;
  bildirimi değiştirmez.
- Belediye panelinde vatandaş bildirimleri kendi **Bildirimler** sekmesinde
  (Tümü / Yeni / İncelemede / İş emri oluşturuldu / Uygun bulunmadı süzgeçleriyle) ve haritada mavi noktalarla görünür; mavi noktaya tıklanınca ilgili kart
  açılır. Yeni bildirim için **İncelemeye al** veya **Uygun değil** seçilir; uygun
  bulunmayan bildirim **Yeniden incelemeye al** ile geri alınabilir.
- İş emri **Yeni** veya **İncelemede** durumundaki bildirimden açılır; iş türü ve birim bildirim türüne göre önerilir (ör. geçiş engeli → Engel kaldırma, Ulaşım).
  İş emri açılınca bildirim **İş emri oluşturuldu** olur ve kartta bağlı iş emri
  özeti görünür.
- Model bulgusundan iş emri yalnızca **onaylanmış** bulgu için açılabilir
  (`POST /api/detections/{detection_id}/work-orders`); onaylanmamış bulgu için API
  409 döner. Başlık sınıfa göre önerilir (ör. `obstacle` için "Kaldırımdaki
  engelin kaldırılması") ve değiştirilebilir. İş emri açılmış bulgunun kararı
  değiştirilemez (409).
- İş emri durumu **Atandı → Çalışma sürüyor → Tamamlandı** ilerler; birim, öncelik,
  hedef tarih, durum ve çözüm/saha notu güncellenebilir, değişiklik olayları
  `work_order_events` tablosuna yazılır. Eski veritabanları sunucu açılışında
  otomatik yeni şemaya taşınır.
- Fotoğraflar 180 gün sonra otomatik silinir; bildirim, konum ve varsa iş emri
  kalır. Temizlik sunucu başlarken ve bildirimler okunup eklenirken çalışır.
  `CITIZEN_PHOTO_RETENTION_DAYS` ile fotoğraf süresi değiştirilebilir.
- **Takip kodu:** Gönderilen her bildirime 8 karakterlik bir kod üretilir
  (`ABCDEFGHJKLMNPQRSTUVWXYZ23456789`; karıştırılan I, O, 0 ve 1 yoktur) ve
  vatandaşa `XXXX-XXXX` biçiminde gösterilir. Kod veritabanında ham saklanır,
  eski bildirimlere sunucu açılışında otomatik atanır. Vatandaş sayfasındaki
  **Bildirim takibi** bölümü `GET /api/citizen-reports/track/{code}` adresini
  çağırır (giriş gerekmez; büyük/küçük harf, boşluk ve tire farkı gözetilmez).
  Yanıt yalnızca takip kodu, tür, durum, iş emri durumu ve tarihleri döndürür;
  açıklama, fotoğraf, koordinat veya iletişim bilgisi içermez. Sayfa durumu üç
  adımlı bir çubukla gösterir: **İncelemede → İş emri oluşturuldu → Tamamlandı**
  ("Çalışma sürüyor" ara durumu ayrıca yazılır; uygun bulunmayan bildirim
  "Uygun bulunmadı" olur). Belediye panelindeki bildirim kartında da takip kodu
  görünür.
- **Yakın çevre uyarısı:** Vatandaş formunda konum seçilince
  `GET /api/citizen-reports/nearby?latitude=...&longitude=...` çağrılır (giriş
  gerekmez). 75 m içindeki reddedilmemiş bildirimler en yakından uzağa
  sıralanır; yanıt en fazla 3 bildirimin türü, durumu ve mesafesini (enlem/boylam
  yok) ve 75 m içindeki veri kümesi karelerinin sayısı ile en yakın mesafesini
  döndürür. Form, "Bu noktanın yakınında zaten N bildirim var" listesini ve
  yakındaki kare sayısını gösterip aynı sorunu tekrar bildirmek yerine mevcut
  bildirimin takip edilebileceğini hatırlatır; gönderimi engellemez.
- **Ekibin "sonra" fotoğrafı:** `POST /api/work-orders/{id}/verification/photo`
  tamamlanmış iş emrine fotoğraf ekler. Fotoğrafın çekim tarihi varsa ve iş
  emrinin açılışından eskiyse **Sorun giderildi** seçilemez. Çekim tarihi yoksa
  yükleme tarihi gösterilir. Dosyalar `data/work_orders/photos/` altındadır ve
  yalnızca oturum açmış kullanıcılar görebilir.
- **Adres bulma:** **Konumdan bul** düğmesi (`GET /api/places/reverse`) yalnızca o
  iş emrinin koordinatını OpenStreetMap Nominatim'e gönderir; açıklama, fotoğraf
  veya kişi bilgisi gitmez. Düğmeye basılmazsa hiçbir şey gönderilmez.
- **Düzce sınırı:** Sekiz ilçenin dışındaki bildirim 422 ile reddedilir.
- **Aydınlatma metni:** Vatandaş formunda kısa bir KVKK aydınlatma metni ve
  "okudum" kutusu vardır. Metin taslaktır; gerçek kullanımdan önce belediyenin
  hukuk birimi onaylamalıdır.
- **Kullanıcılar sekmesi:** Yönetici çalışan ekler, yetkisini değiştirir, girişini
  kapatıp açar ve yeni parola verir. Parola değişince o kişinin açık oturumları
  kapanır.
- **Giriş denemesi sınırı:** Aynı kullanıcı adı ve IP için 5 hatalı denemeden sonra
  giriş 15 dakika durur.
- **Çözüm doğrulaması (öncesi/sonrası):** Tamamlanmış bir iş emrinde
  **Yeni fotoğrafla doğrula** düğmesi `POST /api/work-orders/{id}/verification`
  çağrısını yapar (yalnızca admin/reviewer; tamamlanmamış iş emrinde 409). Sunucu
  Mapillary Graph API'den iş emri konumuna en yakın kareyi arar (150 m, 600 m,
  1,5 km, 2,5 km yarıçapları): model bulgusunun kendi karesi, daha önce
  doğrulamada kullanılmış kareler ve ilk turda ilk kareyle aynı çekim turuna ait
  (<10 m ve ilk kareden en fazla 6 saat sonra çekilmiş) komşu kareler elenir.
  Adaylar önce iş emrinin tamamlanma anından sonra çekilmiş olma, sonra en güncel
  çekim günü, sonra yakınlık, sonra yaya çekimi olma sırasına göre sıralanır;
  2025-01-01 ve sonrasında çekilmiş uygun bir aday varsa daha eski adaylar
  seçilmez. Kare veri kümesinde varsa indirilmeden kullanılır; yoksa JPEG olarak
  `data/place_queries/images/` altına kaydedilir ve metadata'ya `Mapillary (çözüm
  doğrulaması)` kaynağıyla eklenir. Panel eski kareyi (bulgu karesi veya vatandaş fotoğrafı) yeni kareyle
  yan yana gösterir; doğrulama karesi iş emri tamamlanmasından önce çekilmişse
  (`captured_after_work = 0`) bunu açıkça uyarı olarak yazar ve **Sorun giderildi**
  seçeneğini kapatır. Kare 2026 tarihli değilse panel ayrıca sarı
  notla Mapillary’de bu noktanın 2026 tarihli karesi bulunmadığını söyler. `PATCH /api/work-orders/{id}/verification`
  gövdesi `{"verdict": "resolved" | "ongoing", "note": "..."}` olur:
  `resolved` yalnızca iş bitiminden sonra çekilmiş doğrulama karesi için kaydedilebilir
  (iş öncesi karede 409); iş emrini **Tamamlandı** bırakır, `ongoing` iş emrini yeniden
  **Çalışma sürüyor** durumuna alır (`completed_at` temizlenir). Her karar
  `work_order_verifications` tablosuna (kare, Mapillary kimliği, çekim tarihi,
  mesafe, `captured_after_work`, karar, not, karar veren, tarih) ve
  `work_order_events` tablosuna "Çözüm doğrulaması: sorun giderildi / sorun
  devam ediyor" olayı olarak yazılır; karar verilmiş doğrulama ikinci kez
  değerlendirilemez (409), yeniden doğrulamak için yeni fotoğraf gerekir.
- Her IP adresi saatte en fazla 3 bildirim gönderebilir. Sayaç süreç belleğinde
  tutulur, diske IP yazılmaz ve bir saat sonra eski girişler temizlenir.
  `CITIZEN_REPORTS_PER_HOUR` sınırı ayarlar. Bu uygulama-içi sınır tek Uvicorn
  süreci içindir; birden fazla worker veya sunucu varsa aynı sınırı ters vekil
  (reverse proxy) ya da paylaşımlı rate-limit servisi de uygulamalıdır.
- Yerel geliştirmede HTTPS yönlendirmesi kapalıdır. Üretimde TLS sonlandıran
  ters vekilin arkasında şu ayarlarla çalıştırın:

  ```powershell
  $env:HTTPS_ONLY = "1"
  $env:AUTH_COOKIE_SECURE = "1"
  $env:CITIZEN_PHOTO_RETENTION_DAYS = "180"
  $env:CITIZEN_REPORTS_PER_HOUR = "3"
  .\venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8502 --proxy-headers --forwarded-allow-ips=127.0.0.1
  ```

  Vekilin gerçek IP adresini `--forwarded-allow-ips` içinde kullanın; vekilde
  TLS sertifikası, HTTP→HTTPS yönlendirmesi ve HSTS yapılandırılmalıdır. `HTTPS_ONLY`
  HTTP isteklerini HTTPS'e yönlendirir ve oturum çerezini `Secure` yapar. Bildirim
  açıklaması ve koordinat fotoğraf silindikten sonra da saklanır; gerçek belediye
  kullanımı öncesi bu alanlar için ayrı saklama/anonimleştirme politikası,
  yedekleme ve kötüye kullanım izlemesi belirlenmelidir.

Sonraki geliştirme adayları: kaldırım ve geçişleri hesaba katan engel kaçınmalı
rota; erişilebilir tuvalet, park yeri, durak ve rampaların OpenStreetMap verisiyle
katman olarak gösterilmesi; belediye için çözüm süresi ve birim performansı
raporları; ekran okuyucu, klavye ve yüksek kontrast desteği; vatandaş formuna
e-posta/SMS ile takip bildirimi (şu an hesap ve iletişim bilgisi istenmez).
Rota özelliği güvenilir kaldırım grafı ve saha doğrulaması olmadan erişilebilir
rota garantisi olarak sunulmamalı.

### Kod haritası (öğrenci için)

- `frontend/index.html`: giriş ekranı, üst çubuk ve sekmeler (`.view-tabs`),
  bölümler (`#mapSection`, `#findingsSection`, `#reviewSection`,
  `#workOrdersSection`) ve seçilen yerin görsellerini gösteren pencere
  (`#placeScreen`, içinde `#gallerySection`). Her düğme ve alanın bir `id`'si vardır; `app.js` bu
  `id`'lerle çalışır.
- `frontend/styles.css`: renk değişkenleri (`:root`), yerleşim (`.panel`,
  `.view-tabs`, `.place-screen`, `.review-grid`, `.finding-card`, `.order-card`) ve mobil kurallar.
- `frontend/app.js`: tek dosya, yorum başlıklarıyla bölümlenmiştir:
  - `state` ve yardımcılar (`$`, `escapeHtml`, `fetchJson`, `showNotice`,
    `canManage`, `boundsParam`, `hasSelection`, `pointInSelection`,
    `appendSelectionParams`, `selectionLabel`)
  - sekme sayıları (`loadOverview`, `renderOverview`)
  - giriş/oturum (`showLogin`, `startSession`, giriş ve çıkış formu)
  - harita ve seçim (`initMap`, `loadDistricts`, `drawDistricts`,
    `selectMapPoint`, `applySelectionChange`, `applyDistrictSelection`,
    `applyCategorySelection`, `beginDraw`, `updateDraw`, `finishDraw`,
    `clearRegion`)
  - veri yükleme (`loadGeoPoints`, `loadRecords`)
  - kare galerisi (`buildGalleryItems`, `galleryBadge`, `renderGalleryCard`,
    `syncGalleryActive`, `renderGallery`)
  - bulgu kuyruğu (`findingState`, `buildFindings`, `renderFindings`)
  - inceleme paneli (`openFrame`, `drawBoxes`, `renderReview`,
    `renderFindingPanel`, `openViewer`, `updateViewer`,
    `renderFrameMeta`, `analyzeFrame`, `submitReview`)
  - iş emri penceresi (`openOrderDialog`, `reportOrderDraft`, `findingOrderDraft`,
    `findOrderAddress`, `submitOrderDialog`)
  - iş emirleri (`loadWorkOrders`, `renderWorkOrders`, `focusOrder`,
    `renderOrderVerification`, `renderVerificationCompare`,
    `captureVerificationPhoto`, `submitVerificationVerdict`,
    `verificationVerdictLabels`)
  - vatandaş bildirimleri (`loadCitizenReports`, `renderCitizenReports`,
    `updateCitizenReport`, `openCitizenReport`, `formatTrackingCode`)
  - bölge analizi ve CSV (`analyzeRegion`, `downloadAreaSummary`)
  - konum arama ve canlı fotoğraf (`distanceMeters`, `formatDistance`,
    `setPlacePin`, `removePlacePin`, `resetPlaceSearch`, `searchPlaces`,
    `renderPlaceResults`, `selectPlaceResult`, `nearbyDatasetFrames`,
    `renderPlaceQueryPanel`, `refreshAfterPlaceCapture`, `capturePlacePhoto`,
    `openPlaceFrame`)
  - olay dinleyicileri ve `initialize()`
- `frontend/citizen-report.html`, `frontend/citizen-report.js`: vatandaş formu
  (haritada konum seçimi, yakın çevre uyarısı `checkNearby`/`renderNearbyWarning`,
  fotoğraf, `POST /api/citizen-reports`), gönderim sonrası takip kodu ve
  **Bildirim takibi** bölümü (`lookupTracking`, `renderTrackingResult`,
  `trackingView`, `publicStatusLabel`).
- `backend/main.py`: FastAPI uygulaması ve API uçları (`/api/auth/*`,
  `/api/overview`, `/api/geo-images`, `/api/thumbnail`, `/api/districts`,
  `/api/images`, `/api/review/*`, `/api/infer`, `/api/infer/region`,
  `/api/places/search`, `/api/places/photo`,
  `/api/detections/{id}/work-orders`, `/api/work-orders*`,
  `/api/work-orders/{id}/verification`, `/api/citizen-reports*`,
  `/api/citizen-reports/nearby`, `/api/citizen-reports/track/{code}`,
  `/api/users*`). `/api/thumbnail` harita ve galeri
  küçük resimlerini (`w` genişliğinde JPEG) üretir ve `THUMBNAIL_DIR` altında
  dosya başına bir kez önbelleğe alır; görsel yollarını `resolve_dataset_image`
  ile aynı veri kümesiyle sınırlar. Konum arama yardımcıları:
  `search_places` (Nominatim, Düzce ilçe sınırlarına süzme, önbellek),
  `capture_place_photo` (Mapillary Graph API, `mapillary_images_near`,
  `dataset_frames`, `find_existing_dataset_frame`, `existing_place_query_frame`,
  `save_place_photo`, `write_place_query_metadata`); veri kümesi kaynakları
  `dataset_metadata_sources` (referans, genişletilmiş ve konum sorgusu
  metadata dosyaları) üzerinden okunur. Seçim yardımcıları:
  `load_duzce_district_boundaries`, `geometry_bounds`, `point_in_geometry`,
  `district_for_coordinates`, `records_in_selection`. Harita noktaları
  `load_geo_points` ve genişletilmiş kayıtlar `append_expanded_coverage_records`
  aynı Mapillary kimliğini iki kez eklemez; `reference_metadata_ids` referans
  metadata'daki kimlikleri önce okur. `load_detection_model` modeli süreç içinde
  önbelleğe alır; ağırlık dosyası değişince yeniden yükler.
  `run_model_detections` tek kareyi, `run_model_detections_batch` paketteki
  kareleri görsel boyutuna göre gruplar ve aynı boyuttakileri
  `REGION_BATCH_SIZE` (8) parçalarla tek çağrıda çalıştırır;
  `_image_size_key` boyut anahtarını üretir, `detections_from_result` Ultralytics
  sonucunu uygulama tespit sözlüğüne çevirir. Takip kodu yardımcıları
  (`generate_tracking_code`, `normalize_tracking_code`, `format_tracking_code`,
  `backfill_tracking_codes`); çözüm doğrulama yardımcıları
  (`select_verification_candidate`, `verification_candidate_key`,
  `resolve_verification_image`, `work_order_verification_frame_ids`,
  `dataset_frame_by_id`). Veritabanı şeması `citizen_reports.tracking_code`,
  `work_orders.completed_at` ve `work_order_verifications` tablosunu içerir;
  eski veritabanları `init_auth_db` içinde otomatik taşınır.
- `scripts/`: Düzce çapraz doğrulama ve son model eğitimi (`train_duzce_cv.py`),
  eski temel model hazırlığı (`train_finetune.py`), görüntü toplama
  (`fetch_expanded_coverage.py`), Ultralytics ölçümü (`evaluate_model.py`),
  etiket doğrulama (`validate_labels.py`), kullanıcı oluşturma
  (`manage_users.py`).
- `tests/test_backend.py`, `tests/test_fetch_expanded_coverage.py`: API, seçim,
  iş kuralları, konum arama/canlı fotoğraf ve görüntü toplama
  sınıflandırmasını doğrulayan otomatik testler.

### Yerel roller

Harita altlığı OpenStreetMap tarafından sağlanır.

Panel kullanıcıları SQLite içinde `admin`, `reviewer` veya `viewer` rolüyle
tutulur. Yeni hesap terminalden parola istemiyle oluşturulur (parola en az 12
karakter):

```powershell
.\venv\Scripts\python.exe scripts\manage_users.py create yesil --role admin
```

Yönetici hesapları **Kullanıcılar** sekmesinden de ekleyip kapatabilir. İş emri
yalnızca açık `admin` ve `reviewer` hesaplarına gönderilebilir.

- `admin` / `reviewer`: alan analizi başlatabilir, bulguları onaylayabilir,
  eleyebilir veya bekletebilir, iş emri oluşturup güncelleyebilir ve vatandaş
  bildirimlerini işleme alabilir.
- `viewer`: yalnızca okur ve CSV indirir. Analiz düğmesi "Analiz için yönetici veya
  incelemeci yetkisi gerekir" mesajıyla pasiftir; inceleme karar düğmeleri
  gizlenir; iş emri ve vatandaş bildirimi formları kilitlidir.

Parolalar PBKDF2 ile hashlenir, oturum çerezleri HTTP-only ve SameSite=Strict
olarak saklanır. TLS arkasındaki kurulumlarda `AUTH_COOKIE_SECURE=1` ayarlayın.
