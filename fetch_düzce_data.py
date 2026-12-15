# fetch_düzce_data.py
"""Download Mapillary street images for Düzce (center) bounding box.

The script:
1. Loads MAPILLARY_API_TOKEN from .env (via python-dotenv).
2. Queries the Mapillary Graph API v4 for images whose geometry lies within the bounding box.
3. Saves the returned metadata to `data/raw_images/metadata.json`.
4. Downloads each image thumbnail (1024px) into `data/raw_images/`.

You can adjust `bbox` or request additional fields as needed.
"""

import os
import json
from pathlib import Path
from urllib.parse import urlencode

import requests
from dotenv import load_dotenv

# Load .env at project root
project_root = Path(__file__).parent
load_dotenv(project_root / ".env")

token = os.getenv("MAPILLARY_API_TOKEN")
if not token:
    raise RuntimeError("MAPILLARY_API_TOKEN not set in .env")

# Bounding box for Düzce Merkez (min_lon, min_lat, max_lon, max_lat)
BBOX = "31.155,40.835,31.175,40.855"

# Base endpoint
BASE_URL = "https://graph.mapillary.com/images"

# Desired fields – id, geometry, thumb_1024_url (you can add more)
FIELDS = "id,geometry,thumb_1024_url"

# Directory to store images and metadata
RAW_DIR = project_root / "data" / "raw_images"
RAW_DIR.mkdir(parents=True, exist_ok=True)

metadata = []

# Pagination parameters – Mapillary uses `page[limit]` and a cursor `page[after]`
PAGE_LIMIT = 100
next_cursor = None

print("[*] Fetching Mapillary images for Düzce bounding box …")
while True:
    params = {
        "access_token": token,
        "bbox": BBOX,
        "fields": FIELDS,
        "page[limit]": PAGE_LIMIT,
    }
    if next_cursor:
        params["page[after]"] = next_cursor
    # Build full URL
    url = f"{BASE_URL}?{urlencode(params)}"
    resp = requests.get(url, timeout=30)
    resp.raise_for_status()
    data = resp.json()
    items = data.get("data", [])
    if not items:
        break
    for item in items:
        metadata.append(item)
        img_id = item.get("id")
        thumb_url = item.get("thumb_1024_url")
        if not thumb_url:
            continue
        # Download thumbnail
        img_resp = requests.get(thumb_url, timeout=30)
        img_resp.raise_for_status()
        img_path = RAW_DIR / f"{img_id}.jpg"
        with open(img_path, "wb") as f:
            f.write(img_resp.content)
        print(f"[+] Downloaded {img_id}.jpg")
    # Check for pagination cursor
    next_cursor = data.get("links", {}).get("next")
    if not next_cursor:
        break

# Save metadata JSON
meta_path = RAW_DIR / "metadata.json"
with open(meta_path, "w", encoding="utf-8") as f:
    json.dump(metadata, f, ensure_ascii=False, indent=2)

print("[✓] Completed fetching images. Metadata saved to", meta_path)
