import sys
import sqlite3
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts.fetch_expanded_coverage import (
    DISTRICTS,
    RECENT_CAPTURE_CUTOFF_MS,
    classify_osm_location,
    collect_district_images,
    fetch_osm_access_points,
    iter_bbox_tiles,
    load_report_hotspots,
    point_in_geometry,
    priority_bbox,
    priority_location_order,
)


RECENT_CAPTURED_AT = RECENT_CAPTURE_CUTOFF_MS + 198 * 86_400_000  # 2025-07-18


def test_osm_classification_prioritizes_therapy_crossings_and_accessible_facilities():
    assert classify_osm_location({"healthcare": "physiotherapy"}) == "health"
    assert classify_osm_location({"healthcare": "occupational_therapist"}) == "health"
    assert classify_osm_location({"leisure": "sports_centre", "wheelchair": "yes"}) == "accessible_facilities"
    assert classify_osm_location({"amenity": "swimming_pool", "wheelchair": "designated"}) == "accessible_facilities"
    assert classify_osm_location({"highway": "crossing"}) == "crossings"
    assert classify_osm_location({"footway": "crossing"}) == "crossings"
    assert classify_osm_location({"amenity": "school", "name": "Engelsiz Yaşam Okulu"}) == "social"
    assert classify_osm_location({"amenity": "school", "name": "Atatürk Ortaokulu"}) == "schools"
    assert classify_osm_location({"amenity": "kindergarten"}) == "schools"
    assert classify_osm_location({"amenity": "place_of_worship"}) == "worship"
    assert classify_osm_location({"building": "mosque"}) == "worship"
    assert classify_osm_location({"amenity": "marketplace"}) == "shopping"
    assert classify_osm_location({"shop": "supermarket"}) == "shopping"
    assert classify_osm_location({"leisure": "playground"}) == "sport"
    assert classify_osm_location({"leisure": "sports_centre"}) == "sport"
    assert classify_osm_location({"leisure": "sports_centre", "wheelchair": "yes"}) == "accessible_facilities"
    assert classify_osm_location({"amenity": "cafe", "name": "Kahve Durağı"}) is None


def test_expanded_coverage_targets_only_duzce_districts():
    assert len(DISTRICTS) == 8
    assert {city for city, _ in DISTRICTS} == {"Düzce"}


def test_mapillary_bbox_tiles_stay_below_area_limit_and_cover_boundary_bbox():
    geometry = {
        "type": "Polygon",
        "coordinates": [[
            [30.0, 40.0],
            [30.2, 40.0],
            [30.2, 40.2],
            [30.0, 40.2],
            [30.0, 40.0],
        ]],
    }

    tiles = list(iter_bbox_tiles(geometry))

    assert tiles
    assert all((east - west) * (north - south) < 0.01 for west, south, east, north in tiles)
    assert round(sum((east - west) * (north - south) for west, south, east, north in tiles), 6) == 0.04


def test_point_in_geometry_respects_multipolygons_and_holes():
    geometry = {
        "type": "MultiPolygon",
        "coordinates": [
            [[
                [30.0, 40.0],
                [31.0, 40.0],
                [31.0, 41.0],
                [30.0, 41.0],
                [30.0, 40.0],
            ], [
                [30.4, 40.4],
                [30.6, 40.4],
                [30.6, 40.6],
                [30.4, 40.6],
                [30.4, 40.4],
            ]],
            [[
                [32.0, 40.0],
                [33.0, 40.0],
                [33.0, 41.0],
                [32.0, 41.0],
                [32.0, 40.0],
            ]],
        ],
    }

    assert point_in_geometry(30.2, 40.2, geometry)
    assert not point_in_geometry(30.5, 40.5, geometry)
    assert point_in_geometry(32.5, 40.5, geometry)
    assert not point_in_geometry(34.0, 40.5, geometry)


def test_osm_access_points_include_public_routes_and_skip_outside_results():
    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return {"elements": [
                {"lat": 40.04, "lon": 30.04, "tags": {"highway": "bus_stop"}},
                {
                    "center": {"lat": 40.06, "lon": 30.06},
                    "tags": {"amenity": "hospital"},
                },
                {"lat": 40.08, "lon": 30.08, "tags": {"leisure": "park"}},
                {"lat": 40.09, "lon": 30.09, "tags": {"office": "government"}},
                {"lat": 41.5, "lon": 31.5, "tags": {"highway": "bus_stop"}},
            ]}

    class Session:
        def post(self, url, data, timeout):
            assert "nwr[" in data["data"]
            return Response()

    geometry = {
        "type": "Polygon",
        "coordinates": [[
            [30.0, 40.0],
            [31.0, 40.0],
            [31.0, 41.0],
            [30.0, 41.0],
            [30.0, 40.0],
        ]],
    }

    locations = fetch_osm_access_points(Session(), geometry)

    assert {location["category"] for location in locations} == {
        "transit", "health", "parks", "public_services",
    }
    assert all(point_in_geometry(item["longitude"], item["latitude"], geometry) for item in locations)


def test_osm_access_points_include_disability_related_priorities():
    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return {"elements": [
                {"lat": 40.04, "lon": 30.04, "tags": {"amenity": "social_facility", "social_facility": "group_home"}},
                {"lat": 40.05, "lon": 30.05, "tags": {"amenity": "toilets", "wheelchair": "yes"}},
                {"lat": 40.06, "lon": 30.06, "tags": {"amenity": "parking", "capacity:disabled": "2"}},
                {"lat": 40.07, "lon": 30.07, "tags": {"office": "association", "name": "Düzce Engelliler Derneği"}},
                {"lat": 40.08, "lon": 30.08, "tags": {"amenity": "university"}},
                {"lat": 40.09, "lon": 30.09, "tags": {"amenity": "toilets"}},
                {"lat": 40.10, "lon": 30.10, "tags": {"amenity": "parking"}},
                {"lat": 40.11, "lon": 30.11, "tags": {"amenity": "school", "name": "Atatürk Ortaokulu"}},
            ]}

    class Session:
        def post(self, url, data, timeout):
            assert "social_facility" in data["data"]
            assert "capacity:disabled" in data["data"]
            return Response()

    geometry = {
        "type": "Polygon",
        "coordinates": [[
            [30.0, 40.0],
            [31.0, 40.0],
            [31.0, 41.0],
            [30.0, 41.0],
            [30.0, 40.0],
        ]],
    }

    locations = fetch_osm_access_points(Session(), geometry)

    assert sorted(location["category"] for location in locations) == [
        "accessible_facilities",
        "accessible_facilities",
        "public_services",
        "schools",
        "social",
        "social",
    ]


def test_report_hotspots_require_three_reports_and_use_grid_centers(tmp_path):
    database = tmp_path / "reports.sqlite3"
    with sqlite3.connect(database) as connection:
        connection.execute(
            "CREATE TABLE citizen_reports (latitude REAL, longitude REAL, status TEXT)"
        )
        connection.executemany(
            "INSERT INTO citizen_reports VALUES (?, ?, ?)",
            [
                (40.041, 30.041, "new"),
                (40.042, 30.042, "under_review"),
                (40.043, 30.043, "work_order_created"),
                (40.051, 30.051, "new"),
                (40.052, 30.052, "rejected"),
            ],
        )
    geometry = {
        "type": "Polygon",
        "coordinates": [[
            [30.0, 40.0],
            [31.0, 40.0],
            [31.0, 41.0],
            [30.0, 41.0],
            [30.0, 40.0],
        ]],
    }

    hotspots = load_report_hotspots(database, geometry)

    assert hotspots == [{
        "longitude": 30.0425,
        "latitude": 40.0425,
        "category": "report_hotspots",
    }]


def test_priority_location_order_balances_categories_and_bounds_queries():
    locations = [
        {"longitude": 30.01 + index * 0.001, "latitude": 40.01, "category": "transit"}
        for index in range(4)
    ] + [{"longitude": 30.05, "latitude": 40.05, "category": "health"}]

    ordered = priority_location_order(locations, "Düzce|Merkez")
    west, south, east, north = priority_bbox(ordered[0])

    assert {ordered[0]["category"], ordered[1]["category"]} == {"transit", "health"}
    assert 0 < (east - west) * (north - south) < 0.01


def test_district_collection_prefers_on_foot_and_accepts_vehicle_fallback(monkeypatch, tmp_path):
    class Response:
        def __init__(self, items):
            self.items = items

        def raise_for_status(self):
            pass

        def json(self):
            return {"data": self.items}

    class Session:
        def __init__(self, items):
            self.items = items

        def get(self, url, params, timeout):
            return Response(self.items)

    geometry = {
        "type": "Polygon",
        "coordinates": [[
            [30.0, 40.0],
            [30.08, 40.0],
            [30.08, 40.08],
            [30.0, 40.08],
            [30.0, 40.0],
        ]],
    }
    project_root = tmp_path
    image_dir = project_root / "data" / "expanded_coverage" / "images"
    metadata_path = project_root / "data" / "expanded_coverage" / "metadata.json"

    def save_download(url, path):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"image")

    monkeypatch.setattr("scripts.fetch_expanded_coverage.PROJECT_ROOT", project_root)
    monkeypatch.setattr("scripts.fetch_expanded_coverage.IMAGE_DIR", image_dir)
    monkeypatch.setattr("scripts.fetch_expanded_coverage.METADATA_PATH", metadata_path)
    monkeypatch.setattr(
        "scripts.fetch_expanded_coverage.download_thumbnail",
        save_download,
    )
    monkeypatch.setattr("scripts.fetch_expanded_coverage.time.sleep", lambda _: None)
    point = {"type": "Point", "coordinates": [30.04, 40.04]}
    vehicle = {
        "id": "vehicle",
        "geometry": point,
        "thumb_1024_url": "https://example.test/vehicle.jpg",
        "captured_at": RECENT_CAPTURED_AT,
        "on_foot": False,
    }
    unknown = {
        "id": "unknown",
        "geometry": point,
        "thumb_1024_url": "https://example.test/unknown.jpg",
        "captured_at": RECENT_CAPTURED_AT,
    }
    pedestrian = {
        "id": "pedestrian",
        "geometry": point,
        "thumb_1024_url": "https://example.test/pedestrian.jpg",
        "captured_at": RECENT_CAPTURED_AT,
        "on_foot": True,
    }
    priority_locations = [{
        "longitude": 30.04,
        "latitude": 40.04,
        "category": "transit",
    }]

    # Yaya çekimi varsa öne alınır.
    metadata = [{
        "city": "Düzce",
        "district": "Merkez",
        "id": "old-vehicle",
        "on_foot": False,
    }]
    downloaded = collect_district_images(
        Session([vehicle, unknown, pedestrian]),
        "Düzce",
        "Merkez",
        geometry,
        target=1,
        metadata=metadata,
        known_ids={"old-vehicle"},
        priority_locations=priority_locations,
    )

    assert downloaded == 1
    assert [item["id"] for item in metadata] == ["old-vehicle", "pedestrian"]
    assert metadata[-1]["on_foot"] is True
    assert metadata[-1]["sampling_category"] == "transit"

    # Düzce'de olduğu gibi yaya çekimi yoksa araç çekimi kabul edilir.
    metadata = [{
        "city": "Düzce",
        "district": "Merkez",
        "id": "old-vehicle",
        "on_foot": False,
    }]
    downloaded = collect_district_images(
        Session([vehicle, unknown]),
        "Düzce",
        "Merkez",
        geometry,
        target=1,
        metadata=metadata,
        known_ids={"old-vehicle"},
        priority_locations=priority_locations,
    )

    assert downloaded == 1
    assert [item["id"] for item in metadata] == ["old-vehicle", "vehicle"]
    assert metadata[-1]["on_foot"] is False
    assert metadata[-1]["sampling_category"] == "transit"


def test_district_collection_uses_full_limit_radius_filter_and_spacing(monkeypatch, tmp_path):
    requests_seen = []

    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            def frame(frame_id, longitude, latitude):
                return {
                    "id": frame_id,
                    "geometry": {"type": "Point", "coordinates": [longitude, latitude]},
                    "thumb_1024_url": f"https://example.test/{frame_id}.jpg",
                    "captured_at": RECENT_CAPTURED_AT,
                    "on_foot": False,
                }

            return {"data": [
                frame("far", 30.045, 40.045),
                frame("near-a", 30.0402, 40.0402),
                frame("near-b", 30.04025, 40.04025),
                frame("near-existing", 30.0406, 40.0406),
            ]}

    class Session:
        def get(self, url, params, timeout):
            requests_seen.append(dict(params))
            return Response()

    geometry = {
        "type": "Polygon",
        "coordinates": [[
            [30.0, 40.0],
            [30.08, 40.0],
            [30.08, 40.08],
            [30.0, 40.08],
            [30.0, 40.0],
        ]],
    }
    project_root = tmp_path
    image_dir = project_root / "data" / "expanded_coverage" / "images"
    metadata_path = project_root / "data" / "expanded_coverage" / "metadata.json"

    def save_download(url, path):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"image")

    monkeypatch.setattr("scripts.fetch_expanded_coverage.PROJECT_ROOT", project_root)
    monkeypatch.setattr("scripts.fetch_expanded_coverage.IMAGE_DIR", image_dir)
    monkeypatch.setattr("scripts.fetch_expanded_coverage.METADATA_PATH", metadata_path)
    monkeypatch.setattr("scripts.fetch_expanded_coverage.download_thumbnail", save_download)
    monkeypatch.setattr("scripts.fetch_expanded_coverage.time.sleep", lambda _: None)

    metadata = [{
        "id": "existing",
        "city": "Düzce",
        "district": "Merkez",
        "sampling_category": "transit",
        "geometry": {"type": "Point", "coordinates": [30.0406, 40.0406]},
    }]
    downloaded = collect_district_images(
        Session(),
        "Düzce",
        "Merkez",
        geometry,
        target=10,
        metadata=metadata,
        known_ids={"existing"},
        priority_locations=[{"longitude": 30.04, "latitude": 40.04, "category": "transit"}],
    )

    assert downloaded == 1
    assert [item["id"] for item in metadata] == ["existing", "near-a"]
    assert requests_seen[0]["limit"] == 2000
    assert "near-b" not in {item["id"] for item in metadata}
    assert "far" not in {item["id"] for item in metadata}
    assert "near-existing" not in {item["id"] for item in metadata}


def test_district_collection_skips_old_or_undated_frames_and_prefers_newest(monkeypatch, tmp_path):
    class Response:
        def __init__(self, items):
            self.items = items

        def raise_for_status(self):
            pass

        def json(self):
            return {"data": self.items}

    class Session:
        def __init__(self, items):
            self.items = items

        def get(self, url, params, timeout):
            return Response(self.items)

    geometry = {
        "type": "Polygon",
        "coordinates": [[
            [30.0, 40.0],
            [30.08, 40.0],
            [30.08, 40.08],
            [30.0, 40.08],
            [30.0, 40.0],
        ]],
    }
    project_root = tmp_path
    image_dir = project_root / "data" / "expanded_coverage" / "images"
    metadata_path = project_root / "data" / "expanded_coverage" / "metadata.json"

    def save_download(url, path):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"image")

    monkeypatch.setattr("scripts.fetch_expanded_coverage.PROJECT_ROOT", project_root)
    monkeypatch.setattr("scripts.fetch_expanded_coverage.IMAGE_DIR", image_dir)
    monkeypatch.setattr("scripts.fetch_expanded_coverage.METADATA_PATH", metadata_path)
    monkeypatch.setattr("scripts.fetch_expanded_coverage.download_thumbnail", save_download)
    monkeypatch.setattr("scripts.fetch_expanded_coverage.time.sleep", lambda _: None)
    location = [{"longitude": 30.04, "latitude": 40.04, "category": "transit"}]

    def frame(frame_id, longitude, latitude, captured_at=None, on_foot=False):
        item = {
            "id": frame_id,
            "geometry": {"type": "Point", "coordinates": [longitude, latitude]},
            "thumb_1024_url": f"https://example.test/{frame_id}.jpg",
            "on_foot": on_foot,
        }
        if captured_at is not None:
            item["captured_at"] = captured_at
        return item

    new_year_captured = RECENT_CAPTURED_AT + 170 * 86_400_000
    metadata = []
    downloaded = collect_district_images(
        Session([
            frame("old-2019", 30.0401, 40.0401, 1552579027495, on_foot=True),
            frame("undated", 30.0402, 40.0402, on_foot=True),
            frame("recent-2025", 30.0401, 40.0401, RECENT_CAPTURED_AT + 3600000, on_foot=True),
            frame("target-2026", 30.0409, 40.0409, new_year_captured, on_foot=False),
        ]),
        "Düzce",
        "Merkez",
        geometry,
        target=1,
        metadata=metadata,
        known_ids=set(),
        priority_locations=location,
    )

    assert downloaded == 1
    assert [item["id"] for item in metadata] == ["target-2026"]
    assert metadata[0]["captured_at"] == new_year_captured

    metadata = []
    downloaded = collect_district_images(
        Session([
            frame("old-2019", 30.0401, 40.0401, 1552579027495, on_foot=True),
            frame("undated", 30.0402, 40.0402, on_foot=True),
        ]),
        "Düzce",
        "Merkez",
        geometry,
        target=5,
        metadata=metadata,
        known_ids=set(),
        priority_locations=location,
    )

    assert downloaded == 0
    assert metadata == []


def test_district_collection_poi_radius_controls_distance_filter(monkeypatch, tmp_path):
    requests_seen = []

    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return {"data": [{
                "id": "mid",
                "geometry": {"type": "Point", "coordinates": [30.042, 40.042]},
                "thumb_1024_url": "https://example.test/mid.jpg",
                "captured_at": RECENT_CAPTURED_AT,
                "on_foot": False,
            }]}

    class Session:
        def get(self, url, params, timeout):
            requests_seen.append(dict(params))
            return Response()

    geometry = {
        "type": "Polygon",
        "coordinates": [[
            [30.0, 40.0],
            [30.08, 40.0],
            [30.08, 40.08],
            [30.0, 40.08],
            [30.0, 40.0],
        ]],
    }
    project_root = tmp_path
    monkeypatch.setattr("scripts.fetch_expanded_coverage.PROJECT_ROOT", project_root)
    monkeypatch.setattr(
        "scripts.fetch_expanded_coverage.IMAGE_DIR",
        project_root / "data" / "expanded_coverage" / "images",
    )
    monkeypatch.setattr(
        "scripts.fetch_expanded_coverage.METADATA_PATH",
        project_root / "data" / "expanded_coverage" / "metadata.json",
    )

    def save_download(url, path):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"image")

    monkeypatch.setattr("scripts.fetch_expanded_coverage.download_thumbnail", save_download)
    monkeypatch.setattr("scripts.fetch_expanded_coverage.time.sleep", lambda _: None)
    location = [{"longitude": 30.04, "latitude": 40.04, "category": "transit"}]

    metadata = []
    downloaded = collect_district_images(
        Session(), "Düzce", "Merkez", geometry, target=1,
        metadata=metadata, known_ids=set(), priority_locations=location,
    )
    assert downloaded == 0

    metadata = []
    downloaded = collect_district_images(
        Session(), "Düzce", "Merkez", geometry, target=1,
        metadata=metadata, known_ids=set(), priority_locations=location,
        poi_radius_meters=300,
    )
    assert downloaded == 1
    assert [item["id"] for item in metadata] == ["mid"]
    assert len(requests_seen) == 2
