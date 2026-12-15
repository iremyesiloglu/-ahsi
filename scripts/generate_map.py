import json
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent.parent
METADATA_PATH = PROJECT_ROOT / "data" / "ground_truth_150" / "metadata.json"
OUTPUT_PATH = PROJECT_ROOT / "results" / "map.html"


def load_metadata(path: Path):
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8") as handle:
        entries = json.load(handle)
    return [entry for entry in entries if entry.get("geometry", {}).get("coordinates")]


def generate_map(entries):
    features = []
    for entry in entries:
        lon, lat = entry["geometry"]["coordinates"]
        features.append(
            {
                "lat": lat,
                "lon": lon,
                "id": entry["id"],
                "city": entry["city"],
                "image": str(Path(entry["filepath"]).as_posix()),
            }
        )

    center_lat = sum(item["lat"] for item in features) / len(features) if features else 40.843
    center_lon = sum(item["lon"] for item in features) / len(features) if features else 31.163

    return f"""<!doctype html>
<html lang=\"tr\">
<head>
  <meta charset=\"utf-8\">
  <meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">
  <title>Düzce Erişilebilirlik Haritası</title>
  <link rel=\"stylesheet\" href=\"https://unpkg.com/leaflet@1.9.4/dist/leaflet.css\">
  <style>
    body {{ margin: 0; font-family: system-ui, sans-serif; }}
    #map {{ height: 100vh; }}
  </style>
</head>
<body>
  <div id=\"map\"></div>
  <script src=\"https://unpkg.com/leaflet@1.9.4/dist/leaflet.js\"></script>
  <script>
    const features = {json.dumps(features, ensure_ascii=False)};
    const map = L.map('map').setView([{center_lat}, {center_lon}], 14);
    L.tileLayer('https://{{s}}.tile.openstreetmap.org/{{z}}/{{x}}/{{y}}.png', {{
      maxZoom: 19,
      attribution: '&copy; OpenStreetMap'
    }}).addTo(map);
    for (const item of features) {{
      L.marker([item.lat, item.lon])
        .bindPopup(`<b>${{item.city}}</b><br>Görsel ID: ${{item.id}}<br><small>${{item.image}}</small>`)
        .addTo(map);
    }}
  </script>
</body>
</html>
"""


def main():
    entries = load_metadata(METADATA_PATH)
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(generate_map(entries), encoding="utf-8")
    print(f"Wrote {len(entries)} map points to {OUTPUT_PATH}")


if __name__ == "__main__":
    main()
