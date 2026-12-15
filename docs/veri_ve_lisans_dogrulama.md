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
- **Karar Destek ve Haritalama** yaklaşımı: Kullanıcı rotası değerlendirmesi, XAI açıklamaları ve basit harita arayüzü eklenir.
- Şehir içi görseller (Düzce ve Sakarya) sınırlı bir **bounding box** içinde toplanır; otoyol, viyadük ve köprülü kavşaklar dışarıda bırakılır.

Bu doküman, projenin yasal ve veri uyumluluk gereksinimlerini doğrulamak amacıyla hazırlanmıştır.