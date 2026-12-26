# Veri ve Lisans Doğrulama

## Kaynaklar
- **Project Sidewalk** – Açık veri seti, sokak erişilebilirliği objeleri içerir. 
  - URL: https://projectsidewalk.org
  - Lisans: **CC BY‑NC‑SA 4.0**
- **Roboflow Universe** – Görüntü toplama ve etiketleme platformu; aynı veri setine erişim sağlayan bir koleksiyon.
  - URL: https://universe.roboflow.com
  - Lisans: **MIT** (veri seti için **CC BY 4.0**)

## Sınıf Eşleştirme Tablosu
| Model Sınıf ID | Sınıf Adı            | Project Sidewalk Class | Roboflow Class |
|----------------|----------------------|------------------------|----------------|
| 0              | curb_ramp            | curb_ramp              | curb_ramp |
| 1              | missing_ramp         | missing_ramp           | missing_ramp |
| 2              | obstacle             | obstacle               | obstacle |
| 3              | surface_problem      | surface_problem        | surface_problem |

Bu tablo, **dataset_config.yaml** dosyasında tanımlı dört sınıfın hem Project Sidewalk hem de Roboflow Universe üzerindeki karşılıklarını gösterir.

## Veri Toplama Kapsamı
- **Karar Destek ve Haritalama** yaklaşımı: Kullanıcı haritadan bölge seçip seçili alanı toplu analiz ettirebilir; bulguları inceleyip onayladıktan sonra belediye iş emri oluşturabilir.
- Görseller yalnızca **Düzce** kapsamında toplanır; otoyol, viyadük ve köprülü kavşaklar dışarıda bırakılır.
- Eski Sakarya kayıtları (79 görsel, 79 etiket, metadata ve tespit kayıtları) uygulama veri kümesinden çıkarılıp `data/legacy_sakarya/` altında arşivlenmiştir; arayüz, API ve raporlar bu kayıtları yüklemez.

Bu doküman, projenin yasal ve veri uyumluluk gereksinimlerini doğrulamak amacıyla hazırlanmıştır.