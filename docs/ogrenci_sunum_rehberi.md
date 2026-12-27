# Düzce Erişilebilirlik Uygulaması: Öğrenci Rehberi

## 1. Uygulama ne yapıyor?

Bu proje, Düzce'deki sokak görsellerini haritada gösteren ve belediye çalışanının
bu görsellerden erişilebilirlik sorunlarını çıkarıp iş emrine dönüştürmesini
sağlayan bir prototiptir. Belediye çalışanı tek bir sayfada dört adımı sırayla
yapar:

1. **İlçe, konum türü veya alan seç** – açılır listeden ilçe (ör. Akçakoca) ve
   konum türü (ör. sağlık tesisi yakını) seçer ya da haritada bir dikdörtgen çizer;
   isterse **Konum ara** kutusuna bir yer adı yazıp o nokta için Mapillary'den
   canlı sokak fotoğrafı çektirebilir.
2. **Bulguları incele** – seçimden çıkan model bulgularını listede görür.
3. **İncele ve karar ver** – kareyi yakından inceler; bulguyu onaylar, eler veya
   bekletir; onayladığı bulgu için iş emri oluşturur.
4. **İş emirlerini takip et** – oluşturduğu iş emrinin durumunu günceller;
   tamamlanan iş emrini **Yeni fotoğrafla doğrula** düğmesiyle aynı noktanın
   güncel Mapillary fotoğrafına bakıp "sorun giderildi / sorun devam ediyor"
   kararını kaydeder.

Vatandaş sayfasında ayrıca üç şey vardır: konum seçilince yakın çevrede zaten
bildirim veya belediye karesi varsa uyarı; bildirim gönderene kısa bir **takip
kodu**; bu kodla **İncelemede / İş emri oluşturuldu / Tamamlandı** durumunu
gösteren **Bildirim takibi** bölümü.

Bulgu sınıfları:

- `curb_ramp`: erişilebilir rampa (olumlu bilgi; iş emri gerektirmez)
- `missing_ramp`: rampa eksikliği
- `obstacle`: geçiş engeli
- `surface_problem`: bozuk yüzey

Bu uygulama belediyenin doğrulanmış envanteri veya erişilebilir rota planlayıcısı
değildir. Modelin kayıtlı başarımı hâlâ sınırlıdır: 16 etiketli Düzce karesinde
4 katlı çapraz doğrulamanın kat dışı sonuçları 640 px'te mAP@0.5 0,135, precision
%19, recall %32; sabit 0,10 eşiğinde 16 karede 16 kutu üretir, bunların 6'sı
doğrudur. Eski ağırlık aynı hatta mAP@0.5 0,0001 veriyor ve 16 karede yalnızca
2 yanlış kutu üretiyordu. Bu yüzden modelin bulduğu her şey "öneri"dir ve mutlaka
insan tarafından onaylanır. Modelin bulgu bulmaması da o yerde sorun olmadığı
anlamına gelmez.

## 2. Hangi arayüz ana uygulama?

Ana uygulama FastAPI sunucusuyla açılan HTML/JavaScript panelidir:

```powershell
.\venv\Scripts\python.exe -m uvicorn backend.main:app --host 0.0.0.0 --port 8502
```

Tarayıcı adresi: `http://localhost:8502`

İki sayfa vardır:

- `/` : Belediye çalışanının giriş yapıp dört adımı kullandığı ana panel.
- `/citizen-report.html` : Vatandaşın haritada nokta seçip fotoğraf ve açıklamayla
  sorun bildirdiği herkese açık form. Giriş ekranındaki
  **Vatandaş olarak sorun bildir** bağlantısıyla açılır. Konum seçilince yakın
  çevre uyarısı gösterilir; gönderim sonrası takip kodu verilir ve aynı sayfadaki
  **Bildirim takibi** bölümünden kodla durum sorgulanır.

Projede ikinci bir arayüz yoktur; eski Streamlit prototipi kaldırılmıştır.

## 3. Dosyalar ve kod haritası

- `frontend/index.html`: Giriş ekranı, üst çubuk, durum özeti (`#statusSection`)
  ve dört adım bölümü. Bölümlerin `id`'leri sırayla `#mapSection`,
  `#gallerySection`, `#findingsSection`, `#reviewSection`,
  `#workOrdersSection`'dır. 1. adımda ilçe ve konum türü seçimi için
  `#districtSelect` ve `#categorySelect` açılır listeleri bulunur. Kare
  galerisinde `#gallerySearch`, `#galleryFilterTabs`, `#gallerySort`,
  `#galleryGrid`, `#galleryMore`; inceleme görüntüleyicisinde `#zoomOut`,
  `#zoomIn`, `#zoomReset`, `#toggleBoxes`, `#frameMeta`, `#backToGallery`
  öğeleri vardır. 1. adımdaki konum arama kutusunda `#placeSearchInput`,
  `#placeSearchButton`, `#placeSearchStatus`, `#placeResults` ve
  `#placeQueryPanel` bulunur. Her düğmenin bir `id`'si vardır (`#selectMapRegion`,
  `#analyzeRegion`, `#approveFinding`, `#findingOrderForm` gibi); `app.js` bu
  `id`'lerle çalışır.
- `frontend/styles.css`: Renk değişkenleri (`:root`), kart/panel yerleşimi,
  `.selection-bar` (ilçe/konum türü satırı), `.status-grid` (durum kartları) ve
  dar ekran kuralları.
- `frontend/app.js`: Uygulamanın beyni. Tek dosyadır ve yorum başlıklarıyla
  bölümlenmiştir:
  - **Durum ve yardımcılar:** `state` (ekrandaki tüm veriler), `$` (kısa
    `querySelector`), `escapeHtml`, `fetchJson`, `showNotice`, `canManage`,
    `hasSelection`, `pointInSelection`, `appendSelectionParams`, `selectionLabel`,
    `analyzeVerb`.
  - **Durum özeti:** `loadOverview` (`GET /api/overview`), `renderOverview`.
  - **Giriş/oturum:** `showLogin`, `startSession`, giriş ve çıkış formu.
  - **Harita ve seçim:** `initMap`, `loadDistricts` (`GET /api/districts`),
    `drawDistrictBoundary`, `fitSelectionPoints`, `applySelectionChange`,
    `applyDistrictSelection`, `applyCategorySelection`, `beginDraw`,
    `updateDraw`, `finishDraw`, `clearRegion`.
  - **Veri yükleme:** `loadGeoPoints` (harita noktaları ve renkleri),
    `loadRecords` (seçili ilçe/konum türü/alandaki bulgular).
  - **Kare galerisi:** `buildGalleryItems` (süzgeç, arama, sıralama ve sayaçlar),
    `galleryBadge` (durum rozeti), `renderGalleryCard`, `syncGalleryActive`,
    `renderGallery` (24'lük sayfalama).
  - **Konum arama ve canlı fotoğraf:** `distanceMeters` ve `formatDistance`
    (mesafe hesabı ve yazımı), `setPlacePin` / `removePlacePin` (aranan konum
    iğnesi), `resetPlaceSearch`, `searchPlaces` (`GET /api/places/search`),
    `renderPlaceResults`, `selectPlaceResult`, `nearbyDatasetFrames` (300 m
    içindeki mevcut kareler), `renderPlaceQueryPanel`, `capturePlacePhoto`
    (`POST /api/places/photo`), `refreshAfterPlaceCapture` (yeni kareyi harita,
    galeri ve kayıtlara ekler), `openPlaceFrame` (kareyi 3. adımda açar).
  - **Bulgu kuyruğu:** `findingState`, `buildFindings`, `renderFindings`.
  - **İnceleme paneli:** `openFrame`, `drawBoxes` (kutuları tuvale çizer),
    `renderReview`, `renderFindingPanel`, `applyImageZoom`, `changeImageZoom`,
    `resetImageZoom`, `renderFrameMeta`, `analyzeFrame`, `submitReview`,
    `createFindingOrder`.
  - **İş emirleri:** `loadWorkOrders`, `renderWorkOrders`, `focusOrder`;
    çözüm doğrulaması `renderOrderVerification`, `renderVerificationCompare`,
    `captureVerificationPhoto` (`POST /api/work-orders/{id}/verification`),
    `submitVerificationVerdict` (`PATCH /api/work-orders/{id}/verification`).
  - **Vatandaş bildirimleri:** `loadCitizenReports`, `renderCitizenReports`,
    `updateCitizenReport`, `openCitizenReport`, `formatTrackingCode`.
  - **Bölge analizi ve CSV:** `analyzeRegion`, `downloadAreaSummary`.
  - **Olay dinleyicileri ve başlangıç:** düğme tıklamaları, açılır liste
    değişimleri, form gönderimleri, `initialize()`.
- `frontend/citizen-report.html`, `frontend/citizen-report.js`: Vatandaş formu.
  Yakın çevre uyarısı `checkNearby` (`GET /api/citizen-reports/nearby`) ve
  `renderNearbyWarning`; takip bölümü `lookupTracking`
  (`GET /api/citizen-reports/track/{code}`), `trackingView`,
  `renderTrackingResult`, `publicStatusLabel`, `normalizeTrackingCode`,
  `formatTrackingCode`.
- `backend/main.py`: API adresleri, veri kuralları, kullanıcı yetkileri ve dosya
  kayıtları. Arayüzün kullandığı başlıca uçlar:
  - `GET /api/auth/me`, `POST /api/auth/login`, `POST /api/auth/logout`
  - `GET /api/overview` (durum özeti: kare, bulgu, iş emri ve bildirim sayıları)
  - `GET /api/geo-images` (harita noktaları), `GET /api/thumbnail` (harita ve
    galeri küçük resmi; `image` ve `w` parametreleriyle JPEG döner, diske
    önbelleğe alır), `GET /api/districts` (ilçe sınırı, kutu, kare sayısı ve
    konum türü dağılımı)
  - `GET /api/images` (seçili kayıtlar; `bbox`, `district`, `category` süzgeçleri)
  - `POST /api/infer` (tek kare analizi), `POST /api/infer/region` (seçili ilçe,
    konum türü veya alandaki analiz edilmemiş kareleri işler)
  - `POST /api/review/{detection_id}` (onay / ele / beklet)
  - `GET /api/review/summary` (tarama özeti CSV'si için sayılar; aynı süzgeçler)
  - `POST /api/detections/{detection_id}/work-orders` (bulgudan iş emri)
  - `GET /api/work-orders`, `PATCH /api/work-orders/{id}`,
    `POST /api/work-orders/{id}/verification` (tamamlanmış iş emri için yeni
    doğrulama fotoğrafı getirir),
    `PATCH /api/work-orders/{id}/verification` (`resolved` / `ongoing` kararı),
    `GET /api/work-orders/export.csv` (`status`, `bbox`, `district`; son sütun
    "Çözüm doğrulaması")
  - `POST /api/citizen-reports`, `GET /api/citizen-reports`,
    `GET /api/citizen-reports/nearby` (75 m içindeki bildirim ve kare özeti,
    giriş gerekmez), `GET /api/citizen-reports/track/{code}` (takip koduyla
    durum, giriş gerekmez),
    `PATCH /api/citizen-reports/{id}`,
    `POST /api/citizen-reports/{id}/work-orders`
  - `GET /api/places/search` (Nominatim ile Düzce içinde yer arama, en fazla 5
    sonuç), `POST /api/places/photo` (aranan konuma en yakın Mapillary sokak
    fotoğrafını canlı indirir, `data/place_queries/` altına arşivler ve veri
    kümesine ekler)
  - Seçim yardımcıları: `load_duzce_district_boundaries`,
    `district_for_coordinates`, `records_in_selection`. `load_geo_points` ve
    `append_expanded_coverage_records` aynı Mapillary kimliğini bir kez ekler
    (`reference_metadata_ids`); böylece referans karelerle genişletilmiş kümedeki
    aynı kare haritada çift görünmez. `run_model_detections_batch` bir paketteki
    kareleri görsel boyutuna göre gruplar, aynı boyuttakileri `REGION_BATCH_SIZE`
    (8) parçalar hâlinde tek Ultralytics çağrısında çalıştırır; `detections_from_result`
    sonucu tespit sözlüğüne çevirir.
  - Konum arama yardımcıları: `search_places` (Nominatim isteği, Düzce süzgeci,
    10 dakikalık önbellek ve 1,1 saniyelik istek aralığı), `mapillary_images_near`
    (Mapillary Graph API'den yarıçap içindeki adaylar; her istekte 2.000'e kadar),
    `capture_place_photo` (en yakın adayı seçer, indirir, arşivler),
    `dataset_frames` ve `find_existing_dataset_frame` (mevcut veri kümesinde aynı
    kimliği veya 40 m içindeki kareyi arar), `existing_place_query_frame` (60 m
    içindeki aynı sorgu noktasını arar), `save_place_photo`,
    `write_place_query_metadata`, `dataset_metadata_sources` (üç metadata
    kaynağını tek listede birleştirir), `append_place_query_records` (konum
    sorgusu karelerini kayıtlara katar).
  - Takip kodu yardımcıları: `generate_tracking_code` (8 karakter,
    `ABCDEFGHJKLMNPQRSTUVWXYZ23456789`), `normalize_tracking_code`,
    `format_tracking_code` (`XXXX-XXXX`), `backfill_tracking_codes` (eski
    bildirimlere kod atar).
  - Çözüm doğrulama yardımcıları: `select_verification_candidate` (aday seçimi:
    ilk kare ve eski doğrulama kareleri elenir; ilk turda ilk kareyle aynı çekim
    turundaki <10 m komşular atlanır; önce iş sonrası çekim, sonra yakınlık, sonra
    yaya çekimi önceliği), `verification_candidate_key`,
    `resolve_verification_image` (veri kümesindeki kareyi yeniden kullanır, yoksa
    indirir), `work_order_verification_frame_ids`, `dataset_frame_by_id`.
  - Veritabanı (`results/accessibility_users.sqlite3`): `citizen_reports.tracking_code`,
    `work_orders.completed_at` sütunları ve `work_order_verifications` tablosu
    (iş emri, kare, Mapillary kimliği, çekim tarihi, mesafe, `captured_after_work`,
    karar, not, karar veren, tarih). Eski veritabanları `init_auth_db` içinde
    otomatik taşınır.
- `data/`: Yalnızca Düzce görselleri, koordinatlar ve eğitim etiketleri. Eski
  Sakarya kayıtları `data/legacy_sakarya/` arşivindedir ve kullanılmaz.
  `data/ground_truth_150` 68 kayıttır: 16 etiketli karede 57 kutu, 46 boş
  negatif; 6 sahte (tüm kareyi kaplayan) etiket
  `data/ground_truth_150/quarantine_pseudo_labels/` klasörüne ayrıldı. 67 kaydın
  GPS'i vardır; GPS'siz 7 tespitli kare Düzce Merkez'e eklendi. `data/heldout_eval`
  aynı 16 etiketli karenin çapraz doğrulama havuzudur; `train_duzce_cv.py` onu
  katlara bölerek kullanır, ayrı dokunulmamış test kümesi yoktur.
- `runs/train/accessibility_finetune/weights/best.pt`: Uygulamanın yüklediği YOLO
  modeli (`scripts/train_duzce_cv.py --final` çıktısı; 16 etiketli Düzce karesi +
  46 negatifle ince ayarlanır). Temel ağırlık
  `runs/train/accessibility_combined/weights/best.pt` dosyasıdır.
- `results/`: Kaynak tespitler, model sonuçları, ölçümler ve inceleme durumları.
  `results/fine_tune_metrics.json` kat dışı (out-of-fold) çapraz doğrulama
  sonuçlarını ve 0,10 eşiğindeki kutu sayılarını tutar.
- `scripts/`: Çapraz doğrulama ve son model eğitimi (`train_duzce_cv.py`), eski
  temel model hazırlığı (`train_finetune.py`), görüntü toplama
  (`fetch_expanded_coverage.py`), Ultralytics ölçümü (`evaluate_model.py`) ve
  kullanıcı oluşturma komutları.
- `tests/`: API, seçim, iş kuralları, konum arama/canlı fotoğraf ve görüntü
  toplama sınıflandırmasını doğrulayan otomatik testler.

Ek sokak görselleri `scripts/fetch_expanded_coverage.py --per-district 400
--replace --since 2025-01-01 --poi-radius 300` ile alındı. Betik durak, sağlık ve
tedavi birimleri (fizyoterapi/ergoterapi dahil), sosyal tesis/engelli derneği,
erişilebilir tuvalet-otopark-spor tesisi, yaya geçidi, kamu hizmeti, park,
okul/anaokulu, cami/ibadet yeri, pazar/süpermarket/AVM, spor tesisi/fitness/oyun
alanı ve anonimleştirilmiş bildirim yoğunluğu noktalarının 300 m yakınını
önceliklendirir; kareler etiketlenmez, modeli kendiliğinden iyileştirmez.
Yalnızca 2025-01-01 sonrası çekilmiş Mapillary kareleri alınır. Mapillary'de
Düzce için 2026 tarihli kare yoktur; paketteki 489 karenin tamamı 18 Temmuz 2025
tarihlidir. Haritada yalnızca bu 489 güncel kare görünür (Düzce Merkez 271,
Çilimli 104, Akçakoca 90, Gümüşova 24; Cumayeri, Gölyaka, Kaynaşlı ve Yığılca
için 2025-01-01 sonrası uygun kare yoktur, 0). Konum türü dağılımı: toplu taşıma
163, ibadet yeri 143, okul 48, alışveriş 39, sağlık 34, spor 33, park 24, kamu
hizmeti 5. 2025-01-01 öncesi ve çekim tarihi bilinmeyen kareler uygulamada
gösterilmez; eski metadata `metadata_before_2025-01-01.json` arşivindedir.
Paketteki 489 karenin analizi hazırdır: 43 karede 47 sorun bulgusu (28
`surface_problem`, 19 `obstacle`), tamamı inceleme bekler. Model eğitimi ve
ölçümünde kullanılan 16 etiketli kare (2019–2020) haritada, galeride ve bulgu
kuyruğunda görünmez; yalnızca veri kümesi dosyalarında kalır.

## 4. Dört adımda ekranda ve kodda ne oluyor?

### Girişten sonra: Durum özeti

Giriş yapılınca `startSession` önce `loadOverview` ile `GET /api/overview`
adresinden özet sayıları alır; `renderOverview` sayfanın üstündeki dört kartı
doldurur: **Kare** (analiz edilen / bekleyen), **İnceleme bekleyen bulgu**
(onaylı · iş emri bekleyen, iş emrinde ve elenen sayılarıyla), **Açık iş emri**
(gecikmiş / tamamlanan) ve **Yeni vatandaş bildirimi** (incelemede / toplam).
Kartların altındaki **Önerilen sonraki adım** cümlesi seçili duruma göre ne
yapılacağını söyler (ör. seçim yokken "1. adımda ilçe, konum türü veya alan
seçin", iş emri yokken "3. adımda iş emrine dönüştürün"). Özet yalnızca haritada
görünen (GPS'i olan) kareleri sayar; böylece kartlardaki sayılar haritadaki
nokta sayısı ve seçim özetiyle aynıdır. Seçim değişince,
analiz bitince, inceleme kararı verilince, iş emri oluşturulunca/güncellenince
ve bildirim işlenince `loadOverview` yeniden çağrılır.

### Adım 1: İlçe, konum türü veya alan seç ve analiz et

1. Girişten sonra `startSession` haritayı (`initMap`) kurar, `loadDistricts`
   ilçeleri `GET /api/districts` adresinden alır, noktalar `loadGeoPoints` ile
   `GET /api/geo-images` adresinden gelir. Nokta rengi durumunu gösterir:
   kırmızı onaylı sorun, turuncu incelenecek bulgu, yeşil bulgu yok, gri henüz
   analiz edilmedi, mavi vatandaş bildirimi. Her noktanın fotoğraf ipucu
   (`bindTooltip`, fareyle üzerine gelince) ve fotoğraflı açılır penceresi
   (`bindPopup`) vardır; ikisi de küçük resmi `/api/thumbnail` adresinden alır.
   Noktaya tıklamak açılır pencereyi açar ve kareyi 3. adımda gösterir.
2. Ekranın üstündeki **İlçe** açılır listesi `#districtSelect`, **Konum türü**
   listesi `#categorySelect`'tir. Seçim değişince `applyDistrictSelection` veya
   `applyCategorySelection` çalışır. Seçim üç parçadan oluşur:
   `state.selectedDistrict` (ilçe adı), `state.selectedCategory` (konum türü
   kodu) ve `state.regionBounds` (çizilen dikdörtgen). `hasSelection` bunlardan
   biri var mı diye bakar; `pointInSelection` bir noktanın seçime girip
   girmediğini hesaplar. İlçe seçilince `drawDistrictBoundary` ilçe sınırını
   haritada çizer ve haritayı o ilçeye yakınlaştırır; ilçe sınırları gerçek
   poligonlardır, dikdörtgen sınır kutusu kullanılmaz.
3. **Haritadan alan seç** düğmesi varsa ilçe seçimini temizler ve
   `setDrawing(true)` yapar. Harita üzerinde `pointerdown` → `beginDraw`,
   `pointermove` → `updateDraw`, `pointerup` → `finishDraw` çalışır ve
   dikdörtgenin koordinatları `state.regionBounds` olarak saklanır. Çizim,
   seçili konum türüyle birlikte çalışır.
4. Her seçim değişikliğinde `applySelectionChange` özet satırını
   (`updateRegionSummary`), analiz düğmesini (`updateAnalyzeButton`), harita
   noktalarını (`renderGeoPoints`) ve bulguları (`loadRecords`) günceller.
   `loadRecords`, `/api/images` isteğine `appendSelectionParams` ile `district`,
   `category` ve/veya `bbox` parametrelerini ekler. **Seçimi temizle**
   (`clearRegion`) üç seçimi birlikte sıfırlar; `GET /api/districts` yanıtındaki
   kare sayıları listede parantez içinde görünür.
5. Analiz düğmesinin yazısı seçime göre değişir: **Seçili ilçeyi analiz et**,
   **Seçili bölgeyi analiz et** veya **Seçili konum türünü analiz et (N kare)**.
   Düğme `analyzeRegion` fonksiyonunu çalıştırır. Bu fonksiyon ilk istekte
   `POST /api/infer/region?district=...&category=...&confidence=0.10&limit=25`
   (veya `bbox=...`) adresine istek atar; yanıt "kalan kare" sayısını döndürür ve
   kare kalmayıncaya kadar paket paket devam eder. Sunucu `records_in_selection`
   ile yalnızca seçimdeki **analiz edilmemiş** kareleri işler; her paketteki
   kareleri önce görsel boyutuna göre gruplar, aynı boyuttakileri 8'lik parçalar
   hâlinde tek Ultralytics çağrısında çalıştırır (`run_model_detections_batch`)
   ve sonuçları `results/inference_results.json` dosyasına bir kez yazar; kaynak
   `results/detections.json` değiştirilmez. Karışık boyutlu kareleri aynı partiye
   koymak CPU'da yavaşlattığı için gruplama yapılır; ısınmış modelde 40 kare
   yaklaşık 1,2 saniye, ilk soğuk çağrı model yüklemesiyle yaklaşık 7 saniye
   sürer (eski soğuk ölçüm ~9 saniye).
6. Analiz bitince bulgular yeniden yüklenir, ilk bulgu listede seçili olur ve
   kullanıcı 2. adıma yönlendirilir. Analizi çalıştırmak bulguyu onaylamaz.

Güven eşiği sabittir: **0.10**. Panelde yalnızca `best.pt` çalışır.

### Kare galerisi (Görsel seçici)

- Haritanın altındaki `#gallerySection`, seçili alandaki tüm kareleri
  (vatandaş bildirimleri hariç) küçük resimli kartlar hâlinde listeler.
- `buildGalleryItems` her kare için durum rozetini hesaplar (`galleryBadge`):
  analiz edilmediyse **Analiz bekliyor**, bulgu yoksa **Bulgu yok**, varsa
  **N bulgu** (onaylı bulgu varsa onaylı renkte). Arama dosya adı, ilçe ve
  konum türünde çalışır; sekmeler **Tümü / Bulgu içerenler / Analiz edilenler /
  Bekleyenler**; sıralama **Önerilen sıra** (bulgulu kareler önce), **Bulgu
  sayısı** veya **Çekim tarihi** olabilir.
- `renderGallery` ilk 24 kartı çizer; `#galleryMore` düğmesi her tıklamada 24
  kart daha ekler. Karta tıklamak `openFrame` ile 3. adımı açar; seçili kart
  `syncGalleryActive` ile çerçevelenir. Seçim, filtre veya arama değişince
  galeri yeniden çizilir.
- Küçük resimler `GET /api/thumbnail?image=...&w=480` adresinden gelir.
  Sunucu görseli `resolve_dataset_image` ile doğrular, Pillow ile orantılı
  küçültür (max 1280 px, 80 px adımlarla yuvarlanır), JPEG olarak
  `THUMBNAIL_DIR` altında dosya başına bir kez önbelleğe alır ve
  `Cache-Control: private, max-age=86400` ile döner. Kartlarda
  `loading="lazy"` kullanılır; ilk açılışta tüm görseller indirilmez.

### Konum ara ve canlı fotoğraf

- Seçim çubuğunun altındaki **Konum ara** kutusuna mahalle, cadde, kurum veya
  yer adı yazılıp **Konum bul** (veya Enter) denir. `searchPlaces`
  `GET /api/places/search?q=...` isteği atar. Sunucudaki `search_places`, sorgu
  Düzce adı içermiyorsa sonuna `, Düzce` ekler ve OpenStreetMap Nominatim
  adresinde yalnızca Türkiye (`countrycodes=tr`) içinde arar; dönen sonuçlardan
  Düzce sınır kutusu (`DUZCE_FALLBACK_BOUNDS`) dışında kalanlar elenir, en fazla
  5 sonuç ilçesiyle listelenir. Sonuçlar 10 dakika bellekte önbelleğe alınır
  (`PLACE_SEARCH_CACHE_SECONDS`) ve Nominatim'e saniyede bir istekten sık
  gidilmez (`NOMINATIM_MIN_INTERVAL_SECONDS = 1.1`).
- `renderPlaceResults` sonuçları düğme olarak çizer; biri seçilince
  `selectPlaceResult` haritayı `flyTo` ile o noktaya uçurur, `setPlacePin` ile
  turuncu **aranan konum** iğnesini ve adını koyar. `distanceMeters` (haversine)
  ve `formatDistance` mesafeleri "350 m" / "1,8 km" biçiminde yazar.
- Yönetici/incelemeci oturumunda (`canManage`) seçim hemen ardından
  `capturePlacePhoto` `POST /api/places/photo?latitude=...&longitude=...`
  isteğini gönderir; panelde yükleniyor durumu görünür. Sunucudaki
  `capture_place_photo` sırayla 150 m, 600 m, 1,5 km ve 2,5 km yarıçapında
  (`PLACE_PHOTO_SEARCH_RADII_METERS`) Mapillary Graph API'den aday ister
  (`mapillary_images_near`, `bbox` ve `limit=2000`); kuşaklama (bounding box)
  yerine gerçek haversine mesafesi yarıçapın içinde kalan adaylar kullanılır.
  Her yarıçapta 2025-01-01 ve sonrasında çekilmiş adaylar (`is_recent_capture`)
  tercih edilir: güncel aday varsa en güncel çekim günü (`capture_day_rank`),
  sonra mesafe, sonra yaya çekimi sırasıyla en iyi aday seçilir; yalnızca eski
  aday varsa daha geniş yarıçap denenir, hiç güncel aday bulunamazsa en yakın
  eski aday gösterilir. Yanıt `target_capture_year: 2026` ve `capture_year_ok`
  alanlarını içerir; kare 2026 tarihli değilse panel `.place-photo-note.warn`
  ile "Mapillary’de bu noktanın 2026 tarihli karesi yok; gösterilen en güncel
  kare … tarihli" notunu yazar (2026 tarihli kare varsa not çıkmaz). Aday
  aranan noktaya 500 m'den uzaksa yanıtta `fallback: true` döner; panel
  mesafeyi ve "aranan noktanın hemen çevresinde Mapillary çekimi yok" notunu
  gösterir.
- Veri kümesi de eski tarihli kareleri göstermez: `load_records`,
  `load_geo_points`, `find_existing_dataset_frame` ve
  `existing_place_query_frame` yalnızca `captured_at` değeri 2025-01-01 ve
  sonrası olan kareleri kabul eder (`filter_recent_records`,
  `is_recent_capture`, `RECENT_CAPTURE_CUTOFF_MS`). Böylece 2017-2020 tarihli
  eski kareler haritada, galeride ve inceleme listesinde görünmez; etiketli
  `ground_truth_150` kareleri (2019) diskte ve tespit/doğrulama geçmişinde
  kalır, yeni bir iş emrinin doğrulamasında "önce" karesi olarak kullanılabilir.
- Seçilen küçük resim indirilir, Pillow ile JPEG'e çevrilir,
  `data/place_queries/images/place-<mapillary_id>.jpg` olarak kaydedilir ve
  `data/place_queries/metadata.json` dosyasına kayıt eklenir
  (`save_place_photo`, `write_place_query_metadata`). Kare anında haritaya,
  galeriye, harita noktalarına ve `/api/images` kayıtlarına **analiz bekliyor**
  durumuyla katılır (`refreshAfterPlaceCapture`). Paneldeki **Kareyi incele**
  düğmesi (`openPlaceFrame`) kareyi 3. adımda açar; **Analiz et** düğmesi
  modeli çalıştırır, sonrasında bulgu onaylama ve iş emri akışı diğer
  karelerle aynıdır.
- Panel ayrıca aranan noktanın 300 m yakınındaki mevcut veri kümesi karelerini
  (`nearbyDatasetFrames`, en fazla 3) küçük resim, mesafe ve durumla listeler;
  **İncele** düğmesi o kareyi açar.
- Aynı kare iki kez eklenmez: aynı Mapillary kimliği veri kümesinde varsa veya
  seçilen adaya 40 m içinde bir kare varsa (`find_existing_dataset_frame`),
  ya da aynı konum 60 m içinde daha önce sorgulandıysa
  (`existing_place_query_frame`) yeni dosya yazılmaz; yanıt
  `already_available` döner ve panel **Veri kümesinde zaten var** der.
- Mapillary erişim anahtarı sunucudaki `.env` dosyasından
  `MAPILLARY_ACCESS_TOKEN` adıyla okunur (`mapillary_access_token`). Anahtar
  yoksa, sonuç bulunamazsa veya indirme başarısızsa panel hatayı ve
  **Tekrar dene** düğmesini gösterir.
- Yalnızca görüntüleme yetkisi olan kullanıcı arama yapıp haritayı ve yakındaki
  kareleri görebilir; canlı fotoğraf çekmesi engellenir. Konum sorgusuyla
  eklenen kareler `data/` altında (git dışında) tutulur ve README'deki 489
  karelik taban sayıya dahil değildir. Haritada Mapillary ve OpenStreetMap
  atıfları korunur.

### Adım 2: Bulguları incele

- `renderFindings` bulguları `buildFindings` ile hazırlar: rampa dışındaki tüm
  tespitler alınır, yüksek etki önce olacak şekilde sıralanır.
- Her bulgunun durumu `findingState` ile hesaplanır:
  - iş emri varsa **İş emrinde**,
  - `false_positive` ise **Elendi**,
  - `approved` ise **Onaylı · iş emri bekliyor**,
  - aksi hâlde **İnceleme bekliyor**.
- Üstteki dört sayaç, "Sonraki adım" cümlesi ve sekmeler (**Kuyruk / Elendi /
  İş emrinde / Tümü**) `renderFindings` içinde güncellenir. **Kuyruk** sekmesi
  inceleme bekleyen ve onaylı bulguları gösterir.
- Karttaki **İncele** düğmesi `openFinding` ile 3. adımı açar.

### Adım 3: İncele ve karar ver

- `openFrame` kareyi bulur; `renderReview` görseli, kutu sayısını ve özeti
  yazar. `drawBoxes` görselin üzerine bir `<canvas>` koyup her tespitin kutusunu
  sınıfına göre renklendirir; seçili bulgunun kutusu kalın çizilir.
- Görüntüleyici araç çubuğu `state.imageZoom` değerini %25 adımlarla %100–%300
  arasında değiştirir (`changeImageZoom`, `resetImageZoom`, `applyImageZoom`);
  görselin kapsayıcısı `overflow: auto` olduğundan yakınlaştırılmış görsel
  kaydırılabilir. `#toggleBoxes` `state.boxesVisible` değerini çevirip kutuları
  gizler/gösterir; `redrawReviewBoxes` yalnızca tuvale olan şeyi yeniden çizer.
  Yeni kare açılınca yakınlaştırma %100'e döner.
- `renderFrameMeta` görselin altına bilgi kartlarını basar: **İlçe**, **Konum
  türü** (varsa), **Koordinat**, **Çekim tarihi** (`captured_at`), **Kaynak**
  (referans kümesi / Mapillary) ve **Durum**. Alanlar `/api/geo-images`
  yanıtındaki `district`, `sampling_category`, koordinat, `captured_at`,
  `source` ve `analysis_status` değerlerinden gelir. Görsel yüklenirken
  `#imageLoading` **Görsel yükleniyor…** yazar; hata olursa bildirim çıkar.
- Kare henüz analiz edilmemişse sağ panelde **Analiz et** düğmesi çıkar.
  `analyzeFrame` bu kare için `POST /api/infer?image=...&confidence=0.10`
  isteğini gönderir; istek sürerken düğme, kutu etiketi ve özet
  **Analiz ediliyor…** yazar. Yanıt gelince kayıt ve harita noktaları yenilenir;
  bulgu çıktıysa ilk bulgu seçilir ve kutular görselin üzerine çizilir.
- Aynı karede birden fazla sorun varsa paneldeki çipler (`#frameFindings`)
  seçili bulguyu değiştirir.
- **Onayla** → `submitReview({status:"approved"})` →
  `POST /api/review/{id}`. Onaylanan bulgu için sağda **İş emri oluştur** formu
  açılır (sorumlu birim, öncelik, hedef tarih). Form `createFindingOrder` ile
  `POST /api/detections/{id}/work-orders` adresine gider; iş emri oluşunca
  bulgu **İş emrinde** durumuna geçer.
- **Ele** → eleme nedeni seçilir (Yanlış sınıf / Kutu konumu hatalı / Arka plan /
  gölge / Diğer) → `submitReview({status:"false_positive", reason_code})`.
  Bulgu kuyruktan çıkar, **Elendi** sekmesine geçer; **Geri al** ile
  `status:"pending"` yapılarak kuyruğa döner.
- **Beklet** → onaylı bulguyu yeniden "İnceleme bekliyor" yapar.
- Her karardan sonra `loadRecords` ve `loadGeoPoints` çağrılır; böylece liste,
  sayaçlar ve harita renkleri aynı anda güncel kalır.
- Klavyede `←` / `→` bulgular arasında geçer.

### Adım 4: İş emirlerini takip et

- `loadWorkOrders` iş emirlerini `GET /api/work-orders` adresinden alır;
  `renderWorkOrders` sekmeleri (**Tümü / Atandı / Çalışma sürüyor /
  Tamamlandı**), sayaçları ve kartları çizer.
- Karttaki form `PATCH /api/work-orders/{id}` isteğiyle sorumlu birim, öncelik,
  durum, hedef tarih ve çözüm/saha notunu günceller. **Tamamlandı** seçilirken
  saha notu boşsa istek gönderilmez; kullanıcı uyarılır ve not alanına odaklanır.
- **Çözüm doğrulaması (öncesi/sonrası):** **Tamamlandı** durumundaki kartta
  `renderOrderVerification` bir doğrulama paneli çizer. Henüz doğrulama yoksa
  **Yeni fotoğrafla doğrula** düğmesi görünür; `captureVerificationPhoto`
  `POST /api/work-orders/{id}/verification` isteğini atar. Sunucu
  `select_verification_candidate` ile iş emri konumuna yakın Mapillary kareleri
  arasından yeni bir kare seçer: bulgunun kendi karesi, önceki doğrulama kareleri
  ve ilk turda ilk kareyle aynı çekim turuna ait (<10 m, ilk kareden en fazla 6
  saat sonra) komşular elenir; adaylar önce iş emri tamamlandıktan sonra
  çekilmiş olma, sonra en güncel çekim günü (`capture_day_rank`), sonra
  yakınlık, sonra yaya çekimi olma sırasına göre sıralanır
  (`verification_candidate_key`). 2025-01-01 sonrası uygun aday varsa eski
  adaylar seçilmez; yalnızca eski aday varsa o kullanılır.
  Kare veri kümesinde varsa dosyası yeniden kullanılır; yoksa
  `data/place_queries/images/` altına indirilir ve metadata'ya
  `Mapillary (çözüm doğrulaması)` kaynağıyla eklenir. `renderVerificationCompare`
  eski kareyi (bulgu karesi veya vatandaş fotoğrafı) ve doğrulama karesini yan
  yana, mesafe ve çekim tarihiyle gösterir; kare iş emrinin tamamlanma
  tarihinden önce çekilmişse `captured_after_work` yüzünden sarı uyarı çıkar
  ("kare çalışma sonrasını göstermez"); bu durumda **Sorun giderildi** düğmesi
  kapalıdır ve yalnızca **Sorun devam ediyor** seçilebilir. Kare 2026 tarihli değilse
  (`capture_year_ok: false`) ayrıca `.verification-note.warn` ile Mapillary’de
  bu noktanın 2026 tarihli karesi bulunmadığı yazılır. Çalışan not yazıp **Sorun giderildi**
  veya **Sorun devam ediyor** seçer; `submitVerificationVerdict`
  `PATCH /api/work-orders/{id}/verification` isteğini `{verdict, note}` ile
  gönderir. `resolved` yalnızca iş bitiminden sonra çekilmiş doğrulama karesi için
  kabul edilir (iş öncesi karede sunucu 409 döner) ve iş emrini **Tamamlandı** bırakır;
  `ongoing` (onaydan sonra) iş emrini yeniden **Çalışma sürüyor** durumuna alır ve
  `completed_at` alanını temizler. Karar `work_order_verifications` tablosuna ve
  `work_order_events` tablosuna "Çözüm doğrulaması: ..." olayı olarak yazılır;
  karar verilmiş doğrulama ikinci kez değerlendirilemez (409). Doğrulanmış
  iş emrinde **Yeniden fotoğrafla doğrula** düğmesi yeni bir kare ister.
  Çalışma sürüyor durumuna dönen kartta son doğrulama kararı tarihiyle yazar.
- Model bulgusu iş emirlerinde **Kareyi incele** düğmesi vardır; kare şu an
  seçili alanın dışında olsa bile `openFrame` kaydı bulup 3. adımda açar.
- **İş emrine git** düğmesi 3. adımdaki panelden 4. adımdaki ilgili karta atlar
  ve kartı kısa süre çerçeveler (`focusOrder`).
- **Vatandaş bildirimleri** bölümü açılır panelde durur. `loadCitizenReports`
  bildirimleri getirir; `updateCitizenReport` "İncelemeye al" / "Uygun değil" /
  "Yeniden incelemeye al" durumlarını `PATCH /api/citizen-reports/{id}` ile
  kaydeder. **İncelemede** durumundaki bildirim için açılan form
  `POST /api/citizen-reports/{id}/work-orders` ile iş emri oluşturur. Her kartta
  `formatTrackingCode` ile `XXXX-XXXX` biçiminde **Takip kodu** görünür.

### Vatandaş sayfası: yakın çevre uyarısı ve takip kodu

- `setReportLocation` konum her değiştiğinde `checkNearby` çağırır:
  `GET /api/citizen-reports/nearby?latitude=...&longitude=...` (giriş gerekmez).
  Sunucu 75 m içindeki reddedilmemiş bildirimleri en yakından uzağa sıralar, en
  fazla 3 tanesini tür/durum/mesafe ile döndürür ve 75 m içindeki veri kümesi
  karelerinin sayısını + en yakın mesafesini ekler; enlem/boylam veya bildirim
  açıklaması döndürmez. `renderNearbyWarning` "Bu noktanın yakınında zaten N
  bildirim var" listesini, kare satırını ve "mevcut bildirimin takibini
  yapabilirsiniz" notunu gösterir; yeni gönderimi engellemez. İstek numarası
  (`nearbyRequestId`) eski yanıtların yenisini ezmesini önler.
- Form gönderilince `POST /api/citizen-reports` yanıtındaki 8 karakterlik
  `tracking_code` mesajda `XXXX-XXXX` olarak yazılır, takip kutusuna doldurulur
  ve `lookupTracking` hemen çağrılır.
- `lookupTracking` koddan tire/boşluk atıp büyük harfe çevirir
  (`normalizeTrackingCode`), 8 karakter değilse uyarı verir, değilse
  `GET /api/citizen-reports/track/{code}` isteğini atar. `renderTrackingResult`
  kodu, büyük başlığı, üç adımlı çubuğu (**İncelemede**, **İş emri oluşturuldu**,
  **Tamamlandı**; tamamlanan adımlar yeşil, sıradaki mavi, sonrakiler gri),
  notu ve tür/tarih satırını çizer. Durum eşlemesi `publicStatusLabel` ve
  `trackingView` içindedir: `under_review` → İncelemede; `work_order_created` +
  iş emri `assigned` → İş emri oluşturuldu; iş emri `in_progress` → İş emri
  oluşturuldu + "Çalışma sürüyor"; iş emri `completed` → Tamamlandı;
  `rejected` → Uygun bulunmadı. Yanıt açıklama, fotoğraf veya koordinat
  içermez.
- **İş emirlerini CSV indir** bağlantısı `GET /api/work-orders/export.csv`
  adresine gider; seçili durum sekmesi, ilçe veya harita alanı adrese eklenir.
  İlçe süzgeci iş emrinin koordinatını `district_for_coordinates` ile ilçe
  poligonuna eşler.
- **Tarama özetini CSV indir** (`downloadAreaSummary`) `/api/review/summary`
  sayılarını (aynı `district`/`category`/`bbox` süzgeçleriyle) sınıf bazında CSV
  yapıp tarayıcıda indirir; Kapsam sütununda seçimin adı yazar.

## 5. Sabit kurallar (sunumda sorulabilecek noktalar)

- Güven eşiği her yerde **0.10**'dur; arayüzde değiştirilemez.
- Seçim hem arayüzde hem sunucuda aynı kuralla uygulanır: ilçe adı noktanın
  poligon içinde olmasıyla, konum türü `sampling_category` alanıyla, alan ise
  dikdörtgenin içinde olmasıyla belirlenir. Üçü birlikte seçilirse hepsi birden
  sağlanmalıdır (VE kuralı). Geçersiz ilçe adı 422 döner.
- `curb_ramp` olumlu bilgi sınıfıdır; kuyruğa girmez, iş emri oluşturmaz. Karede
  yalnızca rampa varsa panel "iş emri gerektiren bir sorun bulgusu yok" der.
- Model bulgusundan iş emri yalnızca **onaylanmış** bulgu için açılabilir. Aynı
  bulgu için ikinci iş emri açılamaz (API 409 döner).
- İş emri durumu **Atandı → Çalışma sürüyor → Tamamlandı** ilerler. Tamamlarken
  saha notu zorunludur. Değişiklikler `work_order_events` tablosuna yazılır.
- Erişilebilirlik etkisi: `missing_ramp` ve `obstacle` → Yüksek,
  `surface_problem` → Orta, `curb_ramp` → Bilgi.
- Fotoğraflar 180 gün sonra silinir; bildirim, konum ve iş emri kalır. Aynı IP
  saatte en fazla 3 bildirim gönderebilir.
- `viewer` rolü salt okunurdur: analiz düğmesi pasif, inceleme düğmeleri gizli,
  iş emri/bildirim formları kilitlidir.

## 6. Giriş ve roller

- `admin`: tüm işlemleri yapar, `/api/users` uçlarından kullanıcı yönetebilir.
- `reviewer`: alan analizi, inceleme, iş emri ve bildirim işlemlerini yapar.
- `viewer`: yalnızca okur ve CSV indirir.

Hesap oluşturma terminalden yapılır (parola en az 12 karakter):

```powershell
.\venv\Scripts\python.exe scripts\manage_users.py create yesil --role admin
```

Parolalar PBKDF2 ile hashlenir; oturum çerezi HTTP-only ve SameSite=Strict'tir.
Sadeleştirilmiş arayüzde kullanıcı yönetimi ekranı yoktur.

## 7. Veriler nerede saklanıyor?

- `results/detections.json`: Başlangıçtaki etiketli tespit kayıtları (16 karede
  57 kutu: 54 sorun bulgusu + 3 rampa bilgisi). 6 sahte `obstacle` kutusu
  temizlendi, etiketleri `data/ground_truth_150/quarantine_pseudo_labels/`
  klasöründedir.
- `results/inference_results.json`: Bölge analiziyle üretilen model sonuçları.
- `results/review_status.json`: Bulgular için onay / ele / beklet kararları ve notlar.
- `results/accessibility_users.sqlite3`: Kullanıcılar, oturumlar, vatandaş
  bildirimleri, iş emirleri ve iş emri olayları.
- `data/citizen_reports/photos/`: Vatandaş bildirimi fotoğrafları.
- `data/place_queries/images/` ve `data/place_queries/metadata.json`: **Konum
  ara** özelliğiyle canlı indirilen Mapillary kareleri (`place-<mapillary_id>.jpg`)
  ve sorgu noktası, seçilen aday, çekim tarihi, yön gibi bilgileri. Bu klasör
  `data/` altında olduğu için git'e girmez; README'deki 489 karelik taban
  sayıya dahil değildir. Çözüm doğrulaması sırasında veri kümesinde olmayan bir
  kare indirilirse o da bu klasöre `place-<mapillary_id>.jpg` olarak yazılır ve
  metadata kaydı `source: "Mapillary (çözüm doğrulaması)"` ile eklenir.

Model önerisi, inceleme kararı ve kaynak etiket ayrı tutulur; böylece model
sonucu kaynak verinin üzerine yazmaz.

## 8. Nasıl çalıştırılır ve test edilir?

```powershell
.\venv\Scripts\python.exe -m uvicorn backend.main:app --host 0.0.0.0 --port 8502
.\venv\Scripts\python.exe -m pytest tests
```

Testler; API yollarını (`/api/overview` dahil), sınıf kurallarını, model sonucunun ayrı saklanmasını,
bölge analizinin yalnızca seçimdeki analiz edilmemiş kareleri paketler hâlinde
işlemesini, ilçe/konum türü/alan süzgeçlerini, `/api/districts` yanıtını,
kullanıcı girişini, harita sınırlarını, vatandaş bildirimi ve model bulgusundan
iş emri akışını, öncelik/hedef tarih ve tamamlama notu kurallarını, iş emri CSV
dışa aktarımını (ilçe süzgeci dahil), Mapillary kimliği tekilleştirmesini, toplu
çıkarım çağrısını, konum aramayı (Düzce sınırı, önbellek, kısa/boş sorgu) ve
canlı konum fotoğrafını (Düzce dışı reddi, eksik anahtar, yakın aday seçimi,
geniş yarıçapa düşme ve uzak kare uyarısı, aynı sorgu noktası / 40 m yakınlık
tekilleştirmesi, hatalı görsel yanıtı), görüntü toplama sınıflandırmasını, eski
veritabanının otomatik taşınmasını (takip kodu ekleme dahil), vatandaş takip
kodunu ve genel yakın çevre kontrolünü, yakın çevre uyarısının reddedilen
bildirimleri saymamasını, vatandaş fotoğrafının doğrulamada "önce" karesi
olmasını ve model bulgusu iş emrinde iş sonrası kare tercihini, aynı çekim turu
komşularının elenmesini, iş öncesi karede "sorun giderildi" kararının reddedilmesini,
"sorun devam ediyor" kararının iş emrini yeniden açmasını
kontrol eder.

## 9. Sunumda kullanabileceğin kısa anlatım

> "Uygulamam Düzce sokak görsellerini harita üzerinde incelemeyi sağlıyor.
> Arayüz HTML, CSS ve JavaScript; sunucu FastAPI ve Python. Haritada 489
> güncel Mapillary karesi (tümü 18 Temmuz 2025 tarihli; Düzce Merkez, Çilimli,
> Akçakoca ve Gümüşova) var; kareler özellikle
> engelli vatandaşların kullandığı sağlık tesisi, toplu taşıma durağı, kamu
> hizmeti, park, sosyal tesis, okul, ibadet yeri, pazar ve yaya geçidi
> yakınlarından toplandı. Girişten
> sonra üstteki durum özeti bekleyen işleri ve önerilen sonraki adımı gösteriyor.
> Belediye çalışanı üstten **ilçe** ve **konum türü** seçebiliyor, isterse haritada bir
> alan çiziyor; ya da **Konum ara** kutusuna bir yer adı yazıp yeni bir noktayı
> sorgulayabiliyor. Sistem o noktaya uçup Mapillary'den en yakın sokak
> fotoğrafını anında indiriyor, arşive ekliyor ve veri kümesine katıyor;
> fotoğraf çok uzaktaysa bunu açıkça söylüyor, aynı kare zaten varsa ikinci kez
> eklemiyor. **Seçili ilçeyi / bölgeyi / konum türünü analiz et** düğmesine
> basınca sunucu yalnızca o seçimdeki henüz analiz edilmemiş kareleri YOLO
> modeline gönderiyor. Modelin bulguları kaynak etiketlerden ayrı kaydediliyor
> ve otomatik doğru sayılmıyor. Çalışan her bulguyu görselin üzerindeki kutularla
> birlikte inceliyor; doğruysa onaylayıp aynı sayfada iş emri oluşturuyor,
> hatalıysa nedenini seçip eliyor. İş emrinin durumu Atandı, Çalışma sürüyor ve
> Tamamlandı olarak aynı sayfadan güncelleniyor. İş emri tamamlanınca **Yeni
> fotoğrafla doğrula** düğmesi aynı noktanın güncel Mapillary fotoğrafını eski
> kareyle yan yana getiriyor; çalışan 'sorun giderildi' derse iş kapanıyor,
> 'sorun devam ediyor' derse iş emri yeniden açılıyor; yeni fotoğraf işten önce
> çekilmişse sistem bunu dürüstçe uyarı olarak yazıyor ve 'Sorun giderildi'
> seçeneğini kapatıp yalnızca 'Sorun devam ediyor'a izin veriyor. Vatandaş sayfasında da
> konum seçilince yakın çevrede aynı sorun zaten bildirilmişse uyarı çıkıyor;
> bildirim gönderen kısa bir takip kodu alıyor ve bu kodla İncelemede, İş emri
> oluşturuldu veya Tamamlandı aşamasını görebiliyor. Modelin başarımı sınırlı olduğu
> için sistem karar desteği olarak tasarlandı; saha doğrulaması gerekiyor."

Kullandığın kodun hangi kısımlarında yardım aldığını sunumda dürüstçe belirt.
Önemli olan bu akışı kendi sözlerinle açıklayabilmen ve sorulara yanıt
verebilmen.

## 10. Olası sorulara kısa yanıtlar

- **Seçim nasıl çalışıyor?** Üç süzgeç var: ilçe, konum türü ve haritada çizilen
  alan. İlçe, noktanın ilçe poligonunun içinde olmasıyla; konum türü karenin
  toplandığı yer sınıfıyla (`sampling_category`); alan ise dikdörtgenin içinde
  olmasıyla belirlenir. Birden fazla süzgeç seçilirse hepsi birden sağlanmalıdır.
- **Alan neden dikdörtgen?** Seçimi basit tutmak için. Dikdörtgenin koordinatları
  `bbox` olarak API'ye gider; gerçek yaya rotası üretilmez. İlçe sınırları ise
  poligondur, kutu yaklaşımı kullanılmaz.
- **Neden her kare otomatik analiz edilmiyor?** 489 karenin tamamını analiz
  etmek yavaş ve gereksiz olur; kullanıcı önce ilçe, konum türü veya alan seçer,
  sunucu yalnızca o seçimdeki analiz edilmemiş kareleri işler. Haritadan tek bir
  analiz edilmemiş kare açıldığında 3. adımdaki **Analiz et** düğmesi yalnızca o
  kareyi işler. Analiz edilmiş bir kare ikinci kez analiz edilmez. Paketteki
  teslim verisinde 489 karenin tamamı bir kez analiz edilmiş olarak gelir
  (yaklaşık 68 saniye); sıfırlama sonrası yeniden çalıştırılabilir.
- **Neden bazı ilçelerde hiç kare yok?** Kareler Mapillary sokak görüntüsü
  servisinden çekilir; Cumayeri, Gölyaka, Kaynaşlı ve Yığılca için 1 Ocak 2025
  sonrasında çekilmiş yeterli uygun kare bulunamadı (Mapillary'de bu ilçeler
  için 2026 tarihli kare de yoktur). Liste bu ilçeleri 0 kare ile gösterir.
- **Bir bulguya neden iki kez iş emri açılamıyor?** Veritabanında bulgu başına tek
  iş emri kuralı vardır; API ikinci denemede 409 döner, arayüz de bulguyu
  "İş emrinde" olarak gösterip formu kapatır.
- **Neden güven eşiği sabit?** Kullanıcının yanlışlıkla eşiği düşürüp hatalı
  önerileri artırmasını engellemek ve senaryoyu basitleştirmek için. Eşik 0,10
  değeri kayıtlı değerlendirme ölçümleriyle birlikte sabitlendi.
- **Model nasıl geliştirildi, başarımı ne?** Önce açık kaynak kaldırım verisi
  (290 görsel) ile eski Düzce kopyaları kullanılarak temel model eğitildi
  (birleşik kümede 30 epoch, en iyi epoch 29; doğrulama mAP@0.5 0,744 ama bu
  skor ağırlıklı olarak açık kaynak görsellerden gelir, Düzce başarımı değildir).
  Eski Düzce pozitiflerinin 6'sı tüm kareyi kaplayan sahte etiketlerdi; bunlar
  eğitimden çıkarıldı (`quarantine_pseudo_labels/`). Temiz kalan 16 etiketli
  Düzce karesi (57 kutu) ve 46 boş negatif `scripts/train_duzce_cv.py` ile 4 kata
  bölündü; her katta temel modelin omurgası dondurulup diğer 3 kattaki 12 pozitif
  (4 tekrar) + 46 negatifle 25 epoch ince ayar yapıldı. Her kare hiç görmediği kat
  modeliyle puanlandı (kat dışı). Sonuç: mAP@0.5 0,135, mAP@0.5:0.95 0,054,
  precision %19, recall %32; 0,10 eşiğinde 16 karede 16 kutu, 6 doğru kutu
  (precision %37,5, recall %10,5). Sınıf başına mAP@0.5: `surface_problem` 0,319,
  `missing_ramp` 0,147, `obstacle` 0,076, `curb_ramp` 0. Eski model aynı ölçüm
  hattında mAP@0.5 0,0001 veriyordu ve 16 karede yalnızca 2 yanlış kutu
  üretiyordu. Paketteki 489 güncel karenin taramasında model 43 karede 47 sorun
  bulgusu üretti (28 `surface_problem`, 19 `obstacle`; `curb_ramp` ve
  `missing_ramp` yok); en düşük güven 0,10, medyan 0,14, en yüksek 0,60; hiçbir
  bulgu otomatik onaylanmadı. Son model 16 karenin tamamıyla eğitildiği için dürüst sayı kat dışı
  sonuçlardır; ayrı, dokunulmamış test kümesi yoktur. Asıl darboğaz etiketli
  Düzce verisinin azlığı ve kaba etiketlerdir; bu yüzden sistem karar desteği
  olarak tasarlandı.
- **Vatandaş bildirimi neden ayrı sayfa?** Form herkese açık olmalı, panel ise
  belediye çalışanı girişi ister. İkisi aynı sunucuyu ve aynı veritabanını
  kullanır; bildirimler panelin 4. adımında işlenir.
- **Konum arama nasıl çalışıyor?** Kullanıcı yer adını yazar; sunucu adresi
  OpenStreetMap Nominatim'de yalnızca Düzce içinde arar (sonuçlar 10 dakika
  önbellekte tutulur, istekler 1,1 saniye aralıkla gönderilir). Sonuç seçilince
  harita oraya uçar ve Mapillary Graph API'den en yakın sokak fotoğrafı istenir:
  önce 150 m, yoksa 600 m, 1,5 km, son olarak 2,5 km yarıçapı taranır. Her
  yarıçapta 2025-01-01 sonrası çekilmiş kareler tercih edilir; 2026 tarihli kare
  Mapillary'de yoksa panel bunu sarı notla açıkça söyler. Seçilen
  kare aranan noktaya 500 m'den uzaksa panel bunu mesafesiyle ve bir notla
  söyler; kare `data/place_queries/` altına kaydedilip "analiz bekliyor" olarak
  veri kümesine katılır. Aynı kare (aynı Mapillary kimliği veya 40 m içinde bir
  kare) ya da aynı sorgu noktası (60 m içinde) zaten varsa kopya eklenmez.
  Mapillary anahtarı yoksa veya kare bulunamazsa panel hata ve **Tekrar dene**
  gösterir; yalnızca görüntüleme yetkisi olan kullanıcı canlı fotoğraf
  çekemez.
- **Çözüm doğrulaması gerçekten çalışmayı kanıtlıyor mu?** Hayır, dürüst sınırı
  panel de yazar. Doğrulama karesi Mapillary'deki en güncel uygun sokak
  fotoğrafıdır; iş emri tamamlandıktan sonra çekilmiş bir kare varsa o tercih
  edilir ve "iş sonrası" olarak işaretlenir. 2025-01-01 sonrası adaylar daha
  eski adaylara tercih edilir; kare 2026 tarihli değilse panel sarı notla
  Mapillary'de o noktanın 2026 karesi bulunmadığını söyler. Mapillary'de daha yeni kare yoksa
  eski bir kare getirilir ve panel "bu kare iş emrinin tamamlandığı tarihten
  önce çekilmiş, çalışma sonrasını göstermez" uyarısını sarı kutuda gösterir.
  Bu durumda sistem "Sorun giderildi" kararını kabul etmez (409); yalnızca
  "Sorun devam ediyor" kaydedilebilir. Yani sistem çalışanın kanıtına
  yardımcı olur, otomatik "tamamlandı" onayı vermez ve iş öncesi kareyle
  çözüldü beyanına izin vermez.
- **Takip kodu neden güvenli?** Kod 8 karakterdir (32 karakterlik alfabe, I/O/0/1
  yok) ve 1 milyardan fazla olasılık vardır; yanıt yalnızca durum, tür ve
  tarihleri döndürür. Açıklama, fotoğraf, koordinat ve iletişim bilgisi
  döndürülmez. Yine de kod tahmin edilebilirliğine karşı üretimde istek sınırı
  (rate limit) eklenmelidir.
- **Yakın çevre uyarısı bildirimi engelliyor mu?** Hayır, yalnızca bilgilendirir:
  75 m içindeki reddedilmemiş bildirimler en fazla 3 tanesi tür/durum/mesafeyle
  listelenir, yakındaki kare sayısı yazılır ve kullanıcı yine de gönderebilir.
  Amaç mükerrer bildirimi azaltmaktır; bildirimin reddedilmiş olması uyarıda
  gösterilmez.
