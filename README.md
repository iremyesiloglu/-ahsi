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
önceki kayıtlı sonuçlara dönülebilir.

İnceleme kısayolları: `←` / `→` kare değiştirme, `A` onaylama, `F` hatalı tespit,
`P` beklemeye alma. Hatalı tespit için yanlış sınıf, kutu konumu, arka plan/gölge
veya diğer nedenlerinden biri seçilmelidir. Doğrulama özeti güven eşiğine göre
sınıf başına onay, hatalı tespit ve bekleyen kayıtları; neden özetini de gösterir.
Model karşılaştırması `results/baseline_metrics.json` ve
`results/fine_tune_metrics.json` içindeki kayıtlı değerlendirme metriklerini
gösterir; bu değerler güven eşiği değiştirilince yeniden hesaplanmaz.

### Konum prototipi, Grad-CAM ve yerel roller

Harita, `metadata.json` içindeki GPS koordinatlı kareleri gösterir. Kullanıcı
isterse tarayıcı konum izniyle yalnızca kendi konumunu haritada gösterebilir.
Prototip rota üretmez: doğrulanmış yaya yol ağı ve kaldırım erişilebilirlik
verisi bulunmadığından gerçek yönlendirme talimatı sunulmaz. Harita altlığı
OpenStreetMap tarafından sağlanır.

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
