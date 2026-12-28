import base64
import csv
import io
import json
import os
import sqlite3
import sys
import time
from pathlib import Path
from types import SimpleNamespace
import pytest
from fastapi import HTTPException


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.main import (
    ACCESSIBILITY_IMPACTS,
    app,
    build_review_summary,
    build_csv_content,
    build_report_rows,
    load_records,
    review,
    ReviewRequest,
    LoginRequest,
)
import backend.main as backend_main


RECENT_CAPTURED_AT = 1752796800000  # 2025-07-18, Mapillary'de Düzce için bulunan en güncel çekim günü


def test_api_has_expected_routes():
    paths = {route.path for route in app.routes}
    assert "/api/meta" in paths
    assert "/api/images" in paths
    assert "/api/detections" in paths
    assert "/api/infer" in paths
    assert "/api/infer/region" in paths
    assert "/api/export/csv" in paths
    assert "/api/export/json" in paths
    assert "/api/report/approved" in paths
    assert "/api/review/summary" in paths
    assert "/api/overview" in paths
    assert "/api/model-metrics" in paths
    assert "/api/infer/reset" in paths
    assert "/api/explain/{detection_id}" not in paths
    assert "/api/geo-images" in paths
    assert "/api/thumbnail" in paths
    assert "/api/districts" in paths
    assert "/api/auth/login" in paths
    assert "/api/users" in paths
    assert "/api/citizen-reports" in paths
    assert "/api/citizen-reports/nearby" in paths
    assert "/api/citizen-reports/track/{code}" in paths
    assert "/api/citizen-reports/{report_id}/photo" in paths
    assert "/api/citizen-reports/{report_id}/work-orders" in paths
    assert "/api/detections/{detection_id}/work-orders" in paths
    assert "/api/work-orders" in paths
    assert "/api/work-orders/export.csv" in paths
    assert "/api/work-orders/{work_order_id}" in paths
    assert "/api/work-orders/{work_order_id}/verification" in paths
    assert "/api/places/search" in paths
    assert "/api/places/photo" in paths


def test_accessibility_impact_for_four_classes():
    assert ACCESSIBILITY_IMPACTS == {
        0: "info",
        1: "high",
        2: "high",
        3: "medium",
    }


def test_filter_detections_applies_confidence_class_impact_and_review_filters():
    detections = [
        {"id": "approved-obstacle", "class_id": 2, "class_name": "obstacle", "confidence": 0.9},
        {"id": "low-confidence", "class_id": 2, "class_name": "obstacle", "confidence": 0.4},
        {"id": "other-class", "class_id": 3, "class_name": "surface_problem", "confidence": 0.9},
        {"id": "pending-obstacle", "class_id": 2, "class_name": "obstacle", "confidence": 0.9},
    ]
    statuses = {
        "approved-obstacle": {"status": "approved"},
        "low-confidence": {"status": "approved"},
        "other-class": {"status": "approved"},
        "pending-obstacle": {"status": "pending"},
    }

    result = backend_main.filter_detections(
        detections,
        statuses,
        class_name="obstacle",
        confidence=0.8,
        review_status="approved",
        accessibility_impact="high",
    )

    assert [item["id"] for item in result] == ["approved-obstacle"]
    assert result[0]["accessibility_impact"] == "high"
    assert result[0]["review_status"] == "approved"


def test_loaded_records_have_four_class_schema():
    records = load_records()
    assert len(records) > 0
    for record in records:
        for detection in record["detections"]:
            assert detection["class_id"] in {0, 1, 2, 3}
            assert len(detection["bbox"]) == 4


def test_empty_frames_without_saved_inference_are_marked_unanalyzed():
    records = [
        {"image": "unlabeled.jpg", "detections": []},
        {"image": "reviewed-empty.jpg", "detections": [], "analysis_status": "analyzed"},
        {"image": "with-finding.jpg", "detections": [{"id": "finding"}]},
    ]

    updated = backend_main.mark_empty_frames_unanalyzed(records)

    assert updated[0]["analysis_status"] == "not_analyzed"
    assert updated[1]["analysis_status"] == "analyzed"
    assert "analysis_status" not in updated[2]


def test_csv_export_uses_one_filtered_detection_per_row_and_quotes_notes():
    record = {
        "image": "data/ground_truth_150/images/duzce_014.jpg",
        "city": "Düzce",
        "detections": [
            {
                "id": "detection-1",
                "class_id": 2,
                "class_name": "obstacle",
                "confidence": 0.84,
                "bbox": [10, 20, 50, 100],
            },
            {
                "id": "detection-2",
                "class_id": 1,
                "class_name": "missing_ramp",
                "confidence": 0.77,
                "bbox": [5, 10, 25, 30],
            },
        ],
    }
    statuses = {
        "detection-1": {
            "status": "approved",
            "field_note": "Kaldırımda, park etmiş araç",
        },
        "detection-2": {"status": "pending", "field_note": ""},
    }

    report_rows = build_report_rows(
        [record],
        statuses,
        class_name="obstacle",
        confidence=0.8,
        review_status="approved",
        image_sizes={record["image"]: (100, 200)},
    )
    assert len(report_rows) == 1
    assert report_rows[0]["bbox_xywh"] == [0.3, 0.3, 0.4, 0.4]
    assert report_rows[0]["accessibility_impact"] == "high"
    assert report_rows[0]["review_status"] == "approved"

    content = build_csv_content(
        [record],
        statuses,
        class_name="obstacle",
        confidence=0.8,
        review_status="approved",
        image_sizes={record["image"]: (100, 200)},
    )
    rows = list(csv.DictReader(io.StringIO(content)))

    assert len(rows) == 1
    assert rows[0]["record_id"] == "DET-0001"
    assert rows[0]["city"] == "Düzce"
    assert rows[0]["class_id"] == "2"
    assert rows[0]["class_name"] == "obstacle"
    assert rows[0]["confidence"] == "0.84"
    assert rows[0]["accessibility_impact"] == "high"
    assert rows[0]["bbox_xywh"] == "0.3000,0.3000,0.4000,0.4000"
    assert rows[0]["review_status"] == "approved"
    assert rows[0]["field_note"] == "Kaldırımda, park etmiş araç"


def test_review_summary_counts_statuses_and_reason_at_confidence_threshold():
    record = {
        "image": "data/ground_truth_150/images/sample.jpg",
        "detections": [
            {
                "id": "approved",
                "class_id": 2,
                "class_name": "obstacle",
                "confidence": 0.8,
                "bbox": [0, 0, 10, 10],
            },
            {
                "id": "false-positive",
                "class_id": 2,
                "class_name": "obstacle",
                "confidence": 0.4,
                "bbox": [0, 0, 10, 10],
            },
        ],
    }
    summary = build_review_summary(
        [record],
        {
            "approved": {"status": "approved"},
            "false-positive": {
                "status": "false_positive",
                "reason_code": "background_shadow",
            },
        },
        confidence=0.5,
    )

    assert summary["total"] == 1
    assert summary["approved"] == 1
    assert summary["false_positive"] == 0
    assert summary["by_class"]["obstacle"]["approved"] == 1
    assert summary["false_positive_reasons"]["background_shadow"] == 0


def test_false_positive_review_requires_a_reason_and_persists_it(monkeypatch, tmp_path):
    record = {
        "image": "data/ground_truth_150/images/sample.jpg",
        "detections": [{
            "id": "detection-1",
            "class_id": 2,
            "class_name": "obstacle",
            "confidence": 0.8,
            "bbox": [0, 0, 10, 10],
        }],
    }
    monkeypatch.setattr(backend_main, "load_records", lambda: [record])
    monkeypatch.setattr(backend_main, "STATUS_PATH", tmp_path / "review_status.json")

    monkeypatch.setattr(backend_main, "AUTH_DB_PATH", tmp_path / "users.sqlite3")
    user = {"id": 7, "username": "ayse", "role": "reviewer"}

    with pytest.raises(HTTPException) as error:
        review("detection-1", ReviewRequest(status="false_positive"), user=user)
    saved = review(
        "detection-1",
        ReviewRequest(status="false_positive", reason_code="misaligned_box"),
        user=user,
    )

    assert error.value.status_code == 400
    assert saved["reason_code"] == "misaligned_box"
    assert saved["reviewed_by"] == "ayse"
    assert backend_main.enrich_detection(
        record["detections"][0], backend_main.load_statuses()
    )["reviewed_by"] == "ayse"
    with sqlite3.connect(tmp_path / "users.sqlite3") as connection:
        assert connection.execute(
            "SELECT detection_id, status, username FROM review_events"
        ).fetchall() == [("detection-1", "false_positive", "ayse")]


def test_inference_saves_separate_results_and_can_restore_original(monkeypatch, tmp_path):
    image_dir = tmp_path / "data" / "ground_truth_150" / "images"
    image_dir.mkdir(parents=True)
    (image_dir / "sample.jpg").write_bytes(b"test image")
    weights = tmp_path / "best.pt"
    weights.write_bytes(b"test weights")
    original_detections = tmp_path / "detections.json"
    image = "data/ground_truth_150/images/sample.jpg"
    original_detections.write_text(
        json.dumps([{"image": image, "city": "Düzce", "detections": []}]),
        encoding="utf-8",
    )
    metadata = tmp_path / "metadata.json"
    metadata.write_text(json.dumps([{
        "id": "sample",
        "city": "Düzce",
        "filepath": image,
        "geometry": {"type": "Point", "coordinates": [31.16, 40.84]},
        "captured_at": RECENT_CAPTURED_AT,
    }]), encoding="utf-8")
    inference_results = tmp_path / "results" / "inference_results.json"
    monkeypatch.setattr(backend_main, "ROOT", tmp_path)
    monkeypatch.setattr(backend_main, "IMAGE_DIR", image_dir)
    monkeypatch.setattr(backend_main, "MODEL_PATH", weights)
    monkeypatch.setattr(backend_main, "INFERENCE_RESULTS_PATH", inference_results)
    monkeypatch.setattr(backend_main, "DETECTION_PATH", original_detections)
    monkeypatch.setattr(backend_main, "IMAGE_METADATA_PATH", metadata)
    monkeypatch.setattr(backend_main, "EXPANDED_METADATA_PATH", tmp_path / "missing-expanded.json")
    monkeypatch.setattr(backend_main, "PLACE_QUERY_METADATA_PATH", tmp_path / "missing-place.json")

    class Value:
        def __init__(self, value):
            self.value = value

        def item(self):
            return self.value

    class Coordinates:
        def tolist(self):
            return [1.0, 2.0, 3.0, 4.0]

    class Box:
        cls = Value(2)
        conf = Value(0.9)
        xyxy = [Coordinates()]

    class FakeModel:
        def __init__(self, path):
            assert path == str(weights)

        def predict(self, **kwargs):
            return [type("Result", (), {"boxes": [Box()]})()]

    monkeypatch.setitem(sys.modules, "ultralytics", SimpleNamespace(YOLO=FakeModel))
    output = backend_main.infer(image, 0.25)

    assert output["model"] == "best.pt"
    assert output["detections"][0]["class_name"] == "obstacle"
    assert output["detections"][0]["source"] == "model_inference"
    assert json.loads(original_detections.read_text(encoding="utf-8"))[0]["detections"] == []
    assert backend_main.load_records()[0]["detections"][0]["id"] == output["detections"][0]["id"]
    assert backend_main.reset_inference(image)["reset"] is True
    assert backend_main.load_inference_results() == {}


def test_local_login_hashes_password_and_issues_role_session(monkeypatch, tmp_path):
    database = tmp_path / "users.sqlite3"
    test_password = "x" * 12
    monkeypatch.setattr(backend_main, "AUTH_DB_PATH", database)
    backend_main.create_local_user("reviewer1", test_password, "reviewer")

    with sqlite3.connect(database) as connection:
        stored_hash = connection.execute(
            "SELECT password_hash FROM users WHERE username = ?", ("reviewer1",)
        ).fetchone()[0]
    assert stored_hash != test_password

    response = backend_main.auth_login(
        SimpleNamespace(client=None),
        LoginRequest(username="reviewer1", password=test_password),
    )
    token = response.headers["set-cookie"].split(";", 1)[0].split("=", 1)[1]
    user = backend_main.session_user(token)
    assert user["username"] == "reviewer1"
    assert user["role"] == "reviewer"

    with pytest.raises(HTTPException) as error:
        backend_main.require_roles("admin")(SimpleNamespace(cookies={
            backend_main.SESSION_COOKIE: token,
        }))
    assert error.value.status_code == 403


def test_geo_image_endpoint_returns_only_duzce_dataset_points(monkeypatch, tmp_path):
    metadata = tmp_path / "metadata.json"
    metadata.write_text(json.dumps([
        {
            "city": "sakarya",
            "filepath": "data\\ground_truth_150\\images\\sakarya_001.jpg",
            "geometry": {"coordinates": ["30.4", "40.7"]},
        },
        {
            "city": "duzce",
            "filepath": "data/ground_truth_150/images/duzce_001.jpg",
            "geometry": {"coordinates": ["31.1", "40.8"]},
            "captured_at": RECENT_CAPTURED_AT,
        },
        {
            "city": "duzce",
            "filepath": "data/other/private.jpg",
            "geometry": {"coordinates": [31.1, 40.8]},
        },
        {
            "city": "duzce",
            "filepath": "data/ground_truth_150/images/bad.jpg",
            "geometry": {"coordinates": [999, 40.8]},
        },
    ]), encoding="utf-8")
    monkeypatch.setattr(backend_main, "IMAGE_METADATA_PATH", metadata)
    monkeypatch.setattr(backend_main, "EXPANDED_METADATA_PATH", tmp_path / "no-expanded-metadata.json")
    monkeypatch.setattr(backend_main, "PLACE_QUERY_METADATA_PATH", tmp_path / "no-place-metadata.json")
    monkeypatch.setattr(backend_main, "AUTH_DB_PATH", tmp_path / "users.sqlite3")
    monkeypatch.setattr(backend_main, "load_records", lambda: [])
    monkeypatch.setattr(backend_main, "load_statuses", lambda: {})

    points = backend_main.geo_images(user={"role": "viewer"})

    assert len(points) == 1
    assert points[0] == {
        "image": "data/ground_truth_150/images/duzce_001.jpg",
        "city": "Düzce",
        "district": "Düzce Merkez",
        "latitude": 40.8,
        "longitude": 31.1,
        "captured_at": RECENT_CAPTURED_AT,
        "problem_count": 0,
        "approved_problem_count": 0,
        "pending_problem_count": 0,
        "analysis_status": "analyzed",
    }


def test_map_bounds_filter_records_by_gps_and_reject_invalid_bounds(monkeypatch, tmp_path):
    metadata = tmp_path / "metadata.json"
    metadata.write_text(json.dumps([
        {
            "city": "Düzce",
            "filepath": "data/ground_truth_150/images/inside.jpg",
            "geometry": {"coordinates": [31.16, 40.84]},
            "captured_at": RECENT_CAPTURED_AT,
        },
        {
            "city": "Düzce",
            "filepath": "data/ground_truth_150/images/outside.jpg",
            "geometry": {"coordinates": [31.30, 40.90]},
            "captured_at": RECENT_CAPTURED_AT,
        },
    ]), encoding="utf-8")
    monkeypatch.setattr(backend_main, "IMAGE_METADATA_PATH", metadata)
    records = [
        {"image": "data/ground_truth_150/images/inside.jpg"},
        {"image": "data/ground_truth_150/images/outside.jpg"},
        {"image": "data/ground_truth_150/images/no-gps.jpg"},
    ]

    filtered = backend_main.records_in_map_bounds(
        records,
        "31.15,40.83,31.17,40.85",
    )

    assert filtered == [records[0]]
    with pytest.raises(HTTPException) as error:
        backend_main.records_in_map_bounds(records, "31.2,40.9,31.1,40.8")
    assert error.value.status_code == 422


def _square_geometry(west, south, east, north):
    return {
        "type": "Polygon",
        "coordinates": [[
            [west, south], [east, south], [east, north], [west, north], [west, south],
        ]],
    }


def _selection_metadata_and_boundaries(tmp_path):
    metadata = tmp_path / "selection_metadata.json"
    metadata.write_text(json.dumps([
        {
            "city": "Düzce",
            "sampling_category": "health",
            "filepath": "data/expanded_coverage/images/a.jpg",
            "geometry": {"type": "Point", "coordinates": [31.1, 40.8]},
            "captured_at": RECENT_CAPTURED_AT,
        },
        {
            "city": "Düzce",
            "sampling_category": "transit",
            "filepath": "data/expanded_coverage/images/b.jpg",
            "geometry": {"type": "Point", "coordinates": [31.15, 40.81]},
            "captured_at": RECENT_CAPTURED_AT,
        },
        {
            "city": "Düzce",
            "sampling_category": "health",
            "filepath": "data/expanded_coverage/images/c.jpg",
            "geometry": {"type": "Point", "coordinates": [31.1, 41.1]},
            "captured_at": RECENT_CAPTURED_AT,
        },
    ]), encoding="utf-8")
    boundaries = tmp_path / "district_boundaries.json"
    boundaries.write_text(json.dumps({
        "Düzce|Merkez": _square_geometry(31.0, 40.7, 31.3, 40.9),
        "Düzce|Akçakoca": _square_geometry(31.0, 41.0, 31.3, 41.2),
        "Sakarya|Karasu": _square_geometry(30.0, 40.5, 30.4, 40.9),
    }), encoding="utf-8")
    return metadata, boundaries


def _patch_selection_sources(monkeypatch, tmp_path, metadata, boundaries):
    monkeypatch.setattr(backend_main, "IMAGE_METADATA_PATH", tmp_path / "missing-metadata.json")
    monkeypatch.setattr(backend_main, "EXPANDED_METADATA_PATH", metadata)
    monkeypatch.setattr(backend_main, "PLACE_QUERY_METADATA_PATH", tmp_path / "missing-place-metadata.json")
    monkeypatch.setattr(backend_main, "DISTRICT_BOUNDARIES_PATH", boundaries)


def test_selection_filters_records_by_district_category_and_bbox(monkeypatch, tmp_path):
    metadata, boundaries = _selection_metadata_and_boundaries(tmp_path)
    _patch_selection_sources(monkeypatch, tmp_path, metadata, boundaries)
    prefix = "data/expanded_coverage/images/"
    records = [
        {"image": f"{prefix}a.jpg"},
        {"image": f"{prefix}b.jpg"},
        {"image": f"{prefix}c.jpg"},
        {"image": "data/ground_truth_150/images/no-gps.jpg"},
    ]

    assert backend_main.records_in_selection(records) == records
    assert backend_main.records_in_selection(records, district="Merkez") == records[:2]
    assert backend_main.records_in_selection(records, category="health") == [records[0], records[2]]
    assert backend_main.records_in_selection(
        records, district="Akçakoca", category="health"
    ) == [records[2]]
    assert backend_main.records_in_selection(
        records,
        bbox="31.05,40.75,31.2,40.85",
        district="Merkez",
        category="health",
    ) == [records[0]]
    for kwargs in ({"district": "Olmayan"}, {"district": "Karasu"}):
        with pytest.raises(HTTPException) as error:
            backend_main.records_in_selection(records, **kwargs)
        assert error.value.status_code == 422


def test_districts_endpoint_returns_geometry_bounds_and_category_counts(monkeypatch, tmp_path):
    metadata, boundaries = _selection_metadata_and_boundaries(tmp_path)
    _patch_selection_sources(monkeypatch, tmp_path, metadata, boundaries)

    districts = {item["district"]: item for item in backend_main.districts(user={"role": "viewer"})}

    assert set(districts) == {"Merkez", "Akçakoca"}
    assert districts["Merkez"]["city"] == "Düzce"
    assert districts["Merkez"]["bounds"] == [31.0, 40.7, 31.3, 40.9]
    assert districts["Merkez"]["geometry"]["type"] == "Polygon"
    assert districts["Merkez"]["image_count"] == 2
    assert districts["Merkez"]["category_counts"] == {"health": 1, "transit": 1}
    assert districts["Akçakoca"]["image_count"] == 1
    assert districts["Akçakoca"]["category_counts"] == {"health": 1}


def test_infer_region_and_images_filter_by_district_and_category(monkeypatch, tmp_path):
    metadata, boundaries = _selection_metadata_and_boundaries(tmp_path)
    _patch_selection_sources(monkeypatch, tmp_path, metadata, boundaries)
    prefix = "data/expanded_coverage/images/"
    image_dir = tmp_path / "data" / "expanded_coverage" / "images"
    image_dir.mkdir(parents=True)
    for name in ("a.jpg", "b.jpg", "c.jpg"):
        (image_dir / name).write_bytes(b"test image")
    weights = tmp_path / "best.pt"
    weights.write_bytes(b"test weights")
    inference_results = tmp_path / "results" / "inference_results.json"
    records = [
        {"image": f"{prefix}{name}", "city": "Düzce", "detections": [], "analysis_status": "not_analyzed"}
        for name in ("a.jpg", "b.jpg", "c.jpg")
    ]
    monkeypatch.setattr(backend_main, "ROOT", tmp_path)
    monkeypatch.setattr(backend_main, "IMAGE_DIR", tmp_path / "data" / "ground_truth_150" / "images")
    monkeypatch.setattr(backend_main, "EXPANDED_IMAGE_DIR", image_dir)
    monkeypatch.setattr(backend_main, "MODEL_PATH", weights)
    monkeypatch.setattr(backend_main, "INFERENCE_RESULTS_PATH", inference_results)
    monkeypatch.setattr(backend_main, "load_statuses", lambda: {})

    def fake_load_records():
        saved = backend_main.load_inference_results()
        return [
            {**record, "analysis_status": "analyzed"}
            if record["image"] in saved
            else record
            for record in records
        ]

    monkeypatch.setattr(backend_main, "load_records", fake_load_records)

    class Value:
        def __init__(self, value):
            self.value = value

        def item(self):
            return self.value

    class Coordinates:
        def tolist(self):
            return [1.0, 2.0, 3.0, 4.0]

    class Box:
        cls = Value(2)
        conf = Value(0.9)
        xyxy = [Coordinates()]

    class FakeModel:
        def __init__(self, path):
            assert path == str(weights)

        def predict(self, **kwargs):
            return [type("Result", (), {"boxes": [Box()]})()]

    monkeypatch.setitem(sys.modules, "ultralytics", SimpleNamespace(YOLO=FakeModel))

    assert [
        item["image"] for item in backend_main.images(
            district="Merkez", category="health", confidence=0.25, user={"role": "viewer"}
        )
    ] == [f"{prefix}a.jpg"]

    result = backend_main.infer_region(
        None, district="Merkez", category="health", confidence=0.25, limit=25,
        user={"role": "reviewer"},
    )
    assert result["total_candidates"] == 1
    assert result["analyzed_count"] == 1
    assert [item["image"] for item in result["analyzed"]] == [f"{prefix}a.jpg"]
    assert [item["image"] for item in backend_main.images(
        district="Merkez", confidence=0.25, user={"role": "viewer"}
    )] == [f"{prefix}a.jpg", f"{prefix}b.jpg"]

    done = backend_main.infer_region(
        None, district="Merkez", category="health", confidence=0.25, limit=25,
        user={"role": "reviewer"},
    )
    assert done["total_candidates"] == 0
    with pytest.raises(HTTPException) as error:
        backend_main.infer_region(
            None, district="Olmayan", confidence=0.25, limit=25, user={"role": "reviewer"}
        )
    assert error.value.status_code == 422
    with pytest.raises(HTTPException) as error:
        backend_main.infer_region(None, confidence=0.25, limit=25, user={"role": "reviewer"})
    assert error.value.status_code == 422


def test_work_order_csv_export_filters_by_district(monkeypatch, tmp_path):
    _, boundaries = _selection_metadata_and_boundaries(tmp_path)
    monkeypatch.setattr(backend_main, "DISTRICT_BOUNDARIES_PATH", boundaries)
    now = 1700000000

    def row(order_id, latitude, longitude):
        return {
            "id": order_id,
            "status": "assigned",
            "source_type": "finding",
            "title": "Kaldırım",
            "department": "Fen İşleri",
            "priority": "normal",
            "due_date": None,
            "latitude": latitude,
            "longitude": longitude,
            "image": "data/expanded_coverage/images/a.jpg",
            "report_id": None,
            "report_description": None,
            "class_name": "obstacle",
            "resolution_note": "",
            "created_at": now,
            "updated_at": now,
        }

    monkeypatch.setattr(
        backend_main,
        "work_order_rows",
        lambda: [
            row("id-merkez", 40.8, 31.1),
            row("id-akcakoca", 41.1, 31.1),
            row("id-nogps", None, None),
        ],
    )

    response = backend_main.export_work_orders_csv(district="Merkez", user={"role": "viewer"})

    lines = response.body.decode("utf-8-sig").splitlines()
    assert len(lines) == 2
    assert "ID-MERKE" in lines[1]
    with pytest.raises(HTTPException) as error:
        backend_main.export_work_orders_csv(district="Olmayan", user={"role": "viewer"})
    assert error.value.status_code == 422


def test_geo_image_points_count_only_accessibility_problems_not_false_positives(monkeypatch, tmp_path):
    metadata = tmp_path / "metadata.json"
    image_path = "data/ground_truth_150/images/sample.jpg"
    metadata.write_text(json.dumps([{
        "city": "Düzce",
        "filepath": image_path,
        "geometry": {"coordinates": [31.16, 40.84]},
        "captured_at": RECENT_CAPTURED_AT,
    }]), encoding="utf-8")
    detections = [
        {"id": "approved", "class_id": 1},
        {"id": "pending", "class_id": 2},
        {"id": "rejected", "class_id": 3},
        {"id": "ramp", "class_id": 0},
    ]
    monkeypatch.setattr(backend_main, "IMAGE_METADATA_PATH", metadata)
    monkeypatch.setattr(backend_main, "EXPANDED_METADATA_PATH", tmp_path / "no-expanded-metadata.json")
    monkeypatch.setattr(backend_main, "PLACE_QUERY_METADATA_PATH", tmp_path / "no-place-metadata.json")
    monkeypatch.setattr(backend_main, "AUTH_DB_PATH", tmp_path / "users.sqlite3")
    monkeypatch.setattr(
        backend_main,
        "load_records",
        lambda: [{"image": image_path, "detections": detections}],
    )
    monkeypatch.setattr(
        backend_main,
        "load_statuses",
        lambda: {
            "approved": {"status": "approved"},
            "pending": {"status": "pending"},
            "rejected": {"status": "false_positive"},
            "ramp": {"status": "approved"},
        },
    )

    point = backend_main.geo_images(user={"role": "viewer"})[0]

    assert point["problem_count"] == 2
    assert point["approved_problem_count"] == 1
    assert point["pending_problem_count"] == 1


def test_expanded_coverage_is_duzce_only_and_new_images_are_unanalyzed(monkeypatch, tmp_path):
    root = tmp_path
    image_dir = root / "data" / "expanded_coverage" / "images"
    image_dir.mkdir(parents=True)
    image_path = image_dir / "duzce-merkez-sample.jpg"
    image_path.write_bytes(b"test image")
    (image_dir / "sakarya-karasu-sample.jpg").write_bytes(b"out-of-scope test image")
    metadata_path = root / "data" / "expanded_coverage" / "metadata.json"
    metadata_path.write_text(json.dumps([
        {
            "city": "Düzce",
            "district": "Düzce Merkez",
            "sampling_category": "health",
            "filepath": "data/expanded_coverage/images/duzce-merkez-sample.jpg",
            "geometry": {"type": "Point", "coordinates": [31.04, 40.83]},
            "captured_at": RECENT_CAPTURED_AT,
        },
        {
            "city": "Sakarya",
            "district": "Karasu",
            "filepath": "data/expanded_coverage/images/sakarya-karasu-sample.jpg",
            "geometry": {"type": "Point", "coordinates": [30.78, 41.10]},
            "captured_at": RECENT_CAPTURED_AT,
        },
    ]), encoding="utf-8")
    monkeypatch.setattr(backend_main, "ROOT", root)
    base_image_dir = root / "data" / "ground_truth_150" / "images"
    base_image_dir.mkdir(parents=True)
    monkeypatch.setattr(backend_main, "IMAGE_DIR", base_image_dir)
    monkeypatch.setattr(backend_main, "LABEL_DIR", root / "data" / "ground_truth_150" / "labels")
    monkeypatch.setattr(backend_main, "EXPANDED_IMAGE_DIR", image_dir)
    monkeypatch.setattr(backend_main, "EXPANDED_METADATA_PATH", metadata_path)
    monkeypatch.setattr(backend_main, "IMAGE_METADATA_PATH", root / "missing-metadata.json")
    monkeypatch.setattr(backend_main, "PLACE_QUERY_METADATA_PATH", root / "missing-place-metadata.json")
    monkeypatch.setattr(backend_main, "PLACE_QUERY_IMAGE_DIR", root / "data" / "place_queries" / "images")
    monkeypatch.setattr(backend_main, "AUTH_DB_PATH", root / "users.sqlite3")
    monkeypatch.setattr(backend_main, "DETECTION_PATH", root / "results" / "detections.json")
    monkeypatch.setattr(
        backend_main,
        "INFERENCE_RESULTS_PATH",
        root / "results" / "inference_results.json",
    )
    monkeypatch.setattr(backend_main, "load_statuses", lambda: {})

    records = backend_main.load_records()
    points = backend_main.geo_images(user={"role": "viewer"})

    assert records == [{
        "image": "data/expanded_coverage/images/duzce-merkez-sample.jpg",
        "city": "Düzce",
        "district": "Düzce Merkez",
        "detections": [],
        "analysis_status": "not_analyzed",
    }]
    assert len(points) == 1
    assert points[0]["city"] == "Düzce"
    assert points[0]["district"] == "Düzce Merkez"
    assert points[0]["sampling_category"] == "health"
    assert points[0]["analysis_status"] == "not_analyzed"
    assert points[0]["problem_count"] == 0
    assert backend_main.resolve_dataset_image(records[0]["image"]) == image_path


def test_citizen_report_to_work_order_lifecycle_and_private_photo(monkeypatch, tmp_path):
    from types import SimpleNamespace
    from PIL import Image

    database = tmp_path / "users.sqlite3"
    photo_dir = tmp_path / "citizen_photos"
    monkeypatch.setattr(backend_main, "AUTH_DB_PATH", database)
    monkeypatch.setattr(backend_main, "CITIZEN_PHOTO_DIR", photo_dir)
    backend_main.create_local_user("reviewer1", "secure-test-password", "reviewer")
    backend_main.create_local_user("viewer1", "secure-viewer-password", "viewer")
    monkeypatch.setattr(backend_main, "load_records", lambda: [])
    monkeypatch.setattr(backend_main, "load_geo_points", lambda: [])
    monkeypatch.setattr(backend_main, "load_statuses", lambda: {})
    monkeypatch.setattr(backend_main, "_citizen_report_attempts", {})
    image_buffer = io.BytesIO()
    Image.new("RGB", (4, 3), color="blue").save(image_buffer, format="PNG")
    photo_data = "data:image/png;base64," + base64.b64encode(image_buffer.getvalue()).decode("ascii")
    payload = backend_main.CitizenReportRequest(
        category="obstacle",
        description="Kaldırım geçişini kapatan engel var.",
        latitude=40.84,
        longitude=31.16,
        photo_data=photo_data,
    )
    public_report = backend_main.create_citizen_report(
        payload,
        SimpleNamespace(client=SimpleNamespace(host="192.0.2.1")),
    )
    report_id = public_report["id"]
    assert public_report["status"] == "new"
    assert backend_main.citizen_report_rows()[0]["id"] == report_id

    reviewer_response = backend_main.auth_login(
        SimpleNamespace(client=None),
        LoginRequest(username="reviewer1", password="secure-test-password"),
    )
    reviewer_token = reviewer_response.headers["set-cookie"].split(";", 1)[0].split("=", 1)[1]
    reviewer = backend_main.session_user(reviewer_token)
    map_point = next(
        point for point in backend_main.geo_images(user=reviewer)
        if point.get("report_id") == report_id
    )
    assert map_point["kind"] == "citizen_report"
    assert map_point["category"] == "obstacle"
    assert map_point["analysis_status"] == "new"

    photo = backend_main.get_citizen_report_photo(report_id, user=reviewer)
    assert Path(photo.path).read_bytes().startswith(b"\xff\xd8")
    created_order = backend_main.create_work_order(
        report_id,
        backend_main.WorkOrderCreateRequest(
            department="Fen İşleri",
        ),
        user=reviewer,
    )
    work_order_id = created_order["id"]
    assert backend_main.citizen_report_rows()[0]["status"] == "work_order_created"
    assert backend_main.work_order_rows()[0]["title"] == "Kaldırım geçiş engeli saha incelemesi"
    updated_order = backend_main.update_work_order(
        work_order_id,
        backend_main.WorkOrderUpdateRequest(
            department="Ulaşım",
            status="completed",
            resolution_note="Saha ekibi geçişi açtı.",
        ),
        user=reviewer,
    )
    assert updated_order["department"] == "Ulaşım"
    assert updated_order["status"] == "completed"
    assert backend_main.work_order_rows()[0]["resolution_note"] == "Saha ekibi geçişi açtı."

    with sqlite3.connect(database) as connection:
        connection.execute("UPDATE citizen_reports SET created_at = 1 WHERE id = ?", (report_id,))
    retention_now = 1 + backend_main.CITIZEN_PHOTO_RETENTION_DAYS * 24 * 60 * 60
    assert backend_main.expire_old_citizen_photos(now=retention_now) == 1
    assert not list(photo_dir.glob("*.jpg"))
    assert backend_main.citizen_report_rows()[0]["photo_available"] == 0
    assert backend_main.work_order_rows()[0]["status"] == "completed"
    with pytest.raises(HTTPException) as expired_photo:
        backend_main.get_citizen_report_photo(report_id, user=reviewer)
    assert expired_photo.value.status_code == 410

    viewer_response = backend_main.auth_login(
        SimpleNamespace(client=None),
        LoginRequest(username="viewer1", password="secure-viewer-password"),
    )
    viewer_token = viewer_response.headers["set-cookie"].split(";", 1)[0].split("=", 1)[1]
    with pytest.raises(HTTPException) as permission_error:
        backend_main.require_roles("admin", "reviewer")(
            SimpleNamespace(cookies={backend_main.SESSION_COOKIE: viewer_token})
        )
    assert permission_error.value.status_code == 403

    with sqlite3.connect(database) as connection:
        event_count = connection.execute(
            "SELECT COUNT(*) FROM work_order_events"
        ).fetchone()[0]
    assert event_count == 2


def test_citizen_report_rate_limit_expires_after_one_hour(monkeypatch):
    monkeypatch.setattr(backend_main, "_citizen_report_attempts", {})
    monkeypatch.setattr(backend_main, "CITIZEN_REPORTS_PER_HOUR", 3)

    for _ in range(3):
        backend_main.reserve_citizen_report_slot("192.0.2.5", now=1000)
    with pytest.raises(HTTPException) as error:
        backend_main.reserve_citizen_report_slot("192.0.2.5", now=1000)
    assert error.value.status_code == 429
    assert error.value.headers["Retry-After"] == "3600"

    backend_main.reserve_citizen_report_slot("192.0.2.5", now=4600)


def test_https_only_redirects_http_and_marks_auth_cookie_secure(monkeypatch, tmp_path):
    import asyncio
    from starlette.requests import Request

    database = tmp_path / "users.sqlite3"
    monkeypatch.setattr(backend_main, "AUTH_DB_PATH", database)
    monkeypatch.setattr(backend_main, "HTTPS_ONLY", True)
    backend_main.create_local_user("secureadmin", "secure-test-password", "admin")
    request = Request({
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": "/api/meta",
        "raw_path": b"/api/meta",
        "query_string": b"",
        "headers": [],
        "server": ("example.test", 80),
        "client": ("192.0.2.10", 1234),
        "root_path": "",
    })

    redirect = asyncio.run(backend_main.enforce_https(request, None))
    login_response = backend_main.auth_login(
        SimpleNamespace(client=None),
        LoginRequest(username="secureadmin", password="secure-test-password"),
    )

    assert redirect.status_code == 307
    assert redirect.headers["location"] == "https://example.test/api/meta"
    assert "; secure" in login_response.headers["set-cookie"].lower()


def test_citizen_report_rejects_malformed_photo(monkeypatch, tmp_path):
    monkeypatch.setattr(backend_main, "AUTH_DB_PATH", tmp_path / "users.sqlite3")
    monkeypatch.setattr(backend_main, "CITIZEN_PHOTO_DIR", tmp_path / "citizen_photos")
    monkeypatch.setattr(backend_main, "_citizen_report_attempts", {})
    with pytest.raises(HTTPException) as error:
        backend_main.create_citizen_report(
            backend_main.CitizenReportRequest(
                category="obstacle",
                description="Kaldırım geçişini kapatan engel var.",
                latitude=40.84,
                longitude=31.16,
                photo_data="data:image/png;base64,not-valid-base64!",
            ),
            SimpleNamespace(client=SimpleNamespace(host="192.0.2.11")),
        )
    assert error.value.status_code == 422


def test_meta_reports_duzce_only_project(monkeypatch):
    records = [
        {
            "image": "data/ground_truth_150/images/duzce_001.jpg",
            "city": "Düzce",
            "detections": [],
        },
    ]
    monkeypatch.setattr(backend_main, "load_records", lambda: records)

    result = backend_main.meta(bbox=None, user={"role": "viewer"})

    assert result["project"] == "Düzce Erişilebilirlik İnceleme"
    assert result["city_counts"] == {"Düzce": 1}
    assert result["images"] == 1
    assert "available_models" not in result


def test_region_inference_analyzes_only_unanalyzed_frames_inside_bbox_in_chunks(monkeypatch, tmp_path):
    image_dir = tmp_path / "data" / "expanded_coverage" / "images"
    image_dir.mkdir(parents=True)
    for name in ("a.jpg", "b.jpg", "outside.jpg", "done.jpg"):
        (image_dir / name).write_bytes(b"test image")
    weights = tmp_path / "best.pt"
    weights.write_bytes(b"test weights")
    inference_results = tmp_path / "results" / "inference_results.json"
    prefix = "data/expanded_coverage/images/"
    records = [
        {"image": f"{prefix}a.jpg", "city": "Düzce", "detections": [], "analysis_status": "not_analyzed"},
        {"image": f"{prefix}b.jpg", "city": "Düzce", "detections": [], "analysis_status": "not_analyzed"},
        {"image": f"{prefix}outside.jpg", "city": "Düzce", "detections": [], "analysis_status": "not_analyzed"},
        {"image": f"{prefix}done.jpg", "city": "Düzce", "detections": [], "analysis_status": "analyzed"},
    ]
    points = [
        {"image": f"{prefix}a.jpg", "latitude": 40.84, "longitude": 31.16},
        {"image": f"{prefix}b.jpg", "latitude": 40.841, "longitude": 31.161},
        {"image": f"{prefix}outside.jpg", "latitude": 40.90, "longitude": 31.30},
        {"image": f"{prefix}done.jpg", "latitude": 40.84, "longitude": 31.16},
    ]
    monkeypatch.setattr(backend_main, "ROOT", tmp_path)
    monkeypatch.setattr(backend_main, "IMAGE_DIR", tmp_path / "data" / "ground_truth_150" / "images")
    monkeypatch.setattr(backend_main, "EXPANDED_IMAGE_DIR", image_dir)
    monkeypatch.setattr(backend_main, "MODEL_PATH", weights)
    monkeypatch.setattr(backend_main, "INFERENCE_RESULTS_PATH", inference_results)
    monkeypatch.setattr(backend_main, "load_geo_points", lambda: points)

    def fake_load_records():
        saved = backend_main.load_inference_results()
        return [
            {**record, "analysis_status": "analyzed"}
            if record["image"] in saved
            else record
            for record in records
        ]

    monkeypatch.setattr(backend_main, "load_records", fake_load_records)

    class Value:
        def __init__(self, value):
            self.value = value

        def item(self):
            return self.value

    class Coordinates:
        def tolist(self):
            return [1.0, 2.0, 3.0, 4.0]

    class Box:
        cls = Value(2)
        conf = Value(0.9)
        xyxy = [Coordinates()]

    class FakeModel:
        def __init__(self, path):
            assert path == str(weights)

        def predict(self, **kwargs):
            return [type("Result", (), {"boxes": [Box()]})()]

    monkeypatch.setitem(sys.modules, "ultralytics", SimpleNamespace(YOLO=FakeModel))

    first = backend_main.infer_region(
        "31.15,40.83,31.17,40.85", confidence=0.25, limit=1, user={"role": "reviewer"}
    )
    assert first["total_candidates"] == 2
    assert first["analyzed_count"] == 1
    assert first["remaining"] == 1
    assert first["detections_count"] == 1
    assert [item["image"] for item in first["analyzed"]] == [f"{prefix}a.jpg"]

    second = backend_main.infer_region(
        "31.15,40.83,31.17,40.85", confidence=0.25, limit=25, user={"role": "reviewer"}
    )
    assert second["total_candidates"] == 1
    assert second["analyzed_count"] == 1
    assert second["remaining"] == 0
    assert [item["image"] for item in second["analyzed"]] == [f"{prefix}b.jpg"]
    assert sorted(backend_main.load_inference_results()) == [f"{prefix}a.jpg", f"{prefix}b.jpg"]

    empty = backend_main.infer_region(
        "31.15,40.83,31.17,40.85", confidence=0.25, limit=25, user={"role": "reviewer"}
    )
    assert empty["total_candidates"] == 0
    assert empty["analyzed_count"] == 0
    assert empty["remaining"] == 0

    with pytest.raises(HTTPException) as error:
        backend_main.infer_region(
            "31.2,40.9,31.1,40.8", confidence=0.25, limit=25, user={"role": "reviewer"}
        )
    assert error.value.status_code == 422


def test_approved_finding_creates_work_order_once_and_can_be_updated(monkeypatch, tmp_path):
    database = tmp_path / "users.sqlite3"
    image = "data/expanded_coverage/images/duzce-merkez-sample.jpg"
    record = {
        "image": image,
        "city": "Düzce",
        "detections": [
            {"id": "approved-obstacle", "class_id": 2, "class_name": "obstacle", "confidence": 0.8, "bbox": [0, 0, 10, 10]},
            {"id": "approved-ramp", "class_id": 0, "class_name": "curb_ramp", "confidence": 0.8, "bbox": [0, 0, 10, 10]},
            {"id": "pending-surface", "class_id": 3, "class_name": "surface_problem", "confidence": 0.8, "bbox": [0, 0, 10, 10]},
        ],
    }
    monkeypatch.setattr(backend_main, "AUTH_DB_PATH", database)
    monkeypatch.setattr(backend_main, "load_records", lambda: [record])
    monkeypatch.setattr(
        backend_main,
        "load_geo_points",
        lambda: [{"image": image, "latitude": 40.84, "longitude": 31.16}],
    )
    monkeypatch.setattr(
        backend_main,
        "load_statuses",
        lambda: {
            "approved-obstacle": {"status": "approved"},
            "approved-ramp": {"status": "approved"},
            "pending-surface": {"status": "pending"},
        },
    )
    backend_main.create_local_user("reviewer1", "secure-test-password", "reviewer")
    login_response = backend_main.auth_login(
        SimpleNamespace(client=None),
        LoginRequest(username="reviewer1", password="secure-test-password"),
    )
    token = login_response.headers["set-cookie"].split(";", 1)[0].split("=", 1)[1]
    reviewer = backend_main.session_user(token)

    created = backend_main.create_finding_work_order(
        "approved-obstacle",
        backend_main.WorkOrderCreateRequest(
            department="Ulaşım",
            priority="urgent",
            due_date="2099-12-31",
        ),
        user=reviewer,
    )
    assert created["source_type"] == "finding"
    assert created["detection_id"] == "approved-obstacle"
    assert created["title"] == "Kaldırım geçiş engeli saha incelemesi"
    assert created["status"] == "assigned"
    assert created["priority"] == "urgent"
    assert created["due_date"] == "2099-12-31"

    rows = backend_main.work_order_rows()
    assert len(rows) == 1
    assert rows[0]["priority"] == "urgent"
    assert rows[0]["due_date"] == "2099-12-31"
    assert rows[0]["source_type"] == "finding"
    assert rows[0]["report_id"] is None
    assert rows[0]["detection_id"] == "approved-obstacle"
    assert rows[0]["image"] == image
    assert rows[0]["class_name"] == "obstacle"
    assert rows[0]["latitude"] == 40.84
    assert rows[0]["longitude"] == 31.16
    assert rows[0]["report_category"] is None

    with pytest.raises(HTTPException) as duplicate:
        backend_main.create_finding_work_order(
            "approved-obstacle",
            backend_main.WorkOrderCreateRequest(department="Fen İşleri"),
            user=reviewer,
        )
    assert duplicate.value.status_code == 409

    with pytest.raises(HTTPException) as ramp:
        backend_main.create_finding_work_order(
            "approved-ramp",
            backend_main.WorkOrderCreateRequest(department="Fen İşleri"),
            user=reviewer,
        )
    assert ramp.value.status_code == 400

    with pytest.raises(HTTPException) as pending:
        backend_main.create_finding_work_order(
            "pending-surface",
            backend_main.WorkOrderCreateRequest(department="Fen İşleri"),
            user=reviewer,
        )
    assert pending.value.status_code == 409

    with pytest.raises(HTTPException) as missing:
        backend_main.create_finding_work_order(
            "unknown-detection",
            backend_main.WorkOrderCreateRequest(department="Fen İşleri"),
            user=reviewer,
        )
    assert missing.value.status_code == 404

    updated = backend_main.update_work_order(
        created["id"],
        backend_main.WorkOrderUpdateRequest(
            department="Fen İşleri",
            status="in_progress",
            resolution_note="Saha ekibi yönlendirildi.",
            priority="normal",
            due_date="2099-01-15",
        ),
        user=reviewer,
    )
    assert updated["department"] == "Fen İşleri"
    assert updated["status"] == "in_progress"
    assert updated["priority"] == "normal"
    assert updated["due_date"] == "2099-01-15"
    assert backend_main.work_order_rows()[0]["resolution_note"] == "Saha ekibi yönlendirildi."
    assert backend_main.work_order_rows()[0]["priority"] == "normal"

    with pytest.raises(HTTPException) as missing_note:
        backend_main.update_work_order(
            created["id"],
            backend_main.WorkOrderUpdateRequest(status="completed", resolution_note=""),
            user=reviewer,
        )
    assert missing_note.value.status_code == 400

    csv_text = backend_main.export_work_orders_csv(
        status="in_progress",
        source_type="finding",
        bbox="31.0,40.7,31.3,40.9",
        user=reviewer,
    ).body.decode("utf-8-sig")
    assert "Kaldırım geçiş engeli saha incelemesi" in csv_text
    assert "Çalışma sürüyor" in csv_text
    assert "Normal" in csv_text
    assert "2099-01-15" in csv_text
    assert "duzce_is_emirleri.csv" in backend_main.export_work_orders_csv(
        status="in_progress", user=reviewer
    ).headers["Content-Disposition"]

    completed = backend_main.update_work_order(
        created["id"],
        backend_main.WorkOrderUpdateRequest(status="completed", resolution_note="Rampa yapıldı."),
        user=reviewer,
    )
    assert completed["status"] == "completed"
    assert completed["resolution_note"] == "Rampa yapıldı."
    assert "Kaldırım geçiş engeli saha incelemesi" not in backend_main.export_work_orders_csv(
        status="in_progress",
        user=reviewer,
    ).body.decode("utf-8-sig")
    assert "Kaldırım geçiş engeli saha incelemesi" in backend_main.export_work_orders_csv(
        status="completed",
        user=reviewer,
    ).body.decode("utf-8-sig")

    with sqlite3.connect(database) as connection:
        event_count = connection.execute("SELECT COUNT(*) FROM work_order_events").fetchone()[0]
    assert event_count == 3


def test_legacy_work_order_schema_is_migrated_without_losing_report_orders(monkeypatch, tmp_path):
    database = tmp_path / "legacy.sqlite3"
    with sqlite3.connect(database) as connection:
        connection.executescript(
            """
            CREATE TABLE users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL CHECK (role IN ('admin', 'reviewer', 'viewer')),
                active INTEGER NOT NULL DEFAULT 1,
                created_at INTEGER NOT NULL
            );
            CREATE TABLE citizen_reports (
                id TEXT PRIMARY KEY,
                category TEXT NOT NULL,
                description TEXT NOT NULL,
                latitude REAL NOT NULL,
                longitude REAL NOT NULL,
                photo_name TEXT NOT NULL DEFAULT '',
                photo_deleted_at INTEGER,
                status TEXT NOT NULL CHECK (
                    status IN ('new', 'under_review', 'work_order_created', 'rejected')
                ),
                created_at INTEGER NOT NULL,
                updated_at INTEGER NOT NULL
            );
            CREATE TABLE work_orders (
                id TEXT PRIMARY KEY,
                report_id TEXT NOT NULL UNIQUE REFERENCES citizen_reports(id),
                title TEXT NOT NULL,
                department TEXT NOT NULL,
                status TEXT NOT NULL CHECK (
                    status IN ('assigned', 'in_progress', 'completed')
                ),
                resolution_note TEXT NOT NULL DEFAULT '',
                created_by INTEGER NOT NULL REFERENCES users(id),
                updated_by INTEGER NOT NULL REFERENCES users(id),
                created_at INTEGER NOT NULL,
                updated_at INTEGER NOT NULL
            );
            CREATE TABLE work_order_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                work_order_id TEXT NOT NULL REFERENCES work_orders(id),
                changed_by INTEGER NOT NULL REFERENCES users(id),
                old_status TEXT,
                new_status TEXT NOT NULL,
                old_department TEXT,
                new_department TEXT NOT NULL,
                note TEXT NOT NULL DEFAULT '',
                created_at INTEGER NOT NULL
            );
            INSERT INTO users (id, username, password_hash, role, active, created_at)
            VALUES (1, 'admin1', 'hash', 'admin', 1, 100);
            INSERT INTO citizen_reports (
                id, category, description, latitude, longitude, photo_name,
                status, created_at, updated_at
            ) VALUES ('report-1', 'obstacle', 'Kaldırımda engel var.', 40.84, 31.16, '', 'work_order_created', 100, 100);
            INSERT INTO work_orders (
                id, report_id, title, department, status, resolution_note,
                created_by, updated_by, created_at, updated_at
            ) VALUES ('order-1', 'report-1', 'Kaldırım geçiş engeli saha incelemesi', 'Ulaşım', 'assigned', '', 1, 1, 100, 100);
            INSERT INTO work_order_events (
                work_order_id, changed_by, old_status, new_status,
                old_department, new_department, note, created_at
            ) VALUES ('order-1', 1, NULL, 'assigned', NULL, 'Ulaşım', '', 100);
            """
        )
    monkeypatch.setattr(backend_main, "AUTH_DB_PATH", database)

    backend_main.init_auth_db()

    with sqlite3.connect(database) as connection:
        columns = {row[1] for row in connection.execute("PRAGMA table_info(work_orders)")}
        foreign_key_issues = connection.execute("PRAGMA foreign_key_check").fetchall()
    assert {"source_type", "report_id", "detection_id", "image", "class_name", "latitude", "longitude", "priority", "due_date"} <= columns
    assert foreign_key_issues == []
    rows = backend_main.work_order_rows()
    assert len(rows) == 1
    assert rows[0]["id"] == "order-1"
    assert rows[0]["source_type"] == "citizen_report"
    assert rows[0]["report_id"] == "report-1"
    assert rows[0]["detection_id"] is None
    assert rows[0]["latitude"] == 40.84
    assert rows[0]["longitude"] == 31.16
    assert rows[0]["priority"] == "normal"
    assert rows[0]["due_date"] == ""
    assert rows[0]["report_category"] == "obstacle"
    with sqlite3.connect(database) as connection:
        event_count = connection.execute("SELECT COUNT(*) FROM work_order_events").fetchone()[0]
    assert event_count == 1
    assert "completed_at" in columns
    assert {"tracking_code"} <= {row[1] for row in sqlite3.connect(database).execute("PRAGMA table_info(citizen_reports)")}
    report = backend_main.citizen_report_rows()[0]
    assert len(report["tracking_code"]) == 8
    assert set(report["tracking_code"]) <= set(backend_main.TRACKING_CODE_ALPHABET)
    tracked = backend_main.track_citizen_report(report["tracking_code"])
    assert tracked["status"] == "work_order_created"
    assert tracked["work_order_status"] == "assigned"
    assert tracked["tracking_code_display"] == f"{report['tracking_code'][:4]}-{report['tracking_code'][4:]}"


def test_overview_summarizes_frames_findings_orders_and_reports(monkeypatch):
    records = [
        {
            "image": "data/expanded_coverage/images/a.jpg",
            "city": "Düzce",
            "detections": [
                {"id": "ramp-approved", "class_id": 0, "class_name": "curb_ramp", "confidence": 0.8},
                {"id": "obstacle-approved", "class_id": 2, "class_name": "obstacle", "confidence": 0.8},
            ],
        },
        {
            "image": "data/expanded_coverage/images/b.jpg",
            "city": "Düzce",
            "detections": [
                {"id": "missing-approved", "class_id": 1, "class_name": "missing_ramp", "confidence": 0.8},
                {"id": "surface-low", "class_id": 3, "class_name": "surface_problem", "confidence": 0.05},
            ],
        },
        {
            "image": "data/expanded_coverage/images/c.jpg",
            "city": "Düzce",
            "analysis_status": "not_analyzed",
            "detections": [],
        },
        {
            "image": "data/ground_truth_150/images/no-gps.jpg",
            "city": "Düzce",
            "detections": [
                {"id": "unmapped-obstacle", "class_id": 2, "class_name": "obstacle", "confidence": 0.9},
            ],
        },
    ]
    statuses = {
        "ramp-approved": {"status": "approved"},
        "obstacle-approved": {"status": "approved"},
        "missing-approved": {"status": "approved"},
        "unmapped-obstacle": {"status": "pending"},
        "surface-low": {"status": "false_positive"},
    }
    orders = [
        {"id": "o1", "source_type": "finding", "status": "assigned", "due_date": "2000-01-01"},
        {"id": "o2", "source_type": "citizen_report", "status": "in_progress", "due_date": "2999-01-01"},
        {"id": "o3", "source_type": "citizen_report", "status": "completed", "due_date": "2000-01-01"},
        {"id": "o4", "source_type": "finding", "status": "assigned", "due_date": ""},
    ]
    reports = [
        {"id": "r1", "status": "new"},
        {"id": "r2", "status": "under_review"},
        {"id": "r3", "status": "rejected"},
        {"id": "r4", "status": "work_order_created"},
    ]
    monkeypatch.setattr(backend_main, "load_records", lambda: records)
    monkeypatch.setattr(
        backend_main,
        "load_geo_points",
        lambda: [
            {"image": "data/expanded_coverage/images/a.jpg"},
            {"image": "data/expanded_coverage/images/b.jpg"},
            {"image": "data/expanded_coverage/images/c.jpg"},
        ],
    )
    monkeypatch.setattr(backend_main, "load_statuses", lambda: statuses)
    monkeypatch.setattr(backend_main, "work_order_rows", lambda: orders)
    monkeypatch.setattr(backend_main, "citizen_report_rows", lambda: reports)

    result = backend_main.overview(user={"username": "tester", "role": "admin"})

    assert result["frames"] == {"total": 3, "analyzed": 2, "unanalyzed": 1}
    assert result["findings"] == {
        "pending": 0,
        "approved_waiting": 0,
        "ordered": 2,
        "eliminated": 0,
    }
    assert result["work_orders"] == {"open": 3, "overdue": 1, "completed": 1}
    assert result["citizen_reports"] == {"new": 1, "under_review": 1, "total": 4}


def test_overview_excludes_curb_ramps_and_low_confidence_from_findings(monkeypatch):
    records = [
        {
            "image": "data/expanded_coverage/images/a.jpg",
            "city": "Düzce",
            "detections": [
                {"id": "ramp-approved", "class_id": 0, "class_name": "curb_ramp", "confidence": 0.9},
                {"id": "obstacle-approved", "class_id": 2, "class_name": "obstacle", "confidence": 0.5},
                {"id": "missing-approved", "class_id": 1, "class_name": "missing_ramp", "confidence": 0.4},
                {"id": "obstacle-pending", "class_id": 2, "class_name": "obstacle", "confidence": 0.3},
                {"id": "surface-eliminated", "class_id": 3, "class_name": "surface_problem", "confidence": 0.3},
                {"id": "surface-low", "class_id": 3, "class_name": "surface_problem", "confidence": 0.09},
            ],
        },
    ]
    statuses = {
        "ramp-approved": {"status": "approved"},
        "obstacle-approved": {"status": "approved"},
        "missing-approved": {"status": "approved"},
        "surface-eliminated": {"status": "false_positive", "reason_code": "wrong_class"},
        "surface-low": {"status": "false_positive", "reason_code": "wrong_class"},
    }
    monkeypatch.setattr(backend_main, "load_records", lambda: records)
    monkeypatch.setattr(
        backend_main,
        "load_geo_points",
        lambda: [{"image": "data/expanded_coverage/images/a.jpg"}],
    )
    monkeypatch.setattr(backend_main, "load_statuses", lambda: statuses)
    monkeypatch.setattr(
        backend_main,
        "work_order_rows",
        lambda: [{"id": "o1", "source_type": "finding", "status": "assigned", "due_date": ""}],
    )
    monkeypatch.setattr(backend_main, "citizen_report_rows", lambda: [])

    result = backend_main.overview(user={"username": "tester", "role": "admin"})

    assert result["findings"] == {
        "pending": 1,
        "approved_waiting": 1,
        "ordered": 1,
        "eliminated": 1,
    }
    assert result["citizen_reports"] == {"new": 0, "under_review": 0, "total": 0}


def test_detection_model_is_cached_and_reloaded_when_weights_change(monkeypatch, tmp_path):
    weights = tmp_path / "best.pt"
    weights.write_bytes(b"first weights")
    created = []

    class FakeYOLO:
        def __init__(self, path):
            created.append(path)

    monkeypatch.setattr(backend_main, "MODEL_PATH", weights)
    monkeypatch.setitem(sys.modules, "ultralytics", SimpleNamespace(YOLO=FakeYOLO))
    monkeypatch.setattr(backend_main, "_detector_cache", {"key": None, "model": None})

    first = backend_main.load_detection_model()
    assert backend_main.load_detection_model() is first
    assert created == [str(weights)]

    weights.write_bytes(b"second weights")
    stat = weights.stat()
    os.utime(weights, ns=(stat.st_atime_ns, stat.st_mtime_ns + 5_000_000))
    second = backend_main.load_detection_model()

    assert second is not first
    assert len(created) == 2


def test_geo_points_and_records_deduplicate_shared_mapillary_ids(monkeypatch, tmp_path):
    image_dir = tmp_path / "data" / "expanded_coverage" / "images"
    image_dir.mkdir(parents=True)
    for name in ("duzce-111.jpg", "duzce-222.jpg", "duzce-333.jpg"):
        (image_dir / name).write_bytes(b"test image")
    gt_metadata = tmp_path / "gt_metadata.json"
    gt_metadata.write_text(json.dumps([{
        "id": "111",
        "city": "duzce",
        "filepath": "data/ground_truth_150/images/duzce_111.jpg",
        "geometry": {"type": "Point", "coordinates": [31.16, 40.85]},
        "captured_at": RECENT_CAPTURED_AT,
    }]), encoding="utf-8")
    expanded_metadata = tmp_path / "expanded_metadata.json"
    expanded_metadata.write_text(json.dumps([
        {
            "id": "111",
            "city": "Düzce",
            "district": "Düzce Merkez",
            "filepath": "data/expanded_coverage/images/duzce-111.jpg",
            "geometry": {"type": "Point", "coordinates": [31.16, 40.85]},
            "captured_at": RECENT_CAPTURED_AT,
        },
        {
            "id": "222",
            "city": "Düzce",
            "district": "Düzce Merkez",
            "filepath": "data/expanded_coverage/images/duzce-222.jpg",
            "geometry": {"type": "Point", "coordinates": [31.17, 40.85]},
            "captured_at": RECENT_CAPTURED_AT,
        },
        {
            "city": "Düzce",
            "district": "Düzce Merkez",
            "filepath": "data/expanded_coverage/images/duzce-333.jpg",
            "geometry": {"type": "Point", "coordinates": [31.18, 40.85]},
            "captured_at": RECENT_CAPTURED_AT,
        },
    ]), encoding="utf-8")
    monkeypatch.setattr(backend_main, "ROOT", tmp_path)
    monkeypatch.setattr(backend_main, "IMAGE_METADATA_PATH", gt_metadata)
    monkeypatch.setattr(backend_main, "EXPANDED_METADATA_PATH", expanded_metadata)
    monkeypatch.setattr(backend_main, "EXPANDED_IMAGE_DIR", image_dir)
    monkeypatch.setattr(backend_main, "PLACE_QUERY_METADATA_PATH", tmp_path / "missing-place-metadata.json")
    monkeypatch.setattr(backend_main, "PLACE_QUERY_IMAGE_DIR", tmp_path / "data" / "place_queries" / "images")

    points = backend_main.load_geo_points()
    assert [point["image"] for point in points] == [
        "data/ground_truth_150/images/duzce_111.jpg",
        "data/expanded_coverage/images/duzce-222.jpg",
        "data/expanded_coverage/images/duzce-333.jpg",
    ]

    records = backend_main.append_expanded_coverage_records([])
    assert [record["image"] for record in records] == [
        "data/expanded_coverage/images/duzce-222.jpg",
        "data/expanded_coverage/images/duzce-333.jpg",
    ]


def test_run_model_detections_batch_predicts_all_frames_in_one_call(monkeypatch, tmp_path):
    calls = []

    class Value:
        def __init__(self, value):
            self.value = value

        def item(self):
            return self.value

    class Coordinates:
        def tolist(self):
            return [1.0, 2.0, 3.0, 4.0]

    class Box:
        cls = Value(2)
        conf = Value(0.9)
        xyxy = [Coordinates()]

    class FakeDetector:
        def predict(self, **kwargs):
            calls.append(kwargs)
            return [
                type("Result", (), {"boxes": [Box()]})(),
                type("Result", (), {"boxes": None})(),
            ]

    monkeypatch.setattr(backend_main, "MODEL_PATH", tmp_path / "best.pt")
    first = tmp_path / "a.jpg"
    second = tmp_path / "b.jpg"

    batched = backend_main.run_model_detections_batch(
        FakeDetector(), [first, second], 0.1, ["run-a", "run-b"]
    )

    assert len(calls) == 1
    assert calls[0]["source"] == [str(first), str(second)]
    assert calls[0]["batch"] == 2
    assert [box["id"] for box in batched[0]] == ["a-infer-run-a-0"]
    assert batched[0][0]["class_name"] == "obstacle"
    assert batched[1] == []


def test_run_model_detections_batch_groups_same_size_images_and_keeps_order(tmp_path):
    from PIL import Image

    calls = []

    class Value:
        def __init__(self, value):
            self.value = value

        def item(self):
            return self.value

    class Coordinates:
        def tolist(self):
            return [1.0, 2.0, 3.0, 4.0]

    class Box:
        cls = Value(2)
        conf = Value(0.9)
        xyxy = [Coordinates()]

    class FakeDetector:
        def predict(self, **kwargs):
            calls.append((list(kwargs["source"]), kwargs["batch"]))
            return [type("Result", (), {"boxes": [Box()]})() for _ in kwargs["source"]]

    wide = tmp_path / "wide.jpg"
    tall = tmp_path / "tall.jpg"
    wide2 = tmp_path / "wide2.jpg"
    Image.new("RGB", (80, 48)).save(wide)
    Image.new("RGB", (48, 80)).save(tall)
    Image.new("RGB", (80, 48)).save(wide2)

    batched = backend_main.run_model_detections_batch(
        FakeDetector(), [wide, tall, wide2], 0.1, ["r0", "r1", "r2"]
    )

    assert calls == [([str(wide), str(wide2)], 2), ([str(tall)], 1)]
    assert [[box["id"] for box in boxes] for boxes in batched] == [
        ["wide-infer-r0-0"],
        ["tall-infer-r1-0"],
        ["wide2-infer-r2-0"],
    ]



def test_thumbnail_endpoint_creates_scaled_preview_once(monkeypatch, tmp_path):
    from PIL import Image

    source = tmp_path / "street.jpg"
    Image.new("RGB", (1024, 576), (40, 120, 110)).save(source)
    cache_dir = tmp_path / "thumbnails"
    monkeypatch.setattr(backend_main, "resolve_dataset_image", lambda image: source)
    monkeypatch.setattr(backend_main, "THUMBNAIL_DIR", cache_dir)

    first = backend_main.thumbnail(
        "data/expanded_coverage/images/street.jpg", 480, {"username": "tester"}
    )
    second = backend_main.thumbnail(
        "data/expanded_coverage/images/street.jpg", 480, {"username": "tester"}
    )

    assert first.media_type == "image/jpeg"
    assert first.path == second.path
    assert Path(first.path).is_file()
    with Image.open(first.path) as preview:
        assert preview.size == (480, 270)
    assert len(list(cache_dir.iterdir())) == 1

    close_up = backend_main.thumbnail("street.jpg", 480, {"username": "tester"}, box="980,500,1024,560")
    assert close_up.path != first.path
    with Image.open(close_up.path) as preview:
        assert preview.size == (320, 240)
    for bad_box in ("1,2,3", "9,0,1,5", "a,b,c,d", "nan,0,1,1"):
        with pytest.raises(HTTPException) as error:
            backend_main.thumbnail("street.jpg", 480, {"username": "tester"}, box=bad_box)
        assert error.value.status_code == 422


def _patch_place_environment(monkeypatch, tmp_path):
    root = tmp_path
    boundaries = root / "district_boundaries.json"
    boundaries.write_text(json.dumps({
        "Düzce|Düzce Merkez": _square_geometry(31.0, 40.75, 31.35, 40.95),
        "Düzce|Akçakoca": _square_geometry(31.0, 41.0, 31.3, 41.2),
    }), encoding="utf-8")
    place_dir = root / "data" / "place_queries"
    monkeypatch.setattr(backend_main, "ROOT", root)
    monkeypatch.setattr(backend_main, "PLACE_QUERY_DIR", place_dir)
    monkeypatch.setattr(backend_main, "PLACE_QUERY_IMAGE_DIR", place_dir / "images")
    monkeypatch.setattr(backend_main, "PLACE_QUERY_METADATA_PATH", place_dir / "metadata.json")
    monkeypatch.setattr(backend_main, "IMAGE_DIR", root / "data" / "ground_truth_150" / "images")
    monkeypatch.setattr(backend_main, "LABEL_DIR", root / "data" / "ground_truth_150" / "labels")
    monkeypatch.setattr(backend_main, "EXPANDED_IMAGE_DIR", root / "data" / "expanded_coverage" / "images")
    (root / "data" / "ground_truth_150" / "images").mkdir(parents=True, exist_ok=True)
    (root / "data" / "ground_truth_150" / "labels").mkdir(parents=True, exist_ok=True)
    (root / "data" / "expanded_coverage" / "images").mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(backend_main, "IMAGE_METADATA_PATH", root / "missing-gt-metadata.json")
    monkeypatch.setattr(backend_main, "EXPANDED_METADATA_PATH", root / "missing-expanded-metadata.json")
    monkeypatch.setattr(backend_main, "DETECTION_PATH", root / "results" / "detections.json")
    monkeypatch.setattr(backend_main, "INFERENCE_RESULTS_PATH", root / "results" / "inference_results.json")
    monkeypatch.setattr(backend_main, "THUMBNAIL_DIR", root / "thumbnails")
    monkeypatch.setattr(backend_main, "DISTRICT_BOUNDARIES_PATH", boundaries)
    monkeypatch.setattr(backend_main, "_place_search_cache", {})
    monkeypatch.setattr(backend_main, "_nominatim_throttle", {"last": 0.0})
    monkeypatch.setattr(backend_main, "wait_for_nominatim_slot", lambda: None)
    monkeypatch.setattr(backend_main, "AUTH_DB_PATH", root / "users.sqlite3")
    monkeypatch.setattr(backend_main, "load_statuses", lambda: {})


def test_place_search_filters_to_duzce_and_caches_results(monkeypatch, tmp_path):
    import requests

    _patch_place_environment(monkeypatch, tmp_path)
    calls = []

    def fake_get(url, params=None, headers=None, timeout=None):
        calls.append({"url": url, "params": dict(params or {}), "headers": dict(headers or {})})
        return SimpleNamespace(status_code=200, json=lambda: [
            {
                "name": "Düzce Üniversitesi",
                "display_name": "Düzce Üniversitesi, Düzce Merkez, Düzce, Türkiye",
                "lat": "40.9047",
                "lon": "31.1794",
                "type": "university",
            },
            {
                "name": "Akçakoca Limanı",
                "display_name": "Akçakoca Limanı, Akçakoca, Düzce, Türkiye",
                "lat": "41.05",
                "lon": "31.12",
                "type": "harbour",
            },
            {
                "name": "Sakarya Köprüsü",
                "display_name": "Sakarya Köprüsü, Sakarya, Türkiye",
                "lat": "40.70",
                "lon": "30.40",
                "type": "bridge",
            },
        ])

    monkeypatch.setattr(backend_main.requests, "get", fake_get)

    result = backend_main.search_places("Düzce Üniversitesi", user={"role": "viewer"})
    assert result["query"] == "Düzce Üniversitesi"
    assert [item["name"] for item in result["results"]] == ["Düzce Üniversitesi", "Akçakoca Limanı"]
    assert result["results"][0]["district"] == "Düzce Merkez"
    assert result["results"][1]["district"] == "Akçakoca"
    assert calls[0]["url"] == backend_main.NOMINATIM_SEARCH_URL
    assert calls[0]["params"]["q"] == "Düzce Üniversitesi"
    assert calls[0]["params"]["countrycodes"] == "tr"
    assert calls[0]["params"]["accept-language"] == "tr"
    assert "DuzceAccessibilityReview" in calls[0]["headers"]["User-Agent"]

    cached = backend_main.search_places("Düzce Üniversitesi", user={"role": "viewer"})
    assert cached == result
    assert len(calls) == 1

    monkeypatch.setattr(backend_main.requests, "get", lambda *args, **kwargs: (
        calls.append({"params": dict(kwargs.get("params") or {})})
        or SimpleNamespace(status_code=200, json=lambda: [])
    ))
    empty = backend_main.search_places("Akçakoca merkez", user={"role": "viewer"})
    assert empty["results"] == []
    assert calls[-1]["params"]["q"] == "Akçakoca merkez, Düzce"

    with pytest.raises(HTTPException) as error:
        backend_main.search_places("a", user={"role": "viewer"})
    assert error.value.status_code == 422
    with pytest.raises(HTTPException) as error:
        backend_main.search_places("   ", user={"role": "viewer"})
    assert error.value.status_code == 422

    def failing_get(*args, **kwargs):
        raise requests.RequestException("offline")

    monkeypatch.setattr(backend_main.requests, "get", failing_get)
    with pytest.raises(HTTPException) as error:
        backend_main.search_places("Kaynaşlı", user={"role": "viewer"})
    assert error.value.status_code == 502


def test_place_photo_validates_duzce_bounds_token_and_missing_imagery(monkeypatch, tmp_path):
    _patch_place_environment(monkeypatch, tmp_path)
    monkeypatch.setattr(backend_main, "mapillary_access_token", lambda: "test-token")

    with pytest.raises(HTTPException) as error:
        backend_main.capture_place_photo(40.70, 30.40, user={"role": "reviewer"})
    assert error.value.status_code == 422

    monkeypatch.setattr(backend_main, "mapillary_access_token", lambda: "")
    with pytest.raises(HTTPException) as error:
        backend_main.capture_place_photo(40.85, 31.15, user={"role": "reviewer"})
    assert error.value.status_code == 503

    monkeypatch.setattr(backend_main, "mapillary_access_token", lambda: "test-token")
    calls = []

    def empty_get(url, params=None, headers=None, timeout=None):
        calls.append({"url": url, "params": dict(params or {}), "headers": dict(headers or {})})
        return SimpleNamespace(status_code=200, json=lambda: {"data": []})

    monkeypatch.setattr(backend_main.requests, "get", empty_get)
    with pytest.raises(HTTPException) as error:
        backend_main.capture_place_photo(40.85, 31.15, user={"role": "reviewer"})
    assert error.value.status_code == 404
    assert len(calls) == len(backend_main.PLACE_PHOTO_SEARCH_RADII_METERS)
    assert len({call["params"]["bbox"] for call in calls}) == len(calls)
    assert all(call["url"] == backend_main.MAPILLARY_IMAGES_URL for call in calls)
    assert calls[0]["headers"]["Authorization"] == "OAuth test-token"
    assert "geometry" in calls[0]["params"]["fields"]

    monkeypatch.setattr(
        backend_main.requests,
        "get",
        lambda *args, **kwargs: SimpleNamespace(status_code=401, json=lambda: {"error": {}}),
    )
    with pytest.raises(HTTPException) as error:
        backend_main.capture_place_photo(40.85, 31.15, user={"role": "reviewer"})
    assert error.value.status_code == 503


def test_place_photo_downloads_nearest_image_and_integrates_with_dataset(monkeypatch, tmp_path):
    from PIL import Image

    _patch_place_environment(monkeypatch, tmp_path)
    monkeypatch.setattr(backend_main, "mapillary_access_token", lambda: "test-token")
    calls = []

    def fake_get(url, params=None, headers=None, timeout=None):
        calls.append({"url": url, "params": dict(params or {}), "headers": dict(headers or {})})
        if url == backend_main.MAPILLARY_IMAGES_URL:
            return SimpleNamespace(status_code=200, json=lambda: {"data": [
                {
                    "id": "222",
                    "geometry": {"type": "Point", "coordinates": [31.1512, 40.8512]},
                    "thumb_1024_url": "https://example.test/thumb-222.jpg",
                    "compass_angle": 90,
                    "captured_at": 1740000000000,
                    "on_foot": False,
                },
                {
                    "id": "111",
                    "geometry": {"type": "Point", "coordinates": [31.1502, 40.8502]},
                    "thumb_1024_url": "https://example.test/thumb-111.jpg",
                    "compass_angle": 180,
                    "captured_at": RECENT_CAPTURED_AT,
                    "on_foot": True,
                },
            ]})
        buffer = io.BytesIO()
        Image.new("RGB", (64, 40), (30, 110, 100)).save(buffer, format="PNG")
        return SimpleNamespace(status_code=200, content=buffer.getvalue())

    monkeypatch.setattr(backend_main.requests, "get", fake_get)

    result = backend_main.capture_place_photo(40.85, 31.15, user={"role": "reviewer"})

    assert result["status"] == "added"
    assert result["added"] is True
    assert result["already_available"] is False
    assert result["mapillary_id"] == "111"
    assert result["image"] == "data/place_queries/images/place-111.jpg"
    assert result["district"] == "Düzce Merkez"
    assert result["source"] == backend_main.PLACE_SOURCE_LABEL
    assert result["latitude"] == 40.8502 and result["longitude"] == 31.1502
    assert 0 < result["distance_m"] < 100
    assert result["fallback"] is False
    assert result["captured_at"] == RECENT_CAPTURED_AT
    assert result["on_foot"] is True
    assert len(calls) == 2
    assert calls[0]["url"] == backend_main.MAPILLARY_IMAGES_URL
    assert calls[1]["url"] == "https://example.test/thumb-111.jpg"
    assert calls[1]["headers"]["User-Agent"] == backend_main.HTTP_USER_AGENT
    assert set(calls[0]["params"]) == {"bbox", "fields", "limit"}
    assert calls[0]["params"]["limit"] == backend_main.MAPILLARY_RESULT_LIMIT

    image_path = tmp_path / "data" / "place_queries" / "images" / "place-111.jpg"
    assert image_path.is_file()
    with Image.open(image_path) as saved:
        assert saved.format == "JPEG"
        assert saved.size == (64, 40)

    metadata = json.loads(
        (tmp_path / "data" / "place_queries" / "metadata.json").read_text(encoding="utf-8")
    )
    assert len(metadata) == 1
    assert metadata[0]["id"] == "111"
    assert metadata[0]["city"] == "Düzce"
    assert metadata[0]["district"] == "Düzce Merkez"
    assert metadata[0]["geometry"]["coordinates"] == [31.1502, 40.8502]
    assert metadata[0]["query_latitude"] == 40.85
    assert metadata[0]["source"] == backend_main.PLACE_SOURCE_LABEL

    points = backend_main.load_geo_points()
    assert len(points) == 1
    assert points[0]["image"] == "data/place_queries/images/place-111.jpg"
    assert points[0]["district"] == "Düzce Merkez"
    assert points[0]["source"] == backend_main.PLACE_SOURCE_LABEL
    assert points[0]["captured_at"] == RECENT_CAPTURED_AT
    assert points[0]["latitude"] == 40.8502

    records = backend_main.load_records()
    assert records == [{
        "image": "data/place_queries/images/place-111.jpg",
        "city": "Düzce",
        "district": "Düzce Merkez",
        "detections": [],
        "analysis_status": "not_analyzed",
    }]
    assert backend_main.resolve_dataset_image(result["image"]) == image_path.resolve()

    geo_points = backend_main.geo_images(user={"role": "viewer"})
    assert len(geo_points) == 1
    assert geo_points[0]["analysis_status"] == "not_analyzed"
    assert geo_points[0]["problem_count"] == 0

    preview = backend_main.thumbnail(result["image"], 320, {"username": "tester"})
    assert Path(preview.path).is_file()

    again = backend_main.capture_place_photo(40.85, 31.15, user={"role": "reviewer"})
    assert again["status"] == "already_available"
    assert again["added"] is False
    assert again["already_available"] is True
    assert again["image"] == "data/place_queries/images/place-111.jpg"
    assert len(calls) == 2
    assert calls[-1]["url"] == "https://example.test/thumb-111.jpg"
    assert len(json.loads(
        (tmp_path / "data" / "place_queries" / "metadata.json").read_text(encoding="utf-8")
    )) == 1


def test_place_photo_reuses_existing_dataset_frame_without_duplicate(monkeypatch, tmp_path):
    from PIL import Image

    _patch_place_environment(monkeypatch, tmp_path)
    monkeypatch.setattr(backend_main, "mapillary_access_token", lambda: "test-token")
    existing_image = tmp_path / "data" / "expanded_coverage" / "images" / "duzce-999.jpg"
    Image.new("RGB", (32, 24), (10, 20, 30)).save(existing_image)
    (tmp_path / "expanded_metadata.json").write_text(json.dumps([{
        "id": "999",
        "city": "Düzce",
        "district": "Düzce Merkez",
        "filepath": "data/expanded_coverage/images/duzce-999.jpg",
        "geometry": {"type": "Point", "coordinates": [31.1501, 40.8501]},
        "captured_at": RECENT_CAPTURED_AT,
    }]), encoding="utf-8")
    monkeypatch.setattr(backend_main, "EXPANDED_METADATA_PATH", tmp_path / "expanded_metadata.json")
    downloads = []

    def fake_get(url, params=None, headers=None, timeout=None):
        if url == backend_main.MAPILLARY_IMAGES_URL:
            return SimpleNamespace(status_code=200, json=lambda: {"data": [{
                "id": "999",
                "geometry": {"type": "Point", "coordinates": [31.1501, 40.8501]},
                "thumb_1024_url": "https://example.test/thumb-999.jpg",
                "compass_angle": 45,
                "captured_at": RECENT_CAPTURED_AT,
                "on_foot": True,
            }]})
        downloads.append(url)
        return SimpleNamespace(status_code=200, content=b"")

    monkeypatch.setattr(backend_main.requests, "get", fake_get)

    result = backend_main.capture_place_photo(40.85, 31.15, user={"role": "reviewer"})

    assert result["status"] == "already_available"
    assert result["already_available"] is True
    assert result["image"] == "data/expanded_coverage/images/duzce-999.jpg"
    assert result["mapillary_id"] == "999"
    assert result["district"] == "Düzce Merkez"
    assert downloads == []
    assert not (tmp_path / "data" / "place_queries").exists()


def test_place_photo_deduplicates_nearby_neighbor_frames(monkeypatch, tmp_path):
    from PIL import Image

    _patch_place_environment(monkeypatch, tmp_path)
    monkeypatch.setattr(backend_main, "mapillary_access_token", lambda: "test-token")
    downloads = []
    image_requests = []

    def fake_get(url, params=None, headers=None, timeout=None):
        if url == backend_main.MAPILLARY_IMAGES_URL:
            image_requests.append(dict(params or {}))
            frame_id = "555" if len(image_requests) == 1 else "556"
            coordinates = [31.1502, 40.8502] if frame_id == "555" else [31.15038, 40.85038]
            return SimpleNamespace(status_code=200, json=lambda: {"data": [{
                "id": frame_id,
                "geometry": {"type": "Point", "coordinates": coordinates},
                "thumb_1024_url": f"https://example.test/thumb-{frame_id}.jpg",
                "captured_at": RECENT_CAPTURED_AT,
            }]})
        downloads.append(url)
        buffer = io.BytesIO()
        Image.new("RGB", (40, 30), (20, 120, 90)).save(buffer, format="JPEG")
        return SimpleNamespace(status_code=200, content=buffer.getvalue())

    monkeypatch.setattr(backend_main.requests, "get", fake_get)

    first = backend_main.capture_place_photo(40.85, 31.15, user={"role": "reviewer"})
    assert first["added"] is True
    assert first["image"] == "data/place_queries/images/place-555.jpg"
    assert downloads == ["https://example.test/thumb-555.jpg"]

    second = backend_main.capture_place_photo(40.851, 31.151, user={"role": "reviewer"})
    assert second["status"] == "already_available"
    assert second["mapillary_id"] == "555"
    assert second["image"] == "data/place_queries/images/place-555.jpg"
    assert len(image_requests) == 2
    assert len(downloads) == 1
    metadata = json.loads(
        (tmp_path / "data" / "place_queries" / "metadata.json").read_text(encoding="utf-8")
    )
    assert [item["id"] for item in metadata] == ["555"]


def test_place_photo_reuses_previous_query_for_same_point(monkeypatch, tmp_path):
    from PIL import Image

    _patch_place_environment(monkeypatch, tmp_path)
    monkeypatch.setattr(backend_main, "mapillary_access_token", lambda: "test-token")
    downloads = []
    image_requests = []

    def fake_get(url, params=None, headers=None, timeout=None):
        if url == backend_main.MAPILLARY_IMAGES_URL:
            image_requests.append(dict(params or {}))
            if len(image_requests) <= 3:
                return SimpleNamespace(status_code=200, json=lambda: {"data": [{
                    "id": "666",
                    "geometry": {"type": "Point", "coordinates": [31.156, 40.855]},
                    "thumb_1024_url": "https://example.test/thumb-666.jpg",
                    "captured_at": RECENT_CAPTURED_AT,
                    "on_foot": False,
                }]})
            return SimpleNamespace(status_code=200, json=lambda: {"data": [{
                "id": "667",
                "geometry": {"type": "Point", "coordinates": [31.152, 40.852]},
                "thumb_1024_url": "https://example.test/thumb-667.jpg",
            }]})
        downloads.append(url)
        buffer = io.BytesIO()
        Image.new("RGB", (40, 30), (60, 60, 120)).save(buffer, format="JPEG")
        return SimpleNamespace(status_code=200, content=buffer.getvalue())

    monkeypatch.setattr(backend_main.requests, "get", fake_get)

    first = backend_main.capture_place_photo(40.85, 31.15, user={"role": "reviewer"})
    assert first["added"] is True
    assert first["image"] == "data/place_queries/images/place-666.jpg"
    assert first["fallback"] is True

    second = backend_main.capture_place_photo(40.8502, 31.1501, user={"role": "reviewer"})
    assert second["status"] == "already_available"
    assert second["already_available"] is True
    assert second["mapillary_id"] == "666"
    assert second["image"] == "data/place_queries/images/place-666.jpg"
    assert second["fallback"] is True
    assert len(image_requests) == 3
    assert len(downloads) == 1
    metadata = json.loads(
        (tmp_path / "data" / "place_queries" / "metadata.json").read_text(encoding="utf-8")
    )
    assert [item["id"] for item in metadata] == ["666"]


def test_place_photo_falls_back_to_wider_radius_and_handles_bad_photo(monkeypatch, tmp_path):
    _patch_place_environment(monkeypatch, tmp_path)
    monkeypatch.setattr(backend_main, "mapillary_access_token", lambda: "test-token")
    search_calls = []

    def get_with_fallback(url, params=None, headers=None, timeout=None):
        if url == backend_main.MAPILLARY_IMAGES_URL:
            search_calls.append(dict(params or {}))
            if len(search_calls) == 1:
                return SimpleNamespace(status_code=200, json=lambda: {"data": []})
            return SimpleNamespace(status_code=200, json=lambda: {"data": [{
                "id": "333",
                "geometry": {"type": "Point", "coordinates": [31.156, 40.855]},
                "thumb_1024_url": "https://example.test/thumb-333.jpg",
            }]})
        return SimpleNamespace(status_code=200, content=b"not-an-image")

    monkeypatch.setattr(backend_main.requests, "get", get_with_fallback)

    with pytest.raises(HTTPException) as error:
        backend_main.capture_place_photo(40.85, 31.15, user={"role": "reviewer"})
    assert error.value.status_code == 502
    assert len(search_calls) == len(backend_main.PLACE_PHOTO_SEARCH_RADII_METERS)
    assert not (tmp_path / "data" / "place_queries" / "metadata.json").exists()

    monkeypatch.setattr(
        backend_main.requests,
        "get",
        lambda *args, **kwargs: SimpleNamespace(status_code=500, json=lambda: {}),
    )
    with pytest.raises(HTTPException) as error:
        backend_main.capture_place_photo(40.85, 31.15, user={"role": "reviewer"})
    assert error.value.status_code == 502


def test_place_photo_reports_far_fallback_honestly(monkeypatch, tmp_path):
    from PIL import Image

    _patch_place_environment(monkeypatch, tmp_path)
    monkeypatch.setattr(backend_main, "mapillary_access_token", lambda: "test-token")
    search_calls = []

    def fake_get(url, params=None, headers=None, timeout=None):
        if url == backend_main.MAPILLARY_IMAGES_URL:
            search_calls.append(dict(params or {}))
            if len(search_calls) == 1:
                return SimpleNamespace(status_code=200, json=lambda: {"data": []})
            return SimpleNamespace(status_code=200, json=lambda: {"data": [{
                "id": "444",
                "geometry": {"type": "Point", "coordinates": [31.156, 40.855]},
                "thumb_1024_url": "https://example.test/thumb-444.jpg",
            }]})
        buffer = io.BytesIO()
        Image.new("RGB", (48, 32), (90, 90, 90)).save(buffer, format="JPEG")
        return SimpleNamespace(status_code=200, content=buffer.getvalue())

    monkeypatch.setattr(backend_main.requests, "get", fake_get)

    result = backend_main.capture_place_photo(40.85, 31.15, user={"role": "reviewer"})
    assert len(search_calls) == len(backend_main.PLACE_PHOTO_SEARCH_RADII_METERS)
    assert result["status"] == "added"
    assert result["mapillary_id"] == "444"
    assert result["fallback"] is True
    assert 700 < result["distance_m"] < 900


def test_citizen_report_tracking_code_and_public_nearby_check(monkeypatch, tmp_path):
    from PIL import Image

    database = tmp_path / "users.sqlite3"
    photo_dir = tmp_path / "citizen_photos"
    monkeypatch.setattr(backend_main, "AUTH_DB_PATH", database)
    monkeypatch.setattr(backend_main, "CITIZEN_PHOTO_DIR", photo_dir)
    monkeypatch.setattr(backend_main, "_citizen_report_attempts", {})
    monkeypatch.setattr(backend_main, "CITIZEN_REPORTS_PER_HOUR", 20)
    monkeypatch.setattr(backend_main, "load_geo_points", lambda: [
        {"image": "data/expanded_coverage/images/near.jpg", "latitude": 40.8406, "longitude": 31.1600},
        {"image": "data/expanded_coverage/images/far.jpg", "latitude": 40.95, "longitude": 31.30},
    ])
    backend_main.create_local_user("reviewer1", "secure-test-password", "reviewer")
    user = {"id": 1, "username": "reviewer1", "role": "reviewer"}
    image_buffer = io.BytesIO()
    Image.new("RGB", (4, 3), color="blue").save(image_buffer, format="PNG")
    photo_data = "data:image/png;base64," + base64.b64encode(image_buffer.getvalue()).decode("ascii")

    def submit(category, description, latitude, longitude):
        payload = backend_main.CitizenReportRequest(
            category=category,
            description=description,
            latitude=latitude,
            longitude=longitude,
            photo_data=photo_data,
        )
        return backend_main.create_citizen_report(
            payload,
            SimpleNamespace(client=SimpleNamespace(host="192.0.2.10")),
        )

    near_report = submit("obstacle", "Kaldırımda geçişi kapatan engel var.", 40.84, 31.16)
    neighbor_report = submit("missing_ramp", "Kaldırımda rampa eksik görünüyor.", 40.8402, 31.1601)
    submit("other", "Uzak bir noktada erişim sorunu var.", 40.90, 31.30)
    rejected_report = submit("surface_problem", "Bozuk yüzey olduğu bildirildi.", 40.8401, 31.16005)

    code = near_report["tracking_code"]
    assert len(code) == 8
    assert set(code) <= set(backend_main.TRACKING_CODE_ALPHABET)
    assert len({near_report["tracking_code"], neighbor_report["tracking_code"], rejected_report["tracking_code"]}) == 3

    tracked = backend_main.track_citizen_report(f" {code[:4].lower()}-{code[4:].lower()} ")
    assert set(tracked) == {
        "tracking_code",
        "tracking_code_display",
        "category",
        "status",
        "work_order_status",
        "created_at",
        "updated_at",
    }
    assert tracked["tracking_code"] == code
    assert tracked["tracking_code_display"] == f"{code[:4]}-{code[4:]}"
    assert tracked["category"] == "obstacle"
    assert tracked["status"] == "new"
    assert tracked["work_order_status"] is None

    used_codes = {row["tracking_code"] for row in backend_main.citizen_report_rows()}
    unused_code = next(
        letter * 8 for letter in backend_main.TRACKING_CODE_ALPHABET if letter * 8 not in used_codes
    )
    for bad_code in ("ABCD", unused_code):
        with pytest.raises(HTTPException) as error:
            backend_main.track_citizen_report(bad_code)
        assert error.value.status_code == 404

    backend_main.update_citizen_report(
        near_report["id"],
        backend_main.CitizenReportStatusRequest(status="under_review"),
        user=user,
    )
    assert backend_main.track_citizen_report(code)["status"] == "under_review"

    backend_main.update_citizen_report(
        rejected_report["id"],
        backend_main.CitizenReportStatusRequest(status="rejected"),
        user=user,
    )

    order = backend_main.create_work_order(
        near_report["id"],
        backend_main.WorkOrderCreateRequest(department="Fen İşleri"),
        user=user,
    )
    tracked_after_order = backend_main.track_citizen_report(code)
    assert tracked_after_order["status"] == "work_order_created"
    assert tracked_after_order["work_order_status"] == "assigned"

    completed = backend_main.update_work_order(
        order["id"],
        backend_main.WorkOrderUpdateRequest(status="completed", resolution_note="Engel kaldırıldı."),
        user=user,
    )
    tracked_after_completion = backend_main.track_citizen_report(code)
    assert tracked_after_completion["status"] == "work_order_created"
    assert tracked_after_completion["work_order_status"] == "completed"
    assert tracked_after_completion["updated_at"] == completed["updated_at"]
    rows = {row["id"]: row for row in backend_main.citizen_report_rows()}
    assert rows[near_report["id"]]["tracking_code"] == code

    nearby = backend_main.nearby_citizen_reports(40.84, 31.16)
    assert nearby["radius_m"] == 75.0
    assert nearby["frame_radius_m"] == 75.0
    assert nearby["report_count"] == 2
    assert [item["category"] for item in nearby["reports"]] == ["obstacle", "missing_ramp"]
    assert nearby["reports"][0]["status"] == "work_order_created"
    assert nearby["reports"][0]["work_order_status"] == "completed"
    assert nearby["reports"][0]["distance_m"] == 0
    assert 20 < nearby["reports"][1]["distance_m"] < 30
    assert set(nearby["reports"][0]) == {"category", "status", "work_order_status", "distance_m", "created_at"}
    assert nearby["frames"]["count"] == 1
    assert 60 < nearby["frames"]["nearest_m"] < 75

    empty = backend_main.nearby_citizen_reports(40.70, 31.00)
    assert empty["report_count"] == 0
    assert empty["reports"] == []
    assert empty["frames"] == {"count": 0, "nearest_m": None}


def test_citizen_report_work_order_verification_uses_report_photo_as_before(monkeypatch, tmp_path):
    from PIL import Image

    _patch_place_environment(monkeypatch, tmp_path)
    database = tmp_path / "users.sqlite3"
    photo_dir = tmp_path / "citizen_photos"
    monkeypatch.setattr(backend_main, "AUTH_DB_PATH", database)
    monkeypatch.setattr(backend_main, "CITIZEN_PHOTO_DIR", photo_dir)
    monkeypatch.setattr(backend_main, "_citizen_report_attempts", {})
    monkeypatch.setattr(backend_main, "mapillary_access_token", lambda: "test-token")
    monkeypatch.setattr(backend_main, "load_records", lambda: [])
    backend_main.create_local_user("reviewer1", "secure-test-password", "reviewer")
    user = {"id": 1, "username": "reviewer1", "role": "reviewer"}

    image_buffer = io.BytesIO()
    Image.new("RGB", (4, 3), color="blue").save(image_buffer, format="PNG")
    photo_data = "data:image/png;base64," + base64.b64encode(image_buffer.getvalue()).decode("ascii")
    public_report = backend_main.create_citizen_report(
        backend_main.CitizenReportRequest(
            category="missing_ramp",
            description="Kaldırımda rampa eksik, tekerlekli sandalye geçemiyor.",
            latitude=40.84,
            longitude=31.16,
            photo_data=photo_data,
        ),
        SimpleNamespace(client=SimpleNamespace(host="192.0.2.21")),
    )
    report_id = public_report["id"]
    backend_main.update_citizen_report(
        report_id,
        backend_main.CitizenReportStatusRequest(status="under_review"),
        user=user,
    )
    order = backend_main.create_work_order(
        report_id,
        backend_main.WorkOrderCreateRequest(department="Fen İşleri"),
        user=user,
    )
    order_id = order["id"]
    downloads = []

    def fake_get(url, params=None, headers=None, timeout=None):
        if url == backend_main.MAPILLARY_IMAGES_URL:
            return SimpleNamespace(status_code=200, json=lambda: {"data": [{
                "id": "900",
                "geometry": {"type": "Point", "coordinates": [31.1602, 40.8402]},
                "thumb_1024_url": "https://example.test/thumb-900.jpg",
                "compass_angle": 45,
                "captured_at": 1552581385067,
                "on_foot": True,
            }]})
        downloads.append(url)
        buffer = io.BytesIO()
        Image.new("RGB", (48, 32), (20, 120, 90)).save(buffer, format="PNG")
        return SimpleNamespace(status_code=200, content=buffer.getvalue())

    monkeypatch.setattr(backend_main.requests, "get", fake_get)

    with pytest.raises(HTTPException) as error:
        backend_main.start_work_order_verification(order_id, user=user)
    assert error.value.status_code == 409

    backend_main.update_work_order(
        order_id,
        backend_main.WorkOrderUpdateRequest(status="completed", resolution_note="Rampa beton dökülerek yapıldı."),
        user=user,
    )
    verification = backend_main.start_work_order_verification(order_id, user=user)
    assert verification["mapillary_id"] == "900"
    assert verification["image"] == "data/place_queries/images/place-900.jpg"
    assert verification["verdict"] == ""
    assert verification["captured_after_work"] is False
    assert 25 < verification["distance_m"] < 31
    assert verification["captured_at"] == 1552581385067
    assert verification["before"] == {
        "kind": "citizen_photo",
        "image": "",
        "report_id": report_id,
        "photo_available": True,
        "captured_at": public_report["created_at"] * 1000,
    }
    assert downloads == ["https://example.test/thumb-900.jpg"]
    assert (tmp_path / "data" / "place_queries" / "images" / "place-900.jpg").is_file()
    metadata = json.loads(
        (tmp_path / "data" / "place_queries" / "metadata.json").read_text(encoding="utf-8")
    )
    assert [item["id"] for item in metadata] == ["900"]
    assert metadata[0]["source"] == backend_main.VERIFICATION_SOURCE_LABEL
    assert metadata[0]["work_order_id"] == order_id
    assert metadata[0]["query_latitude"] == 40.84
    assert metadata[0]["query_longitude"] == 31.16

    with pytest.raises(HTTPException) as error:
        backend_main.decide_work_order_verification(
            order_id,
            backend_main.WorkOrderVerificationRequest(verdict="resolved", note="Rampa yerinde, geçiş açık."),
            user=user,
        )
    assert error.value.status_code == 409
    assert "çalışma sonrasını göstermediği" in error.value.detail
    still_completed = backend_main.work_order_by_id(order_id)
    assert still_completed["status"] == "completed"
    assert still_completed["verification"]["verdict"] == ""
    decided = backend_main.decide_work_order_verification(
        order_id,
        backend_main.WorkOrderVerificationRequest(verdict="ongoing", note="Rampa hâlâ yok."),
        user=user,
    )
    assert decided["verdict"] == "ongoing"
    assert decided["status"] == "in_progress"
    order_row = backend_main.work_order_by_id(order_id)
    assert order_row["status"] == "in_progress"
    assert order_row["completed_at"] is None
    assert order_row["verification"]["verdict"] == "ongoing"
    assert order_row["verification"]["note"] == "Rampa hâlâ yok."
    assert order_row["verification"]["decided_at"] == decided["updated_at"]
    with sqlite3.connect(database) as connection:
        events = connection.execute(
            "SELECT old_status, new_status, note FROM work_order_events WHERE work_order_id = ? ORDER BY id",
            (order_id,),
        ).fetchall()
    assert events[-1] == ("completed", "in_progress", "Çözüm doğrulaması: sorun devam ediyor — Rampa hâlâ yok.")
    tracked = backend_main.track_citizen_report(public_report["tracking_code"])
    assert tracked["status"] == "work_order_created"
    assert tracked["work_order_status"] == "in_progress"


def test_finding_work_order_solution_verification_prefers_after_work_photo(monkeypatch, tmp_path):
    from PIL import Image

    _patch_place_environment(monkeypatch, tmp_path)
    database = tmp_path / "users.sqlite3"
    monkeypatch.setattr(backend_main, "AUTH_DB_PATH", database)
    monkeypatch.setattr(backend_main, "mapillary_access_token", lambda: "test-token")
    backend_main.create_local_user("reviewer1", "secure-test-password", "reviewer")
    user = {"id": 1, "username": "reviewer1", "role": "reviewer"}

    original_captured_at = RECENT_CAPTURED_AT
    expanded_metadata = tmp_path / "expanded-metadata.json"
    expanded_metadata.write_text(json.dumps([{
        "id": "777",
        "city": "Düzce",
        "district": "Düzce Merkez",
        "filepath": "data/expanded_coverage/images/duzce-777.jpg",
        "geometry": {"type": "Point", "coordinates": [31.15, 40.85]},
        "captured_at": original_captured_at,
    }]), encoding="utf-8")
    monkeypatch.setattr(backend_main, "EXPANDED_METADATA_PATH", expanded_metadata)
    Image.new("RGB", (32, 24), (70, 70, 70)).save(
        tmp_path / "data" / "expanded_coverage" / "images" / "duzce-777.jpg",
        format="JPEG",
    )
    record = {
        "image": "data/expanded_coverage/images/duzce-777.jpg",
        "city": "Düzce",
        "detections": [{
            "id": "obstacle-1",
            "class_id": 2,
            "class_name": "obstacle",
            "confidence": 0.9,
            "bbox": [0, 0, 10, 10],
        }],
    }
    monkeypatch.setattr(backend_main, "load_records", lambda: [record])
    monkeypatch.setattr(backend_main, "load_statuses", lambda: {"obstacle-1": {"status": "approved"}})

    order = backend_main.create_finding_work_order(
        "obstacle-1",
        backend_main.WorkOrderCreateRequest(department="Fen İşleri"),
        user=user,
    )
    order_id = order["id"]

    def mapillary_item(photo_id, coordinates, captured_at):
        return {
            "id": photo_id,
            "geometry": {"type": "Point", "coordinates": coordinates},
            "thumb_1024_url": f"https://example.test/thumb-{photo_id}.jpg",
            "compass_angle": 10,
            "captured_at": captured_at,
            "on_foot": False,
        }

    def build_items(include_after_work=False, only_original=False):
        items = [
            mapillary_item("777", [31.15, 40.85], original_captured_at),
            mapillary_item("778", [31.15002, 40.85002], original_captured_at + 36000),
            mapillary_item("779", [31.15030, 40.85030], original_captured_at),
        ]
        if include_after_work:
            items.append(mapillary_item("781", [31.15050, 40.85050], 1900000000000))
        if only_original:
            return [items[0]]
        return items

    downloads = []
    chart = {"items": build_items()}

    def fake_get(url, params=None, headers=None, timeout=None):
        if url == backend_main.MAPILLARY_IMAGES_URL:
            return SimpleNamespace(status_code=200, json=lambda: {"data": chart["items"]})
        downloads.append(url)
        buffer = io.BytesIO()
        Image.new("RGB", (48, 32), (20, 120, 90)).save(buffer, format="PNG")
        return SimpleNamespace(status_code=200, content=buffer.getvalue())

    monkeypatch.setattr(backend_main.requests, "get", fake_get)

    with pytest.raises(HTTPException) as error:
        backend_main.start_work_order_verification(order_id, user=user)
    assert error.value.status_code == 409

    completed = backend_main.update_work_order(
        order_id,
        backend_main.WorkOrderUpdateRequest(
            status="completed",
            resolution_note="Kaldırım kenarındaki engel kaldırıldı.",
        ),
        user=user,
    )
    assert completed["completed_at"] is not None

    first = backend_main.start_work_order_verification(order_id, user=user)
    assert first["mapillary_id"] == "779"
    assert first["image"] == "data/place_queries/images/place-779.jpg"
    assert first["captured_after_work"] is False
    assert 40 < first["distance_m"] < 44
    assert first["before"] == {
        "kind": "finding_frame",
        "image": "data/expanded_coverage/images/duzce-777.jpg",
        "report_id": None,
        "photo_available": True,
        "captured_at": original_captured_at,
    }
    assert downloads == ["https://example.test/thumb-779.jpg"]
    metadata = json.loads(
        (tmp_path / "data" / "place_queries" / "metadata.json").read_text(encoding="utf-8")
    )
    assert [item["id"] for item in metadata] == ["779"]
    assert metadata[0]["source"] == backend_main.VERIFICATION_SOURCE_LABEL
    assert metadata[0]["work_order_id"] == order_id

    with pytest.raises(HTTPException) as error:
        backend_main.decide_work_order_verification(
            order_id,
            backend_main.WorkOrderVerificationRequest(verdict="resolved", note="Engel kaldırılmış."),
            user=user,
        )
    assert error.value.status_code == 409
    assert "çalışma sonrasını göstermediği" in error.value.detail
    blocked = backend_main.work_order_by_id(order_id)
    assert blocked["status"] == "completed"
    assert blocked["verification"]["verdict"] == ""

    reopened = backend_main.decide_work_order_verification(
        order_id,
        backend_main.WorkOrderVerificationRequest(verdict="ongoing", note="Engel hâlâ duruyor."),
        user=user,
    )
    assert reopened["status"] == "in_progress"
    row = backend_main.work_order_by_id(order_id)
    assert row["status"] == "in_progress"
    assert row["completed_at"] is None
    assert row["verification"]["verdict"] == "ongoing"
    with sqlite3.connect(database) as connection:
        events = connection.execute(
            "SELECT old_status, new_status, note FROM work_order_events WHERE work_order_id = ? ORDER BY id",
            (order_id,),
        ).fetchall()
    assert len(events) == 3
    assert events[-1] == ("completed", "in_progress", "Çözüm doğrulaması: sorun devam ediyor — Engel hâlâ duruyor.")

    with pytest.raises(HTTPException) as error:
        backend_main.decide_work_order_verification(
            order_id,
            backend_main.WorkOrderVerificationRequest(verdict="resolved"),
            user=user,
        )
    assert error.value.status_code == 409
    with pytest.raises(HTTPException) as error:
        backend_main.start_work_order_verification(order_id, user=user)
    assert error.value.status_code == 409

    backend_main.update_work_order(
        order_id,
        backend_main.WorkOrderUpdateRequest(status="completed", resolution_note="Engel yeniden kaldırıldı."),
        user=user,
    )
    with pytest.raises(HTTPException) as error:
        backend_main.decide_work_order_verification(
            order_id,
            backend_main.WorkOrderVerificationRequest(verdict="resolved"),
            user=user,
        )
    assert error.value.status_code == 409
    assert "zaten değerlendirildi" in error.value.detail

    chart["items"] = build_items(include_after_work=True)
    second = backend_main.start_work_order_verification(order_id, user=user)
    assert second["mapillary_id"] == "781"
    assert second["captured_after_work"] is True
    assert second["image"] == "data/place_queries/images/place-781.jpg"
    assert 68 < second["distance_m"] < 72
    assert downloads[-1] == "https://example.test/thumb-781.jpg"

    decided = backend_main.decide_work_order_verification(
        order_id,
        backend_main.WorkOrderVerificationRequest(verdict="resolved", note="Engel kaldırılmış."),
        user=user,
    )
    assert decided["status"] == "completed"
    row = backend_main.work_order_by_id(order_id)
    assert row["status"] == "completed"
    assert row["completed_at"] is not None
    assert row["verification"]["verdict"] == "resolved"
    assert row["verification"]["captured_after_work"] is True
    csv_text = backend_main.export_work_orders_csv(status="completed", user=user).body.decode("utf-8-sig")
    assert "Çözüm doğrulaması" in csv_text
    assert "Sorun giderildi" in csv_text
    with sqlite3.connect(database) as connection:
        events = connection.execute(
            "SELECT old_status, new_status, note FROM work_order_events WHERE work_order_id = ? ORDER BY id",
            (order_id,),
        ).fetchall()
    assert len(events) == 5
    assert events[-1] == ("completed", "completed", "Çözüm doğrulaması: sorun giderildi — Engel kaldırılmış.")

    with pytest.raises(HTTPException) as error:
        backend_main.decide_work_order_verification(
            order_id,
            backend_main.WorkOrderVerificationRequest(verdict="ongoing"),
            user=user,
        )
    assert error.value.status_code == 409
    assert "zaten değerlendirildi" in error.value.detail

    chart["items"] = build_items(only_original=True)
    with pytest.raises(HTTPException) as error:
        backend_main.start_work_order_verification(order_id, user=user)
    assert error.value.status_code == 404
    assert "başka Mapillary sokak fotoğrafı bulunamadı" in error.value.detail



def test_dataset_records_and_geo_points_hide_old_or_undated_frames(monkeypatch, tmp_path):
    image_dir = tmp_path / "data" / "expanded_coverage" / "images"
    image_dir.mkdir(parents=True)
    for name in ("recent.jpg", "old.jpg", "undated.jpg"):
        (image_dir / name).write_bytes(b"test image")
    metadata = tmp_path / "expanded_metadata.json"
    metadata.write_text(json.dumps([
        {
            "id": "recent",
            "city": "Düzce",
            "district": "Düzce Merkez",
            "filepath": "data/expanded_coverage/images/recent.jpg",
            "geometry": {"type": "Point", "coordinates": [31.16, 40.84]},
            "captured_at": RECENT_CAPTURED_AT,
        },
        {
            "id": "old",
            "city": "Düzce",
            "district": "Düzce Merkez",
            "filepath": "data/expanded_coverage/images/old.jpg",
            "geometry": {"type": "Point", "coordinates": [31.17, 40.84]},
            "captured_at": 1552579027495,
        },
        {
            "id": "undated",
            "city": "Düzce",
            "district": "Düzce Merkez",
            "filepath": "data/expanded_coverage/images/undated.jpg",
            "geometry": {"type": "Point", "coordinates": [31.18, 40.84]},
        },
    ]), encoding="utf-8")
    detections_path = tmp_path / "results" / "detections.json"
    detections_path.parent.mkdir(parents=True)
    detections_path.write_text(json.dumps([
        {
            "image": f"data/expanded_coverage/images/{name}",
            "city": "Düzce",
            "detections": [],
        }
        for name in ("recent.jpg", "old.jpg", "undated.jpg")
    ]), encoding="utf-8")
    monkeypatch.setattr(backend_main, "ROOT", tmp_path)
    monkeypatch.setattr(backend_main, "EXPANDED_IMAGE_DIR", image_dir)
    monkeypatch.setattr(backend_main, "EXPANDED_METADATA_PATH", metadata)
    monkeypatch.setattr(backend_main, "IMAGE_METADATA_PATH", tmp_path / "missing-gt.json")
    monkeypatch.setattr(backend_main, "PLACE_QUERY_METADATA_PATH", tmp_path / "missing-place.json")
    monkeypatch.setattr(backend_main, "PLACE_QUERY_IMAGE_DIR", tmp_path / "data" / "place_queries" / "images")
    monkeypatch.setattr(backend_main, "DETECTION_PATH", detections_path)
    monkeypatch.setattr(backend_main, "AUTH_DB_PATH", tmp_path / "users.sqlite3")
    monkeypatch.setattr(backend_main, "load_statuses", lambda: {})

    records = backend_main.load_records()
    assert [record["image"] for record in records] == ["data/expanded_coverage/images/recent.jpg"]

    points = backend_main.load_geo_points()
    assert [point["image"] for point in points] == ["data/expanded_coverage/images/recent.jpg"]


def test_place_photo_prefers_recent_frame_over_closer_old_frame(monkeypatch, tmp_path):
    from PIL import Image

    _patch_place_environment(monkeypatch, tmp_path)
    monkeypatch.setattr(backend_main, "mapillary_access_token", lambda: "test-token")
    recent_captured = RECENT_CAPTURED_AT + 3 * 3600 * 1000
    requested = []

    def fake_get(url, params=None, headers=None, timeout=None):
        if url == backend_main.MAPILLARY_IMAGES_URL:
            requested.append(dict(params or {}))
            return SimpleNamespace(status_code=200, json=lambda: {"data": [
                {
                    "id": "501",
                    "geometry": {"type": "Point", "coordinates": [31.1502, 40.8502]},
                    "thumb_1024_url": "https://example.test/thumb-501.jpg",
                    "captured_at": 1552579027495,
                    "on_foot": True,
                },
                {
                    "id": "502",
                    "geometry": {"type": "Point", "coordinates": [31.1520, 40.8520]},
                    "thumb_1024_url": "https://example.test/thumb-502.jpg",
                    "captured_at": recent_captured,
                    "on_foot": False,
                },
            ]})
        buffer = io.BytesIO()
        Image.new("RGB", (20, 20), (40, 80, 120)).save(buffer, format="JPEG")
        return SimpleNamespace(status_code=200, content=buffer.getvalue())

    monkeypatch.setattr(backend_main.requests, "get", fake_get)
    result = backend_main.capture_place_photo(40.85, 31.15, user={"role": "reviewer"})

    assert result["mapillary_id"] == "502"
    assert result["image"] == "data/place_queries/images/place-502.jpg"
    assert result["captured_at"] == recent_captured
    assert result["target_capture_year"] == 2026
    assert result["capture_year_ok"] is False
    assert len(requested) == 2

    metadata = json.loads(
        (tmp_path / "data" / "place_queries" / "metadata.json").read_text(encoding="utf-8")
    )
    assert [item["id"] for item in metadata] == ["502"]


def test_verification_candidate_key_prefers_after_work_then_newest_capture_then_distance():
    completed_at = 1790000000000
    after_work = {"distance_m": 60.0, "captured_at": completed_at + 1000, "on_foot": False}
    target_year = {"distance_m": 80.0, "captured_at": 1768000000000, "on_foot": False}
    before_work = {"distance_m": 12.0, "captured_at": RECENT_CAPTURED_AT, "on_foot": True}
    key = backend_main.verification_candidate_key
    assert key(after_work, completed_at) < key(target_year, completed_at)
    assert key(target_year, completed_at) < key(before_work, completed_at)
    assert backend_main.is_target_year_capture(1768000000000) is True
    assert backend_main.is_target_year_capture(RECENT_CAPTURED_AT) is False
    assert backend_main.is_recent_capture(RECENT_CAPTURED_AT) is True
    assert backend_main.is_recent_capture(1552579027495) is False
    assert backend_main.is_recent_capture(None) is False


def make_photo(captured=None):
    from PIL import Image

    image = Image.new("RGB", (40, 20), color="green")
    exif = Image.Exif()
    if captured:
        exif.get_ifd(0x8769)[0x9003] = captured
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", exif=exif)
    return "data:image/jpeg;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")


@pytest.fixture(autouse=True)
def without_second_step(monkeypatch, tmp_path):
    """Tests use small fake photos; the second detection step is switched on only where it is tested."""
    monkeypatch.setattr(backend_main, "SIDEWALK_MODEL_PATH", tmp_path / "missing" / "model.pt")


@pytest.fixture
def order_workspace(monkeypatch, tmp_path):
    monkeypatch.setattr(backend_main, "AUTH_DB_PATH", tmp_path / "users.sqlite3")
    monkeypatch.setattr(backend_main, "CITIZEN_PHOTO_DIR", tmp_path / "citizen")
    monkeypatch.setattr(backend_main, "WORK_ORDER_PHOTO_DIR", tmp_path / "orders")
    monkeypatch.setattr(backend_main, "_citizen_report_attempts", {})
    monkeypatch.setattr(backend_main, "_login_failures", {})
    monkeypatch.setattr(backend_main, "coordinates_in_duzce", lambda lon, lat: 30.75 <= lon <= 31.88 and 40.6 <= lat <= 41.14)
    monkeypatch.setattr(backend_main, "dataset_capture_times", lambda: {})
    user_id = backend_main.create_local_user("reviewer1", "secure-test-password", "reviewer")
    return {"id": user_id, "username": "reviewer1", "role": "reviewer"}


def new_report(latitude=40.84, longitude=31.16, description="Kaldırım geçişini kapatan engel var."):
    from types import SimpleNamespace

    return backend_main.create_citizen_report(
        backend_main.CitizenReportRequest(
            category="obstacle", description=description,
            latitude=latitude, longitude=longitude, photo_data=make_photo(),
        ),
        SimpleNamespace(client=None),
    )


def test_report_outside_duzce_is_rejected_without_using_the_hourly_quota(order_workspace):
    with pytest.raises(HTTPException) as error:
        new_report(latitude=41.0, longitude=29.0)
    assert error.value.status_code == 422
    assert backend_main._citizen_report_attempts == {}
    assert backend_main.citizen_report_rows() == []


def test_work_order_keeps_details_and_rejects_past_dates(order_workspace):
    report = new_report(description="=1+1 kaldırım üzerinde araç var")
    for bad_date in ("2020-01-01", "2099-02-31"):
        with pytest.raises(HTTPException) as error:
            backend_main.create_work_order(
                report["id"],
                backend_main.WorkOrderCreateRequest(department="Ulaşım", due_date=bad_date),
                user=order_workspace,
            )
        assert error.value.status_code == 422
    created = backend_main.create_work_order(
        report["id"],
        backend_main.WorkOrderCreateRequest(
            department="Ulaşım", due_date="2099-01-15", assignee=" Ali Usta ",
            address="Atatürk Bulvarı No: 5", instructions="Duba yerleştirin.",
        ),
        user=order_workspace,
    )
    order = backend_main.work_order_by_id(created["id"])
    assert (order["assignee"], order["address"], order["instructions"]) == (
        "Ali Usta", "Atatürk Bulvarı No: 5", "Duba yerleştirin."
    )
    assert order["created_by_name"] == "reviewer1"

    # An order that is already late can still be edited as long as its date is untouched.
    with sqlite3.connect(backend_main.AUTH_DB_PATH) as connection:
        connection.execute("UPDATE work_orders SET due_date = '2020-01-01'")
    updated = backend_main.update_work_order(
        created["id"],
        backend_main.WorkOrderUpdateRequest(status="in_progress", due_date="2020-01-01"),
        user=order_workspace,
    )
    assert updated["assignee"] == "Ali Usta"

    content = backend_main.export_work_orders_csv(user=order_workspace).body.decode("utf-8-sig")
    header, row = list(csv.reader(io.StringIO(content), delimiter=";"))
    values = dict(zip(header, row))
    assert values["Sorumlu kişi"] == "Ali Usta"
    assert values["Enlem"] == "40,84"
    assert values["Açıklama"].startswith("'=1+1")


def test_staff_after_photo_can_close_a_work_order(order_workspace):
    report = new_report()
    order_id = backend_main.create_work_order(
        report["id"], backend_main.WorkOrderCreateRequest(department="Ulaşım"), user=order_workspace
    )["id"]

    def upload(captured=None):
        return backend_main.upload_work_order_photo(
            order_id, backend_main.WorkOrderPhotoRequest(photo_data=make_photo(captured)), user=order_workspace
        )

    def resolve():
        return backend_main.decide_work_order_verification(
            order_id, backend_main.WorkOrderVerificationRequest(verdict="resolved"), user=order_workspace
        )

    with pytest.raises(HTTPException) as not_completed:
        upload()
    assert not_completed.value.status_code == 409
    backend_main.update_work_order(
        order_id,
        backend_main.WorkOrderUpdateRequest(status="completed", resolution_note="Araç kaldırıldı."),
        user=order_workspace,
    )

    old_photo = upload("2020:01:01 10:00:00")
    assert old_photo["captured_after_work"] is False
    with pytest.raises(HTTPException) as too_old:
        resolve()
    assert too_old.value.status_code == 409

    photo = upload()
    assert photo["source"] == "upload"
    assert photo["captured_after_work"] is True
    stored = backend_main.get_work_order_photo(photo["id"], user=order_workspace)
    assert Path(stored.path).read_bytes().startswith(b"\xff\xd8")
    assert resolve()["status"] == "completed"
    assert backend_main.work_order_by_id(order_id)["verification"]["verdict"] == "resolved"


def test_login_is_paused_after_repeated_failures(order_workspace):
    from types import SimpleNamespace

    request = SimpleNamespace(client=SimpleNamespace(host="192.0.2.5"))

    def login(password, client=request):
        return backend_main.auth_login(client, LoginRequest(username="reviewer1", password=password))

    codes = []
    for _ in range(backend_main.LOGIN_MAX_FAILURES + 1):
        with pytest.raises(HTTPException) as error:
            login("wrong")
        codes.append(error.value.status_code)
    assert codes == [401] * backend_main.LOGIN_MAX_FAILURES + [429]
    with pytest.raises(HTTPException) as still_paused:
        login("secure-test-password")
    assert still_paused.value.status_code == 429
    other = SimpleNamespace(client=SimpleNamespace(host="192.0.2.6"))
    assert login("secure-test-password", other).status_code == 200
    key = ("192.0.2.5", "reviewer1")
    backend_main.check_login_allowed(key, now=time.time() + backend_main.LOGIN_FAILURE_WINDOW_SECONDS + 1)
    assert login("secure-test-password").status_code == 200


def test_admin_can_reset_a_password_and_ends_that_users_sessions(order_workspace):
    from types import SimpleNamespace

    admin = {"id": backend_main.create_local_user("yonetici", "secure-admin-password", "admin"), "role": "admin"}
    response = backend_main.auth_login(
        SimpleNamespace(client=None), LoginRequest(username="reviewer1", password="secure-test-password")
    )
    token = response.headers["set-cookie"].split(";", 1)[0].split("=", 1)[1]
    with pytest.raises(HTTPException) as short:
        backend_main.update_user(
            order_workspace["id"], backend_main.UserUpdateRequest(password="kisa"), user=admin
        )
    assert short.value.status_code == 400
    result = backend_main.update_user(
        order_workspace["id"], backend_main.UserUpdateRequest(password="yeni-uzun-parola"), user=admin
    )
    assert "password" not in result and "password_hash" not in result
    assert backend_main.session_user(token) is None
    assert backend_main.auth_login(
        SimpleNamespace(client=None), LoginRequest(username="reviewer1", password="yeni-uzun-parola")
    ).status_code == 200


def test_hard_negative_groups_never_mix_between_training_and_measurement(tmp_path):
    from scripts.train_duzce_cv import add_hard_negatives, hard_negatives_for_fold

    frames = [(tmp_path / "a.jpg", "A"), (tmp_path / "b.jpg", "B")]
    for path, _ in frames:
        path.write_bytes(b"x")
    assert hard_negatives_for_fold(frames, 0) == [frames[0][0]]
    assert hard_negatives_for_fold(frames, 1) == [frames[1][0]]
    for name in ("images", "labels"):
        (tmp_path / "train" / name).mkdir(parents=True)
    add_hard_negatives(tmp_path / "train", [frames[0][0]], 2)
    labels = list((tmp_path / "train" / "labels").glob("*.txt"))
    assert len(labels) == 2 and all(label.read_text() == "" for label in labels)


def test_work_order_is_sent_to_a_person_and_keeps_its_history(order_workspace):
    viewer_id = backend_main.create_local_user("viewer1", "secure-test-password", "viewer")
    field_id = backend_main.create_local_user("saha1", "secure-test-password", "reviewer")
    assert [item["username"] for item in backend_main.list_assignees(user=order_workspace)] == ["reviewer1", "saha1"]

    report = new_report()
    for unknown in (viewer_id, 9999):
        with pytest.raises(HTTPException) as error:
            backend_main.create_work_order(
                report["id"],
                backend_main.WorkOrderCreateRequest(department="Ulaşım", assigned_user_id=unknown),
                user=order_workspace,
            )
        assert error.value.status_code == 422
    assert backend_main.work_order_rows() == []

    order_id = backend_main.create_work_order(
        report["id"],
        backend_main.WorkOrderCreateRequest(
            department="Fen İşleri", job_type="relocate", assigned_user_id=field_id, due_date="2099-01-15",
        ),
        user=order_workspace,
    )["id"]
    backend_main.update_work_order(
        order_id,
        backend_main.WorkOrderUpdateRequest(status="in_progress", department="Ulaşım", assigned_user_id=0),
        user=order_workspace,
    )
    # Saving the form without a change must not add an empty line to the history.
    backend_main.update_work_order(
        order_id, backend_main.WorkOrderUpdateRequest(resolution_note=""), user=order_workspace
    )
    order = backend_main.work_order_by_id(order_id)
    assert order["job_type_label"] == "Direk, levha veya konteyner taşıma"
    assert order["assigned_user_id"] is None
    first, second = order["events"]
    assert first["detail"] == "İş emri açıldı ve gönderildi: Fen İşleri · saha1"
    assert (second["old_status"], second["new_status"]) == ("assigned", "in_progress")
    assert "Birim: Fen İşleri → Ulaşım" in second["detail"]
    assert "Çalışan: saha1 → boş" in second["detail"]
    assert second["changed_by_name"] == "reviewer1"


def test_work_order_csv_filters_by_receiver_and_open_dates(order_workspace):
    dates = ("2099-01-15", "")
    for due_date, user_id in zip(dates, (order_workspace["id"], 0)):
        backend_main.create_work_order(
            new_report()["id"],
            backend_main.WorkOrderCreateRequest(department="Ulaşım", due_date=due_date, assigned_user_id=user_id),
            user=order_workspace,
        )
    with sqlite3.connect(backend_main.AUTH_DB_PATH) as connection:
        connection.execute("UPDATE work_orders SET due_date = '2020-01-01' WHERE due_date != ''")

    def count(**filters):
        body = backend_main.export_work_orders_csv(user=order_workspace, **filters).body.decode("utf-8-sig")
        return len(list(csv.reader(io.StringIO(body), delimiter=";"))) - 1

    assert count() == 2
    assert count(receiver="me") == 1
    assert count(receiver="Fen İşleri") == 0
    assert count(status="open") == 2
    assert count(status="late") == 1
    assert count(status="today") == 0


def test_public_problem_list_shows_only_confirmed_problems_without_private_fields(order_workspace, monkeypatch):
    image = "data/expanded_coverage/images/a.jpg"
    detections = [
        {"id": key, "class_id": 2, "class_name": "obstacle", "confidence": 0.8, "bbox": [0, 0, 1, 1]}
        for key in ("approved", "waiting")
    ]
    monkeypatch.setattr(backend_main, "load_records", lambda: [{"image": image, "detections": detections}])
    monkeypatch.setattr(backend_main, "load_geo_points", lambda: [{"image": image, "latitude": 40.9, "longitude": 31.1}])
    monkeypatch.setattr(backend_main, "load_statuses", lambda: {"approved": {"status": "approved"}})
    waiting = new_report(description="Gizli kalması gereken açıklama")
    ordered = new_report(latitude=40.85)
    backend_main.create_work_order(
        ordered["id"], backend_main.WorkOrderCreateRequest(department="Ulaşım"), user=order_workspace
    )
    problems = backend_main.public_problems()
    assert sorted(item["status"] for item in problems) == ["assigned", "confirmed"]
    assert {item["latitude"] for item in problems} == {40.85, 40.9}
    allowed = {"category", "status", "latitude", "longitude", "district", "due_date", "updated_at"}
    assert all(set(item) == allowed for item in problems)
    assert waiting["id"] not in str(problems)


def test_second_step_removes_unconfirmed_boxes_and_adds_sidewalk_problems(monkeypatch, tmp_path):
    from PIL import Image

    photo = tmp_path / "frame.jpg"
    Image.new("RGB", (64, 36)).save(photo)

    class Checker:
        def check(self, image, candidates):
            assert candidates == [[0, 0, 5, 5], [6, 6, 9, 9]]
            return [{"class_id": 3, "class_name": "surface_problem", "confidence": 0.7, "bbox": [1, 2, 3, 4]}], [1]

    detections = [
        {"id": "ramp", "class_name": "curb_ramp", "bbox": [1, 1, 2, 2]},
        {"id": "car", "class_name": "obstacle", "bbox": [0, 0, 5, 5]},
        {"id": "pole", "class_name": "obstacle", "bbox": [6, 6, 9, 9]},
    ]
    assert backend_main.apply_sidewalk_check(photo, detections, "r1") == detections
    monkeypatch.setattr(backend_main, "load_sidewalk_check", Checker)
    result = backend_main.apply_sidewalk_check(photo, detections, "r1")
    assert [item["id"] for item in result] == ["ramp", "pole", "frame-sidewalk-r1-0"]
    assert result[-1]["accessibility_impact"] == "medium"


def test_citizen_photo_suggestion_never_changes_the_report(order_workspace, monkeypatch):
    report = new_report()
    with pytest.raises(HTTPException) as missing:
        backend_main.suggest_citizen_report_category(report["id"], user=order_workspace)
    assert missing.value.status_code == 503

    class Checker:
        def suggest(self, image):
            return "surface_problem", 0.55

    monkeypatch.setattr(backend_main, "load_sidewalk_check", Checker)
    before = backend_main.citizen_report_rows()
    result = backend_main.suggest_citizen_report_category(report["id"], user=order_workspace)
    assert result == {"category": "surface_problem", "confidence": 0.55, "certain": False}
    assert backend_main.citizen_report_rows() == before


def test_scan_merging_keeps_the_strongest_point_of_each_problem():
    import numpy as np
    from backend.sidewalk_check import merge_points, scan_points

    points = [(0, 0), (60, 0), (400, 0), (800, 0)]
    assert merge_points(points, np.array([0.7, 0.9, 0.8, 0.2]), 0.5, 150) == [1, 2]
    small, large = scan_points(1024, 576), scan_points(2048, 1152)
    assert [(x * 2, y * 2) for x, y in small] == large
    assert all(200 < y < 576 for _, y in small)
