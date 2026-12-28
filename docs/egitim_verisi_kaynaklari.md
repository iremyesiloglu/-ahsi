# Eğitim görsellerinin kaynakları

Temel modelin eğitiminde kullanılan 290 dış görsel dört açık veri kümesinden alınmıştır.
Kaynaklar, 11 Aralık 2026 tarihli indirme kaydından bulundu ve 28 Aralık 2026'da
doğrulandı: görseller kaynaklarından yeniden alındı, aynı işlemden geçirildi ve
290 görselin 290'ı piksel piksel aynı çıktı. Dosya dosya eşleşme:
`egitim_verisi_eslesme.csv`.

| Sınıf | Görsel | Kaynak | Belirtilen lisans |
|---|---|---|---|
| curb_ramp | 70 | [RampNet kırpılmış görseller, 2. tur](https://huggingface.co/datasets/projectsidewalk/rampnet-crop-model-dataset-round2), Project Sidewalk, Washington Üniversitesi | MIT |
| missing_ramp | 70 | [Eksik rampa doğrulama kümesi](https://huggingface.co/datasets/projectsidewalk/sidewalk-validator-ai-dataset-nocurbramp), Project Sidewalk, Washington Üniversitesi | Veri sayfasında belirtilmemiş |
| obstacle | 75 | [ROD-Dataset](https://huggingface.co/datasets/Abtinzandi/Obstacle-Detection-Dataset-YOLO), Amirkabir Teknoloji Üniversitesi | MIT (içindeki Roboflow kaynakları kendi lisanslarını korur) |
| surface_problem | 75 | [Potholes Detection](https://universe.roboflow.com/project-ssayl/potholes-detection-d4rma/dataset/1), Roboflow Universe, project-ssayl; [kopya üzerinden](https://huggingface.co/datasets/Ryukijano/Pothole-detection-Yolov8) indirildi | CC BY 4.0 (kopyanın sayfasında OpenRAIL) |

## Etiketler nasıl oluşturuldu?

- `obstacle` ve `surface_problem`: kaynaktaki kutular kullanıldı, sınıf numaraları projeye çevrildi.
- `curb_ramp`: kaynak yalnızca nokta verir; her noktanın çevresine sabit boyutlu kutu kondu.
- `missing_ramp`: kaynak kutu vermez; 70 görselin hepsine aynı sabit kutu kondu.

Sabit kutular gerçek konumu göstermez. Bu, iki rampa sınıfındaki ölçümleri sınırlar.

## İkinci adımın verileri

| Kullanım | Kaynak | Fotoğraf | Belirtilen lisans |
|---|---|---|---|
| Engel | [sidewalk-validator-ai-dataset-obstacle](https://huggingface.co/datasets/projectsidewalk/sidewalk-validator-ai-dataset-obstacle) | 1583 eğitim, 769 test | Veri sayfasında belirtilmemiş |
| Bozuk zemin | [sidewalk-validator-ai-dataset-surfaceproblem](https://huggingface.co/datasets/projectsidewalk/sidewalk-validator-ai-dataset-surfaceproblem) | 1400 eğitim, 1024 test | Veri sayfasında belirtilmemiş |
| Eksik rampa (yalnızca vatandaş fotoğrafı önerisi) | [sidewalk-validator-ai-dataset-nocurbramp](https://huggingface.co/datasets/projectsidewalk/sidewalk-validator-ai-dataset-nocurbramp) | 1400 eğitim, 1212 test | Veri sayfasında belirtilmemiş |
| Görsel özellikler | [facebook/dinov2-small](https://huggingface.co/facebook/dinov2-small) | hazır ağırlık | Apache-2.0 |

Test fotoğrafları eğitimde kullanılmadı. Fotoğraflar projeyle birlikte dağıtılmaz.

## Açık kalan nokta

Project Sidewalk görselleri Google Street View kaynaklıdır. Yukarıdaki üç doğrulama kümesinin lisansı
sayfasında yazmadığı için görseller yeniden dağıtılmadan önce Project Sidewalk ekibinden
izin durumu sorulmalıdır.
