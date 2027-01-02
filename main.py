import json
import sqlite3
import io
import uuid
import base64
import os
import re
import hashlib
import secrets
import hmac
import mimetypes
import smtplib
import subprocess
import tempfile
import threading
import time
import traceback
import unicodedata
from functools import lru_cache
from contextlib import closing, contextmanager
from decimal import Decimal, InvalidOperation
from email.message import EmailMessage
from werkzeug.utils import secure_filename
from werkzeug.exceptions import HTTPException, RequestEntityTooLarge
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlparse
from datetime import datetime, timedelta

import imageio_ffmpeg
import boto3
import jwt
import requests
from dotenv import load_dotenv
from flask import Flask, Response, jsonify, redirect, render_template, request, send_file, send_from_directory, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash
from boto3.exceptions import S3UploadFailedError
from boto3.s3.transfer import TransferConfig
from botocore.exceptions import BotoCoreError, ClientError
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

try:
    import psycopg2
except ImportError:
    psycopg2 = None

load_dotenv(Path(__file__).resolve().parent / ".env")

DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()
if DATABASE_URL.startswith("${{") or "${{" in DATABASE_URL:
    DATABASE_URL = ""
TELEGRAM_BOT_USERNAME = os.environ.get("TELEGRAM_BOT_USERNAME", "").strip().lstrip("@")
TELEGRAM_BOT_DEFAULT_USERNAME = "kinoonuz_bot"
TELEGRAM_BOT_DEFAULT_LINK = "https://t.me/kinoonuz_bot?start=_tgr_sZzcC200MWFi"
TELEGRAM_WEBHOOK_BASE_URL = (
    os.environ.get("TELEGRAM_WEBHOOK_BASE_URL", "").strip().rstrip("/")
    or "https://kinoonuz.uz"
)
R2_ACCOUNT_ID = os.environ.get("R2_ACCOUNT_ID", "").strip()
R2_ACCESS_KEY_ID = os.environ.get("R2_ACCESS_KEY_ID", "").strip()
R2_SECRET_ACCESS_KEY = os.environ.get("R2_SECRET_ACCESS_KEY", "").strip()
R2_BUCKET_NAME = os.environ.get("R2_BUCKET_NAME", "").strip()
R2_PUBLIC_URL = os.environ.get("R2_PUBLIC_URL", "").strip().rstrip("/")
R2_ACCOUNT_ID_FORMAT_VALID = bool(re.fullmatch(r"[0-9a-fA-F]{32}", R2_ACCOUNT_ID))
R2_CONFIGURED = all((
    R2_ACCOUNT_ID_FORMAT_VALID,
    R2_ACCESS_KEY_ID,
    R2_SECRET_ACCESS_KEY,
    R2_BUCKET_NAME,
    R2_PUBLIC_URL,
))
APP_ENV = os.environ.get("APP_ENV", "development").strip().lower()
IS_PRODUCTION = APP_ENV == "production"
FLASK_SECRET_KEY = os.environ.get("FLASK_SECRET_KEY", "")
ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "admin" if not IS_PRODUCTION else "")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "123456" if not IS_PRODUCTION else "")
BUNNY_LIBRARY_ID = os.environ.get("BUNNY_LIBRARY_ID", "").strip()
BUNNY_API_KEY = os.environ.get("BUNNY_API_KEY", "").strip()

if IS_PRODUCTION:
    missing_settings = [
        name for name, value in (
            ("FLASK_SECRET_KEY", FLASK_SECRET_KEY),
            ("ADMIN_USERNAME", ADMIN_USERNAME),
            ("ADMIN_PASSWORD", ADMIN_PASSWORD),
            ("DATABASE_URL", DATABASE_URL),
            ("R2_ACCOUNT_ID", R2_ACCOUNT_ID),
            ("R2_ACCESS_KEY_ID", R2_ACCESS_KEY_ID),
            ("R2_SECRET_ACCESS_KEY", R2_SECRET_ACCESS_KEY),
            ("R2_BUCKET_NAME", R2_BUCKET_NAME),
            ("R2_PUBLIC_URL", R2_PUBLIC_URL),
        )
        if not value.strip()
    ]
    if missing_settings:
        raise RuntimeError(
            "Production configuration is missing: " + ", ".join(missing_settings)
        )
    if len(FLASK_SECRET_KEY) < 32 or FLASK_SECRET_KEY.lower().startswith("replace-with"):
        raise RuntimeError(
            "Production FLASK_SECRET_KEY must be a non-placeholder value of at least 32 characters."
        )
if R2_PUBLIC_URL:
    parsed_r2_url = urlparse(R2_PUBLIC_URL)
    if (
        parsed_r2_url.scheme not in ("http", "https")
        or not parsed_r2_url.hostname
        or parsed_r2_url.username
        or parsed_r2_url.password
        or parsed_r2_url.query
        or parsed_r2_url.fragment
    ):
        raise RuntimeError("R2_PUBLIC_URL must be a public HTTP(S) base URL.")
    if IS_PRODUCTION and parsed_r2_url.scheme != "https":
        raise RuntimeError("Production R2_PUBLIC_URL must use HTTPS.")
    R2_PUBLIC_ORIGIN = f"{parsed_r2_url.scheme}://{parsed_r2_url.netloc}"
else:
    R2_PUBLIC_ORIGIN = ""

PROJECT_ROOT = Path(__file__).resolve().parent
DATA_DIR = Path(os.environ.get("DATA_DIR") or PROJECT_ROOT).expanduser()
if not DATA_DIR.is_absolute():
    DATA_DIR = PROJECT_ROOT / DATA_DIR
MEDIA_UPLOAD_DIR = Path(
    os.environ.get("MEDIA_UPLOAD_DIR")
    or DATA_DIR / "static" / "uploads" / "content"
).expanduser()
if not MEDIA_UPLOAD_DIR.is_absolute():
    MEDIA_UPLOAD_DIR = PROJECT_ROOT / MEDIA_UPLOAD_DIR
MEDIA_STORAGE_SUBDIRECTORIES = {"video": "videos", "poster": "images"}
for media_subdirectory in MEDIA_STORAGE_SUBDIRECTORIES.values():
    (MEDIA_UPLOAD_DIR / media_subdirectory).mkdir(parents=True, exist_ok=True)
MAX_VIDEO_UPLOAD_BYTES = 5 * 1024 * 1024 * 1024
MAX_POSTER_UPLOAD_BYTES = 10 * 1024 * 1024
MEDIA_UPLOAD_EXTENSIONS = {
    "video": {".mp4", ".webm", ".mov", ".mkv", ".ts"},
    "poster": {".jpg", ".jpeg", ".png", ".webp", ".avif"},
}
MEDIA_UPLOAD_LIMITS = {
    "video": MAX_VIDEO_UPLOAD_BYTES,
    "poster": MAX_POSTER_UPLOAD_BYTES,
}
app = Flask(__name__)
app.secret_key = FLASK_SECRET_KEY or "local-development-secret-change-before-deploy"
app.config["TEMPLATES_AUTO_RELOAD"] = not IS_PRODUCTION
app.config["MAX_CONTENT_LENGTH"] = MAX_VIDEO_UPLOAD_BYTES + MAX_POSTER_UPLOAD_BYTES + 1024 * 1024
app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(hours=12)
app.config["SESSION_REFRESH_EACH_REQUEST"] = True
R2_VIDEO_UPLOAD_TTL_SECONDS = 6 * 60 * 60
BUNNY_SYNC_RETRY_LIMIT = 5
BUNNY_SYNC_POLL_SECONDS = 10
BUNNY_SYNC_PROCESSING_TIMEOUT_SECONDS = 15 * 60
BUNNY_SYNC_LEASE_SECONDS = 2 * 60 * 60
BUNNY_SYNC_WORKER_POLL_SECONDS = 3
BUNNY_SYNC_WAKE = threading.Event()
BUNNY_SYNC_WORKER_LOCK = threading.Lock()
BUNNY_SYNC_WORKER_STARTED = False


def record_application_error(error_type, message, path="", source="server", level="error", details=""):
    if not message:
        message = str(error_type or "Unknown error")
    try:
        with get_db() as db:
            db.execute(
                """CREATE TABLE IF NOT EXISTS application_errors (
                    id TEXT PRIMARY KEY,
                    error_type TEXT NOT NULL,
                    level TEXT NOT NULL DEFAULT 'error',
                    source TEXT NOT NULL DEFAULT 'server',
                    message TEXT NOT NULL,
                    details TEXT NOT NULL DEFAULT '',
                    path TEXT NOT NULL DEFAULT '',
                    resolved INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                )"""
            )
            db.execute(
                """INSERT INTO application_errors
                   (id,error_type,level,source,message,details,path,resolved,created_at)
                   VALUES (?,?,?,?,?,?,?,?,?)""",
                (
                    str(uuid.uuid4()), str(error_type)[:120], str(level)[:20],
                    str(source)[:20], str(message)[:2000], str(details)[:5000],
                    str(path)[:500], 0, datetime.utcnow().isoformat(),
                ),
            )
    except Exception:
        app.logger.exception("Could not record application error")


@app.errorhandler(Exception)
def handle_application_error(error):
    if isinstance(error, HTTPException):
        code = error.code or 500
        if code >= 500:
            record_application_error(
                error.name or type(error).__name__,
                error.description or str(error),
                request.path,
                "server",
                "error",
                str(error),
            )
            app.logger.error("Unhandled HTTP %s at %s", code, request.path)
        if code == 404:
            if request.accept_mimetypes.accept_json and not request.accept_mimetypes.accept_html:
                return jsonify({"ok": False, "error": "Manzil topilmadi."}), 404
            return render_template("error.html", status_code=404, message="Sahifa topilmadi."), 404
        if request.accept_mimetypes.accept_json and not request.accept_mimetypes.accept_html:
            return jsonify({"ok": False, "error": str(error.description or error)}), code
        return render_template(
            "error.html",
            status_code=code,
            message=str(error.description or "Xatolik yuz berdi."),
        ), code

    record_application_error(
        type(error).__name__,
        str(error),
        request.path,
        "server",
        "error",
        traceback.format_exc(),
    )
    app.logger.exception("Unhandled application error at %s", request.path)
    if request.accept_mimetypes.accept_json and not request.accept_mimetypes.accept_html:
        return jsonify({"ok": False, "error": "Serverda kutilmagan xatolik yuz berdi."}), 500
    return render_template(
        "error.html",
        status_code=500,
        message="Serverda kutilmagan xatolik yuz berdi.",
    ), 500


@app.errorhandler(RequestEntityTooLarge)
def handle_upload_too_large(error):
    if request.path.startswith("/admin"):
        return jsonify({
            "ok": False,
            "error": "Yuklanayotgan fayl yoki poster hajmi 5 GB / 10 MB chegarasidan oshdi."
        }), 413
    return (
        "Yuklanayotgan fayl hajmi server cheklovidan oshdi.",
        413,
    )


@app.after_request
def prevent_dynamic_page_caching(response):
    if request.path.startswith("/media/") and request.args.get("download") == "1":
        response.headers["Content-Disposition"] = (
            f"attachment; filename=\"{Path(request.path.rsplit('/', 1)[-1]).name}\""
        )
        response.headers["X-KINOON-Download"] = "attachment"
    if request.path.startswith("/admin"):
        response.headers["Cache-Control"] = "private, no-store, no-cache, must-revalidate, max-age=0"
        response.headers["Cloudflare-CDN-Cache-Control"] = "no-store"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
    elif request.path == "/":
        response.headers["Cache-Control"] = "private, no-store, no-cache, must-revalidate, max-age=0"
        response.headers["Cloudflare-CDN-Cache-Control"] = "private, no-store"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
    elif request.path.startswith("/api/"):
        response.headers["Cache-Control"] = "private, no-store, no-cache, must-revalidate, max-age=0"
        response.headers["Cloudflare-CDN-Cache-Control"] = "no-store"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
    elif request.path.startswith("/static/js/") or request.path.startswith("/static/css/"):
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    elif request.path.startswith("/media/"):
        response.headers["Cache-Control"] = "public, max-age=86400, stale-while-revalidate=604800"
    return response


SETTINGS_FILE = Path(__file__).resolve().parent / "admin_settings.json"
OFFICIAL_CATALOG_FILE = Path(__file__).resolve().parent / "official_youtube_catalog.json"
DEFAULT_SETTINGS = {
    "telegram_link": TELEGRAM_BOT_DEFAULT_LINK,
    "bot_token": "",
    "bot_username": TELEGRAM_BOT_USERNAME or TELEGRAM_BOT_DEFAULT_USERNAME,
    "carousel_interval_seconds": 2,
    "copyright_notice": "© KINOON. Barcha huquqlar himoyalangan.",
    "copyright_about": "KINOON — kino, serial va anime kontentlarini onlayn ko‘rish uchun yaratilgan platforma.",
    "copyright_policy": "KINOON platformaning interfeysi, logotipi, original matnlari va dizayn elementlariga ega. Katalogdagi videolarning huquqlari tegishli ishlab chiqaruvchilar, prodyuserlar, telekanallar va huquq egalariga tegishli.",
    "copyright_disclaimer": "KINOON kontentni noqonuniy nashr yoki tarqatishni ma’qullamaydi. Huquq egasi mualliflik huquqi buzilganini isbotlagan holda murojaat qabul qilinadi; dalillar tekshirilib, zarur hollarda kontent olib tashlanadi.",
    "copyright_dmca": "Mualliflik huquqi bilan himoyalangan material bo‘yicha asar nomi, huquq egasi ekanligini tasdiqlovchi ma’lumot, aloqa ma’lumoti va platformadagi aniq kontent havolasini yuboring.",
}
if not DATABASE_URL and not SETTINGS_FILE.exists():
    SETTINGS_FILE.write_text(json.dumps({
        "telegram_link": DEFAULT_SETTINGS["telegram_link"],
        "bot_token": "",
        "bot_username": DEFAULT_SETTINGS["bot_username"],
        "carousel_interval_seconds": 2,
    }, ensure_ascii=False), encoding="utf-8")

def get_settings():
    if DATABASE_URL:
        with get_db() as db:
            row = db.execute(
                "SELECT setting_value FROM app_settings WHERE setting_key=?",
                ("admin",),
            ).fetchone()
            if row:
                return json.loads(row["setting_value"])
            try:
                settings = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, FileNotFoundError):
                settings = DEFAULT_SETTINGS
            db.execute(
                """INSERT INTO app_settings (setting_key,setting_value) VALUES (?,?)
                   ON CONFLICT(setting_key) DO NOTHING""",
                ("admin", json.dumps(settings, ensure_ascii=False)),
            )
            return settings
    try:
        return json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, FileNotFoundError):
        return DEFAULT_SETTINGS

def save_settings(settings):
    if DATABASE_URL:
        with get_db() as db:
            db.execute(
                """INSERT INTO app_settings (setting_key,setting_value) VALUES (?,?)
                   ON CONFLICT(setting_key) DO UPDATE SET setting_value=excluded.setting_value""",
                ("admin", json.dumps(settings, ensure_ascii=False, indent=2)),
            )
        return
    SETTINGS_FILE.write_text(json.dumps(settings, ensure_ascii=False, indent=2), encoding="utf-8")


_catalog_revision_cache = {"value": None, "expires": 0.0}


def get_catalog_revision():
    now = time.monotonic()
    if _catalog_revision_cache["expires"] > now:
        return int(_catalog_revision_cache["value"] or 0)
    settings = get_settings()
    try:
        revision = int(settings.get("catalog_revision", 0))
    except (TypeError, ValueError):
        revision = 0
    _catalog_revision_cache["value"] = revision
    _catalog_revision_cache["expires"] = now + 1.0
    return revision


def bump_catalog_revision(settings=None):
    if settings is None:
        settings = get_settings()
    try:
        revision = int(settings.get("catalog_revision", 0))
    except (TypeError, ValueError):
        revision = 0
    settings["catalog_revision"] = revision + 1
    save_settings(settings)
    _catalog_revision_cache["value"] = revision + 1
    _catalog_revision_cache["expires"] = time.monotonic() + 1.0
    globals().pop("_catalog_status_cache", None)
    try:
        _cached_home.cache_clear()
    except NameError:
        pass
    try:
        _cached_admin.cache_clear()
    except NameError:
        pass


@app.get("/api/catalog-version")
def catalog_version():
    response = jsonify({"ok": True, "revision": get_catalog_revision()})
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    return response


@app.get("/api/catalog-status")
def catalog_status():
    cached_status = globals().get("_catalog_status_cache")
    if (
        cached_status
        and cached_status["expires"] > time.monotonic()
    ):
        content_count = cached_status["content_count"]
        episode_count = cached_status["episode_count"]
        revision = cached_status["revision"]
    else:
        with get_db() as db:
            content_count = db.execute(
                "SELECT COUNT(*) AS count FROM content WHERE active=1"
            ).fetchone()["count"]
            episode_count = db.execute(
                "SELECT COUNT(*) AS count FROM episodes"
            ).fetchone()["count"]
        revision = get_catalog_revision()
        globals()["_catalog_status_cache"] = {
            "expires": time.monotonic() + 2.0,
            "content_count": content_count,
            "episode_count": episode_count,
            "revision": revision,
        }
    response = jsonify({
        "ok": True,
        "revision": revision,
        "content_count": content_count,
        "episode_count": episode_count,
    })
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    return response


@app.get("/api/catalog-events")
def catalog_events():
    def stream():
        last_revision = get_catalog_revision()
        yield f"data: {json.dumps({'revision': last_revision})}\n\n"
        while True:
            time.sleep(10)
            revision = get_catalog_revision()
            if revision != last_revision:
                last_revision = revision
                yield f"event: catalog-changed\ndata: {json.dumps({'revision': revision})}\n\n"
            else:
                yield ": heartbeat\n\n"

    response = Response(stream(), mimetype="text/event-stream")
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate"
    response.headers["X-Accel-Buffering"] = "no"
    return response

def parse_social_links(value):
    links = []
    for line in str(value or "").splitlines():
        if not line.strip():
            continue
        if "|" not in line:
            raise ValueError("Har bir ijtimoiy havola: nomi | https://havola ko‘rinishida bo‘lsin.")
        name, raw_url = (part.strip() for part in line.split("|", 1))
        parsed = urlparse(raw_url)
        if (
            not name
            or len(name) > 30
            or parsed.scheme not in ("http", "https")
            or not parsed.hostname
            or parsed.username
            or parsed.password
        ):
            raise ValueError("Ijtimoiy tarmoq nomi yoki havolasi noto‘g‘ri.")
        links.append({"name": name, "url": raw_url})
        if len(links) > 12:
            raise ValueError("Ko‘pi bilan 12 ta ijtimoiy tarmoq qo‘shish mumkin.")
    return links


SOCIAL_PLATFORM_FIELDS = (
    ("telegram_url", "Telegram"),
    ("instagram_url", "Instagram"),
    ("youtube_url", "YouTube"),
)


def configured_social_links(settings):
    configured = settings.get("social_links", [])
    if not isinstance(configured, list):
        return []
    links = []
    for item in configured:
        if not isinstance(item, dict):
            continue
        try:
            links.extend(parse_social_links(f"{item.get('name', '')} | {item.get('url', '')}"))
        except ValueError:
            continue
    return links


def social_links_for_admin(settings):
    links = configured_social_links(settings)
    platform_urls = {name.casefold(): "" for _, name in SOCIAL_PLATFORM_FIELDS}
    other_links = []
    for item in links:
        name = item["name"].casefold()
        if name in platform_urls and not platform_urls[name]:
            platform_urls[name] = item["url"]
        elif name not in platform_urls:
            other_links.append(item)
    return platform_urls, other_links


class CloudStorageError(Exception):
    pass


@lru_cache(maxsize=1)
def r2_client():
    if not R2_CONFIGURED:
        raise CloudStorageError("Cloudflare R2 sozlamalari kiritilmagan.")
    return boto3.client(
        "s3",
        endpoint_url=f"https://{R2_ACCOUNT_ID}.r2.cloudflarestorage.com",
        aws_access_key_id=R2_ACCESS_KEY_ID,
        aws_secret_access_key=R2_SECRET_ACCESS_KEY,
        region_name="auto",
    )


def r2_upload_token_serializer():
    return URLSafeTimedSerializer(app.secret_key, salt="r2-video-upload")


def describe_r2_error(error):
    if isinstance(error, ClientError):
        error_details = error.response.get("Error", {})
        code = str(error_details.get("Code") or "R2 API xatosi")
        message = str(error_details.get("Message") or "").strip()
        return f"{code}: {message}"[:300]
    return (str(error).strip() or type(error).__name__)[:300]


def register_r2_video_upload(db, upload_token):
    try:
        upload = r2_upload_token_serializer().loads(
            upload_token,
            max_age=R2_VIDEO_UPLOAD_TTL_SECONDS,
        )
    except SignatureExpired as error:
        raise CloudStorageError("R2 yuklash ruxsati muddati tugagan. Videoni qayta yuklang.") from error
    except BadSignature as error:
        raise CloudStorageError("R2 yuklash ruxsati noto‘g‘ri. Videoni qayta yuklang.") from error

    storage_key = upload.get("storage_key") if isinstance(upload, dict) else None
    size = upload.get("size") if isinstance(upload, dict) else None
    content_type = upload.get("content_type") if isinstance(upload, dict) else None
    if (
        not isinstance(storage_key, str)
        or not re.fullmatch(r"content/videos/[0-9a-f]{32}\.[a-z0-9]+", storage_key)
        or not isinstance(size, int)
        or not isinstance(content_type, str)
    ):
        raise CloudStorageError("R2 yuklash ruxsati ma’lumotlari noto‘g‘ri.")

    try:
        uploaded_object = r2_client().head_object(
            Bucket=R2_BUCKET_NAME,
            Key=storage_key,
        )
    except ClientError as error:
        raise CloudStorageError(f"R2 faylini tekshirishda xato: {describe_r2_error(error)}") from error
    except (BotoCoreError, OSError) as error:
        raise CloudStorageError(f"R2 faylini tekshirishda xato: {describe_r2_error(error)}") from error

    if uploaded_object.get("ContentLength") != size:
        raise CloudStorageError(
            "R2’dagi video hajmi yuborilgan fayl hajmiga mos kelmadi."
        )
    if uploaded_object.get("ContentType") != content_type:
        raise CloudStorageError(
            "R2’dagi video fayl turi yuborilgan fayl turiga mos kelmadi."
        )

    relative_path = storage_key[len("content/"):]
    public_url = f"{R2_PUBLIC_URL}/{quote(storage_key, safe='/')}"
    db.execute(
        """INSERT INTO r2_media_objects
           (path,storage_key,public_url,content_type,byte_size)
           VALUES (?,?,?,?,?)
           ON CONFLICT(path) DO UPDATE SET
               storage_key=excluded.storage_key,
               public_url=excluded.public_url,
               content_type=excluded.content_type,
               byte_size=excluded.byte_size""",
        (relative_path, storage_key, public_url, content_type, size),
    )
    return public_url


def save_r2_media(db, relative_path, stream, size, content_type):
    relative = Path(relative_path)
    if "\\" in str(relative_path) or relative.is_absolute() or ".." in relative.parts:
        raise ValueError("Media fayli manzili noto‘g‘ri.")
    path = relative.as_posix()
    storage_key = f"content/{path}" if path.startswith(("videos/", "images/")) else path
    public_url = f"{R2_PUBLIC_URL}/{quote(storage_key, safe='/')}"
    try:
        client = r2_client()
        stream.seek(0)
        client.upload_fileobj(
            stream,
            R2_BUCKET_NAME,
            storage_key,
            ExtraArgs={
                "ContentType": content_type,
                "CacheControl": "public, max-age=31536000, immutable",
            },
            Config=TransferConfig(
                multipart_threshold=16 * 1024 * 1024,
                multipart_chunksize=16 * 1024 * 1024,
                max_concurrency=4,
                use_threads=True,
            ),
        )
    except ClientError as error:
        app.logger.exception("Cloud media upload failed")
        raise CloudStorageError(f"Fayl R2’ga saqlanmadi: {describe_r2_error(error)}") from error
    except (BotoCoreError, S3UploadFailedError, OSError) as error:
        app.logger.exception("Cloud media upload failed")
        raise CloudStorageError(f"Fayl R2’ga saqlanmadi: {describe_r2_error(error)}") from error

    try:
        db.execute(
            """INSERT INTO r2_media_objects
               (path,storage_key,public_url,content_type,byte_size)
               VALUES (?,?,?,?,?)
               ON CONFLICT(path) DO UPDATE SET
                   storage_key=excluded.storage_key,
                   public_url=excluded.public_url,
                   content_type=excluded.content_type,
                   byte_size=excluded.byte_size""",
            (path, storage_key, public_url, content_type, size),
        )
    except Exception:
        try:
            client.delete_object(Bucket=R2_BUCKET_NAME, Key=storage_key)
        except (BotoCoreError, ClientError):
            app.logger.exception("Failed to clean up an unreferenced R2 object")
        raise
    return public_url


class BunnySyncError(Exception):
    def __init__(self, message, status_code=None, permanent=False):
        super().__init__(message)
        self.status_code = status_code
        self.permanent = permanent


def is_r2_video_url(video_url):
    return bool(
        isinstance(video_url, str)
        and R2_PUBLIC_URL
        and video_url.startswith(f"{R2_PUBLIC_URL}/content/videos/")
    )


def r2_video_requires_bunny(video_url):
    if not is_r2_video_url(video_url):
        return False
    extension = Path(urlparse(video_url).path).suffix.lower()
    return extension not in {".mp4", ".webm"}


def r2_video_sync_is_pending(video_url, status):
    if not r2_video_requires_bunny(video_url):
        return False
    return status != "ready"


def enqueue_bunny_video_sync(db, owner_type, owner_id, content_id, title, r2_public_url):
    if not is_r2_video_url(r2_public_url):
        return None
    if not r2_video_requires_bunny(r2_public_url):
        return None
    if owner_type not in {"content", "episode"}:
        raise ValueError("Video synchronization owner type is invalid.")

    media = db.execute(
        """SELECT storage_key,content_type,byte_size
           FROM r2_media_objects WHERE public_url=?""",
        (r2_public_url,),
    ).fetchone()
    if not media:
        raise CloudStorageError("R2 video is not registered in the media database.")

    now = datetime.utcnow()
    now_text = now.isoformat()
    existing = db.execute(
        """SELECT id,status FROM video_sync_jobs
           WHERE owner_type=? AND owner_id=? AND r2_public_url=?""",
        (owner_type, owner_id, r2_public_url),
    ).fetchone()
    if existing and existing["status"] in {
        "queued", "sending", "transcoding", "retrying", "ready"
    }:
        return {"job_id": existing["id"], "status": existing["status"]}

    if existing:
        job_id = existing["id"]
        db.execute(
            """UPDATE video_sync_jobs
               SET title=?,storage_key=?,content_type=?,byte_size=?,bunny_video_id='',
                   bunny_url='',status='queued',progress=0,attempts=0,last_error='',
                   updated_at=?,next_attempt_at=?,lease_expires_at=''
               WHERE id=?""",
            (
                title, media["storage_key"], media["content_type"], media["byte_size"],
                now_text, now_text, job_id,
            ),
        )
    else:
        job_id = str(uuid.uuid4())
        db.execute(
            """INSERT INTO video_sync_jobs
               (id,owner_type,owner_id,content_id,title,r2_public_url,storage_key,
                content_type,byte_size,status,progress,attempts,last_error,created_at,
                updated_at,next_attempt_at)
               VALUES (?,?,?,?,?,?,?,?,?,'queued',0,0,'',?,?,?)""",
            (
                job_id, owner_type, owner_id, content_id, title, r2_public_url,
                media["storage_key"], media["content_type"], media["byte_size"],
                now_text, now_text, now_text,
            ),
        )
    BUNNY_SYNC_WAKE.set()
    return {"job_id": job_id, "status": "queued"}


def bunny_api_request(method, path, payload=None):
    if not BUNNY_LIBRARY_ID or not BUNNY_API_KEY:
        raise BunnySyncError(
            "BUNNY_LIBRARY_ID yoki BUNNY_API_KEY sozlanmagan.",
            permanent=True,
        )
    body = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"AccessKey": BUNNY_API_KEY, "Accept": "application/json"}
    if body is not None:
        headers["Content-Type"] = "application/json"
    bunny_request = Request(
        f"https://video.bunnycdn.com/library/{BUNNY_LIBRARY_ID}/{path}",
        data=body,
        headers=headers,
        method=method,
    )
    try:
        with urlopen(bunny_request, timeout=30) as bunny_response:
            response_body = bunny_response.read().decode("utf-8")
    except HTTPError as error:
        try:
            error_body = error.read().decode("utf-8")
            error_data = json.loads(error_body)
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            error_data = {}
        detail = ""
        if isinstance(error_data, dict):
            detail = str(
                error_data.get("Message")
                or error_data.get("message")
                or error_data.get("error")
                or ""
            ).strip()
        raise BunnySyncError(
            f"Bunny API xatosi (HTTP {error.code})"
            + (f": {detail[:240]}" if detail else "."),
            status_code=error.code,
            permanent=400 <= error.code < 500 and error.code not in {408, 429},
        ) from error
    except (URLError, TimeoutError, OSError) as error:
        reason = getattr(error, "reason", None) or str(error)
        raise BunnySyncError(f"Bunny xizmatiga ulanib bo‘lmadi: {str(reason)[:240]}") from error
    try:
        response_data = json.loads(response_body)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise BunnySyncError("Bunny API noto‘g‘ri JSON javob qaytardi.") from error
    if not isinstance(response_data, dict):
        raise BunnySyncError("Bunny API javobining formati noto‘g‘ri.")
    return response_data


def update_bunny_sync_job(job_id, **values):
    allowed_columns = {
        "bunny_video_id", "bunny_url", "status", "progress", "last_error",
        "updated_at", "next_attempt_at", "lease_expires_at",
    }
    if not values or set(values) - allowed_columns:
        raise ValueError("Invalid Bunny synchronization job update.")
    assignments = ",".join(f"{column}=?" for column in values)
    with get_db() as db:
        db.execute(
            f"UPDATE video_sync_jobs SET {assignments} WHERE id=?",
            (*values.values(), job_id),
        )


def claim_bunny_sync_job():
    now = datetime.utcnow()
    now_text = now.isoformat()
    lease_until = (now + timedelta(seconds=BUNNY_SYNC_LEASE_SECONDS)).isoformat()
    with get_db() as db:
        db.execute(
            """UPDATE video_sync_jobs
               SET status='failed',progress=0,last_error='Vazifa qayta urinib ko‘rish limitiga yetdi.',
                   updated_at=?,lease_expires_at=''
               WHERE status IN ('sending','transcoding') AND attempts>=?
                 AND lease_expires_at<=?""",
            (now_text, BUNNY_SYNC_RETRY_LIMIT, now_text),
        )
        row = db.execute(
            """SELECT * FROM video_sync_jobs
               WHERE (status IN ('queued','retrying') AND next_attempt_at<=?)
                  OR (status IN ('sending','transcoding') AND lease_expires_at<=?)
               ORDER BY created_at,id LIMIT 1""",
            (now_text, now_text),
        ).fetchone()
        if not row:
            return None
        claimed = db.execute(
            """UPDATE video_sync_jobs
               SET status='sending',attempts=attempts+1,last_error='',
                   updated_at=?,lease_expires_at=?
               WHERE id=? AND (
                   (status IN ('queued','retrying') AND next_attempt_at<=?)
                   OR (status IN ('sending','transcoding') AND lease_expires_at<=?)
               )""",
            (now_text, lease_until, row["id"], now_text, now_text),
        )
        if claimed.rowcount != 1:
            return None
        job = dict(row)
        job["status"] = "sending"
        job["attempts"] += 1
        job["lease_expires_at"] = lease_until
        return job


def mark_bunny_sync_failure(job, error):
    now = datetime.utcnow()
    permanent = isinstance(error, BunnySyncError) and error.permanent
    if job["attempts"] >= BUNNY_SYNC_RETRY_LIMIT or permanent:
        status = "failed"
        next_attempt = now
    else:
        status = "retrying"
        retry_seconds = min(60 * (2 ** max(0, job["attempts"] - 1)), 3600)
        next_attempt = now + timedelta(seconds=retry_seconds)
    update_bunny_sync_job(
        job["id"],
        status=status,
        progress=0,
        last_error=(str(error).strip() or type(error).__name__)[:1000],
        updated_at=now.isoformat(),
        next_attempt_at=next_attempt.isoformat(),
        lease_expires_at="",
    )
    bump_catalog_revision()


def process_bunny_sync_job(job):
    video_id = job["bunny_video_id"]
    bunny_url = job["bunny_url"]
    if not video_id:
        video = bunny_api_request(
            "POST",
            "videos",
            {"title": job["title"]},
        )
        video_id = video.get("guid")
        if not isinstance(video_id, str) or not re.fullmatch(r"[A-Za-z0-9-]+", video_id):
            raise BunnySyncError("Bunny javobida yaroqli video ID topilmadi.", permanent=True)
        bunny_url = f"https://player.mediadelivery.net/embed/{BUNNY_LIBRARY_ID}/{video_id}"
        update_bunny_sync_job(
            job["id"],
            bunny_video_id=video_id,
            bunny_url=bunny_url,
            updated_at=datetime.utcnow().isoformat(),
        )

    if not BUNNY_LIBRARY_ID or not BUNNY_API_KEY:
        raise BunnySyncError("Bunny sozlamalari kiritilmagan.", permanent=True)
    try:
        stored_object = r2_client().get_object(
            Bucket=R2_BUCKET_NAME,
            Key=job["storage_key"],
        )
    except (BotoCoreError, ClientError, OSError) as error:
        raise BunnySyncError(f"R2 faylini o‘qib bo‘lmadi: {describe_r2_error(error)}") from error

    upload_url = (
        f"https://video.bunnycdn.com/library/{BUNNY_LIBRARY_ID}/videos/{video_id}"
    )
    try:
        with closing(stored_object["Body"]) as source:
            response = requests.put(
                upload_url,
                data=source,
                headers={
                    "AccessKey": BUNNY_API_KEY,
                    "Content-Type": job["content_type"],
                    "Content-Length": str(job["byte_size"]),
                },
                timeout=(30, 1800),
            )
    except requests.RequestException as error:
        raise BunnySyncError(f"R2’dan Bunny’ga uzatish muvaffaqiyatsiz: {str(error)[:240]}") from error
    if not response.ok:
        detail = str(response.text or "").strip()[:240]
        raise BunnySyncError(
            f"Bunny video faylni qabul qilmadi (HTTP {response.status_code})"
            + (f": {detail}" if detail else "."),
            status_code=response.status_code,
            permanent=400 <= response.status_code < 500
            and response.status_code not in {408, 429},
        )

    update_bunny_sync_job(
        job["id"],
        status="transcoding",
        progress=0,
        updated_at=datetime.utcnow().isoformat(),
        lease_expires_at=(datetime.utcnow() + timedelta(seconds=BUNNY_SYNC_LEASE_SECONDS)).isoformat(),
    )
    deadline = time.monotonic() + BUNNY_SYNC_PROCESSING_TIMEOUT_SECONDS
    while True:
        video = bunny_api_request("GET", f"videos/{video_id}")
        status = video.get("status")
        progress = video.get("encodeProgress", 0)
        if status == 4:
            break
        if status == 5:
            raise BunnySyncError("Bunny videoni transkodlay olmadi.", permanent=True)
        if not isinstance(status, int) or isinstance(status, bool) or status not in range(5):
            raise BunnySyncError("Bunny video holati noto‘g‘ri javob qaytardi.")
        if not isinstance(progress, int) or isinstance(progress, bool):
            progress = 0
        now = datetime.utcnow()
        update_bunny_sync_job(
            job["id"],
            status="transcoding",
            progress=max(0, min(100, progress)),
            updated_at=now.isoformat(),
            lease_expires_at=(now + timedelta(seconds=BUNNY_SYNC_LEASE_SECONDS)).isoformat(),
        )
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise BunnySyncError("Bunny transkodlashi 15 daqiqada tugamadi.")
        time.sleep(min(BUNNY_SYNC_POLL_SECONDS, remaining))

    with get_db() as db:
        if job["owner_type"] == "content":
            saved = db.execute(
                """UPDATE content SET video_url=?,backup_video_url=?
                   WHERE id=? AND video_url=?""",
                (bunny_url, job["r2_public_url"], job["owner_id"], job["r2_public_url"]),
            )
        else:
            saved = db.execute(
                """UPDATE episodes SET video_url=?,backup_video_url=?
                   WHERE id=? AND video_url=?""",
                (bunny_url, job["r2_public_url"], job["owner_id"], job["r2_public_url"]),
            )
        final_status = "ready" if saved.rowcount == 1 else "superseded"
        db.execute(
            """UPDATE video_sync_jobs
               SET status=?,progress=100,last_error='',updated_at=?,
                   lease_expires_at=''
               WHERE id=?""",
            (final_status, datetime.utcnow().isoformat(), job["id"]),
        )


def bunny_sync_worker_loop():
    while True:
        try:
            job = claim_bunny_sync_job()
            if not job:
                BUNNY_SYNC_WAKE.wait(BUNNY_SYNC_WORKER_POLL_SECONDS)
                BUNNY_SYNC_WAKE.clear()
                continue
            try:
                process_bunny_sync_job(job)
            except Exception as error:
                app.logger.exception("Bunny synchronization job %s failed", job["id"])
                mark_bunny_sync_failure(job, error)
            else:
                try:
                    bump_catalog_revision()
                except Exception:
                    app.logger.exception("Could not refresh the catalog after Bunny sync")
        except Exception:
            app.logger.exception("Bunny synchronization worker iteration failed")
            time.sleep(BUNNY_SYNC_WORKER_POLL_SECONDS)


@app.before_request
def ensure_bunny_sync_worker():
    global BUNNY_SYNC_WORKER_STARTED
    if app.config.get("TESTING"):
        return
    if BUNNY_SYNC_WORKER_STARTED:
        return
    with BUNNY_SYNC_WORKER_LOCK:
        if BUNNY_SYNC_WORKER_STARTED:
            return
        worker = threading.Thread(
            target=bunny_sync_worker_loop,
            name="bunny-video-sync",
            daemon=True,
        )
        worker.start()
        BUNNY_SYNC_WORKER_STARTED = True


def is_uploaded_video_url(video_url):
    if not isinstance(video_url, str):
        return False
    return video_url.startswith("/media/") or (
        bool(R2_PUBLIC_URL)
        and video_url.startswith(f"{R2_PUBLIC_URL}/content/videos/")
    ) or is_bunny_embed_url(video_url)


def is_bunny_embed_url(video_url):
    if not isinstance(video_url, str):
        return False
    try:
        parsed_url = urlparse(video_url)
    except ValueError:
        return False
    return (
        parsed_url.scheme == "https"
        and parsed_url.hostname == "player.mediadelivery.net"
        and parsed_url.username is None
        and parsed_url.password is None
        and bool(re.fullmatch(
            r"/embed/[A-Za-z0-9_-]+/[A-Za-z0-9-]+/?",
            parsed_url.path,
        ))
    )


def verify_bunny_video_ready(video_id, video_url):
    video_id = str(video_id or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9-]+", video_id) or not is_bunny_embed_url(video_url):
        raise BunnySyncError("Bunny video ID yoki embed manzili noto‘g‘ri.", permanent=True)
    parsed_url = urlparse(video_url)
    embed_parts = parsed_url.path.strip("/").split("/")
    if (
        len(embed_parts) != 3
        or embed_parts[1] != str(BUNNY_LIBRARY_ID)
        or embed_parts[2] != video_id
    ):
        raise BunnySyncError("Bunny video ID embed manziliga mos kelmadi.", permanent=True)
    video = bunny_api_request("GET", f"videos/{video_id}")
    if video.get("status") != 4:
        raise BunnySyncError("Bunny video hali tayyor emas; qayta ishlash tugashini kuting.")


def save_admin_media_upload(upload, media_type, prefer_local=False):
    if not upload or not upload.filename:
        return ""

    extension = Path(secure_filename(upload.filename)).suffix.lower()
    if extension not in MEDIA_UPLOAD_EXTENSIONS[media_type]:
        allowed = ", ".join(sorted(MEDIA_UPLOAD_EXTENSIONS[media_type]))
        raise ValueError(f"Fayl formati noto‘g‘ri. Ruxsat etilgan formatlar: {allowed}")

    try:
        upload.stream.seek(0, os.SEEK_END)
        size = upload.stream.tell()
        upload.stream.seek(0)
    except (AttributeError, OSError) as error:
        raise ValueError("Faylni o‘qib bo‘lmadi. Iltimos, faylni qayta tanlang.") from error
    if size > MEDIA_UPLOAD_LIMITS[media_type]:
        max_size = "5 GB" if media_type == "video" else "10 MB"
        raise ValueError(f"{'Video' if media_type == 'video' else 'Poster'} fayli {max_size} dan oshmasligi kerak.")
    if size == 0:
        raise ValueError("Yuklanayotgan fayl bo‘sh.")

    media_subdirectory = MEDIA_STORAGE_SUBDIRECTORIES[media_type]
    use_r2 = R2_CONFIGURED and (IS_PRODUCTION or not prefer_local)
    if use_r2:
        upload.stream.seek(0)
        header = upload.stream.read(564) if media_type == "video" else b""
        upload.stream.seek(0)
        is_transport_stream = any(
            len(header) >= offset + stride * 2 + 1
            and header[offset] == 0x47
            and header[offset + stride] == 0x47
            and header[offset + stride * 2] == 0x47
            for stride, offset in ((188, 0), (192, 4))
        )
        if not is_transport_stream:
            filename = f"{uuid.uuid4().hex}{extension}"
            relative_path = f"{media_subdirectory}/{filename}"
            try:
                with get_db() as db:
                    return save_r2_media(
                        db,
                        relative_path,
                        upload.stream,
                        size,
                        mimetypes.guess_type(filename)[0] or "application/octet-stream",
                    )
            except DATABASE_ERROR_TYPES as error:
                app.logger.exception("Media metadata write failed")
                raise CloudStorageError(
                    "Fayl R2’ga yuklandi, lekin bazaga yozilmadi: "
                    f"{describe_r2_error(error)}"
                ) from error

    temporary_directory = tempfile.TemporaryDirectory(prefix="kino-media-") if use_r2 else None
    target_directory = (
        Path(temporary_directory.name) / media_subdirectory
        if temporary_directory
        else MEDIA_UPLOAD_DIR / media_subdirectory
    )
    try:
        target_directory.mkdir(parents=True, exist_ok=True)
        filename = f"{uuid.uuid4().hex}{extension}"
        target = target_directory / filename
        upload.save(target)
        if media_type == "video":
            with target.open("rb") as stream:
                header = stream.read(564)
            sync_offset = next(
                (
                    offset
                    for stride, offset in ((188, 0), (192, 4))
                    if len(header) >= offset + stride * 2 + 1
                    and header[offset] == 0x47
                    and header[offset + stride] == 0x47
                    and header[offset + stride * 2] == 0x47
                ),
                None,
            )
            if sync_offset is not None:
                normalized = target.with_name(f"{target.stem}.normalized.mp4")
                mp4_target = target.with_suffix(".mp4")
                try:
                    subprocess.run(
                        [
                            imageio_ffmpeg.get_ffmpeg_exe(),
                            "-y",
                            "-v",
                            "error",
                            "-i",
                            str(target),
                            "-map",
                            "0:v:0",
                            "-map",
                            "0:a?",
                            "-c",
                            "copy",
                            "-movflags",
                            "+faststart",
                            str(normalized),
                        ],
                        check=True,
                        capture_output=True,
                        text=True,
                    )
                    os.replace(normalized, mp4_target)
                    if mp4_target != target:
                        target.unlink()
                    target = mp4_target
                    filename = target.name
                except (OSError, subprocess.CalledProcessError) as error:
                    target.unlink(missing_ok=True)
                    normalized.unlink(missing_ok=True)
                    raise ValueError(
                        "Video MPEG-TS formatida ekan va MP4 ga o‘tkazib bo‘lmadi. "
                        "Iltimos, MP4 yoki WebM formatidagi videoni yuklang."
                    ) from error
            if use_r2:
                relative_path = f"{media_subdirectory}/{filename}"
                try:
                    with target.open("rb") as stream, get_db() as db:
                        return save_r2_media(
                            db,
                            relative_path,
                            stream,
                            target.stat().st_size,
                            mimetypes.guess_type(filename)[0] or "application/octet-stream",
                        )
                except DATABASE_ERROR_TYPES as error:
                    app.logger.exception("Media metadata write failed")
                    raise CloudStorageError("Fayl manzili ma’lumotlar bazasiga saqlanmadi.") from error
        return f"/media/{media_subdirectory}/{filename}"
    except (OSError, IOError) as error:
        raise ValueError("Serverga faylni saqlab bo‘lmadi. Disk xotirasi va yozish ruxsatini tekshiring.") from error
    finally:
        if temporary_directory:
            temporary_directory.cleanup()


def hash_password(password):
    return generate_password_hash(password)


def verify_password(password, password_hash):
    if not password_hash or "$" not in password_hash:
        return False
    if password_hash.startswith(("scrypt:", "pbkdf2:")):
        return check_password_hash(password_hash, password)
    salt, digest = password_hash.split("$", 1)
    candidate = hashlib.sha256(f"{salt}{password}".encode("utf-8")).hexdigest()
    return hmac.compare_digest(candidate, digest)


def get_admin_password_hash():
    with get_db() as db:
        row = db.execute(
            "SELECT setting_value FROM app_settings WHERE setting_key=?",
            ("admin_auth",),
        ).fetchone()
    if not row:
        return ""
    try:
        stored_auth = json.loads(row["setting_value"])
    except json.JSONDecodeError as error:
        app.logger.exception("Stored admin authentication settings are invalid")
        raise RuntimeError("Stored admin authentication settings are invalid") from error
    password_hash = stored_auth.get("password_hash") if isinstance(stored_auth, dict) else None
    if not isinstance(password_hash, str) or not password_hash:
        app.logger.error("Stored admin authentication settings have no password hash")
        raise RuntimeError("Stored admin authentication settings have no password hash")
    return password_hash


def save_admin_password_hash(password_hash):
    with get_db() as db:
        db.execute(
            """INSERT INTO app_settings (setting_key,setting_value) VALUES (?,?)
               ON CONFLICT(setting_key) DO UPDATE SET setting_value=excluded.setting_value""",
            ("admin_auth", json.dumps({"password_hash": password_hash})),
        )


def verify_admin_password(password):
    if not isinstance(password, str):
        return False
    stored_hash = get_admin_password_hash()
    if stored_hash:
        return verify_password(password, stored_hash)
    return bool(ADMIN_PASSWORD) and hmac.compare_digest(
        password.encode("utf-8"),
        ADMIN_PASSWORD.encode("utf-8"),
    )


def create_unique_public_id(db):
    while True:
        public_id = f"{secrets.randbelow(10000000):07d}"
        if not db.execute("SELECT 1 FROM accounts WHERE public_id=?", (public_id,)).fetchone():
            return public_id


DB_FILE = DATA_DIR / "zenvio.db"


def migrate_legacy_database_to_data_dir():
    if DATABASE_URL:
        return
    legacy_db_file = PROJECT_ROOT / "zenvio.db"
    if DB_FILE == legacy_db_file or DB_FILE.exists() or not legacy_db_file.is_file():
        return

    DB_FILE.parent.mkdir(parents=True, exist_ok=True)
    source = sqlite3.connect(legacy_db_file)
    try:
        destination = sqlite3.connect(DB_FILE)
        try:
            source.backup(destination)
        finally:
            destination.close()
    finally:
        source.close()

MOVIE_LANGUAGE_LABELS = {
    "tr": "Turkcha",
    "uz": "O‘zbekcha",
    "en": "Inglizcha",
    "kk": "Qozoqcha",
    "ru": "Ruscha",
}


class PostgreSQLRow:
    def __init__(self, columns, values):
        normalized_values = tuple(
            float(value) if isinstance(value, Decimal) else value
            for value in values
        )
        self._values = normalized_values
        self._mapping = dict(zip(columns, normalized_values))

    def __getitem__(self, key):
        if isinstance(key, int):
            return self._values[key]
        return self._mapping[key]

    def __iter__(self):
        return iter(self._values)

    def __len__(self):
        return len(self._values)

    def keys(self):
        return self._mapping.keys()


class PostgreSQLCursor:
    def __init__(self, cursor):
        self._cursor = cursor

    @property
    def rowcount(self):
        return self._cursor.rowcount

    def _row(self, values):
        if values is None:
            return None
        columns = [column.name if hasattr(column, "name") else column[0]
                   for column in self._cursor.description]
        return PostgreSQLRow(columns, values)

    def fetchone(self):
        return self._row(self._cursor.fetchone())

    def fetchall(self):
        if self._cursor.description is None:
            return []
        return [self._row(row) for row in self._cursor.fetchall()]


def prepare_postgresql_query(query):
    if query.strip().upper() == "BEGIN IMMEDIATE":
        return "BEGIN", None

    table_info = re.fullmatch(r"\s*PRAGMA\s+table_info\((\w+)\)\s*;?\s*", query, re.IGNORECASE)
    if table_info:
        return (
            "SELECT column_name AS name FROM information_schema.columns "
            "WHERE table_schema=current_schema() AND table_name=%s ORDER BY ordinal_position",
            (table_info.group(1),),
        )

    ignore_conflicts = re.match(r"\s*INSERT\s+OR\s+IGNORE\s+INTO\b", query, re.IGNORECASE)
    if ignore_conflicts:
        query = re.sub(
            r"(\s*)INSERT\s+OR\s+IGNORE\s+INTO\b",
            r"\1INSERT INTO",
            query,
            count=1,
            flags=re.IGNORECASE,
        )

    translated = []
    quote_character = None
    index = 0
    while index < len(query):
        character = query[index]
        if quote_character:
            translated.append(character)
            if character == quote_character:
                if index + 1 < len(query) and query[index + 1] == quote_character:
                    translated.append(query[index + 1])
                    index += 1
                else:
                    quote_character = None
        elif character in ("'", '"'):
            quote_character = character
            translated.append(character)
        elif character == "?":
            translated.append("%s")
        else:
            translated.append(character)
        index += 1
    query = "".join(translated)
    if ignore_conflicts and not re.search(r"\bON\s+CONFLICT\b", query, re.IGNORECASE):
        query = query.rstrip().rstrip(";") + " ON CONFLICT DO NOTHING"
    return query, None


class PostgreSQLConnection:
    def __init__(self, connection):
        self.raw_connection = connection

    def execute(self, query, parameters=None):
        query, replacement_parameters = prepare_postgresql_query(query)
        if replacement_parameters is not None:
            parameters = replacement_parameters
        cursor = self.raw_connection.cursor()
        cursor.execute(query, parameters if parameters else None)
        return PostgreSQLCursor(cursor)

    def executemany(self, query, parameters):
        query, replacement_parameters = prepare_postgresql_query(query)
        if replacement_parameters is not None:
            raise ValueError("PRAGMA so‘rovini executemany orqali bajarib bo‘lmaydi")
        cursor = self.raw_connection.cursor()
        cursor.executemany(query, parameters)
        return PostgreSQLCursor(cursor)

    def executescript(self, script):
        for statement in script.split(";"):
            if statement.strip():
                self.execute(statement)

    def commit(self):
        self.raw_connection.commit()

    def rollback(self):
        self.raw_connection.rollback()

    def close(self):
        self.raw_connection.close()


DATABASE_ERROR_TYPES = (sqlite3.Error, RuntimeError) + (
    (psycopg2.Error,) if psycopg2 is not None else ()
)


def movie_language_code(value):
    language = str(value or "").casefold().strip()
    if language in {"tr", "tur", "turkish", "turk", "turkcha"} or any(
        word in language for word in ("turkish", "turk", "türk")
    ):
        return "tr"
    if language in {"uz", "uzb", "uzbek", "uzbekcha"} or any(
        word in language for word in ("uzbek", "o‘zbek", "o'zbek", "ўзбек")
    ):
        return "uz"
    if language in {"en", "eng", "english", "ingliz"} or any(
        word in language for word in ("english", "ingliz")
    ):
        return "en"
    if language in {"kk", "kaz", "kazakh", "qazaq", "qozoq"} or any(
        word in language for word in ("kazakh", "qazaq", "qozoq", "қазақ")
    ):
        return "kk"
    if language in {"ru", "rus", "russian"} or any(
        word in language for word in ("russian", "рус", "rus")
    ):
        return "ru"
    return ""


@contextmanager
def get_db():
    if DATABASE_URL:
        if psycopg2 is None:
            raise RuntimeError("PostgreSQL uchun psycopg2-binary bog‘liqligini o‘rnating.")
        connection = PostgreSQLConnection(psycopg2.connect(DATABASE_URL, connect_timeout=10))
    else:
        DB_FILE.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(DB_FILE)
        connection.row_factory = sqlite3.Row
    try:
        yield connection
    except Exception:
        connection.rollback()
        raise
    else:
        connection.commit()
    finally:
        connection.close()


def purge_live_tv_content(db):
    tv_content_ids = "SELECT id FROM content WHERE type='tv'"
    db.execute(
        f"""DELETE FROM comment_reactions
            WHERE comment_id IN (
                SELECT id FROM comments
                WHERE content_id IN ({tv_content_ids}) OR video_id IN ({tv_content_ids})
            )"""
    )
    db.execute(
        f"DELETE FROM comments WHERE content_id IN ({tv_content_ids}) OR video_id IN ({tv_content_ids})"
    )
    db.execute(f"DELETE FROM video_reactions WHERE video_id IN ({tv_content_ids})")
    db.execute(f"DELETE FROM content_ratings WHERE content_id IN ({tv_content_ids})")
    db.execute(f"DELETE FROM favorites WHERE content_id IN ({tv_content_ids})")
    db.execute(f"DELETE FROM episodes WHERE content_id IN ({tv_content_ids})")
    db.execute(f"DELETE FROM shorts WHERE content_id IN ({tv_content_ids})")
    db.execute(
        f"""DELETE FROM views
            WHERE content_id IN ({tv_content_ids}) OR COALESCE(channel_name,'')<>''"""
    )
    db.execute(
        f"""DELETE FROM watch_history
            WHERE content_id IN ({tv_content_ids}) OR COALESCE(channel_name,'')<>''"""
    )
    db.execute("DELETE FROM content WHERE type='tv'")


def init_db():
    with get_db() as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS accounts (
                id TEXT PRIMARY KEY,
                provider TEXT,
                phone TEXT,
                subscription_status TEXT DEFAULT 'trial',
                subscription_start TEXT,
                subscription_end TEXT,
                created_at TEXT
            );
            CREATE TABLE IF NOT EXISTS account_identities (
                provider TEXT NOT NULL,
                subject TEXT NOT NULL,
                account_id TEXT NOT NULL,
                created_at TEXT NOT NULL,
                PRIMARY KEY (provider, subject),
                FOREIGN KEY (account_id) REFERENCES accounts(id)
            );
            CREATE TABLE IF NOT EXISTS content (
                id TEXT PRIMARY KEY,
                type TEXT NOT NULL,
                title TEXT NOT NULL,
                year TEXT,
                genre TEXT,
                summary TEXT NOT NULL DEFAULT '',
                language TEXT DEFAULT '',
                poster TEXT,
                video_url TEXT,
                backup_video_url TEXT NOT NULL DEFAULT '',
                premium INTEGER NOT NULL DEFAULT 0,
                quality TEXT DEFAULT '4K',
                active INTEGER DEFAULT 1,
                sort_order INTEGER DEFAULT 0,
                created_at TEXT,
                min_age INTEGER NOT NULL DEFAULT 0,
                original_title TEXT NOT NULL DEFAULT '',
                russian_title TEXT NOT NULL DEFAULT '',
                country TEXT NOT NULL DEFAULT '',
                release_date TEXT NOT NULL DEFAULT '',
                world_premiere TEXT NOT NULL DEFAULT '',
                duration TEXT NOT NULL DEFAULT '',
                director TEXT NOT NULL DEFAULT '',
                writer TEXT NOT NULL DEFAULT '',
                producer TEXT NOT NULL DEFAULT '',
                "operator" TEXT NOT NULL DEFAULT '',
                editor TEXT NOT NULL DEFAULT '',
                "cast" TEXT NOT NULL DEFAULT '',
                screenshots TEXT NOT NULL DEFAULT '',
                backdrop TEXT NOT NULL DEFAULT '',
                download_url TEXT NOT NULL DEFAULT '',
                telegram_download_url TEXT NOT NULL DEFAULT '',
                google_play_url TEXT NOT NULL DEFAULT '',
                app_store_url TEXT NOT NULL DEFAULT '',
                kp_rating TEXT NOT NULL DEFAULT '',
                imdb_rating TEXT NOT NULL DEFAULT '',
                kinochilar_rating TEXT NOT NULL DEFAULT ''
            );
            CREATE TABLE IF NOT EXISTS plans (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                days INTEGER NOT NULL,
                price TEXT NOT NULL,
                active INTEGER DEFAULT 1
            );
            CREATE TABLE IF NOT EXISTS payments (
                id TEXT PRIMARY KEY,
                account_id TEXT,
                plan_id TEXT,
                amount TEXT,
                provider TEXT,
                status TEXT DEFAULT 'pending',
                proof TEXT,
                created_at TEXT
            );
            CREATE TABLE IF NOT EXISTS episodes (
                id TEXT PRIMARY KEY,
                content_id TEXT NOT NULL,
                title TEXT NOT NULL,
                season INTEGER DEFAULT 1,
                episode_number INTEGER DEFAULT 1,
                video_url TEXT,
                backup_video_url TEXT NOT NULL DEFAULT '',
                sort_order INTEGER DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS views (
                id TEXT PRIMARY KEY,
                account_id TEXT,
                content_id TEXT,
                channel_name TEXT,
                viewed_at TEXT
            );
            CREATE TABLE IF NOT EXISTS comments (
                id TEXT PRIMARY KEY,
                account_id TEXT,
                content_id TEXT,
                video_id TEXT DEFAULT '',
                parent_id TEXT,
                text TEXT NOT NULL,
                created_at TEXT
            );
            CREATE TABLE IF NOT EXISTS comment_reactions (
                id TEXT PRIMARY KEY,
                account_key TEXT NOT NULL,
                comment_id TEXT NOT NULL,
                reaction TEXT NOT NULL CHECK (reaction IN ('good','bad')),
                created_at TEXT NOT NULL,
                UNIQUE(account_key, comment_id)
            );
            CREATE TABLE IF NOT EXISTS video_reactions (
                id TEXT PRIMARY KEY,
                account_key TEXT NOT NULL,
                video_id TEXT NOT NULL,
                reaction TEXT NOT NULL,
                created_at TEXT NOT NULL,
                UNIQUE(account_key, video_id)
            );
            CREATE TABLE IF NOT EXISTS content_ratings (
                id TEXT PRIMARY KEY,
                account_key TEXT NOT NULL,
                content_id TEXT NOT NULL,
                rating INTEGER NOT NULL CHECK (rating BETWEEN 1 AND 5),
                created_at TEXT NOT NULL,
                UNIQUE(account_key, content_id)
            );
            CREATE TABLE IF NOT EXISTS shorts (
                id TEXT PRIMARY KEY,
                content_id TEXT NOT NULL,
                start_seconds INTEGER NOT NULL,
                end_seconds INTEGER NOT NULL,
                active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS contact_requests (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                email TEXT NOT NULL DEFAULT '',
                phone TEXT NOT NULL DEFAULT '',
                origin TEXT NOT NULL DEFAULT '',
                location TEXT NOT NULL DEFAULT '',
                message TEXT NOT NULL DEFAULT '',
                consent_at TEXT NOT NULL,
                created_at TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'new'
            );
            CREATE TABLE IF NOT EXISTS favorites (
                id TEXT PRIMARY KEY,
                account_id TEXT NOT NULL,
                content_id TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS watch_history (
                id TEXT PRIMARY KEY,
                account_id TEXT NOT NULL,
                content_id TEXT,
                channel_name TEXT,
                viewed_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS balance_transactions (
                id TEXT PRIMARY KEY,
                account_id TEXT NOT NULL,
                amount TEXT NOT NULL,
                direction TEXT NOT NULL,
                description TEXT,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS bank_payment_events (
                provider_transaction_id TEXT PRIMARY KEY,
                account_id TEXT NOT NULL,
                amount TEXT NOT NULL,
                payment_id TEXT,
                received_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS telegram_bot_updates (
                update_id TEXT PRIMARY KEY,
                received_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS telegram_link_codes (
                code TEXT PRIMARY KEY,
                account_id TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS media_objects (
                path TEXT PRIMARY KEY,
                object_oid OID NOT NULL,
                content_type TEXT NOT NULL,
                byte_size BIGINT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS r2_media_objects (
                path TEXT PRIMARY KEY,
                storage_key TEXT NOT NULL UNIQUE,
                public_url TEXT NOT NULL UNIQUE,
                content_type TEXT NOT NULL,
                byte_size BIGINT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS application_errors (
                id TEXT PRIMARY KEY,
                error_type TEXT NOT NULL,
                level TEXT NOT NULL DEFAULT 'error',
                source TEXT NOT NULL DEFAULT 'server',
                message TEXT NOT NULL,
                details TEXT NOT NULL DEFAULT '',
                path TEXT NOT NULL DEFAULT '',
                resolved INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS video_sync_jobs (
                id TEXT PRIMARY KEY,
                owner_type TEXT NOT NULL,
                owner_id TEXT NOT NULL,
                content_id TEXT NOT NULL,
                title TEXT NOT NULL,
                r2_public_url TEXT NOT NULL,
                storage_key TEXT NOT NULL,
                content_type TEXT NOT NULL,
                byte_size BIGINT NOT NULL,
                bunny_video_id TEXT NOT NULL DEFAULT '',
                bunny_url TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'queued',
                progress INTEGER NOT NULL DEFAULT 0,
                attempts INTEGER NOT NULL DEFAULT 0,
                last_error TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                next_attempt_at TEXT NOT NULL,
                lease_expires_at TEXT NOT NULL DEFAULT '',
                UNIQUE(owner_type,owner_id,r2_public_url)
            );
            CREATE TABLE IF NOT EXISTS app_migrations (
                name TEXT PRIMARY KEY,
                completed_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS app_settings (
                setting_key TEXT PRIMARY KEY,
                setting_value TEXT NOT NULL
            );
        """)
        content_columns = {row["name"] for row in db.execute("PRAGMA table_info(content)").fetchall()}
        if "language" not in content_columns:
            db.execute("ALTER TABLE content ADD COLUMN language TEXT DEFAULT ''")
        if "summary" not in content_columns:
            db.execute("ALTER TABLE content ADD COLUMN summary TEXT NOT NULL DEFAULT ''")
        if "created_at" not in content_columns:
            db.execute("ALTER TABLE content ADD COLUMN created_at TEXT")
        if "min_age" not in content_columns:
            db.execute("ALTER TABLE content ADD COLUMN min_age INTEGER NOT NULL DEFAULT 0")
        for column, definition in {
            "original_title": "TEXT NOT NULL DEFAULT ''",
            "russian_title": "TEXT NOT NULL DEFAULT ''",
            "country": "TEXT NOT NULL DEFAULT ''",
            "release_date": "TEXT NOT NULL DEFAULT ''",
            "world_premiere": "TEXT NOT NULL DEFAULT ''",
            "duration": "TEXT NOT NULL DEFAULT ''",
            "director": "TEXT NOT NULL DEFAULT ''",
            "writer": "TEXT NOT NULL DEFAULT ''",
            "producer": "TEXT NOT NULL DEFAULT ''",
            "operator": "TEXT NOT NULL DEFAULT ''",
            "editor": "TEXT NOT NULL DEFAULT ''",
            "cast": "TEXT NOT NULL DEFAULT ''",
            "screenshots": "TEXT NOT NULL DEFAULT ''",
            "backdrop": "TEXT NOT NULL DEFAULT ''",
            "download_url": "TEXT NOT NULL DEFAULT ''",
            "telegram_download_url": "TEXT NOT NULL DEFAULT ''",
            "google_play_url": "TEXT NOT NULL DEFAULT ''",
            "app_store_url": "TEXT NOT NULL DEFAULT ''",
            "kp_rating": "TEXT NOT NULL DEFAULT ''",
            "imdb_rating": "TEXT NOT NULL DEFAULT ''",
            "kinochilar_rating": "TEXT NOT NULL DEFAULT ''",
            "premium": "INTEGER NOT NULL DEFAULT 0",
            "backup_video_url": "TEXT NOT NULL DEFAULT ''",
        }.items():
            if column not in content_columns:
                column_name = f'"{column}"' if column in {"cast", "operator"} else column
                db.execute(f"ALTER TABLE content ADD COLUMN {column_name} {definition}")
                content_columns.add(column)
        application_error_columns = {
            row["name"] for row in db.execute("PRAGMA table_info(application_errors)").fetchall()
        }
        for column, definition in {
            "error_type": "TEXT NOT NULL DEFAULT ''",
            "level": "TEXT NOT NULL DEFAULT 'error'",
            "details": "TEXT NOT NULL DEFAULT ''",
            "path": "TEXT NOT NULL DEFAULT ''",
            "resolved": "INTEGER NOT NULL DEFAULT 0",
        }.items():
            if column not in application_error_columns:
                db.execute(f"ALTER TABLE application_errors ADD COLUMN {column} {definition}")
        episode_columns = {
            row["name"] for row in db.execute("PRAGMA table_info(episodes)").fetchall()
        }
        if "backup_video_url" not in episode_columns:
            db.execute("ALTER TABLE episodes ADD COLUMN backup_video_url TEXT NOT NULL DEFAULT ''")
        db.execute(
            "CREATE INDEX IF NOT EXISTS idx_content_ratings_content ON content_ratings(content_id)"
        )
        db.execute(
            "CREATE INDEX IF NOT EXISTS idx_shorts_active_order ON shorts(active, created_at)"
        )
        db.execute(
            "CREATE INDEX IF NOT EXISTS idx_content_catalog ON content(type, active, sort_order)"
        )
        db.execute(
            "CREATE INDEX IF NOT EXISTS idx_views_content_viewed ON views(content_id, viewed_at)"
        )
        db.execute(
            "CREATE INDEX IF NOT EXISTS idx_comments_content_created ON comments(content_id, created_at)"
        )
        db.execute(
            "CREATE INDEX IF NOT EXISTS idx_comment_reactions_comment ON comment_reactions(comment_id)"
        )
        db.execute(
            "CREATE INDEX IF NOT EXISTS idx_episodes_content_sort ON episodes(content_id, season, episode_number)"
        )
        db.execute(
            "CREATE INDEX IF NOT EXISTS idx_video_sync_jobs_queue "
            "ON video_sync_jobs(status,next_attempt_at,created_at)"
        )
        db.execute(
            "CREATE INDEX IF NOT EXISTS idx_video_sync_jobs_owner_updated "
            "ON video_sync_jobs(owner_type,owner_id,updated_at DESC)"
        )
        comment_columns = {row["name"] for row in db.execute("PRAGMA table_info(comments)").fetchall()}
        if "video_id" not in comment_columns:
            db.execute("ALTER TABLE comments ADD COLUMN video_id TEXT DEFAULT ''")
        if "parent_id" not in comment_columns:
            db.execute("ALTER TABLE comments ADD COLUMN parent_id TEXT")
        db.execute("UPDATE comments SET video_id=content_id WHERE video_id='' OR video_id IS NULL")
        db.execute(
            "CREATE INDEX IF NOT EXISTS idx_comments_parent_created ON comments(parent_id, created_at)"
        )
        purge_live_tv_content(db)

        count = db.execute("SELECT COUNT(*) FROM plans").fetchone()[0]
        if not count:
            for plan_id, name, days, price in [
                ("trial", "7 kunlik tekin", 7, "0"),
                ("15day", "15 kunlik", 15, "49000"),
                ("1month", "1 oylik", 30, "99000"),
                ("3month", "3 oylik", 90, "249000"),
                ("6month", "6 oylik", 180, "449000"),
                ("12month", "12 oylik", 365, "799000"),
            ]:
                db.execute(
                    "INSERT INTO plans (id,name,days,price,active) VALUES (?,?,?,?,?)",
                    (plan_id, name, days, price, 1),
                )

        db.execute("UPDATE plans SET active=0 WHERE id IN ('15day','6month')")

        db.execute("UPDATE plans SET price='99000' WHERE id='1month' AND price IN ('9.99','4.99','')")
        db.execute("UPDATE plans SET price='249000' WHERE id='3month' AND price IN ('24.99','9.99','')")
        db.execute("UPDATE plans SET price='799000' WHERE id='12month' AND price IN ('79.99','29.99','')")


CATALOG = [
    {"title": "John Wick", "year": "2014", "genre": "Jangari", "seed": "johnwick"},
    {"title": "Interstellar", "year": "2014", "genre": "Fantastika", "seed": "interstellar"},
    {"title": "Dune", "year": "2021", "genre": "Fantastika", "seed": "dune"},
    {"title": "Fight Club", "year": "1999", "genre": "Drama", "seed": "fightclub"},
    {"title": "Avengers", "year": "2012", "genre": "Jangari", "seed": "avengers"},
    {"title": "Spider-Man", "year": "2021", "genre": "Jangari", "seed": "spiderman"},
    {"title": "Avatar", "year": "2009", "genre": "Fantastika", "seed": "avatar"},
    {"title": "Joker", "year": "2019", "genre": "Drama", "seed": "joker"},
]

ANIME = [
    {"title": "Naruto", "genre": "Anime", "seed": "naruto"},
    {"title": "One Piece", "genre": "Anime", "seed": "onepiece"},
    {"title": "Attack on Titan", "genre": "Anime", "seed": "aot"},
    {"title": "Demon Slayer", "genre": "Anime", "seed": "demonslayer"},
    {"title": "Jujutsu Kaisen", "genre": "Anime", "seed": "jujutsu"},
]

migrate_legacy_database_to_data_dir()
init_db()


def ensure_account_columns():
    with get_db() as db:
        account_columns = {row["name"] for row in db.execute("PRAGMA table_info(accounts)").fetchall()}
        if "public_id" not in account_columns:
            db.execute("ALTER TABLE accounts ADD COLUMN public_id TEXT")
        if "password_hash" not in account_columns:
            db.execute("ALTER TABLE accounts ADD COLUMN password_hash TEXT")
        if "balance" not in account_columns:
            db.execute("ALTER TABLE accounts ADD COLUMN balance TEXT DEFAULT '0'")
        if "display_name" not in account_columns:
            db.execute("ALTER TABLE accounts ADD COLUMN display_name TEXT")
        if "avatar" not in account_columns:
            db.execute("ALTER TABLE accounts ADD COLUMN avatar TEXT")
        db.execute("UPDATE accounts SET balance='0' WHERE balance IS NULL")
        for account in db.execute("SELECT id FROM accounts WHERE public_id IS NULL OR public_id=''").fetchall():
            db.execute(
                "UPDATE accounts SET public_id=? WHERE id=?",
                (create_unique_public_id(db), account["id"]),
            )
        payment_columns = {row["name"] for row in db.execute("PRAGMA table_info(payments)").fetchall()}
        if "transaction_id" not in payment_columns:
            db.execute("ALTER TABLE payments ADD COLUMN transaction_id TEXT")
        if "paid_at" not in payment_columns:
            db.execute("ALTER TABLE payments ADD COLUMN paid_at TEXT")
        db.execute(
            """CREATE UNIQUE INDEX IF NOT EXISTS idx_payments_transaction_id
               ON payments(transaction_id)"""
        )


ensure_account_columns()


def migrate_sqlite_data_to_postgres():
    if not DATABASE_URL:
        return
    sqlite_file = next(
        (
            candidate
            for candidate in (DB_FILE, PROJECT_ROOT / "zenvio.db")
            if candidate.is_file()
        ),
        None,
    )
    if sqlite_file is None:
        return

    tables = (
        "accounts", "content", "plans", "payments", "account_identities",
        "episodes", "views", "comments", "comment_reactions",
        "video_reactions", "content_ratings",
        "shorts", "contact_requests", "favorites", "watch_history",
        "balance_transactions", "bank_payment_events", "telegram_bot_updates",
        "telegram_link_codes",
    )
    imported_media = 0
    missing_media = 0
    with closing(sqlite3.connect(sqlite_file)) as source, get_db() as destination:
        source.row_factory = sqlite3.Row
        marker = destination.execute(
            """INSERT INTO app_migrations (name,completed_at) VALUES (?,?)
               ON CONFLICT(name) DO NOTHING""",
            ("sqlite-to-postgres-v1", datetime.utcnow().isoformat()),
        )
        if marker.rowcount == 0:
            return

        existing_data = any(
            destination.execute(
                f'SELECT EXISTS(SELECT 1 FROM "{table}" LIMIT 1)'
            ).fetchone()[0]
            for table in ("accounts", "content", "payments", "episodes", "contact_requests")
        )
        if existing_data:
            app.logger.info("Skipped SQLite import because PostgreSQL already contains application data.")
            return

        available_tables = {
            row["name"]
            for row in source.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        for table in tables:
            if table not in available_tables:
                continue
            source_cursor = source.execute(f'SELECT * FROM "{table}"')
            columns = [column[0] for column in source_cursor.description]
            quoted_columns = ",".join(
                '"' + column.replace('"', '""') + '"'
                for column in columns
            )
            placeholders = ",".join("?" for _ in columns)
            statement = (
                f'INSERT INTO "{table}" ({quoted_columns}) VALUES ({placeholders}) '
                "ON CONFLICT DO NOTHING"
            )
            while True:
                rows = source_cursor.fetchmany(500)
                if not rows:
                    break
                destination.executemany(statement, [tuple(row) for row in rows])

        references = (
            ("content", "poster", "id"),
            ("content", "video_url", "id"),
            ("episodes", "video_url", "id"),
            ("accounts", "avatar", "id"),
            ("payments", "proof", "id"),
        )
        stored_paths = {}
        for table, column, row_id in references:
            if table not in available_tables:
                continue
            for row in source.execute(
                f'SELECT "{row_id}","{column}" FROM "{table}"'
            ):
                media_url = row[column]
                if not isinstance(media_url, str):
                    continue
                if media_url.startswith("/media/"):
                    relative_path = media_url[len("/media/"):]
                    storage_roots = (
                        MEDIA_UPLOAD_DIR.resolve(),
                        (PROJECT_ROOT / "static" / "uploads" / "content").resolve(),
                    )
                elif media_url.startswith("/static/uploads/content/"):
                    relative_path = media_url[len("/static/uploads/content/"):]
                    storage_roots = (
                        (PROJECT_ROOT / "static" / "uploads" / "content").resolve(),
                        MEDIA_UPLOAD_DIR.resolve(),
                    )
                elif media_url.startswith("/static/uploads/avatars/"):
                    relative_path = media_url[len("/static/uploads/"):]
                    storage_roots = ((PROJECT_ROOT / "static" / "uploads").resolve(),)
                elif media_url.startswith("/static/uploads/payments/"):
                    relative_path = media_url[len("/static/uploads/"):]
                    storage_roots = ((PROJECT_ROOT / "static" / "uploads").resolve(),)
                else:
                    continue

                relative = Path(relative_path)
                if relative.is_absolute() or ".." in relative.parts:
                    missing_media += 1
                    continue
                public_url = stored_paths.get(relative_path)
                if public_url is None:
                    media_file = None
                    for root in storage_roots:
                        candidate = (root / relative).resolve()
                        try:
                            candidate.relative_to(root)
                        except ValueError:
                            continue
                        if candidate.is_file():
                            media_file = candidate
                            break
                    if media_file is None:
                        missing_media += 1
                        continue
                    with media_file.open("rb") as stream:
                        public_url = save_r2_media(
                            destination,
                            relative_path,
                            stream,
                            media_file.stat().st_size,
                            mimetypes.guess_type(media_file.name)[0] or "application/octet-stream",
                        )
                    stored_paths[relative_path] = public_url
                    imported_media += 1

                if media_url != public_url:
                    destination.execute(
                        f'UPDATE "{table}" SET "{column}"=? WHERE "{row_id}"=?',
                        (public_url, row[row_id]),
                    )

    app.logger.info(
        "SQLite to PostgreSQL migration complete: %s media files copied, %s missing.",
        imported_media,
        missing_media,
    )


migrate_sqlite_data_to_postgres()


def get_or_create_account(provider="", phone=""):
    account_id = session.get("account_id")
    with get_db() as db:
        account = db.execute("SELECT * FROM accounts WHERE id=?", (account_id,)).fetchone() if account_id else None
        if not account:
            account_id = str(uuid.uuid4())
            now = datetime.utcnow()
            trial_days = int(get_settings().get("trial_days", 7) or 7)
            end = now + timedelta(days=trial_days)
            db.execute(
                "INSERT INTO accounts (id,public_id,provider,phone,subscription_status,subscription_start,subscription_end,created_at) VALUES (?,?,?,?,?,?,?,?)",
                (account_id, create_unique_public_id(db), provider, phone, "trial",
                 now.isoformat(), end.isoformat(), now.isoformat()),
            )
            session["account_id"] = account_id
            account = db.execute("SELECT * FROM accounts WHERE id=?", (account_id,)).fetchone()
    return account


def account_for_identity(provider, subject, display_name="", link_account_id=None):
    with get_db() as db:
        identity = db.execute(
            """SELECT a.* FROM account_identities i
               JOIN accounts a ON a.id=i.account_id
               WHERE i.provider=? AND i.subject=?""",
            (provider, subject),
        ).fetchone()
        if identity:
            if display_name and not identity["display_name"]:
                db.execute(
                    "UPDATE accounts SET display_name=? WHERE id=?",
                    (display_name[:80], identity["id"]),
                )
                identity = db.execute("SELECT * FROM accounts WHERE id=?", (identity["id"],)).fetchone()
            return identity

        account = db.execute("SELECT * FROM accounts WHERE id=?", (link_account_id,)).fetchone() if link_account_id else None
        if account:
            account_id = account["id"]
            db.execute(
                """UPDATE accounts SET provider=?,
                   display_name=COALESCE(NULLIF(display_name,''),NULLIF(?,'')) WHERE id=?""",
                (provider, display_name[:80], account_id),
            )
        else:
            account_id = str(uuid.uuid4())
            now = datetime.utcnow()
            trial_days = int(get_settings().get("trial_days", 7) or 7)
            end = now + timedelta(days=trial_days)
            db.execute(
                """INSERT INTO accounts
                   (id,public_id,provider,subscription_status,subscription_start,subscription_end,
                    created_at,display_name)
                   VALUES (?,?,?,?,?,?,?,?)""",
                (account_id, create_unique_public_id(db), provider, "trial",
                 now.isoformat(), end.isoformat(), now.isoformat(), display_name[:80] or None),
            )
        db.execute(
            "INSERT INTO account_identities (provider,subject,account_id,created_at) VALUES (?,?,?,?)",
            (provider, subject, account_id, datetime.utcnow().isoformat()),
        )
        return db.execute("SELECT * FROM accounts WHERE id=?", (account_id,)).fetchone()


def claim_guest_comments(db, guest_comment_key, account_id):
    if guest_comment_key and account_id and str(guest_comment_key) != str(account_id):
        db.execute(
            "UPDATE comments SET account_id=? WHERE account_id=?",
            (str(account_id), str(guest_comment_key)),
        )


def begin_provider_login(provider):
    state = secrets.token_urlsafe(32)
    session[f"{provider}_oauth_state"] = state
    session[f"{provider}_link_account_id"] = (
        session.get("account_id") if session.get("authenticated") else None
    )
    return state


def complete_provider_login(provider, subject, display_name="", picture_url=""):
    state_key = {"Google": "google", "iCloud": "apple"}.get(
        provider, provider.casefold()
    )
    guest_comment_key = session.get("guest_comment_key")
    link_account_id = session.pop(f"{state_key}_link_account_id", None)
    account = account_for_identity(
        provider, subject, display_name, link_account_id=link_account_id
    )
    account_id = account["id"]
    current_avatar = str(account["avatar"] or "").strip()
    google_avatar = google_profile_picture_url(current_avatar)
    if picture_url and (not current_avatar or google_avatar):
        with get_db() as db:
            if google_avatar:
                db.execute(
                    "UPDATE accounts SET avatar=? WHERE id=? AND avatar=?",
                    (picture_url, account_id, current_avatar),
                )
            else:
                db.execute(
                    "UPDATE accounts SET avatar=? WHERE id=? AND (avatar IS NULL OR avatar='')",
                    (picture_url, account_id),
                )
    with get_db() as db:
        claim_guest_comments(db, guest_comment_key, account_id)
    session.clear()
    session["authenticated"] = True
    session["account_id"] = account_id
    session["provider"] = provider


def provider_error(code):
    session["auth_error"] = code
    return redirect(url_for("home"))


def google_profile_picture_url(value):
    picture_url = str(value or "").strip()
    parsed = urlparse(picture_url)
    hostname = (parsed.hostname or "").lower()
    if (
        parsed.scheme != "https"
        or not parsed.path
        or not (
            hostname == "googleusercontent.com"
            or hostname.endswith(".googleusercontent.com")
        )
    ):
        return ""
    return picture_url[:2048]


def post_form_json(url, data):
    body = urlencode(data).encode("utf-8")
    request_object = Request(
        url,
        data=body,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    with urlopen(request_object, timeout=15) as response:
        return json.loads(response.read().decode("utf-8"))


def get_json(url, headers=None):
    request_object = Request(url, headers=headers or {})
    with urlopen(request_object, timeout=15) as response:
        return json.loads(response.read().decode("utf-8"))


def oauth_callback_uri(provider):
    configured = os.environ.get(f"{provider.upper()}_REDIRECT_URI")
    if configured:
        return configured
    endpoint = "google_callback" if provider == "google" else "apple_callback"
    return url_for(endpoint, _external=True)


def create_apple_client_secret():
    private_key = os.environ.get("APPLE_PRIVATE_KEY", "").replace("\\n", "\n")
    private_key_path = os.environ.get("APPLE_PRIVATE_KEY_PATH")
    required = ("APPLE_SERVICE_ID", "APPLE_TEAM_ID", "APPLE_KEY_ID")
    if not all(os.environ.get(key) for key in required):
        return None
    if not private_key and private_key_path:
        private_key = Path(private_key_path).read_text(encoding="utf-8")
    if not private_key:
        return None
    now = int(time.time())
    return jwt.encode(
        {
            "iss": os.environ["APPLE_TEAM_ID"],
            "iat": now,
            "exp": now + 300,
            "aud": "https://appleid.apple.com",
            "sub": os.environ["APPLE_SERVICE_ID"],
        },
        private_key,
        algorithm="ES256",
        headers={"kid": os.environ["APPLE_KEY_ID"]},
    )


@app.get("/google2454a9a8a8be55ce.html")
def google_site_verification_file():
    return send_from_directory(app.static_folder, "google2454a9a8a8be55ce.html")


@app.get("/robots.txt")
def robots():
    response = Response(
        "User-agent: *\n"
        "Allow: /\n"
        "Disallow: /admin\n"
        "Disallow: /upload\n"
        "Sitemap: https://kinoonuz.uz/sitemap.xml\n",
        mimetype="text/plain",
    )
    response.headers["Cache-Control"] = "public, max-age=3600"
    return response


@app.get("/sitemap.xml")
def sitemap():
    urls = ["https://kinoonuz.uz/"]
    try:
        with get_db() as db:
            rows = db.execute("SELECT id FROM content").fetchall()
            
        for row in rows:
            try:
                cid = row["id"]
            except Exception:
                cid = row[0]
            urls.append(f"https://kinoonuz.uz/watch/{cid}")
    except Exception as e:
        pass
    items = "".join(f"<url><loc>{u}</loc></url>" for u in urls)
    xml = '<?xml version="1.0" encoding="UTF-8"?>'
    xml += '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
    xml += items + "</urlset>"
    return Response(xml, mimetype="application/xml")
        


@app.get("/llms.txt")
def llms_txt():
    response = Response(
        "# KINOON\n\n"
        "> O‘zbek tilidagi kino, serial va anime katalogi.\n\n"
        "## Asosiy manbalar\n\n"
        "- [KINOON bosh sahifasi](https://kinoonuz.uz/): ochiq katalog va sayt bo‘limlari.\n"
        "- [Sayt xaritasi](https://kinoonuz.uz/sitemap.xml): indekslash uchun ommaviy sahifalar.\n",
        mimetype="text/plain",
    )
    response.headers["Cache-Control"] = "public, max-age=3600"
    return response


@app.get("/.well-known/ard.json")
@app.get("/.well-known/ai-catalog.json")
def agent_resource_discovery():
    response = jsonify({
        "specVersion": "1.0",
        "host": {
            "displayName": "KINOON",
            "identifier": "https://kinoonuz.uz/",
        },
        "entries": [{
            "@context": "https://agenticresourcediscovery.org/context/v1",
            "identifier": "urn:air:kinoonuz.uz:resource:llms",
            "displayName": "KINOON public site guide",
            "type": "text/plain",
            "url": "https://kinoonuz.uz/llms.txt",
            "description": "Machine-readable guide to KINOON's public movie, series, and anime catalog.",
            "representativeQueries": [
                "What can I find on KINOON?",
                "Where can I browse movies, series, and anime on KINOON?",
            ],
        }],
    })
    response.headers["Content-Type"] = "application/ai-catalog+json; charset=utf-8"
    response.headers["Cache-Control"] = "public, max-age=3600"
    return response


@app.get("/")
def home():
    authenticated = session.get("authenticated", False)
    auth_error = session.pop("auth_error", "")
    return _cached_home(get_catalog_revision(), authenticated, auth_error, str(DB_FILE))


@app.get("/health")
def health_check():
    try:
        with get_db() as db:
            db.execute("SELECT 1")
    except DATABASE_ERROR_TYPES:
        app.logger.exception("Health check failed")
        return jsonify({"status": "unhealthy"}), 503
    response = jsonify({"status": "ok"})
    response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/watch/<content_id>")
def watch_route(content_id):
    content_id = str(content_id).strip()
    if not content_id:
        return redirect("/")
    return redirect(f"/#watch/{quote(content_id, safe='')}")


@lru_cache(maxsize=16)
def _cached_home(revision, authenticated, auth_error, database_file):
    del database_file
    settings = get_settings()
    now = datetime.utcnow()
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
    week_start = (now - timedelta(days=7)).isoformat()
    month_start = (now - timedelta(days=30)).isoformat()
    with get_db() as db:
        movies = [dict(row) for row in db.execute(
            "SELECT * FROM content WHERE type='movie' AND active=1 ORDER BY sort_order,title"
        ).fetchall()]
        anime = [dict(row) for row in db.execute(
            "SELECT * FROM content WHERE type='anime' AND active=1 ORDER BY sort_order,title"
        ).fetchall()]
        anime_episode_summaries = {}
        for row in db.execute("""
            SELECT e.id,e.content_id,e.title,e.season,e.episode_number,
                   COALESCE(NULLIF(e.video_url,''),NULLIF(e.backup_video_url,''),'') AS video_url,
                   (SELECT j.status FROM video_sync_jobs j
                    WHERE j.owner_type='episode' AND j.owner_id=e.id
                    ORDER BY j.updated_at DESC LIMIT 1) AS sync_status
            FROM episodes e
            JOIN content c ON c.id=e.content_id
            WHERE c.type='anime' AND c.active=1
            ORDER BY e.content_id,e.season,e.episode_number,e.sort_order,e.id
        """).fetchall():
            summary = anime_episode_summaries.setdefault(
                row["content_id"], {"count": 0, "episodes": []}
            )
            summary["count"] += 1
            if len(summary["episodes"]) < 4:
                episode_video_url = row["video_url"]
                if (
                    r2_video_sync_is_pending(episode_video_url, row["sync_status"])
                ):
                    episode_video_url = ""
                summary["episodes"].append({
                    "title": row["title"],
                    "season": row["season"] or 1,
                    "episode_number": row["episode_number"] or 1,
                    "has_video": bool(episode_video_url),
                })
        content_metrics = db.execute("""
            WITH view_counts AS (
                SELECT v.content_id, COUNT(*) AS total,
                       SUM(CASE WHEN v.viewed_at>=? THEN 1 ELSE 0 END) AS today,
                       SUM(CASE WHEN v.viewed_at>=? THEN 1 ELSE 0 END) AS week,
                       SUM(CASE WHEN v.viewed_at>=? THEN 1 ELSE 0 END) AS month
                FROM views v
                JOIN content viewed_content ON viewed_content.id=v.content_id
                WHERE viewed_content.active=1
                  AND viewed_content.type IN ('movie','serial','anime')
                GROUP BY v.content_id
            ),
            rating_counts AS (
                SELECT content_id, COUNT(*) AS rating_count, AVG(rating) AS rating_average
                FROM content_ratings GROUP BY content_id
            ),
            comment_counts AS (
                SELECT content_id, COUNT(*) AS total
                FROM comments
                WHERE content_id IS NOT NULL AND content_id!=''
                GROUP BY content_id
            ),
            good_likes_counts AS (
                SELECT video_id, COUNT(*) AS total
                FROM video_reactions
                WHERE reaction='good'
                GROUP BY video_id
            )
            SELECT c.id AS content_id,
                   COALESCE(v.total,0) AS views_total,
                   COALESCE(v.today,0) AS views_today,
                   COALESCE(v.week,0) AS views_week,
                   COALESCE(v.month,0) AS views_month,
                   COALESCE(r.rating_count,0) AS rating_count,
                   r.rating_average AS rating_average,
                   COALESCE(cm.total,0) AS comments_total,
                   COALESCE(l.total,0) AS good_likes_total
            FROM content c
            LEFT JOIN view_counts v ON v.content_id=c.id
            LEFT JOIN rating_counts r ON r.content_id=c.id
            LEFT JOIN comment_counts cm ON cm.content_id=c.id
            LEFT JOIN good_likes_counts l ON l.video_id=c.id
            WHERE c.active=1 AND c.type IN ('movie','serial','anime')
        """, (today_start, week_start, month_start)).fetchall()
        view_counts = {
            row["content_id"]: {
                "total": row["views_total"],
                "today": row["views_today"],
                "week": row["views_week"],
                "month": row["views_month"],
            }
            for row in content_metrics
        }
        rating_counts = {
            row["content_id"]: {
                "rating_count": row["rating_count"],
                "rating_average": row["rating_average"],
            }
            for row in content_metrics
        }
        comment_counts = {
            row["content_id"]: row["comments_total"]
            for row in content_metrics
        }
        good_likes_counts = {
            row["content_id"]: row["good_likes_total"]
            for row in content_metrics
        }
        serials = [dict(row) for row in db.execute(
            "SELECT * FROM content WHERE type='serial' AND active=1 ORDER BY sort_order,title"
        ).fetchall()]
        content_sync_statuses = {
            row["owner_id"]: row["status"]
            for row in db.execute(
                """SELECT owner_id,status FROM (
                       SELECT owner_id,status,
                              ROW_NUMBER() OVER (
                                  PARTITION BY owner_id ORDER BY updated_at DESC
                              ) AS job_rank
                       FROM video_sync_jobs WHERE owner_type='content'
                   ) WHERE job_rank=1"""
            ).fetchall()
        }
    for item in anime:
        summary = anime_episode_summaries.get(item["id"], {"count": 0, "episodes": []})
        item["episode_count"] = summary["count"]
        item["episodes_preview"] = summary["episodes"]
    movie_language_sections = [
        {
            "code": code,
            "label": label,
            "items": [
                item for item in movies
                if movie_language_code(item.get("language") or item.get("genre")) == code
            ],
        }
        for code, label in MOVIE_LANGUAGE_LABELS.items()
    ]
    uncategorized_movies = [
        item for item in movies
        if not movie_language_code(item.get("language") or item.get("genre"))
    ]
    catalog_items = movies + serials + anime
    for item in catalog_items:
        sync_status = content_sync_statuses.get(item["id"])
        pending_transcode = r2_video_sync_is_pending(
            item.get("video_url") or item.get("backup_video_url"),
            sync_status,
        )
        if pending_transcode:
            item["video_url"] = ""
        if (
            not item.get("video_url")
            and item.get("backup_video_url")
            and not pending_transcode
        ):
            item["video_url"] = item["backup_video_url"]
        views = view_counts.get(item["id"], {})
        rating = rating_counts.get(item["id"], {})
        item["views_count"] = views.get("total", 0)
        item["views_today"] = views.get("today", 0)
        item["views_week"] = views.get("week", 0)
        item["views_month"] = views.get("month", 0)
        item["good_likes_count"] = good_likes_counts.get(item["id"], 0)
        item["rating_count"] = rating.get("rating_count", 0)
        item["rating_average"] = round(rating.get("rating_average") or 0, 1)
        item["comments_count"] = comment_counts.get(item["id"], 0)
        item["download_managed"] = any(
            (isinstance(url, str) and url.startswith("/media/") and not url.startswith("//"))
            or is_r2_video_url(url)
            for url in (
                item.get("download_url"),
                item.get("backup_video_url"),
                item.get("video_url"),
            )
        )
    preferred_order = {
        str(content_id): index
        for index, content_id in enumerate(settings.get("featured_content_ids", []))
    }
    homepage_media = sorted(
        movies + serials + anime,
        key=lambda item: (
            0 if item["id"] in preferred_order else 1,
            preferred_order.get(item["id"], 0),
            -view_counts.get(item["id"], {}).get("total", 0),
            item.get("type") or "",
            item.get("sort_order") or 0,
            item.get("title") or "",
        ),
    )[:8]
    return render_template(
        "index.html",
        authenticated=authenticated,
        copyright_notice=settings.get("copyright_notice", DEFAULT_SETTINGS["copyright_notice"]),
        copyright_about=settings.get("copyright_about", DEFAULT_SETTINGS["copyright_about"]),
        copyright_policy=settings.get("copyright_policy", DEFAULT_SETTINGS["copyright_policy"]),
        copyright_disclaimer=settings.get("copyright_disclaimer", DEFAULT_SETTINGS["copyright_disclaimer"]),
        copyright_dmca=settings.get("copyright_dmca", DEFAULT_SETTINGS["copyright_dmca"]),
        telegram_link=(
            settings.get("telegram_link")
            or (
                f"https://t.me/{TELEGRAM_BOT_USERNAME}"
                if TELEGRAM_BOT_USERNAME else DEFAULT_SETTINGS["telegram_link"]
            )
        ),
        auth_error=auth_error,
        homepage_media=homepage_media,
        carousel_interval=settings.get("carousel_interval_seconds", 2),
        catalog=movies,
        movie_language_sections=movie_language_sections,
        uncategorized_movies=uncategorized_movies,
        anime=anime,
        serials=serials,
        search_items=catalog_items,
        social_links=configured_social_links(settings),
        contact_email=settings.get("contact_email", ""),
        google_site_verification=os.environ.get("GOOGLE_SITE_VERIFICATION", "").strip(),
        media_origin=R2_PUBLIC_ORIGIN,
    )


@app.get("/admin/")
def admin_trailing_slash():
    return redirect(url_for("admin"), code=308)


@app.get("/admin")
def admin():
    if not session.get("admin_authenticated"):
        return render_template("admin_login.html")
    return _cached_admin(get_catalog_revision(), str(DB_FILE))


@lru_cache(maxsize=4)
def _cached_admin(revision, database_file):
    del database_file
    del revision
    settings = get_settings()
    with get_db() as db:
        content = [dict(row) for row in db.execute(
            "SELECT * FROM content ORDER BY type,sort_order,title"
        ).fetchall()]
        premiere_ids = settings.get("featured_content_ids", [])
        episode_rows = [dict(row) for row in db.execute(
            """SELECT e.*, c.title AS content_title, c.type AS content_type,
                      c.active AS content_active, c.poster AS content_poster,
                      c.min_age AS content_min_age, c.quality AS content_quality
               FROM episodes e
               LEFT JOIN content c ON c.id=e.content_id
               ORDER BY c.title,e.season,e.episode_number,e.sort_order"""
        ).fetchall()]
        sync_jobs = [dict(row) for row in db.execute(
            """SELECT id,owner_type,owner_id,status,progress,attempts,last_error
               FROM (
                   SELECT id,owner_type,owner_id,status,progress,attempts,last_error,
                          ROW_NUMBER() OVER (
                              PARTITION BY owner_type,owner_id ORDER BY updated_at DESC
                          ) AS job_rank
                   FROM video_sync_jobs WHERE status!='superseded'
               ) WHERE job_rank=1"""
        ).fetchall()]
        short_rows = [dict(row) for row in db.execute(
            """SELECT s.*, c.title AS content_title FROM shorts s
               JOIN content c ON c.id=s.content_id
               ORDER BY s.created_at DESC"""
        ).fetchall()]
        comment_rows = [dict(row) for row in db.execute(
            """SELECT cm.*, c.title AS content_title FROM comments cm
               LEFT JOIN content c ON c.id=cm.content_id
               ORDER BY cm.created_at DESC"""
        ).fetchall()]
        contact_rows = [dict(row) for row in db.execute(
            "SELECT * FROM contact_requests ORDER BY created_at DESC"
        ).fetchall()]
        stats = dict(db.execute(
            """SELECT
                   COUNT(CASE WHEN type='movie' AND active=1 THEN 1 END) AS movies,
                   COUNT(CASE WHEN type='serial' AND active=1 THEN 1 END) AS serials,
                   COUNT(CASE WHEN type='anime' AND active=1 THEN 1 END) AS anime,
                   (SELECT COUNT(*) FROM views) AS views,
                   (SELECT COUNT(*) FROM comments) AS comments
               FROM content"""
        ).fetchone())
        top_views = [dict(row) for row in db.execute(
            """SELECT COALESCE(c.title,'Nomalum') AS name, COUNT(*) AS total
               FROM views v LEFT JOIN content c ON c.id=v.content_id
               WHERE c.id IS NOT NULL AND c.type IN ('movie','serial','anime')
               GROUP BY name ORDER BY total DESC LIMIT 10"""
        ).fetchall()]
        least_views = [dict(row) for row in db.execute(
            """SELECT COALESCE(c.title,'Nomalum') AS name, COUNT(*) AS total
               FROM views v LEFT JOIN content c ON c.id=v.content_id
               WHERE c.id IS NOT NULL AND c.type IN ('movie','serial','anime')
               GROUP BY name ORDER BY total ASC LIMIT 10"""
        ).fetchall()]
        daily_views = [dict(row) for row in db.execute(
            """SELECT substr(viewed_at,1,10) AS day, COUNT(*) AS total
               FROM views
               WHERE viewed_at >= ?
               GROUP BY substr(viewed_at,1,10)
               ORDER BY day""",
            ((datetime.utcnow() - timedelta(days=6)).isoformat(),),
        ).fetchall()]

        language_labels = list(MOVIE_LANGUAGE_LABELS.items())
        language_values = ",".join("(?,?)" for _ in language_labels)
        language_counts = {
            row["code"]: dict(row)
            for row in db.execute(
                f"""WITH language_labels(code,label) AS (VALUES {language_values})
                    SELECT labels.code,
                           COUNT(CASE WHEN c.type='movie' THEN 1 END) AS movie,
                           COUNT(CASE WHEN c.type='serial' THEN 1 END) AS serial,
                           COUNT(CASE WHEN c.type='anime' THEN 1 END) AS anime
                    FROM language_labels labels
                    LEFT JOIN content c
                      ON c.active=1
                     AND c.type IN ('movie','serial','anime')
                     AND (c.language=labels.code
                          OR c.genre LIKE '%' || labels.label || '%')
                    GROUP BY labels.code""",
                tuple(value for pair in language_labels for value in pair),
            ).fetchall()
        }
        catalog_language_stats = [
            {
                "code": code,
                "label": label,
                "movie": language_counts.get(code, {}).get("movie", 0),
                "serial": language_counts.get(code, {}).get("serial", 0),
                "anime": language_counts.get(code, {}).get("anime", 0),
            }
            for code, label in language_labels
        ]

        analytics = {
            "daily_views": daily_views,
            "top_views": top_views,
            "least_views": least_views,
            "catalog_language_stats": catalog_language_stats,
        }
        try:
            application_errors = [dict(row) for row in db.execute(
                """SELECT id,error_type,level,source,message,details,path,resolved,created_at
                   FROM application_errors
                   ORDER BY created_at DESC LIMIT 100"""
            ).fetchall()]
        except Exception:
            application_errors = []
    latest_sync_jobs = {}
    for job in sync_jobs:
        latest_sync_jobs.setdefault((job["owner_type"], job["owner_id"]), job)
    for item in content:
        item["video_sync_job"] = latest_sync_jobs.get(("content", item["id"]))
    for episode in episode_rows:
        episode["video_sync_job"] = latest_sync_jobs.get(("episode", episode["id"]))
    movie_sections = [
        {
            "code": code,
            "label": MOVIE_LANGUAGE_LABELS[code],
            "items": [
                item for item in content
                if item["type"] == "movie"
                and movie_language_code(item.get("language") or item.get("genre")) == code
            ],
        }
        for code in ("tr", "kk", "uz", "en", "ru")
    ]
    movie_sections.append({
        "code": "other",
        "label": "Boshqa / til belgilanmagan",
        "items": [
            item for item in content
            if item["type"] == "movie"
            and not movie_language_code(item.get("language") or item.get("genre"))
        ],
    })
    social_urls, other_social_links = social_links_for_admin(settings)
    telegram_admin_ids = settings.get("telegram_admin_ids", [])
    if isinstance(telegram_admin_ids, str):
        telegram_admin_ids = telegram_admin_ids.replace(",", "\n").splitlines()
    if not isinstance(telegram_admin_ids, (list, tuple, set)):
        telegram_admin_ids = []
    return render_template(
        "admin.html",
        settings=settings,
        telegram_admin_ids_text=", ".join(
            str(item).strip() for item in telegram_admin_ids
            if re.fullmatch(r"[0-9]{1,20}", str(item).strip())
        ),
        telegram_bot_username=(
            TELEGRAM_BOT_USERNAME
            or settings.get("bot_username")
            or DEFAULT_SETTINGS["bot_username"]
        ),
        telegram_bot_link=(
            settings.get("telegram_link")
            or (
                f"https://t.me/{TELEGRAM_BOT_USERNAME}"
                if TELEGRAM_BOT_USERNAME else DEFAULT_SETTINGS["telegram_link"]
            )
        ),
        telegram_webhook_base_url=(
            settings.get("telegram_webhook_base_url") or TELEGRAM_WEBHOOK_BASE_URL
        ),
        telegram_bot_configured=bool(
            os.environ.get("TELEGRAM_BOT_TOKEN") or settings.get("bot_token")
        ),
        telegram_bots=public_telegram_bot_list(settings),
        cloud_storage_enabled=R2_CONFIGURED,
        movie_sections=movie_sections,
        anime=[item for item in content if item["type"] == "anime"],
        serials=[item for item in content if item["type"] == "serial"],
        uploaded_video_items=[
            item for item in content
            if item["type"] in ("movie", "serial", "anime")
            and is_uploaded_video_url(item.get("video_url"))
        ],
        premiere_items=sorted(
            [item for item in content if item["type"] in ("movie", "serial", "anime") and item["active"]],
            key=lambda item: (item.get("year") or "", item.get("title") or ""),
            reverse=True,
        ),
        premiere_ids=premiere_ids,
        content=content,
        episodes=episode_rows,
        shorts=short_rows,
        comments=comment_rows,
        contact_requests=contact_rows,
        social_urls=social_urls,
        social_links_text="\n".join(
            f"{item['name']} | {item['url']}" for item in other_social_links
        ),
        stats=stats,
        top_views=top_views,
        analytics=analytics,
        application_errors=application_errors,
    )


@app.post("/admin/login")
def admin_login():
    data = request.form
    username = data.get("username", "").encode("utf-8")
    if (
        ADMIN_USERNAME
        and hmac.compare_digest(username, ADMIN_USERNAME.encode("utf-8"))
        and verify_admin_password(data.get("password", ""))
    ):
        session.permanent = True
        session["admin_authenticated"] = True
        return redirect(url_for("admin"))
    return render_template("admin_login.html", error="Login yoki parol noto'g'ri")


@app.post("/admin/change-password")
def admin_change_password():
    if not session.get("admin_authenticated"):
        return jsonify({"ok": False, "error": "Admin sessiyasi kerak"}), 403

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        data = request.form
    current_password = data.get("current_password", "")
    new_password = data.get("new_password", "")
    confirm_password = data.get("confirm_password", "")
    if not all(isinstance(value, str) for value in (
        current_password,
        new_password,
        confirm_password,
    )):
        return jsonify({"ok": False, "error": "Parol maydonlari noto‘g‘ri."}), 400
    if not verify_admin_password(current_password):
        return jsonify({"ok": False, "error": "Joriy admin paroli noto‘g‘ri."}), 400
    if len(new_password) < 12:
        return jsonify({"ok": False, "error": "Yangi parol kamida 12 ta belgidan iborat bo‘lsin."}), 400
    if len(new_password) > 256:
        return jsonify({"ok": False, "error": "Yangi parol 256 belgidan oshmasligi kerak."}), 400
    new_password_bytes = new_password.encode("utf-8")
    if not hmac.compare_digest(new_password_bytes, confirm_password.encode("utf-8")):
        return jsonify({"ok": False, "error": "Yangi parollar bir xil emas."}), 400
    if hmac.compare_digest(current_password.encode("utf-8"), new_password_bytes):
        return jsonify({"ok": False, "error": "Yangi parol joriy paroldan farq qilishi kerak."}), 400

    save_admin_password_hash(hash_password(new_password))
    session.clear()
    session.permanent = True
    session["admin_authenticated"] = True
    return jsonify({"ok": True, "message": "Admin paroli muvaffaqiyatli o‘zgartirildi."})


@app.get("/admin/session")
def refresh_admin_session():
    if not session.get("admin_authenticated"):
        return jsonify({"ok": False, "error": "Admin sessiyasi kerak"}), 401
    session.permanent = True
    session.modified = True
    return jsonify({"ok": True})


@app.post("/api/client-errors")
def report_client_error():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"ok": False, "error": "Noto‘g‘ri ma’lumot"}), 400
    message = str(data.get("message", "")).strip()
    if not message:
        return jsonify({"ok": False, "error": "Xatolik matni bo‘sh"}), 400
    record_application_error(
        str(data.get("type", "ClientError"))[:120],
        message[:2000],
        str(data.get("path", request.path))[:500],
        "user" if not session.get("admin_authenticated") else "admin",
        str(data.get("level", "error"))[:20],
        str(data.get("details", ""))[:5000],
    )
    return jsonify({"ok": True})


@app.get("/admin/errors")
def admin_application_errors():
    if not session.get("admin_authenticated"):
        return jsonify({"ok": False, "error": "Admin sessiyasi kerak"}), 403
    try:
        with get_db() as db:
            db.execute(
                """CREATE TABLE IF NOT EXISTS application_errors (
                    id TEXT PRIMARY KEY,
                    error_type TEXT NOT NULL,
                    level TEXT NOT NULL DEFAULT 'error',
                    source TEXT NOT NULL DEFAULT 'server',
                    message TEXT NOT NULL,
                    details TEXT NOT NULL DEFAULT '',
                    path TEXT NOT NULL DEFAULT '',
                    resolved INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                )"""
            )
            rows = db.execute(
                """SELECT id,error_type,level,source,message,details,path,resolved,created_at
                   FROM application_errors
                   ORDER BY created_at DESC LIMIT 200"""
            ).fetchall()
    except Exception as error:
        app.logger.exception("Could not read application errors")
        return jsonify({"ok": False, "error": "Xatoliklar bazasini o‘qib bo‘lmadi."}), 500
    return jsonify({"ok": True, "errors": [dict(row) for row in rows]})


@app.post("/admin/errors/<error_id>/resolve")
def resolve_application_error(error_id):
    if not session.get("admin_authenticated"):
        return jsonify({"ok": False, "error": "Admin sessiyasi kerak"}), 403
    try:
        with get_db() as db:
            result = db.execute(
                "UPDATE application_errors SET resolved=1 WHERE id=?",
                (error_id,),
            )
    except Exception as error:
        app.logger.exception("Could not resolve application error")
        return jsonify({"ok": False, "error": "Xatolik holatini yangilab bo‘lmadi."}), 500
    if result.rowcount != 1:
        return jsonify({"ok": False, "error": "Xatolik topilmadi."}), 404
    return jsonify({"ok": True})


@app.route("/upload", methods=["GET", "POST"])
def video_upload():
    if not session.get("admin_authenticated"):
        return redirect(url_for("admin"))

    if request.method == "GET":
        return render_template("video_upload.html", cloud_storage_enabled=R2_CONFIGURED)

    video = request.files.get("video")
    if not video or not video.filename:
        return render_template("video_upload.html", error="Video tanlanmagan"), 400

    try:
        uploaded_url = save_admin_media_upload(video, "video")
    except CloudStorageError as error:
        return render_template(
            "video_upload.html",
            error=str(error),
            cloud_storage_enabled=R2_CONFIGURED,
        ), 503
    except ValueError as error:
        return render_template(
            "video_upload.html",
            error=str(error),
            cloud_storage_enabled=R2_CONFIGURED,
        ), 400

    return render_template(
        "video_upload.html",
        uploaded_url=uploaded_url,
        cloud_storage_enabled=R2_CONFIGURED,
    )


@app.get("/admin/bunny-video-upload")
def bunny_video_upload():
    if not session.get("admin_authenticated"):
        return redirect(url_for("admin"))
    return render_template("bunny_video_upload.html")


@app.get("/admin/storage-status")
def admin_storage_status():
    if not session.get("admin_authenticated"):
        return jsonify({"error": "Admin sifatida tizimga kiring"}), 401
    return jsonify({
        "ok": True,
        "r2": {
            "configured": R2_CONFIGURED,
            "accountIdFormatValid": R2_ACCOUNT_ID_FORMAT_VALID,
            "bucketConfigured": bool(R2_BUCKET_NAME),
            "publicUrlConfigured": bool(R2_PUBLIC_URL),
        },
        "bunny": {
            "configured": bool(BUNNY_LIBRARY_ID and BUNNY_API_KEY),
            "libraryId": BUNNY_LIBRARY_ID,
        },
    })


@app.post("/admin/create-r2-video-upload")
def create_r2_video_upload():
    if not session.get("admin_authenticated"):
        return jsonify({"error": "Admin sifatida tizimga kiring"}), 401

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Noto‘g‘ri so‘rov"}), 400
    filename = secure_filename(str(data.get("filename", "")))
    extension = Path(filename).suffix.lower()
    size = data.get("size")
    if extension not in MEDIA_UPLOAD_EXTENSIONS["video"]:
        return jsonify({
            "error": "R2 orqali MP4, WebM, MOV, MKV yoki TS formatidagi video yuklang."
        }), 400
    if not isinstance(size, int) or isinstance(size, bool) or size <= 0:
        return jsonify({"error": "Video fayli bo‘sh yoki hajmi noto‘g‘ri"}), 400
    if size > MAX_VIDEO_UPLOAD_BYTES:
        return jsonify({"error": "Video fayli 5 GB dan oshmasligi kerak"}), 400
    if not R2_CONFIGURED:
        return jsonify({"error": "R2 sozlamalari kiritilmagan yoki to‘liq emas"}), 503

    content_type = mimetypes.guess_type(filename)[0] or "application/octet-stream"
    storage_key = f"content/videos/{uuid.uuid4().hex}{extension}"
    try:
        upload_url = r2_client().generate_presigned_url(
            "put_object",
            Params={
                "Bucket": R2_BUCKET_NAME,
                "Key": storage_key,
                "ContentType": content_type,
            },
            ExpiresIn=R2_VIDEO_UPLOAD_TTL_SECONDS,
        )
    except ClientError as error:
        app.logger.exception("R2 presigned upload URL generation failed")
        return jsonify({
            "error": f"R2 yuklash manzilini tayyorlay olmadi: {describe_r2_error(error)}"
        }), 502
    except (BotoCoreError, OSError, CloudStorageError) as error:
        app.logger.exception("R2 presigned upload URL generation failed")
        return jsonify({
            "error": f"R2 yuklash manzilini tayyorlay olmadi: {describe_r2_error(error)}"
        }), 502

    upload_token = r2_upload_token_serializer().dumps({
        "storage_key": storage_key,
        "size": size,
        "content_type": content_type,
    })
    return jsonify({
        "uploadUrl": upload_url,
        "uploadToken": upload_token,
        "contentType": content_type,
        "publicUrl": f"{R2_PUBLIC_URL}/{quote(storage_key, safe='/')}",
        "expirationTime": int(time.time()) + R2_VIDEO_UPLOAD_TTL_SECONDS,
    })


@app.post("/admin/register-r2-video-upload")
def admin_register_r2_video_upload():
    if not session.get("admin_authenticated"):
        return jsonify({"error": "Admin sifatida tizimga kiring"}), 401
    data = request.get_json(silent=True)
    upload_token = data.get("uploadToken") if isinstance(data, dict) else None
    if not isinstance(upload_token, str) or not upload_token:
        return jsonify({"error": "R2 yuklash ruxsati topilmadi"}), 400

    try:
        with get_db() as db:
            public_url = register_r2_video_upload(db, upload_token)
    except CloudStorageError as error:
        return jsonify({"error": str(error)}), 502
    except DATABASE_ERROR_TYPES as error:
        app.logger.exception("R2 video metadata registration failed")
        return jsonify({
            "error": f"R2 fayli yuklangan, lekin bazaga yozilmadi: {describe_r2_error(error)}"
        }), 500
    return jsonify({"ok": True, "publicUrl": public_url})


@app.get("/admin/video-sync/<job_id>")
def admin_video_sync_status(job_id):
    if not session.get("admin_authenticated"):
        return jsonify({"ok": False, "error": "Admin sessiyasi kerak"}), 403
    with get_db() as db:
        job = db.execute(
            """SELECT id,owner_type,owner_id,content_id,status,progress,attempts,
                      last_error,bunny_video_id,bunny_url,updated_at
               FROM video_sync_jobs WHERE id=?""",
            (job_id,),
        ).fetchone()
    if not job:
        return jsonify({"ok": False, "error": "Sinxronlash vazifasi topilmadi"}), 404
    return jsonify({"ok": True, "job": dict(job)})


@app.get("/admin/video-sync")
def admin_video_sync_jobs():
    if not session.get("admin_authenticated"):
        return jsonify({"ok": False, "error": "Admin sessiyasi kerak"}), 403
    with get_db() as db:
        jobs = db.execute(
            """SELECT id,owner_type,owner_id,content_id,status,progress,attempts,
                      last_error,bunny_video_id,bunny_url,updated_at
               FROM video_sync_jobs
               WHERE status IN ('queued','sending','transcoding','retrying','failed')
               ORDER BY updated_at DESC LIMIT 100"""
        ).fetchall()
    return jsonify({"ok": True, "jobs": [dict(job) for job in jobs]})


@app.post("/admin/video-sync/<job_id>/retry")
def admin_retry_video_sync(job_id):
    if not session.get("admin_authenticated"):
        return jsonify({"ok": False, "error": "Admin sessiyasi kerak"}), 403
    now = datetime.utcnow().isoformat()
    with get_db() as db:
        updated = db.execute(
            """UPDATE video_sync_jobs
               SET status='queued',progress=0,attempts=0,last_error='',
                   updated_at=?,next_attempt_at=?,lease_expires_at=''
               WHERE id=? AND status='failed'""",
            (now, now, job_id),
        )
    if updated.rowcount != 1:
        return jsonify({
            "ok": False,
            "error": "Faqat muvaffaqiyatsiz tugagan vazifani qayta boshlash mumkin.",
        }), 409
    BUNNY_SYNC_WAKE.set()
    bump_catalog_revision()
    return jsonify({"ok": True, "status": "queued"})


@app.post("/admin/create-video-upload")
def create_video_upload():
    if not session.get("admin_authenticated"):
        return jsonify({"error": "Admin sifatida tizimga kiring"}), 401

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Noto‘g‘ri so‘rov"}), 400
    title = data.get("title", "")
    if not isinstance(title, str) or not title.strip():
        return jsonify({"error": "Video nomini kiriting"}), 400

    if not BUNNY_LIBRARY_ID or not BUNNY_API_KEY:
        return jsonify({
            "error": "Bunny sozlamalari serverda kiritilmagan. Hosting/ Railway Variables bo‘limida BUNNY_LIBRARY_ID va BUNNY_API_KEY ni sozlang."
        }), 503

    last_bunny_error = None
    for attempt in range(3):
        bunny_request = Request(
            f"https://video.bunnycdn.com/library/{BUNNY_LIBRARY_ID}/videos",
            data=json.dumps({"title": title.strip()}).encode("utf-8"),
            headers={
                "AccessKey": BUNNY_API_KEY,
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
            method="POST",
        )
        try:
            with urlopen(bunny_request, timeout=30) as bunny_response:
                video = json.loads(bunny_response.read().decode("utf-8"))
            break
        except HTTPError as error:
            try:
                response_body = json.loads(error.read().decode("utf-8"))
            except (OSError, UnicodeDecodeError, json.JSONDecodeError):
                response_body = {}
            detail = ""
            if isinstance(response_body, dict):
                detail = str(
                    response_body.get("Message")
                    or response_body.get("message")
                    or response_body.get("error")
                    or ""
                ).strip()
            last_bunny_error = detail or f"HTTP {error.code}"
            if error.code in {429, 502, 503, 504} and attempt < 2:
                time.sleep(1 * (attempt + 1))
                continue
            app.logger.warning("Bunny video create rejected: %s", last_bunny_error)
            return jsonify({"error": f"Bunny API xatosi: {last_bunny_error[:240]}"}), (
                503 if error.code in {502, 503, 504} else 502
            )
        except (URLError, TimeoutError, OSError) as error:
            reason = getattr(error, "reason", None) or str(error)
            last_bunny_error = f"Bunny xizmatiga ulanib bo‘lmadi: {str(reason)[:240]}"
            if attempt < 2:
                time.sleep(1 * (attempt + 1))
                continue
            app.logger.exception("Could not connect to Bunny video API")
            return jsonify({"error": last_bunny_error}), 503
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            app.logger.exception("Bunny returned an invalid video response")
            return jsonify({"error": f"Bunny javobini o‘qib bo‘lmadi: {error}"}), 502
    else:
        return jsonify({"error": f"Bunny vaqtinchalik ishlamayapti: {last_bunny_error or 'urinishlar tugadi'}"}), 503

    video_id = video.get("guid") if isinstance(video, dict) else None
    if not isinstance(video_id, str) or not video_id:
        return jsonify({"error": "Bunny javobida video ID (guid) topilmadi"}), 502

    expiration = int(time.time()) + 86400
    signature = hashlib.sha256(
        f"{BUNNY_LIBRARY_ID}{BUNNY_API_KEY}{expiration}{video_id}".encode("utf-8")
    ).hexdigest()

    return jsonify({
        "videoId": video_id,
        "libraryId": BUNNY_LIBRARY_ID,
        "expirationTime": expiration,
        "signature": signature,
        "embedUrl": f"https://player.mediadelivery.net/embed/{BUNNY_LIBRARY_ID}/{video_id}",
    })


@app.get("/admin/video-upload-status/<video_id>")
def get_video_upload_status(video_id):
    if not session.get("admin_authenticated"):
        return jsonify({"error": "Admin sifatida tizimga kiring"}), 401
    if not re.fullmatch(r"[A-Za-z0-9-]+", video_id):
        return jsonify({"error": "Noto‘g‘ri Bunny video ID"}), 400
    if not BUNNY_LIBRARY_ID or not BUNNY_API_KEY:
        return jsonify({"error": "Bunny sozlamalari kiritilmagan"}), 503

    bunny_request = Request(
        f"https://video.bunnycdn.com/library/{BUNNY_LIBRARY_ID}/videos/{video_id}",
        headers={"AccessKey": BUNNY_API_KEY, "Accept": "application/json"},
        method="GET",
    )
    try:
        with urlopen(bunny_request, timeout=30) as bunny_response:
            video = json.loads(bunny_response.read().decode("utf-8"))
    except HTTPError as error:
        app.logger.warning("Bunny video status request failed: HTTP %s", error.code)
        return jsonify({"error": f"Bunny video holatini tekshirishda xato (HTTP {error.code})."}), 502
    except (URLError, TimeoutError, OSError) as error:
        app.logger.exception("Could not retrieve Bunny video status")
        reason = getattr(error, "reason", None) or str(error)
        return jsonify({"error": f"Bunny xizmatiga ulanib bo‘lmadi: {str(reason)[:240]}"}), 502
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        app.logger.exception("Bunny returned an invalid video status response")
        return jsonify({"error": f"Bunny javobini o‘qib bo‘lmadi: {error}"}), 502

    status = video.get("status") if isinstance(video, dict) else None
    if not isinstance(status, int) or isinstance(status, bool) or status not in range(6):
        app.logger.error("Bunny returned an invalid status for video %s", video_id)
        return jsonify({"error": "Bunny video holati noto‘g‘ri javob qaytardi."}), 502

    encode_progress = video.get("encodeProgress", 0)
    if not isinstance(encode_progress, int) or isinstance(encode_progress, bool):
        encode_progress = 0
    return jsonify({"status": status, "encodeProgress": max(0, min(100, encode_progress))})


@app.post("/admin/logout")
def admin_logout():
    session.pop("admin_authenticated", None)
    session.permanent = False
    return redirect(url_for("admin"))


def send_contact_notification(contact, recipient):
    host = os.environ.get("CONTACT_SMTP_HOST", "").strip()
    sender = os.environ.get("CONTACT_EMAIL_FROM", "").strip() or os.environ.get("CONTACT_SMTP_USER", "").strip()
    if not host or not sender:
        return False, "Email xabarnomasi uchun SMTP sozlamalari kiritilmagan."

    try:
        port = int(os.environ.get("CONTACT_SMTP_PORT", "587"))
    except ValueError:
        return False, "CONTACT_SMTP_PORT raqam bo‘lishi kerak."

    message = EmailMessage()
    message["Subject"] = f"KINOON murojaati: {contact['name']}"
    message["From"] = sender
    message["To"] = recipient
    if contact["email"]:
        message["Reply-To"] = contact["email"]
    message.set_content(
        "\n".join((
            f"Ism: {contact['name']}",
            f"Email: {contact['email'] or '-'}",
            f"Telefon: {contact['phone'] or '-'}",
            f"Qayerdan: {contact['origin'] or '-'}",
            f"Hozirgi yashash joyi: {contact['location'] or '-'}",
            "",
            contact["message"] or "Qo‘shimcha xabar yo‘q.",
        ))
    )
    use_ssl = os.environ.get("CONTACT_SMTP_SSL", "").lower() in {"1", "true", "yes"} or port == 465
    use_tls = os.environ.get("CONTACT_SMTP_STARTTLS", "true").lower() in {"1", "true", "yes"}
    username = os.environ.get("CONTACT_SMTP_USER", "").strip()
    password = os.environ.get("CONTACT_SMTP_PASSWORD", "")
    if username and not password:
        return False, "SMTP paroli sozlanmagan."
    try:
        smtp_class = smtplib.SMTP_SSL if use_ssl else smtplib.SMTP
        with smtp_class(host, port, timeout=15) as smtp:
            if use_tls and not use_ssl:
                smtp.starttls()
            if username:
                smtp.login(username, password)
            smtp.send_message(message)
    except (OSError, smtplib.SMTPException):
        app.logger.exception("Contact email notification failed")
        return False, "Email xabarnomasini yuborib bo‘lmadi; murojaat admin panelda saqlandi."
    return True, "Email xabarnomasi yuborildi."


@app.post("/api/contact")
def submit_contact_request():
    data = request.get_json(silent=True) or {}
    if str(data.get("website", "")).strip():
        return jsonify({"ok": False, "error": "Forma yuborilmadi."}), 400

    contact = {
        "name": str(data.get("name", "")).strip(),
        "email": str(data.get("email", "")).strip().lower(),
        "phone": str(data.get("phone", "")).strip(),
        "origin": str(data.get("origin", "")).strip(),
        "location": str(data.get("location", "")).strip(),
        "message": str(data.get("message", "")).strip(),
    }
    if (
        not contact["name"]
        or len(contact["name"]) > 80
        or "\r" in contact["name"]
        or "\n" in contact["name"]
    ):
        return jsonify({"ok": False, "error": "Ismingizni kiriting (ko‘pi bilan 80 belgi)."}), 400
    if not contact["email"] and not contact["phone"]:
        return jsonify({"ok": False, "error": "Email yoki telefon raqamingizdan kamida bittasini kiriting."}), 400
    if contact["email"] and (
        len(contact["email"]) > 254
        or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", contact["email"])
    ):
        return jsonify({"ok": False, "error": "Email manzili noto‘g‘ri."}), 400
    if contact["phone"] and (
        len(contact["phone"]) > 30
        or not re.fullmatch(r"[0-9+() .-]{6,30}", contact["phone"])
        or sum(character.isdigit() for character in contact["phone"]) < 6
    ):
        return jsonify({"ok": False, "error": "Telefon raqami noto‘g‘ri."}), 400
    if any(len(contact[field]) > limit for field, limit in (
        ("origin", 100), ("location", 100), ("message", 2000),
    )):
        return jsonify({"ok": False, "error": "Maydonlardan biri ruxsat etilgan uzunlikdan oshdi."}), 400
    if str(data.get("privacy_consent", "")).lower() not in {"yes", "true", "1"}:
        return jsonify({"ok": False, "error": "Ma’lumotlarni qayta ishlashga rozilik bering."}), 400

    now = datetime.utcnow()
    created_at = now.isoformat()
    cutoff = (now - timedelta(minutes=10)).isoformat()
    request_id = str(uuid.uuid4())
    with get_db() as db:
        recent_count = db.execute(
            """SELECT COUNT(*) FROM contact_requests
               WHERE created_at>=? AND (
                   (?!='' AND lower(email)=?) OR (?!='' AND phone=?)
               )""",
            (cutoff, contact["email"], contact["email"], contact["phone"], contact["phone"]),
        ).fetchone()[0]
        if recent_count >= 3:
            return jsonify({"ok": False, "error": "Juda ko‘p murojaat yuborildi. Keyinroq urinib ko‘ring."}), 429
        db.execute(
            """INSERT INTO contact_requests
               (id,name,email,phone,origin,location,message,consent_at,created_at)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            (
                request_id, contact["name"], contact["email"], contact["phone"],
                contact["origin"], contact["location"], contact["message"],
                created_at, created_at,
            ),
        )

    recipient = str(get_settings().get("contact_email", "")).strip()
    if recipient:
        email_sent, notification = send_contact_notification(contact, recipient)
    else:
        email_sent = False
        notification = "Qabul qiluvchi email admin panel sozlamalarida kiritilmagan."
    return jsonify({
        "ok": True,
        "saved": True,
        "email_sent": email_sent,
        "notification": notification,
    }), 201


@app.post("/admin/settings")
def admin_settings():
    if not session.get("admin_authenticated"):
        return jsonify({"ok": False, "error": "Admin sessiyasi kerak"}), 403
    data = request.get_json(silent=True) or request.form
    settings = get_settings()
    settings["telegram_link"] = str(data.get("telegram_link", "")).strip()
    settings["bot_username"] = str(data.get("bot_username", "")).strip().replace("@", "")
    bot_token = str(data.get("bot_token", "")).strip()
    if bot_token:
        if bot_token != settings.get("bot_token", ""):
            settings["telegram_webhook_active"] = False
        settings["bot_token"] = bot_token
    if "telegram_admin_ids" in data:
        raw_admin_ids = str(data.get("telegram_admin_ids", "")).replace(",", "\n")
        admin_ids = list(dict.fromkeys(
            item.strip() for item in raw_admin_ids.splitlines()
            if item.strip()
        ))
        if any(not re.fullmatch(r"[0-9]{1,20}", item) for item in admin_ids):
            return jsonify({
                "ok": False,
                "error": "Telegram admin ID’lari faqat raqamlardan iborat bo‘lishi kerak.",
            }), 400
        settings["telegram_admin_ids"] = admin_ids
    if "telegram_webhook_base_url" in data:
        webhook_base_url = str(data.get("telegram_webhook_base_url", "")).strip()
        if webhook_base_url:
            try:
                parsed_webhook_url = urlparse(webhook_base_url)
            except ValueError:
                return jsonify({"ok": False, "error": "HTTPS manzil noto‘g‘ri"}), 400
            if (
                parsed_webhook_url.scheme != "https"
                or not parsed_webhook_url.hostname
                or parsed_webhook_url.path not in ("", "/")
                or parsed_webhook_url.query
                or parsed_webhook_url.fragment
                or parsed_webhook_url.username
                or parsed_webhook_url.password
                or parsed_webhook_url.hostname.casefold() == "localhost"
            ):
                return jsonify({
                    "ok": False,
                    "error": "Bot webhook uchun ommaviy HTTPS domenini kiriting (localhost ishlamaydi)",
                }), 400
            normalized_webhook_url = webhook_base_url.rstrip("/")
            if normalized_webhook_url != settings.get("telegram_webhook_base_url", ""):
                settings["telegram_webhook_active"] = False
            settings["telegram_webhook_base_url"] = normalized_webhook_url
        else:
            settings.pop("telegram_webhook_base_url", None)
            settings["telegram_webhook_active"] = False
    for key in ("payme_merchant", "payme_secret", "payment_webhook_secret", "eft_card", "eft_name", "eft_bank"):
        value = str(data.get(key, "")).strip()
        if value:
            settings[key] = value
    if "payment_cards" in data:
        cards = []
        for line in str(data.get("payment_cards", "")).splitlines():
            line = line.strip()
            if "|" not in line:
                continue
            parts = [item.strip() for item in line.split("|")]
            if len(parts) >= 2:
                cards.append({
                    "card": parts[0],
                    "name": parts[1],
                    "bank": parts[2] if len(parts) > 2 else "",
                })
        settings["payment_cards"] = cards
    settings["trial_days"] = int(data.get("trial_days", 7) or 7)
    if "carousel_interval_seconds" in data:
        try:
            settings["carousel_interval_seconds"] = max(2, min(3600, int(data.get("carousel_interval_seconds", 2) or 2)))
        except (TypeError, ValueError):
            settings["carousel_interval_seconds"] = 2
    bump_catalog_revision(settings)
    with get_db() as db:
        premium_fields = {
            "1month": ("premium_1month_name", "premium_1month_days", "premium_1month_price"),
            "3month": ("premium_3month_name", "premium_3month_days", "premium_3month_price"),
            "12month": ("premium_12month_name", "premium_12month_days", "premium_12month_price"),
        }
        for plan_id, (name_key, days_key, price_key) in premium_fields.items():
            name = str(data.get(name_key, "")).strip()
            days = int(data.get(days_key, 30) or 30)
            price = str(data.get(price_key, "0")).strip()
            if name:
                db.execute(
                    "UPDATE plans SET name=?,days=?,price=?,active=1 WHERE id=?",
                    (name, days, price, plan_id),
                )
    return jsonify({"ok": True})


@app.post("/admin/footer-settings")
def admin_footer_settings():
    if not session.get("admin_authenticated"):
        return jsonify({"ok": False, "error": "Admin sessiyasi kerak"}), 403
    data = request.get_json(silent=True) or request.form
    settings = get_settings()
    existing_links = configured_social_links(settings)
    platform_urls = {
        item["name"].casefold(): item["url"]
        for item in existing_links
        if item["name"].casefold() in {name.casefold() for _, name in SOCIAL_PLATFORM_FIELDS}
    }
    if any(field in data for field, _ in SOCIAL_PLATFORM_FIELDS) or "other_social_links" in data:
        links_to_save = []
        for field, name in SOCIAL_PLATFORM_FIELDS:
            url = str(data.get(field, platform_urls.get(name.casefold(), ""))).strip()
            if url:
                links_to_save.append(f"{name} | {url}")
        if "other_social_links" in data:
            links_to_save.extend(str(data.get("other_social_links", "")).splitlines())
        else:
            links_to_save.extend(
                f"{item['name']} | {item['url']}"
                for item in existing_links
                if item["name"].casefold() not in {
                    platform.casefold() for _, platform in SOCIAL_PLATFORM_FIELDS
                }
            )
        try:
            social_links = parse_social_links("\n".join(links_to_save))
        except ValueError as error:
            return jsonify({"ok": False, "error": str(error)}), 400
    elif "social_links" in data:
        try:
            social_links = parse_social_links(data.get("social_links", ""))
        except ValueError as error:
            return jsonify({"ok": False, "error": str(error)}), 400
    else:
        social_links = existing_links

    contact_email = str(data.get("contact_email", "")).strip()
    if contact_email and (
        len(contact_email) > 254
        or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", contact_email)
    ):
        return jsonify({"ok": False, "error": "Murojaat email manzili noto‘g‘ri."}), 400

    settings["social_links"] = social_links
    settings["contact_email"] = contact_email
    for key in (
        "copyright_notice",
        "copyright_about",
        "copyright_policy",
        "copyright_disclaimer",
        "copyright_dmca",
    ):
        if key in data:
            settings[key] = str(data.get(key, "")).strip()
    bump_catalog_revision(settings)
    return jsonify({"ok": True})


@app.post("/admin/contact/<contact_id>/delete")
def admin_delete_contact_request(contact_id):
    if not session.get("admin_authenticated"):
        return jsonify({"ok": False, "error": "Admin sessiyasi kerak"}), 403
    with get_db() as db:
        deleted = db.execute("DELETE FROM contact_requests WHERE id=?", (contact_id,)).rowcount
    if not deleted:
        return jsonify({"ok": False, "error": "Murojaat topilmadi."}), 404
    return jsonify({"ok": True})


def telegram_api_request(bot_token, method, payload):
    body = json.dumps(payload).encode("utf-8")
    api_request = Request(
        f"https://api.telegram.org/bot{bot_token}/{method}",
        data=body,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urlopen(api_request, timeout=15) as response:
            result = json.loads(response.read().decode("utf-8"))
    except (URLError, TimeoutError, json.JSONDecodeError) as error:
        raise RuntimeError("Telegram API bilan bog‘lanib bo‘lmadi") from error
    if not isinstance(result, dict) or not result.get("ok"):
        description = result.get("description", "Telegram API so‘rovni rad etdi") if isinstance(result, dict) else ""
        raise RuntimeError(description or "Telegram API so‘rovni rad etdi")
    return result


def get_telegram_bots(settings=None):
    settings = settings if settings is not None else get_settings()
    configured = settings.get("telegram_bots")
    if isinstance(configured, list):
        bots = []
        for item in configured:
            if not isinstance(item, dict):
                continue
            bot_id = str(item.get("id", "")).strip()
            username = str(item.get("username", "")).strip().lstrip("@")
            token = str(item.get("token", "")).strip()
            if bot_id and username and token:
                bots.append({
                    **item,
                    "id": bot_id,
                    "username": username,
                    "token": token,
                    "admin_ids": item.get("admin_ids", []),
                })
        return bots

    token = str(os.environ.get("TELEGRAM_BOT_TOKEN") or settings.get("bot_token", "")).strip()
    username = str(
        os.environ.get("TELEGRAM_BOT_USERNAME")
        or settings.get("bot_username")
        or TELEGRAM_BOT_DEFAULT_USERNAME
    ).strip().lstrip("@")
    if not token:
        return []
    return [{
        "id": "legacy",
        "username": username,
        "token": token,
        "admin_ids": settings.get("telegram_admin_ids", []),
        "webhook_active": bool(settings.get("telegram_webhook_active")),
        "webhook_secret": settings.get("telegram_webhook_secret", ""),
        "webhook_url": settings.get("telegram_webhook_url", ""),
        "link": settings.get("telegram_link") or f"https://t.me/{username}",
    }]


def public_telegram_bot_list(settings=None):
    public_bots = []
    for bot in get_telegram_bots(settings):
        admins = bot.get("admin_ids", [])
        if isinstance(admins, str):
            admins = admins.replace(",", "\n").splitlines()
        if not isinstance(admins, (list, tuple, set)):
            admins = []
        public_bots.append({
            "id": bot["id"],
            "username": bot["username"],
            "link": bot.get("link") or f"https://t.me/{bot['username']}",
            "admin_ids": ", ".join(
                str(item).strip() for item in admins
                if re.fullmatch(r"[0-9]{1,20}", str(item).strip())
            ),
            "webhook_active": bool(bot.get("webhook_active")),
            "webhook_url": bot.get("webhook_url", ""),
        })
    return public_bots


def migrate_telegram_bots_to_list(settings):
    bots = get_telegram_bots(settings)
    if bots and not settings.get("telegram_bots"):
        settings["telegram_bots"] = bots
        for key in (
            "bot_token", "bot_username", "telegram_admin_ids",
            "telegram_webhook_active", "telegram_webhook_secret", "telegram_webhook_url",
        ):
            settings.pop(key, None)
    return bots


@app.post("/admin/telegram/bots")
def admin_telegram_bot_save():
    if not session.get("admin_authenticated"):
        return jsonify({"ok": False, "error": "Admin sessiyasi kerak"}), 403
    data = request.get_json(silent=True) or {}
    settings = get_settings()
    bots = migrate_telegram_bots_to_list(settings)
    bot_id = str(data.get("id", "")).strip()
    username = str(data.get("username", "")).strip().lstrip("@")
    token = str(data.get("token", "")).strip()
    link = str(data.get("link", "")).strip()
    webhook_base_url = str(data.get("webhook_base_url", "")).strip().rstrip("/")
    raw_admin_ids = str(data.get("admin_ids", "")).replace(",", "\n")
    admin_ids = list(dict.fromkeys(
        item.strip() for item in raw_admin_ids.splitlines() if item.strip()
    ))
    if not re.fullmatch(r"[A-Za-z0-9_]{5,32}", username):
        return jsonify({"ok": False, "error": "Bot username 5–32 ta lotin harfi, raqam yoki _ bo‘lishi kerak."}), 400
    if any(not re.fullmatch(r"[0-9]{1,20}", item) for item in admin_ids):
        return jsonify({"ok": False, "error": "Admin Telegram ID’lari faqat raqamlardan iborat bo‘lishi kerak."}), 400
    if link:
        try:
            parsed_link = urlparse(link)
        except ValueError:
            return jsonify({"ok": False, "error": "Bot havolasi noto‘g‘ri."}), 400
        if (
            parsed_link.scheme != "https"
            or parsed_link.hostname != "t.me"
            or parsed_link.username
            or parsed_link.password
            or not parsed_link.path.strip("/")
        ):
            return jsonify({"ok": False, "error": "Bot havolasi https://t.me/<username> ko‘rinishida bo‘lishi kerak."}), 400
    if webhook_base_url:
        try:
            parsed_webhook_url = urlparse(webhook_base_url)
        except ValueError:
            return jsonify({"ok": False, "error": "HTTPS domen manzili noto‘g‘ri."}), 400
        if (
            parsed_webhook_url.scheme != "https"
            or not parsed_webhook_url.hostname
            or parsed_webhook_url.path not in ("", "/")
            or parsed_webhook_url.query
            or parsed_webhook_url.fragment
            or parsed_webhook_url.username
            or parsed_webhook_url.password
            or parsed_webhook_url.hostname.casefold() == "localhost"
        ):
            return jsonify({"ok": False, "error": "Webhook uchun ommaviy HTTPS domenini kiriting."}), 400
    existing = next((bot for bot in bots if bot["id"] == bot_id), None) if bot_id else None
    if existing is None and not token:
        return jsonify({"ok": False, "error": "Yangi bot uchun BotFather tokenini kiriting."}), 400
    if token and len(token) > 256:
        return jsonify({"ok": False, "error": "Bot tokeni noto‘g‘ri."}), 400
    if any(bot["id"] != bot_id and bot["username"].casefold() == username.casefold() for bot in bots):
        return jsonify({"ok": False, "error": "Bu bot username allaqachon qo‘shilgan."}), 409
    if not bot_id:
        bot_id = uuid.uuid4().hex
        bots.append({
            "id": bot_id,
            "username": username,
            "token": token,
            "admin_ids": admin_ids,
            "webhook_active": False,
            "webhook_secret": "",
            "webhook_url": "",
        })
    else:
        if not existing:
            return jsonify({"ok": False, "error": "Bot topilmadi. Sahifani yangilab qayta urinib ko‘ring."}), 404
        if token and token != existing["token"]:
            existing["webhook_active"] = False
            existing["webhook_secret"] = ""
            existing["webhook_url"] = ""
        existing.update({
            "username": username,
            "token": token or existing["token"],
            "admin_ids": admin_ids,
        })
        existing["link"] = link or f"https://t.me/{username}"
    saved = next(bot for bot in bots if bot["id"] == bot_id)
    saved["link"] = link or f"https://t.me/{username}"
    settings["telegram_bots"] = bots
    if webhook_base_url:
        settings["telegram_webhook_base_url"] = webhook_base_url
    save_settings(settings)
    return jsonify({
        "ok": True,
        "bot": next(item for item in public_telegram_bot_list(settings) if item["id"] == bot_id),
    })


@app.post("/admin/telegram/bots/<bot_id>/webhook/setup")
def admin_telegram_bot_webhook_setup(bot_id):
    if not session.get("admin_authenticated"):
        return jsonify({"ok": False, "error": "Admin sessiyasi kerak"}), 403
    settings = get_settings()
    bots = migrate_telegram_bots_to_list(settings)
    bot = next((item for item in bots if item["id"] == bot_id), None)
    if not bot:
        return jsonify({"ok": False, "error": "Bot topilmadi."}), 404
    webhook_base_url = str(
        settings.get("telegram_webhook_base_url") or TELEGRAM_WEBHOOK_BASE_URL
    ).rstrip("/")
    try:
        parsed_webhook_url = urlparse(webhook_base_url)
    except ValueError:
        return jsonify({"ok": False, "error": "HTTPS domen manzili noto‘g‘ri"}), 400
    if (
        parsed_webhook_url.scheme != "https"
        or not parsed_webhook_url.hostname
        or parsed_webhook_url.path not in ("", "/")
        or parsed_webhook_url.query
        or parsed_webhook_url.fragment
        or parsed_webhook_url.username
        or parsed_webhook_url.password
        or parsed_webhook_url.hostname.casefold() == "localhost"
    ):
        return jsonify({"ok": False, "error": "Webhook uchun ommaviy HTTPS domenini sozlang."}), 400

    secret_token = str(bot.get("webhook_secret", ""))
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,256}", secret_token):
        secret_token = secrets.token_urlsafe(32)
    webhook_url = f"{webhook_base_url}/telegram/webhook/{bot_id}"
    try:
        telegram_api_request(bot["token"], "setWebhook", {
            "url": webhook_url,
            "secret_token": secret_token,
            "allowed_updates": ["message", "callback_query"],
        })
    except RuntimeError as error:
        return jsonify({"ok": False, "error": str(error)}), 502

    bot["webhook_secret"] = secret_token
    bot["webhook_active"] = True
    bot["webhook_url"] = webhook_url
    settings["telegram_bots"] = bots
    save_settings(settings)
    return jsonify({"ok": True, "webhook_url": webhook_url, "bot_id": bot_id})


@app.delete("/admin/telegram/bots/<bot_id>")
def admin_telegram_bot_delete(bot_id):
    if not session.get("admin_authenticated"):
        return jsonify({"ok": False, "error": "Admin sessiyasi kerak"}), 403
    settings = get_settings()
    bots = migrate_telegram_bots_to_list(settings)
    bot = next((item for item in bots if item["id"] == bot_id), None)
    if not bot:
        return jsonify({"ok": False, "error": "Bot topilmadi."}), 404
    if bot.get("webhook_active"):
        try:
            telegram_api_request(bot["token"], "deleteWebhook", {"drop_pending_updates": False})
        except RuntimeError as error:
            return jsonify({"ok": False, "error": str(error)}), 502
    settings["telegram_bots"] = [item for item in bots if item["id"] != bot_id]
    save_settings(settings)
    return jsonify({"ok": True})


@app.post("/admin/telegram/webhook/setup")
def admin_telegram_webhook_setup():
    if not session.get("admin_authenticated"):
        return jsonify({"ok": False, "error": "Admin sessiyasi kerak"}), 403
    settings = get_settings()
    bot_token = os.environ.get("TELEGRAM_BOT_TOKEN") or settings.get("bot_token", "")
    webhook_base_url = str(
        settings.get("telegram_webhook_base_url") or TELEGRAM_WEBHOOK_BASE_URL
    ).rstrip("/")
    if not bot_token:
        return jsonify({"ok": False, "error": "Avval Telegram bot tokenini kiriting"}), 400
    if not webhook_base_url:
        return jsonify({"ok": False, "error": "Avval ommaviy HTTPS domenini kiriting"}), 400
    try:
        parsed_webhook_url = urlparse(webhook_base_url)
    except ValueError:
        return jsonify({"ok": False, "error": "HTTPS domen manzili noto‘g‘ri"}), 400
    if (
        parsed_webhook_url.scheme != "https"
        or not parsed_webhook_url.hostname
        or parsed_webhook_url.path not in ("", "/")
        or parsed_webhook_url.query
        or parsed_webhook_url.fragment
        or parsed_webhook_url.username
        or parsed_webhook_url.password
        or parsed_webhook_url.hostname.casefold() == "localhost"
    ):
        return jsonify({
            "ok": False,
            "error": "Bot webhook uchun ommaviy HTTPS domenini sozlang.",
        }), 400

    webhook_url = f"{webhook_base_url}/telegram/webhook"
    secret_token = str(settings.get("telegram_webhook_secret", ""))
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,256}", secret_token):
        secret_token = secrets.token_urlsafe(32)
    settings["telegram_webhook_secret"] = secret_token
    settings["telegram_webhook_active"] = False
    save_settings(settings)
    try:
        telegram_api_request(bot_token, "setWebhook", {
            "url": webhook_url,
            "secret_token": secret_token,
            "allowed_updates": ["message", "callback_query"],
        })
    except RuntimeError as error:
        return jsonify({"ok": False, "error": str(error)}), 502

    settings["telegram_webhook_active"] = True
    settings["telegram_webhook_url"] = webhook_url
    save_settings(settings)
    return jsonify({"ok": True, "webhook_url": webhook_url})


@app.post("/admin/homepage/premieres")
def admin_homepage_premieres():
    if not session.get("admin_authenticated"):
        return jsonify({"ok": False, "error": "Admin sessiyasi kerak"}), 403
    data = request.get_json(silent=True) or {}
    requested_ids = data.get("content_ids", [])
    if not isinstance(requested_ids, list):
        return jsonify({"ok": False, "error": "Kontent ro'yxati noto'g'ri"}), 400
    requested_ids = list(dict.fromkeys(str(item) for item in requested_ids if item))[:8]
    with get_db() as db:
        valid_ids = {
            row["id"] for row in db.execute(
                "SELECT id FROM content WHERE active=1 AND type IN ('movie','serial','anime')"
            ).fetchall()
        }
    if any(item_id not in valid_ids for item_id in requested_ids):
        return jsonify({"ok": False, "error": "Faqat faol kino, serial yoki anime tanlang"}), 400
    settings = get_settings()
    settings["featured_content_ids"] = requested_ids
    save_settings(settings)
    return jsonify({"ok": True, "count": len(requested_ids)})


@app.get("/auth/google")
def google_login():
    client_id = os.environ.get("GOOGLE_CLIENT_ID")
    if not client_id or not os.environ.get("GOOGLE_CLIENT_SECRET"):
        return provider_error("google_not_configured")
    state = begin_provider_login("google")
    query = urlencode({
        "client_id": client_id,
        "redirect_uri": oauth_callback_uri("google"),
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "prompt": "select_account consent",
    })
    return redirect(f"https://accounts.google.com/o/oauth2/v2/auth?{query}")


@app.get("/auth/google/callback")
def google_callback():
    expected_state = session.pop("google_oauth_state", None)
    if not expected_state or not secrets.compare_digest(
        expected_state, request.args.get("state", "")
    ):
        session.pop("google_link_account_id", None)
        return provider_error("oauth_state_invalid")
    if request.args.get("error"):
        session.pop("google_link_account_id", None)
        return provider_error("provider_cancelled")
    client_id = os.environ.get("GOOGLE_CLIENT_ID")
    client_secret = os.environ.get("GOOGLE_CLIENT_SECRET")
    code = request.args.get("code", "")
    if not client_id or not client_secret or not code:
        return provider_error("google_not_configured")
    try:
        token = post_form_json("https://oauth2.googleapis.com/token", {
            "code": code,
            "client_id": client_id,
            "client_secret": client_secret,
            "redirect_uri": oauth_callback_uri("google"),
            "grant_type": "authorization_code",
        })
        if not token.get("access_token"):
            return provider_error("provider_auth_failed")
        user = get_json(
            "https://openidconnect.googleapis.com/v1/userinfo",
            {"Authorization": f"Bearer {token['access_token']}"},
        )
    except (URLError, TimeoutError, OSError, ValueError) as error:
        app.logger.warning("Google sign-in failed: %s", error)
        return provider_error("provider_auth_failed")
    subject = str(user.get("sub", "")).strip()
    if not subject:
        return provider_error("provider_auth_failed")
    complete_provider_login(
        "Google",
        subject,
        str(user.get("name", "")),
        google_profile_picture_url(user.get("picture")),
    )
    return redirect(url_for("home"))


@app.get("/auth/apple")
def apple_login():
    client_id = os.environ.get("APPLE_SERVICE_ID")
    if not client_id or not create_apple_client_secret():
        return provider_error("apple_not_configured")
    state = begin_provider_login("apple")
    query = urlencode({
        "client_id": client_id,
        "redirect_uri": oauth_callback_uri("apple"),
        "response_type": "code",
        "response_mode": "query",
        "scope": "name email",
        "state": state,
    })
    return redirect(f"https://appleid.apple.com/auth/authorize?{query}")


@app.get("/auth/apple/callback")
def apple_callback():
    expected_state = session.pop("apple_oauth_state", None)
    if not expected_state or not secrets.compare_digest(
        expected_state, request.args.get("state", "")
    ):
        session.pop("apple_link_account_id", None)
        return provider_error("oauth_state_invalid")
    if request.args.get("error"):
        session.pop("apple_link_account_id", None)
        return provider_error("provider_cancelled")
    client_id = os.environ.get("APPLE_SERVICE_ID")
    code = request.args.get("code", "")
    if not client_id or not code:
        return provider_error("apple_not_configured")
    try:
        client_secret = create_apple_client_secret()
        if not client_secret:
            return provider_error("apple_not_configured")
        token = post_form_json("https://appleid.apple.com/auth/token", {
            "client_id": client_id,
            "client_secret": client_secret,
            "code": code,
            "grant_type": "authorization_code",
            "redirect_uri": oauth_callback_uri("apple"),
        })
        id_token = token.get("id_token")
        if not id_token:
            return provider_error("provider_auth_failed")
        signing_key = jwt.PyJWKClient(
            "https://appleid.apple.com/auth/keys"
        ).get_signing_key_from_jwt(id_token)
        claims = jwt.decode(
            id_token,
            signing_key.key,
            algorithms=["RS256"],
            audience=client_id,
            issuer="https://appleid.apple.com",
            leeway=60,
        )
    except (URLError, TimeoutError, OSError, ValueError, jwt.PyJWTError) as error:
        app.logger.warning("Apple sign-in failed: %s", error)
        return provider_error("provider_auth_failed")
    subject = str(claims.get("sub", "")).strip()
    if not subject:
        return provider_error("provider_auth_failed")
    complete_provider_login("iCloud", subject)
    return redirect(url_for("home"))


@app.post("/api/auth/account/setup")
def auth_account_setup():
    if not session.get("authenticated") or not session.get("account_id"):
        return jsonify({"ok": False, "error": "Avval Google, Apple yoki Telegram orqali kiring"}), 401
    data = request.get_json(silent=True) or {}
    password = str(data.get("password", "")).strip()
    if len(password) < 4:
        return jsonify({"ok": False, "error": "Parol kamida 4 ta belgidan iborat bo‘lsin"}), 400
    account = get_or_create_account(session.get("provider", ""))
    with get_db() as db:
        public_id = account["public_id"] if account["public_id"] else create_unique_public_id(db)
        db.execute(
            "UPDATE accounts SET public_id=?,password_hash=? WHERE id=?",
            (public_id, hash_password(password), account["id"]),
        )
    session["authenticated"] = True
    return jsonify({"ok": True, "public_id": public_id})


@app.post("/api/auth/account/register")
def auth_account_register():
    data = request.get_json(silent=True) or {}
    password = str(data.get("password", "")).strip()
    if len(password) < 4:
        return jsonify({"ok": False, "error": "Parol kamida 4 ta belgidan iborat bo‘lsin"}), 400
    guest_comment_key = session.get("guest_comment_key")
    with get_db() as db:
        account_id = str(uuid.uuid4())
        public_id = create_unique_public_id(db)
        now = datetime.utcnow()
        trial_days = int(get_settings().get("trial_days", 7) or 7)
        end = now + timedelta(days=trial_days)
        db.execute(
            """INSERT INTO accounts
               (id,public_id,provider,password_hash,subscription_status,subscription_start,
                subscription_end,created_at)
               VALUES (?,?,?,?,?,?,?,?)""",
            (account_id, public_id, "ID", hash_password(password), "trial",
             now.isoformat(), end.isoformat(), now.isoformat()),
        )
        claim_guest_comments(db, guest_comment_key, account_id)
    session.clear()
    session["authenticated"] = True
    session["account_id"] = account_id
    session["provider"] = "ID"
    return jsonify({"ok": True, "public_id": public_id})


@app.post("/api/auth/account/login")
def auth_account_login():
    data = request.get_json(silent=True) or {}
    public_id = str(data.get("public_id", "")).strip()
    password = str(data.get("password", "")).strip()
    if not public_id or not password:
        return jsonify({"ok": False, "error": "ID va parolni kiriting"}), 400
    with get_db() as db:
        account = db.execute(
            "SELECT * FROM accounts WHERE public_id=?",
            (public_id,),
        ).fetchone()
    if not account:
        return jsonify({
            "ok": False,
            "registered": False,
            "error": "Bu ID ro‘yxatdan o‘tmagan. Yangi hisob yarating.",
        }), 404
    if not verify_password(password, account["password_hash"]):
        return jsonify({"ok": False, "error": "ID yoki parol noto‘g‘ri"}), 401
    guest_comment_key = session.get("guest_comment_key")
    if not account["password_hash"].startswith(("scrypt:", "pbkdf2:")):
        with get_db() as db:
            db.execute(
                "UPDATE accounts SET password_hash=? WHERE id=?",
                (hash_password(password), account["id"]),
            )
    with get_db() as db:
        claim_guest_comments(db, guest_comment_key, account["id"])
    session.clear()
    session["authenticated"] = True
    session["account_id"] = account["id"]
    session["provider"] = account["provider"] or "ID"
    return jsonify({"ok": True, "public_id": public_id})


def telegram_bot_send_message(bot_token, chat_id, text, reply_markup=None):
    payload = {
        "chat_id": chat_id,
        "text": text,
    }
    if reply_markup:
        payload["reply_markup"] = reply_markup
    telegram_api_request(bot_token, "sendMessage", payload)


def telegram_bot_is_admin(sender_id, settings=None):
    if settings is None:
        settings = get_settings()
    configured_ids = settings.get("telegram_admin_ids", [])
    if isinstance(configured_ids, str):
        configured_ids = configured_ids.replace(",", "\n").splitlines()
    if not isinstance(configured_ids, (list, tuple, set)):
        return False
    return str(sender_id or "").isdigit() and str(sender_id) in {
        str(item).strip() for item in configured_ids
        if re.fullmatch(r"[0-9]{1,20}", str(item).strip())
    }


def telegram_bot_admin_menu():
    return {
        "inline_keyboard": [
            [
                {"text": "🎞 Anime / kino", "callback_data": "admin:catalog"},
                {"text": "▶ Qismlar", "callback_data": "admin:episodes"},
            ],
            [
                {"text": "🔗 Video URL", "callback_data": "admin:video_url"},
                {"text": "👥 Foydalanuvchilar", "callback_data": "admin:users"},
            ],
            [
                {"text": "📊 Statistika", "callback_data": "admin:stats"},
                {"text": "⚠️ Xatoliklar", "callback_data": "admin:errors"},
            ],
            [
                {"text": "📣 Saytga xabar", "callback_data": "admin:notify"},
                {"text": "💬 Izohlar", "callback_data": "admin:comments"},
            ],
            [{"text": "🔐 Bot sozlamalari", "callback_data": "admin:settings"}],
        ]
    }


TELEGRAM_ADMIN_GUIDANCE = {
    "catalog": (
        "Anime/kino boshqaruvi:\n"
        "/anime_add Nomi — anime qo‘shish\n"
        "/anime_edit ID | yangi nom — anime nomini tahrirlash\n"
        "/anime_delete ID — o‘chirishni tasdiqlash so‘raladi"
    ),
    "episodes": (
        "Qism qo‘shish:\n"
        "/episode_add KONTENT_ID | MAVSUM | QISM | NOMI | VIDEO_URL\n"
        "Anime yoki serial ID sini admin paneldagi kontent jadvalidan oling. "
        "Video URL ixtiyoriy."
    ),
    "video_url": (
        "Kontent videosini qo‘shish yoki almashtirish:\n"
        "/video_url KONTENT_ID | HTTPS_VIDEO_URL"
    ),
    "users": (
        "Foydalanuvchilar:\n"
        "/users — oxirgi 10 ta hisob\n"
        "/user 7_XONALI_ID — hisob va obuna holati"
    ),
    "stats": "/stats — sayt kontenti, foydalanuvchilari va ko‘rishlar statistikasi.",
    "errors": (
        "/errors — yechilmagan oxirgi xatolar\n"
        "/resolve_error XATOLIK_ID — xatoni yechildi deb belgilash"
    ),
    "notify": (
        "Sayt foydalanuvchilariga Telegram xabari yuborish:\n"
        "/notify Xabar matni\n"
        "Xabar faqat Telegram hisobini botga ulagan foydalanuvchilarga boradi."
    ),
    "comments": "/comments — foydalanuvchilarning oxirgi izohlari.",
    "settings": (
        "Bot xavfsizligi:\n"
        "Webhook holatini admin paneldagi Telegram bot bo‘limida tekshiring.\n"
        "Admin Telegram ID’larini faqat saytdagi admin panel → Telegram bot bo‘limidan "
        "o‘zgartiring. /myid — o‘z Telegram ID’ingizni ko‘rish."
    ),
}


def telegram_bot_admin_reply(sender_id, text, settings):
    if not telegram_bot_is_admin(sender_id, settings):
        return None

    parts = text.split(maxsplit=1)
    command = parts[0].split("@", 1)[0].casefold()
    argument = parts[1].strip() if len(parts) > 1 else ""

    if command in ("/admin", "/menu"):
        return "KinoUz Admin Bot boshqaruv menyusi. Kerakli bo‘limni tanlang:", telegram_bot_admin_menu()
    if command in ("/stats",):
        with get_db() as db:
            users = db.execute("SELECT COUNT(*) FROM accounts").fetchone()[0]
            movies = db.execute("SELECT COUNT(*) FROM content WHERE type='movie' AND active=1").fetchone()[0]
            serials = db.execute("SELECT COUNT(*) FROM content WHERE type='serial' AND active=1").fetchone()[0]
            anime = db.execute("SELECT COUNT(*) FROM content WHERE type='anime' AND active=1").fetchone()[0]
            views = db.execute("SELECT COUNT(*) FROM views").fetchone()[0]
            errors = db.execute("SELECT COUNT(*) FROM application_errors WHERE resolved=0").fetchone()[0]
        return (
            f"Sayt statistikasi:\nFoydalanuvchilar: {users}\nKinolar: {movies}\n"
            f"Seriallar: {serials}\nAnime: {anime}\nKo‘rishlar: {views}\n"
            f"Ochiq xatolar: {errors}"
        ), None
    if command == "/anime_add":
        if not argument or len(argument) > 200:
            return "Format: /anime_add Anime nomi", None
        content_id = str(uuid.uuid4())
        with get_db() as db:
            db.execute(
                """INSERT INTO content (id,type,title,created_at)
                   VALUES (?,'anime',?,?)""",
                (content_id, argument, datetime.utcnow().isoformat()),
            )
        bump_catalog_revision()
        return f"Anime qo‘shildi: {argument}\nID: {content_id}", None
    if command == "/anime_edit":
        fields = [item.strip() for item in argument.split("|")]
        if len(fields) != 2 or not fields[0] or not fields[1] or len(fields[1]) > 200:
            return "Format: /anime_edit ID | yangi nom", None
        with get_db() as db:
            result = db.execute(
                "UPDATE content SET title=? WHERE id=? AND type='anime'",
                (fields[1], fields[0]),
            )
        if not result.rowcount:
            return "Anime topilmadi.", None
        bump_catalog_revision()
        return "Anime nomi yangilandi.", None
    if command == "/anime_delete":
        if not argument:
            return "Format: /anime_delete ID", None
        with get_db() as db:
            anime = db.execute(
                "SELECT id,title FROM content WHERE id=? AND type='anime'",
                (argument,),
            ).fetchone()
        if not anime:
            return "Anime topilmadi.", None
        return (
            f"“{anime['title']}” va uning qismlarini o‘chirasizmi?",
            {"inline_keyboard": [[
                {"text": "O‘chirish", "callback_data": f"admin:delconfirm:{argument}"},
                {"text": "Bekor qilish", "callback_data": "admin:cancel"},
            ]]},
        )
    if command == "/episode_add":
        fields = [item.strip() for item in argument.split("|")]
        if len(fields) not in (4, 5):
            return "Format: /episode_add KONTENT_ID | MAVSUM | QISM | NOMI | VIDEO_URL", None
        content_id, season_value, number_value, title = fields[:4]
        video_url = fields[4] if len(fields) == 5 else ""
        try:
            season = int(season_value)
            episode_number = int(number_value)
        except ValueError:
            return "Mavsum va qism raqamlari musbat son bo‘lishi kerak.", None
        if season < 1 or episode_number < 1 or not title or len(title) > 200:
            return "Mavsum, qism raqami yoki nomi noto‘g‘ri.", None
        if video_url and not is_valid_telegram_video_url(video_url):
            return "Video URL http(s):// yoki /media/ manzili bo‘lishi kerak.", None
        with get_db() as db:
            parent = db.execute(
                "SELECT id FROM content WHERE id=? AND type IN ('anime','serial')",
                (content_id,),
            ).fetchone()
            if not parent:
                return "Anime yoki serial ID topilmadi.", None
            db.execute(
                """INSERT INTO episodes
                   (id,content_id,title,season,episode_number,video_url,sort_order)
                   VALUES (?,?,?,?,?,?,?)""",
                (
                    str(uuid.uuid4()), content_id, title, season, episode_number,
                    video_url, episode_number,
                ),
            )
        bump_catalog_revision()
        return "Qism qo‘shildi.", None
    if command == "/video_url":
        fields = [item.strip() for item in argument.split("|", 1)]
        if len(fields) != 2 or not all(fields) or not is_valid_telegram_video_url(fields[1]):
            return "Format: /video_url KONTENT_ID | HTTPS_VIDEO_URL", None
        with get_db() as db:
            result = db.execute(
                "UPDATE content SET video_url=? WHERE id=?",
                (fields[1], fields[0]),
            )
        if not result.rowcount:
            return "Kontent ID topilmadi.", None
        bump_catalog_revision()
        return "Video URL saqlandi.", None
    if command == "/users":
        with get_db() as db:
            rows = db.execute(
                """SELECT public_id,provider,subscription_status,created_at
                   FROM accounts ORDER BY created_at DESC LIMIT 10"""
            ).fetchall()
        if not rows:
            return "Foydalanuvchilar topilmadi.", None
        return "\n".join(
            f"{row['public_id'] or 'ID yo‘q'} · {row['provider'] or 'hisob'} · "
            f"{row['subscription_status'] or 'holat yo‘q'}"
            for row in rows
        ), None
    if command == "/user":
        if not re.fullmatch(r"\d{7}", argument):
            return "Format: /user 7_XONALI_ID", None
        with get_db() as db:
            row = db.execute(
                """SELECT public_id,provider,subscription_status,subscription_end,created_at
                   FROM accounts WHERE public_id=?""",
                (argument,),
            ).fetchone()
        if not row:
            return "Foydalanuvchi topilmadi.", None
        return (
            f"ID: {row['public_id']}\nTuri: {row['provider'] or 'hisob'}\n"
            f"Obuna: {row['subscription_status'] or 'noma’lum'}\n"
            f"Tugash sanasi: {row['subscription_end'] or 'yo‘q'}\n"
            f"Ro‘yxatdan o‘tgan: {row['created_at'] or 'noma’lum'}"
        ), None
    if command == "/errors":
        with get_db() as db:
            rows = db.execute(
                """SELECT id,error_type,path,message,created_at FROM application_errors
                   WHERE resolved=0 ORDER BY created_at DESC LIMIT 5"""
            ).fetchall()
        if not rows:
            return "Yechilmagan xatolar yo‘q.", None
        return "\n\n".join(
            f"{row['error_type']} · {row['path'] or '/'}\n{row['message'][:400]}\n"
            f"ID: {row['id']} · /resolve_error {row['id']}"
            for row in rows
        )[:4000], None
    if command == "/resolve_error":
        if not argument:
            return "Format: /resolve_error XATOLIK_ID", None
        with get_db() as db:
            result = db.execute(
                "UPDATE application_errors SET resolved=1 WHERE id=?",
                (argument,),
            )
        return ("Xatolik yechildi deb belgilandi." if result.rowcount else "Xatolik topilmadi."), None
    if command == "/comments":
        with get_db() as db:
            rows = db.execute(
                """SELECT COALESCE(c.title,'Kontent') AS content_title,cm.text,cm.created_at
                   FROM comments cm LEFT JOIN content c ON c.id=cm.content_id
                   ORDER BY cm.created_at DESC LIMIT 5"""
            ).fetchall()
        if not rows:
            return "Izohlar topilmadi.", None
        return "\n\n".join(
            f"{row['content_title']}: {row['text'][:300]}"
            for row in rows
        )[:4000], None
    if command == "/notify":
        if not argument:
            return "Format: /notify Xabar matni", None
        if len(argument) > 1000:
            return "Xabar 1000 belgidan oshmasligi kerak.", None
        with get_db() as db:
            recipients = [
                row["subject"] for row in db.execute(
                    """SELECT DISTINCT subject FROM account_identities
                       WHERE LOWER(provider)='telegram' LIMIT 500"""
                ).fetchall()
            ]
        if not recipients:
            return "Telegram botga ulangan foydalanuvchilar topilmadi.", None
        threading.Thread(
            target=telegram_bot_broadcast,
            args=(settings.get("bot_token") or os.environ.get("TELEGRAM_BOT_TOKEN", ""), recipients, argument),
            daemon=True,
        ).start()
        return f"Xabar {len(recipients)} ta Telegram hisobiga yuborish navbatiga qo‘yildi.", None
    return None


def is_valid_telegram_video_url(value):
    try:
        parsed_url = urlparse(value)
    except ValueError:
        return False
    return (
        value.startswith("/media/") and not value.startswith("//")
    ) or (
        parsed_url.scheme in ("http", "https")
        and bool(parsed_url.hostname)
        and not parsed_url.username
        and not parsed_url.password
    )


def telegram_bot_broadcast(bot_token, recipients, text):
    failures = 0
    for chat_id in recipients:
        try:
            telegram_bot_send_message(bot_token, chat_id, text)
        except RuntimeError:
            failures += 1
            app.logger.warning("Telegram broadcast delivery failed")
        time.sleep(0.05)
    if failures:
        app.logger.warning("Telegram broadcast had %s failed deliveries", failures)


def telegram_bot_link_account(subject, code):
    now = datetime.utcnow()
    with get_db() as db:
        db.execute("BEGIN IMMEDIATE")
        link_code = db.execute(
            "SELECT account_id,expires_at FROM telegram_link_codes WHERE code=?",
            (code,),
        ).fetchone()
        if not link_code or link_code["expires_at"] <= now.isoformat():
            return False, "Ulash havolasi eskirgan yoki noto‘g‘ri. Sayt profilidan yangi havola oling."
        identity = db.execute(
            """SELECT account_id FROM account_identities
               WHERE LOWER(provider)='telegram' AND subject=?""",
            (subject,),
        ).fetchone()
        if identity and identity["account_id"] != link_code["account_id"]:
            return False, "Bu Telegram akkaunti boshqa sayt hisobiga ulangan."
        if not identity:
            db.execute(
                """INSERT INTO account_identities (provider,subject,account_id,created_at)
                   VALUES ('Telegram',?,?,?)""",
                (subject, link_code["account_id"], now.isoformat()),
            )
        db.execute("DELETE FROM telegram_link_codes WHERE code=?", (code,))
    return True, "Telegram akkauntingiz sayt hisobiga ulandi. Hisobni tekshirish uchun 7 xonali ID yuboring."


def telegram_bot_get_identity_account(subject):
    with get_db() as db:
        return db.execute(
            """SELECT a.* FROM account_identities i
               JOIN accounts a ON a.id=i.account_id
               WHERE LOWER(i.provider)='telegram' AND i.subject=?""",
            (subject,),
        ).fetchone()


def telegram_bot_account_status(subject, public_id):
    account = telegram_bot_get_identity_account(subject)
    if not account:
        return (
            "Telegram akkauntingiz sayt hisobiga ulanmagan. Saytda Profil → Sozlamalar → "
            "“Telegram botni bog‘lash” tugmasini bosing, keyin botdagi havolani oching."
        )
    if account["public_id"] != public_id:
        return "Bu ID sizning Telegram akkauntingizga ulanmagan. O‘z hisobingizdagi 7 xonali ID’ni yuboring."

    with get_db() as db:
        payments = db.execute(
            """SELECT p.amount,p.status,p.created_at,p.plan_id,pl.name AS plan_name
               FROM payments p LEFT JOIN plans pl ON pl.id=p.plan_id
               WHERE p.account_id=? ORDER BY p.created_at DESC LIMIT 3""",
            (account["id"],),
        ).fetchall()
    subscription_end = account["subscription_end"] or ""
    try:
        premium_active = (
            account["subscription_status"] == "paid"
            and bool(subscription_end)
            and datetime.fromisoformat(subscription_end) > datetime.utcnow()
        )
    except (TypeError, ValueError):
        premium_active = False
    try:
        balance = f"{int(Decimal(str(account['balance'] or '0'))):,}".replace(",", " ")
    except (InvalidOperation, TypeError, ValueError):
        balance = "ma’lumot mavjud emas"

    lines = [
        f"✅ ID {account['public_id']} tasdiqlandi.",
        f"Balans: {balance} so‘m",
        f"Premium: {'faol' if premium_active else 'faol emas'}"
        + (f" (tugash sanasi: {subscription_end[:10]})" if premium_active else ""),
    ]
    if payments:
        lines.append("Oxirgi to‘lovlar:")
        for payment in payments:
            labels = {
                "paid": "to‘landi",
                "pending": "kutilmoqda — bank tasdig‘i kelmadi",
                "rejected": "rad etildi",
            }
            amount = str(payment["amount"] or "0")
            try:
                amount = f"{int(Decimal(amount)):,}".replace(",", " ")
            except (InvalidOperation, TypeError, ValueError):
                pass
            title = payment["plan_name"] or (
                "Balans to‘ldirish" if payment["plan_id"] == "balance" else "To‘lov"
            )
            lines.append(f"• {title}: {amount} so‘m — {labels.get(payment['status'], payment['status'])}")
    else:
        lines.append("Hozircha to‘lovlar topilmadi.")
    lines.append("To‘lov bank tomonidan tasdiqlangach holat avtomatik yangilanadi. /help")
    return "\n".join(lines)


def telegram_bot_download_reply(chat_id, video_id, settings):
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", str(video_id or "")):
        return None

    with get_db() as db:
        owner = db.execute(
            """SELECT id,title,download_url,backup_video_url,video_url
               FROM content WHERE id=? AND active=1""",
            (video_id,),
        ).fetchone()
        owner_type = "content"
        title = owner["title"] if owner else ""
        if not owner:
            owner = db.execute(
                """SELECT e.id,e.title,e.backup_video_url,e.video_url,
                          c.title AS content_title
                   FROM episodes e JOIN content c ON c.id=e.content_id
                   WHERE e.id=? AND c.active=1""",
                (video_id,),
            ).fetchone()
            owner_type = "episode"
            if owner:
                title = f"{owner['content_title']} — {owner['title']}"
        if not owner:
            return chat_id, "Video topilmadi yoki hozir yuklab olish mumkin emas."

        source_url = next(
            (
                str(owner[key] or "").strip()
                for key in ("download_url", "backup_video_url", "video_url")
                if key in owner.keys()
                and isinstance(owner[key], str)
                and is_valid_telegram_video_url(owner[key])
            ),
            "",
        )

    if not source_url:
        return chat_id, "Bu video uchun yuklab olish manzili mavjud emas."

    if source_url.startswith("/media/") or is_r2_video_url(source_url):
        base_url = str(
            settings.get("telegram_webhook_base_url") or TELEGRAM_WEBHOOK_BASE_URL
        ).strip().rstrip("/")
        parsed_base_url = urlparse(base_url)
        if parsed_base_url.scheme != "https" or not parsed_base_url.netloc:
            return chat_id, "Saytning HTTPS manzili sozlanmagan. Admin paneldan tekshiring."
        download_url = f"{base_url}/download-video/{owner_type}/{video_id}"
    else:
        download_url = source_url

    return (
        chat_id,
        f"“{title}” videosini yuklab olish uchun tugmani bosing.",
        {"inline_keyboard": [[{"text": "⬇️ Videoni yuklab olish", "url": download_url}]]},
    )


def telegram_bot_message_reply(message, settings=None):
    chat = message.get("chat") or {}
    sender = message.get("from") or {}
    if chat.get("type") != "private" or sender.get("is_bot"):
        return None
    chat_id = chat.get("id")
    subject = str(sender.get("id", "")).strip()
    text = str(message.get("text", "")).strip()
    if chat_id is None or not subject.isdigit() or not text:
        return None

    parts = text.split(maxsplit=1)
    command = parts[0].split("@", 1)[0].casefold()
    argument = parts[1].strip() if len(parts) > 1 else ""
    if command == "/myid":
        return chat_id, f"Telegram ID: {subject}. Uni admin paneldagi Telegram bot bo‘limiga kiriting."
    settings = settings if settings is not None else get_settings()
    is_admin = telegram_bot_is_admin(subject, settings)
    if command in ("/admin", "/menu") and not is_admin:
        return chat_id, "Sizga admin ruxsati berilmagan. Admin panel egasiga murojaat qiling."
    if is_admin:
        admin_reply = telegram_bot_admin_reply(subject, text, settings)
        if admin_reply:
            return chat_id, admin_reply[0], admin_reply[1]
    if command == "/start":
        if argument.startswith("link_"):
            code = argument[5:]
            if not re.fullmatch(r"[A-Za-z0-9_-]{20,64}", code):
                return chat_id, "Ulash havolasi noto‘g‘ri. Sayt profilidan yangi havola oling."
            _, reply = telegram_bot_link_account(subject, code)
            return chat_id, reply
        if re.fullmatch(r"[A-Za-z0-9_-]{1,64}", argument):
            return telegram_bot_download_reply(chat_id, argument, settings)
        if not telegram_bot_get_identity_account(subject):
            return chat_id, (
                "KINOON yordam botiga xush kelibsiz. Hisobingizni himoyalash uchun avval "
                "saytda Profil → Sozlamalar → “Telegram botni bog‘lash” tugmasini bosing. "
                "Ulangach, bot 7 xonali ID’ingizni so‘raydi."
            )
        return chat_id, "Hisob/to‘lov holatini tekshirish uchun saytdagi 7 xonali ID raqamingizni yuboring. /help"
    if command in ("/help", "yordam", "help"):
        return chat_id, (
            "KINOON bot yordam:\n"
            "• Hisobni ulash: saytda Profil → Sozlamalar → “Telegram botni bog‘lash”.\n"
            "• To‘lov va balansni tekshirish: botga 7 xonali hisob ID’ingizni yuboring.\n"
            "• /status — ulangan hisob holati; /help — shu yo‘riqnoma.\n"
            "To‘lov faqat bankning tasdiqlangan server xabari kelgach balansga tushadi. "
            "Botga parol, karta raqami yoki SMS-kod yubormang."
        )
    if command in ("/status", "/payment", "/balance"):
        account = telegram_bot_get_identity_account(subject)
        if not account:
            return chat_id, (
                "Hisob ulanmagan. Saytda Profil → Sozlamalar → “Telegram botni bog‘lash” "
                "tugmasidan boshlang. /help"
            )
        public_id = argument or account["public_id"]
        if not re.fullmatch(r"\d{7}", public_id):
            return chat_id, "7 xonali hisob ID yuboring yoki /help ni oching."
        return chat_id, telegram_bot_account_status(subject, public_id)
    if re.fullmatch(r"\d{7}", text):
        return chat_id, telegram_bot_account_status(subject, text)
    return chat_id, "7 xonali hisob ID raqamingizni yuboring. Buyruqlar va yo‘riqnoma: /help"


def telegram_bot_callback_reply(callback_query, bot_token, settings):
    sender = callback_query.get("from") or {}
    chat = ((callback_query.get("message") or {}).get("chat") or {})
    sender_id = str(sender.get("id", "")).strip()
    chat_id = chat.get("id")
    callback_id = callback_query.get("id")
    data = str(callback_query.get("data", ""))
    if chat.get("type") != "private" or chat_id is None:
        return
    if not telegram_bot_is_admin(sender_id, settings):
        telegram_api_request(bot_token, "answerCallbackQuery", {
            "callback_query_id": callback_id,
            "text": "Admin ruxsati kerak.",
            "show_alert": True,
        })
        return

    if data == "admin:cancel":
        reply = ("Amal bekor qilindi.", None)
    elif data.startswith("admin:delconfirm:"):
        content_id = data[len("admin:delconfirm:"):]
        with get_db() as db:
            item = db.execute(
                "SELECT id,title FROM content WHERE id=? AND type='anime'",
                (content_id,),
            ).fetchone()
            if item:
                db.execute("DELETE FROM episodes WHERE content_id=?", (content_id,))
                db.execute("DELETE FROM shorts WHERE content_id=?", (content_id,))
                db.execute("DELETE FROM content WHERE id=?", (content_id,))
        if item:
            bump_catalog_revision()
            reply = (f"Anime o‘chirildi: {item['title']}", None)
        else:
            reply = ("Anime topilmadi yoki oldin o‘chirilgan.", None)
    elif data.startswith("admin:"):
        section = data.split(":", 1)[1]
        guidance = TELEGRAM_ADMIN_GUIDANCE.get(section)
        reply = (guidance, None) if guidance else ("Bo‘lim topilmadi.", None)
    else:
        reply = ("Amal tanilmadi. /admin menyusini oching.", None)

    telegram_api_request(bot_token, "answerCallbackQuery", {
        "callback_query_id": callback_id,
    })
    telegram_bot_send_message(bot_token, chat_id, reply[0], reply[1])


def process_telegram_webhook(update, bot_token, bot_settings, update_scope):
    if not isinstance(update, dict) or not str(update.get("update_id", "")).isdigit():
        return jsonify({"ok": False, "error": "Telegram update noto‘g‘ri"}), 400

    update_id = f"{update_scope}:{update['update_id']}"
    message = update.get("message")
    callback_query = update.get("callback_query")
    if not isinstance(message, dict) and not isinstance(callback_query, dict):
        return jsonify({"ok": True})
    with get_db() as db:
        inserted = db.execute(
            "INSERT OR IGNORE INTO telegram_bot_updates (update_id,received_at) VALUES (?,?)",
            (update_id, datetime.utcnow().isoformat()),
        )
        if inserted.rowcount == 0:
            return jsonify({"ok": True, "duplicate": True})

    try:
        if isinstance(callback_query, dict):
            telegram_bot_callback_reply(callback_query, bot_token, bot_settings)
            return jsonify({"ok": True})
        reply = telegram_bot_message_reply(message, bot_settings)
        if reply:
            telegram_bot_send_message(
                bot_token,
                reply[0],
                reply[1],
                reply[2] if len(reply) > 2 else None,
            )
    except DATABASE_ERROR_TYPES:
        with get_db() as db:
            db.execute("DELETE FROM telegram_bot_updates WHERE update_id=?", (update_id,))
        return jsonify({"ok": False, "error": "Telegram xabarini qayta ishlashda xatolik"}), 502
    return jsonify({"ok": True})


@app.post("/telegram/webhook")
def telegram_webhook():
    settings = get_settings()
    configured_bot = next(
        (item for item in get_telegram_bots(settings) if item["id"] == "legacy"),
        None,
    )
    if isinstance(settings.get("telegram_bots"), list) and configured_bot:
        supplied_secret = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
        if (
            not configured_bot.get("webhook_active")
            or not configured_bot.get("webhook_secret")
            or not hmac.compare_digest(
                supplied_secret, str(configured_bot["webhook_secret"])
            )
        ):
            return jsonify({"ok": False, "error": "Webhook tasdiqlanmadi"}), 403
        bot_settings = {
            **settings,
            "bot_token": configured_bot["token"],
            "bot_username": configured_bot["username"],
            "telegram_admin_ids": configured_bot.get("admin_ids", []),
        }
        return process_telegram_webhook(
            request.get_json(silent=True),
            configured_bot["token"],
            bot_settings,
            "legacy",
        )
    bot_token = os.environ.get("TELEGRAM_BOT_TOKEN") or settings.get("bot_token", "")
    secret_token = str(settings.get("telegram_webhook_secret", ""))
    if not bot_token or not secret_token:
        return jsonify({"ok": False, "error": "Telegram webhook sozlanmagan"}), 503
    supplied_secret = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
    if not hmac.compare_digest(supplied_secret, secret_token):
        return jsonify({"ok": False, "error": "Webhook tasdiqlanmadi"}), 403
    update = request.get_json(silent=True)
    return process_telegram_webhook(update, bot_token, settings, "legacy")


@app.post("/telegram/webhook/<bot_id>")
def telegram_multi_bot_webhook(bot_id):
    settings = get_settings()
    bot = next((item for item in get_telegram_bots(settings) if item["id"] == bot_id), None)
    if not bot or not bot.get("webhook_active") or not bot.get("webhook_secret"):
        return jsonify({"ok": False, "error": "Telegram bot webhook sozlanmagan"}), 503
    supplied_secret = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
    if not hmac.compare_digest(supplied_secret, str(bot["webhook_secret"])):
        return jsonify({"ok": False, "error": "Webhook tasdiqlanmadi"}), 403
    bot_settings = {
        **settings,
        "bot_token": bot["token"],
        "bot_username": bot["username"],
        "telegram_admin_ids": bot.get("admin_ids", []),
    }
    return process_telegram_webhook(
        request.get_json(silent=True),
        bot["token"],
        bot_settings,
        bot_id,
    )


@app.post("/api/logout")
def logout():
    session.clear()
    return jsonify({"ok": True})


@app.get("/api/subscription")
def subscription_status():
    if not session.get("authenticated") or not session.get("account_id"):
        return jsonify({"ok": False, "error": "Avval tizimga kiring"}), 401
    account = get_or_create_account(session.get("provider", ""))
    end = datetime.fromisoformat(account["subscription_end"]) if account["subscription_end"] else datetime.utcnow()
    remaining = max(0, (end - datetime.utcnow()).days)
    balance = float(account["balance"] or 0)
    return jsonify({
        "ok": True,
        "status": account["subscription_status"],
        "remaining_days": remaining,
        "trial": account["subscription_status"] == "trial",
        "public_id": account["public_id"] or "",
        "balance": balance,
        "display_name": account["display_name"] or "",
        "avatar": account["avatar"] or "",
        "provider": account["provider"] or "ID",
        "has_password": bool(account["password_hash"]),
    })


@app.post("/admin/content")
def admin_content_save():
    if not session.get("admin_authenticated"):
        return jsonify({"ok": False, "error": "Admin sessiyasi kerak"}), 403
    data = request.form.to_dict() if request.mimetype == "multipart/form-data" else request.get_json(silent=True) or {}
    prefer_local_media = str(data.get("server_media_fallback", "")).strip() == "1"
    content_id = str(data.get("id", "")).strip() or str(uuid.uuid4())
    bunny_video_id = str(data.get("bunny_video_id", "")).strip()
    if not str(data.get("title", "")).strip():
        return jsonify({"ok": False, "error": "Nomi majburiy"}), 400
    content_type = str(data.get("type", "movie")).strip()
    if content_type not in {"movie", "serial", "anime"}:
        return jsonify({"ok": False, "error": "Kontent bo‘limi noto‘g‘ri"}), 400
    try:
        min_age = int(data.get("min_age", 0) or 0)
    except (TypeError, ValueError):
        return jsonify({"ok": False, "error": "Yosh toifasini tanlang"}), 400
    if min_age not in (0, 7, 12, 16, 18):
        return jsonify({"ok": False, "error": "Yosh toifasi 0+, 7+, 12+, 16+ yoki 18+ bo‘lishi kerak"}), 400
    if bunny_video_id:
        try:
            verify_bunny_video_ready(bunny_video_id, data.get("video_url", ""))
        except BunnySyncError as error:
            return jsonify({"ok": False, "error": str(error)}), 409
    genre = str(data.get("genre", "")).strip()
    content_language = str(
        data.get("language", data.get("movie_language", ""))
    ).strip()
    if content_language not in MOVIE_LANGUAGE_LABELS:
        content_language = ""
    screenshot_urls = [
        line.strip()
        for line in str(data.get("screenshots", "")).splitlines()
        if line.strip()
    ]
    if len(screenshot_urls) > 15:
        return jsonify({"ok": False, "error": "Ko‘pi bilan 15 ta screenshot URL kiriting"}), 400
    try:
        poster_upload = save_admin_media_upload(
            request.files.get("poster_file"), "poster", prefer_local=prefer_local_media
        )
        video_upload = save_admin_media_upload(
            request.files.get("video_file"), "video", prefer_local=prefer_local_media
        )
    except CloudStorageError as error:
        return jsonify({"ok": False, "error": str(error)}), 503
    except (ValueError, OSError, IOError) as error:
        return jsonify({"ok": False, "error": str(error)}), 400
    if poster_upload:
        data["poster"] = poster_upload
    if video_upload:
        data["backup_video_url"] = video_upload
        if not is_bunny_embed_url(data.get("video_url")):
            data["video_url"] = video_upload
    video_url = str(data.get("video_url", "")).strip()
    if video_url:
        try:
            parsed_video_url = urlparse(video_url)
            is_local_media_url = video_url.startswith("/media/") and not video_url.startswith("//")
            is_external_video_url = (
                parsed_video_url.scheme in ("http", "https")
                and bool(parsed_video_url.hostname)
                and not parsed_video_url.username
                and not parsed_video_url.password
            )
        except ValueError:
            is_local_media_url = False
            is_external_video_url = False
        if not (is_local_media_url or is_external_video_url):
            return jsonify({
                "ok": False,
                "error": "Video URL http://, https:// yoki /media/ manzili bo‘lishi kerak",
            }), 400
    details = {
        "original_title": str(data.get("original_title", "")).strip(),
        "russian_title": str(data.get("russian_title", "")).strip(),
        "country": str(data.get("country", "")).strip(),
        "release_date": str(data.get("release_date", "")).strip(),
        "world_premiere": str(data.get("world_premiere", "")).strip(),
        "duration": str(data.get("duration", "")).strip(),
        "director": str(data.get("director", "")).strip(),
        "writer": str(data.get("writer", "")).strip(),
        "producer": str(data.get("producer", "")).strip(),
        "operator": str(data.get("operator", "")).strip(),
        "editor": str(data.get("editor", "")).strip(),
        "cast": str(data.get("cast", "")).strip(),
        "screenshots": "\n".join(screenshot_urls),
        "backdrop": str(data.get("backdrop", "")).strip(),
        "download_url": str(data.get("download_url", "")).strip(),
        "telegram_download_url": str(data.get("telegram_download_url", "")).strip(),
        "google_play_url": str(data.get("google_play_url", "")).strip(),
        "app_store_url": str(data.get("app_store_url", "")).strip(),
        "kp_rating": str(data.get("kp_rating", "")).strip(),
        "imdb_rating": str(data.get("imdb_rating", "")).strip(),
        "kinochilar_rating": str(data.get("kinochilar_rating", "")).strip(),
    }
    if not details["download_url"] and video_url:
        details["download_url"] = video_url
    try:
        with get_db() as db:
            backup_video_url = str(data.get("backup_video_url", "")).strip()
            upload_token = str(data.get("backup_video_token", "")).strip()
            if upload_token:
                backup_video_url = register_r2_video_upload(db, upload_token)
            r2_video_url = video_url if is_r2_video_url(video_url) else ""
            if r2_video_url:
                backup_video_url = r2_video_url
            db.execute("""
            INSERT INTO content (
                id,type,title,year,genre,summary,language,poster,video_url,backup_video_url,quality,active,sort_order,created_at,min_age,
                original_title,russian_title,country,release_date,world_premiere,duration,director,writer,producer,"operator",editor,"cast",screenshots,backdrop,download_url,telegram_download_url,google_play_url,app_store_url,kp_rating,imdb_rating,kinochilar_rating
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(id) DO UPDATE SET
                type=excluded.type,title=excluded.title,year=excluded.year,genre=excluded.genre,summary=excluded.summary,language=excluded.language,
                poster=COALESCE(NULLIF(excluded.poster,''),content.poster),
                video_url=COALESCE(NULLIF(excluded.video_url,''),content.video_url),
                backup_video_url=COALESCE(NULLIF(excluded.backup_video_url,''),content.backup_video_url),
                quality=excluded.quality,
                active=excluded.active,sort_order=excluded.sort_order,min_age=excluded.min_age,
                original_title=excluded.original_title,russian_title=excluded.russian_title,country=excluded.country,
                release_date=excluded.release_date,world_premiere=excluded.world_premiere,duration=excluded.duration,
                director=excluded.director,writer=excluded.writer,producer=excluded.producer,
                "operator"=excluded."operator",editor=excluded.editor,"cast"=excluded."cast",screenshots=excluded.screenshots,
                backdrop=excluded.backdrop,download_url=excluded.download_url,telegram_download_url=excluded.telegram_download_url,
                google_play_url=excluded.google_play_url,app_store_url=excluded.app_store_url,
                kp_rating=excluded.kp_rating,imdb_rating=excluded.imdb_rating,
                kinochilar_rating=excluded.kinochilar_rating
            """, (
                content_id, content_type, str(data.get("title", "")).strip(),
                str(data.get("year", "")).strip(), genre,
                str(data.get("summary", "")).strip(), content_language,
                str(data.get("poster", "")).strip(), video_url, backup_video_url,
                str(data.get("quality", "4K")).strip(), int(data.get("active", 1)),
                int(data.get("sort_order", 0)), datetime.utcnow().isoformat(), min_age,
                details["original_title"], details["russian_title"], details["country"], details["release_date"],
                details["world_premiere"], details["duration"],
                details["director"], details["writer"], details["producer"], details["operator"],
                details["editor"], details["cast"], details["screenshots"], details["backdrop"],
                details["download_url"], details["telegram_download_url"], details["google_play_url"], details["app_store_url"],
                details["kp_rating"], details["imdb_rating"], details["kinochilar_rating"],
            ))
            sync_job = enqueue_bunny_video_sync(
                db,
                "content",
                content_id,
                content_id,
                str(data.get("title", "")).strip(),
                r2_video_url,
            )
            saved_content = db.execute(
                "SELECT * FROM content WHERE id=?",
                (content_id,),
            ).fetchone()
            sync_status = db.execute(
                """SELECT id,status,progress,attempts,last_error,bunny_video_id,bunny_url,updated_at
                   FROM video_sync_jobs
                   WHERE owner_type='content' AND owner_id=? AND r2_public_url=?
                   ORDER BY updated_at DESC LIMIT 1""",
                (content_id, r2_video_url),
            ).fetchone()
    except CloudStorageError as error:
        return jsonify({"ok": False, "error": str(error)}), 502
    except DATABASE_ERROR_TYPES as error:
        app.logger.exception("Admin content save failed")
        return jsonify({
            "ok": False,
            "error": f"Ma’lumotlar bazasiga saqlashda xato: {describe_r2_error(error)}",
        }), 500
    bump_catalog_revision()
    content_result = dict(saved_content)
    content_result["video_sync_job"] = dict(sync_status) if sync_status else None
    return jsonify({
        "ok": True,
        "id": content_id,
        "sync": sync_job,
        "content": content_result,
    })


@app.post("/admin/premium-content")
def admin_premium_content_save():
    if not session.get("admin_authenticated"):
        return jsonify({"ok": False, "error": "Admin sessiyasi kerak"}), 403
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not isinstance(data.get("content_ids"), list):
        return jsonify({"ok": False, "error": "Video tanlovi noto‘g‘ri"}), 400

    content_ids = []
    for content_id in data["content_ids"]:
        if not isinstance(content_id, str) or not content_id.strip():
            return jsonify({"ok": False, "error": "Video tanlovi noto‘g‘ri"}), 400
        if content_id not in content_ids:
            content_ids.append(content_id)

    with get_db() as db:
        uploaded_ids = {
            row["id"]
            for row in db.execute(
                "SELECT id,video_url FROM content WHERE type IN ('movie','serial','anime')"
            ).fetchall()
            if is_uploaded_video_url(row["video_url"])
        }
        if not set(content_ids).issubset(uploaded_ids):
            return jsonify({
                "ok": False,
                "error": "Faqat yuklangan video fayllarini tanlash mumkin",
            }), 400
        for content_id in uploaded_ids:
            db.execute("UPDATE content SET premium=0 WHERE id=?", (content_id,))
        for content_id in content_ids:
            db.execute("UPDATE content SET premium=1 WHERE id=?", (content_id,))
    bump_catalog_revision()
    return jsonify({"ok": True, "count": len(content_ids)})


@app.get("/download/<path:filename>")
def download_uploaded_media(filename):
    media_root = MEDIA_UPLOAD_DIR.resolve()
    target = (media_root / filename).resolve()
    try:
        target.relative_to(media_root)
    except ValueError:
        return jsonify({"ok": False, "error": "Fayl manzili noto‘g‘ri."}), 400
    if not target.is_file():
        return jsonify({"ok": False, "error": "Yuklab olinadigan fayl topilmadi."}), 404
    response = send_file(
        target,
        as_attachment=True,
        download_name=target.name,
        mimetype=mimetypes.guess_type(target.name)[0] or "application/octet-stream",
        conditional=True,
    )
    response.headers["X-KINOON-Download"] = "attachment"
    return response


@app.get("/download-video/<owner_type>/<owner_id>")
def download_video_resource(owner_type, owner_id):
    if owner_type == "content":
        query = """SELECT title,download_url,video_url,backup_video_url
                   FROM content WHERE id=?"""
    elif owner_type == "episode":
        query = """SELECT title,'' AS download_url,video_url,backup_video_url
                   FROM episodes WHERE id=?"""
    else:
        return jsonify({"ok": False, "error": "Video turi noto‘g‘ri."}), 400

    try:
        with get_db() as db:
            owner = db.execute(query, (owner_id,)).fetchone()
            if not owner:
                return jsonify({"ok": False, "error": "Video topilmadi."}), 404

            for source_url in (
                owner["download_url"],
                owner["backup_video_url"],
                owner["video_url"],
            ):
                if (
                    isinstance(source_url, str)
                    and source_url.startswith("/media/")
                    and not source_url.startswith("//")
                ):
                    return download_uploaded_media(source_url[len("/media/"):])
                if not is_r2_video_url(source_url):
                    continue
                media = db.execute(
                    """SELECT storage_key,content_type,byte_size
                       FROM r2_media_objects WHERE public_url=?""",
                    (source_url,),
                ).fetchone()
                if media:
                    break
            else:
                return jsonify({
                    "ok": False,
                    "error": "Yuklab olinadigan video fayli topilmadi.",
                }), 404

        stored_object = r2_client().get_object(
            Bucket=R2_BUCKET_NAME,
            Key=media["storage_key"],
        )
    except DATABASE_ERROR_TYPES:
        app.logger.exception("Downloadable video lookup failed")
        return jsonify({"ok": False, "error": "Video ma’lumotini olib bo‘lmadi."}), 500
    except (BotoCoreError, ClientError, OSError):
        app.logger.exception("Cloud video download failed")
        return jsonify({"ok": False, "error": "Video faylini yuklab bo‘lmadi."}), 502

    body = stored_object["Body"]

    def stream_object():
        try:
            yield from body.iter_chunks(chunk_size=1024 * 1024)
        finally:
            body.close()

    extension = Path(media["storage_key"]).suffix
    filename = secure_filename(owner["title"]) or "video"
    if extension and not filename.lower().endswith(extension.lower()):
        filename = f"{filename}{extension}"
    response = Response(
        stream_object(),
        mimetype=stored_object.get("ContentType") or media["content_type"],
        direct_passthrough=True,
    )
    response.headers["Content-Disposition"] = f'attachment; filename="{filename}"'
    response.headers["Content-Length"] = str(
        stored_object.get("ContentLength") or media["byte_size"]
    )
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["X-KINOON-Download"] = "attachment"
    return response


@app.get("/media/<path:filename>")
def uploaded_media(filename):
    if DATABASE_URL:
        with get_db() as db:
            media = db.execute(
                "SELECT object_oid,content_type,byte_size FROM media_objects WHERE path=?",
                (filename,),
            ).fetchone()
        if media:
            size = int(media["byte_size"])
            start = 0
            end = size - 1
            status_code = 200
            range_header = request.headers.get("Range")
            if range_header:
                match = re.fullmatch(r"bytes=(\d*)-(\d*)", range_header.strip())
                if not match or (not match.group(1) and not match.group(2)):
                    return Response(
                        status=416,
                        headers={"Content-Range": f"bytes */{size}", "Accept-Ranges": "bytes"},
                    )
                try:
                    if match.group(1):
                        start = int(match.group(1))
                        end = int(match.group(2)) if match.group(2) else end
                    else:
                        suffix_length = int(match.group(2))
                        if suffix_length == 0:
                            raise ValueError
                        start = max(0, size - suffix_length)
                except ValueError:
                    return Response(
                        status=416,
                        headers={"Content-Range": f"bytes */{size}", "Accept-Ranges": "bytes"},
                    )
                if start >= size or start > end:
                    return Response(
                        status=416,
                        headers={"Content-Range": f"bytes */{size}", "Accept-Ranges": "bytes"},
                    )
                end = min(end, size - 1)
                status_code = 206

            def stream_large_object():
                with get_db() as db:
                    large_object = db.raw_connection.lobject(int(media["object_oid"]), "rb")
                    try:
                        large_object.seek(start)
                        remaining = end - start + 1
                        while remaining:
                            chunk = large_object.read(min(1024 * 1024, remaining))
                            if not chunk:
                                break
                            remaining -= len(chunk)
                            yield chunk
                    finally:
                        large_object.close()

            response = Response(
                stream_large_object(),
                status=status_code,
                mimetype=media["content_type"],
            )
            response.headers["Accept-Ranges"] = "bytes"
            response.headers["Content-Length"] = str(end - start + 1)
            if status_code == 206:
                response.headers["Content-Range"] = f"bytes {start}-{end}/{size}"
            if request.args.get("download") == "1":
                response.headers["Content-Disposition"] = (
                    f"attachment; filename=\"{Path(filename).name}\""
                )
            return response
    if request.args.get("download") == "1":
        target = MEDIA_UPLOAD_DIR / filename
        if not target.is_file():
            return jsonify({"ok": False, "error": "Yuklab olinadigan fayl topilmadi."}), 404
        return send_file(
            target,
            as_attachment=True,
            download_name=Path(filename).name,
            mimetype=mimetypes.guess_type(filename)[0] or "application/octet-stream",
            conditional=True,
        )
    response = send_from_directory(MEDIA_UPLOAD_DIR, filename)
    return response


@app.post("/admin/media/restore")
def admin_media_restore():
    if not session.get("admin_authenticated"):
        return jsonify({"ok": False, "error": "Admin sessiyasi kerak"}), 403

    upload = request.files.get("media_file")
    filename = upload.filename if upload else ""
    if (
        not filename
        or secure_filename(filename) != filename
        or "/" in filename
        or "\\" in filename
    ):
        return jsonify({"ok": False, "error": "Fayl nomi noto‘g‘ri"}), 400

    media_urls = (
        f"/media/{filename}",
        f"/media/images/{filename}",
        f"/media/videos/{filename}",
    )
    extension = Path(filename).suffix.lower()
    with get_db() as db:
        poster_row = db.execute(
            "SELECT poster FROM content WHERE poster IN (?,?,?) LIMIT 1", media_urls
        ).fetchone()
        video_row = db.execute(
            """SELECT video_url FROM content WHERE video_url IN (?,?,?)
               UNION SELECT video_url FROM episodes WHERE video_url IN (?,?,?)
               LIMIT 1""",
            (*media_urls, *media_urls),
        ).fetchone()

    media_type = (
        "poster"
        if extension in MEDIA_UPLOAD_EXTENSIONS["poster"] and poster_row
        else "video"
        if extension in MEDIA_UPLOAD_EXTENSIONS["video"] and video_row
        else ""
    )
    if not media_type:
        return jsonify({"ok": True, "skipped": True})
    media_url = poster_row["poster"] if media_type == "poster" else video_row[0]

    upload.stream.seek(0, os.SEEK_END)
    size = upload.stream.tell()
    upload.stream.seek(0)
    if size == 0:
        return jsonify({"ok": False, "error": "Yuklanayotgan fayl bo‘sh"}), 400
    if size > MEDIA_UPLOAD_LIMITS[media_type]:
        max_size = "5 GB" if media_type == "video" else "10 MB"
        return jsonify({
            "ok": False,
            "error": f"{'Video' if media_type == 'video' else 'Poster'} fayli {max_size} dan oshmasligi kerak",
        }), 400

    media_subdirectory = MEDIA_STORAGE_SUBDIRECTORIES[media_type]
    if DATABASE_URL and not R2_CONFIGURED:
        return jsonify({"ok": False, "error": "PostgreSQL ishlatilganda R2 sozlamalari ham kerak."}), 503
    if R2_CONFIGURED:
        relative_path = media_url[len("/media/"):]
        try:
            with get_db() as db:
                existing = db.execute(
                    "SELECT 1 FROM r2_media_objects WHERE path=?",
                    (relative_path,),
                ).fetchone()
                if existing:
                    return jsonify({"ok": True, "already_exists": True})
                public_url = save_r2_media(
                    db,
                    relative_path,
                    upload.stream,
                    size,
                    mimetypes.guess_type(filename)[0] or "application/octet-stream",
                )
                if media_type == "poster":
                    db.execute("UPDATE content SET poster=? WHERE poster=?", (public_url, media_url))
                else:
                    db.execute("UPDATE content SET video_url=? WHERE video_url=?", (public_url, media_url))
                    db.execute("UPDATE episodes SET video_url=? WHERE video_url=?", (public_url, media_url))
        except CloudStorageError as error:
            return jsonify({"ok": False, "error": str(error)}), 503
        except DATABASE_ERROR_TYPES:
            app.logger.exception("R2 media restore metadata write failed")
            return jsonify({"ok": False, "error": "Fayl R2 manziliga saqlanmadi."}), 503
        return jsonify({"ok": True, "restored": True})
    if DATABASE_URL:
        return jsonify({"ok": False, "error": "PostgreSQL ishlatilganda R2 sozlamalari ham kerak."}), 503

    target_directory = (
        MEDIA_UPLOAD_DIR / media_subdirectory
        if media_url == f"/media/{media_subdirectory}/{filename}"
        else MEDIA_UPLOAD_DIR
    )
    target_directory.mkdir(parents=True, exist_ok=True)
    target = target_directory / filename
    if target.exists():
        return jsonify({"ok": True, "already_exists": True})

    temporary = target_directory / f".restore-{uuid.uuid4().hex}.tmp"
    try:
        upload.save(temporary)
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)
    return jsonify({"ok": True, "restored": True})


@app.errorhandler(413)
def request_entity_too_large(_error):
    return jsonify({
        "ok": False,
        "error": "Video fayli 5 GB, poster rasmi esa 10 MB dan oshmasligi kerak.",
    }), 413


@app.post("/admin/content/delete")
def admin_content_delete():
    if not session.get("admin_authenticated"):
        return jsonify({"ok": False, "error": "Admin sessiyasi kerak"}), 403
    data = request.get_json(silent=True) or {}
    content_id = str(data.get("id", "")).strip()
    if not content_id:
        return jsonify({"ok": False, "error": "Kontent tanlanmadi"}), 400
    with get_db() as db:
        db.execute("DELETE FROM episodes WHERE content_id=?", (content_id,))
        db.execute("DELETE FROM shorts WHERE content_id=?", (content_id,))
        deleted = db.execute("DELETE FROM content WHERE id=?", (content_id,))
    if deleted.rowcount == 0:
        return jsonify({"ok": False, "error": "Kontent topilmadi"}), 404
    bump_catalog_revision()
    return jsonify({"ok": True})


@app.get("/admin/catalog/status")
def admin_catalog_status():
    if not session.get("admin_authenticated"):
        return jsonify({"ok": False, "error": "Admin sessiyasi kerak"}), 403
    settings = get_settings()
    completed = settings.get("catalog_import_version") == 1
    return jsonify({
        "ok": True,
        "completed": completed,
        "imported": settings.get("catalog_import_counts", {}) if completed else {},
    })


@app.post("/admin/catalog/import")
def admin_catalog_import():
    if not session.get("admin_authenticated"):
        return jsonify({"ok": False, "error": "Admin sessiyasi kerak"}), 403

    settings = get_settings()
    if settings.get("catalog_import_version") == 1:
        return jsonify({
            "ok": True,
            "already_imported": True,
            "imported": settings.get("catalog_import_counts", {"movie": 0, "serial": 0, "anime": 0, "episodes": 0}),
        })

    catalog = json.loads(OFFICIAL_CATALOG_FILE.read_text(encoding="utf-8"))
    items = catalog["items"]
    episodes = catalog["episodes"]
    imported = {"movie": 0, "serial": 0, "anime": 0, "episodes": 0}
    content_ids = {item["id"] for item in items}

    with get_db() as db:
        for sort_order, item in enumerate(items, start=1):
            content_type = item["type"]
            video_id = item["video_id"]
            if content_type not in ("movie", "serial", "anime"):
                raise ValueError(f"Noto'g'ri katalog turi: {content_type}")
            if not re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id):
                raise ValueError(f"Noto'g'ri YouTube video ID: {video_id}")
            video_url = f"https://www.youtube-nocookie.com/embed/{video_id}"
            poster_url = f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg"
            cursor = db.execute("""
                INSERT INTO content (id,type,title,year,genre,language,poster,video_url,quality,active,sort_order,created_at)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(id) DO NOTHING
            """, (
                item["id"], content_type, item["title"], item.get("year", ""),
                item.get("genre", ""), item.get("language", ""), poster_url,
                video_url, "HD", 1, sort_order, datetime.utcnow().isoformat(),
            ))
            imported[content_type] += cursor.rowcount

        for episode in episodes:
            content_id = episode["content_id"]
            video_id = episode["video_id"]
            if content_id not in content_ids:
                raise ValueError(f"Serial katalogda yo'q: {content_id}")
            if not re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id):
                raise ValueError(f"Noto'g'ri YouTube video ID: {video_id}")
            episode_id = (
                f"{content_id}-s{int(episode['season']):02d}"
                f"-e{int(episode['episode_number']):03d}"
            )
            cursor = db.execute("""
                INSERT INTO episodes (id,content_id,title,season,episode_number,video_url,sort_order)
                VALUES (?,?,?,?,?,?,?)
                ON CONFLICT(id) DO NOTHING
            """, (
                episode_id, content_id, episode["title"], int(episode["season"]),
                int(episode["episode_number"]),
                f"https://www.youtube-nocookie.com/embed/{video_id}",
                int(episode["episode_number"]),
            ))
            imported["episodes"] += cursor.rowcount

    settings = get_settings()
    settings["catalog_import_completed"] = True
    settings["catalog_import_version"] = 1
    settings["catalog_import_counts"] = imported
    bump_catalog_revision(settings)
    return jsonify({"ok": True, "imported": imported})


@app.post("/admin/plans")
def admin_plan_save():
    if not session.get("admin_authenticated"):
        return jsonify({"ok": False, "error": "Admin sessiyasi kerak"}), 403
    data = request.get_json(silent=True) or {}
    plan_id = str(data.get("id", "")).strip()
    if not plan_id:
        return jsonify({"ok": False, "error": "Tarif tanlanmadi"}), 400
    with get_db() as db:
        db.execute(
            "UPDATE plans SET name=?,days=?,price=?,active=? WHERE id=?",
            (str(data["name"]).strip(), int(data["days"]), str(data["price"]).strip(),
             int(data.get("active", 1)), plan_id),
        )
    return jsonify({"ok": True})


@app.post("/admin/episode")
def admin_episode_save():
    if not session.get("admin_authenticated"):
        return jsonify({"ok": False, "error": "Admin sessiyasi kerak"}), 403
    data = request.form.to_dict() if request.mimetype == "multipart/form-data" else request.get_json(silent=True) or {}
    prefer_local_media = str(data.get("server_media_fallback", "")).strip() == "1"
    episode_id = str(data.get("id", "")).strip() or str(uuid.uuid4())
    bunny_video_id = str(data.get("bunny_video_id", "")).strip()
    content_id = str(data.get("content_id", "")).strip()
    content_type = str(data.get("content_type", "")).strip()
    content_title = str(data.get("content_title", "")).strip()
    if not content_id:
        return jsonify({"ok": False, "error": "Serial yoki anime tanlanmagan"}), 400
    title = str(data.get("title", "")).strip()
    try:
        season = int(data.get("season", 1))
        episode_number = int(data.get("episode_number", 1))
        sort_order = int(data.get("sort_order", 0))
    except (TypeError, ValueError):
        return jsonify({"ok": False, "error": "Qism, mavsum yoki tartib raqami noto‘g‘ri"}), 400
    if not title or season < 1 or episode_number < 1 or sort_order < 0:
        return jsonify({"ok": False, "error": "Qism nomi va raqamlarini to‘g‘ri kiriting"}), 400
    try:
        with get_db() as db:
            parent = db.execute(
                "SELECT id,type,title FROM content WHERE id=?",
                (content_id,),
            ).fetchone()
            if not parent and content_title:
                supported_types = ("movie", "serial", "anime")
                lookup_types = (
                    (content_type,)
                    if content_type in supported_types
                    else supported_types
                )
                placeholders = ",".join("?" for _ in lookup_types)
                candidates = db.execute(
                    f"""SELECT id,type,title FROM content
                        WHERE type IN ({placeholders})""",
                    lookup_types,
                ).fetchall()
                normalized_title = normalize_episode_parent_title(content_title)
                matches = [
                    candidate for candidate in candidates
                    if normalize_episode_parent_title(candidate["title"]) == normalized_title
                ]
                if len(matches) == 1:
                    parent = matches[0]
                    content_id = str(parent["id"])
                    if content_type not in supported_types:
                        content_type = str(parent["type"])
                elif len(matches) > 1:
                    return jsonify({
                        "ok": False,
                        "error": "Bu nomdagi bir nechta kontent topildi. Yangilangan ro‘yxatdan tanlang.",
                    }), 409
    except DATABASE_ERROR_TYPES as error:
        app.logger.exception("Episode parent lookup failed")
        return jsonify({
            "ok": False,
            "error": f"Qism bog‘lanadigan serial yoki anime tekshiruvida xato: {describe_r2_error(error)}",
        }), 500
    if not parent:
        return jsonify({
            "ok": False,
            "error": "Tanlangan serial yoki anime bazada topilmadi. Ro‘yxatni yangilab qayta tanlang.",
        }), 404
    parent_type = str(parent["type"] if hasattr(parent, "keys") else "").strip()
    if content_type and parent_type not in {"", content_type}:
        return jsonify({
            "ok": False,
            "error": "Tanlangan kontent turi serial yoki anime qismi bilan mos emas.",
        }), 400
    if parent_type not in {"movie", "serial", "anime"}:
        return jsonify({
            "ok": False,
            "error": "Qism faqat kino, serial yoki animega qo‘shiladi.",
        }), 400
    if bunny_video_id:
        try:
            verify_bunny_video_ready(bunny_video_id, data.get("video_url", ""))
        except BunnySyncError as error:
            return jsonify({"ok": False, "error": str(error)}), 409
    try:
        video_upload = save_admin_media_upload(
            request.files.get("video_file"), "video", prefer_local=prefer_local_media
        )
    except CloudStorageError as error:
        return jsonify({"ok": False, "error": str(error)}), 503
    except (ValueError, OSError, IOError) as error:
        return jsonify({"ok": False, "error": str(error)}), 400
    if video_upload:
        data["backup_video_url"] = video_upload
        if not is_bunny_embed_url(data.get("video_url")):
            data["video_url"] = video_upload
    try:
        with get_db() as db:
            backup_video_url = str(data.get("backup_video_url", "")).strip()
            upload_token = str(data.get("backup_video_token", "")).strip()
            if upload_token:
                backup_video_url = register_r2_video_upload(db, upload_token)
            video_url = str(data.get("video_url", "")).strip()
            if video_url:
                parsed_video_url = urlparse(video_url)
                is_local_media_url = video_url.startswith("/media/") and not video_url.startswith("//")
                is_external_video_url = (
                    parsed_video_url.scheme in ("http", "https")
                    and bool(parsed_video_url.hostname)
                    and not parsed_video_url.username
                    and not parsed_video_url.password
                )
                if not (is_local_media_url or is_external_video_url):
                    return jsonify({
                        "ok": False,
                        "error": "Qism video manzili http://, https:// yoki /media/ bo‘lishi kerak",
                    }), 400
            r2_video_url = video_url if is_r2_video_url(video_url) else ""
            if r2_video_url:
                backup_video_url = r2_video_url
            parent = db.execute(
                "SELECT id FROM content WHERE id=?",
                (content_id,),
            ).fetchone()
            if not parent:
                return jsonify({
                    "ok": False,
                    "error": "Tanlangan serial yoki anime o‘chirilgan. Qism saqlanmadi.",
                }), 404
            db.execute("""
                INSERT INTO episodes
                    (id,content_id,title,season,episode_number,video_url,backup_video_url,sort_order)
                VALUES (?,?,?,?,?,?,?,?)
                ON CONFLICT(id) DO UPDATE SET
                    content_id=excluded.content_id,title=excluded.title,season=excluded.season,
                    episode_number=excluded.episode_number,
                    video_url=COALESCE(NULLIF(excluded.video_url,''),episodes.video_url),
                    backup_video_url=COALESCE(NULLIF(excluded.backup_video_url,''),episodes.backup_video_url),
                    sort_order=excluded.sort_order
            """, (
                episode_id, content_id, title, season, episode_number,
                video_url, backup_video_url, sort_order,
            ))
            sync_job = enqueue_bunny_video_sync(
                db,
                "episode",
                episode_id,
                content_id,
                title,
                r2_video_url,
            )
            saved_episode = db.execute(
                """SELECT id,content_id,title,season,episode_number,
                          COALESCE(NULLIF(video_url,''),NULLIF(backup_video_url,''),'') AS video_url,
                          backup_video_url,sort_order
                   FROM episodes WHERE id=?""",
                (episode_id,),
            ).fetchone()
    except CloudStorageError as error:
        return jsonify({"ok": False, "error": str(error)}), 502
    except DATABASE_ERROR_TYPES as error:
        app.logger.exception("Admin episode save failed")
        return jsonify({
            "ok": False,
            "error": f"Qism ma’lumotlarini bazaga saqlashda xato: {describe_r2_error(error)}",
        }), 500
    bump_catalog_revision()
    return jsonify({
        "ok": True,
        "id": episode_id,
        "sync": sync_job,
        "episode": dict(saved_episode) if saved_episode else None,
    })


def normalize_episode_parent_title(value):
    normalized = unicodedata.normalize("NFKC", str(value or "")).casefold()
    apostrophe_variants = str.maketrans({
        "\u2018": "'",
        "\u2019": "'",
        "\u02bb": "'",
        "\u02bc": "'",
        "\u0060": "'",
        "\u00b4": "'",
    })
    return " ".join(normalized.translate(apostrophe_variants).split())


@app.get("/admin/episode-content-options")
def admin_episode_content_options():
    if not session.get("admin_authenticated"):
        return jsonify({"ok": False, "error": "Admin sessiyasi kerak"}), 403
    with get_db() as db:
        rows = db.execute(
            """SELECT id,type,title FROM content
               WHERE type IN ('movie','serial','anime')
               ORDER BY type,sort_order,title"""
        ).fetchall()
    response = jsonify({"ok": True, "content": [dict(row) for row in rows]})
    response.headers["Cache-Control"] = "no-store"
    return response


@app.post("/admin/episode/delete")
def admin_episode_delete():
    if not session.get("admin_authenticated"):
        return jsonify({"ok": False, "error": "Admin sessiyasi kerak"}), 403
    data = request.get_json(silent=True) or {}
    episode_id = str(data.get("id", "")).strip()
    if not episode_id:
        return jsonify({"ok": False, "error": "Qism tanlanmadi"}), 400
    with get_db() as db:
        deleted = db.execute("DELETE FROM episodes WHERE id=?", (episode_id,))
    if deleted.rowcount == 0:
        return jsonify({"ok": False, "error": "Qism topilmadi"}), 404
    bump_catalog_revision()
    return jsonify({"ok": True})


@app.post("/admin/shorts")
def admin_short_save():
    if not session.get("admin_authenticated"):
        return jsonify({"ok": False, "error": "Admin sessiyasi kerak"}), 403
    data = request.get_json(silent=True) or {}
    content_id = str(data.get("content_id", "")).strip()
    try:
        start_seconds = int(data.get("start_seconds"))
        end_seconds = int(data.get("end_seconds"))
    except (TypeError, ValueError):
        return jsonify({"ok": False, "error": "Boshlanish va tugash vaqtini soniyada kiriting"}), 400
    if start_seconds < 0 or end_seconds <= start_seconds or end_seconds - start_seconds > 180:
        return jsonify({"ok": False, "error": "Shorts 1–180 soniya oralig‘idagi video qismi bo‘lishi kerak"}), 400
    short_id = str(data.get("id", "")).strip() or str(uuid.uuid4())
    with get_db() as db:
        content = db.execute(
            """SELECT id FROM content
               WHERE id=? AND active=1 AND type IN ('movie','serial','anime')
                 AND COALESCE(video_url,'')!=''""",
            (content_id,),
        ).fetchone()
        if not content:
            return jsonify({"ok": False, "error": "Faol video topilmadi"}), 404
        db.execute("""
            INSERT INTO shorts (id,content_id,start_seconds,end_seconds,active,created_at)
            VALUES (?,?,?,?,1,?)
            ON CONFLICT(id) DO UPDATE SET
                content_id=excluded.content_id,start_seconds=excluded.start_seconds,
                end_seconds=excluded.end_seconds,active=1
        """, (
            short_id, content_id, start_seconds, end_seconds, datetime.utcnow().isoformat(),
        ))
    bump_catalog_revision()
    return jsonify({"ok": True, "id": short_id})


@app.post("/admin/shorts/delete")
def admin_short_delete():
    if not session.get("admin_authenticated"):
        return jsonify({"ok": False, "error": "Admin sessiyasi kerak"}), 403
    data = request.get_json(silent=True) or {}
    with get_db() as db:
        deleted = db.execute("DELETE FROM shorts WHERE id=?", (str(data.get("id", "")),)).rowcount
    if not deleted:
        return jsonify({"ok": False, "error": "Shorts topilmadi"}), 404
    bump_catalog_revision()
    return jsonify({"ok": True})


@app.get("/api/shorts")
def list_shorts():
    with get_db() as db:
        rows = db.execute("""
            SELECT s.id,s.content_id,s.start_seconds,s.end_seconds,
                   c.title,c.type,c.video_url,c.poster,c.summary,c.year,c.genre,c.language
            FROM shorts s
            JOIN content c ON c.id=s.content_id
            WHERE s.active=1 AND c.active=1 AND COALESCE(c.video_url,'')!=''
            ORDER BY s.created_at DESC,s.id
        """).fetchall()
    return jsonify({"ok": True, "shorts": [dict(row) for row in rows]})


@app.post("/api/view")
def record_view():
    data = request.get_json(silent=True) or {}
    content_id = str(data.get("content_id", "")).strip()
    if not content_id:
        return jsonify({"ok": False, "error": "Kontent topilmadi"}), 400
    with get_db() as db:
        content = db.execute(
            "SELECT type FROM content WHERE id=?",
            (content_id,),
        ).fetchone()
        if not content or content["type"] not in {"movie", "serial", "anime"}:
            return jsonify({"ok": False, "error": "Kontent topilmadi"}), 404

    account_id = session.get("account_id")
    with get_db() as db:
        db.execute(
            "INSERT INTO views (id,account_id,content_id,viewed_at) VALUES (?,?,?,?)",
            (str(uuid.uuid4()), account_id, content_id, datetime.utcnow().isoformat()),
        )
        if account_id:
            db.execute(
                "INSERT INTO watch_history (id,account_id,content_id,viewed_at) VALUES (?,?,?,?)",
                (str(uuid.uuid4()), account_id, content_id, datetime.utcnow().isoformat()),
            )
    return jsonify({"ok": True})


@app.post("/api/profile/sync-watch-history")
def sync_watch_history():
    if not session.get("authenticated"):
        return jsonify({"ok": False, "error": "Avval tizimga kiring"}), 401
    data = request.get_json(silent=True) or {}
    entries = data.get("history")
    if not isinstance(entries, list) or len(entries) > 100:
        return jsonify({"ok": False, "error": "Ko‘rishlar tarixi noto‘g‘ri"}), 400

    normalized_entries = []
    for entry in entries:
        if not isinstance(entry, dict):
            return jsonify({"ok": False, "error": "Ko‘rishlar tarixi noto‘g‘ri"}), 400
        content_id = str(entry.get("content_id", "")).strip()
        viewed_at = str(entry.get("viewed_at", "")).strip()
        if len(content_id) > 200:
            return jsonify({"ok": False, "error": "Ko‘rishlar tarixi noto‘g‘ri"}), 400
        if not content_id:
            continue
        try:
            datetime.fromisoformat(viewed_at.replace("Z", "+00:00"))
        except ValueError:
            viewed_at = datetime.utcnow().isoformat()
        normalized_entries.append((content_id, viewed_at))

    account = get_or_create_account(session.get("provider", ""))
    imported = 0
    with get_db() as db:
        for content_id, viewed_at in normalized_entries:
            content = db.execute(
                "SELECT type FROM content WHERE id=?",
                (content_id,),
            ).fetchone()
            if not content or content["type"] not in {"movie", "serial", "anime"}:
                continue
            existing = db.execute(
                """SELECT 1 FROM watch_history
                   WHERE account_id=? AND COALESCE(content_id,'')=?
                     AND COALESCE(channel_name,'')='' AND viewed_at=? LIMIT 1""",
                (account["id"], content_id, viewed_at),
            ).fetchone()
            if existing:
                continue
            db.execute(
                """INSERT INTO watch_history
                   (id,account_id,content_id,viewed_at)
                   VALUES (?,?,?,?)""",
                (str(uuid.uuid4()), account["id"], content_id, viewed_at),
            )
            imported += 1
    return jsonify({"ok": True, "imported": imported})


@app.post("/api/comments")
def add_comment():
    data = request.get_json(silent=True) or {}
    text = str(data.get("text", "")).strip()
    content_id = str(data.get("content_id", "")).strip()
    video_id = str(data.get("video_id", "")).strip() or content_id
    parent_id = str(data.get("parent_id", "")).strip()
    if not text:
        return jsonify({"ok": False, "error": "Izoh bo'sh bo'lishi mumkin emas"}), 400
    if not content_id:
        return jsonify({"ok": False, "error": "Kontent tanlanmagan"}), 400
    account_id = session.get("account_id") if session.get("authenticated") else None
    if account_id is None:
        account_id = session.get("guest_comment_key")
        if not account_id:
            account_id = str(uuid.uuid4())
            session["guest_comment_key"] = account_id
    with get_db() as db:
        if parent_id:
            parent = db.execute(
                """SELECT id,parent_id FROM comments
                   WHERE id=? AND content_id=? AND video_id=?""",
                (parent_id, content_id, video_id),
            ).fetchone()
            if not parent:
                return jsonify({"ok": False, "error": "Javob beriladigan izoh topilmadi"}), 404
            if parent["parent_id"]:
                return jsonify({"ok": False, "error": "Faqat asosiy izohga javob berish mumkin"}), 400
        db.execute(
            """INSERT INTO comments
               (id,account_id,content_id,video_id,parent_id,text,created_at)
               VALUES (?,?,?,?,?,?,?)""",
            (str(uuid.uuid4()), account_id, content_id, video_id, parent_id or None,
             text, datetime.utcnow().isoformat()),
        )
    return jsonify({"ok": True})


@app.delete("/api/comments/<comment_id>")
def delete_comment(comment_id):
    owner_id = (
        session.get("account_id")
        if session.get("authenticated")
        else session.get("guest_comment_key")
    )
    if not owner_id:
        return jsonify({"ok": False, "error": "Izohni o‘chirish uchun egasi bo‘lishingiz kerak"}), 401
    with get_db() as db:
        owned = db.execute(
            "SELECT id FROM comments WHERE id=? AND account_id=?",
            (comment_id, str(owner_id)),
        ).fetchone()
        if not owned:
            return jsonify({"ok": False, "error": "Izoh topilmadi yoki sizga tegishli emas"}), 404
        db.execute("UPDATE comments SET parent_id=NULL WHERE parent_id=?", (comment_id,))
        db.execute("DELETE FROM comment_reactions WHERE comment_id=?", (comment_id,))
        deleted = db.execute(
            "DELETE FROM comments WHERE id=? AND account_id=?",
            (comment_id, str(owner_id)),
        )
    if deleted.rowcount == 0:
        return jsonify({"ok": False, "error": "Izoh topilmadi yoki sizga tegishli emas"}), 404
    return jsonify({"ok": True})


@app.post("/api/comments/<comment_id>/reaction")
def toggle_comment_reaction(comment_id):
    data = request.get_json(silent=True) or {}
    reaction = str(data.get("reaction", "")).strip()
    if reaction not in {"good", "bad"}:
        return jsonify({"ok": False, "error": "Reaksiya turi noto‘g‘ri"}), 400
    account_key = current_reaction_key()
    with get_db() as db:
        if not db.execute("SELECT 1 FROM comments WHERE id=?", (comment_id,)).fetchone():
            return jsonify({"ok": False, "error": "Izoh topilmadi"}), 404
        existing = db.execute(
            "SELECT reaction FROM comment_reactions WHERE account_key=? AND comment_id=?",
            (account_key, comment_id),
        ).fetchone()
        if existing and existing["reaction"] == reaction:
            db.execute(
                "DELETE FROM comment_reactions WHERE account_key=? AND comment_id=?",
                (account_key, comment_id),
            )
            selected = ""
        elif existing:
            db.execute(
                """UPDATE comment_reactions SET reaction=?,created_at=?
                   WHERE account_key=? AND comment_id=?""",
                (reaction, datetime.utcnow().isoformat(), account_key, comment_id),
            )
            selected = reaction
        else:
            db.execute(
                """INSERT INTO comment_reactions
                   (id,account_key,comment_id,reaction,created_at) VALUES (?,?,?,?,?)""",
                (str(uuid.uuid4()), account_key, comment_id, reaction, datetime.utcnow().isoformat()),
            )
            selected = reaction
        good = db.execute(
            "SELECT COUNT(*) FROM comment_reactions WHERE comment_id=? AND reaction='good'",
            (comment_id,),
        ).fetchone()[0]
        bad = db.execute(
            "SELECT COUNT(*) FROM comment_reactions WHERE comment_id=? AND reaction='bad'",
            (comment_id,),
        ).fetchone()[0]
    return jsonify({"ok": True, "selected": selected, "good": good, "bad": bad})


@app.get("/api/episodes")
def list_episodes():
    content_id = str(request.args.get("content_id", "")).strip()
    if not content_id:
        return jsonify({"ok": False, "error": "Serial yoki anime ID ko‘rsatilmagan"}), 400
    with get_db() as db:
        rows = db.execute(
            """SELECT e.id,e.content_id,e.title,e.season,e.episode_number,
                      COALESCE(NULLIF(e.video_url,''),NULLIF(e.backup_video_url,''),'') AS video_url,
                      e.backup_video_url,
                      (SELECT j.status FROM video_sync_jobs j
                       WHERE j.owner_type='episode' AND j.owner_id=e.id
                       ORDER BY j.updated_at DESC LIMIT 1) AS sync_status
               FROM episodes e
               JOIN content c ON c.id=e.content_id
               WHERE e.content_id=? AND c.active=1
               ORDER BY e.season,e.episode_number,e.sort_order,e.id""",
            (content_id,),
        ).fetchall()
    episodes = []
    for row in rows:
        episode = dict(row)
        if (
            r2_video_sync_is_pending(episode["video_url"], episode["sync_status"])
        ):
            episode["video_url"] = ""
            episode["backup_video_url"] = ""
        if any(
            (isinstance(url, str) and url.startswith("/media/") and not url.startswith("//"))
            or is_r2_video_url(url)
            for url in (episode["video_url"], episode["backup_video_url"])
        ):
            episode["download_url"] = url_for(
                "download_video_resource",
                owner_type="episode",
                owner_id=episode["id"],
            )
        else:
            episode["download_url"] = ""
        episode.pop("sync_status", None)
        episodes.append(episode)
    response = jsonify({"ok": True, "episodes": episodes})
    response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/api/comments")
def list_comments():
    content_id = str(request.args.get("content_id", "")).strip()
    video_id = str(request.args.get("video_id", "")).strip()
    query = """
        SELECT cm.id,cm.parent_id,cm.account_id,cm.text,cm.created_at,
               CASE WHEN a.id IS NULL THEN 'Mehmon'
                    ELSE COALESCE(NULLIF(a.display_name,''),NULLIF(a.public_id,''),
                                  'KINOON foydalanuvchisi')
               END AS display_name,
               COALESCE(a.public_id,'') AS public_id,
               COALESCE(a.avatar,'') AS avatar,
               (SELECT COUNT(*) FROM comment_reactions cr
                WHERE cr.comment_id=cm.id AND cr.reaction='good') AS good_count,
               (SELECT COUNT(*) FROM comment_reactions cr
                WHERE cr.comment_id=cm.id AND cr.reaction='bad') AS bad_count,
               (SELECT reaction FROM comment_reactions cr
                WHERE cr.comment_id=cm.id AND cr.account_key=?) AS viewer_reaction
        FROM comments cm
        LEFT JOIN accounts a ON a.id=cm.account_id
    """
    reaction_key = current_reaction_key()
    with get_db() as db:
        if video_id:
            rows = db.execute(
                query + " WHERE cm.video_id=? ORDER BY cm.created_at DESC LIMIT 100",
                (reaction_key, video_id),
            ).fetchall()
        else:
            rows = db.execute(
                query + """ WHERE cm.content_id=?
                           AND (cm.video_id='' OR cm.video_id IS NULL)
                           ORDER BY cm.created_at DESC LIMIT 100""",
                (reaction_key, content_id),
            ).fetchall()
    viewer_id = (
        session.get("account_id")
        if session.get("authenticated")
        else session.get("guest_comment_key")
    )
    comments = []
    for row in rows:
        comment = dict(row)
        owner_id = str(comment.pop("account_id") or "")
        comment["is_mine"] = bool(viewer_id and owner_id == str(viewer_id))
        comments.append(comment)
    response = jsonify({"ok": True, "comments": comments})
    response.headers["Cache-Control"] = "no-store"
    return response


def current_reaction_key():
    key = session.get("video_reaction_key")
    if not key:
        key = str(uuid.uuid4())
        session["video_reaction_key"] = key
    return key


@app.post("/api/reactions/toggle")
def toggle_video_reaction():
    data = request.get_json(silent=True) or {}
    video_id = str(data.get("video_id", "")).strip()
    reaction = str(data.get("reaction", "")).strip()
    if not video_id or reaction not in {"good", "bad"}:
        return jsonify({"ok": False, "error": "Baho ma'lumotlari noto'g'ri"}), 400
    key = current_reaction_key()
    with get_db() as db:
        existing = db.execute(
            "SELECT reaction FROM video_reactions WHERE account_key=? AND video_id=?",
            (key, video_id),
        ).fetchone()
        if existing and existing["reaction"] == reaction:
            db.execute(
                "DELETE FROM video_reactions WHERE account_key=? AND video_id=?",
                (key, video_id),
            )
            selected = ""
        elif existing:
            db.execute(
                "UPDATE video_reactions SET reaction=?,created_at=? WHERE account_key=? AND video_id=?",
                (reaction, datetime.utcnow().isoformat(), key, video_id),
            )
            selected = reaction
        else:
            db.execute(
                "INSERT INTO video_reactions (id,account_key,video_id,reaction,created_at) VALUES (?,?,?,?,?)",
                (str(uuid.uuid4()), key, video_id, reaction, datetime.utcnow().isoformat()),
            )
            selected = reaction
        good = db.execute(
            "SELECT COUNT(*) FROM video_reactions WHERE video_id=? AND reaction='good'",
            (video_id,),
        ).fetchone()[0]
        bad = db.execute(
            "SELECT COUNT(*) FROM video_reactions WHERE video_id=? AND reaction='bad'",
            (video_id,),
        ).fetchone()[0]
    return jsonify({"ok": True, "selected": selected, "good": good, "bad": bad})


@app.get("/api/reactions")
def video_reactions():
    video_id = str(request.args.get("video_id", "")).strip()
    if not video_id:
        return jsonify({"ok": False, "error": "Video aniqlanmadi"}), 400
    key = current_reaction_key()
    with get_db() as db:
        good = db.execute(
            "SELECT COUNT(*) FROM video_reactions WHERE video_id=? AND reaction='good'",
            (video_id,),
        ).fetchone()[0]
        bad = db.execute(
            "SELECT COUNT(*) FROM video_reactions WHERE video_id=? AND reaction='bad'",
            (video_id,),
        ).fetchone()[0]
        selected_row = db.execute(
            "SELECT reaction FROM video_reactions WHERE account_key=? AND video_id=?",
            (key, video_id),
        ).fetchone()
    return jsonify({
        "ok": True,
        "good": good,
        "bad": bad,
        "selected": selected_row["reaction"] if selected_row else "",
    })


@app.get("/api/ratings")
def content_rating_status():
    content_id = str(request.args.get("content_id", "")).strip()
    if not content_id:
        return jsonify({"ok": False, "error": "Kontent aniqlanmadi"}), 400
    key = current_reaction_key()
    with get_db() as db:
        stats = db.execute(
            "SELECT COUNT(*) AS rating_count,AVG(rating) AS rating_average FROM content_ratings WHERE content_id=?",
            (content_id,),
        ).fetchone()
        selected = db.execute(
            "SELECT rating FROM content_ratings WHERE account_key=? AND content_id=?",
            (key, content_id),
        ).fetchone()
    return jsonify({
        "ok": True,
        "rating_count": stats["rating_count"],
        "rating_average": round(stats["rating_average"] or 0, 1),
        "selected": selected["rating"] if selected else 0,
    })


@app.post("/api/ratings")
def save_content_rating():
    data = request.get_json(silent=True) or {}
    content_id = str(data.get("content_id", "")).strip()
    try:
        rating = int(data.get("rating"))
    except (TypeError, ValueError):
        return jsonify({"ok": False, "error": "Yulduz bahosi 1 dan 5 gacha bo‘lishi kerak"}), 400
    if not content_id or rating < 1 or rating > 5:
        return jsonify({"ok": False, "error": "Yulduz bahosi 1 dan 5 gacha bo‘lishi kerak"}), 400
    key = current_reaction_key()
    with get_db() as db:
        content = db.execute(
            "SELECT id FROM content WHERE id=? AND active=1",
            (content_id,),
        ).fetchone()
        if not content:
            return jsonify({"ok": False, "error": "Faol kontent topilmadi"}), 404
        db.execute("""
            INSERT INTO content_ratings (id,account_key,content_id,rating,created_at)
            VALUES (?,?,?,?,?)
            ON CONFLICT(account_key,content_id) DO UPDATE SET
                rating=excluded.rating,created_at=excluded.created_at
        """, (str(uuid.uuid4()), key, content_id, rating, datetime.utcnow().isoformat()))
        stats = db.execute(
            "SELECT COUNT(*) AS rating_count,AVG(rating) AS rating_average FROM content_ratings WHERE content_id=?",
            (content_id,),
        ).fetchone()
    return jsonify({
        "ok": True,
        "selected": rating,
        "rating_count": stats["rating_count"],
        "rating_average": round(stats["rating_average"] or 0, 1),
    })


@app.post("/api/payment/payme")
def payment_payme():
    if not session.get("authenticated"):
        return jsonify({"ok": False, "error": "Avval tizimga kiring"}), 401
    data = request.get_json(silent=True) or {}
    plan_id = str(data.get("plan_id", "")).strip()
    settings = get_settings()
    merchant = str(settings.get("payme_merchant", "")).strip()
    if not merchant:
        return jsonify({"ok": False, "error": "Payme Merchant hali sozlanmagan"}), 400
    with get_db() as db:
        plan = db.execute("SELECT * FROM plans WHERE id=? AND active=1", (plan_id,)).fetchone()
        if not plan:
            return jsonify({"ok": False, "error": "Tarif topilmadi"}), 400
    account = get_or_create_account(session.get("provider", ""))
    amount = str(round(float(plan["price"]) * 100)).replace(".0", "")
    params = f"m={merchant};ac.account_id={account['id']};ac.plan_id={plan_id};a={amount};c={request.host_url.rstrip('/')}/admin"
    checkout = "https://checkout.paycom.uz/" + base64.b64encode(params.encode("utf-8")).decode("ascii")
    with get_db() as db:
        db.execute(
            "INSERT INTO payments (id,account_id,plan_id,amount,provider,status,proof,created_at) VALUES (?,?,?,?,?,?,?,?)",
            (str(uuid.uuid4()), account["id"], plan_id, plan["price"], "Payme",
             "pending", "Payme checkout", datetime.utcnow().isoformat()),
        )
    return jsonify({"ok": True, "checkout_url": checkout})


@app.post("/api/payment/balance-purchase")
def payment_balance_purchase():
    if not session.get("authenticated"):
        return jsonify({"ok": False, "error": "Avval tizimga kiring"}), 401
    data = request.get_json(silent=True) or {}
    plan_id = str(data.get("plan_id", "")).strip()
    with get_db() as db:
        plan = db.execute("SELECT * FROM plans WHERE id=? AND active=1", (plan_id,)).fetchone()
        if not plan:
            return jsonify({"ok": False, "error": "Tarif topilmadi"}), 400
        account = get_or_create_account(session.get("provider", ""))
        account = db.execute("SELECT * FROM accounts WHERE id=?", (account["id"],)).fetchone()
        try:
            balance = float(account["balance"] or 0)
        except (TypeError, ValueError):
            balance = 0
        price = float(plan["price"])
        if balance + 0.01 < price:
            return jsonify({
                "ok": False,
                "error": "Balansingizda yetarli mablag‘ yo‘q",
                "balance": balance,
                "required": price,
            }), 400

        now = datetime.utcnow()
        current_end = datetime.fromisoformat(account["subscription_end"]) if account["subscription_end"] else now
        base = current_end if current_end > now else now
        end = base + timedelta(days=plan["days"])
        db.execute(
            "UPDATE accounts SET balance=?,subscription_status='paid',subscription_start=?,subscription_end=? WHERE id=?",
            (str(balance - price), now.isoformat(), end.isoformat(), account["id"]),
        )
        db.execute(
            "INSERT INTO balance_transactions (id,account_id,amount,direction,description,created_at) VALUES (?,?,?,?,?,?)",
            (str(uuid.uuid4()), account["id"], str(price), "out",
             f"{plan['name']} premium xaridi", now.isoformat()),
        )
    return jsonify({
        "ok": True,
        "balance": balance - price,
        "plan_name": plan["name"],
        "plan_days": plan["days"],
        "subscription_end": end.isoformat(),
    })


@app.post("/api/payment/manual")
def payment_manual():
    if not session.get("authenticated"):
        return jsonify({"ok": False, "error": "Avval tizimga kiring"}), 401
    data = request.get_json(silent=True) or {}
    account = get_or_create_account(session.get("provider", ""))
    plan_id = str(data.get("plan_id", "")).strip()
    with get_db() as db:
        plan = db.execute("SELECT * FROM plans WHERE id=? AND active=1", (plan_id,)).fetchone()
        if not plan:
            return jsonify({"ok": False, "error": "Tarif topilmadi"}), 400
        payment_id = str(uuid.uuid4())
        db.execute(
            "INSERT INTO payments (id,account_id,plan_id,amount,provider,status,proof,created_at) VALUES (?,?,?,?,?,?,?,?)",
            (payment_id, account["id"], plan_id, plan["price"], "EFT",
             "pending", str(data.get("proof", "")).strip(), datetime.utcnow().isoformat()),
        )
    settings = get_settings()
    cards = settings.get("payment_cards", [])
    if not isinstance(cards, list):
        cards = []
    if not cards and settings.get("eft_card"):
        cards = [{
            "card": settings.get("eft_card", ""),
            "name": settings.get("eft_name", ""),
            "bank": settings.get("eft_bank", ""),
        }]
    return jsonify({
        "ok": True,
        "payment_id": payment_id,
        "cards": cards,
        "eft_card": cards[0]["card"] if cards else "",
        "eft_name": cards[0]["name"] if cards else "",
        "eft_bank": cards[0]["bank"] if cards else "",
        "plan_name": plan["name"],
        "plan_days": plan["days"],
        "plan_price": plan["price"],
        "public_id": account["public_id"],
    })


@app.get("/api/payment/status")
def payment_status():
    payment_id = str(request.args.get("payment_id", "")).strip()
    if not payment_id:
        return jsonify({"ok": False, "error": "To'lov identifikatori kerak"}), 400
    with get_db() as db:
        payment = db.execute("SELECT status,plan_id,amount FROM payments WHERE id=?", (payment_id,)).fetchone()
        if not payment:
            return jsonify({"ok": False, "error": "To'lov topilmadi"}), 404
        plan = db.execute("SELECT name,days FROM plans WHERE id=?", (payment["plan_id"],)).fetchone()
    return jsonify({
        "ok": True,
        "status": payment["status"],
        "plan_id": payment["plan_id"],
        "plan_name": ("Balans to‘ldirish" if payment["plan_id"] == "balance" else (plan["name"] if plan else "")),
        "plan_days": (0 if payment["plan_id"] == "balance" else (plan["days"] if plan else 0)),
        "amount": float(payment["amount"] or 0),
    })


@app.post("/api/payment/started")
def payment_started():
    data = request.get_json(silent=True) or {}
    payment_id = str(data.get("payment_id", "")).strip()
    provider = str(data.get("provider", "")).strip()
    if not payment_id:
        return jsonify({"ok": False, "error": "To‘lov topilmadi"}), 400
    with get_db() as db:
        db.execute(
            "UPDATE payments SET provider=CASE WHEN ?<>'' THEN ? ELSE provider END WHERE id=?",
            (provider, provider, payment_id),
        )
    return jsonify({"ok": True})


def activate_premium(db, order_id, received_amount, provider, transaction_id):
    if not db.in_transaction:
        db.execute("BEGIN IMMEDIATE")

    payment = db.execute(
        "SELECT * FROM payments WHERE id=?",
        (order_id,),
    ).fetchone()
    if not payment:
        return False, "Buyurtma topilmadi"
    if payment["status"] == "paid":
        return False, "Bu to‘lov oldin ishlatilgan"
    if payment["status"] != "pending":
        return False, "To‘lov holati yaroqsiz"

    try:
        amount = Decimal(str(received_amount).replace(" ", "").replace(",", "."))
        expected_amount = Decimal(str(payment["amount"]))
    except (InvalidOperation, TypeError, ValueError):
        return False, "To‘lov summasi noto‘g‘ri"
    if not amount.is_finite() or amount <= 0 or amount != expected_amount:
        return False, "To‘lov summasi mos emas"
    if not provider or str(payment["provider"] or "").strip().casefold() != str(provider).strip().casefold():
        return False, "To‘lov provayderi mos emas"

    transaction_id = str(transaction_id or "").strip()
    if not transaction_id:
        return False, "Tranzaksiya ID mavjud emas"
    duplicate_payment = db.execute(
        "SELECT 1 FROM payments WHERE transaction_id=?",
        (transaction_id,),
    ).fetchone()
    duplicate_event = db.execute(
        "SELECT 1 FROM bank_payment_events WHERE provider_transaction_id=?",
        (transaction_id,),
    ).fetchone()
    if duplicate_payment or duplicate_event:
        return False, "Tranzaksiya avval ishlatilgan"

    account = db.execute(
        "SELECT * FROM accounts WHERE id=?",
        (payment["account_id"],),
    ).fetchone()
    if not account:
        return False, "Foydalanuvchi topilmadi"

    now = datetime.utcnow()
    if payment["plan_id"] == "balance":
        try:
            balance = Decimal(str(account["balance"] or "0"))
        except InvalidOperation:
            return False, "Foydalanuvchi balansi noto‘g‘ri"
        db.execute(
            "UPDATE accounts SET balance=? WHERE id=?",
            (str(balance + amount), payment["account_id"]),
        )
        db.execute(
            """INSERT INTO balance_transactions
               (id,account_id,amount,direction,description,created_at)
               VALUES (?,?,?,?,?,?)""",
            (str(uuid.uuid4()), payment["account_id"], str(amount), "in",
             "Balans to‘ldirildi", now.isoformat()),
        )
    else:
        plan = db.execute(
            "SELECT * FROM plans WHERE id=?",
            (payment["plan_id"],),
        ).fetchone()
        if not plan:
            return False, "Premium tarifi topilmadi"
        current_end = datetime.fromisoformat(account["subscription_end"]) if account["subscription_end"] else now
        start = current_end if current_end > now else now
        expiry = start + timedelta(days=plan["days"])
        db.execute(
            """UPDATE accounts
               SET subscription_status='paid',subscription_start=?,subscription_end=?
               WHERE id=?""",
            (now.isoformat(), expiry.isoformat(), payment["account_id"]),
        )
        db.execute(
            """INSERT INTO balance_transactions
               (id,account_id,amount,direction,description,created_at)
               VALUES (?,?,?,?,?,?)""",
            (str(uuid.uuid4()), payment["account_id"], str(amount), "premium",
             f"{plan['name']} sotib olindi", now.isoformat()),
        )

    db.execute(
        """UPDATE payments
           SET status='paid',transaction_id=?,paid_at=?
           WHERE id=? AND status='pending'""",
        (transaction_id, now.isoformat(), payment["id"]),
    )
    return True, "Premium muvaffaqiyatli faollashtirildi"


@app.post("/api/payment/webhook")
def payment_webhook():
    settings = get_settings()
    secret = str(settings.get("payment_webhook_secret", "")).strip()
    supplied = request.headers.get("X-ZENVIO-Webhook-Secret", "")
    data = request.get_json(silent=True) or {}
    if not secret:
        return jsonify({"ok": False, "error": "Bank webhook maxfiy kaliti sozlanmagan"}), 503
    if not hmac.compare_digest(supplied, secret):
        return jsonify({"ok": False, "error": "Webhook kaliti noto‘g‘ri"}), 403
    try:
        amount = Decimal(str(data.get("amount", "0")).replace(" ", "").replace(",", "."))
    except (InvalidOperation, TypeError, ValueError):
        amount = Decimal("0")
    card = str(data.get("card", "")).replace(" ", "")
    provider = str(data.get("provider", "")).strip()
    order_id = str(
        data.get("order_id") or data.get("payment_id") or data.get("merchant_order_id") or ""
    ).strip()
    public_id = str(
        data.get("public_id") or data.get("account_public_id") or data.get("user_id") or ""
    ).strip()
    if not order_id and not public_id:
        note_values = (
            data.get("comment"),
            data.get("description"),
            data.get("note"),
            data.get("purpose"),
            data.get("transfer_note"),
            data.get("payment_note"),
            data.get("remittance_info"),
        )
        note_ids = {
            match
            for value in note_values
            for match in re.findall(r"(?<!\d)\d{7}(?!\d)", str(value or ""))
        }
        if len(note_ids) == 1:
            public_id = note_ids.pop()
        elif len(note_ids) > 1:
            return jsonify({"ok": False, "error": "To‘lov izohida bir nechta foydalanuvchi ID bor"}), 400
    provider_transaction_id = str(
        data.get("provider_transaction_id") or data.get("transaction_id") or ""
    ).strip()
    if (
        not amount.is_finite()
        or amount <= 0
        or (not order_id and not public_id)
        or not provider
        or not provider_transaction_id
    ):
        return jsonify({
            "ok": False,
            "error": "Yaroqli summa, buyurtma yoki foydalanuvchi IDsi, provayder va tranzaksiya IDsi kerak",
        }), 400
    if not order_id and (not public_id.isdigit() or len(public_id) != 7):
        return jsonify({"ok": False, "error": "Foydalanuvchi ID 7 ta raqamdan iborat bo‘lishi kerak"}), 400

    with get_db() as db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute(
            """SELECT 1 FROM bank_payment_events WHERE provider_transaction_id=?
               UNION ALL
               SELECT 1 FROM payments WHERE transaction_id=?
               LIMIT 1""",
            (provider_transaction_id, provider_transaction_id),
        ).fetchone():
            return jsonify({"ok": True, "duplicate": True})

        if order_id:
            order = db.execute(
                "SELECT * FROM payments WHERE id=?",
                (order_id,),
            ).fetchone()
            if not order:
                return jsonify({"ok": False, "error": "Buyurtma ID topilmadi"}), 404
            account = db.execute(
                "SELECT * FROM accounts WHERE id=?",
                (order["account_id"],),
            ).fetchone()
            if not account:
                return jsonify({"ok": False, "error": "Buyurtma foydalanuvchisi topilmadi"}), 404
            if order["status"] != "pending":
                return jsonify({"ok": False, "matched": False, "error": "Buyurtma kutayotgan holatda emas"}), 409
        else:
            account = db.execute(
                "SELECT * FROM accounts WHERE public_id=?",
                (public_id,),
            ).fetchone()
            if not account:
                return jsonify({"ok": False, "error": "Foydalanuvchi ID topilmadi"}), 404

        if card:
            settings_cards = settings.get("payment_cards", [])
            allowed = {str(item.get("card", "")).replace(" ", "") for item in settings_cards}
            if settings.get("eft_card"):
                allowed.add(str(settings.get("eft_card", "")).replace(" ", ""))
            if card not in allowed:
                return jsonify({"ok": False, "error": "To‘lov boshqa karta raqamiga kelgan"}), 400

        if order_id:
            pending_count = 1
            candidates = [order]
        else:
            cutoff = (datetime.utcnow() - timedelta(hours=24)).isoformat()
            pending_count = db.execute(
                """SELECT COUNT(*) FROM payments
                   WHERE account_id=? AND status='pending' AND created_at>=?""",
                (account["id"], cutoff),
            ).fetchone()[0]
            candidates = db.execute(
                """SELECT * FROM payments
                   WHERE account_id=? AND status='pending' AND created_at>=?
                     AND ABS(CAST(amount AS REAL)-?) < 0.01
                     AND LOWER(COALESCE(provider,''))=LOWER(?)
                   ORDER BY created_at ASC LIMIT 2""",
                (account["id"], cutoff, float(amount), provider),
            ).fetchall()
        if len(candidates) > 1:
            return jsonify({
                "ok": False,
                "error": "Shu ID va summa uchun bir nechta kutayotgan to‘lov bor",
            }), 409
        if not candidates:
            if pending_count:
                return jsonify({
                    "ok": False,
                    "matched": False,
                    "error": "Kutayotgan to‘lov bor, lekin summa yoki provayder mos emas",
                }), 404
            payment_id = str(uuid.uuid4())
            now = datetime.utcnow().isoformat()
            balance = Decimal(str(account["balance"] or "0"))
            db.execute(
                """UPDATE accounts SET balance=? WHERE id=?""",
                (str(balance + Decimal(str(amount))), account["id"]),
            )
            db.execute(
                """INSERT INTO payments
                   (id,account_id,plan_id,amount,provider,status,proof,created_at,transaction_id,paid_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?)""",
                (payment_id, account["id"], "balance", str(amount), provider, "paid",
                 provider_transaction_id, now, provider_transaction_id, now),
            )
            db.execute(
                """INSERT INTO balance_transactions
                   (id,account_id,amount,direction,description,created_at)
                   VALUES (?,?,?,?,?,?)""",
                (str(uuid.uuid4()), account["id"], str(amount), "in",
                 "ID orqali balans avtomatik to‘ldirildi", now),
            )
            destination = "balance"
        else:
            matched = candidates[0]
            activated, error = activate_premium(
                db, matched["id"], amount, provider, provider_transaction_id
            )
            if not activated:
                return jsonify({"ok": False, "matched": False, "error": error}), 400
            payment_id = matched["id"]
            destination = "premium" if matched["plan_id"] != "balance" else "balance"

        db.execute(
            """INSERT INTO bank_payment_events
               (provider_transaction_id,account_id,amount,payment_id,received_at)
               VALUES (?,?,?,?,?)""",
            (provider_transaction_id, account["id"], str(amount), payment_id, datetime.utcnow().isoformat()),
        )
    return jsonify({
        "ok": True,
        "matched": True,
        "payment_id": payment_id,
        "public_id": account["public_id"],
        "credited_to": destination,
    })


@app.post("/api/payment/manual/update")
def payment_manual_update():
    if not session.get("authenticated"):
        return jsonify({"ok": False, "error": "Avval tizimga kiring"}), 401
    data = request.get_json(silent=True) or {}
    payment_id = str(data.get("payment_id", "")).strip()
    proof = str(data.get("proof", "")).strip()
    provider = str(data.get("provider", "")).strip()
    if not payment_id or not proof:
        return jsonify({"ok": False, "error": "To‘lov ma’lumotlari to‘liq emas"}), 400
    with get_db() as db:
        db.execute(
            "UPDATE payments SET proof=?,provider=CASE WHEN ?<>'' THEN ? ELSE provider END WHERE id=?",
            (proof, provider, provider, payment_id),
        )
    return jsonify({"ok": True})


@app.get("/api/profile")
def profile_data():
    if not session.get("authenticated"):
        return jsonify({"ok": False, "error": "Avval tizimga kiring"}), 401
    account = get_or_create_account(session.get("provider", ""))
    account_id = account["id"]
    with get_db() as db:
        favorite_rows = db.execute("""
            SELECT c.* FROM favorites f
            JOIN content c ON c.id=f.content_id
            WHERE f.account_id=? ORDER BY f.created_at DESC
        """, (account_id,)).fetchall()
        history_rows = db.execute("""
            SELECT h.*, c.title,c.type,c.poster,c.genre,c.year,c.video_url
            FROM watch_history h JOIN content c ON c.id=h.content_id
            WHERE h.account_id=? ORDER BY h.viewed_at DESC LIMIT 100
        """, (account_id,)).fetchall()
        transactions = db.execute(
            "SELECT * FROM balance_transactions WHERE account_id=? ORDER BY created_at DESC",
            (account_id,),
        ).fetchall()
    return jsonify({
        "ok": True,
        "profile": {
            "display_name": account["display_name"] or "",
            "avatar": account["avatar"] or "",
            "public_id": account["public_id"] or "",
            "provider": account["provider"] or "ID",
            "has_password": bool(account["password_hash"]),
        },
        "balance": float(account["balance"] or 0),
        "favorites": [dict(row) for row in favorite_rows],
        "history": [dict(row) for row in history_rows],
        "transactions": [dict(row) for row in transactions],
    })


@app.post("/api/profile/telegram-link-code")
def profile_telegram_link_code():
    if not session.get("authenticated"):
        return jsonify({"ok": False, "error": "Avval tizimga kiring"}), 401
    settings = get_settings()
    bots = get_telegram_bots(settings)
    bot = next((item for item in bots if item.get("webhook_active")), None)
    if not bot:
        return jsonify({"ok": False, "error": "Telegram bot hali webhook bilan ulanmagan"}), 503
    bot_username = bot["username"].lstrip("@")
    if not re.fullmatch(r"[A-Za-z0-9_]{5,32}", bot_username):
        return jsonify({"ok": False, "error": "Telegram bot username sozlanmagan"}), 503

    account = get_or_create_account(session.get("provider", ""))
    code = secrets.token_urlsafe(18)
    now = datetime.utcnow()
    expires_at = (now + timedelta(minutes=10)).isoformat()
    with get_db() as db:
        db.execute("DELETE FROM telegram_link_codes WHERE account_id=?", (account["id"],))
        db.execute(
            """INSERT INTO telegram_link_codes (code,account_id,expires_at,created_at)
               VALUES (?,?,?,?)""",
            (code, account["id"], expires_at, now.isoformat()),
        )
    start_payload = f"link_{code}"
    bot_url = f"https://t.me/{bot_username}?{urlencode({'start': start_payload})}"
    return jsonify({"ok": True, "bot_url": bot_url, "expires_in": 600})


@app.post("/api/profile/update")
def profile_update():
    if not session.get("authenticated"):
        return jsonify({"ok": False, "error": "Avval tizimga kiring"}), 401
    account = get_or_create_account(session.get("provider", ""))
    data = request.get_json(silent=True) or {}
    first_name = " ".join(str(data.get("first_name", "")).split())[:40]
    last_name = " ".join(str(data.get("last_name", "")).split())[:40]
    if not first_name or not last_name:
        return jsonify({"ok": False, "error": "Ism va familiyani kiriting"}), 400
    display_name = f"{first_name} {last_name}"
    with get_db() as db:
        db.execute(
            "UPDATE accounts SET display_name=? WHERE id=?",
            (display_name, account["id"]),
        )
    return jsonify({"ok": True, "display_name": display_name})


@app.post("/api/profile/password")
def profile_password_update():
    if not session.get("authenticated"):
        return jsonify({"ok": False, "error": "Avval tizimga kiring"}), 401
    account = get_or_create_account(session.get("provider", ""))
    data = request.get_json(silent=True) or {}
    current_password = str(data.get("current_password", "")).strip()
    new_password = str(data.get("new_password", "")).strip()
    if len(new_password) < 4:
        return jsonify({"ok": False, "error": "Yangi parol kamida 4 ta belgidan iborat bo‘lsin"}), 400
    if account["password_hash"] and not current_password:
        return jsonify({"ok": False, "error": "Eski parolni kiriting"}), 400
    if account["password_hash"] and not verify_password(
        current_password, account["password_hash"]
    ):
        return jsonify({"ok": False, "error": "Eski parol noto‘g‘ri"}), 401
    with get_db() as db:
        db.execute(
            "UPDATE accounts SET password_hash=? WHERE id=?",
            (hash_password(new_password), account["id"]),
        )
    return jsonify({"ok": True})


@app.post("/api/profile/avatar")
def profile_avatar():
    if not session.get("authenticated"):
        return jsonify({"ok": False, "error": "Avval tizimga kiring"}), 401
    uploaded = request.files.get("avatar")
    if not uploaded or not uploaded.filename:
        return jsonify({"ok": False, "error": "Rasm tanlanmadi"}), 400
    if uploaded.mimetype not in ("image/jpeg", "image/png", "image/webp"):
        return jsonify({"ok": False, "error": "JPG, PNG yoki WEBP yuklang"}), 400
    avatar_data = uploaded.read(5 * 1024 * 1024 + 1)
    if len(avatar_data) > 5 * 1024 * 1024:
        return jsonify({"ok": False, "error": "Rasm hajmi 5 MB dan oshmasin"}), 413
    if not avatar_data:
        return jsonify({"ok": False, "error": "Rasm fayli bo‘sh"}), 400
    account = get_or_create_account(session.get("provider", ""))
    filename = f"{account['id']}_{uuid.uuid4().hex}{Path(secure_filename(uploaded.filename)).suffix.lower()}"
    if DATABASE_URL and not R2_CONFIGURED:
        return jsonify({"ok": False, "error": "PostgreSQL ishlatilganda R2 sozlamalari ham kerak"}), 503
    if R2_CONFIGURED:
        relative_path = f"avatars/{filename}"
        try:
            with get_db() as db:
                avatar_url = save_r2_media(
                    db,
                    relative_path,
                    io.BytesIO(avatar_data),
                    len(avatar_data),
                    uploaded.mimetype,
                )
                db.execute("UPDATE accounts SET avatar=? WHERE id=?", (avatar_url, account["id"]))
        except CloudStorageError as error:
            return jsonify({"ok": False, "error": str(error)}), 503
        except DATABASE_ERROR_TYPES:
            app.logger.exception("Avatar metadata write failed")
            return jsonify({"ok": False, "error": "Rasm manzili ma’lumotlar bazasiga saqlanmadi"}), 503
    else:
        upload_dir = Path(__file__).resolve().parent / "static" / "uploads" / "avatars"
        upload_dir.mkdir(parents=True, exist_ok=True)
        upload_dir.joinpath(filename).write_bytes(avatar_data)
        avatar_url = f"/static/uploads/avatars/{quote(filename)}"
        with get_db() as db:
            db.execute("UPDATE accounts SET avatar=? WHERE id=?", (avatar_url, account["id"]))
    return jsonify({"ok": True, "avatar": avatar_url})


@app.post("/api/favorites/toggle")
def favorite_toggle():
    if not session.get("authenticated"):
        return jsonify({"ok": False, "error": "Avval tizimga kiring"}), 401
    data = request.get_json(silent=True) or {}
    content_id = str(data.get("content_id", "")).strip()
    if not content_id:
        return jsonify({"ok": False, "error": "Kontent tanlanmadi"}), 400
    account = get_or_create_account(session.get("provider", ""))
    with get_db() as db:
        existing = db.execute(
            "SELECT id FROM favorites WHERE account_id=? AND content_id=?",
            (account["id"], content_id),
        ).fetchone()
        if existing:
            db.execute("DELETE FROM favorites WHERE id=?", (existing["id"],))
            active = False
        else:
            db.execute(
                "INSERT INTO favorites (id,account_id,content_id,created_at) VALUES (?,?,?,?)",
                (str(uuid.uuid4()), account["id"], content_id, datetime.utcnow().isoformat()),
            )
            active = True
    return jsonify({"ok": True, "active": active})


@app.get("/api/favorites/status")
def favorite_status():
    content_id = str(request.args.get("content_id", "")).strip()
    if not session.get("authenticated") or not content_id:
        return jsonify({"ok": True, "active": False})
    account = get_or_create_account(session.get("provider", ""))
    with get_db() as db:
        row = db.execute(
            "SELECT id FROM favorites WHERE account_id=? AND content_id=?",
            (account["id"], content_id),
        ).fetchone()
    return jsonify({"ok": True, "active": bool(row)})


@app.post("/api/balance/recharge")
def balance_recharge():
    if not session.get("authenticated"):
        return jsonify({"ok": False, "error": "Avval tizimga kiring"}), 401
    data = request.get_json(silent=True) or {}
    try:
        amount = float(str(data.get("amount", "0")).replace(" ", "").replace(",", "."))
    except (TypeError, ValueError):
        amount = 0
    if amount < 1000:
        return jsonify({"ok": False, "error": "Minimal to‘ldirish 1000 so'm"}), 400
    settings = get_settings()
    cards = settings.get("payment_cards", [])
    if not isinstance(cards, list):
        cards = []
    if not cards and settings.get("eft_card"):
        cards = [{
            "card": settings.get("eft_card", ""),
            "name": settings.get("eft_name", ""),
            "bank": settings.get("eft_bank", ""),
        }]
    account = get_or_create_account(session.get("provider", ""))
    payment_id = str(uuid.uuid4())
    with get_db() as db:
        db.execute(
            "INSERT INTO payments (id,account_id,plan_id,amount,provider,status,proof,created_at) VALUES (?,?,?,?,?,?,?,?)",
            (payment_id, account["id"], "balance", str(int(amount)), "EFT",
             "pending", "", datetime.utcnow().isoformat()),
        )
    return jsonify({
        "ok": True,
        "payment_id": payment_id,
        "amount": int(amount),
        "cards": cards,
        "public_id": account["public_id"],
    })


@app.post("/api/payment/upload")
def payment_upload():
    if not session.get("authenticated"):
        return jsonify({"ok": False, "error": "Avval tizimga kiring"}), 401
    payment_id = str(request.form.get("payment_id", "")).strip()
    uploaded = request.files.get("screenshot")
    if not payment_id or not uploaded or not uploaded.filename:
        return jsonify({"ok": False, "error": "Screenshot va to‘lov identifikatori kerak"}), 400
    if uploaded.mimetype not in ("image/jpeg", "image/png", "image/webp"):
        return jsonify({"ok": False, "error": "Faqat JPG, PNG yoki WEBP rasm yuklang"}), 400

    proof_data = uploaded.read(10 * 1024 * 1024 + 1)
    if len(proof_data) > 10 * 1024 * 1024:
        return jsonify({"ok": False, "error": "Rasm hajmi 10 MB dan oshmasin"}), 413
    if not proof_data:
        return jsonify({"ok": False, "error": "Rasm fayli bo‘sh"}), 400
    filename = f"{payment_id}_{uuid.uuid4().hex}{Path(secure_filename(uploaded.filename)).suffix.lower()}"
    if DATABASE_URL and not R2_CONFIGURED:
        return jsonify({"ok": False, "error": "PostgreSQL ishlatilganda R2 sozlamalari ham kerak"}), 503
    try:
        with get_db() as db:
            payment = db.execute(
                "SELECT account_id FROM payments WHERE id=?",
                (payment_id,),
            ).fetchone()
            if not payment or payment["account_id"] != session.get("account_id"):
                return jsonify({"ok": False, "error": "To‘lov topilmadi"}), 404
            if R2_CONFIGURED:
                relative_path = f"payments/{filename}"
                proof_url = save_r2_media(
                    db,
                    relative_path,
                    io.BytesIO(proof_data),
                    len(proof_data),
                    uploaded.mimetype,
                )
            else:
                upload_dir = Path(__file__).resolve().parent / "static" / "uploads" / "payments"
                upload_dir.mkdir(parents=True, exist_ok=True)
                upload_dir.joinpath(filename).write_bytes(proof_data)
                proof_url = f"/static/uploads/payments/{quote(filename)}"
            db.execute("UPDATE payments SET proof=? WHERE id=?", (proof_url, payment_id))
    except CloudStorageError as error:
        return jsonify({"ok": False, "error": str(error)}), 503
    except DATABASE_ERROR_TYPES:
        app.logger.exception("Payment screenshot metadata write failed")
        return jsonify({"ok": False, "error": "Rasm manzili ma’lumotlar bazasiga saqlanmadi"}), 503
    return jsonify({"ok": True, "proof": proof_url})


@app.post("/admin/payment/approve")
def payment_approve():
    if not session.get("admin_authenticated"):
        return jsonify({"ok": False, "error": "Admin sessiyasi kerak"}), 403
    data = request.get_json(silent=True) or {}
    payment_id = str(data.get("id", "")).strip()
    approve = str(data.get("approve", "true")).lower() in ("true", "1", "yes")
    with get_db() as db:
        if not approve:
            db.execute("BEGIN IMMEDIATE")
            payment = db.execute(
                "SELECT status FROM payments WHERE id=?",
                (payment_id,),
            ).fetchone()
            if not payment:
                return jsonify({"ok": False, "error": "To‘lov topilmadi"}), 404
            if payment["status"] != "pending":
                return jsonify({"ok": False, "error": "To‘lov holati yaroqsiz"}), 409
            db.execute("UPDATE payments SET status='rejected' WHERE id=?", (payment_id,))
            return jsonify({"ok": True, "status": "rejected"})

        activated, error = activate_premium(
            db,
            payment_id,
            data.get("received_amount"),
            data.get("provider"),
            data.get("transaction_id"),
        )
        if not activated:
            return jsonify({"ok": False, "error": error}), 400
    return jsonify({"ok": True, "status": "paid"})




if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=5000,
        debug=os.environ.get("FLASK_DEBUG", "").lower() in {"1", "true", "yes"},
        use_reloader=False,
    ) 