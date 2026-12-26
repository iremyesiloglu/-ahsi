"""Collect Mapillary imagery near public-access and disability-access priorities in Düzce."""

import argparse
import json
import math
import os
import random
import re
import sqlite3
import time
import unicodedata
from collections import defaultdict
from pathlib import Path

import requests
from dotenv import load_dotenv


PROJECT_ROOT = Path(__file__).resolve().parent.parent
COVERAGE_DIR = PROJECT_ROOT / "data" / "expanded_coverage"
IMAGE_DIR = COVERAGE_DIR / "images"
METADATA_PATH = COVERAGE_DIR / "metadata.json"
BOUNDARY_CACHE_PATH = COVERAGE_DIR / "district_boundaries.json"
NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
OVERPASS_URL = "https://overpass-api.de/api/interpreter"
MAPILLARY_IMAGES_URL = "https://graph.mapillary.com/images"
TILE_SIZE_DEGREES = 0.08
MAX_IMAGES_PER_TILE = 12
POI_SEARCH_RADIUS_METERS = 150
MAX_PRIORITY_POIS_PER_DISTRICT = 400
HOTSPOT_CELL_DEGREES = 0.005
MIN_REPORTS_PER_HOTSPOT = 3
AUTH_DB_PATH = PROJECT_ROOT / "results" / "accessibility_users.sqlite3"
PRIORITY_CATEGORIES = {
    "transit",
    "health",
    "social",
    "parks",
    "public_services",
    "accessible_facilities",
    "report_hotspots",
}
DISABILITY_NAME_KEYWORDS = (
    "engelli",
    "engelsiz",
    "rehabilitasyon",
    "özel eğitim",
    "otizm",
    "down sendrom",
    "işitme engel",
    "görme engel",
    "bedensel engel",
    "zihinsel engel",
)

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


def has_disability_name(tags):
    name = str(tags.get("name", "")).casefold().replace("\u0307", "")
    return any(keyword in name for keyword in DISABILITY_NAME_KEYWORDS)


def has_disabled_parking(tags):
    if (
        tags.get("wheelchair") in {"yes", "designated"}
        or tags.get("parking:disabled") == "yes"
    ):
        return True
    capacity = str(tags.get("capacity:disabled", "")).strip().lower()
    if capacity in {"yes", "true"}:
        return True
    try:
        return int(capacity) > 0
    except ValueError:
        return False


def classify_osm_location(tags):
    if (
        tags.get("highway") == "bus_stop"
        or tags.get("public_transport") in {"platform", "station", "stop_position"}
        or tags.get("railway") in {"station", "halt"}
        or tags.get("amenity") == "bus_station"
    ):
        return "transit"
    if (
        tags.get("amenity") in {"hospital", "clinic", "doctors", "dentist", "pharmacy"}
        or tags.get("healthcare") in {"hospital", "clinic", "doctor", "rehabilitation"}
    ):
        return "health"
    if (
        tags.get("amenity") == "social_facility"
        or tags.get("social_facility")
        or (
            tags.get("office") == "association"
            or tags.get("amenity") == "school"
        ) and has_disability_name(tags)
    ):
        return "social"
    if (
        tags.get("amenity") == "toilets"
        and tags.get("wheelchair") in {"yes", "designated"}
    ) or (
        tags.get("amenity") == "parking"
        and has_disabled_parking(tags)
    ):
        return "accessible_facilities"
    if tags.get("leisure") == "park":
        return "parks"
    if (
        tags.get("office") == "government"
        or tags.get("amenity") in {
            "townhall",
            "community_centre",
            "library",
            "post_office",
            "university",
            "college",
        }
    ):
        return "public_services"
    return None


def fetch_osm_access_points(session, geometry):
    west, south, east, north = geometry_bounds(geometry)
    bbox = f"{south:.6f},{west:.6f},{north:.6f},{east:.6f}"
    query = f"""
    [out:json][timeout:60];
    (
      nwr["highway"="bus_stop"]({bbox});
      nwr["public_transport"~"platform|station|stop_position"]({bbox});
      nwr["railway"~"station|halt"]({bbox});
      nwr["amenity"~"bus_station|hospital|clinic|doctors|dentist|pharmacy|townhall|community_centre|library|post_office|social_facility|university|college"]({bbox});
      nwr["healthcare"~"hospital|clinic|doctor|rehabilitation"]({bbox});
      nwr["social_facility"]({bbox});
      nwr["office"="government"]({bbox});
      nwr["amenity"="toilets"]["wheelchair"~"yes|designated"]({bbox});
      nwr["amenity"="parking"]["wheelchair"~"yes|designated"]({bbox});
      nwr["amenity"="parking"]["capacity:disabled"]({bbox});
      nwr["office"="association"]["name"~"engelli|engelsiz|rehabilitasyon|özel eğitim|otizm|işitme|görme",i]({bbox});
      nwr["amenity"="school"]["name"~"engelli|engelsiz|rehabilitasyon|özel eğitim|otizm|işitme|görme",i]({bbox});
      nwr["leisure"="park"]({bbox});
    );
    out center;
    """
    response = session.post(OVERPASS_URL, data={"data": query}, timeout=90)
    response.raise_for_status()

    locations = []
    seen = set()
    for element in response.json().get("elements", []):
        category = classify_osm_location(element.get("tags", {}))
        if not category:
            continue
        center = element.get("center", element)
        try:
            longitude = float(center["lon"])
            latitude = float(center["lat"])
        except (KeyError, TypeError, ValueError):
            continue
        if not point_in_geometry(longitude, latitude, geometry):
            continue
        key = (round(longitude, 5), round(latitude, 5), category)
        if key in seen:
            continue
        seen.add(key)
        locations.append({
            "longitude": longitude,
            "latitude": latitude,
            "category": category,
        })
    return locations


def load_report_hotspots(database_path, geometry):
    if not database_path.is_file():
        return []

    with sqlite3.connect(database_path) as connection:
        rows = connection.execute(
            "SELECT latitude, longitude FROM citizen_reports WHERE status != 'rejected'"
        ).fetchall()

    counts = defaultdict(int)
    cell_size = HOTSPOT_CELL_DEGREES
    for latitude, longitude in rows:
        latitude = float(latitude)
        longitude = float(longitude)
        if not point_in_geometry(longitude, latitude, geometry):
            continue
        counts[(math.floor(longitude / cell_size), math.floor(latitude / cell_size))] += 1

    hotspots = []
    for (cell_x, cell_y), count in counts.items():
        if count < MIN_REPORTS_PER_HOTSPOT:
            continue
        longitude = round((cell_x + 0.5) * cell_size, 6)
        latitude = round((cell_y + 0.5) * cell_size, 6)
        if point_in_geometry(longitude, latitude, geometry):
            hotspots.append({
                "longitude": longitude,
                "latitude": latitude,
                "category": "report_hotspots",
            })
    return hotspots


def priority_location_order(locations, seed):
    buckets = defaultdict(list)
    for location in locations:
        category = location.get("category")
        if category in PRIORITY_CATEGORIES:
            buckets[category].append(location)

    for category, bucket in buckets.items():
        random.Random(f"{seed}|{category}").shuffle(bucket)

    ordered = []
    categories = sorted(buckets)
    while any(buckets.values()):
        for category in categories:
            if buckets[category]:
                ordered.append(buckets[category].pop())
                if len(ordered) >= MAX_PRIORITY_POIS_PER_DISTRICT:
                    return ordered
    return ordered


def priority_bbox(location, radius_meters=POI_SEARCH_RADIUS_METERS):
    latitude = float(location["latitude"])
    longitude = float(location["longitude"])
    latitude_delta = radius_meters / 111_320
    longitude_delta = radius_meters / (111_320 * max(math.cos(math.radians(latitude)), 0.1))
    return (
        longitude - longitude_delta,
        latitude - latitude_delta,
        longitude + longitude_delta,
        latitude + latitude_delta,
    )


def write_json_atomic(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = path.with_suffix(path.suffix + ".tmp")
    temporary_path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    for attempt in range(5):
        try:
            temporary_path.replace(path)
            return
        except PermissionError:
            if attempt == 4:
                raise
            time.sleep(0.2 * (attempt + 1))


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


def collect_district_images(
    session,
    city,
    district,
    geometry,
    target,
    metadata,
    known_ids,
    priority_locations,
):
    collected = [
        item for item in metadata
        if (
            item.get("city") == city
            and item.get("district") == district
            and item.get("sampling_category") in PRIORITY_CATEGORIES
        )
    ]
    if len(collected) >= target:
        return 0

    locations = priority_location_order(priority_locations, f"{city}|{district}")
    downloaded = 0
    for location in locations:
        if len(collected) >= target:
            break
        west, south, east, north = priority_bbox(location)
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
        # Düzce'de Mapillary kareleri ağırlıklı araç çekimi olduğundan yaya
        # kareleri öne alınır, yoksa araç çekimleri de kabul edilir.
        items = sorted(
            response.json().get("data", []),
            key=lambda item: item.get("on_foot") is not True,
        )
        for item in items:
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
                "sampling_category": location["category"],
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

    print(
        f"{district}, {city}: {len(collected)} priority public-access images available "
        f"(target {target})"
    )
    return downloaded


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--per-district",
        type=int,
        default=20,
        help="Target priority public-access images per district (default: 20)",
    )
    args = parser.parse_args()
    if args.per_district < 1:
        parser.error("--per-district must be at least 1")

    load_dotenv(PROJECT_ROOT / ".env")
    token = os.getenv("MAPILLARY_ACCESS_TOKEN") or os.getenv("MAPILLARY_API_TOKEN")
    if not token:
        raise RuntimeError("Set MAPILLARY_ACCESS_TOKEN in the project .env file")

    geodata_session = requests.Session()
    geodata_session.headers.update({
        "User-Agent": "DuzceAccessibilityResearch/1.0 (public-space imagery sampler)",
    })
    mapillary_session = requests.Session()
    mapillary_session.headers.update({
        "Authorization": f"OAuth {token}",
        "User-Agent": "DuzceAccessibilityResearch/1.0",
    })
    IMAGE_DIR.mkdir(parents=True, exist_ok=True)

    boundaries = load_boundaries(geodata_session)
    metadata = load_metadata(METADATA_PATH)
    known_ids = {
        str(item.get("id"))
        for path in (PROJECT_ROOT / "data" / "ground_truth_150" / "metadata.json", METADATA_PATH)
        for item in load_metadata(path)
        if isinstance(item, dict) and item.get("id") is not None
    }

    total_downloaded = 0
    for index, (city, district) in enumerate(DISTRICTS):
        if index:
            time.sleep(1.1)
        geometry = boundaries[f"{city}|{district}"]
        priority_locations = fetch_osm_access_points(geodata_session, geometry)
        priority_locations.extend(load_report_hotspots(AUTH_DB_PATH, geometry))
        category_counts = {
            category: sum(item["category"] == category for item in priority_locations)
            for category in sorted(PRIORITY_CATEGORIES)
        }
        print(f"{district}: public access point counts {category_counts}")
        total_downloaded += collect_district_images(
            mapillary_session,
            city,
            district,
            geometry,
            args.per_district,
            metadata,
            known_ids,
            priority_locations,
        )
    print(f"Downloaded {total_downloaded} new images into {IMAGE_DIR}")
    print("Mapillary imagery attribution: Mapillary contributors")


if __name__ == "__main__":
    main()
