import os, json, requests
from dotenv import load_dotenv

load_dotenv()
TOKEN = os.getenv("MAPILLARY_ACCESS_TOKEN")
if not TOKEN:
    raise RuntimeError("MAPILLARY_ACCESS_TOKEN not set in .env")

bbox = "31.158,40.838,31.172,40.854"  # Düzce dar city‑center bbox
params = {
    "access_token": TOKEN,
    "bbox": bbox,
    "fields": "id,thumb_1024_url",
    "limit": 1,
}
print("[*] Sending test request to Mapillary…")
resp = requests.get("https://graph.mapillary.com/images", params=params, timeout=15)
print("[*] HTTP status:", resp.status_code)
if resp.ok:
    data = resp.json()
    print("[*] JSON response preview (first 200 chars):")
    print(json.dumps(data, indent=2)[:200])
else:
    print("[!] Request failed, raw body:")
    print(resp.text)
