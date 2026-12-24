# Düzce Erişilebilirlik POC

Düzce sokak görsellerinden kaldırımla ilgili dört sınıfı tespit eden YOLO tabanlı bir kanıt çalışması:

- `curb_ramp`
- `missing_ramp`
- `obstacle`
- `surface_problem`

## Veri durumu

- Mapillary sorgusunda 150 meta veri girdisi oluşur; mevcut bounding box içinde benzersiz olarak 65 görsel indirildi.
- Temel held-out kümede 16 görsel etiketli; yeni indirilen 49 görsel henüz insan/etiket doğrulaması bekliyor.
- `data/external_raw` içinde 290 görsel ve 509 nesne kutusu vardır.
- `data/excluded_highway_images` içindeki 53 görsel bilinçli olarak boş negatif örneklerdir.
- Uygulama API'si, haritası ve yeni görüntü toplama aracı yalnızca Düzce kapsamındadır.
  Eski Sakarya kayıtları dosyalardan silinmez; Düzce arayüzünde gösterilmez.

## Komutlar

```powershell
venv\Scripts\python.exe scripts\validate_labels.py
venv\Scripts\python.exe scripts\train_finetune.py --prepare-only
venv\Scripts\python.exe scripts\train_finetune.py --epochs 50 --batch 16
venv\Scripts\python.exe scripts\evaluate_baseline.py
venv\Scripts\python.exe scripts\generate_map.py
venv\Scripts\python.exe -m pytest tests
```

`results/map.html` dosyasını tarayıcıda açarak örnek noktaları görüntüleyebilirsiniz.

## Belediye inceleme arayüzü

```powershell
venv\Scripts\python.exe scripts\export_detections.py
venv\Scripts\python.exe -m streamlit run app\app.py
```

### Düzce ilçelerinde ek görüntü toplama

Mapillary erişim belirtecini proje kökündeki `.env` dosyasına
`MAPILLARY_ACCESS_TOKEN` adıyla ekleyin ve şu komutu çalıştırın:

```powershell
venv\Scripts\python.exe scripts\fetch_expanded_coverage.py --per-district 20
```

Komut Nominatim'den Düzce'nin sekiz ilçe sınırını alır, Mapillary'nin küçük alan
sorgusu limitine uymak için ilçeleri hücrelere böler ve ilçe başına en fazla 20 örnek
indirir. Hedef, önceki indirmeleri de içerir; yeniden çalıştırma mevcut veriyi
korur. Görseller ve önbellek `data/expanded_coverage/` altında tutulur; bu
veriler etiketli eğitim kümesine veya mevcut `detections.json` dosyasına
eklenmez. Yeni kareler panelde gri görünür ve yalnızca yetkili kullanıcı kareyi
açıp model çıkarımını başlattığında analiz edilmiş sayılır. Model bulguları
saha doğrulaması gerektirir. Görsel kaynağı Mapillary katkıcılarıdır.

## Ayrıştırılmış API + HTML/JS inceleme paneli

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

Panelde seçili kare için baseline veya ince ayarlı model çıkarımı başlatılabilir.
Bu sonuçlar `results/inference_results.json` içinde ayrı tutulur; kaynak
`detections.json` ve etiketler değiştirilmez. Aynı karedeki çıkarım kaldırılarak
önceki kayıtlı sonuçlara dönülebilir. Kaydedilmiş bulgusu olmayan ve çıkarım
yapılmamış kareler haritada **analiz edilmedi** olarak gösterilir. Çıkarım
sonucunun boş olması o konumda erişilebilirlik sorunu olmadığını kanıtlamaz.
İnceleme düğmeleri, kullanıcı bir tespit kartını seçene ve rolü admin/reviewer
oluncaya kadar pasiftir. Modelin kayıtlı değerlendirme recall değerleri düşük
olduğundan saha doğrulaması ve vatandaş bildirimi yolu önemlidir.

İnceleme kısayolları: `←` / `→` kare değiştirme, `A` onaylama, `F` hatalı tespit,
`P` beklemeye alma. Hatalı tespit için yanlış sınıf, kutu konumu, arka plan/gölge
veya diğer nedenlerinden biri seçilmelidir. Doğrulama özeti güven eşiğine göre
sınıf başına onay, hatalı tespit ve bekleyen kayıtları; neden özetini de gösterir.
Model karşılaştırması `results/baseline_metrics.json` ve
`results/fine_tune_metrics.json` içindeki kayıtlı değerlendirme metriklerini
gösterir; bu değerler güven eşiği değiştirilince yeniden hesaplanmaz.

### Belediye kullanım senaryosu: haritadan alan seçme

1. Girişten sonra ilk olarak harita açılır; görünüm Düzce ilinin tamamını kapsar.
   Noktaların renkleri onaylı sorunları, inceleme bekleyen bulguları ve açık
   sorunu olmayan kareleri ayırır. Sakarya verileri bu uygulamada gösterilmez.
2. **Haritadan alan seç** düğmesini açıp haritada dikdörtgen bir alan çizer.
   Uygulama yalnızca bu alanın GPS koordinatı bulunan karelerini ve tespitlerini
   gösterir; üst özet, doğrulama özeti, onaylı iyileştirme raporu ve CSV/JSON
   indirmeleri de aynı alanla filtrelenir. Haritanın altında güven eşiğine göre
   sınıf başına toplam, onaylı, bekleyen ve hatalı bulguların dökümü görünür.
   Haritadaki mevcut noktalar seçim için şart değildir; nokta olmayan alan da
   seçilir ve uygulama o alan için henüz kayıtlı veri olmadığını söyler.
3. Bir harita noktasına tıklayarak sokak karesini ve model tespitlerini inceler.
   Yetkili incelemeci bulguyu onaylayabilir, hatalı olarak işaretleyebilir veya
   bekletebilir. Hatalı tespitler sorun sayımına ve onaylı rapora dahil edilmez;
   henüz onaylanmayan model bulguları ekranda inceleme bekliyor olarak belirtilir.
4. **Alan seçimini temizle** tüm veri kümesine geri döner.

Örnek sunum akışı: giriş yap → haritada alan seç → onaylı ve bekleyen sorun
sayılarını açıkla → bir noktayı açıp kutu tespitlerini göster → onaylı bulguların
CSV raporunu indir. Harita alanı dikdörtgendir; gerçek yaya rotası üretmez.
GPS verisi olmayan kareler alan filtresine dahil edilmez. Veri, doğrulanmış
belediye envanteri değil prototip veri kümesidir.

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
  birim değişiklikleri ve çözüm/saha notu güncellenir, değişiklik olayları SQLite'ta
  kaydedilir. Vatandaş bildirim noktaları belediye haritasında mavi gösterilir.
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

### Grad-CAM ve yerel roller

Harita altlığı OpenStreetMap tarafından sağlanır. Kullanıcı isterse tarayıcı
konum izniyle yalnızca kendi konumunu haritada gösterebilir.

Seçili tespit için Grad-CAM ısı haritası isteğe bağlı olarak açılabilir. Bu,
modelin ilgili sınıf için aktivasyonunu görselleştirir; açıklama, tespitin doğru
olduğunu kanıtlamaz.

Panel kullanıcıları SQLite içinde `admin`, `reviewer` veya `viewer` rolüyle
tutulur. İlk yönetici hesabını yerel terminalde parola istemiyle oluşturun:

```powershell
.\venv\Scripts\python.exe scripts\manage_users.py create yesil --role admin
```

Yöneticiler panelden kullanıcı oluşturabilir, rol atayabilir ve hesapları
devre dışı bırakabilir. Reviewer bulguları inceleyip çıkarım/XAI çalıştırabilir;
viewer yalnızca okuma ve dışa aktarma yapabilir. Parolalar PBKDF2 ile hashlenir,
oturum çerezleri HTTP-only ve SameSite=Strict olarak saklanır. TLS arkasındaki
kurulumlarda `AUTH_COOKIE_SECURE=1` ayarlayın.
