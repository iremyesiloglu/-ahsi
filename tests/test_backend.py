import base64
import csv
import io
import json
import sqlite3
import sys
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
    assert "/api/model-metrics" in paths
    assert "/api/infer/reset" in paths
    assert "/api/explain/{detection_id}" not in paths
    assert "/api/geo-images" in paths
    assert "/api/auth/login" in paths
    assert "/api/users" in paths
    assert "/api/citizen-reports" in paths
    assert "/api/citizen-reports/{report_id}/photo" in paths
    assert "/api/citizen-reports/{report_id}/work-orders" in paths
    assert "/api/detections/{detection_id}/work-orders" in paths
    assert "/api/work-orders" in paths
    assert "/api/work-orders/export.csv" in paths
    assert "/api/work-orders/{work_order_id}" in paths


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

    with pytest.raises(HTTPException) as error:
        review("detection-1", ReviewRequest(status="false_positive"))
    saved = review(
        "detection-1",
        ReviewRequest(status="false_positive", reason_code="misaligned_box"),
    )

    assert error.value.status_code == 400
    assert saved["reason_code"] == "misaligned_box"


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
    inference_results = tmp_path / "results" / "inference_results.json"
    monkeypatch.setattr(backend_main, "ROOT", tmp_path)
    monkeypatch.setattr(backend_main, "IMAGE_DIR", image_dir)
    monkeypatch.setattr(backend_main, "MODEL_PATH", weights)
    monkeypatch.setattr(backend_main, "INFERENCE_RESULTS_PATH", inference_results)
    monkeypatch.setattr(backend_main, "DETECTION_PATH", original_detections)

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
        SimpleNamespace(),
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
    monkeypatch.setattr(backend_main, "load_records", lambda: [])
    monkeypatch.setattr(backend_main, "load_statuses", lambda: {})

    points = backend_main.geo_images(user={"role": "viewer"})

    assert len(points) == 1
    assert points[0] == {
        "image": "data/ground_truth_150/images/duzce_001.jpg",
        "city": "Düzce",
        "district": "",
        "latitude": 40.8,
        "longitude": 31.1,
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
        },
        {
            "city": "Düzce",
            "filepath": "data/ground_truth_150/images/outside.jpg",
            "geometry": {"coordinates": [31.30, 40.90]},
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


def test_geo_image_points_count_only_accessibility_problems_not_false_positives(monkeypatch, tmp_path):
    metadata = tmp_path / "metadata.json"
    image_path = "data/ground_truth_150/images/sample.jpg"
    metadata.write_text(json.dumps([{
        "city": "Düzce",
        "filepath": image_path,
        "geometry": {"coordinates": [31.16, 40.84]},
    }]), encoding="utf-8")
    detections = [
        {"id": "approved", "class_id": 1},
        {"id": "pending", "class_id": 2},
        {"id": "rejected", "class_id": 3},
        {"id": "ramp", "class_id": 0},
    ]
    monkeypatch.setattr(backend_main, "IMAGE_METADATA_PATH", metadata)
    monkeypatch.setattr(backend_main, "EXPANDED_METADATA_PATH", tmp_path / "no-expanded-metadata.json")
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
        },
        {
            "city": "Sakarya",
            "district": "Karasu",
            "filepath": "data/expanded_coverage/images/sakarya-karasu-sample.jpg",
            "geometry": {"type": "Point", "coordinates": [30.78, 41.10]},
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
        SimpleNamespace(),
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
        SimpleNamespace(),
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
        SimpleNamespace(),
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
        SimpleNamespace(),
        LoginRequest(username="reviewer1", password="secure-test-password"),
    )
    token = login_response.headers["set-cookie"].split(";", 1)[0].split("=", 1)[1]
    reviewer = backend_main.session_user(token)

    created = backend_main.create_finding_work_order(
        "approved-obstacle",
        backend_main.WorkOrderCreateRequest(
            department="Ulaşım",
            priority="urgent",
            due_date="2026-12-31",
        ),
        user=reviewer,
    )
    assert created["source_type"] == "finding"
    assert created["detection_id"] == "approved-obstacle"
    assert created["title"] == "Kaldırım geçiş engeli saha incelemesi"
    assert created["status"] == "assigned"
    assert created["priority"] == "urgent"
    assert created["due_date"] == "2026-12-31"

    rows = backend_main.work_order_rows()
    assert len(rows) == 1
    assert rows[0]["priority"] == "urgent"
    assert rows[0]["due_date"] == "2026-12-31"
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
            due_date="2027-01-15",
        ),
        user=reviewer,
    )
    assert updated["department"] == "Fen İşleri"
    assert updated["status"] == "in_progress"
    assert updated["priority"] == "normal"
    assert updated["due_date"] == "2027-01-15"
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
    assert "2027-01-15" in csv_text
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
