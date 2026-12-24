import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts.fetch_expanded_coverage import DISTRICTS, iter_bbox_tiles, point_in_geometry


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
