import base64
import binascii
import csv
import hashlib
import hmac
import io
import json
import os
import re
import secrets
import sqlite3
import threading
import time
import uuid
from collections import deque
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from PIL import Image
from pydantic import BaseModel, Field


ROOT = Path(__file__).resolve().parent.parent
IMAGE_DIR = ROOT / "data" / "ground_truth_150" / "images"
LABEL_DIR = ROOT / "data" / "ground_truth_150" / "labels"
EXPANDED_IMAGE_DIR = ROOT / "data" / "expanded_coverage" / "images"
DETECTION_PATH = ROOT / "results" / "detections.json"
STATUS_PATH = ROOT / "results" / "review_status.json"
INFERENCE_RESULTS_PATH = ROOT / "results" / "inference_results.json"
FINE_TUNE_METRICS_PATH = ROOT / "results" / "fine_tune_metrics.json"
IMAGE_METADATA_PATH = ROOT / "data" / "ground_truth_150" / "metadata.json"
EXPANDED_METADATA_PATH = ROOT / "data" / "expanded_coverage" / "metadata.json"
AUTH_DB_PATH = ROOT / "results" / "accessibility_users.sqlite3"
CITIZEN_PHOTO_DIR = ROOT / "data" / "citizen_reports" / "photos"
MODEL_PATH = ROOT / "runs" / "train" / "accessibility_finetune" / "weights" / "best.pt"
FRONTEND_DIR = ROOT / "frontend"

CLASS_NAMES = {
    0: "curb_ramp",
    1: "missing_ramp",
    2: "obstacle",
    3: "surface_problem",
}
ACCESSIBILITY_IMPACTS = {
    0: "info",
    1: "high",
    2: "high",
    3: "medium",
}
FALSE_POSITIVE_REASONS = {
    "wrong_class": "Yanlış sınıf",
    "misaligned_box": "Kutu konumu hatalı",
    "background_shadow": "Arka plan / gölge",
    "other": "Diğer",
}
VALID_ROLES = {"admin", "reviewer", "viewer"}
SESSION_COOKIE = "accessibility_session"
SESSION_TTL_SECONDS = 12 * 60 * 60
PASSWORD_ITERATIONS = 310_000
CITIZEN_REPORT_CATEGORIES = {
    "missing_ramp",
    "obstacle",
    "surface_problem",
    "inaccessible_facility",
    "other",
}
WORK_ORDER_DEPARTMENTS = {"Fen İşleri", "Ulaşım", "Park ve Bahçeler"}
WORK_ORDER_STATUSES = {"assigned", "in_progress", "completed"}
WORK_ORDER_DEFAULT_TITLES = {
    "missing_ramp": "Rampa erişilebilirliği saha incelemesi",
    "obstacle": "Kaldırım geçiş engeli saha incelemesi",
    "surface_problem": "Kaldırım yüzeyi saha incelemesi",
    "inaccessible_facility": "Tesis veya durak erişilebilirliği incelemesi",
    "other": "Erişilebilirlik sorunu saha incelemesi",
}
CITIZEN_PHOTO_RETENTION_DAYS = int(os.getenv("CITIZEN_PHOTO_RETENTION_DAYS", "180"))
CITIZEN_REPORTS_PER_HOUR = int(os.getenv("CITIZEN_REPORTS_PER_HOUR", "3"))
HTTPS_ONLY = os.getenv("HTTPS_ONLY", "").lower() in {"1", "true", "yes"}
RATE_LIMIT_WINDOW_SECONDS = 60 * 60
MAX_RATE_LIMIT_CLIENTS = 10_000
_citizen_report_attempts = {}
_citizen_report_attempts_lock = threading.Lock()

if CITIZEN_PHOTO_RETENTION_DAYS < 1:
    raise RuntimeError("CITIZEN_PHOTO_RETENTION_DAYS must be a positive integer")
if CITIZEN_REPORTS_PER_HOUR < 1:
    raise RuntimeError("CITIZEN_REPORTS_PER_HOUR must be a positive integer")

app = FastAPI(title="Düzce Erişilebilirlik İnceleme API")


def is_duzce_city(city):
    return str(city or "").strip().casefold() in {"duzce", "düzce"}


def filter_duzce_records(records):
    return [record for record in records if is_duzce_city(record.get("city"))]


def mark_empty_frames_unanalyzed(records):
    return [
        {
            **record,
            "analysis_status": "not_analyzed",
        }
        if not record.get("detections") and not record.get("analysis_status")
        else record
        for record in records
    ]


@app.middleware("http")
async def enforce_https(request: Request, call_next):
    if HTTPS_ONLY and request.url.scheme != "https":
        return RedirectResponse(
            url=str(request.url.replace(scheme="https")),
            status_code=307,
        )
    return await call_next(request)


class ReviewRequest(BaseModel):
    status: str
    field_note: str = ""
    reason_code: str = ""


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)


class UserCreateRequest(BaseModel):
    username: str
    password: str
    role: str


class UserUpdateRequest(BaseModel):
    role: str | None = None
    active: bool | None = None


class CitizenReportRequest(BaseModel):
    category: Literal[
        "missing_ramp",
        "obstacle",
        "surface_problem",
        "inaccessible_facility",
        "other",
    ]
    description: str = Field(min_length=10, max_length=2000)
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    photo_data: str = Field(min_length=20, max_length=7_000_000)


class CitizenReportStatusRequest(BaseModel):
    status: Literal["under_review", "rejected"]


class WorkOrderCreateRequest(BaseModel):
    department: Literal["Fen İşleri", "Ulaşım", "Park ve Bahçeler"]
    title: str | None = Field(default=None, min_length=4, max_length=160)
    priority: Literal["normal", "urgent"] = "normal"
    due_date: str = Field(default="", pattern=r"^$|^\d{4}-\d{2}-\d{2}$")


class WorkOrderUpdateRequest(BaseModel):
    department: Literal["Fen İşleri", "Ulaşım", "Park ve Bahçeler"] | None = None
    status: Literal["assigned", "in_progress", "completed"] | None = None
    resolution_note: str | None = Field(default=None, max_length=2000)
    priority: Literal["normal", "urgent"] | None = None
    due_date: str | None = Field(default=None, pattern=r"^$|^\d{4}-\d{2}-\d{2}$")


def init_auth_db():
    AUTH_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(AUTH_DB_PATH) as connection:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL CHECK (role IN ('admin', 'reviewer', 'viewer')),
                active INTEGER NOT NULL DEFAULT 1,
                created_at INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS sessions (
                token_hash TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                expires_at INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS citizen_reports (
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
            CREATE TABLE IF NOT EXISTS work_orders (
                id TEXT PRIMARY KEY,
                source_type TEXT NOT NULL DEFAULT 'citizen_report' CHECK (
                    source_type IN ('citizen_report', 'finding')
                ),
                report_id TEXT UNIQUE REFERENCES citizen_reports(id),
                detection_id TEXT UNIQUE,
                image TEXT NOT NULL DEFAULT '',
                class_name TEXT NOT NULL DEFAULT '',
                latitude REAL,
                longitude REAL,
                title TEXT NOT NULL,
                department TEXT NOT NULL,
                status TEXT NOT NULL CHECK (
                    status IN ('assigned', 'in_progress', 'completed')
                ),
                resolution_note TEXT NOT NULL DEFAULT '',
                priority TEXT NOT NULL DEFAULT 'normal' CHECK (
                    priority IN ('normal', 'urgent')
                ),
                due_date TEXT NOT NULL DEFAULT '',
                created_by INTEGER NOT NULL REFERENCES users(id),
                updated_by INTEGER NOT NULL REFERENCES users(id),
                created_at INTEGER NOT NULL,
                updated_at INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS work_order_events (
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
            """
        )
        report_columns = {
            row[1] for row in connection.execute("PRAGMA table_info(citizen_reports)")
        }
        if "photo_deleted_at" not in report_columns:
            connection.execute(
                "ALTER TABLE citizen_reports ADD COLUMN photo_deleted_at INTEGER"
            )
        order_columns = {
            row[1] for row in connection.execute("PRAGMA table_info(work_orders)")
        }
        if "source_type" not in order_columns:
            connection.execute("PRAGMA foreign_keys = OFF")
            connection.executescript(
                """
                BEGIN;
                CREATE TABLE work_orders_new (
                    id TEXT PRIMARY KEY,
                    source_type TEXT NOT NULL DEFAULT 'citizen_report' CHECK (
                        source_type IN ('citizen_report', 'finding')
                    ),
                    report_id TEXT UNIQUE REFERENCES citizen_reports(id),
                    detection_id TEXT UNIQUE,
                    image TEXT NOT NULL DEFAULT '',
                    class_name TEXT NOT NULL DEFAULT '',
                    latitude REAL,
                    longitude REAL,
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
                INSERT INTO work_orders_new (
                    id, source_type, report_id, detection_id, image, class_name,
                    latitude, longitude, title, department, status, resolution_note,
                    created_by, updated_by, created_at, updated_at
                )
                SELECT
                    orders.id, 'citizen_report', orders.report_id, NULL, '', '',
                    reports.latitude, reports.longitude, orders.title, orders.department,
                    orders.status, orders.resolution_note, orders.created_by,
                    orders.updated_by, orders.created_at, orders.updated_at
                FROM work_orders AS orders
                LEFT JOIN citizen_reports AS reports ON reports.id = orders.report_id;
                DROP TABLE work_orders;
                ALTER TABLE work_orders_new RENAME TO work_orders;
                COMMIT;
                """
            )
            connection.execute("PRAGMA foreign_keys = ON")
        order_columns = {
            row[1] for row in connection.execute("PRAGMA table_info(work_orders)")
        }
        if "priority" not in order_columns:
            connection.execute(
                "ALTER TABLE work_orders ADD COLUMN priority TEXT NOT NULL DEFAULT 'normal'"
            )
        if "due_date" not in order_columns:
            connection.execute(
                "ALTER TABLE work_orders ADD COLUMN due_date TEXT NOT NULL DEFAULT ''"
            )


def reserve_citizen_report_slot(client_host, now=None):
    now = time.time() if now is None else now
    cutoff = now - RATE_LIMIT_WINDOW_SECONDS
    client_host = client_host or "unknown"
    with _citizen_report_attempts_lock:
        attempts = _citizen_report_attempts.get(client_host)
        if attempts is not None:
            while attempts and attempts[0] <= cutoff:
                attempts.popleft()
            if not attempts:
                del _citizen_report_attempts[client_host]
                attempts = None

        if attempts is None:
            if len(_citizen_report_attempts) >= MAX_RATE_LIMIT_CLIENTS:
                expired_clients = [
                    host
                    for host, client_attempts in _citizen_report_attempts.items()
                    if not client_attempts or client_attempts[-1] <= cutoff
                ]
                for host in expired_clients:
                    del _citizen_report_attempts[host]
                if len(_citizen_report_attempts) >= MAX_RATE_LIMIT_CLIENTS:
                    raise HTTPException(
                        status_code=503,
                        detail="Bildirim hizmeti şu anda yoğun. Lütfen daha sonra tekrar deneyin.",
                    )
            attempts = deque()
            _citizen_report_attempts[client_host] = attempts

        if len(attempts) >= CITIZEN_REPORTS_PER_HOUR:
            retry_after = max(1, int(attempts[0] + RATE_LIMIT_WINDOW_SECONDS - now))
            raise HTTPException(
                status_code=429,
                detail="Saatlik bildirim sınırına ulaştınız. Lütfen daha sonra tekrar deneyin.",
                headers={"Retry-After": str(retry_after)},
            )
        attempts.append(now)


def expire_old_citizen_photos(now=None):
    init_auth_db()
    now = int(time.time()) if now is None else now
    cutoff = now - CITIZEN_PHOTO_RETENTION_DAYS * 24 * 60 * 60
    photo_root = CITIZEN_PHOTO_DIR.resolve()
    expired_count = 0
    with sqlite3.connect(AUTH_DB_PATH) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute(
            """
            SELECT id, photo_name
            FROM citizen_reports
            WHERE created_at <= ? AND photo_name != ''
            """,
            (cutoff,),
        ).fetchall()
        for row in rows:
            photo_path = (CITIZEN_PHOTO_DIR / row["photo_name"]).resolve()
            try:
                photo_path.relative_to(photo_root)
            except ValueError as error:
                raise RuntimeError("Citizen report photo path is outside its storage directory") from error
            photo_path.unlink(missing_ok=True)
            connection.execute(
                """
                UPDATE citizen_reports
                SET photo_name = '', photo_deleted_at = ?, updated_at = ?
                WHERE id = ?
                """,
                (now, now, row["id"]),
            )
            expired_count += 1
    return expired_count


def decode_citizen_photo(photo_data):
    try:
        header, encoded_image = photo_data.split(",", 1)
        if header not in {
            "data:image/jpeg;base64",
            "data:image/png;base64",
            "data:image/webp;base64",
        }:
            raise HTTPException(status_code=422, detail="Fotoğraf JPEG, PNG veya WebP olmalıdır")
        image_bytes = base64.b64decode(encoded_image, validate=True)
    except (ValueError, binascii.Error):
        raise HTTPException(status_code=422, detail="Fotoğraf verisi okunamadı") from None

    if not image_bytes or len(image_bytes) > 5 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Fotoğraf en fazla 5 MB olabilir")

    try:
        with Image.open(io.BytesIO(image_bytes)) as image:
            if image.format not in {"JPEG", "PNG", "WEBP"}:
                raise HTTPException(status_code=422, detail="Desteklenmeyen fotoğraf biçimi")
            if image.width * image.height > 25_000_000:
                raise HTTPException(status_code=413, detail="Fotoğraf çözünürlüğü çok yüksek")
            image.verify()
        with Image.open(io.BytesIO(image_bytes)) as image:
            image.load()
            normalized = io.BytesIO()
            image.convert("RGB").save(normalized, format="JPEG", quality=88, optimize=True)
            return normalized.getvalue()
    except HTTPException:
        raise
    except (Image.DecompressionBombError, OSError, ValueError):
        raise HTTPException(status_code=422, detail="Geçerli bir fotoğraf yükleyin") from None


def citizen_report_rows():
    expire_old_citizen_photos()
    with sqlite3.connect(AUTH_DB_PATH) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute(
            """
            SELECT
                reports.id,
                reports.category,
                reports.description,
                reports.latitude,
                reports.longitude,
                reports.status,
                CASE WHEN reports.photo_name != '' THEN 1 ELSE 0 END AS photo_available,
                reports.created_at,
                reports.updated_at,
                orders.id AS work_order_id,
                orders.title AS work_order_title,
                orders.department AS work_order_department,
                orders.status AS work_order_status
            FROM citizen_reports AS reports
            LEFT JOIN work_orders AS orders ON orders.report_id = reports.id
            ORDER BY
                CASE reports.status
                    WHEN 'new' THEN 0
                    WHEN 'under_review' THEN 1
                    WHEN 'work_order_created' THEN 2
                    ELSE 3
                END,
                reports.created_at DESC
            """
        ).fetchall()
    return [dict(row) for row in rows]


def work_order_rows():
    init_auth_db()
    with sqlite3.connect(AUTH_DB_PATH) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute(
            """
            SELECT
                orders.id,
                orders.source_type,
                orders.report_id,
                orders.detection_id,
                orders.image,
                orders.class_name,
                orders.title,
                orders.department,
                orders.status,
                orders.resolution_note,
                orders.priority,
                orders.due_date,
                COALESCE(orders.latitude, reports.latitude) AS latitude,
                COALESCE(orders.longitude, reports.longitude) AS longitude,
                orders.created_at,
                orders.updated_at,
                reports.category AS report_category,
                reports.description AS report_description,
                reports.photo_name AS report_photo_name
            FROM work_orders AS orders
            LEFT JOIN citizen_reports AS reports ON reports.id = orders.report_id
            ORDER BY
                CASE orders.status
                    WHEN 'assigned' THEN 0
                    WHEN 'in_progress' THEN 1
                    ELSE 2
                END,
                CASE orders.priority
                    WHEN 'urgent' THEN 0
                    ELSE 1
                END,
                orders.updated_at DESC
            """
        ).fetchall()
    return [dict(row) for row in rows]


def password_hash(password, salt=None):
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, PASSWORD_ITERATIONS
    )
    return f"pbkdf2_sha256${PASSWORD_ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(password, encoded_hash):
    try:
        algorithm, iterations, salt_hex, digest_hex = encoded_hash.split("$", 3)
        if algorithm != "pbkdf2_sha256":
            return False
        expected = bytes.fromhex(digest_hex)
        actual = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            bytes.fromhex(salt_hex),
            int(iterations),
        )
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False


def create_local_user(username, password, role):
    username = username.strip().lower()
    if not re.fullmatch(r"[a-z0-9._-]{3,64}", username):
        raise ValueError("Kullanıcı adı 3-64 karakter olmalı; harf, sayı, nokta, _ ve - kullanılabilir.")
    if role not in VALID_ROLES:
        raise ValueError("Rol admin, reviewer veya viewer olmalıdır.")
    if len(password) < 12:
        raise ValueError("Parola en az 12 karakter olmalıdır.")
    init_auth_db()
    with sqlite3.connect(AUTH_DB_PATH) as connection:
        cursor = connection.execute(
            "INSERT INTO users (username, password_hash, role, created_at) VALUES (?, ?, ?, ?)",
            (username, password_hash(password), role, int(time.time())),
        )
        return cursor.lastrowid


def session_user(token):
    if not token:
        return None
    init_auth_db()
    token_digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
    with sqlite3.connect(AUTH_DB_PATH) as connection:
        connection.row_factory = sqlite3.Row
        row = connection.execute(
            """
            SELECT users.id, users.username, users.role
            FROM sessions JOIN users ON users.id = sessions.user_id
            WHERE sessions.token_hash = ? AND sessions.expires_at > ? AND users.active = 1
            """,
            (token_digest, int(time.time())),
        ).fetchone()
    return dict(row) if row else None


def require_user(request: Request):
    user = session_user(request.cookies.get(SESSION_COOKIE))
    if user is None:
        raise HTTPException(status_code=401, detail="Oturum açmanız gerekiyor")
    return user


def require_roles(*roles):
    def role_dependency(request: Request):
        user = require_user(request)
        if user["role"] not in roles:
            raise HTTPException(status_code=403, detail="Bu işlem için yetkiniz yok")
        return user
    return role_dependency


def load_statuses():
    if not STATUS_PATH.exists():
        return {}
    return json.loads(STATUS_PATH.read_text(encoding="utf-8"))


def load_inference_results():
    if not INFERENCE_RESULTS_PATH.exists():
        return {}
    return json.loads(INFERENCE_RESULTS_PATH.read_text(encoding="utf-8"))


def save_statuses(statuses):
    STATUS_PATH.parent.mkdir(parents=True, exist_ok=True)
    STATUS_PATH.write_text(json.dumps(statuses, ensure_ascii=False, indent=2), encoding="utf-8")


def review_data(statuses, detection_id):
    value = statuses.get(detection_id)
    if isinstance(value, dict):
        return {
            "review_status": value.get("status", "pending"),
            "field_note": value.get("field_note", ""),
            "reason_code": value.get("reason_code", ""),
        }
    return {"review_status": value or "pending", "field_note": "", "reason_code": ""}


def build_review_summary(records, statuses, confidence=0.25):
    summary = {
        name: {"total": 0, "approved": 0, "false_positive": 0, "pending": 0}
        for name in CLASS_NAMES.values()
    }
    reason_counts = {code: 0 for code in FALSE_POSITIVE_REASONS}
    for record in records:
        for detection in record["detections"]:
            if detection["confidence"] < confidence:
                continue
            class_name = detection["class_name"]
            status = review_data(statuses, detection["id"])["review_status"]
            if status not in {"approved", "false_positive"}:
                status = "pending"
            summary[class_name]["total"] += 1
            summary[class_name][status] += 1
            reason_code = review_data(statuses, detection["id"])["reason_code"]
            if status == "false_positive" and reason_code in reason_counts:
                reason_counts[reason_code] += 1

    totals = {
        key: sum(values[key] for values in summary.values())
        for key in ("total", "approved", "false_positive", "pending")
    }
    return {
        **totals,
        "by_class": summary,
        "false_positive_reasons": reason_counts,
    }


def enrich_detection(detection, statuses):
    class_id = detection["class_id"]
    if class_id not in ACCESSIBILITY_IMPACTS:
        raise ValueError(f"Unknown accessibility class id: {class_id}")
    return {
        **detection,
        **review_data(statuses, detection["id"]),
        "accessibility_impact": ACCESSIBILITY_IMPACTS[class_id],
    }


def filter_detections(
    detections,
    statuses,
    class_name,
    confidence,
    review_status,
    accessibility_impact,
):
    filtered = []
    for detection in detections:
        if detection["confidence"] < confidence:
            continue
        if class_name != "Tümü" and detection["class_name"] != class_name:
            continue
        if (
            accessibility_impact != "all"
            and ACCESSIBILITY_IMPACTS[detection["class_id"]] != accessibility_impact
        ):
            continue
        if (
            review_status != "all"
            and review_data(statuses, detection["id"])["review_status"] != review_status
        ):
            continue
        filtered.append(enrich_detection(detection, statuses))
    return filtered


def build_report_rows(
    records,
    statuses,
    class_name="Tümü",
    confidence=0.25,
    review_status="approved",
    accessibility_impact="all",
    image_sizes=None,
):
    rows = []
    for record in records:
        image_name = Path(record["image"]).name
        city = record.get("city") or "Düzce"
        for detection in record["detections"]:
            state = review_data(statuses, detection["id"])
            impact = ACCESSIBILITY_IMPACTS[detection["class_id"]]
            if detection["confidence"] < confidence:
                continue
            if class_name != "Tümü" and detection["class_name"] != class_name:
                continue
            if review_status != "all" and state["review_status"] != review_status:
                continue
            if accessibility_impact != "all" and impact != accessibility_impact:
                continue

            if image_sizes and record["image"] in image_sizes:
                image_width, image_height = image_sizes[record["image"]]
            else:
                with Image.open(ROOT / record["image"]) as image:
                    image_width, image_height = image.size
            x1, y1, x2, y2 = detection["bbox"]
            model_version = detection.get("model_version") or MODEL_PATH.name
            rows.append({
                "record_id": f"DET-{len(rows) + 1:04d}",
                "city": city,
                "image_name": image_name,
                "class_id": detection["class_id"],
                "class_name": detection["class_name"],
                "confidence": round(float(detection["confidence"]), 2),
                "accessibility_impact": impact,
                "bbox_xywh": [
                    round((x1 + x2) / (2 * image_width), 4),
                    round((y1 + y2) / (2 * image_height), 4),
                    round((x2 - x1) / image_width, 4),
                    round((y2 - y1) / image_height, 4),
                ],
                "review_status": state["review_status"],
                "model_version": model_version,
                "field_note": state["field_note"],
            })
    return rows


def apply_inference_results(records):
    inference_results = load_inference_results()
    return [
        {
            **record,
            "detections": inference_results[record["image"]]["detections"],
            "detection_source": "model_inference",
            "inference_model": inference_results[record["image"]]["model"],
            "analysis_status": "analyzed",
        }
        if record["image"] in inference_results
        else record
        for record in records
    ]


def append_expanded_coverage_records(records):
    if not EXPANDED_METADATA_PATH.exists():
        return records

    output = list(records)
    known_images = {record["image"] for record in output}
    for item in json.loads(EXPANDED_METADATA_PATH.read_text(encoding="utf-8")):
        if not isinstance(item, dict):
            continue
        raw_image = item.get("filepath")
        if not isinstance(raw_image, str):
            continue
        image = raw_image.replace("\\", "/")
        if not image.startswith("data/expanded_coverage/images/") or image in known_images:
            continue
        image_path = (ROOT / image).resolve()
        try:
            image_path.relative_to(EXPANDED_IMAGE_DIR.resolve())
        except ValueError:
            continue
        if not image_path.is_file():
            continue

        output.append({
            "image": image,
            "city": item.get("city", ""),
            "district": item.get("district", ""),
            "detections": [],
            "analysis_status": "not_analyzed",
        })
        known_images.add(image)
    return output


def load_records():
    if DETECTION_PATH.exists():
        records = json.loads(DETECTION_PATH.read_text(encoding="utf-8"))
        records = filter_duzce_records(append_expanded_coverage_records(records))
        return apply_inference_results(mark_empty_frames_unanalyzed(records))

    records = []
    for image_path in sorted(IMAGE_DIR.iterdir()):
        if image_path.suffix.lower() not in {".jpg", ".jpeg", ".png", ".bmp", ".webp"}:
            continue
        if image_path.stem.lower().startswith("sakarya_"):
            continue
        detections = []
        label_path = LABEL_DIR / f"{image_path.stem}.txt"
        if label_path.exists():
            with Image.open(image_path) as image:
                width, height = image.size
            for index, line in enumerate(label_path.read_text(encoding="utf-8").splitlines()):
                parts = line.strip().split()
                if len(parts) != 5:
                    continue
                class_id = int(parts[0])
                if class_id not in CLASS_NAMES:
                    continue
                cx, cy, bw, bh = map(float, parts[1:])
                detections.append({
                    "id": f"{image_path.stem}-{index}",
                    "class_id": class_id,
                    "class_name": CLASS_NAMES[class_id],
                    "confidence": 1.0,
                    "bbox": [
                        (cx - bw / 2) * width,
                        (cy - bh / 2) * height,
                        (cx + bw / 2) * width,
                        (cy + bh / 2) * height,
                    ],
                })
        records.append({
            "image": str(image_path.relative_to(ROOT).as_posix()),
            "city": "Düzce",
            "detections": detections,
        })

    DETECTION_PATH.parent.mkdir(parents=True, exist_ok=True)
    DETECTION_PATH.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
    records = filter_duzce_records(append_expanded_coverage_records(records))
    return apply_inference_results(mark_empty_frames_unanalyzed(records))


def load_geo_points():
    output = []
    metadata_sources = (
        (IMAGE_METADATA_PATH, "data/ground_truth_150/images/"),
        (EXPANDED_METADATA_PATH, "data/expanded_coverage/images/"),
    )
    for metadata_path, allowed_prefix in metadata_sources:
        if not metadata_path.exists():
            continue
        for item in json.loads(metadata_path.read_text(encoding="utf-8")):
            if not isinstance(item, dict):
                continue
            city = item.get("city")
            if not is_duzce_city(city):
                continue
            geometry = item.get("geometry")
            coordinates = geometry.get("coordinates") if isinstance(geometry, dict) else None
            if not isinstance(coordinates, (list, tuple)) or len(coordinates) != 2:
                continue
            try:
                longitude, latitude = map(float, coordinates)
            except (TypeError, ValueError):
                continue
            if not (-180 <= longitude <= 180 and -90 <= latitude <= 90):
                continue
            raw_image_path = item.get("filepath")
            if not isinstance(raw_image_path, str):
                continue
            image_path = raw_image_path.replace("\\", "/")
            if not image_path.startswith(allowed_prefix):
                continue
            image_root = (ROOT / allowed_prefix).resolve()
            try:
                (ROOT / image_path).resolve().relative_to(image_root)
            except ValueError:
                continue
            point = {
                "image": image_path,
                "city": "Düzce",
                "district": item.get("district", ""),
                "latitude": latitude,
                "longitude": longitude,
            }
            if item.get("sampling_category"):
                point["sampling_category"] = item["sampling_category"]
            output.append(point)
    return output


def parse_map_bounds(bounds):
    try:
        coordinates = [float(value) for value in bounds.split(",")]
    except (AttributeError, ValueError):
        raise HTTPException(status_code=422, detail="Harita alanı koordinatları geçersiz") from None
    if len(coordinates) != 4:
        raise HTTPException(status_code=422, detail="Harita alanı dört koordinat içermelidir")

    west, south, east, north = coordinates
    if (
        not (-180 <= west < east <= 180)
        or not (-90 <= south < north <= 90)
    ):
        raise HTTPException(status_code=422, detail="Harita alanı koordinat aralığı geçersiz")
    return west, south, east, north


def records_in_map_bounds(records, bounds):
    if bounds is None:
        return records

    west, south, east, north = parse_map_bounds(bounds)
    points_by_image = {point["image"]: point for point in load_geo_points()}
    return [
        record
        for record in records
        if (point := points_by_image.get(record["image"])) is not None
        and west <= point["longitude"] <= east
        and south <= point["latitude"] <= north
    ]


@app.get("/api/auth/me")
def auth_me(request: Request):
    user = session_user(request.cookies.get(SESSION_COOKIE))
    return {"authenticated": user is not None, "user": user}


@app.post("/api/auth/login")
def auth_login(request: Request, payload: LoginRequest):
    init_auth_db()
    username = payload.username.strip().lower()
    with sqlite3.connect(AUTH_DB_PATH) as connection:
        connection.row_factory = sqlite3.Row
        row = connection.execute(
            "SELECT id, username, password_hash, role FROM users WHERE username = ? AND active = 1",
            (username,),
        ).fetchone()
    if row is None or not verify_password(payload.password, row["password_hash"]):
        raise HTTPException(status_code=401, detail="Kullanıcı adı veya parola hatalı")

    token = secrets.token_urlsafe(32)
    token_digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
    expires_at = int(time.time()) + SESSION_TTL_SECONDS
    with sqlite3.connect(AUTH_DB_PATH) as connection:
        connection.execute("DELETE FROM sessions WHERE expires_at <= ?", (int(time.time()),))
        connection.execute(
            "INSERT INTO sessions (token_hash, user_id, expires_at) VALUES (?, ?, ?)",
            (token_digest, row["id"], expires_at),
        )
    response = JSONResponse({
        "authenticated": True,
        "user": {"id": row["id"], "username": row["username"], "role": row["role"]},
    })
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=SESSION_TTL_SECONDS,
        httponly=True,
        secure=HTTPS_ONLY
        or os.environ.get("AUTH_COOKIE_SECURE", "").lower() in {"1", "true", "yes"},
        samesite="strict",
        path="/",
    )
    return response


@app.post("/api/auth/logout")
def auth_logout(request: Request):
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        token_digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
        init_auth_db()
        with sqlite3.connect(AUTH_DB_PATH) as connection:
            connection.execute("DELETE FROM sessions WHERE token_hash = ?", (token_digest,))
    response = JSONResponse({"authenticated": False})
    response.delete_cookie(SESSION_COOKIE, path="/", httponly=True, samesite="strict")
    return response


@app.get("/api/users")
def list_users(user: dict = Depends(require_roles("admin"))):
    init_auth_db()
    with sqlite3.connect(AUTH_DB_PATH) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute(
            "SELECT id, username, role, active, created_at FROM users ORDER BY username"
        ).fetchall()
    return [dict(row) for row in rows]


@app.post("/api/users", status_code=201)
def add_user(payload: UserCreateRequest, user: dict = Depends(require_roles("admin"))):
    try:
        user_id = create_local_user(payload.username, payload.password, payload.role)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    except sqlite3.IntegrityError as error:
        raise HTTPException(status_code=409, detail="Bu kullanıcı adı zaten kayıtlı") from error
    return {"id": user_id, "username": payload.username.strip().lower(), "role": payload.role}


@app.patch("/api/users/{user_id}")
def update_user(
    user_id: int,
    payload: UserUpdateRequest,
    user: dict = Depends(require_roles("admin")),
):
    updates = payload.model_dump(exclude_unset=True)
    if not updates:
        raise HTTPException(status_code=400, detail="Güncellenecek bir alan gönderilmedi")
    if any(value is None for value in updates.values()):
        raise HTTPException(status_code=400, detail="Kullanıcı alanları boş bırakılamaz")
    if "role" in updates and updates["role"] not in VALID_ROLES:
        raise HTTPException(status_code=400, detail="Geçersiz rol")
    if user_id == user["id"] and (
        updates.get("role", "admin") != "admin" or updates.get("active", True) is False
    ):
        raise HTTPException(status_code=400, detail="Kendi yönetici hesabınızı değiştiremezsiniz")

    init_auth_db()
    with sqlite3.connect(AUTH_DB_PATH) as connection:
        connection.row_factory = sqlite3.Row
        target = connection.execute(
            "SELECT id, role, active FROM users WHERE id = ?", (user_id,)
        ).fetchone()
        if target is None:
            raise HTTPException(status_code=404, detail="Kullanıcı bulunamadı")
        becomes_admin = updates.get("role", target["role"]) == "admin"
        remains_active = updates.get("active", bool(target["active"]))
        if target["role"] == "admin" and target["active"] and (not becomes_admin or not remains_active):
            active_admins = connection.execute(
                "SELECT COUNT(*) FROM users WHERE role = 'admin' AND active = 1"
            ).fetchone()[0]
            if active_admins <= 1:
                raise HTTPException(status_code=400, detail="Son aktif yöneticiyi devre dışı bırakamazsınız")
        assignments = ", ".join(f"{key} = ?" for key in updates)
        values = [int(value) if key == "active" else value for key, value in updates.items()]
        connection.execute(f"UPDATE users SET {assignments} WHERE id = ?", [*values, user_id])
    return {"id": user_id, **updates}


@app.on_event("startup")
def expire_photos_on_startup():
    expire_old_citizen_photos()


@app.post("/api/citizen-reports", status_code=201)
def create_citizen_report(payload: CitizenReportRequest, request: Request):
    reserve_citizen_report_slot(
        request.client.host if request.client else "unknown"
    )
    expire_old_citizen_photos()
    photo_bytes = decode_citizen_photo(payload.photo_data)
    report_id = uuid.uuid4().hex
    photo_name = f"{report_id}.jpg"
    photo_path = CITIZEN_PHOTO_DIR / photo_name
    CITIZEN_PHOTO_DIR.mkdir(parents=True, exist_ok=True)
    photo_path.write_bytes(photo_bytes)
    now = int(time.time())
    try:
        init_auth_db()
        with sqlite3.connect(AUTH_DB_PATH) as connection:
            connection.execute(
                """
                INSERT INTO citizen_reports (
                    id, category, description, latitude, longitude,
                    photo_name, status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, 'new', ?, ?)
                """,
                (
                    report_id,
                    payload.category,
                    payload.description.strip(),
                    payload.latitude,
                    payload.longitude,
                    photo_name,
                    now,
                    now,
                ),
            )
    except sqlite3.Error:
        photo_path.unlink(missing_ok=True)
        raise
    return {"id": report_id, "status": "new", "created_at": now}


@app.get("/api/citizen-reports")
def list_citizen_reports(user: dict = Depends(require_user)):
    return citizen_report_rows()


@app.get("/api/citizen-reports/{report_id}/photo")
def get_citizen_report_photo(
    report_id: str,
    user: dict = Depends(require_user),
):
    expire_old_citizen_photos()
    with sqlite3.connect(AUTH_DB_PATH) as connection:
        row = connection.execute(
            "SELECT photo_name FROM citizen_reports WHERE id = ?",
            (report_id,),
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Vatandaş bildirimi bulunamadı")
    if not row[0]:
        raise HTTPException(status_code=410, detail="Bildirim fotoğrafının saklama süresi dolmuş")
    photo_path = (CITIZEN_PHOTO_DIR / row[0]).resolve()
    try:
        photo_path.relative_to(CITIZEN_PHOTO_DIR.resolve())
    except ValueError:
        raise HTTPException(status_code=404, detail="Bildirim fotoğrafı bulunamadı") from None
    if not photo_path.is_file():
        raise HTTPException(status_code=404, detail="Bildirim fotoğrafı bulunamadı")
    return FileResponse(photo_path, media_type="image/jpeg")


@app.patch("/api/citizen-reports/{report_id}")
def update_citizen_report(
    report_id: str,
    payload: CitizenReportStatusRequest,
    user: dict = Depends(require_roles("admin", "reviewer")),
):
    now = int(time.time())
    init_auth_db()
    with sqlite3.connect(AUTH_DB_PATH) as connection:
        connection.row_factory = sqlite3.Row
        report = connection.execute(
            "SELECT status FROM citizen_reports WHERE id = ?",
            (report_id,),
        ).fetchone()
        if report is None:
            raise HTTPException(status_code=404, detail="Vatandaş bildirimi bulunamadı")
        if report["status"] == "work_order_created":
            raise HTTPException(status_code=409, detail="İş emri oluşturulmuş bildirimin durumu buradan değiştirilemez")
        connection.execute(
            "UPDATE citizen_reports SET status = ?, updated_at = ? WHERE id = ?",
            (payload.status, now, report_id),
        )
    return {"id": report_id, "status": payload.status, "updated_at": now}


@app.post("/api/citizen-reports/{report_id}/work-orders", status_code=201)
def create_work_order(
    report_id: str,
    payload: WorkOrderCreateRequest,
    user: dict = Depends(require_roles("admin", "reviewer")),
):
    work_order_id = uuid.uuid4().hex
    now = int(time.time())
    init_auth_db()
    try:
        with sqlite3.connect(AUTH_DB_PATH) as connection:
            connection.row_factory = sqlite3.Row
            report = connection.execute(
                "SELECT status, category FROM citizen_reports WHERE id = ?",
                (report_id,),
            ).fetchone()
            if report is None:
                raise HTTPException(status_code=404, detail="Vatandaş bildirimi bulunamadı")
            if report["status"] not in {"new", "under_review"}:
                raise HTTPException(status_code=409, detail="Bu bildirim için iş emri oluşturulamaz")
            title = (
                payload.title.strip()
                if payload.title and payload.title.strip()
                else WORK_ORDER_DEFAULT_TITLES[report["category"]]
            )
            connection.execute(
                """
                INSERT INTO work_orders (
                    id, report_id, title, department, status, priority, due_date,
                    created_by, updated_by, created_at, updated_at
                ) VALUES (?, ?, ?, ?, 'assigned', ?, ?, ?, ?, ?, ?)
                """,
                (
                    work_order_id,
                    report_id,
                    title,
                    payload.department,
                    payload.priority,
                    payload.due_date,
                    user["id"],
                    user["id"],
                    now,
                    now,
                ),
            )
            connection.execute(
                "UPDATE citizen_reports SET status = 'work_order_created', updated_at = ? WHERE id = ?",
                (now, report_id),
            )
            connection.execute(
                """
                INSERT INTO work_order_events (
                    work_order_id, changed_by, old_status, new_status,
                    old_department, new_department, note, created_at
                ) VALUES (?, ?, NULL, 'assigned', NULL, ?, '', ?)
                """,
                (work_order_id, user["id"], payload.department, now),
            )
    except sqlite3.IntegrityError as error:
        raise HTTPException(status_code=409, detail="Bu bildirim için iş emri zaten oluşturulmuş") from error
    return {
        "id": work_order_id,
        "report_id": report_id,
        "status": "assigned",
        "priority": payload.priority,
        "due_date": payload.due_date,
    }


@app.post("/api/detections/{detection_id}/work-orders", status_code=201)
def create_finding_work_order(
    detection_id: str,
    payload: WorkOrderCreateRequest,
    user: dict = Depends(require_roles("admin", "reviewer")),
):
    record = None
    detection = None
    for item in load_records():
        found = next(
            (entry for entry in item["detections"] if entry["id"] == detection_id),
            None,
        )
        if found is not None:
            record = item
            detection = found
            break
    if record is None or detection is None:
        raise HTTPException(status_code=404, detail="Tespit bulunamadı")
    if detection["class_id"] == 0:
        raise HTTPException(status_code=400, detail="Erişilebilir rampa bulgusu için iş emri oluşturulmaz")
    state = review_data(load_statuses(), detection_id)
    if state["review_status"] != "approved":
        raise HTTPException(status_code=409, detail="İş emri oluşturmadan önce bulguyu onaylayın")

    point = next(
        (item for item in load_geo_points() if item["image"] == record["image"]),
        {},
    )
    title = (
        payload.title.strip()
        if payload.title and payload.title.strip()
        else WORK_ORDER_DEFAULT_TITLES.get(
            detection["class_name"], "Erişilebilirlik sorunu saha incelemesi"
        )
    )
    work_order_id = uuid.uuid4().hex
    now = int(time.time())
    init_auth_db()
    try:
        with sqlite3.connect(AUTH_DB_PATH) as connection:
            connection.execute(
                """
                INSERT INTO work_orders (
                    id, source_type, report_id, detection_id, image, class_name,
                    latitude, longitude, title, department, status, priority, due_date,
                    created_by, updated_by, created_at, updated_at
                ) VALUES (?, 'finding', NULL, ?, ?, ?, ?, ?, ?, ?, 'assigned', ?, ?, ?, ?, ?, ?)
                """,
                (
                    work_order_id,
                    detection_id,
                    record["image"],
                    detection["class_name"],
                    point.get("latitude"),
                    point.get("longitude"),
                    title,
                    payload.department,
                    payload.priority,
                    payload.due_date,
                    user["id"],
                    user["id"],
                    now,
                    now,
                ),
            )
            connection.execute(
                """
                INSERT INTO work_order_events (
                    work_order_id, changed_by, old_status, new_status,
                    old_department, new_department, note, created_at
                ) VALUES (?, ?, NULL, 'assigned', NULL, ?, '', ?)
                """,
                (work_order_id, user["id"], payload.department, now),
            )
    except sqlite3.IntegrityError as error:
        raise HTTPException(status_code=409, detail="Bu bulgu için iş emri zaten oluşturulmuş") from error
    return {
        "id": work_order_id,
        "source_type": "finding",
        "detection_id": detection_id,
        "title": title,
        "department": payload.department,
        "status": "assigned",
        "priority": payload.priority,
        "due_date": payload.due_date,
    }


@app.get("/api/work-orders")
def list_work_orders(user: dict = Depends(require_user)):
    return work_order_rows()


@app.get("/api/work-orders/export.csv")
def export_work_orders_csv(
    status: str = "all",
    source_type: str = "all",
    bbox: str | None = None,
    user: dict = Depends(require_user),
):
    rows = work_order_rows()
    if status != "all":
        rows = [row for row in rows if row["status"] == status]
    if source_type != "all":
        rows = [row for row in rows if row["source_type"] == source_type]
    if bbox:
        west, south, east, north = parse_map_bounds(bbox)
        rows = [
            row for row in rows
            if row["latitude"] is not None
            and row["longitude"] is not None
            and west <= row["longitude"] <= east
            and south <= row["latitude"] <= north
        ]

    priority_labels = {"normal": "Normal", "urgent": "Acil"}
    status_labels = {
        "assigned": "Atandı",
        "in_progress": "Çalışma sürüyor",
        "completed": "Tamamlandı",
    }
    source_labels = {
        "finding": "Model bulgusu",
        "citizen_report": "Vatandaş bildirimi",
    }
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow([
        "İş emri no", "Kaynak", "Başlık", "Sorumlu birim", "Öncelik",
        "Durum", "Hedef tarih", "Enlem", "Boylam", "Kayıt",
        "Açıklama", "Saha notu", "Oluşturma", "Güncelleme",
    ])
    for row in rows:
        record_ref = (
            Path(row["image"]).name
            if row["source_type"] == "finding"
            else (row.get("report_id") or "")
        )
        description = row.get("report_description") or row.get("class_name") or ""
        writer.writerow([
            row["id"][:8].upper(),
            source_labels.get(row["source_type"], row["source_type"]),
            row["title"],
            row["department"],
            priority_labels.get(row.get("priority", "normal"), "Normal"),
            status_labels.get(row["status"], row["status"]),
            row.get("due_date") or "",
            row["latitude"] if row["latitude"] is not None else "",
            row["longitude"] if row["longitude"] is not None else "",
            record_ref,
            description,
            row["resolution_note"],
            time.strftime("%Y-%m-%d %H:%M", time.localtime(row["created_at"])),
            time.strftime("%Y-%m-%d %H:%M", time.localtime(row["updated_at"])),
        ])
    return Response(
        content="\ufeff" + buffer.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="duzce_is_emirleri.csv"'},
    )


@app.patch("/api/work-orders/{work_order_id}")
def update_work_order(
    work_order_id: str,
    payload: WorkOrderUpdateRequest,
    user: dict = Depends(require_roles("admin", "reviewer")),
):
    updates = payload.model_dump(exclude_unset=True)
    if not updates:
        raise HTTPException(status_code=400, detail="Güncellenecek bir alan gönderilmedi")
    if any(value is None for value in updates.values()):
        raise HTTPException(status_code=400, detail="İş emri alanları boş bırakılamaz")

    now = int(time.time())
    with sqlite3.connect(AUTH_DB_PATH) as connection:
        connection.row_factory = sqlite3.Row
        order = connection.execute(
            "SELECT department, status, resolution_note, priority, due_date FROM work_orders WHERE id = ?",
            (work_order_id,),
        ).fetchone()
        if order is None:
            raise HTTPException(status_code=404, detail="İş emri bulunamadı")
        department = updates.get("department", order["department"])
        status = updates.get("status", order["status"])
        resolution_note = updates.get("resolution_note", order["resolution_note"])
        priority = updates.get("priority", order["priority"])
        due_date = updates.get("due_date", order["due_date"])
        if status == "completed" and not resolution_note.strip():
            raise HTTPException(
                status_code=400,
                detail="İş emri tamamlandı olarak işaretlenirken çözüm / saha notu girilmelidir",
            )
        connection.execute(
            """
            UPDATE work_orders
            SET department = ?, status = ?, resolution_note = ?, priority = ?,
                due_date = ?, updated_by = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                department,
                status,
                resolution_note.strip(),
                priority,
                due_date,
                user["id"],
                now,
                work_order_id,
            ),
        )
        if (
            department != order["department"]
            or status != order["status"]
            or priority != order["priority"]
            or due_date != order["due_date"]
            or "resolution_note" in updates
        ):
            connection.execute(
                """
                INSERT INTO work_order_events (
                    work_order_id, changed_by, old_status, new_status,
                    old_department, new_department, note, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    work_order_id,
                    user["id"],
                    order["status"],
                    status,
                    order["department"],
                    department,
                    resolution_note.strip(),
                    now,
                ),
            )
    return {
        "id": work_order_id,
        "department": department,
        "status": status,
        "resolution_note": resolution_note.strip(),
        "priority": priority,
        "due_date": due_date,
        "updated_at": now,
    }


@app.get("/api/meta")
def meta(bbox: str | None = None, user: dict = Depends(require_user)):
    records = records_in_map_bounds(load_records(), bbox)
    detections = [item for record in records for item in record["detections"]]
    distribution = {name: 0 for name in CLASS_NAMES.values()}
    for detection in detections:
        distribution[detection["class_name"]] += 1
    city_counts = {"Düzce": 0}
    for record in records:
        city = record.get("city")
        if city in city_counts:
            city_counts[city] += 1
    accessible_ramps = distribution["curb_ramp"]
    access_barriers = sum(
        distribution[class_name]
        for class_name in ("missing_ramp", "obstacle", "surface_problem")
    )
    return {
        "project": "Düzce Erişilebilirlik İnceleme",
        "active_model": str(MODEL_PATH.relative_to(ROOT)) if MODEL_PATH.exists() else "yok",
        "images": len(records),
        "detections": len(detections),
        "distribution": distribution,
        "city_counts": city_counts,
        "accessible_ramps": accessible_ramps,
        "access_barriers": access_barriers,
    }


@app.get("/api/model-metrics")
def model_metrics(user: dict = Depends(require_user)):
    if not FINE_TUNE_METRICS_PATH.exists():
        return {"fine_tuned": None}
    return {"fine_tuned": json.loads(FINE_TUNE_METRICS_PATH.read_text(encoding="utf-8"))}


@app.get("/api/geo-images")
def geo_images(user: dict = Depends(require_user)):
    records_by_image = {record["image"]: record for record in load_records()}
    statuses = load_statuses()
    output = load_geo_points()
    for point in output:
        record = records_by_image.get(point["image"], {})
        problems = [
            detection
            for detection in record.get("detections", [])
            if detection["class_id"] in {1, 2, 3}
            and review_data(statuses, detection["id"])["review_status"] != "false_positive"
        ]
        point["problem_count"] = len(problems)
        point["approved_problem_count"] = sum(
            review_data(statuses, detection["id"])["review_status"] == "approved"
            for detection in problems
        )
        point["pending_problem_count"] = sum(
            review_data(statuses, detection["id"])["review_status"] == "pending"
            for detection in problems
        )
        point["analysis_status"] = record.get("analysis_status", "analyzed")
    for report in citizen_report_rows():
        output.append({
            "id": f"citizen-report-{report['id']}",
            "kind": "citizen_report",
            "report_id": report["id"],
            "category": report["category"],
            "city": "Vatandaş bildirimi",
            "district": "",
            "latitude": report["latitude"],
            "longitude": report["longitude"],
            "problem_count": 1,
            "approved_problem_count": 0,
            "pending_problem_count": 0,
            "analysis_status": report["status"],
        })
    return output


@app.get("/api/review/summary")
def review_summary(
    confidence: float = Query(0.25, ge=0.0, le=1.0),
    bbox: str | None = None,
    user: dict = Depends(require_user),
):
    records = records_in_map_bounds(load_records(), bbox)
    return build_review_summary(records, load_statuses(), confidence)


@app.get("/api/images")
def images(
    class_name: str = "Tümü",
    confidence: float = Query(0.25, ge=0.0, le=1.0),
    review_status: str = "all",
    accessibility_impact: str = "all",
    bbox: str | None = None,
    user: dict = Depends(require_user),
):
    records = records_in_map_bounds(load_records(), bbox)
    statuses = load_statuses()
    output = []
    for record in records:
        filtered = filter_detections(
            record["detections"],
            statuses,
            class_name,
            confidence,
            review_status,
            accessibility_impact,
        )
        output.append({**record, "detections": filtered})
    return output


@app.get("/api/detections")
def detections(
    image: str,
    class_name: str = "Tümü",
    confidence: float = Query(0.25, ge=0.0, le=1.0),
    review_status: str = "all",
    accessibility_impact: str = "all",
    user: dict = Depends(require_user),
):
    statuses = load_statuses()
    for record in load_records():
        if record["image"] == image:
            filtered = filter_detections(
                record["detections"],
                statuses,
                class_name,
                confidence,
                review_status,
                accessibility_impact,
            )
            return {"image": image, "detections": filtered}
    raise HTTPException(status_code=404, detail="Görsel bulunamadı")


@app.get("/api/report/approved")
def approved_report(
    class_name: str = "Tümü",
    confidence: float = Query(0.25, ge=0.0, le=1.0),
    accessibility_impact: str = "all",
    bbox: str | None = None,
    user: dict = Depends(require_user),
):
    return build_report_rows(
        records_in_map_bounds(load_records(), bbox),
        load_statuses(),
        class_name,
        confidence,
        review_status="approved",
        accessibility_impact=accessibility_impact,
    )


@app.post("/api/review/{detection_id}")
def review(
    detection_id: str,
    request: ReviewRequest,
    user: dict = Depends(require_roles("admin", "reviewer")),
):
    allowed = {"approved", "false_positive", "pending"}
    if request.status not in allowed:
        raise HTTPException(status_code=400, detail="Geçersiz inceleme durumu")
    if request.status == "false_positive" and request.reason_code not in FALSE_POSITIVE_REASONS:
        raise HTTPException(status_code=400, detail="Hatalı tespit için bir neden seçin")
    if request.status != "false_positive" and request.reason_code:
        raise HTTPException(status_code=400, detail="Hata nedeni yalnızca hatalı tespit için kullanılabilir")
    statuses = load_statuses()
    valid_ids = {
        detection["id"]
        for record in load_records()
        for detection in record["detections"]
    }
    if detection_id not in valid_ids:
        raise HTTPException(status_code=404, detail="Tespit bulunamadı")
    statuses[detection_id] = {
        "status": request.status,
        "field_note": request.field_note.strip(),
        "reason_code": request.reason_code if request.status == "false_positive" else "",
    }
    save_statuses(statuses)
    return {"id": detection_id, **statuses[detection_id]}


def resolve_dataset_image(image):
    if ".." in Path(image).parts:
        raise HTTPException(status_code=400, detail="Geçersiz görsel yolu")
    image_path = (ROOT / image).resolve()
    allowed_roots = (IMAGE_DIR.resolve(), EXPANDED_IMAGE_DIR.resolve())
    if not any(image_path.is_relative_to(directory) for directory in allowed_roots):
        raise HTTPException(status_code=400, detail="Yalnızca veri kümesindeki görseller kullanılabilir")
    if not image_path.is_file():
        raise HTTPException(status_code=404, detail="Görsel bulunamadı")
    return image_path


def load_detection_model():
    if not MODEL_PATH.is_file():
        raise HTTPException(status_code=503, detail="Model ağırlığı bulunamadı")
    os.environ.setdefault("TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD", "1")
    from ultralytics import YOLO

    return YOLO(str(MODEL_PATH))


def run_model_detections(detector, image_path, confidence, run_id):
    results = detector.predict(source=str(image_path), conf=confidence, verbose=False)
    detections = []
    if results:
        result = results[0]
        for index, box in enumerate(result.boxes):
            class_id = int(box.cls.item())
            if class_id not in CLASS_NAMES:
                continue
            x1, y1, x2, y2 = box.xyxy[0].tolist()
            detections.append({
                "id": f"{image_path.stem}-infer-{run_id}-{index}",
                "class_id": class_id,
                "class_name": CLASS_NAMES[class_id],
                "confidence": float(box.conf.item()),
                "accessibility_impact": ACCESSIBILITY_IMPACTS[class_id],
                "model_version": MODEL_PATH.name,
                "source": "model_inference",
                "bbox": [x1, y1, x2, y2],
            })
    return detections


def save_inference_results(inference_results):
    INFERENCE_RESULTS_PATH.parent.mkdir(parents=True, exist_ok=True)
    INFERENCE_RESULTS_PATH.write_text(
        json.dumps(inference_results, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


@app.post("/api/infer")
def infer(
    image: str,
    confidence: float = Query(0.10, ge=0.0, le=1.0),
    user: dict = Depends(require_roles("admin", "reviewer")),
):
    image_path = resolve_dataset_image(image)
    detector = load_detection_model()
    detections = run_model_detections(detector, image_path, confidence, uuid.uuid4().hex[:10])

    inference_results = load_inference_results()
    inference_results[image] = {
        "model": MODEL_PATH.name,
        "detections": detections,
    }
    save_inference_results(inference_results)
    return {
        "image": image,
        "model": MODEL_PATH.name,
        "detections": detections,
    }


@app.post("/api/infer/region")
def infer_region(
    bbox: str,
    confidence: float = Query(0.10, ge=0.0, le=1.0),
    limit: int = Query(25, ge=1, le=100),
    user: dict = Depends(require_roles("admin", "reviewer")),
):
    west, south, east, north = parse_map_bounds(bbox)
    points_by_image = {point["image"]: point for point in load_geo_points()}
    candidates = []
    for record in load_records():
        point = points_by_image.get(record["image"])
        if point is None:
            continue
        if not (west <= point["longitude"] <= east and south <= point["latitude"] <= north):
            continue
        if record.get("analysis_status") != "not_analyzed":
            continue
        candidates.append(record)

    total = len(candidates)
    selected = candidates[:limit]
    analyzed = []
    detections_count = 0
    if selected:
        detector = load_detection_model()
        inference_results = load_inference_results()
        for record in selected:
            image_path = resolve_dataset_image(record["image"])
            detections = run_model_detections(
                detector, image_path, confidence, uuid.uuid4().hex[:10]
            )
            inference_results[record["image"]] = {
                "model": MODEL_PATH.name,
                "detections": detections,
            }
            analyzed.append({
                "image": record["image"],
                "detections": len(detections),
            })
            detections_count += len(detections)
        save_inference_results(inference_results)
    return {
        "model": MODEL_PATH.name,
        "total_candidates": total,
        "analyzed_count": len(analyzed),
        "detections_count": detections_count,
        "remaining": total - len(selected),
        "analyzed": analyzed,
    }


@app.post("/api/infer/reset")
def reset_inference(image: str, user: dict = Depends(require_roles("admin", "reviewer"))):
    resolve_dataset_image(image)
    inference_results = load_inference_results()
    if image not in inference_results:
        return {"image": image, "reset": False}
    del inference_results[image]
    INFERENCE_RESULTS_PATH.write_text(
        json.dumps(inference_results, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return {"image": image, "reset": True}





def build_csv_content(
    records,
    statuses,
    class_name="Tümü",
    confidence=0.25,
    review_status="all",
    accessibility_impact="all",
    image_sizes=None,
):
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer)
    rows = build_report_rows(
        records,
        statuses,
        class_name,
        confidence,
        review_status,
        accessibility_impact,
        image_sizes,
    )
    headers = list(rows[0]) if rows else [
        "record_id", "city", "image_name", "class_id", "class_name", "confidence",
        "accessibility_impact", "bbox_xywh", "review_status", "model_version", "field_note",
    ]
    writer.writerow(headers)
    for row in rows:
        values = [row[header] for header in headers]
        bbox_index = headers.index("bbox_xywh")
        values[bbox_index] = ",".join(f"{value:.4f}" for value in row["bbox_xywh"])
        writer.writerow(values)
    return buffer.getvalue()


@app.get("/api/export/csv")
def export_csv(
    class_name: str = "Tümü",
    confidence: float = Query(0.25, ge=0.0, le=1.0),
    review_status: str = "approved",
    accessibility_impact: str = "all",
    bbox: str | None = None,
    user: dict = Depends(require_user),
):
    content = build_csv_content(
        records_in_map_bounds(load_records(), bbox),
        load_statuses(),
        class_name,
        confidence,
        review_status,
        accessibility_impact,
    )
    return Response(
        content="\ufeff" + content,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="duzce_erisebilirlik_tespitleri.csv"'},
    )


@app.get("/api/export/json")
def export_json(
    class_name: str = "Tümü",
    confidence: float = Query(0.25, ge=0.0, le=1.0),
    review_status: str = "approved",
    accessibility_impact: str = "all",
    bbox: str | None = None,
    user: dict = Depends(require_user),
):
    output = build_report_rows(
        records_in_map_bounds(load_records(), bbox),
        load_statuses(),
        class_name,
        confidence,
        review_status,
        accessibility_impact,
    )
    return Response(
        content=json.dumps(output, ensure_ascii=False, indent=2),
        media_type="application/json",
        headers={"Content-Disposition": 'attachment; filename="duzce_erisebilirlik_tespitleri.json"'},
    )


@app.middleware("http")
async def protect_dataset_images(request: Request, call_next):
    if request.url.path.startswith("/data/") and session_user(
        request.cookies.get(SESSION_COOKIE)
    ) is None:
        return JSONResponse(status_code=401, content={"detail": "Oturum açmanız gerekiyor"})
    return await call_next(request)


app.mount("/data", StaticFiles(directory=ROOT / "data"), name="data")
app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")
