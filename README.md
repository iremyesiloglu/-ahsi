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
- `data/external_finetune_yolo`: 290 açık kaynak görsel (Roboflow Universe, CC BY 4.0)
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
  hazırdır: 43 karede 47 sorun bulgusu (28 `surface_problem`, 19 `obstacle`),
  tamamı inceleme bekler. Paneldeki **Konum ara** özelliğiyle canlı eklenen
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
etiketli karenin tamamı + 46 negatif üzerinde son model eğitilir ve uygulamanın
okuduğu `runs/train/accessibility_finetune/weights/best.pt` yoluna kopyalanır.
Son model ölçüm kümesini de gördüğü için dürüst tahmin kat dışı (CV) sonuçlarıdır;
ayrı, dokunulmamış test kümesi yoktur. `--only-fold N` yalnızca o katı eğitir,
`--final` katları yeniden eğitmeden mevcut kat ağırlıklarından ölçümü hesaplar ve
son modeli üretir. Eski `scripts/train_finetune.py` yalnızca temel modelin
hazırlık betiği olarak durur. `scripts/evaluate_model.py` herhangi bir ağırlığı
herhangi bir Düzce etiket klasöründe Ultralytics `val` ölçümüyle değerlendirir ve
sınıf başına sonuçları da yazar; sınıf o derlemde hiç yoksa sıfır gösterir.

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
tekil bildirim koordinatları dış servislere gönderilmez. Her öncelik noktasının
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

Arayüz: `http://localhost:8502` — giriş ekranı, dört adımlı tek bir belediye
senaryosu ve ayrı bir vatandaş bildirim formu (`/citizen-report.html`).

Sayfanın en üstündeki **Durum özeti** dört kartla durumu gösterir: kare (analiz
edilen / bekleyen), inceleme bekleyen bulgu (onaylı · iş emri bekleyen dahil),
açık iş emri (gecikmiş / tamamlanan) ve yeni vatandaş bildirimi. Kartların
altındaki **Önerilen sonraki adım** cümlesi çalışana sıradaki işi söyler. Özet
`GET /api/overview` adresinden gelir ve yalnızca haritada görünen (GPS'i olan)
kareleri sayar; böylece kartlardaki sayılar haritadaki nokta sayısı ve seçim
özetiyle aynıdır. Her seçim, analiz, inceleme kararı, iş emri veya bildirim
güncellemesinden sonra yenilenir.

### Dört adımlı senaryo

1. **İlçe, konum türü veya alan seç.** Girişten sonra tüm Düzce haritası açılır.
   Nokta renkleri durumu gösterir: onaylı sorun (kırmızı), incelenecek bulgu
   (turuncu), bulgu yok (yeşil), henüz analiz edilmedi (gri), vatandaş bildirimi
   (mavi). Haritanın üstündeki iki açılır listeden **İlçe** (Tüm Düzce, Düzce
   Merkez, Akçakoca, Cumayeri, Çilimli, Gölyaka, Gümüşova, Kaynaşlı, Yığılca;
   yanında kare sayısı) ve **Konum türü** (sağlık tesisi, toplu taşıma durağı, kamu
   hizmeti, park, sosyal tesis/dernek, okul/anaokulu, ibadet yeri, pazar/alışveriş,
   spor/oyun alanı, erişilebilir tesis, yaya geçidi, vatandaş bildirimi yoğun bölge
   yakını) seçilebilir. İlçe seçilince ilçe sınırı haritada
   çizilir ve harita o ilçeye yakınlaşır; ilçe+konum türü birlikte daraltılabilir.
   **Haritadan alan seç** düğmesine basıp haritada sürükleyerek dikdörtgen çizin;
   çizim ilçe seçiminin yerine geçer, konum türü filtresiyle birleşir. Küçük bir
   alan için haritayı yakınlaştırın. Seçimden sonra özet satırı (kare sayısı,
   analiz edilmemiş kare, onaylı sorun, incelenecek bulgu, vatandaş bildirimi) ve
   seçime göre **Seçili ilçeyi / bölgeyi / konum türünü analiz et (N kare)**
   düğmesi görünür. **Seçimi temizle** ilçe, konum türü ve çizili alanı birlikte
   sıfırlar. Seçim yokken haritadaki noktalara tıklayarak kareleri tek tek
   inceleyebilirsiniz; analiz edilmemiş bir kare açıldığında 3. adımda
   **Analiz et** düğmesi çıkar. Haritada noktanın üzerine gelince fotoğraf
   önizlemesi (ilçe · dosya adı) çıkar; tıklanan noktanın fotoğraf ve durum
   açılır penceresi haritada kalır ve kare 3. adımda açılır.
   - **Kare galerisi (Görsel seçici):** Haritanın hemen altındaki bölüm, seçili
     alandaki tüm kareleri (Tüm Düzce'de 489) küçük resimli kartlar hâlinde
     gösterir. Kartta ilçe, konum türü, dosya adı ve durum rozeti bulunur:
     incelenecek/onaylı bulgu sayısı (**6 bulgu**), **Bulgu yok** veya **Analiz
     bekliyor**. Ara kutusu dosya adı, ilçe ve konum türünde arar; durum
     sekmeleri **Tümü / Bulgu içerenler / Analiz edilenler / Bekleyenler**,
     sıralama listesi **Önerilen sıra / Bulgu sayısı / Çekim tarihi** seçeneklerini
     sunar. İlk 24 kart görünür, **Daha fazla göster** düğmesi 24'erli artırır.
     Karta tıklanınca kare 3. adımda açılır; seçili kart çerçeveli kalır ve
     inceleme panelindeki **Galeride seç** düğmesi galeriye geri götürür.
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
     **Kareyi incele** ile 3. adımda açılır, **Analiz et** ile modellenir;
     analizden sonra bulgu onaylama ve iş emri akışı diğer karelerle aynıdır.
     Panelde ayrıca aranan noktanın 300 m yakınındaki mevcut veri kümesi
     kareleri (en fazla 3) küçük resim, mesafe ve durumla listelenir. Aynı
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
2. **Bulguları incele.** Bulgular yüksek etki önce olacak şekilde listelenir. Üstte
   dört sayaç vardır: **İnceleme bekleyen**, **Onaylı · iş emri bekliyor**,
   **İş emrinde**, **Elendi**. Altındaki "Sonraki adım" cümlesi ne yapılacağını
   söyler. Sekmeler: **Kuyruk / Elendi / İş emrinde / Tümü**. Karttaki **İncele**
   düğmesi kareyi 3. adımda açar.
3. **İncele ve karar ver.** Sokak görseli, modelin kutuları (seçili bulgunun kutusu
   kalın çizilir) ve sağda karar paneli görünür. Görselin üstündeki araç çubuğuyla
   **%100–%300** arasında %25 adımlarla yakınlaştırılır (**− / + / Sığdır**;
   yakınlaştırınca görsel kendi alanında kaydırılır), **Kutuları gizle/göster**
   düğmesi tespit kutularını kapatıp açar. Görsele basınca veya **Tam ekran aç**
   düğmesiyle kare tüm ekranda açılır; sürükleyerek gezilir, fare tekerleği, iki
   parmak veya çift tıklamayla **%800**'e kadar yakınlaştırılır, **Kapat** veya
   **Esc** ile çıkılır. Bulgu, iş emri doğrulama, konum sorgusu ve vatandaş
   bildirimi fotoğrafları da aynı şekilde açılır. Görselin altındaki bilgi kartları
   **İlçe**, **Konum türü**, **Koordinat**, **Çekim tarihi**, **Kaynak** ve
   **Durum** alanlarını gösterir; yükleme sırasında **Görsel yükleniyor…** yazar.
   Aynı karede birden fazla sorun bulgusu varsa paneldeki çiplerle aralarında
   geçilir. Kare henüz analiz edilmemişse panelde **Analiz et** düğmesi görünür;
   düğmeye basılınca kısa süre **Analiz ediliyor…** yazar, yalnızca o kare
   modellenir ve sonuç aynı panelde açılır.
   - **Onayla:** Bulgu onaylanır; isteğe bağlı saha notu yazılabilir. Onaylanan
     bulgu için aynı panelde **İş emri oluştur** formu açılır (sorumlu birim,
     öncelik Normal/Acil, hedef tarih).
   - **Ele:** Eleme nedeni seçilir (Yanlış sınıf / Kutu konumu hatalı / Arka plan /
     gölge / Diğer). Bulgu **Elendi** sekmesine geçer; **Geri al** ile kuyruğa
     dönebilir.
   - **Beklet:** Onaylı bulguyu yeniden "İnceleme bekliyor" durumuna alır.
   - İş emri oluşturulan bulgu **İş emrinde** sekmesine geçer; panelde
     **İş emrine git** düğmesi görünür. Aynı bulgu için ikinci iş emri açılamaz.
4. **İş emirlerini takip et.** Model bulgusu veya vatandaş bildiriminden açılan tüm iş
   emirleri tek listede toplanır. Sekmeler **Tümü / Atandı / Çalışma sürüyor /
   Tamamlandı**; kartta iş emri numarası, öncelik, hedef tarih, kaynak ve (varsa)
   koordinat bağlantısı bulunur. Sorumlu birim, öncelik, durum, hedef tarih ve
   çözüm/saha notu aynı karttan güncellenir; **Tamamlandı** seçilirken saha notu
   zorunludur. **Tamamlandı** durumundaki iş emrinde **Yeni fotoğrafla doğrula**
   düğmesi aynı noktanın güncel Mapillary sokak fotoğrafını getirir, ilk kareyle
   yan yana gösterir ve **Sorun giderildi** / **Sorun devam ediyor** kararını
   kaydeder; "devam ediyor" iş emrini yeniden **Çalışma sürüyor** durumuna alır.
   Model bulgusu iş emirlerindeki **Kareyi incele** düğmesi ilgili kareyi
   3. adımda açar. **Vatandaş bildirimleri** bölümü açılır paneldedir: yeni bildirim
   **İncelemeye al** veya **Uygun değil** yapılır; incelemedeki bildirim için
   **İş emri oluştur** formu açılır. Her bildirim kartında vatandaşa verilen takip
   kodu görünür.

Örnek sunum akışı: giriş yap → ilçe ve konum türü seç (ör. Düzce Merkez + sağlık
tesisi yakını) veya haritada alan çiz → **Seçili ilçeyi analiz et (N kare)** →
bulguyu **İncele** → **Onayla** → **İş emri oluştur** → 4. adımda durumu
**Çalışma sürüyor** ve **Tamamlandı** yap → **İş emirlerini CSV indir**.

### Sabit kurallar

- Model yalnızca Düzce + açık kaynak birleşik veriyle eğitilen YOLO ağırlığı
  (`runs/train/accessibility_finetune/weights/best.pt`) ile çalışır ve güven eşiği
  sabittir: **0.10** (`CONFIDENCE`). Arayüzde eşik değiştirici yoktur. Bu ağırlık
  `scripts/train_duzce_cv.py --final` ile 16 etiketli Düzce karesi (4 kez tekrar)
  ve 46 boş negatif üzerinde, temel model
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
  3. adımda tek bir analiz edilmemiş kare açıldığında **Analiz et** düğmesi o
  kareyi `POST /api/infer` ile analiz eder. İki yol da aynı sabit güven eşiğini
  ve aynı ölçek ayarını kullanır, daha önce analiz edilmiş kareyi yeniden analiz
  etmez ve bulgu üretmek otomatik onay değildir. İlerleme harita altındaki satırda,
  bildirimde ve inceleme panelinde gösterilir.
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
  görmediği kat modeliyle uygulamanın `predict` hattı kullanılarak puanlandı
  (güven 0,001'de tüm kutular sıralanır, 101 noktalı AP, yalnızca gerçek kutusu
  olan sınıflar ortalanır). Kat dışı sonuç: precision %19,0, recall %31,6,
  mAP@0.5 **0,135**, mAP@0.5:0.95 **0,054**; katların mAP@0.5'i 0,193–0,512.
  Sınıf başına mAP@0.5: `surface_problem` 0,319, `missing_ramp` 0,147,
  `obstacle` 0,076, `curb_ramp` 0,000 (3 kutu var, eşleşen tahmin yok).
  Aynı ölçüm hattı eski epoch 29 ağırlığında mAP@0.5 0,0001 veriyordu. Sabit
  0,10 eşiğinde eski model 16 karede yalnızca 2 kutu (1 kare, 0 doğru) üretirken
  yeni kat dışı model 10 karede 16 kutu üretti; bunların 6'sı doğru
  (precision %37,5, recall %10,5). Paketteki 489 güncel karenin taramasında
  model 43 karede 47 sorun bulgusu üretti (28 `surface_problem`, 19 `obstacle`;
  en düşük güven 0,10, medyan 0,14, en yüksek 0,60); hiçbir bulgu otomatik
  onaylanmadı. Temel modelin birleşik doğrulama kümesindeki epoch 29
  skoru (precision %91,5, recall %57,5, mAP@0.5 0,744) ağırlıklı olarak açık
  kaynak görsellerden gelir ve Düzce başarımını göstermez. 16 etiketli kare
  hâlâ çok küçüktür, etiketler kaba araç çekimidir ve son model bu 16 kareyi
  gördüğü için dürüst tahmin yalnızca kat dışı sonuçtur; ayrı dokunulmamış test
  kümesi yoktur. Bu nedenle sistem "insan onaylı karar desteği" olarak sunulur;
  otomatik tespit iddiası yoktur ve her bulgu saha doğrulaması gerektirir.
- Klavye: 3. adımda `←` / `→` bulgular arasında geçer; alan çizimi sırasında
  `Escape` çizimi iptal eder.
- **Tarama özetini CSV indir** seçili ilçe/konum türü/alanın sınıf dağılımını
  (Kapsam, Güven eşiği, Bulgu sınıfı, Toplam, Onaylı, Bekleyen, Hatalı)
  `duzce_bolge_tarama_ozeti.csv` olarak indirir. **İş emirlerini CSV indir**
  (`GET /api/work-orders/export.csv`) seçili durum sekmesi, ilçe veya harita
  alanına göre 15 sütunlu, UTF-8 (BOM'lu) dosya üretir; son sütun
  **Çözüm doğrulaması** kararını ("Sorun giderildi" / "Sorun devam ediyor" ve
  tarih) taşır.

### Vatandaş bildirimleri ve iş emirleri (ayrıntılar)

- Oturum açma sayfasındaki **Vatandaş olarak sorun bildir** bağlantısı herkese açık
  formu açar (`/citizen-report.html`). Vatandaş haritada nokta seçebilir veya konum
  izniyle mevcut konumunu alabilir; sorun türü, açıklama ve JPEG/PNG/WebP fotoğraf
  gönderir.
- Fotoğraf 5 MB ile sınırlıdır, sunucuda JPEG'e dönüştürülür ve kamera metadata'sı
  yeniden kaydedilmez. Konum ve fotoğraf belediye kullanıcılarına özeldir; anonim
  form iletişim bilgisi toplamaz.
- Belediye panelinde vatandaş bildirimleri 4. adımdaki **Vatandaş bildirimleri**
  bölümünde ve haritada mavi noktalarla görünür; mavi noktaya tıklanınca ilgili kart
  açılır. Yeni bildirim için **İncelemeye al** veya **Uygun değil** seçilir; uygun
  bulunmayan bildirim **Yeniden incelemeye al** ile geri alınabilir.
- İş emri oluşturma formu yalnızca **İncelemede** durumundaki bildirim kartında
  görünür; sorumlu birim bildirim türüne göre önerilir (ör. geçiş engeli → Ulaşım).
  İş emri açılınca bildirim **İş emri oluşturuldu** olur ve kartta bağlı iş emri
  özeti görünür.
- Model bulgusundan iş emri yalnızca **onaylanmış** bulgu için açılabilir
  (`POST /api/detections/{detection_id}/work-orders`); onaylanmamış bulgu için API
  409 döner. Başlık sınıfa göre otomatik belirlenir (ör. `obstacle` için "Kaldırım
  geçiş engeli saha incelemesi").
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
  bunu açıkça uyarı olarak yazar. Kare 2026 tarihli değilse panel ayrıca sarı
  notla Mapillary’de bu noktanın 2026 tarihli karesi bulunmadığını söyler. `PATCH /api/work-orders/{id}/verification`
  gövdesi `{"verdict": "resolved" | "ongoing", "note": "..."}` olur:
  `resolved` iş emrini **Tamamlandı** bırakır, `ongoing` iş emrini yeniden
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

- `frontend/index.html`: giriş ekranı, üst çubuk, durum özeti (`#statusSection`),
  dört adım bölümü (`#mapSection`, `#findingsSection`, `#reviewSection`,
  `#workOrdersSection`) ve haritanın altındaki kare galerisi
  (`#gallerySection`). Her düğme ve alanın bir `id`'si vardır; `app.js` bu
  `id`'lerle çalışır.
- `frontend/styles.css`: renk değişkenleri (`:root`), yerleşim (`.panel`,
  `.status-grid`, `.review-grid`, `.finding-card`, `.order-card`) ve mobil kurallar.
- `frontend/app.js`: tek dosya, yorum başlıklarıyla bölümlenmiştir:
  - `state` ve yardımcılar (`$`, `escapeHtml`, `fetchJson`, `showNotice`,
    `canManage`, `boundsParam`, `hasSelection`, `pointInSelection`,
    `appendSelectionParams`, `selectionLabel`, `analyzeVerb`)
  - durum özeti (`loadOverview`, `renderOverview`)
  - giriş/oturum (`showLogin`, `startSession`, giriş ve çıkış formu)
  - harita ve seçim (`initMap`, `loadDistricts`, `drawDistrictBoundary`,
    `fitSelectionPoints`, `applySelectionChange`, `applyDistrictSelection`,
    `applyCategorySelection`, `beginDraw`, `updateDraw`, `finishDraw`,
    `clearRegion`)
  - veri yükleme (`loadGeoPoints`, `loadRecords`)
  - kare galerisi (`buildGalleryItems`, `galleryBadge`, `renderGalleryCard`,
    `syncGalleryActive`, `renderGallery`)
  - bulgu kuyruğu (`findingState`, `buildFindings`, `renderFindings`)
  - inceleme paneli (`openFrame`, `drawBoxes`, `renderReview`,
    `renderFindingPanel`, `applyImageZoom`, `changeImageZoom`, `resetImageZoom`,
    `renderFrameMeta`, `analyzeFrame`, `submitReview`, `createFindingOrder`)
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

Sadeleştirilmiş arayüzde kullanıcı yönetimi ekranı yoktur; hesaplar
`scripts/manage_users.py` veya yönetici oturumuyla `/api/users` uçları üzerinden
yönetilir.

- `admin` / `reviewer`: alan analizi başlatabilir, bulguları onaylayabilir,
  eleyebilir veya bekletebilir, iş emri oluşturup güncelleyebilir ve vatandaş
  bildirimlerini işleme alabilir.
- `viewer`: yalnızca okur ve CSV indirir. Analiz düğmesi "Analiz için yönetici veya
  incelemeci yetkisi gerekir" mesajıyla pasiftir; inceleme karar düğmeleri
  gizlenir; iş emri ve vatandaş bildirimi formları kilitlidir.

Parolalar PBKDF2 ile hashlenir, oturum çerezleri HTTP-only ve SameSite=Strict
olarak saklanır. TLS arkasındaki kurulumlarda `AUTH_COOKIE_SECURE=1` ayarlayın.
