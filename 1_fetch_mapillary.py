import os
import json
import requests
from dotenv import load_dotenv
from pathlib import Path

def ensure_dir(path: Path):
    path.mkdir(parents=True, exist_ok=True)

# Load Mapillary token from .env
load_dotenv()
ACCESS_TOKEN = os.getenv("MAPILLARY_ACCESS_TOKEN")
if not ACCESS_TOKEN:
    raise RuntimeError("MAPILLARY_ACCESS_TOKEN not set in .env")

# Bounding boxes for city‑center areas (narrowed to avoid highways, viaducts, bridges)
# Format: "min_lon,min_lat,max_lon,max_lat"
BBOXES = {
    "duzce": "31.158,40.838,31.172,40.854",   # tighter Düzce inner city
    "sakarya": "30.390,40.747,30.420,40.779"   # tighter Sakarya inner city
}

# Desired number of images per city
TARGET_PER_CITY = 100

# Output locations
BASE_DIR = Path(__file__).parent
RAW_DIR = BASE_DIR / "data" / "raw_images"
GT_DIR = BASE_DIR / "data" / "ground_truth_150"
IMG_DIR = GT_DIR / "images"
META_PATH = GT_DIR / "metadata.json"

ensure_dir(IMG_DIR)

# Helper to download a single image
def download_image(url: str, out_path: Path):
    resp = requests.get(url, stream=True)
    resp.raise_for_status()
    with open(out_path, "wb") as f:
        for chunk in resp.iter_content(chunk_size=8192):
            f.write(chunk)

# Collect images until we reach TARGET_COUNT
collected = []
seen_ids = set()
for city, bbox in BBOXES.items():
    city_count = 0
    page = 1
    while city_count < TARGET_PER_CITY:
        params = {
            "access_token": ACCESS_TOKEN,
            "bbox": bbox,
            "fields": "id,geometry,thumb_1024_url,compass",
            "limit": 50,
            "page": page
        }
        print(f"[*] Querying Mapillary for {city}, page {page}")
        resp = requests.get("https://graph.mapillary.com/images", params=params)
        resp.raise_for_status()
        data = resp.json().get("data", [])
        if not data:
            print(f"[!] No more images returned for {city} (page {page}).")
            break
        for img in data:
            if city_count >= TARGET_PER_CITY:
                break
            img_id = str(img["id"])
            if img_id in seen_ids:
                continue
            seen_ids.add(img_id)
            img_url = img.get("thumb_1024_url")
            if not img_url:
                continue
            geometry = img.get("geometry")
            compass = img.get("compass")
            filename = f"{city}_{img_id}.jpg"
            out_path = IMG_DIR / filename
            if not out_path.exists():
                download_image(img_url, out_path)
                print(f"[+] Saved {filename}")
            city_count += 1
            collected.append({
                "city": city,
                "id": img_id,
                "filepath": str(out_path.relative_to(BASE_DIR)),
                "geometry": geometry,
                "compass": compass
            })
        page += 1
        if page > 10:
            break

# Write metadata JSON
print(f"[*] Collected {len(collected)} images. Writing metadata …")
with open(META_PATH, "w", encoding="utf-8") as f:
    json.dump(collected, f, ensure_ascii=False, indent=2)
print(f"[OK] Metadata saved to {META_PATH}")

if __name__ == "__main__":
    # Ensure raw_images directory still exists (keep existing images untouched)
    ensure_dir(RAW_DIR)
    # Run the collection
    pass
