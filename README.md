# Düzce Erişilebilirlik POC

Düzce sokak görsellerinden kaldırımla ilgili dört sınıfı tespit eden YOLO tabanlı bir kanıt çalışması:

- `curb_ramp`
- `missing_ramp`
- `obstacle`
- `surface_problem`

## Veri durumu

- `data/ground_truth_150`: yalnızca Düzce'ye ait 68 başlangıç kaydı. Bunlardan 22
  görsel etiketli toplam 63 kutu içerir (`obstacle` 33, `missing_ramp` 16,
  `surface_problem` 11, `curb_ramp` 3); 46 görsel bilinçli boş negatif örnektir.
  68 kaydın 60'ının GPS koordinatı vardır. Eski 79 Sakarya kaydı (görseller,
  etiketler, metadata ve tespitler) `data/legacy_sakarya/` altında arşivlendi;
  uygulama bu kayıtları yüklemez ve göstermez.
- `data/external_finetune_yolo`: 290 açık kaynak görsel (247 eğitim, 43 doğrulama;
  Roboflow Universe, CC BY 4.0) ile ince ayar yapılmıştır.
- `data/expanded_coverage`: engelli erişimi açısından öncelikli sağlık/rehabilitasyon,
  sosyal tesis/engelli derneği, park, kamu hizmeti, toplu taşıma ve erişilebilir
  tuvalet/otopark noktalarına 150 m yakınındaki **687 Mapillary karesi**. Sağlık
  tesisi yakını 283, park yakını 130, kamu hizmeti yakını 123, toplu taşıma durağı
  yakını 123, sosyal tesis/dernek yakını 28 kare; Düzce Merkez 200, Akçakoca 72,
  Cumayeri 147, Çilimli 22, Gümüşova 123, Kaynaşlı 123 (Gölyaka ve Yığılca'da
  Mapillary kapsamı yok). Bu kareler henüz etiketlenmedi; panelde gri "analiz
  edilmedi" görünür.
- Önceki rastgele yol örneklemesinden kalan 343 kayıt
  `data/expanded_coverage/legacy_random_metadata.json` arşivine taşındı; görsel
  dosyaları silinmedi, arayüzde gösterilmez.
- Uygulama API'si, haritası ve yeni görüntü toplama aracı yalnızca Düzce kapsamındadır.
- `results/label_validation.json` yalnızca Düzce etiketlerinin doğrulama çıktısını içerir.

## Komutlar

```powershell
venv\Scripts\python.exe scripts\validate_labels.py
venv\Scripts\python.exe scripts\train_finetune.py --prepare-only
venv\Scripts\python.exe scripts\train_finetune.py --epochs 50 --batch 16
venv\Scripts\python.exe scripts\generate_map.py
venv\Scripts\python.exe -m pytest tests
```

`results/map.html` dosyasını tarayıcıda açarak örnek noktaları görüntüleyebilirsiniz.

### Düzce ilçelerinde ek görüntü toplama

Mapillary erişim belirtecini proje kökündeki `.env` dosyasına
`MAPILLARY_ACCESS_TOKEN` adıyla ekleyin ve şu komutu çalıştırın:

```powershell
venv\Scripts\python.exe scripts\fetch_expanded_coverage.py --per-district 200
```

Komut Nominatim'den Düzce'nin sekiz ilçe sınırını, OpenStreetMap'ten toplu taşıma
duraklarını, sağlık tesislerini (hastane, klinik, doktor, dişçi, eczane,
rehabilitasyon), sosyal tesisleri ve engelli dernekleri/özel eğitim okullarını,
erişilebilir tuvalet ve engelli otoparklarını, kamu hizmeti binalarını (belediye,
toplum merkezi, kütüphane, postane, üniversite, kamu ofisi) ve parkları alır;
ayrıca en az üç uygun vatandaş bildiriminin bulunduğu yaklaşık 500 metrelik
hücreleri önceliklendirir. Bu hücreler yalnızca yerelde hesaplanır; tekil
bildirim koordinatları dış servislere gönderilmez. Her öncelik noktasının 150 m
yakınındaki küçük Mapillary alanlarından ilçe başına hedefe kadar örnekler.
Mapillary'nin `on_foot` alanı Düzce'de neredeyse tamamen `false` olduğundan yaya
çekimi varsa öne alınır, yoksa araç çekimi de kabul edilir. Yeniden çalıştırma daha
önce aynı öncelik kategorilerinde alınmış örnekleri korur. Görseller ve önbellek
`data/expanded_coverage/` altında tutulur; bu veriler etiketli eğitim kümesine veya
mevcut `detections.json` dosyasına eklenmez. Yeni kareler panelde gri görünür ve
yalnızca yetkili kullanıcı kareyi açıp model çıkarımını başlattığında analiz edilmiş
sayılır. Model bulguları saha doğrulaması gerektirir. Görsel kaynağı Mapillary
katkıcılarıdır. Eski rastgele örneklem kayıtları
`legacy_random_metadata.json` arşivindedir; arayüzde gösterilmez.
Nominatim/Overpass istekleri Mapillary erişim belirteci olmadan ayrı bir oturumla
gönderilir.

## Ana uygulama: FastAPI + HTML/JavaScript inceleme paneli

```powershell
venv\Scripts\python.exe -m pip install -r requirements.txt
venv\Scripts\python.exe -m uvicorn backend.main:app --host 0.0.0.0 --port 8502
```

Arayüz: `http://localhost:8502`

CSV dışa aktarımı tek satır/tespit üretir; seçili sınıf, güven eşiği ve inceleme
durumu filtreleri uygulanır. Kolonlar `record_id`, `city`, `image_name`,
`class_id`, `class_name`, `confidence`, normalize `bbox_xywh`, `review_status`,
`model_version` ve `field_note` alanlarını içerir.

Erişilebilirlik etkisi sınıfa göre `missing_ramp`/`obstacle` için `high`,
`surface_problem` için `medium`, `curb_ramp` için `info` olarak gösterilir.
İyileştirme raporu ve varsayılan CSV/JSON dışa aktarımı yalnızca `approved`
bulguları içerir. Güven eşiği rapora alınan bulguları belirler; düşük güven,
bulgunun fiziksel etki sınıfını düşürmez.

Panelde seçili kare için yalnızca ince ayarlı YOLO modeli (`best.pt`) çalıştırılır.
Bu sonuçlar `results/inference_results.json` içinde ayrı tutulur; kaynak
`detections.json` ve etiketler değiştirilmez. Aynı karedeki çıkarım kaldırılarak
önceki kayıtlı sonuçlara dönülebilir. Kaydedilmiş bulgusu olmayan ve çıkarım
yapılmamış kareler haritada **analiz edilmedi** olarak gösterilir. Çıkarım
sonucunun boş olması o konumda erişilebilirlik sorunu olmadığını kanıtlamaz.

Haritadan alan seçildiğinde **Seçili bölgeyi analiz et** düğmesi görünür. Düğme,
seçilen dikdörtgenin içindeki **analiz edilmemiş** GPS karelerini 25'lik paketler
hâlinde `/api/infer/region` adresine gönderir; ilerleme üst bildirim alanında canlı
gösterilir. Daha önce analiz edilmiş kareler tekrar işlenmez ve kaynak etiketler
değiştirilmez. Toplu analiz bittikten sonra bulgular tek tek incelenir; analizi
çalıştırmak bulguyu otomatik onaylamaz.

İnceleme düğmeleri, kullanıcı bir tespit kartını seçene ve rolü admin/reviewer
oluncaya kadar pasiftir. Modelin kayıtlı değerlendirme recall değerleri düşük
olduğundan saha doğrulaması ve vatandaş bildirimi yolu önemlidir.

İnceleme kısayolları `←` / `→` ile kare değiştirmedir; alan çizimi sırasında
`Escape` seçimi iptal eder. Bulgu durumları ekrandaki düğmelerden seçilir.
Hatalı tespit için yanlış sınıf, kutu konumu, arka plan/gölge veya diğer
nedenlerinden biri seçilmelidir. Doğrulama özeti güven eşiğine göre
sınıf başına onay, hatalı tespit ve bekleyen kayıtları; neden özetini de gösterir.
Kayıtlı model değerlendirme ölçümleri `results/fine_tune_metrics.json`
dosyasındadır ve güven eşiği değiştirilince yeniden hesaplanmaz.

### Belediye kullanım senaryosu: haritadan alan seçme, analiz ve iş emri

1. Girişten sonra ilk olarak harita açılır; görünüm Düzce ilinin tamamını kapsar.
   Noktaların renkleri onaylı sorunları, inceleme bekleyen bulguları ve açık
   sorunu olmayan kareleri ayırır. Veri kümesi yalnızca Düzce kayıtlarından oluşur.
2. **Haritadan alan seç** düğmesini açıp haritada dikdörtgen bir alan çizer.
   Uygulama yalnızca bu alanın GPS koordinatı bulunan karelerini ve tespitlerini
   gösterir; üst özet, doğrulama özeti, onaylı iyileştirme raporu ve CSV/JSON
   indirmeleri de aynı alanla filtrelenir. Haritanın altında güven eşiğine göre
   sınıf başına toplam, onaylı, bekleyen ve hatalı bulguların dökümü görünür.
   Haritadaki mevcut noktalar seçim için şart değildir; nokta olmayan alan da
   seçilir ve uygulama o alan için henüz kayıtlı veri olmadığını söyler.
3. Alan seçildikten sonra **Seçili bölgeyi analiz et** düğmesine basılır. Düğme,
   alandaki analiz edilmemiş kare sayısını gösterir ve yalnızca admin/reviewer
   rolüne açıktır. Analiz paketler hâlinde ilerler; bittiğinde ilk sorun bulgusu
   açılıp otomatik seçilir, harita noktaları, özetler ve raporlar güncellenir.
   Haritanın altında yüksek etki önce olacak şekilde sıralanan **Bulgu kuyruğu**
   ve canlı durum özeti görünür: inceleme bekleyen, onaylı, iş emrinde ve elenen
   bulgu sayıları ile sıradaki adım yazılır. Her kartta **Onayla**, **Ele** ve
   **İncele** düğmeleri vardır; **Ele** tıklanınca hata nedeni seçilir ve bulgu
   kuyruktan çıkarılıp **Elendi** sekmesine taşınır. Onaylanan bulgu **İş emrine
   gönder** düğmesiyle sağ paneldeki iş emri formunda açılır; iş emri oluşturulan
   bulgu **İş emrinde** sekmesine geçer. Sekmelerde **Kuyruk / Elendi / İş emrinde
   / Tümü** filtreleri ve elenen bulgular için **Geri al** vardır. Seçili alanın
   sınıf dağılımı **Tarama özetini CSV indir** ile dışa aktarılabilir.
   Sağ paneldeki **İş emri** bölümünde sorumlu birim, öncelik (Normal/Acil) ve
   hedef tarih seçilip **İş emri oluştur** düğmesine doğrudan basılabilir; iş emri
   oluşturulunca bulgu otomatik onaylanır.
4. Bir harita noktasına tıklayarak veya önceki/sonraki düğmeleriyle sokak karesini
   ve model tespitlerini inceler. Yetkili incelemeci bulguyu onaylayabilir, hatalı
   olarak işaretleyebilir veya bekletebilir. Hatalı tespitler sorun sayımına ve
   onaylı rapora dahil edilmez; henüz onaylanmayan model bulguları ekranda inceleme
   bekliyor olarak belirtilir.
5. Seçili bir sorun bulgusu (rampa dışındaki sınıflar) için sağ paneldeki **İş emri**
   bölümünde sorumlu birim seçilip **İş emri oluştur** düğmesine basılır; böylece
   sayfadan ayrılmadan iş emri açılır ve bulgu onaylanır. Önce **Onayla** ile
   onaylanan bulgular ana sayfadaki **İş emri bekleyen onaylı bulgular** listesinde
   de görünür. İş emri, bulgunun karesi, sınıfı ve
   koordinatıyla birlikte iş emri listesine eklenir; aynı bulgu için ikinci iş
   emri oluşturulamaz. `curb_ramp` bilgi sınıfı olduğu için iş emri oluşturmaz.
6. **Alan seçimini temizle** tüm veri kümesine geri döner.

Örnek sunum akışı: giriş yap → haritada alan seç → **Seçili bölgeyi analiz et** →
çıkan bulguları incele ve onayla → onaylanan bulgu için iş emri oluştur → onaylı
bulguların CSV raporunu indir. Harita alanı dikdörtgendir; gerçek yaya rotası
üretmez. GPS verisi olmayan kareler alan filtresine dahil edilmez. Veri,
doğrulanmış belediye envanteri değil prototip veri kümesidir.

### Vatandaş bildirimleri ve belediye iş emirleri

- Oturum açma sayfasındaki **Vatandaş olarak sorun bildir** bağlantısı herkese
  açık formu açar. Vatandaş haritada nokta seçebilir veya konum izniyle mevcut
  konumunu alabilir; sorun türü, açıklama ve JPEG/PNG/WebP fotoğraf gönderir.
- Fotoğraf 5 MB ile sınırlıdır, sunucuda JPEG'e dönüştürülür ve kamera metadata'sı
  yeniden kaydedilmez. Konum ve fotoğraf belediye kullanıcılarına özeldir;
  anonim form iletişim bilgisi toplamaz.
- Belediye panelinde yeni bildirimler görünür; incelemeci önce **İncelemeye al**
  veya **Uygun değil** durumunu seçer. İncelemedeki bildirim sorumlu birim
  (Fen İşleri, Ulaşım veya Park ve Bahçeler) ve başlıkla iş emrine çevrilebilir.
- İş emri oluşturma formu yalnızca **İncelemede** durumundaki bildirim kartında
  görünür. İş emri açıldıktan sonra **Atandı → Çalışma sürüyor → Tamamlandı**
  akışı, sorumlu birim ve saha notu aynı iş emri kartından güncellenir.
- İş emri **Atandı**, **Çalışma sürüyor** veya **Tamamlandı** durumuna alınabilir;
  birim, öncelik, hedef tarih ve çözüm/saha notu güncellenir, değişiklik olayları
  SQLite'ta kaydedilir. **Tamamlandı** seçilirken çözüm/saha notu zorunludur.
  Vatandaş bildirim noktaları belediye haritasında mavi gösterilir.
- İş emirleri panosunda durum sekmeleri (**Tümü / Açık / Devam ediyor /
  Tamamlandı**) ve kaynak filtresi (**Model bulgusu / Vatandaş bildirimi**)
  kullanılabilir; kartlarda iş emri numarası, öncelik, hedef tarih, sorumlu birim
  ve durum görünür. Seçili filtre ve harita alanına göre
  **İş emirlerini CSV indir** (`/api/work-orders/export.csv`) çıktısı alınabilir.
- Model bulgusundan açılan iş emirleri de aynı listede görünür: kaynak türü
  `finding`, ilgili tespit, görsel ve sınıf bilgisi, koordinat ve **Kareyi incele**
  bağlantısı taşır. Başlık sınıfa göre otomatik belirlenir (ör. `obstacle` için
  "Kaldırım geçiş engeli saha incelemesi"); birim, durum, öncelik, hedef tarih ve
  saha notu vatandaş bildirimi iş emirleriyle aynı karttan güncellenir. Eski
  veritabanları sunucu açılışında otomatik yeni şemaya taşınır.
- Onaylanan sorun bulguları ana sayfadaki **İş emri bekleyen onaylı bulgular**
  listesinde toplanır; haritada alan seçiliyse liste yalnızca o alandaki bulguları
  gösterir. Kuyruktan **Kareyi incele** ile kare açılabilir veya sorumlu birim
  seçilip aynı sayfada iş emri oluşturulabilir. İş emri açılan bulgu kuyruktan
  çıkar; rampa bulguları kuyruğa girmez. `viewer` rolü kuyruğu görebilir ancak iş
  emri oluşturamaz.
- Fotoğraflar 180 gün sonra otomatik silinir; bildirim, konum ve varsa iş emri
  kalır. Temizlik sunucu başlarken ve bildirimler okunup eklenirken çalışır.
  `CITIZEN_PHOTO_RETENTION_DAYS` ile fotoğraf süresi değiştirilebilir.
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
katman olarak gösterilmesi; vatandaşın anonim bildirim numarasıyla durumunu takip
etmesi; belediye için çözüm süresi ve birim performansı raporları; ekran okuyucu,
klavye ve yüksek kontrast desteği. Rota özelliği güvenilir kaldırım grafı ve saha
doğrulaması olmadan erişilebilir rota garantisi olarak sunulmamalı.

Kodun anlatımında başlangıç noktaları:

- `backend/main.py`: FastAPI uçları, GPS alan filtresi, tespit/inceleme kuralları
  ve CSV/JSON raporu.
- `frontend/index.html`, `frontend/app.js`, `frontend/styles.css`: harita, alan
  seçimi, inceleme paneli ve kullanıcı etkileşimi.
- `tests/test_backend.py`: alan seçiminin GPS'e göre kayıtları daralttığını ve
  geçersiz koordinat sınırlarının reddedildiğini doğrulayan testler.

### Yerel roller

Harita altlığı OpenStreetMap tarafından sağlanır. Kullanıcı isterse tarayıcı
konum izniyle yalnızca kendi konumunu haritada gösterebilir.

Panel kullanıcıları SQLite içinde `admin`, `reviewer` veya `viewer` rolüyle
tutulur. İlk yönetici hesabını yerel terminalde parola istemiyle oluşturun:

```powershell
.\venv\Scripts\python.exe scripts\manage_users.py create yesil --role admin
```

Yöneticiler panelden kullanıcı oluşturabilir, rol atayabilir ve hesapları
devre dışı bırakabilir. Reviewer bulguları inceleyip çıkarım çalıştırabilir;
viewer yalnızca okuma ve dışa aktarma yapabilir. Parolalar PBKDF2 ile hashlenir,
oturum çerezleri HTTP-only ve SameSite=Strict olarak saklanır. TLS arkasındaki
kurulumlarda `AUTH_COOKIE_SECURE=1` ayarlayın.
