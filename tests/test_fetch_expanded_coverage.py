import sys
import sqlite3
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts.fetch_expanded_coverage import (
    DISTRICTS,
    collect_district_images,
    fetch_osm_access_points,
    iter_bbox_tiles,
    load_report_hotspots,
    point_in_geometry,
    priority_bbox,
    priority_location_order,
)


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
        "on_foot": False,
    }
    unknown = {
        "id": "unknown",
        "geometry": point,
        "thumb_1024_url": "https://example.test/unknown.jpg",
    }
    pedestrian = {
        "id": "pedestrian",
        "geometry": point,
        "thumb_1024_url": "https://example.test/pedestrian.jpg",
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
