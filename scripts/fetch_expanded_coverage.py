"""Collect a small, district-wide sample of Mapillary street imagery."""

import argparse
import json
import os
import random
import re
import time
import unicodedata
from pathlib import Path

import requests
from dotenv import load_dotenv


PROJECT_ROOT = Path(__file__).resolve().parent.parent
COVERAGE_DIR = PROJECT_ROOT / "data" / "expanded_coverage"
IMAGE_DIR = COVERAGE_DIR / "images"
METADATA_PATH = COVERAGE_DIR / "metadata.json"
BOUNDARY_CACHE_PATH = COVERAGE_DIR / "district_boundaries.json"
NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
MAPILLARY_IMAGES_URL = "https://graph.mapillary.com/images"
TILE_SIZE_DEGREES = 0.08
MAX_IMAGES_PER_TILE = 5

DISTRICTS = (
    ("Düzce", "Düzce Merkez"),
    ("Düzce", "Akçakoca"),
    ("Düzce", "Cumayeri"),
    ("Düzce", "Çilimli"),
    ("Düzce", "Gölyaka"),
    ("Düzce", "Gümüşova"),
    ("Düzce", "Kaynaşlı"),
    ("Düzce", "Yığılca"),
)


def normalize_name(value):
    translation = str.maketrans({
        "ç": "c", "ğ": "g", "ı": "i", "ö": "o", "ş": "s", "ü": "u",
        "Ç": "c", "Ğ": "g", "İ": "i", "I": "i", "Ö": "o", "Ş": "s", "Ü": "u",
    })
    normalized = unicodedata.normalize("NFKD", value.translate(translation))
    return "".join(character for character in normalized if character.isalnum()).casefold()


def geometry_bounds(geometry):
    coordinates = geometry.get("coordinates")
    if not coordinates:
        raise ValueError("Administrative boundary has no coordinates")

    positions = []
    stack = [coordinates]
    while stack:
        value = stack.pop()
        if (
            isinstance(value, (list, tuple))
            and len(value) >= 2
            and all(isinstance(part, (int, float)) for part in value[:2])
        ):
            positions.append(value[:2])
        elif isinstance(value, (list, tuple)):
            stack.extend(value)
    if not positions:
        raise ValueError("Administrative boundary has no valid coordinates")
    longitudes, latitudes = zip(*positions)
    return min(longitudes), min(latitudes), max(longitudes), max(latitudes)


def iter_bbox_tiles(geometry, tile_size=TILE_SIZE_DEGREES):
    west, south, east, north = geometry_bounds(geometry)
    latitude = south
    while latitude < north:
        tile_north = min(latitude + tile_size, north)
        longitude = west
        while longitude < east:
            tile_east = min(longitude + tile_size, east)
            if tile_east > longitude and tile_north > latitude:
                yield longitude, latitude, tile_east, tile_north
            longitude = tile_east
        latitude = tile_north


def point_in_ring(longitude, latitude, ring):
    inside = False
    previous = ring[-1]
    for current in ring:
        x1, y1 = current[:2]
        x2, y2 = previous[:2]
        if (y1 > latitude) != (y2 > latitude):
            crossing_longitude = (x2 - x1) * (latitude - y1) / (y2 - y1) + x1
            if longitude < crossing_longitude:
                inside = not inside
        previous = current
    return inside


def point_in_geometry(longitude, latitude, geometry):
    geometry_type = geometry.get("type")
    coordinates = geometry.get("coordinates", [])
    polygons = [coordinates] if geometry_type == "Polygon" else coordinates
    if geometry_type not in {"Polygon", "MultiPolygon"}:
        return False
    for polygon in polygons:
        if polygon and point_in_ring(longitude, latitude, polygon[0]):
            if not any(point_in_ring(longitude, latitude, hole) for hole in polygon[1:]):
                return True
    return False


def write_json_atomic(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = path.with_suffix(path.suffix + ".tmp")
    temporary_path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    temporary_path.replace(path)


def fetch_district_boundary(session, city, district):
    response = session.get(
        NOMINATIM_URL,
        params={
            "q": f"{district}, {city}, Türkiye",
            "format": "jsonv2",
            "polygon_geojson": 1,
            "addressdetails": 1,
            "limit": 5,
        },
        timeout=30,
    )
    response.raise_for_status()
    expected_name = normalize_name(district)
    for result in response.json():
        geometry = result.get("geojson")
        if (
            result.get("type") == "administrative"
            and isinstance(geometry, dict)
            and geometry.get("type") in {"Polygon", "MultiPolygon"}
            and expected_name in normalize_name(result.get("display_name", ""))
        ):
            geometry_bounds(geometry)
            return geometry
    raise RuntimeError(f"Could not find an administrative boundary for {district}, {city}")


def load_boundaries(session):
    if BOUNDARY_CACHE_PATH.exists():
        boundaries = json.loads(BOUNDARY_CACHE_PATH.read_text(encoding="utf-8"))
    else:
        boundaries = {}

    for index, (city, district) in enumerate(DISTRICTS):
        key = f"{city}|{district}"
        if key in boundaries:
            continue
        if index:
            time.sleep(1.1)
        boundaries[key] = fetch_district_boundary(session, city, district)
        write_json_atomic(BOUNDARY_CACHE_PATH, boundaries)
        print(f"Boundary cached: {district}, {city}")
    return boundaries


def load_metadata(path):
    if not path.exists():
        return []
    entries = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(entries, list):
        raise ValueError(f"Expected a JSON list in {path}")
    return entries


def download_thumbnail(url, image_path):
    image_path.parent.mkdir(parents=True, exist_ok=True)
    if image_path.is_file() and image_path.stat().st_size:
        return
    temporary_path = image_path.with_suffix(image_path.suffix + ".part")
    try:
        with requests.get(
            url,
            stream=True,
            timeout=60,
            headers={"User-Agent": "DuzceAccessibilityResearch/1.0"},
        ) as response:
            response.raise_for_status()
            with temporary_path.open("wb") as handle:
                for chunk in response.iter_content(chunk_size=8192):
                    if chunk:
                        handle.write(chunk)
        temporary_path.replace(image_path)
    finally:
        temporary_path.unlink(missing_ok=True)


def slugify(value):
    value = unicodedata.normalize("NFKD", value)
    value = value.encode("ascii", "ignore").decode("ascii").lower()
    return re.sub(r"[^a-z0-9]+", "-", value).strip("-")


def collect_district_images(session, city, district, geometry, target, metadata, known_ids):
    collected = [
        item for item in metadata
        if item.get("city") == city and item.get("district") == district
    ]
    if len(collected) >= target:
        return 0

    tiles = list(iter_bbox_tiles(geometry))
    random.Random(f"{city}|{district}").shuffle(tiles)
    downloaded = 0
    for west, south, east, north in tiles:
        if len(collected) >= target:
            break
        if (east - west) * (north - south) >= 0.01:
            raise ValueError("Mapillary bounding-box area must be smaller than 0.01 square degrees")

        response = session.get(
            MAPILLARY_IMAGES_URL,
            params={
                "bbox": f"{west:.6f},{south:.6f},{east:.6f},{north:.6f}",
                "fields": "id,geometry,thumb_1024_url,compass_angle,captured_at,on_foot",
                "limit": 50,
            },
            timeout=45,
        )
        response.raise_for_status()
        tile_count = 0
        for item in response.json().get("data", []):
            image_id = str(item.get("id", ""))
            item_geometry = item.get("geometry")
            point = item_geometry.get("coordinates") if isinstance(item_geometry, dict) else None
            thumb_url = item.get("thumb_1024_url")
            if (
                not image_id
                or image_id in known_ids
                or not isinstance(point, list)
                or len(point) != 2
                or not thumb_url
                or not point_in_geometry(point[0], point[1], geometry)
            ):
                continue

            filename = f"{slugify(city)}-{slugify(district)}-{image_id}.jpg"
            image_path = IMAGE_DIR / filename
            download_thumbnail(thumb_url, image_path)
            entry = {
                "id": image_id,
                "city": city,
                "district": district,
                "filepath": image_path.relative_to(PROJECT_ROOT).as_posix(),
                "geometry": item_geometry,
                "compass": item.get("compass_angle"),
                "captured_at": item.get("captured_at"),
                "on_foot": item.get("on_foot"),
                "source": "Mapillary",
            }
            metadata.append(entry)
            collected.append(entry)
            known_ids.add(image_id)
            downloaded += 1
            tile_count += 1
            write_json_atomic(METADATA_PATH, metadata)
            if len(collected) >= target or tile_count >= MAX_IMAGES_PER_TILE:
                break
        time.sleep(0.1)

    print(f"{district}, {city}: {len(collected)} images available (target {target})")
    return downloaded


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--per-district",
        type=int,
        default=20,
        help="Target stored sample size per district, including previous runs (default: 20)",
    )
    args = parser.parse_args()
    if args.per_district < 1:
        parser.error("--per-district must be at least 1")

    load_dotenv(PROJECT_ROOT / ".env")
    token = os.getenv("MAPILLARY_ACCESS_TOKEN") or os.getenv("MAPILLARY_API_TOKEN")
    if not token:
        raise RuntimeError("Set MAPILLARY_ACCESS_TOKEN in the project .env file")

    session = requests.Session()
    session.headers.update({
        "Authorization": f"OAuth {token}",
        "User-Agent": "DuzceAccessibilityResearch/1.0",
    })
    IMAGE_DIR.mkdir(parents=True, exist_ok=True)

    boundaries = load_boundaries(session)
    metadata = load_metadata(METADATA_PATH)
    known_ids = {
        str(item.get("id"))
        for path in (PROJECT_ROOT / "data" / "ground_truth_150" / "metadata.json", METADATA_PATH)
        for item in load_metadata(path)
        if isinstance(item, dict) and item.get("id") is not None
    }

    total_downloaded = 0
    for city, district in DISTRICTS:
        geometry = boundaries[f"{city}|{district}"]
        total_downloaded += collect_district_images(
            session,
            city,
            district,
            geometry,
            args.per_district,
            metadata,
            known_ids,
        )
    print(f"Downloaded {total_downloaded} new images into {IMAGE_DIR}")
    print("Mapillary imagery attribution: Mapillary contributors")


if __name__ == "__main__":
    main()
