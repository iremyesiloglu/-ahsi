# Düzce Erişilebilirlik Uygulaması: Öğrenci Rehberi

## 1. Uygulama ne yapıyor?

Bu proje, Düzce'deki sokak görsellerini haritada gösteren bir prototiptir.
Kullanıcı bir kareyi açar, isterse **Bu kareyi analiz et** düğmesiyle YOLO
modelini çalıştırır ve çıkan bulguları bir incelemeciye onaylatır.

Bulgu sınıfları:

- `curb_ramp`: erişilebilir rampa
- `missing_ramp`: rampa eksikliği
- `obstacle`: geçiş engeli
- `surface_problem`: bozuk yüzey

Bu uygulama belediyenin doğrulanmış envanteri veya erişilebilir rota planlayıcısı
değildir. Modelin bulgu bulmaması, o yerde sorun olmadığı anlamına gelmez.

## 2. Hangi arayüz ana uygulama?

Ana uygulama FastAPI sunucusuyla açılan HTML/JavaScript panelidir:

```powershell
.\venv\Scripts\python.exe -m uvicorn backend.main:app --host 0.0.0.0 --port 8502
```

Tarayıcı adresi: `http://localhost:8502`

Projede ikinci bir arayüz yoktur; eski Streamlit prototipi sadeleştirme
kapsamında kaldırılmıştır. Tüm iş akışları bu panelden yürütülür.

## 3. Dosyalar ne işe yarıyor?

- `frontend/index.html`: sayfadaki başlık, düğme, seçim kutusu ve paneller.
- `frontend/styles.css`: renk, boyut ve sayfa yerleşimi.
- `frontend/app.js`: düğme tıklamaları, API istekleri ve ekrandaki güncellemeler.
- `backend/main.py`: API adresleri, veri kuralları, kullanıcı yetkileri ve dosya
  kayıtları.
- `data/`: yalnızca Düzce görselleri, koordinatlar ve eğitim etiketleri. Eski
  Sakarya kayıtları `data/legacy_sakarya/` arşivindedir ve uygulamada kullanılmaz.
- `runs/train/accessibility_finetune/weights/best.pt`: ince ayarlı YOLO modelinin
  ağırlıkları.
- `results/`: kaynak tespitler, model sonuçları, değerlendirme ölçümleri ve
  inceleme durumları.
- `scripts/`: veri hazırlama, model eğitme/değerlendirme ve kullanıcı yönetimi
  komutları.
- `tests/`: kodun beklenen davranışı koruduğunu kontrol eden otomatik testler.

Ek sokak görselleri `scripts/fetch_expanded_coverage.py` ile alınabilir. Betik
durak, sağlık/rehabilitasyon, sosyal tesis/engelli derneği, erişilebilir
tuvalet-otopark, kamu hizmeti, park ve anonimleştirilmiş bildirim yoğunluğu
noktalarının 150 m yakınını önceliklendirir. Mapillary'nin yaya çekimi işareti
(`on_foot=true`) Düzce'de neredeyse hiç bulunmadığı için yaya çekimi varsa öne
alınır, yoksa araç çekimi de kabul edilir. Bildirimler yaklaşık 500 metrelik
hücrelerde en az üç kayıt varsa örnekleme noktası olur; tekil koordinatlar dış
servise gönderilmez. Yeni kareler otomatik etiketlenmez ve modeli kendiliğinden
iyileştirmez; eğitim için ayrıca insan tarafından etiketlenmeleri gerekir.

## 4. Bir kare analiz edilince ne oluyor?

1. Kullanıcı harita noktasından veya önceki/sonraki düğmelerinden kareyi seçer.
   Kareyi seçmek tek başına model çalıştırmaz.
2. Kullanıcı **Bu kareyi analiz et** düğmesine basar.
3. `frontend/app.js`, seçili görsel yolunu ve güven eşiğini `/api/infer`
   adresine gönderir.
4. `backend/main.py`, görselin izin verilen veri klasörlerinde olduğunu,
   kullanıcının analiz yetkisi bulunduğunu ve model dosyasının varlığını kontrol
   eder.
5. YOLO modeli görselde kutular ve sınıf önerileri üretir.
6. Sonuç `results/inference_results.json` içine yazılır. Kaynak
   `results/detections.json` dosyası değiştirilmez.
7. Arayüz güncellenir. Bulgu varsa incelemeci onu onaylayabilir, hatalı
   işaretleyebilir veya bekletebilir.

### Haritadan bölge seçip toplu analiz

1. Kullanıcı **Haritadan alan seç** düğmesiyle haritada dikdörtgen bir bölge
   çizer. Haritanın altında **Seçili bölgeyi analiz et** düğmesi görünür.
2. Düğme, seçilen alandaki henüz analiz edilmemiş GPS karelerinin sayısını
   gösterir ve yalnızca admin/reviewer rolüne açıktır.
3. Düğmeye basınca `frontend/app.js`, `/api/infer/region` adresine alan
   koordinatlarını, güven eşiğini ve paket büyüklüğünü (25 kare) gönderir.
4. `backend/main.py` yalnızca alanın içindeki ve daha önce analiz edilmemiş
   kareleri işler, sonuçları `results/inference_results.json` dosyasına ekler ve
   kalan kare sayısını döndürür. Arayüz kalan kare kalmayıncaya kadar paketleri
   sırayla ister ve ilerlemeyi üst bildirim alanında gösterir.
5. Analiz bitince ilk sorun bulgusu açılıp otomatik seçilir. Haritanın altında
   yüksek etki önce olacak şekilde sıralanan **Bulgu kuyruğu** ve canlı durum özeti
   görünür; özet inceleme bekleyen, onaylı, iş emrinde ve elenen bulgu sayılarını
   ve sıradaki adımı bildirir. **İncele** kareyi sağ panelde açar. Doğru bulguda
   **Onayla** seçilir; ardından **İş emrine gönder** ile sağ paneldeki iş emri
   formu açılır ve sorumlu birim, öncelik (Normal/Acil), hedef tarih seçilip **İş
   emri oluştur** düğmesine basılır. Hatalı tespitte **Ele** seçilip eleme nedeni
   belirtilir; bulgu kuyruktan çıkar ve **Elendi** sekmesine geçer. İş emri
   oluşturulan bulgu **İş emrinde** sekmesinde görünür. Sekmeler **Kuyruk /
   Elendi / İş emrinde / Tümü** şeklindedir; elenen bulgu **Geri al** ile kuyruğa
   dönebilir. Seçili alanın sınıf dağılımı **Tarama özetini CSV indir** düğmesiyle
   indirilebilir. Önce sağ paneldeki **Onayla** düğmesiyle onaylanan sorun
   bulguları ana sayfadaki **İş emri bekleyen onaylı bulgular** listesinde de
   toplanır. Analizi çalıştırmak bulguyu kendiliğinden onaylamaz; onay yalnızca
   kullanıcı işlemiyle olur.

Güven eşiği, model önerilerinin ekranda hangi minimum güvenle gösterileceğini
belirler. Varsayılan eşik 0.10'dur; düşürmek daha fazla aday gösterebilir ama
hatalı önerileri de artırabilir. Panelde yalnızca ince ayarlı YOLO modeli
(`best.pt`) çalıştırılır ve bu modelin kayıtlı başarımı düşüktür. Her öneri
insan tarafından incelenmelidir.

## 5. Giriş ve belediye iş akışları

- `admin`: kullanıcıları yönetebilir ve inceleme işlemleri yapabilir.
- `reviewer`: bulguları inceleyebilir, çıkarım çalıştırabilir ve bildirimleri
  işleme alabilir.
- `viewer`: verileri okuyabilir; kayıtları değiştiremez.

Vatandaş formundan gelen bildirim, belediye panelinde incelenir. Uygun
bulunursa belediye çalışanı önerilen birimi kontrol edip tek düğmeyle iş emri
oluşturabilir; başlık bildirim türüne göre otomatik hazırlanır. İş emri durumu
**Atandı → Çalışma sürüyor → Tamamlandı** şeklinde ilerler.

Model bulguları da aynı akışa bağlanır: rampa dışındaki bir sorun bulgusu
(`missing_ramp`, `obstacle` veya `surface_problem`) seçildiğinde sağ paneldeki
**İş emri** bölümünden doğrudan iş emri oluşturulabilir; bu durumda bulgu
otomatik onaylanır. Önce **Onayla** ile onaylanan bulgular ana sayfadaki
**İş emri bekleyen onaylı bulgular** listesine de düşer. Sorumlu birim, öncelik
(Normal/Acil) ve hedef tarih seçilip **İş emri oluştur** düğmesine basılır; iş
emri aynı sayfadan açılır, kuyruktan çıkar ve iş emri listesine eklenir. Aynı
bulgu için yalnızca bir iş emri açılabilir; iş emri listesinde bulgunun karesi
**Kareyi incele** düğmesiyle açılır ve durum, birim, öncelik, hedef tarih ve saha
notu vatandaş bildirimi iş emirleriyle aynı karttan güncellenir. İş emri
panosunda durum sekmeleri (**Tümü / Açık / Devam ediyor / Tamamlandı**) ve kaynak
filtresi (**Model bulgusu / Vatandaş bildirimi**) bulunur; kartlarda iş emri
numarası, öncelik ve hedef tarih görünür. **Tamamlandı** durumuna alırken
çözüm/saha notu zorunludur. **İş emirlerini CSV indir** bağlantısı seçili filtre
ve harita alanına göre CSV üretir. `curb_ramp` olumlu bilgi sınıfı olduğu için iş
emri oluşturmaz. Haritada alan seçiliyse kuyruk yalnızca o alandaki bulguları
gösterir; `viewer` rolü kuyruğu görebilir ancak iş emri oluşturamaz.

Üst menüdeki **Öneriler** bağlantısı, bulgu sınıflarına göre genel kontrol
adımlarını ve vatandaş bildirimi için izlenecek sırayı gösterir. Bu bölüm sabit
bir kontrol listesidir; modelden otomatik teknik karar üretmez. Bulgular
yetkili personel tarafından doğrulanmalı, teknik uygulama ilgili birimce
değerlendirilmelidir.

## 6. Veriler nerede saklanıyor?

- `results/detections.json`: uygulamanın başlangıçtaki tespit kayıtları.
- `results/inference_results.json`: düğmeyle çalıştırılan model sonuçları.
- `results/review_status.json`: bulgular için onay/hata/bekleme ve notlar.
- `results/accessibility_users.sqlite3`: kullanıcılar, oturumlar, bildirimler
  ve iş emirleri.
- `data/citizen_reports/photos/`: vatandaş bildirimlerinin görselleri.

Model önerisi, inceleme kararı ve başlangıç verisi ayrı tutulur. Böylece model
sonucu kaynak etiketlerin üzerine yazmaz.

## 7. Nasıl çalıştırılır ve test edilir?

Uygulamayı başlat:

```powershell
.\venv\Scripts\python.exe -m uvicorn backend.main:app --host 0.0.0.0 --port 8502
```

Testleri çalıştır:

```powershell
.\venv\Scripts\python.exe -m pytest tests
```

Testler; API yollarını, sınıf/filtre kurallarını, model sonucunun ayrı
saklanmasını, bölge analizinin yalnızca alan içindeki analiz edilmemiş kareleri
paketler hâlinde işlemesini, kullanıcı girişini, harita sınırlarını, vatandaş
bildirimi ve model bulgusundan iş emri akışını, öncelik/hedef tarih ve tamamlama
notu kurallarını, iş emri CSV dışa aktarımını, eski iş emri veritabanının otomatik
taşınmasını kontrol eder.

## 8. Sunumda kullanabileceğin kısa anlatım

> “Uygulamam Düzce sokak görsellerini harita üzerinde incelemeyi sağlar. Arayüz
> HTML, CSS ve JavaScript; sunucu tarafı FastAPI ve Python kullanır. Haritada
> bölge seçip analiz düğmesine basınca seçili alandaki analiz edilmemiş kareler
> YOLO modeline gönderilir. Modelin bulguları kaynak etiketlerden ayrı kaydedilir.
> Bu sonuçlar otomatik doğru kabul edilmez; yetkili kullanıcı onları inceler ve
> onayladığı bulgular için belediye iş emri başlatabilir. Proje prototip
> niteliğindedir ve model başarımı sınırlı olduğundan saha doğrulaması gerekir.”

Kullandığın kodun hangi kısımlarında yardım aldığını sunumda dürüstçe belirt.
Önemli olan bu akışı kendi sözlerinle açıklayabilmen ve sorulara yanıt
verebilmen.
