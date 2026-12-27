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
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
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
MAPILLARY_RESULT_LIMIT = 2000
RECENT_CAPTURE_CUTOFF = "2025-01-01"


def capture_cutoff_ms(date_text):
    moment = datetime.strptime(date_text, "%Y-%m-%d").replace(
        tzinfo=timezone(timedelta(hours=3))
    )
    return int(moment.timestamp() * 1000)


RECENT_CAPTURE_CUTOFF_MS = capture_cutoff_ms(RECENT_CAPTURE_CUTOFF)
MAX_IMAGES_PER_LOCATION = 12
MIN_FRAME_SPACING_METERS = 25.0
SPACING_GRID_DEGREES = 0.0005
DOWNLOAD_WORKERS = 6
POI_SEARCH_RADIUS_METERS = 150
MAX_PRIORITY_POIS_PER_DISTRICT = 1200
HOTSPOT_CELL_DEGREES = 0.005
MIN_REPORTS_PER_HOTSPOT = 3
AUTH_DB_PATH = PROJECT_ROOT / "results" / "accessibility_users.sqlite3"
THERAPY_HEALTHCARE_VALUES = {
    "physiotherapy",
    "physiotherapist",
    "occupational_therapist",
    "speech_therapist",
    "audiologist",
    "prosthetics",
    "orthotics",
}
PRIORITY_CATEGORIES = {
    "transit",
    "health",
    "social",
    "parks",
    "public_services",
    "accessible_facilities",
    "crossings",
    "schools",
    "worship",
    "shopping",
    "sport",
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
        or tags.get("healthcare") in THERAPY_HEALTHCARE_VALUES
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
    ) or (
        tags.get("leisure") == "sports_centre"
        and tags.get("wheelchair") in {"yes", "designated"}
    ) or (
        tags.get("amenity") == "swimming_pool"
        and tags.get("wheelchair") in {"yes", "designated"}
    ):
        return "accessible_facilities"
    if tags.get("highway") == "crossing" or tags.get("footway") == "crossing":
        return "crossings"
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
    if (
        tags.get("amenity") == "place_of_worship"
        or tags.get("building") == "mosque"
    ):
        return "worship"
    if tags.get("amenity") in {"school", "kindergarten"}:
        return "schools"
    if (
        tags.get("amenity") == "marketplace"
        or tags.get("shop") in {"supermarket", "mall", "department_store"}
    ):
        return "shopping"
    if tags.get("leisure") in {"sports_centre", "fitness_centre", "playground"}:
        return "sport"
    if has_disability_name(tags):
        return "social"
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
      nwr["healthcare"~"hospital|clinic|doctor|rehabilitation|physiotherapy|physiotherapist|occupational_therapist|speech_therapist|audiologist|prosthetics|orthotics"]({bbox});
      nwr["amenity"="doctors"]["healthcare:speciality"~"rehabilitation|physiotherapy|orthopedics|neurology",i]({bbox});
      nwr["social_facility"]({bbox});
      nwr["office"="government"]({bbox});
      nwr["amenity"="toilets"]["wheelchair"~"yes|designated"]({bbox});
      nwr["amenity"="parking"]["wheelchair"~"yes|designated"]({bbox});
      nwr["amenity"="parking"]["capacity:disabled"]({bbox});
      nwr["leisure"="sports_centre"]["wheelchair"~"yes|designated"]({bbox});
      nwr["amenity"="swimming_pool"]["wheelchair"~"yes|designated"]({bbox});
      nwr["office"="association"]["name"~"engelli|engelsiz|rehabilitasyon|özel eğitim|otizm|işitme|görme",i]({bbox});
      nwr["amenity"="school"]["name"~"engelli|engelsiz|rehabilitasyon|özel eğitim|otizm|işitme|görme",i]({bbox});
      nwr["amenity"~"school|kindergarten"]({bbox});
      nwr["amenity"="place_of_worship"]({bbox});
      nwr["building"="mosque"]({bbox});
      nwr["amenity"="marketplace"]({bbox});
      nwr["shop"~"supermarket|mall|department_store"]({bbox});
      nwr["leisure"~"sports_centre|fitness_centre|playground"]({bbox});
      nwr["highway"="crossing"]({bbox});
      nwr["footway"="crossing"]({bbox});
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


def download_thumbnail_many(pairs):
    pending = [
        (url, path)
        for url, path in pairs
        if not (path.is_file() and path.stat().st_size)
    ]
    if not pending:
        return

    def download(pair):
        url, path = pair
        try:
            download_thumbnail(url, path)
        except Exception as error:  # noqa: BLE001 - tek karelik hata toplamayı durdurmaz
            print(f"Download failed for {path.name}: {error}", flush=True)

    if len(pending) == 1 or DOWNLOAD_WORKERS <= 1:
        for pair in pending:
            download(pair)
        return
    with ThreadPoolExecutor(max_workers=DOWNLOAD_WORKERS) as executor:
        list(executor.map(download, pending))


def haversine_meters(latitude_a, longitude_a, latitude_b, longitude_b):
    radius = 6_371_000.0
    phi_a = math.radians(latitude_a)
    phi_b = math.radians(latitude_b)
    delta_phi = phi_b - phi_a
    delta_lambda = math.radians(longitude_b - longitude_a)
    value = (
        math.sin(delta_phi / 2) ** 2
        + math.cos(phi_a) * math.cos(phi_b) * math.sin(delta_lambda / 2) ** 2
    )
    return 2 * radius * math.asin(math.sqrt(value))


def spacing_cell(longitude, latitude):
    return (
        math.floor(longitude / SPACING_GRID_DEGREES),
        math.floor(latitude / SPACING_GRID_DEGREES),
    )


def add_spacing_point(spacing_cells, longitude, latitude):
    spacing_cells.setdefault(spacing_cell(longitude, latitude), []).append((longitude, latitude))


def is_spaced_enough(spacing_cells, longitude, latitude):
    cell_x, cell_y = spacing_cell(longitude, latitude)
    for offset_x in (-1, 0, 1):
        for offset_y in (-1, 0, 1):
            for other_longitude, other_latitude in spacing_cells.get(
                (cell_x + offset_x, cell_y + offset_y), ()
            ):
                if haversine_meters(
                    latitude, longitude, other_latitude, other_longitude
                ) < MIN_FRAME_SPACING_METERS:
                    return False
    return True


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
    min_capture_ms=RECENT_CAPTURE_CUTOFF_MS,
    poi_radius_meters=POI_SEARCH_RADIUS_METERS,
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

    # Mevcut karelere MIN_FRAME_SPACING_METERS'ten yakın yeni kare eklenmez;
    # böylece aynı sokaktan art arda çekilmiş benzer kareler birikmez.
    spacing_cells = {}
    for item in metadata:
        if item.get("city") != city or item.get("district") != district:
            continue
        item_geometry = item.get("geometry")
        point = item_geometry.get("coordinates") if isinstance(item_geometry, dict) else None
        if (
            isinstance(point, list)
            and len(point) == 2
            and all(isinstance(value, (int, float)) for value in point)
        ):
            add_spacing_point(spacing_cells, point[0], point[1])

    locations = priority_location_order(priority_locations, f"{city}|{district}")
    downloaded = 0
    for location in locations:
        if len(collected) >= target:
            break
        west, south, east, north = priority_bbox(location, poi_radius_meters)
        if (east - west) * (north - south) >= 0.01:
            raise ValueError("Mapillary bounding-box area must be smaller than 0.01 square degrees")

        params = {
            "bbox": f"{west:.6f},{south:.6f},{east:.6f},{north:.6f}",
            "fields": "id,geometry,thumb_1024_url,compass_angle,captured_at,on_foot",
            "limit": MAPILLARY_RESULT_LIMIT,
        }
        for attempt in range(4):
            try:
                response = session.get(MAPILLARY_IMAGES_URL, params=params, timeout=45)
            except requests.RequestException:
                if attempt == 3:
                    raise
                time.sleep(2 + attempt * 3)
                continue
            if getattr(response, "status_code", 200) != 429 or attempt == 3:
                break
            time.sleep(5)
        response.raise_for_status()
        candidates = []
        for item in response.json().get("data", []):
            image_id = str(item.get("id", ""))
            item_geometry = item.get("geometry")
            point = item_geometry.get("coordinates") if isinstance(item_geometry, dict) else None
            thumb_url = item.get("thumb_1024_url")
            captured_at = item.get("captured_at")
            if (
                not image_id
                or image_id in known_ids
                or not isinstance(point, list)
                or len(point) != 2
                or not thumb_url
                or not isinstance(captured_at, (int, float))
                or int(captured_at) < min_capture_ms
                or not point_in_geometry(point[0], point[1], geometry)
            ):
                continue
            distance = haversine_meters(
                location["latitude"], location["longitude"], point[1], point[0]
            )
            if distance > poi_radius_meters:
                continue
            candidates.append((item.get("on_foot") is not True, distance, image_id, item, point))
        # En güncel çekim günü önce gelir; aynı gün içinde yaya çekimleri
        # öne alınır, sonra konuma en yakın adaylar gelir.
        candidates.sort(
            key=lambda candidate: (
                -(int(candidate[3]["captured_at"]) // 86_400_000),
                candidate[0],
                candidate[1],
            )
        )

        accepted = []
        for _, distance, image_id, item, point in candidates:
            if len(collected) + len(accepted) >= target:
                break
            if len(accepted) >= MAX_IMAGES_PER_LOCATION:
                break
            if not is_spaced_enough(spacing_cells, point[0], point[1]):
                continue
            add_spacing_point(spacing_cells, point[0], point[1])
            accepted.append((image_id, item, point))
        if not accepted:
            time.sleep(0.1)
            continue

        image_paths = [
            IMAGE_DIR / f"{slugify(city)}-{slugify(district)}-{image_id}.jpg"
            for image_id, _, _ in accepted
        ]
        download_thumbnail_many([
            (item["thumb_1024_url"], image_path)
            for (_, item, _), image_path in zip(accepted, image_paths)
        ])
        for (image_id, item, point), image_path in zip(accepted, image_paths):
            if image_id in known_ids or not image_path.is_file():
                continue
            entry = {
                "id": image_id,
                "city": city,
                "district": district,
                "filepath": image_path.relative_to(PROJECT_ROOT).as_posix(),
                "geometry": item["geometry"],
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
        write_json_atomic(METADATA_PATH, metadata)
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
    parser.add_argument(
        "--since",
        default=RECENT_CAPTURE_CUTOFF,
        help="Only keep frames captured on or after this date, YYYY-MM-DD (default: 2025-01-01)",
    )
    parser.add_argument(
        "--replace",
        action="store_true",
        help="Archive the current metadata file and rebuild it from recent frames only",
    )
    parser.add_argument(
        "--poi-cache-dir",
        type=Path,
        default=None,
        help="Directory that caches per-district OSM access points as pois-<district>.json",
    )
    parser.add_argument(
        "--poi-radius",
        type=float,
        default=POI_SEARCH_RADIUS_METERS,
        help="Search radius in meters around each public access point (default: 150)",
    )
    args = parser.parse_args()
    if args.per_district < 1:
        parser.error("--per-district must be at least 1")
    if args.poi_radius <= 0:
        parser.error("--poi-radius must be positive")
    min_capture_ms = capture_cutoff_ms(args.since)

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
    if args.replace and metadata:
        archive_path = METADATA_PATH.with_name(f"metadata_before_{args.since}.json")
        if not archive_path.exists():
            archive_path.write_bytes(METADATA_PATH.read_bytes())
            print(f"Archived previous metadata to {archive_path}", flush=True)
        metadata = []
        write_json_atomic(METADATA_PATH, metadata)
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
        cache_path = args.poi_cache_dir / f"pois-{district}.json" if args.poi_cache_dir else None
        if cache_path and cache_path.exists():
            priority_locations = json.loads(cache_path.read_text(encoding="utf-8"))
        else:
            priority_locations = fetch_osm_access_points(geodata_session, geometry)
            if cache_path:
                cache_path.parent.mkdir(parents=True, exist_ok=True)
                write_json_atomic(cache_path, priority_locations)
        priority_locations.extend(load_report_hotspots(AUTH_DB_PATH, geometry))
        category_counts = {
            category: sum(item["category"] == category for item in priority_locations)
            for category in sorted(PRIORITY_CATEGORIES)
        }
        print(f"{district}: public access point counts {category_counts}", flush=True)
        total_downloaded += collect_district_images(
            mapillary_session,
            city,
            district,
            geometry,
            args.per_district,
            metadata,
            known_ids,
            priority_locations,
            min_capture_ms=min_capture_ms,
            poi_radius_meters=args.poi_radius,
        )
    print(f"Downloaded {total_downloaded} new images into {IMAGE_DIR}")
    print("Mapillary imagery attribution: Mapillary contributors")


if __name__ == "__main__":
    main()
