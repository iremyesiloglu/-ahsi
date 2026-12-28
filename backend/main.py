import base64
import binascii
import csv
import hashlib
import hmac
import io
import json
import math
import os
import re
import secrets
import sqlite3
import tempfile
import threading
import time
import uuid
from collections import Counter, defaultdict, deque
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Literal

import requests
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from PIL import Image, ImageOps
from pydantic import BaseModel, Field


ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")
IMAGE_DIR = ROOT / "data" / "ground_truth_150" / "images"
LABEL_DIR = ROOT / "data" / "ground_truth_150" / "labels"
EXPANDED_IMAGE_DIR = ROOT / "data" / "expanded_coverage" / "images"
DETECTION_PATH = ROOT / "results" / "detections.json"
STATUS_PATH = ROOT / "results" / "review_status.json"
INFERENCE_RESULTS_PATH = ROOT / "results" / "inference_results.json"
FINE_TUNE_METRICS_PATH = ROOT / "results" / "fine_tune_metrics.json"
IMAGE_METADATA_PATH = ROOT / "data" / "ground_truth_150" / "metadata.json"
EXPANDED_METADATA_PATH = ROOT / "data" / "expanded_coverage" / "metadata.json"
DISTRICT_BOUNDARIES_PATH = ROOT / "data" / "expanded_coverage" / "district_boundaries.json"
DUZCE_DISTRICT_ORDER = (
    "Düzce Merkez",
    "Akçakoca",
    "Cumayeri",
    "Çilimli",
    "Gölyaka",
    "Gümüşova",
    "Kaynaşlı",
    "Yığılca",
)
AUTH_DB_PATH = ROOT / "results" / "accessibility_users.sqlite3"
CITIZEN_PHOTO_DIR = ROOT / "data" / "citizen_reports" / "photos"
WORK_ORDER_PHOTO_DIR = ROOT / "data" / "work_orders" / "photos"
PLACE_QUERY_DIR = ROOT / "data" / "place_queries"
PLACE_QUERY_IMAGE_DIR = PLACE_QUERY_DIR / "images"
PLACE_QUERY_METADATA_PATH = PLACE_QUERY_DIR / "metadata.json"
MODEL_PATH = ROOT / "runs" / "train" / "accessibility_finetune" / "weights" / "best.pt"
SIDEWALK_MODEL_PATH = ROOT / "runs" / "train" / "sidewalk_check" / "model.pt"
FRONTEND_DIR = ROOT / "frontend"
THUMBNAIL_DIR = Path(tempfile.gettempdir()) / "duzce-erisebilirlik-thumbnails"
NOMINATIM_SEARCH_URL = "https://nominatim.openstreetmap.org/search"
NOMINATIM_REVERSE_URL = "https://nominatim.openstreetmap.org/reverse"
MAPILLARY_IMAGES_URL = "https://graph.mapillary.com/images"
HTTP_USER_AGENT = "DuzceAccessibilityReview/1.0 (student prototype)"
PLACE_SOURCE_LABEL = "Mapillary (konum sorgusu)"
VERIFICATION_SOURCE_LABEL = "Mapillary (çözüm doğrulaması)"
TARGET_CAPTURE_YEAR = 2026
TARGET_CAPTURE_CUTOFF_MS = int(
    datetime(TARGET_CAPTURE_YEAR, 1, 1, tzinfo=timezone(timedelta(hours=3))).timestamp() * 1000
)
# Mapillary'de Düzce için 2026 karesi yok; gösterilebilecek en güncel kareler 2025-07-18 tarihli.
RECENT_CAPTURE_CUTOFF_MS = int(
    datetime(2025, 1, 1, tzinfo=timezone(timedelta(hours=3))).timestamp() * 1000
)
PLACE_SEARCH_RESULT_LIMIT = 5
PLACE_PHOTO_SEARCH_RADII_METERS = (150, 600, 1500, 2500)
PLACE_PHOTO_NEARBY_DISTANCE_METERS = 500
PLACE_PHOTO_DUPLICATE_DISTANCE_METERS = 40.0
PLACE_QUERY_DUPLICATE_DISTANCE_METERS = 60.0
VERIFICATION_MIN_ORIGINAL_DISTANCE_METERS = 10.0
VERIFICATION_SAME_CAPTURE_WINDOW_MS = 6 * 60 * 60 * 1000
MAPILLARY_RESULT_LIMIT = 2000
TRACKING_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
TRACKING_CODE_LENGTH = 8
NEARBY_REPORT_RADIUS_METERS = 75.0
NEARBY_FRAME_RADIUS_METERS = 75.0
NEARBY_REPORT_LIMIT = 3
DUZCE_FALLBACK_BOUNDS = (30.75, 40.60, 31.88, 41.14)
NOMINATIM_MIN_INTERVAL_SECONDS = 1.1
PLACE_SEARCH_CACHE_SECONDS = 600
PLACE_SEARCH_CACHE_LIMIT = 200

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
WORK_ORDER_JOB_TYPES = {
    "ramp": "Rampa yapımı",
    "obstacle": "Engel kaldırma",
    "relocate": "Direk, levha veya konteyner taşıma",
    "pruning": "Ağaç ve bitki budama",
    "repair": "Kaldırım onarımı",
    "facility": "Durak veya tesis düzenleme",
    "inspection": "Yerinde inceleme",
}
CITIZEN_PHOTO_RETENTION_DAYS = int(os.getenv("CITIZEN_PHOTO_RETENTION_DAYS", "180"))
CITIZEN_REPORTS_PER_HOUR = int(os.getenv("CITIZEN_REPORTS_PER_HOUR", "3"))
HTTPS_ONLY = os.getenv("HTTPS_ONLY", "").lower() in {"1", "true", "yes"}
RATE_LIMIT_WINDOW_SECONDS = 60 * 60
MAX_RATE_LIMIT_CLIENTS = 10_000
_citizen_report_attempts = {}
_citizen_report_attempts_lock = threading.Lock()
LOGIN_MAX_FAILURES = 5
LOGIN_FAILURE_WINDOW_SECONDS = 15 * 60
_login_failures = {}
_login_failures_lock = threading.Lock()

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
    password: str | None = Field(default=None, max_length=256)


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


JobType = Literal["", "ramp", "obstacle", "relocate", "pruning", "repair", "facility", "inspection"]


class WorkOrderCreateRequest(BaseModel):
    department: Literal["Fen İşleri", "Ulaşım", "Park ve Bahçeler"]
    title: str | None = Field(default=None, min_length=4, max_length=160)
    priority: Literal["normal", "urgent"] = "normal"
    due_date: str = Field(default="", pattern=r"^$|^\d{4}-\d{2}-\d{2}$")
    job_type: JobType = ""
    assigned_user_id: int = Field(default=0, ge=0)
    assignee: str = Field(default="", max_length=80)
    address: str = Field(default="", max_length=300)
    instructions: str = Field(default="", max_length=2000)


class WorkOrderUpdateRequest(BaseModel):
    department: Literal["Fen İşleri", "Ulaşım", "Park ve Bahçeler"] | None = None
    status: Literal["assigned", "in_progress", "completed"] | None = None
    resolution_note: str | None = Field(default=None, max_length=2000)
    priority: Literal["normal", "urgent"] | None = None
    due_date: str | None = Field(default=None, pattern=r"^$|^\d{4}-\d{2}-\d{2}$")
    job_type: JobType | None = None
    assigned_user_id: int | None = Field(default=None, ge=0)
    assignee: str | None = Field(default=None, max_length=80)
    address: str | None = Field(default=None, max_length=300)
    instructions: str | None = Field(default=None, max_length=2000)


class WorkOrderPhotoRequest(BaseModel):
    photo_data: str = Field(min_length=20, max_length=7_000_000)


class WorkOrderVerificationRequest(BaseModel):
    verdict: Literal["resolved", "ongoing"]
    note: str = Field(default="", max_length=1000)


def check_due_date(due_date):
    """Reject dates that do not exist or are already in the past."""
    if not due_date:
        return
    try:
        parsed = datetime.strptime(due_date, "%Y-%m-%d").date()
    except ValueError:
        raise HTTPException(status_code=422, detail="Hedef tarih geçerli bir gün değil") from None
    if parsed < datetime.now().date():
        raise HTTPException(status_code=422, detail="Hedef tarih bugünden önce olamaz")


def generate_tracking_code():
    return "".join(secrets.choice(TRACKING_CODE_ALPHABET) for _ in range(TRACKING_CODE_LENGTH))


def normalize_tracking_code(value):
    return re.sub(r"[^A-Za-z0-9]", "", str(value or "")).upper()


def format_tracking_code(code):
    code = str(code or "")
    if len(code) != TRACKING_CODE_LENGTH:
        return code
    return f"{code[:4]}-{code[4:]}"


def backfill_tracking_codes(connection):
    missing = [
        row[0]
        for row in connection.execute(
            "SELECT id FROM citizen_reports WHERE tracking_code = ''"
        ).fetchall()
    ]
    if not missing:
        return
    used = {
        row[0]
        for row in connection.execute(
            "SELECT tracking_code FROM citizen_reports WHERE tracking_code != ''"
        ).fetchall()
    }
    for report_id in missing:
        code = generate_tracking_code()
        while code in used:
            code = generate_tracking_code()
        used.add(code)
        connection.execute(
            "UPDATE citizen_reports SET tracking_code = ? WHERE id = ?",
            (code, report_id),
        )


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
                tracking_code TEXT NOT NULL DEFAULT '',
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
                completed_at INTEGER,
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
            CREATE TABLE IF NOT EXISTS work_order_verifications (
                id TEXT PRIMARY KEY,
                work_order_id TEXT NOT NULL REFERENCES work_orders(id),
                image TEXT NOT NULL DEFAULT '',
                mapillary_id TEXT NOT NULL DEFAULT '',
                captured_at INTEGER,
                distance_m REAL,
                captured_after_work INTEGER NOT NULL DEFAULT 0,
                verdict TEXT NOT NULL DEFAULT '' CHECK (
                    verdict IN ('', 'resolved', 'ongoing')
                ),
                note TEXT NOT NULL DEFAULT '',
                created_by INTEGER NOT NULL REFERENCES users(id),
                created_at INTEGER NOT NULL,
                decided_by INTEGER REFERENCES users(id),
                decided_at INTEGER
            );
            CREATE TABLE IF NOT EXISTS review_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                detection_id TEXT NOT NULL,
                status TEXT NOT NULL,
                reason_code TEXT NOT NULL DEFAULT '',
                note TEXT NOT NULL DEFAULT '',
                user_id INTEGER NOT NULL,
                username TEXT NOT NULL,
                created_at INTEGER NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_work_order_verifications_order
                ON work_order_verifications(work_order_id, created_at);
            """
        )
        report_columns = {
            row[1] for row in connection.execute("PRAGMA table_info(citizen_reports)")
        }
        if "photo_deleted_at" not in report_columns:
            connection.execute(
                "ALTER TABLE citizen_reports ADD COLUMN photo_deleted_at INTEGER"
            )
        if "tracking_code" not in report_columns:
            connection.execute(
                "ALTER TABLE citizen_reports ADD COLUMN tracking_code TEXT NOT NULL DEFAULT ''"
            )
        backfill_tracking_codes(connection)
        connection.execute(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS idx_citizen_reports_tracking_code
            ON citizen_reports(tracking_code) WHERE tracking_code != ''
            """
        )
        order_columns = {
            row[1] for row in connection.execute("PRAGMA table_info(work_orders)")
        }
        if "source_type" not in order_columns:
            connection.commit()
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
        if "completed_at" not in order_columns:
            connection.execute("ALTER TABLE work_orders ADD COLUMN completed_at INTEGER")
            connection.execute(
                """
                UPDATE work_orders
                SET completed_at = updated_at
                WHERE status = 'completed' AND completed_at IS NULL
                """
            )
        for column in ("assignee", "address", "instructions", "job_type"):
            if column not in order_columns:
                connection.execute(
                    f"ALTER TABLE work_orders ADD COLUMN {column} TEXT NOT NULL DEFAULT ''"
                )
        if "assigned_user_id" not in order_columns:
            connection.execute("ALTER TABLE work_orders ADD COLUMN assigned_user_id INTEGER")
        event_columns = {
            row[1] for row in connection.execute("PRAGMA table_info(work_order_events)")
        }
        if "detail" not in event_columns:
            connection.execute(
                "ALTER TABLE work_order_events ADD COLUMN detail TEXT NOT NULL DEFAULT ''"
            )
        verification_columns = {
            row[1] for row in connection.execute("PRAGMA table_info(work_order_verifications)")
        }
        if "source" not in verification_columns:
            connection.execute(
                "ALTER TABLE work_order_verifications ADD COLUMN source TEXT NOT NULL DEFAULT 'mapillary'"
            )


def login_failure_key(request, username):
    return (request.client.host if request.client else "unknown", username)


def check_login_allowed(key, now=None):
    now = time.time() if now is None else now
    with _login_failures_lock:
        failures = [at for at in _login_failures.get(key, []) if at > now - LOGIN_FAILURE_WINDOW_SECONDS]
        if not failures:
            _login_failures.pop(key, None)
            return
        _login_failures[key] = failures
        if len(failures) >= LOGIN_MAX_FAILURES:
            retry_after = max(1, int(failures[0] + LOGIN_FAILURE_WINDOW_SECONDS - now))
            raise HTTPException(
                status_code=429,
                detail=(
                    "Çok fazla hatalı giriş denendi. "
                    f"Yaklaşık {math.ceil(retry_after / 60)} dakika sonra tekrar deneyin."
                ),
                headers={"Retry-After": str(retry_after)},
            )


def record_login_failure(key, now=None):
    now = time.time() if now is None else now
    with _login_failures_lock:
        if len(_login_failures) >= MAX_RATE_LIMIT_CLIENTS:
            cutoff = now - LOGIN_FAILURE_WINDOW_SECONDS
            for old_key in [k for k, items in _login_failures.items() if items[-1] <= cutoff]:
                del _login_failures[old_key]
        _login_failures.setdefault(key, []).append(now)


def clear_login_failures(key):
    with _login_failures_lock:
        _login_failures.pop(key, None)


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
            image = ImageOps.exif_transpose(image)
            image.convert("RGB").save(normalized, format="JPEG", quality=88, optimize=True)
            return normalized.getvalue()
    except HTTPException:
        raise
    except (Image.DecompressionBombError, OSError, ValueError):
        raise HTTPException(status_code=422, detail="Geçerli bir fotoğraf yükleyin") from None


def photo_capture_time(photo_data):
    """Capture time (ms) from the photo's EXIF block, or None when the camera did not store it."""
    try:
        image_bytes = base64.b64decode(photo_data.split(",", 1)[1])
        with Image.open(io.BytesIO(image_bytes)) as image:
            exif = image.getexif()
            raw = exif.get_ifd(0x8769).get(0x9003) or exif.get(0x0132)
        return int(datetime.strptime(str(raw).strip("\x00 "), "%Y:%m:%d %H:%M:%S").timestamp() * 1000)
    except (ValueError, IndexError, OSError, OverflowError):
        return None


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
                reports.tracking_code,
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


def dataset_capture_times():
    captured = {}
    for metadata_path, _ in dataset_metadata_sources():
        for item in read_metadata_list(metadata_path):
            if not isinstance(item, dict) or item.get("captured_at") is None:
                continue
            raw_image = item.get("filepath")
            if isinstance(raw_image, str):
                captured[raw_image.replace("\\", "/")] = item["captured_at"]
    return captured


def verification_payload(order, verification, frame_capture_times):
    if order["source_type"] == "finding":
        before = {
            "kind": "finding_frame",
            "image": order["image"],
            "report_id": None,
            "photo_available": True,
            "captured_at": frame_capture_times.get((order["image"] or "").replace("\\", "/")),
        }
    else:
        before = {
            "kind": "citizen_photo",
            "image": "",
            "report_id": order["report_id"],
            "photo_available": bool(order.get("report_photo_name")),
            "captured_at": order["report_created_at"] * 1000 if order.get("report_created_at") else None,
        }
    return {
        "id": verification["id"],
        "source": verification["source"],
        "photo_url": (
            f"/api/work-order-photos/{verification['id']}"
            if verification["source"] == "upload"
            else ""
        ),
        "image": verification["image"],
        "mapillary_id": verification["mapillary_id"],
        "captured_at": verification["captured_at"],
        "target_capture_year": TARGET_CAPTURE_YEAR,
        "capture_year_ok": is_target_year_capture(verification["captured_at"]),
        "distance_m": verification["distance_m"],
        "captured_after_work": bool(verification["captured_after_work"]),
        "verdict": verification["verdict"],
        "note": verification["note"],
        "created_at": verification["created_at"],
        "decided_at": verification["decided_at"],
        "before": before,
    }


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
                orders.completed_at,
                orders.assignee,
                orders.address,
                orders.instructions,
                orders.job_type,
                orders.assigned_user_id,
                assigned.username AS assigned_user_name,
                creators.username AS created_by_name,
                editors.username AS updated_by_name,
                COALESCE(orders.latitude, reports.latitude) AS latitude,
                COALESCE(orders.longitude, reports.longitude) AS longitude,
                orders.created_at,
                orders.updated_at,
                reports.category AS report_category,
                reports.description AS report_description,
                reports.photo_name AS report_photo_name,
                reports.created_at AS report_created_at
            FROM work_orders AS orders
            LEFT JOIN citizen_reports AS reports ON reports.id = orders.report_id
            LEFT JOIN users AS creators ON creators.id = orders.created_by
            LEFT JOIN users AS assigned ON assigned.id = orders.assigned_user_id
            LEFT JOIN users AS editors ON editors.id = orders.updated_by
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
        verification_rows = connection.execute(
            """
            SELECT * FROM work_order_verifications
            ORDER BY created_at ASC, rowid ASC
            """
        ).fetchall()
        event_rows = connection.execute(
            """
            SELECT events.work_order_id, events.old_status, events.new_status,
                events.old_department, events.new_department, events.note, events.detail,
                events.created_at, users.username AS changed_by_name
            FROM work_order_events AS events
            LEFT JOIN users ON users.id = events.changed_by
            ORDER BY events.created_at ASC, events.id ASC
            """
        ).fetchall()
    order_events = {}
    for event in event_rows:
        item = dict(event)
        order_events.setdefault(item.pop("work_order_id"), []).append(item)
    latest_verifications = {}
    for verification in verification_rows:
        latest_verifications[verification["work_order_id"]] = dict(verification)
    frame_capture_times = dataset_capture_times()
    output = []
    for row in rows:
        order = dict(row)
        order["district"] = (
            district_for_coordinates(order["longitude"], order["latitude"])
            if order["latitude"] is not None and order["longitude"] is not None
            else ""
        )
        order["captured_at"] = frame_capture_times.get(order["image"]) if order["image"] else None
        order["job_type_label"] = WORK_ORDER_JOB_TYPES.get(order["job_type"], "")
        order["events"] = order_events.get(order["id"], [])
        verification = latest_verifications.get(order["id"])
        order["verification"] = (
            verification_payload(order, verification, frame_capture_times)
            if verification
            else None
        )
        output.append(order)
    return output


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


def assigned_user(connection, user_id):
    """Return (id, name) of the staff account a work order is sent to, or (None, "")."""
    if not user_id:
        return None, ""
    row = connection.execute(
        "SELECT username FROM users WHERE id = ? AND active = 1 AND role IN ('admin', 'reviewer')",
        (user_id,),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=422, detail="Seçilen çalışan bulunamadı veya hesabı kapalı")
    return user_id, row[0]


def created_order_detail(payload, assigned_name):
    """First line of the order history: who the order was sent to."""
    receiver = " · ".join(
        part for part in (payload.department, assigned_name, payload.assignee.strip()) if part
    )
    return f"İş emri açıldı ve gönderildi: {receiver}"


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
            "reviewed_by": value.get("reviewed_by", ""),
            "reviewed_at": value.get("reviewed_at"),
        }
    return {
        "review_status": value or "pending",
        "field_note": "",
        "reason_code": "",
        "reviewed_by": "",
        "reviewed_at": None,
    }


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


def reference_metadata_ids():
    if not IMAGE_METADATA_PATH.exists():
        return set()
    ids = set()
    for item in json.loads(IMAGE_METADATA_PATH.read_text(encoding="utf-8")):
        if isinstance(item, dict) and item.get("id") is not None:
            ids.add(str(item["id"]))
    return ids


def append_expanded_coverage_records(records):
    if not EXPANDED_METADATA_PATH.exists():
        return records

    output = list(records)
    known_images = {record["image"] for record in output}
    known_ids = reference_metadata_ids()
    for item in json.loads(EXPANDED_METADATA_PATH.read_text(encoding="utf-8")):
        if not isinstance(item, dict):
            continue
        item_id = item.get("id")
        if item_id is not None:
            if str(item_id) in known_ids:
                continue
            known_ids.add(str(item_id))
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
        records = filter_duzce_records(
            append_place_query_records(append_expanded_coverage_records(records))
        )
        return filter_recent_records(apply_inference_results(mark_empty_frames_unanalyzed(records)))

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
    records = filter_duzce_records(
        append_place_query_records(append_expanded_coverage_records(records))
    )
    return filter_recent_records(apply_inference_results(mark_empty_frames_unanalyzed(records)))


_district_boundary_cache = {"path": None, "mtime": None, "boundaries": {}}


def _iter_geometry_positions(geometry):
    stack = [geometry.get("coordinates")]
    while stack:
        value = stack.pop()
        if (
            isinstance(value, (list, tuple))
            and len(value) >= 2
            and all(isinstance(part, (int, float)) for part in value[:2])
        ):
            yield value[0], value[1]
        elif isinstance(value, (list, tuple)):
            stack.extend(value)


def geometry_bounds(geometry):
    longitudes, latitudes = zip(*_iter_geometry_positions(geometry))
    return min(longitudes), min(latitudes), max(longitudes), max(latitudes)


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
    if geometry_type not in {"Polygon", "MultiPolygon"}:
        return False
    coordinates = geometry.get("coordinates", [])
    polygons = [coordinates] if geometry_type == "Polygon" else coordinates
    for polygon in polygons:
        if (
            polygon
            and point_in_ring(longitude, latitude, polygon[0])
            and not any(point_in_ring(longitude, latitude, hole) for hole in polygon[1:])
        ):
            return True
    return False


def load_duzce_district_boundaries():
    if not DISTRICT_BOUNDARIES_PATH.is_file():
        return {}
    mtime = DISTRICT_BOUNDARIES_PATH.stat().st_mtime
    if (
        _district_boundary_cache["path"] == str(DISTRICT_BOUNDARIES_PATH)
        and _district_boundary_cache["mtime"] == mtime
    ):
        return _district_boundary_cache["boundaries"]
    raw = json.loads(DISTRICT_BOUNDARIES_PATH.read_text(encoding="utf-8"))
    boundaries = {
        key.split("|", 1)[1]: geometry
        for key, geometry in raw.items()
        if key.startswith("Düzce|") and isinstance(geometry, dict)
    }
    _district_boundary_cache.update(
        path=str(DISTRICT_BOUNDARIES_PATH),
        mtime=mtime,
        boundaries=boundaries,
    )
    return boundaries


def district_for_coordinates(longitude, latitude):
    for district, geometry in load_duzce_district_boundaries().items():
        if point_in_geometry(longitude, latitude, geometry):
            return district
    return ""


def dataset_metadata_sources():
    return (
        (IMAGE_METADATA_PATH, "data/ground_truth_150/images/"),
        (EXPANDED_METADATA_PATH, "data/expanded_coverage/images/"),
        (PLACE_QUERY_METADATA_PATH, "data/place_queries/images/"),
    )


def read_metadata_list(path):
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    return data if isinstance(data, list) else []


def place_query_metadata():
    return read_metadata_list(PLACE_QUERY_METADATA_PATH)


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
    return 2 * radius * math.asin(min(1.0, math.sqrt(value)))


def is_target_year_capture(captured_at):
    try:
        return int(captured_at) >= TARGET_CAPTURE_CUTOFF_MS
    except (TypeError, ValueError):
        return False


def is_recent_capture(captured_at):
    try:
        return int(captured_at) >= RECENT_CAPTURE_CUTOFF_MS
    except (TypeError, ValueError):
        return False


def filter_recent_records(records):
    captured = dataset_capture_times()
    return [
        record
        for record in records
        if is_recent_capture(captured.get((record.get("image") or "").replace("\\", "/")))
    ]


def capture_day_rank(captured_at):
    try:
        return int(captured_at) // 86_400_000
    except (TypeError, ValueError):
        return 0


def coordinates_in_duzce(longitude, latitude):
    if load_duzce_district_boundaries():
        return bool(district_for_coordinates(longitude, latitude))
    west, south, east, north = DUZCE_FALLBACK_BOUNDS
    return west <= longitude <= east and south <= latitude <= north


def dataset_frames():
    frames = []
    seen_ids = set()
    for metadata_path, allowed_prefix in dataset_metadata_sources():
        metadata_root = (ROOT / allowed_prefix).resolve()
        for item in read_metadata_list(metadata_path):
            if not isinstance(item, dict) or item.get("id") is None:
                continue
            frame_id = str(item["id"])
            if frame_id in seen_ids:
                continue
            raw_image = item.get("filepath")
            if not isinstance(raw_image, str):
                continue
            image = raw_image.replace("\\", "/")
            if not image.startswith(allowed_prefix):
                continue
            image_path = (ROOT / image).resolve()
            try:
                image_path.relative_to(metadata_root)
            except ValueError:
                continue
            if not image_path.is_file():
                continue
            seen_ids.add(frame_id)
            geometry = item.get("geometry")
            coordinates = geometry.get("coordinates") if isinstance(geometry, dict) else None
            latitude = longitude = None
            if isinstance(coordinates, (list, tuple)) and len(coordinates) == 2:
                try:
                    longitude, latitude = float(coordinates[0]), float(coordinates[1])
                except (TypeError, ValueError):
                    longitude = latitude = None
            if latitude is not None and not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
                latitude = longitude = None
            frames.append({
                "id": frame_id,
                "image": image,
                "latitude": latitude,
                "longitude": longitude,
            })
    return frames


def find_existing_dataset_frame(frame_id, latitude, longitude, max_distance_m):
    capture_times = dataset_capture_times()
    nearest = None
    for frame in dataset_frames():
        if frame["id"] == frame_id:
            return frame
        if frame["latitude"] is None or frame["longitude"] is None:
            continue
        if not is_recent_capture(capture_times.get(frame["image"])):
            continue
        distance = haversine_meters(latitude, longitude, frame["latitude"], frame["longitude"])
        if distance <= max_distance_m and (nearest is None or distance < nearest[0]):
            nearest = (distance, frame)
    return nearest[1] if nearest else None


def existing_place_query_frame(latitude, longitude, max_distance_m):
    image_root = PLACE_QUERY_IMAGE_DIR.resolve()
    for item in place_query_metadata():
        if not isinstance(item, dict):
            continue
        if not is_recent_capture(item.get("captured_at")):
            continue
        raw_image = item.get("filepath")
        if not isinstance(raw_image, str):
            continue
        image = raw_image.replace("\\", "/")
        if not image.startswith("data/place_queries/images/"):
            continue
        try:
            (ROOT / image).resolve().relative_to(image_root)
        except ValueError:
            continue
        if not (ROOT / image).is_file():
            continue
        try:
            query_latitude = float(item.get("query_latitude"))
            query_longitude = float(item.get("query_longitude"))
        except (TypeError, ValueError):
            continue
        if haversine_meters(latitude, longitude, query_latitude, query_longitude) > max_distance_m:
            continue
        geometry = item.get("geometry")
        coordinates = geometry.get("coordinates") if isinstance(geometry, dict) else None
        if not isinstance(coordinates, (list, tuple)) or len(coordinates) < 2:
            continue
        try:
            frame_longitude, frame_latitude = float(coordinates[0]), float(coordinates[1])
        except (TypeError, ValueError):
            continue
        return {
            "id": str(item.get("id") or ""),
            "image": image,
            "district": item.get("district") or "",
            "latitude": frame_latitude,
            "longitude": frame_longitude,
            "distance_m": haversine_meters(latitude, longitude, frame_latitude, frame_longitude),
            "captured_at": item.get("captured_at"),
            "compass": item.get("compass"),
            "on_foot": item.get("on_foot"),
        }
    return None


def append_place_query_records(records):
    if not PLACE_QUERY_METADATA_PATH.exists():
        return records

    output = list(records)
    known_images = {record["image"] for record in output}
    for item in read_metadata_list(PLACE_QUERY_METADATA_PATH):
        if not isinstance(item, dict):
            continue
        raw_image = item.get("filepath")
        if not isinstance(raw_image, str):
            continue
        image = raw_image.replace("\\", "/")
        if not image.startswith("data/place_queries/images/") or image in known_images:
            continue
        image_path = (ROOT / image).resolve()
        try:
            image_path.relative_to(PLACE_QUERY_IMAGE_DIR.resolve())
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


def load_geo_points():
    output = []
    seen_ids = set()
    metadata_sources = dataset_metadata_sources()
    for metadata_path, allowed_prefix in metadata_sources:
        if not metadata_path.exists():
            continue
        for item in read_metadata_list(metadata_path):
            if not isinstance(item, dict):
                continue
            city = item.get("city")
            if not is_duzce_city(city):
                continue
            if not is_recent_capture(item.get("captured_at")):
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
            item_id = item.get("id")
            if item_id is not None:
                if str(item_id) in seen_ids:
                    continue
                seen_ids.add(str(item_id))
            point = {
                "image": image_path,
                "city": "Düzce",
                "district": item.get("district") or district_for_coordinates(longitude, latitude),
                "latitude": latitude,
                "longitude": longitude,
            }
            if item.get("sampling_category"):
                point["sampling_category"] = item["sampling_category"]
            for key in ("captured_at", "compass", "source", "on_foot"):
                if item.get(key) is not None:
                    point[key] = item[key]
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


def records_in_selection(records, bbox=None, district=None, category=None):
    if bbox is None and not district and not category:
        return records
    bounds = parse_map_bounds(bbox) if bbox is not None else None
    if district and district not in load_duzce_district_boundaries():
        raise HTTPException(status_code=422, detail="Geçersiz ilçe seçimi")
    points_by_image = {point["image"]: point for point in load_geo_points()}
    selected = []
    for record in records:
        point = points_by_image.get(record["image"])
        if point is None:
            continue
        if bounds is not None:
            west, south, east, north = bounds
            if not (
                west <= point["longitude"] <= east
                and south <= point["latitude"] <= north
            ):
                continue
        if district and point.get("district") != district:
            continue
        if category and point.get("sampling_category") != category:
            continue
        selected.append(record)
    return selected


def records_in_map_bounds(records, bounds):
    return records_in_selection(records, bbox=bounds)


@app.get("/api/auth/me")
def auth_me(request: Request):
    user = session_user(request.cookies.get(SESSION_COOKIE))
    return {"authenticated": user is not None, "user": user}


@app.post("/api/auth/login")
def auth_login(request: Request, payload: LoginRequest):
    init_auth_db()
    username = payload.username.strip().lower()
    failure_key = login_failure_key(request, username)
    check_login_allowed(failure_key)
    with sqlite3.connect(AUTH_DB_PATH) as connection:
        connection.row_factory = sqlite3.Row
        row = connection.execute(
            "SELECT id, username, password_hash, role FROM users WHERE username = ? AND active = 1",
            (username,),
        ).fetchone()
    if row is None or not verify_password(payload.password, row["password_hash"]):
        record_login_failure(failure_key)
        raise HTTPException(status_code=401, detail="Kullanıcı adı veya parola hatalı")
    clear_login_failures(failure_key)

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


@app.get("/api/assignees")
def list_assignees(user: dict = Depends(require_user)):
    """Staff accounts a work order can be sent to."""
    init_auth_db()
    with sqlite3.connect(AUTH_DB_PATH) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute(
            """
            SELECT id, username FROM users
            WHERE active = 1 AND role IN ('admin', 'reviewer') ORDER BY username
            """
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
    new_password = updates.pop("password", None)
    if new_password is not None:
        if len(new_password) < 12:
            raise HTTPException(status_code=400, detail="Parola en az 12 karakter olmalıdır.")
        updates["password_hash"] = password_hash(new_password)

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
        if new_password is not None and user_id != user["id"]:
            connection.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
    updates.pop("password_hash", None)
    return {"id": user_id, **updates}


@app.on_event("startup")
def expire_photos_on_startup():
    expire_old_citizen_photos()


@app.post("/api/citizen-reports", status_code=201)
def create_citizen_report(payload: CitizenReportRequest, request: Request):
    if not coordinates_in_duzce(payload.longitude, payload.latitude):
        raise HTTPException(
            status_code=422,
            detail="Seçilen konum Düzce il sınırları dışında. Lütfen Düzce içinde bir nokta seçin.",
        )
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
    tracking_code = ""
    try:
        init_auth_db()
        for attempt in range(5):
            candidate_code = generate_tracking_code()
            try:
                with sqlite3.connect(AUTH_DB_PATH) as connection:
                    connection.execute(
                        """
                        INSERT INTO citizen_reports (
                            id, category, description, latitude, longitude,
                            photo_name, tracking_code, status, created_at, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, 'new', ?, ?)
                        """,
                        (
                            report_id,
                            payload.category,
                            payload.description.strip(),
                            payload.latitude,
                            payload.longitude,
                            photo_name,
                            candidate_code,
                            now,
                            now,
                        ),
                    )
                tracking_code = candidate_code
                break
            except sqlite3.IntegrityError:
                if attempt == 4:
                    raise
    except sqlite3.Error:
        photo_path.unlink(missing_ok=True)
        raise
    return {
        "id": report_id,
        "tracking_code": tracking_code,
        "status": "new",
        "created_at": now,
    }


@app.get("/api/citizen-reports")
def list_citizen_reports(user: dict = Depends(require_user)):
    return citizen_report_rows()


@app.get("/api/citizen-reports/nearby")
def nearby_citizen_reports(
    latitude: float = Query(..., ge=-90, le=90),
    longitude: float = Query(..., ge=-180, le=180),
):
    nearby_reports = []
    for report in citizen_report_rows():
        if report["status"] == "rejected":
            continue
        distance = haversine_meters(
            latitude, longitude, report["latitude"], report["longitude"]
        )
        if distance <= NEARBY_REPORT_RADIUS_METERS:
            nearby_reports.append({
                "category": report["category"],
                "status": report["status"],
                "work_order_status": report["work_order_status"],
                "distance_m": round(distance),
                "created_at": report["created_at"],
            })
    nearby_reports.sort(key=lambda item: item["distance_m"])
    frame_count = 0
    nearest_frame_m = None
    for point in load_geo_points():
        distance = haversine_meters(
            latitude, longitude, point["latitude"], point["longitude"]
        )
        if distance > NEARBY_FRAME_RADIUS_METERS:
            continue
        frame_count += 1
        if nearest_frame_m is None or distance < nearest_frame_m:
            nearest_frame_m = distance
    return {
        "radius_m": NEARBY_REPORT_RADIUS_METERS,
        "frame_radius_m": NEARBY_FRAME_RADIUS_METERS,
        "report_count": len(nearby_reports),
        "reports": nearby_reports[:NEARBY_REPORT_LIMIT],
        "frames": {
            "count": frame_count,
            "nearest_m": round(nearest_frame_m) if nearest_frame_m is not None else None,
        },
    }


@app.get("/api/public/problems")
def public_problems():
    """Problems confirmed by the municipality, without photos, texts or names."""
    problems = []
    ordered_findings = set()
    for order in work_order_rows():
        if order["detection_id"]:
            ordered_findings.add(order["detection_id"])
        if order["latitude"] is None or order["longitude"] is None:
            continue
        problems.append({
            "category": order["class_name"] or order["report_category"] or "other",
            "status": order["status"],
            "latitude": round(order["latitude"], 5),
            "longitude": round(order["longitude"], 5),
            "district": order["district"],
            "due_date": order["due_date"] if order["status"] != "completed" else "",
            "updated_at": order["updated_at"],
        })
    statuses = load_statuses()
    points = {point["image"]: point for point in load_geo_points()}
    for record in load_records():
        point = points.get(record["image"])
        if point is None:
            continue
        for detection in record["detections"]:
            if detection["class_id"] == 0 or detection["id"] in ordered_findings:
                continue
            if review_data(statuses, detection["id"])["review_status"] != "approved":
                continue
            problems.append({
                "category": detection["class_name"],
                "status": "confirmed",
                "latitude": round(point["latitude"], 5),
                "longitude": round(point["longitude"], 5),
                "district": point.get("district", ""),
                "due_date": "",
                "updated_at": None,
            })
    return problems


@app.get("/api/citizen-reports/track/{code}")
def track_citizen_report(code: str):
    normalized = normalize_tracking_code(code)
    not_found = HTTPException(
        status_code=404,
        detail="Takip kodu bulunamadı. Kodu kontrol edip tekrar deneyin.",
    )
    if len(normalized) != TRACKING_CODE_LENGTH:
        raise not_found
    expire_old_citizen_photos()
    with sqlite3.connect(AUTH_DB_PATH) as connection:
        connection.row_factory = sqlite3.Row
        row = connection.execute(
            """
            SELECT
                reports.tracking_code,
                reports.category,
                reports.status,
                reports.created_at,
                reports.updated_at,
                orders.status AS work_order_status,
                orders.updated_at AS work_order_updated_at
            FROM citizen_reports AS reports
            LEFT JOIN work_orders AS orders ON orders.report_id = reports.id
            WHERE reports.tracking_code = ?
            """,
            (normalized,),
        ).fetchone()
    if row is None:
        raise not_found
    return {
        "tracking_code": row["tracking_code"],
        "tracking_code_display": format_tracking_code(row["tracking_code"]),
        "category": row["category"],
        "status": row["status"],
        "work_order_status": row["work_order_status"],
        "created_at": row["created_at"],
        "updated_at": row["work_order_updated_at"] or row["updated_at"],
    }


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


@app.post("/api/citizen-reports/{report_id}/suggestion")
def suggest_citizen_report_category(
    report_id: str,
    user: dict = Depends(require_roles("admin", "reviewer")),
):
    """Model's guess for the problem type in the citizen's photo; staff make the decision."""
    init_auth_db()
    with sqlite3.connect(AUTH_DB_PATH) as connection:
        row = connection.execute(
            "SELECT photo_name FROM citizen_reports WHERE id = ?", (report_id,)
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Vatandaş bildirimi bulunamadı")
    photo = CITIZEN_PHOTO_DIR / row[0] if row[0] else None
    if photo is None or not photo.is_file():
        raise HTTPException(status_code=404, detail="Bildirim fotoğrafı bulunamadı")
    checker = load_sidewalk_check()
    if checker is None:
        raise HTTPException(status_code=503, detail="Fotoğraf modeli kurulu değil")
    with Image.open(photo) as image:
        category, confidence = checker.suggest(image)
    return {"category": category, "confidence": round(confidence, 2), "certain": confidence > 0.6}


@app.post("/api/citizen-reports/{report_id}/work-orders", status_code=201)
def create_work_order(
    report_id: str,
    payload: WorkOrderCreateRequest,
    user: dict = Depends(require_roles("admin", "reviewer")),
):
    check_due_date(payload.due_date)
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
            assigned_id, assigned_name = assigned_user(connection, payload.assigned_user_id)
            connection.execute(
                """
                INSERT INTO work_orders (
                    id, report_id, title, department, status, priority, due_date,
                    assignee, address, instructions, job_type, assigned_user_id,
                    created_by, updated_by, created_at, updated_at
                ) VALUES (?, ?, ?, ?, 'assigned', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    work_order_id,
                    report_id,
                    title,
                    payload.department,
                    payload.priority,
                    payload.due_date,
                    payload.assignee.strip(),
                    payload.address.strip(),
                    payload.instructions.strip(),
                    payload.job_type,
                    assigned_id,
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
                    old_department, new_department, note, created_at, detail
                ) VALUES (?, ?, NULL, 'assigned', NULL, ?, '', ?, ?)
                """,
                (
                    work_order_id, user["id"], payload.department, now,
                    created_order_detail(payload, assigned_name),
                ),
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
    check_due_date(payload.due_date)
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
            assigned_id, assigned_name = assigned_user(connection, payload.assigned_user_id)
            connection.execute(
                """
                INSERT INTO work_orders (
                    id, source_type, report_id, detection_id, image, class_name,
                    latitude, longitude, title, department, status, priority, due_date,
                    assignee, address, instructions, job_type, assigned_user_id,
                    created_by, updated_by, created_at, updated_at
                ) VALUES (?, 'finding', NULL, ?, ?, ?, ?, ?, ?, ?, 'assigned', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
                    payload.assignee.strip(),
                    payload.address.strip(),
                    payload.instructions.strip(),
                    payload.job_type,
                    assigned_id,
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
                    old_department, new_department, note, created_at, detail
                ) VALUES (?, ?, NULL, 'assigned', NULL, ?, '', ?, ?)
                """,
                (
                    work_order_id, user["id"], payload.department, now,
                    created_order_detail(payload, assigned_name),
                ),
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


def spreadsheet_cell(value):
    """Keep user text from being run as a formula when the list is opened in Excel."""
    text = "" if value is None else str(value)
    return f"'{text}" if text[:1] in {"=", "+", "-", "@", "\t", "\r"} else text


def decimal_comma(value):
    return "" if value is None else str(value).replace(".", ",")


@app.get("/api/work-orders/export.csv")
def export_work_orders_csv(
    status: str = "all",
    source_type: str = "all",
    bbox: str | None = None,
    district: str | None = None,
    receiver: str | None = None,
    user: dict = Depends(require_user),
):
    rows = work_order_rows()
    if receiver == "me":
        rows = [row for row in rows if row["assigned_user_id"] == user["id"]]
    elif receiver:
        rows = [row for row in rows if row["department"] == receiver]
    today = time.strftime("%Y-%m-%d")
    if status in {"open", "late", "today"}:
        rows = [row for row in rows if row["status"] != "completed"]
        if status == "late":
            rows = [row for row in rows if row["due_date"] and row["due_date"] < today]
        elif status == "today":
            rows = [row for row in rows if row["due_date"] == today]
    elif status != "all":
        rows = [row for row in rows if row["status"] == status]
    if source_type != "all":
        rows = [row for row in rows if row["source_type"] == source_type]
    if district:
        if district not in load_duzce_district_boundaries():
            raise HTTPException(status_code=422, detail="Geçersiz ilçe seçimi")
        rows = [
            row for row in rows
            if row["latitude"] is not None
            and row["longitude"] is not None
            and district_for_coordinates(row["longitude"], row["latitude"]) == district
        ]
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
    verification_labels = {
        "resolved": "Sorun giderildi",
        "ongoing": "Sorun devam ediyor",
    }
    # Türkçe Excel sütunları noktalı virgülle ayırır, ondalıkta virgül bekler.
    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter=";")
    writer.writerow([
        "İş emri no", "Kaynak", "Başlık", "İş türü", "Sorumlu birim", "Çalışan", "Sorumlu kişi", "Öncelik",
        "Durum", "Hedef tarih", "İlçe", "Adres", "Enlem", "Boylam", "Kayıt",
        "Açıklama", "Yapılacak iş", "Saha notu", "Oluşturan", "Oluşturma", "Güncelleme",
        "Çözüm doğrulaması",
    ])
    for row in rows:
        record_ref = (
            Path(row["image"]).name
            if row["source_type"] == "finding"
            else (row.get("report_id") or "")
        )
        description = row.get("report_description") or row.get("class_name") or ""
        verification = row.get("verification") or {}
        verification_text = ""
        if verification.get("verdict"):
            decided_at = verification.get("decided_at") or verification.get("created_at")
            decided_date = (
                time.strftime("%Y-%m-%d", time.localtime(decided_at))
                if decided_at
                else ""
            )
            verification_text = " ".join(
                part for part in (
                    verification_labels.get(verification["verdict"], verification["verdict"]),
                    f"({decided_date})" if decided_date else "",
                ) if part
            )
        writer.writerow([spreadsheet_cell(value) for value in (
            row["id"][:8].upper(),
            source_labels.get(row["source_type"], row["source_type"]),
            row["title"],
            row.get("job_type_label"),
            row["department"],
            row.get("assigned_user_name"),
            row.get("assignee"),
            priority_labels.get(row.get("priority", "normal"), "Normal"),
            status_labels.get(row["status"], row["status"]),
            row.get("due_date"),
            row.get("district"),
            row.get("address"),
            decimal_comma(row["latitude"]),
            decimal_comma(row["longitude"]),
            record_ref,
            description,
            row.get("instructions"),
            row["resolution_note"],
            row.get("created_by_name"),
            time.strftime("%Y-%m-%d %H:%M", time.localtime(row["created_at"])),
            time.strftime("%Y-%m-%d %H:%M", time.localtime(row["updated_at"])),
            verification_text,
        )])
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
            """
            SELECT department, status, resolution_note, priority, due_date, completed_at,
                assignee, address, instructions, job_type, assigned_user_id
            FROM work_orders WHERE id = ?
            """,
            (work_order_id,),
        ).fetchone()
        if order is None:
            raise HTTPException(status_code=404, detail="İş emri bulunamadı")
        department = updates.get("department", order["department"])
        status = updates.get("status", order["status"])
        resolution_note = updates.get("resolution_note", order["resolution_note"])
        priority = updates.get("priority", order["priority"])
        due_date = updates.get("due_date", order["due_date"])
        if due_date != order["due_date"]:
            check_due_date(due_date)
        assignee = updates.get("assignee", order["assignee"]).strip()
        address = updates.get("address", order["address"]).strip()
        instructions = updates.get("instructions", order["instructions"]).strip()
        job_type = updates.get("job_type", order["job_type"])
        old_assigned = order["assigned_user_id"] or 0
        assigned_id = updates.get("assigned_user_id", old_assigned) or None
        assigned_name = old_assigned_name = ""
        if old_assigned:
            row = connection.execute(
                "SELECT username FROM users WHERE id = ?", (old_assigned,)
            ).fetchone()
            old_assigned_name = row["username"] if row else ""
        if (assigned_id or 0) != old_assigned:
            assigned_id, assigned_name = assigned_user(connection, assigned_id)
        else:
            assigned_name = old_assigned_name
        priority_labels = {"normal": "Normal", "urgent": "Acil"}
        detail = "; ".join(
            f"{label}: {old or 'boş'} → {new or 'boş'}"
            for label, old, new in (
                ("Birim", order["department"], department),
                ("Çalışan", old_assigned_name, assigned_name),
                ("Ekip", order["assignee"], assignee),
                (
                    "İş türü",
                    WORK_ORDER_JOB_TYPES.get(order["job_type"], ""),
                    WORK_ORDER_JOB_TYPES.get(job_type, ""),
                ),
                ("Öncelik", priority_labels[order["priority"]], priority_labels[priority]),
                ("Hedef tarih", order["due_date"], due_date),
                ("Adres", order["address"], address),
                ("Ekibe not", order["instructions"], instructions),
            )
            if (old or "") != (new or "")
        )
        completed_at = order["completed_at"]
        if status == "completed" and completed_at is None:
            completed_at = now
        elif status != "completed":
            completed_at = None
        if status == "completed" and not resolution_note.strip():
            raise HTTPException(
                status_code=400,
                detail="İş emri tamamlandı olarak işaretlenirken çözüm / saha notu girilmelidir",
            )
        connection.execute(
            """
            UPDATE work_orders
            SET department = ?, status = ?, resolution_note = ?, priority = ?,
                due_date = ?, completed_at = ?, assignee = ?, address = ?,
                instructions = ?, job_type = ?, assigned_user_id = ?,
                updated_by = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                department,
                status,
                resolution_note.strip(),
                priority,
                due_date,
                completed_at,
                assignee,
                address,
                instructions,
                job_type,
                assigned_id,
                user["id"],
                now,
                work_order_id,
            ),
        )
        if (
            detail
            or status != order["status"]
            or resolution_note.strip() != order["resolution_note"]
        ):
            connection.execute(
                """
                INSERT INTO work_order_events (
                    work_order_id, changed_by, old_status, new_status,
                    old_department, new_department, note, created_at, detail
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    work_order_id,
                    user["id"],
                    order["status"],
                    status,
                    order["department"],
                    department,
                    resolution_note.strip() if resolution_note.strip() != order["resolution_note"] else "",
                    now,
                    detail,
                ),
            )
    return {
        "id": work_order_id,
        "department": department,
        "status": status,
        "resolution_note": resolution_note.strip(),
        "priority": priority,
        "due_date": due_date,
        "assignee": assignee,
        "address": address,
        "instructions": instructions,
        "job_type": job_type,
        "assigned_user_id": assigned_id,
        "completed_at": completed_at,
        "updated_at": now,
    }


@app.post("/api/work-orders/{work_order_id}/verification")
def start_work_order_verification(
    work_order_id: str,
    user: dict = Depends(require_roles("admin", "reviewer")),
):
    order = work_order_by_id(work_order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="İş emri bulunamadı")
    if order["status"] != "completed":
        raise HTTPException(
            status_code=409,
            detail="Çözüm doğrulaması yalnızca tamamlanmış iş emrinde yapılabilir",
        )
    if order["latitude"] is None or order["longitude"] is None:
        raise HTTPException(
            status_code=409,
            detail="İş emrinin konumu bilinmediği için yeni fotoğrafla doğrulama yapılamaz",
        )
    token = mapillary_access_token()
    if not token:
        raise HTTPException(
            status_code=503,
            detail="Mapillary erişim anahtarı tanımlı değil. .env dosyasına MAPILLARY_ACCESS_TOKEN ekleyin.",
        )
    candidate, captured_after_work = select_verification_candidate(order, token)
    if candidate is None:
        raise HTTPException(
            status_code=404,
            detail="Bu noktada iş emri karesinden başka Mapillary sokak fotoğrafı bulunamadı; yeni fotoğrafla doğrulama yapılamıyor.",
        )
    image_relative = resolve_verification_image(order, candidate)
    now = int(time.time())
    verification_id = uuid.uuid4().hex
    init_auth_db()
    with sqlite3.connect(AUTH_DB_PATH) as connection:
        connection.execute(
            """
            INSERT INTO work_order_verifications (
                id, work_order_id, image, mapillary_id, captured_at, distance_m,
                captured_after_work, verdict, note, created_by, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, '', '', ?, ?)
            """,
            (
                verification_id,
                work_order_id,
                image_relative,
                candidate["id"],
                candidate.get("captured_at"),
                round(candidate["distance_m"], 1),
                int(captured_after_work),
                user["id"],
                now,
            ),
        )
    updated = work_order_by_id(work_order_id)
    if not updated or not updated["verification"]:
        raise HTTPException(status_code=500, detail="Doğrulama kaydedilemedi")
    return updated["verification"]


@app.post("/api/work-orders/{work_order_id}/verification/photo", status_code=201)
def upload_work_order_photo(
    work_order_id: str,
    payload: WorkOrderPhotoRequest,
    user: dict = Depends(require_roles("admin", "reviewer")),
):
    """Store the field team's own "after" photo as the verification photo."""
    order = work_order_by_id(work_order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="İş emri bulunamadı")
    if order["status"] != "completed":
        raise HTTPException(
            status_code=409,
            detail="“Sonra” fotoğrafı yalnızca tamamlanmış iş emrine eklenebilir",
        )
    photo_bytes = decode_citizen_photo(payload.photo_data)
    captured_at = photo_capture_time(payload.photo_data)
    # Ekip fotoğrafı işi kapatmadan hemen önce çeker; bu yüzden sınır iş emrinin açılış anıdır.
    captured_after_work = captured_at is None or captured_at >= order["created_at"] * 1000
    verification_id = uuid.uuid4().hex
    WORK_ORDER_PHOTO_DIR.mkdir(parents=True, exist_ok=True)
    photo_path = WORK_ORDER_PHOTO_DIR / f"{verification_id}.jpg"
    photo_path.write_bytes(photo_bytes)
    try:
        with sqlite3.connect(AUTH_DB_PATH) as connection:
            connection.execute(
                """
                INSERT INTO work_order_verifications (
                    id, work_order_id, source, captured_at, captured_after_work,
                    verdict, note, created_by, created_at
                ) VALUES (?, ?, 'upload', ?, ?, '', '', ?, ?)
                """,
                (
                    verification_id,
                    work_order_id,
                    captured_at,
                    int(captured_after_work),
                    user["id"],
                    int(time.time()),
                ),
            )
    except sqlite3.Error:
        photo_path.unlink(missing_ok=True)
        raise
    return work_order_by_id(work_order_id)["verification"]


@app.get("/api/work-order-photos/{verification_id}")
def get_work_order_photo(verification_id: str, user: dict = Depends(require_user)):
    if not re.fullmatch(r"[0-9a-f]{32}", verification_id):
        raise HTTPException(status_code=404, detail="Fotoğraf bulunamadı")
    photo_path = WORK_ORDER_PHOTO_DIR / f"{verification_id}.jpg"
    if not photo_path.is_file():
        raise HTTPException(status_code=404, detail="Fotoğraf bulunamadı")
    return FileResponse(photo_path, media_type="image/jpeg")


@app.patch("/api/work-orders/{work_order_id}/verification")
def decide_work_order_verification(
    work_order_id: str,
    payload: WorkOrderVerificationRequest,
    user: dict = Depends(require_roles("admin", "reviewer")),
):
    now = int(time.time())
    init_auth_db()
    with sqlite3.connect(AUTH_DB_PATH) as connection:
        connection.row_factory = sqlite3.Row
        order = connection.execute(
            "SELECT status, department FROM work_orders WHERE id = ?",
            (work_order_id,),
        ).fetchone()
        if order is None:
            raise HTTPException(status_code=404, detail="İş emri bulunamadı")
        if order["status"] != "completed":
            raise HTTPException(
                status_code=409,
                detail="Çözüm doğrulaması yalnızca tamamlanmış iş emrinde kaydedilebilir",
            )
        verification = connection.execute(
            """
            SELECT id, verdict, captured_after_work FROM work_order_verifications
            WHERE work_order_id = ?
            ORDER BY created_at DESC, rowid DESC
            LIMIT 1
            """,
            (work_order_id,),
        ).fetchone()
        if verification is None:
            raise HTTPException(
                status_code=409,
                detail="Önce işin bittiğini gösteren bir fotoğraf ekleyin",
            )
        if verification["verdict"]:
            raise HTTPException(
                status_code=409,
                detail="Bu doğrulama zaten değerlendirildi; yeniden doğrulamak için yeni fotoğraf çekin",
            )
        if payload.verdict == "resolved" and not verification["captured_after_work"]:
            raise HTTPException(
                status_code=409,
                detail=(
                    "Bu doğrulama fotoğrafı yapılan işten önce çekildi; "
                    "çalışma sonrasını göstermediği için “Sorun giderildi” kaydedilemez. "
                    "Yalnızca “Sorun devam ediyor” seçilebilir."
                ),
            )
        note = payload.note.strip()
        connection.execute(
            """
            UPDATE work_order_verifications
            SET verdict = ?, note = ?, decided_by = ?, decided_at = ?
            WHERE id = ?
            """,
            (payload.verdict, note, user["id"], now, verification["id"]),
        )
        new_status = "in_progress" if payload.verdict == "ongoing" else "completed"
        if new_status == "in_progress":
            connection.execute(
                """
                UPDATE work_orders
                SET status = 'in_progress', completed_at = NULL, updated_by = ?, updated_at = ?
                WHERE id = ?
                """,
                (user["id"], now, work_order_id),
            )
        result_text = "sorun devam ediyor" if payload.verdict == "ongoing" else "sorun giderildi"
        event_note = f"Çözüm doğrulaması: {result_text}" + (f" — {note}" if note else "")
        connection.execute(
            """
            INSERT INTO work_order_events (
                work_order_id, changed_by, old_status, new_status,
                old_department, new_department, note, created_at
            ) VALUES (?, ?, 'completed', ?, ?, ?, ?, ?)
            """,
            (
                work_order_id,
                user["id"],
                new_status,
                order["department"],
                order["department"],
                event_note,
                now,
            ),
        )
    return {
        "id": work_order_id,
        "work_order_id": work_order_id,
        "verification_id": verification["id"],
        "verdict": payload.verdict,
        "note": note,
        "status": new_status,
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


@app.get("/api/overview")
def overview(user: dict = Depends(require_user)):
    mapped_images = {point["image"] for point in load_geo_points()}
    records = [record for record in load_records() if record["image"] in mapped_images]
    summary = build_review_summary(records, load_statuses(), 0.10)
    orders = work_order_rows()
    reports = citizen_report_rows()
    today = time.strftime("%Y-%m-%d")
    open_orders = [order for order in orders if order["status"] != "completed"]
    finding_orders = [order for order in orders if order["source_type"] == "finding"]
    analyzed = sum(1 for record in records if record.get("analysis_status") != "not_analyzed")
    problem_findings = {
        key: sum(
            counts[key]
            for class_name, counts in summary["by_class"].items()
            if class_name != "curb_ramp"
        )
        for key in ("pending", "approved", "false_positive")
    }
    return {
        "mapillary_available": bool(mapillary_access_token()),
        "frames": {
            "total": len(records),
            "analyzed": analyzed,
            "unanalyzed": len(records) - analyzed,
        },
        "findings": {
            "pending": problem_findings["pending"],
            "approved_waiting": max(problem_findings["approved"] - len(finding_orders), 0),
            "ordered": len(finding_orders),
            "eliminated": problem_findings["false_positive"],
        },
        "work_orders": {
            "open": len(open_orders),
            "overdue": sum(
                1 for order in open_orders
                if order.get("due_date") and order["due_date"] < today
            ),
            "completed": sum(1 for order in orders if order["status"] == "completed"),
        },
        "citizen_reports": {
            "new": sum(1 for report in reports if report["status"] == "new"),
            "under_review": sum(1 for report in reports if report["status"] == "under_review"),
            "total": len(reports),
        },
    }


@app.get("/api/districts")
def districts(user: dict = Depends(require_user)):
    boundaries = load_duzce_district_boundaries()
    points_by_district = defaultdict(list)
    for point in load_geo_points():
        if point.get("district"):
            points_by_district[point["district"]].append(point)
    names = [name for name in DUZCE_DISTRICT_ORDER if name in boundaries]
    names.extend(name for name in boundaries if name not in names)
    output = []
    for name in names:
        geometry = boundaries[name]
        west, south, east, north = geometry_bounds(geometry)
        items = points_by_district.get(name, [])
        category_counts = Counter(
            point["sampling_category"]
            for point in items
            if point.get("sampling_category")
        )
        output.append({
            "district": name,
            "city": "Düzce",
            "bounds": [west, south, east, north],
            "geometry": geometry,
            "image_count": len(items),
            "category_counts": dict(category_counts),
        })
    return output


_place_search_cache = {}
_place_search_lock = threading.Lock()
_nominatim_throttle = {"last": 0.0}
_place_query_lock = threading.Lock()


def mapillary_access_token():
    return (os.getenv("MAPILLARY_ACCESS_TOKEN") or os.getenv("MAPILLARY_API_TOKEN") or "").strip()


def wait_for_nominatim_slot():
    with _place_search_lock:
        elapsed = time.monotonic() - _nominatim_throttle["last"]
        if elapsed < NOMINATIM_MIN_INTERVAL_SECONDS:
            time.sleep(NOMINATIM_MIN_INTERVAL_SECONDS - elapsed)
        _nominatim_throttle["last"] = time.monotonic()


def mapillary_images_near(latitude, longitude, radius_meters, token):
    latitude_delta = radius_meters / 111_320.0
    longitude_delta = radius_meters / (111_320.0 * max(0.2, math.cos(math.radians(latitude))))
    bbox = (
        f"{longitude - longitude_delta:.6f},{latitude - latitude_delta:.6f},"
        f"{longitude + longitude_delta:.6f},{latitude + latitude_delta:.6f}"
    )
    try:
        response = requests.get(
            MAPILLARY_IMAGES_URL,
            params={
                "bbox": bbox,
                "fields": "id,geometry,thumb_1024_url,compass_angle,captured_at,on_foot",
                "limit": MAPILLARY_RESULT_LIMIT,
            },
            headers={
                "Authorization": f"OAuth {token}",
                "User-Agent": HTTP_USER_AGENT,
            },
            timeout=25,
        )
    except requests.RequestException:
        raise HTTPException(
            status_code=502,
            detail="Mapillary servisine ulaşılamadı. Lütfen biraz sonra tekrar deneyin.",
        ) from None
    if response.status_code in {401, 403}:
        raise HTTPException(
            status_code=503,
            detail="Mapillary erişim anahtarı reddedildi. .env içindeki MAPILLARY_ACCESS_TOKEN değerini kontrol edin.",
        )
    if response.status_code != 200:
        raise HTTPException(
            status_code=502,
            detail="Mapillary servisi şu anda yanıt vermiyor. Lütfen biraz sonra tekrar deneyin.",
        )
    try:
        payload = response.json()
    except ValueError:
        raise HTTPException(status_code=502, detail="Mapillary servisi geçersiz yanıt döndürdü.") from None

    items = payload.get("data", []) if isinstance(payload, dict) else []
    candidates = []
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict):
            continue
        mapillary_id = str(item.get("id") or "")
        if not mapillary_id.isdigit():
            continue
        geometry = item.get("geometry")
        coordinates = geometry.get("coordinates") if isinstance(geometry, dict) else None
        if not isinstance(coordinates, (list, tuple)) or len(coordinates) < 2:
            continue
        try:
            photo_longitude, photo_latitude = float(coordinates[0]), float(coordinates[1])
        except (TypeError, ValueError):
            continue
        if not (-180 <= photo_longitude <= 180 and -90 <= photo_latitude <= 90):
            continue
        distance_m = haversine_meters(latitude, longitude, photo_latitude, photo_longitude)
        if distance_m > radius_meters:
            continue
        candidates.append({
            "id": mapillary_id,
            "latitude": photo_latitude,
            "longitude": photo_longitude,
            "distance_m": distance_m,
            "thumb_url": item.get("thumb_1024_url"),
            "compass": item.get("compass_angle"),
            "captured_at": item.get("captured_at"),
            "on_foot": item.get("on_foot"),
        })
    candidates.sort(
        key=lambda candidate: (
            -capture_day_rank(candidate["captured_at"]),
            round(candidate["distance_m"], 1),
            candidate["on_foot"] is not True,
        )
    )
    return candidates


def place_photo_payload(image, candidate, district, added, matched_id=None):
    return {
        "status": "added" if added else "already_available",
        "added": added,
        "already_available": not added,
        "image": image,
        "mapillary_id": matched_id or candidate["id"],
        "district": district,
        "latitude": candidate["latitude"],
        "longitude": candidate["longitude"],
        "distance_m": round(candidate["distance_m"], 1),
        "fallback": candidate["distance_m"] > PLACE_PHOTO_NEARBY_DISTANCE_METERS,
        "captured_at": candidate["captured_at"],
        "compass": candidate["compass"],
        "on_foot": candidate["on_foot"],
        "target_capture_year": TARGET_CAPTURE_YEAR,
        "capture_year_ok": is_target_year_capture(candidate["captured_at"]),
        "source": PLACE_SOURCE_LABEL,
    }


def save_place_photo(mapillary_id, photo_bytes):
    PLACE_QUERY_IMAGE_DIR.mkdir(parents=True, exist_ok=True)
    image_path = PLACE_QUERY_IMAGE_DIR / f"place-{mapillary_id}.jpg"
    temp_path = image_path.with_suffix(f".{uuid.uuid4().hex}.tmp")
    try:
        temp_path.write_bytes(photo_bytes)
        os.replace(temp_path, image_path)
    finally:
        temp_path.unlink(missing_ok=True)
    return image_path


def write_place_query_metadata(records):
    PLACE_QUERY_METADATA_PATH.parent.mkdir(parents=True, exist_ok=True)
    temp_path = PLACE_QUERY_METADATA_PATH.with_suffix(f".{uuid.uuid4().hex}.tmp")
    try:
        temp_path.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temp_path, PLACE_QUERY_METADATA_PATH)
    finally:
        temp_path.unlink(missing_ok=True)


@app.get("/api/places/search")
def search_places(
    q: str = Query("", max_length=120),
    user: dict = Depends(require_user),
):
    query = " ".join(q.split())
    if len(query) < 2:
        raise HTTPException(status_code=422, detail="Aramak için en az 2 karakter yazın")
    cache_key = query.casefold()
    with _place_search_lock:
        cached = _place_search_cache.get(cache_key)
        if cached and time.monotonic() - cached["at"] < PLACE_SEARCH_CACHE_SECONDS:
            return cached["payload"]

    search_query = query
    folded = query.casefold()
    if "düzce" not in folded and "duzce" not in folded:
        search_query = f"{query}, Düzce"
    wait_for_nominatim_slot()
    try:
        response = requests.get(
            NOMINATIM_SEARCH_URL,
            params={
                "q": search_query,
                "format": "jsonv2",
                "limit": 8,
                "countrycodes": "tr",
                "accept-language": "tr",
                "addressdetails": 1,
            },
            headers={"User-Agent": HTTP_USER_AGENT},
            timeout=15,
        )
    except requests.RequestException:
        raise HTTPException(
            status_code=502,
            detail="Konum arama servisine ulaşılamadı. Lütfen biraz sonra tekrar deneyin.",
        ) from None
    if response.status_code != 200:
        raise HTTPException(
            status_code=502,
            detail="Konum arama servisi şu anda yanıt vermiyor. Lütfen biraz sonra tekrar deneyin.",
        )
    try:
        raw_results = response.json()
    except ValueError:
        raise HTTPException(status_code=502, detail="Konum arama servisi geçersiz yanıt döndürdü.") from None
    if not isinstance(raw_results, list):
        raise HTTPException(status_code=502, detail="Konum arama servisi geçersiz yanıt döndürdü.")

    has_boundaries = bool(load_duzce_district_boundaries())
    results = []
    for item in raw_results:
        if not isinstance(item, dict):
            continue
        try:
            latitude = float(item.get("lat"))
            longitude = float(item.get("lon"))
        except (TypeError, ValueError):
            continue
        district = district_for_coordinates(longitude, latitude)
        if has_boundaries:
            if not district:
                continue
        elif not coordinates_in_duzce(longitude, latitude):
            continue
        display_name = str(item.get("display_name") or "").strip()
        name = str(item.get("name") or display_name.split(",")[0]).strip()
        results.append({
            "name": name or display_name,
            "display_name": display_name,
            "latitude": latitude,
            "longitude": longitude,
            "district": district,
            "type": item.get("type") or "",
        })
        if len(results) >= PLACE_SEARCH_RESULT_LIMIT:
            break

    payload = {"query": query, "results": results}
    with _place_search_lock:
        if len(_place_search_cache) >= PLACE_SEARCH_CACHE_LIMIT:
            _place_search_cache.clear()
        _place_search_cache[cache_key] = {"at": time.monotonic(), "payload": payload}
    return payload


@app.get("/api/places/reverse")
def reverse_place(
    latitude: float = Query(..., ge=-90, le=90),
    longitude: float = Query(..., ge=-180, le=180),
    user: dict = Depends(require_roles("admin", "reviewer")),
):
    """Suggest a street address for a point; runs only when staff ask for it."""
    if not coordinates_in_duzce(longitude, latitude):
        raise HTTPException(status_code=422, detail="Konum Düzce il sınırları dışında")
    unavailable = HTTPException(
        status_code=502,
        detail="Adres servisine ulaşılamadı. Adresi elle yazabilirsiniz.",
    )
    wait_for_nominatim_slot()
    try:
        response = requests.get(
            NOMINATIM_REVERSE_URL,
            params={
                "lat": latitude,
                "lon": longitude,
                "format": "jsonv2",
                "zoom": 18,
                "addressdetails": 1,
                "accept-language": "tr",
            },
            headers={"User-Agent": HTTP_USER_AGENT},
            timeout=15,
        )
        response.raise_for_status()
        address = response.json().get("address") or {}
    except (requests.RequestException, ValueError, AttributeError):
        raise unavailable from None
    neighbourhood = address.get("neighbourhood") or address.get("suburb") or address.get("quarter") or address.get("village")
    road = address.get("road") or address.get("pedestrian") or address.get("footway")
    number = f"No: {address['house_number']}" if address.get("house_number") else ""
    district = district_for_coordinates(longitude, latitude)
    parts = [neighbourhood, " ".join(part for part in (road, number) if part), district]
    text = ", ".join(part for part in parts if part)
    if not (neighbourhood or road):
        raise HTTPException(status_code=404, detail="Bu nokta için adres bulunamadı. Adresi elle yazabilirsiniz.")
    return {"address": text, "district": district}


@app.post("/api/places/photo")
def capture_place_photo(
    latitude: float = Query(..., ge=-90, le=90),
    longitude: float = Query(..., ge=-180, le=180),
    user: dict = Depends(require_roles("admin", "reviewer")),
):
    if not coordinates_in_duzce(longitude, latitude):
        raise HTTPException(status_code=422, detail="Seçilen konum Düzce sınırları dışında")
    district = district_for_coordinates(longitude, latitude)
    existing_query = existing_place_query_frame(latitude, longitude, PLACE_QUERY_DUPLICATE_DISTANCE_METERS)
    if existing_query:
        return place_photo_payload(
            existing_query["image"],
            existing_query,
            existing_query["district"] or district,
            added=False,
        )
    token = mapillary_access_token()
    if not token:
        raise HTTPException(
            status_code=503,
            detail="Mapillary erişim anahtarı tanımlı değil. .env dosyasına MAPILLARY_ACCESS_TOKEN ekleyin.",
        )

    candidate = None
    stale_candidate = None
    for radius in PLACE_PHOTO_SEARCH_RADII_METERS:
        candidates = mapillary_images_near(latitude, longitude, radius, token)
        usable = [
            item for item in candidates
            if isinstance(item.get("thumb_url"), str) and item["thumb_url"].startswith("https://")
        ]
        if not usable:
            continue
        recent = [item for item in usable if is_recent_capture(item.get("captured_at"))]
        if recent:
            candidate = recent[0]
            break
        if stale_candidate is None:
            stale_candidate = usable[0]
    if candidate is None:
        candidate = stale_candidate
    if candidate is None:
        raise HTTPException(status_code=404, detail="Bu konum yakınında Mapillary sokak fotoğrafı bulunamadı.")

    candidate_district = (
        district_for_coordinates(candidate["longitude"], candidate["latitude"])
        or district
        or "Düzce"
    )
    mapillary_id = candidate["id"]

    def existing_frame_for_candidate():
        return find_existing_dataset_frame(
            mapillary_id,
            candidate["latitude"],
            candidate["longitude"],
            PLACE_PHOTO_DUPLICATE_DISTANCE_METERS,
        )

    existing = existing_frame_for_candidate()
    if existing:
        return place_photo_payload(
            existing["image"], candidate, candidate_district, added=False, matched_id=existing["id"]
        )

    with _place_query_lock:
        existing = existing_frame_for_candidate()
        if existing:
            return place_photo_payload(
                existing["image"], candidate, candidate_district, added=False, matched_id=existing["id"]
            )
        existing_query = existing_place_query_frame(latitude, longitude, PLACE_QUERY_DUPLICATE_DISTANCE_METERS)
        if existing_query:
            return place_photo_payload(
                existing_query["image"],
                existing_query,
                existing_query["district"] or district,
                added=False,
            )

        try:
            download = requests.get(
                candidate["thumb_url"],
                headers={"User-Agent": HTTP_USER_AGENT},
                timeout=30,
            )
        except requests.RequestException:
            raise HTTPException(
                status_code=502,
                detail="Fotoğraf Mapillary sunucusundan indirilemedi. Lütfen tekrar deneyin.",
            ) from None
        if download.status_code != 200:
            raise HTTPException(
                status_code=502,
                detail="Fotoğraf Mapillary sunucusundan indirilemedi. Lütfen tekrar deneyin.",
            )
        try:
            with Image.open(io.BytesIO(download.content)) as source:
                photo = ImageOps.exif_transpose(source).convert("RGB")
                photo.thumbnail((1600, 1600), Image.Resampling.LANCZOS)
                buffer = io.BytesIO()
                photo.save(buffer, "JPEG", quality=85, optimize=True)
        except (OSError, ValueError):
            raise HTTPException(status_code=502, detail="Mapillary fotoğrafı okunamadı.") from None

        image_relative = f"data/place_queries/images/place-{mapillary_id}.jpg"
        image_path = save_place_photo(mapillary_id, buffer.getvalue())
        record = {
            "id": mapillary_id,
            "city": "Düzce",
            "district": candidate_district,
            "filepath": image_relative,
            "geometry": {
                "type": "Point",
                "coordinates": [candidate["longitude"], candidate["latitude"]],
            },
            "compass": candidate["compass"],
            "captured_at": candidate["captured_at"],
            "on_foot": candidate["on_foot"],
            "source": PLACE_SOURCE_LABEL,
            "query_latitude": latitude,
            "query_longitude": longitude,
            "added_at": int(time.time()),
        }
        metadata = place_query_metadata()
        metadata.append(record)
        try:
            write_place_query_metadata(metadata)
        except OSError:
            image_path.unlink(missing_ok=True)
            raise HTTPException(status_code=500, detail="Konum fotoğrafı kaydedilemedi.") from None
    return place_photo_payload(image_relative, candidate, candidate_district, added=True)


def work_order_by_id(work_order_id):
    return next((row for row in work_order_rows() if row["id"] == work_order_id), None)


def work_order_verification_frame_ids(work_order_id):
    init_auth_db()
    with sqlite3.connect(AUTH_DB_PATH) as connection:
        rows = connection.execute(
            "SELECT mapillary_id FROM work_order_verifications WHERE work_order_id = ?",
            (work_order_id,),
        ).fetchall()
    return {row[0] for row in rows if row[0]}


def dataset_frame_by_id(frame_id):
    return next((frame for frame in dataset_frames() if frame["id"] == frame_id), None)


def select_verification_candidate(order, token):
    latitude, longitude = order["latitude"], order["longitude"]
    is_finding = order["source_type"] == "finding"
    original_id = ""
    original_captured_at = None
    if is_finding:
        original_frame = next(
            (frame for frame in dataset_frames() if frame["image"] == order["image"]),
            None,
        )
        original_id = original_frame["id"] if original_frame else ""
        original_captured_at = dataset_capture_times().get(
            (order["image"] or "").replace("\\", "/")
        )
    completed_at_ms = order["completed_at"] * 1000 if order.get("completed_at") else None
    preferred_exclusions = {original_id} | work_order_verification_frame_ids(order["id"])
    fallback_exclusions = {original_id}

    def collect(excluded_ids, allow_close_before=False):
        nonlocal original_captured_at
        stale_choice = None
        for radius in PLACE_PHOTO_SEARCH_RADII_METERS:
            candidates = mapillary_images_near(latitude, longitude, radius, token)
            if original_captured_at is None and original_id:
                original_candidate = next(
                    (item for item in candidates if item["id"] == original_id),
                    None,
                )
                if original_candidate and original_candidate.get("captured_at"):
                    original_captured_at = original_candidate["captured_at"]
            eligible = []
            for candidate in candidates:
                if candidate["id"] in excluded_ids:
                    continue
                thumb = candidate.get("thumb_url")
                if not (isinstance(thumb, str) and thumb.startswith("https://")):
                    continue
                after_work = bool(
                    completed_at_ms
                    and candidate.get("captured_at")
                    and candidate["captured_at"] >= completed_at_ms
                )
                if is_finding and not after_work and not allow_close_before:
                    if candidate["distance_m"] < VERIFICATION_MIN_ORIGINAL_DISTANCE_METERS:
                        captured_at = candidate.get("captured_at")
                        if original_captured_at and captured_at:
                            same_run = captured_at <= original_captured_at + VERIFICATION_SAME_CAPTURE_WINDOW_MS
                        else:
                            same_run = not original_captured_at
                        if same_run:
                            continue
                eligible.append(candidate)
            if not eligible:
                continue
            recent = [item for item in eligible if is_recent_capture(item.get("captured_at"))]
            if recent:
                recent.sort(
                    key=lambda item: verification_candidate_key(item, completed_at_ms)
                )
                return recent[0]
            if stale_choice is None:
                eligible.sort(
                    key=lambda item: verification_candidate_key(item, completed_at_ms)
                )
                stale_choice = eligible[0]
        return stale_choice

    candidate = collect(preferred_exclusions)
    if candidate is None and preferred_exclusions != fallback_exclusions:
        candidate = collect(fallback_exclusions, allow_close_before=True)
    if candidate is None:
        return None, False
    captured_after_work = bool(
        completed_at_ms
        and candidate.get("captured_at")
        and candidate["captured_at"] >= completed_at_ms
    )
    return candidate, captured_after_work


def verification_candidate_key(candidate, completed_at_ms):
    after_work = bool(
        completed_at_ms
        and candidate.get("captured_at")
        and candidate["captured_at"] >= completed_at_ms
    )
    return (
        not after_work,
        -capture_day_rank(candidate.get("captured_at")),
        candidate["distance_m"],
        candidate.get("on_foot") is not True,
    )


def resolve_verification_image(order, candidate):
    existing_frame = dataset_frame_by_id(candidate["id"])
    if existing_frame:
        return existing_frame["image"]
    with _place_query_lock:
        existing_frame = dataset_frame_by_id(candidate["id"])
        if existing_frame:
            return existing_frame["image"]
        try:
            download = requests.get(
                candidate["thumb_url"],
                headers={"User-Agent": HTTP_USER_AGENT},
                timeout=30,
            )
        except requests.RequestException:
            raise HTTPException(
                status_code=502,
                detail="Fotoğraf Mapillary sunucusundan indirilemedi. Lütfen tekrar deneyin.",
            ) from None
        if download.status_code != 200:
            raise HTTPException(
                status_code=502,
                detail="Fotoğraf Mapillary sunucusundan indirilemedi. Lütfen tekrar deneyin.",
            )
        try:
            with Image.open(io.BytesIO(download.content)) as source:
                photo = ImageOps.exif_transpose(source).convert("RGB")
                photo.thumbnail((1600, 1600), Image.Resampling.LANCZOS)
                buffer = io.BytesIO()
                photo.save(buffer, "JPEG", quality=85, optimize=True)
        except (OSError, ValueError):
            raise HTTPException(status_code=502, detail="Mapillary fotoğrafı okunamadı.") from None
        mapillary_id = candidate["id"]
        image_relative = f"data/place_queries/images/place-{mapillary_id}.jpg"
        image_path = save_place_photo(mapillary_id, buffer.getvalue())
        district = (
            district_for_coordinates(candidate["longitude"], candidate["latitude"])
            or district_for_coordinates(order["longitude"], order["latitude"])
            or "Düzce"
        )
        record = {
            "id": mapillary_id,
            "city": "Düzce",
            "district": district,
            "filepath": image_relative,
            "geometry": {
                "type": "Point",
                "coordinates": [candidate["longitude"], candidate["latitude"]],
            },
            "compass": candidate["compass"],
            "captured_at": candidate["captured_at"],
            "on_foot": candidate["on_foot"],
            "source": VERIFICATION_SOURCE_LABEL,
            "query_latitude": order["latitude"],
            "query_longitude": order["longitude"],
            "work_order_id": order["id"],
            "added_at": int(time.time()),
        }
        metadata = place_query_metadata()
        metadata.append(record)
        try:
            write_place_query_metadata(metadata)
        except OSError:
            image_path.unlink(missing_ok=True)
            raise HTTPException(status_code=500, detail="Doğrulama fotoğrafı kaydedilemedi.") from None
    return image_relative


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
            "district": district_for_coordinates(report["longitude"], report["latitude"]),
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
    district: str | None = None,
    category: str | None = None,
    user: dict = Depends(require_user),
):
    records = records_in_selection(load_records(), bbox=bbox, district=district, category=category)
    return build_review_summary(records, load_statuses(), confidence)


@app.get("/api/images")
def images(
    class_name: str = "Tümü",
    confidence: float = Query(0.25, ge=0.0, le=1.0),
    review_status: str = "all",
    accessibility_impact: str = "all",
    bbox: str | None = None,
    district: str | None = None,
    category: str | None = None,
    user: dict = Depends(require_user),
):
    records = records_in_selection(load_records(), bbox=bbox, district=district, category=category)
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
    now = int(time.time())
    init_auth_db()
    with sqlite3.connect(AUTH_DB_PATH) as connection:
        if connection.execute(
            "SELECT 1 FROM work_orders WHERE detection_id = ?", (detection_id,)
        ).fetchone():
            raise HTTPException(
                status_code=409,
                detail="Bu bulgu için iş emri açılmış; kararı değiştirilemez",
            )
        connection.execute(
            """
            INSERT INTO review_events (
                detection_id, status, reason_code, note, user_id, username, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                detection_id,
                request.status,
                request.reason_code,
                request.field_note.strip(),
                user["id"],
                user["username"],
                now,
            ),
        )
    statuses[detection_id] = {
        "status": request.status,
        "field_note": request.field_note.strip(),
        "reason_code": request.reason_code if request.status == "false_positive" else "",
        "reviewed_by": user["username"],
        "reviewed_at": now,
    }
    save_statuses(statuses)
    return {"id": detection_id, **statuses[detection_id]}


def resolve_dataset_image(image):
    if ".." in Path(image).parts:
        raise HTTPException(status_code=400, detail="Geçersiz görsel yolu")
    image_path = (ROOT / image).resolve()
    allowed_roots = (
        IMAGE_DIR.resolve(),
        EXPANDED_IMAGE_DIR.resolve(),
        PLACE_QUERY_IMAGE_DIR.resolve(),
    )
    if not any(image_path.is_relative_to(directory) for directory in allowed_roots):
        raise HTTPException(status_code=400, detail="Yalnızca veri kümesindeki görseller kullanılabilir")
    if not image_path.is_file():
        raise HTTPException(status_code=404, detail="Görsel bulunamadı")
    return image_path


@app.get("/api/thumbnail")
def thumbnail(
    image: str,
    w: int = Query(480, ge=160, le=1280),
    user: dict = Depends(require_user),
    box: str = "",
):
    """Scaled preview; with box=x1,y1,x2,y2 only the surroundings of that finding."""
    image_path = resolve_dataset_image(image)
    corners = None
    if box:
        try:
            corners = tuple(round(float(value)) for value in box.split(","))
        except (ValueError, OverflowError):
            corners = ()
        if len(corners) != 4 or corners[0] >= corners[2] or corners[1] >= corners[3]:
            raise HTTPException(status_code=422, detail="Geçersiz kutu")
    width = max(160, min(1280, round(w / 80) * 80))
    stat = image_path.stat()
    cache_key = hashlib.sha1(
        f"{image_path}|{stat.st_mtime_ns}|{width}|{corners or ''}".encode("utf-8")
    ).hexdigest()
    cache_path = THUMBNAIL_DIR / f"{cache_key}.jpg"
    if not cache_path.is_file():
        THUMBNAIL_DIR.mkdir(parents=True, exist_ok=True)
        with Image.open(image_path) as source:
            preview = ImageOps.exif_transpose(source).convert("RGB")
            if corners:
                x1, y1, x2, y2 = corners
                crop_width = min(preview.width, max(320, (x2 - x1) * 2, (y2 - y1) * 3))
                crop_height = min(preview.height, crop_width * 3 // 4)
                left = min(max(0, (x1 + x2 - crop_width) // 2), preview.width - crop_width)
                top = min(max(0, (y1 + y2 - crop_height) // 2), preview.height - crop_height)
                preview = preview.crop((left, top, left + crop_width, top + crop_height))
            preview.thumbnail((width, width), Image.Resampling.LANCZOS)
            temp_path = cache_path.with_suffix(f".{uuid.uuid4().hex}.tmp")
            try:
                preview.save(temp_path, "JPEG", quality=80, optimize=True)
                os.replace(temp_path, cache_path)
            finally:
                temp_path.unlink(missing_ok=True)
    return FileResponse(
        cache_path,
        media_type="image/jpeg",
        headers={"Cache-Control": "private, max-age=86400"},
    )


_detector_cache = {"key": None, "model": None}


def load_detection_model():
    if not MODEL_PATH.is_file():
        raise HTTPException(status_code=503, detail="Model ağırlığı bulunamadı")
    key = (str(MODEL_PATH.resolve()), MODEL_PATH.stat().st_mtime_ns)
    if _detector_cache["key"] != key:
        os.environ.setdefault("TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD", "1")
        from ultralytics import YOLO

        _detector_cache["model"] = YOLO(str(MODEL_PATH))
        _detector_cache["key"] = key
    return _detector_cache["model"]


REGION_BATCH_SIZE = 8


def detections_from_result(image_path, result, run_id):
    detections = []
    if result is None or result.boxes is None:
        return detections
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


_sidewalk_cache = {"key": None, "model": None}


def load_sidewalk_check():
    """Second detection step; returns None when its weights are not installed."""
    if not SIDEWALK_MODEL_PATH.is_file():
        return None
    key = (str(SIDEWALK_MODEL_PATH.resolve()), SIDEWALK_MODEL_PATH.stat().st_mtime_ns)
    if _sidewalk_cache["key"] != key:
        from backend.sidewalk_check import SidewalkCheck

        _sidewalk_cache["model"] = SidewalkCheck(SIDEWALK_MODEL_PATH)
        _sidewalk_cache["key"] = key
    return _sidewalk_cache["model"]


def apply_sidewalk_check(image_path, detections, run_id):
    """Drop YOLO obstacle/surface boxes that are not on a sidewalk and add sidewalk problems YOLO missed."""
    checker = load_sidewalk_check()
    if checker is None:
        return detections
    checked = [item for item in detections if item["class_name"] in {"obstacle", "surface_problem"}]
    with Image.open(image_path) as image:
        added, confirmed = checker.check(image, [item["bbox"] for item in checked])
    confirmed_ids = {checked[index]["id"] for index in confirmed}
    kept = [item for item in detections if item not in checked or item["id"] in confirmed_ids]
    return kept + [
        {
            "id": f"{image_path.stem}-sidewalk-{run_id}-{index}",
            "accessibility_impact": ACCESSIBILITY_IMPACTS[item["class_id"]],
            "model_version": "sidewalk_check",
            "source": "model_inference",
            **item,
        }
        for index, item in enumerate(added)
    ]


def run_model_detections(detector, image_path, confidence, run_id):
    results = detector.predict(source=str(image_path), conf=confidence, verbose=False)
    result = results[0] if results else None
    return apply_sidewalk_check(image_path, detections_from_result(image_path, result, run_id), run_id)


def _image_size_key(image_path):
    try:
        with Image.open(image_path) as image:
            return image.size
    except OSError:
        return None


def run_model_detections_batch(detector, image_paths, confidence, run_ids, batch_size=REGION_BATCH_SIZE):
    """Predict frames grouped by image size; batching mixed aspect ratios pads and slows CPU inference."""
    groups = {}
    for index, image_path in enumerate(image_paths):
        groups.setdefault(_image_size_key(image_path), []).append(index)
    detections = [None] * len(image_paths)
    for indexes in groups.values():
        chunk_size = max(1, min(batch_size, len(indexes)))
        for start in range(0, len(indexes), chunk_size):
            chunk = indexes[start:start + chunk_size]
            results = list(
                detector.predict(
                    source=[str(image_paths[index]) for index in chunk],
                    conf=confidence,
                    verbose=False,
                    batch=chunk_size,
                )
            )
            for index, result in zip(chunk, results):
                detections[index] = apply_sidewalk_check(
                    image_paths[index],
                    detections_from_result(image_paths[index], result, run_ids[index]),
                    run_ids[index],
                )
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
    bbox: str | None = None,
    district: str | None = None,
    category: str | None = None,
    confidence: float = Query(0.10, ge=0.0, le=1.0),
    limit: int = Query(25, ge=1, le=100),
    user: dict = Depends(require_roles("admin", "reviewer")),
):
    if bbox is None and not district and not category:
        raise HTTPException(status_code=422, detail="Analiz için bir alan, ilçe veya konum türü seçin")
    candidates = [
        record
        for record in records_in_selection(
            load_records(), bbox=bbox, district=district, category=category
        )
        if record.get("analysis_status") == "not_analyzed"
    ]

    total = len(candidates)
    selected = candidates[:limit]
    analyzed = []
    detections_count = 0
    if selected:
        detector = load_detection_model()
        inference_results = load_inference_results()
        image_paths = [resolve_dataset_image(record["image"]) for record in selected]
        batch_detections = run_model_detections_batch(
            detector,
            image_paths,
            confidence,
            [uuid.uuid4().hex[:10] for _ in selected],
        )
        for record, detections in zip(selected, batch_detections):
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


(ROOT / "data").mkdir(exist_ok=True)
app.mount("/data", StaticFiles(directory=ROOT / "data"), name="data")
app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")
