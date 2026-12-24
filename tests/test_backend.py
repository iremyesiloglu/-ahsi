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
    assert "/api/export/csv" in paths
    assert "/api/export/json" in paths
    assert "/api/report/approved" in paths
    assert "/api/review/summary" in paths
    assert "/api/model-metrics" in paths
    assert "/api/infer/reset" in paths
    assert "/api/explain/{detection_id}" in paths
    assert "/api/geo-images" in paths
    assert "/api/auth/login" in paths
    assert "/api/users" in paths
    assert "/api/citizen-reports" in paths
    assert "/api/citizen-reports/{report_id}/photo" in paths
    assert "/api/citizen-reports/{report_id}/work-orders" in paths
    assert "/api/work-orders" in paths
    assert "/api/work-orders/{work_order_id}" in paths


def test_accessibility_impact_for_four_classes():
    assert ACCESSIBILITY_IMPACTS == {
        0: "info",
        1: "high",
        2: "high",
        3: "medium",
    }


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
        "image": "data/ground_truth_150/images/sakarya_014.jpg",
        "city": "Sakarya",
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
    assert rows[0]["city"] == "Sakarya"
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
    output = backend_main.infer(image, 0.25, "fine_tuned")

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
    with pytest.raises(HTTPException) as premature_order:
        backend_main.create_work_order(
            report_id,
            backend_main.WorkOrderCreateRequest(
                department="Fen İşleri",
                title="Kaldırım engelini kaldır",
            ),
            user=reviewer,
        )
    assert premature_order.value.status_code == 409

    backend_main.update_citizen_report(
        report_id,
        backend_main.CitizenReportStatusRequest(status="under_review"),
        user=reviewer,
    )
    created_order = backend_main.create_work_order(
        report_id,
        backend_main.WorkOrderCreateRequest(
            department="Fen İşleri",
            title="Kaldırım engelini kaldır",
        ),
        user=reviewer,
    )
    work_order_id = created_order["id"]
    assert backend_main.citizen_report_rows()[0]["status"] == "work_order_created"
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
