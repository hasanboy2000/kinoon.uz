import json
import sqlite3
import uuid
import base64
import os
import re
import ipaddress
import socket
import hashlib
import secrets
import hmac
import smtplib
import time
from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal, InvalidOperation
from email.message import EmailMessage
from werkzeug.utils import secure_filename
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urljoin, urlparse
from datetime import datetime, timedelta

import jwt
from dotenv import load_dotenv
from flask import Flask, Response, jsonify, redirect, render_template, request, send_from_directory, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

load_dotenv(Path(__file__).resolve().parent / ".env")

APP_ENV = os.environ.get("APP_ENV", "development").strip().lower()
IS_PRODUCTION = APP_ENV == "production"
FLASK_SECRET_KEY = os.environ.get("FLASK_SECRET_KEY", "")
ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "admin" if not IS_PRODUCTION else "")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "123456" if not IS_PRODUCTION else "")

if IS_PRODUCTION:
    missing_settings = [
        name for name, value in (
            ("FLASK_SECRET_KEY", FLASK_SECRET_KEY),
            ("ADMIN_USERNAME", ADMIN_USERNAME),
            ("ADMIN_PASSWORD", ADMIN_PASSWORD),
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

app = Flask(__name__)
app.secret_key = FLASK_SECRET_KEY or "local-development-secret-change-before-deploy"
SETTINGS_FILE = Path(__file__).resolve().parent / "admin_settings.json"
OFFICIAL_CATALOG_FILE = Path(__file__).resolve().parent / "official_youtube_catalog.json"
if not SETTINGS_FILE.exists():
    SETTINGS_FILE.write_text(json.dumps({
        "telegram_link": "https://t.me/ZENVIO_Bot",
        "bot_token": "",
        "bot_username": "ZENVIO_Bot",
        "carousel_interval_seconds": 2,
    }, ensure_ascii=False), encoding="utf-8")

def get_settings():
    try:
        return json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, FileNotFoundError):
        return {"telegram_link": "", "bot_token": "", "bot_username": ""}

def save_settings(settings):
    SETTINGS_FILE.write_text(json.dumps(settings, ensure_ascii=False, indent=2), encoding="utf-8")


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


def create_unique_public_id(db):
    while True:
        public_id = f"{secrets.randbelow(10000000):07d}"
        if not db.execute("SELECT 1 FROM accounts WHERE public_id=?", (public_id,)).fetchone():
            return public_id


DB_FILE = Path(__file__).resolve().parent / "zenvio.db"

CHANNEL_LANGUAGE_LABELS = {
    "uz": "O'zbek",
    "tr": "Turk",
    "en": "Ingliz",
    "ru": "Rus",
    "ko": "Koreys",
    "kk": "Qozoq",
}
CHANNEL_LANGUAGE_FILES = {
    "uz": "uzb",
    "tr": "tur",
    "ko": "kor",
    "en": "eng",
    "ru": "rus",
    "kk": "kaz",
}
MOVIE_LANGUAGE_LABELS = {
    "tr": "Turkcha",
    "uz": "O‘zbekcha",
    "en": "Inglizcha",
    "kk": "Qozoqcha",
    "ru": "Ruscha",
}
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


def channel_language_code(value):
    language = str(value or "").casefold()
    if re.search(r"\b(kazakh|qazaq|qozoq|kaz|kk)\b", language) or "қазақ" in language:
        return "kk"
    if re.search(r"\b(turk|turkcha|turkish|tur|tr)\b", language) or "türk" in language:
        return "tr"
    if re.search(r"\b(kore|koreys|korean|ko)\b", language) or "한국" in language:
        return "ko"
    if re.search(r"\b(ingliz|english|eng|en)\b", language):
        return "en"
    if re.search(r"\b(rus|russian|ru)\b", language) or "рус" in language:
        return "ru"
    return "uz"


@contextmanager
def get_db():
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
                operator TEXT NOT NULL DEFAULT '',
                editor TEXT NOT NULL DEFAULT '',
                cast TEXT NOT NULL DEFAULT '',
                screenshots TEXT NOT NULL DEFAULT '',
                backdrop TEXT NOT NULL DEFAULT '',
                download_url TEXT NOT NULL DEFAULT '',
                telegram_download_url TEXT NOT NULL DEFAULT '',
                google_play_url TEXT NOT NULL DEFAULT '',
                app_store_url TEXT NOT NULL DEFAULT '',
                kp_rating TEXT NOT NULL DEFAULT '',
                imdb_rating TEXT NOT NULL DEFAULT ''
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
                text TEXT NOT NULL,
                created_at TEXT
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
        }.items():
            if column not in content_columns:
                db.execute(f"ALTER TABLE content ADD COLUMN {column} {definition}")
                content_columns.add(column)
        db.execute(
            "CREATE INDEX IF NOT EXISTS idx_content_ratings_content ON content_ratings(content_id)"
        )
        db.execute(
            "CREATE INDEX IF NOT EXISTS idx_shorts_active_order ON shorts(active, created_at)"
        )
        comment_columns = {row["name"] for row in db.execute("PRAGMA table_info(comments)").fetchall()}
        if "video_id" not in comment_columns:
            db.execute("ALTER TABLE comments ADD COLUMN video_id TEXT DEFAULT ''")
        db.execute("UPDATE comments SET video_id=content_id WHERE video_id='' OR video_id IS NULL")
        for item in db.execute(
            "SELECT id,genre FROM content WHERE type='tv' AND (language IS NULL OR language='')"
        ).fetchall():
            db.execute(
                "UPDATE content SET language=? WHERE id=?",
                (channel_language_code(item["genre"]), item["id"]),
            )

        reset_marker = Path(__file__).resolve().parent / ".demo-content-reset"
        if not reset_marker.exists():
            db.execute("DELETE FROM content")
            reset_marker.write_text("reset", encoding="utf-8")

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
                    (display_name[:40], identity["id"]),
                )
                identity = db.execute("SELECT * FROM accounts WHERE id=?", (identity["id"],)).fetchone()
            return identity

        account = db.execute("SELECT * FROM accounts WHERE id=?", (link_account_id,)).fetchone() if link_account_id else None
        if account:
            account_id = account["id"]
            db.execute("UPDATE accounts SET provider=? WHERE id=?", (provider, account_id))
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
                 now.isoformat(), end.isoformat(), now.isoformat(), display_name[:40] or None),
            )
        db.execute(
            "INSERT INTO account_identities (provider,subject,account_id,created_at) VALUES (?,?,?,?)",
            (provider, subject, account_id, datetime.utcnow().isoformat()),
        )
        return db.execute("SELECT * FROM accounts WHERE id=?", (account_id,)).fetchone()


def begin_provider_login(provider):
    state = secrets.token_urlsafe(32)
    session[f"{provider}_oauth_state"] = state
    session[f"{provider}_link_account_id"] = (
        session.get("account_id") if session.get("authenticated") else None
    )
    return state


def complete_provider_login(provider, subject, display_name=""):
    state_key = {"Google": "google", "iCloud": "apple"}.get(
        provider, provider.casefold()
    )
    link_account_id = session.pop(f"{state_key}_link_account_id", None)
    account = account_for_identity(
        provider, subject, display_name, link_account_id=link_account_id
    )
    account_id = account["id"]
    session.clear()
    session["authenticated"] = True
    session["account_id"] = account_id
    session["provider"] = provider


def provider_error(code):
    session["auth_error"] = code
    return redirect(url_for("home"))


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
    return Response(
        "User-agent: *\n"
        "Allow: /\n"
        "Sitemap: https://kinoon.uz/sitemap.xml\n",
        mimetype="text/plain",
    )


@app.get("/sitemap.xml")
def sitemap():
    return Response(
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        "<url><loc>https://kinoon.uz/</loc></url>"
        "</urlset>",
        mimetype="application/xml",
    )


def assign_catalog_codes(items):
    used_codes = set()
    for item in sorted(items, key=lambda value: str(value["id"])):
        digest = hashlib.sha256(str(item["id"]).encode("utf-8")).hexdigest()
        code = 10000 + int(digest[:12], 16) % 90000
        while code in used_codes:
            code = 10000 + ((code - 10000 + 1) % 90000)
        used_codes.add(code)
        item["catalog_code"] = str(code)


@app.get("/")
def home():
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
        view_counts = {
            row["content_id"]: dict(row)
            for row in db.execute("""
                SELECT v.content_id, COUNT(*) AS total,
                       SUM(CASE WHEN v.viewed_at>=? THEN 1 ELSE 0 END) AS today,
                       SUM(CASE WHEN v.viewed_at>=? THEN 1 ELSE 0 END) AS week,
                       SUM(CASE WHEN v.viewed_at>=? THEN 1 ELSE 0 END) AS month
                FROM views v
                JOIN content c ON c.id=v.content_id
                WHERE c.active=1 AND c.type IN ('movie','serial','anime')
                GROUP BY v.content_id
            """, (today_start, week_start, month_start)).fetchall()
        }
        rating_counts = {
            row["content_id"]: dict(row)
            for row in db.execute("""
                SELECT content_id, COUNT(*) AS rating_count, AVG(rating) AS rating_average
                FROM content_ratings
                GROUP BY content_id
            """).fetchall()
        }
        comment_counts = {
            row["content_id"]: row["total"]
            for row in db.execute("""
                SELECT content_id, COUNT(*) AS total
                FROM comments
                WHERE content_id IS NOT NULL AND content_id!=''
                GROUP BY content_id
            """).fetchall()
        }
        good_likes_counts = {
            row["video_id"]: row["total"]
            for row in db.execute("""
                SELECT video_id,COUNT(*) AS total
                FROM video_reactions
                WHERE reaction='good'
                GROUP BY video_id
            """).fetchall()
        }
        serials = [dict(row) for row in db.execute(
            "SELECT * FROM content WHERE type='serial' AND active=1 ORDER BY sort_order,title"
        ).fetchall()]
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
    assign_catalog_codes(catalog_items)
    for item in catalog_items:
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
    explore_items = [
        item for item in catalog_items if item["type"] in ("movie", "serial")
    ]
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
    recommendation_items = sorted(
        [dict(item) for item in catalog_items],
        key=lambda item: (-item["views_count"], item.get("title") or ""),
    )
    most_liked_items = sorted(
        (dict(item) for item in explore_items),
        key=lambda item: (
            -item["good_likes_count"],
            -item["views_count"],
            item.get("title") or "",
        ),
    )
    newest_items = sorted(
        (dict(item) for item in catalog_items if item.get("created_at")),
        key=lambda item: (item.get("created_at") or "", item.get("title") or ""),
        reverse=True,
    )
    return render_template(
        "index.html",
        authenticated=session.get("authenticated", False),
        telegram_link=settings.get("telegram_link", ""),
        auth_error=session.pop("auth_error", ""),
        homepage_media=homepage_media,
        carousel_interval=settings.get("carousel_interval_seconds", 2),
        catalog=movies,
        movie_language_sections=movie_language_sections,
        uncategorized_movies=uncategorized_movies,
        anime=anime,
        serials=serials,
        search_items=catalog_items,
        recommendation_items=recommendation_items,
        explore_items=explore_items,
        newest_items=newest_items,
        most_liked_items=most_liked_items,
        social_links=configured_social_links(settings),
        contact_email=settings.get("contact_email", ""),
        google_site_verification=os.environ.get("GOOGLE_SITE_VERIFICATION", "").strip(),
    )


@app.get("/admin")
def admin():
    if not session.get("admin_authenticated"):
        return render_template("admin_login.html")
    settings = get_settings()
    with get_db() as db:
        content = [dict(row) for row in db.execute(
            "SELECT * FROM content WHERE type!='tv' ORDER BY type,sort_order,title"
        ).fetchall()]
        premiere_ids = settings.get("featured_content_ids", [])
        plans = [dict(row) for row in db.execute("SELECT * FROM plans ORDER BY days").fetchall()]
        payments = [dict(row) for row in db.execute(
            """SELECT p.*, a.public_id AS account_public_id, a.display_name AS account_name
               FROM payments p LEFT JOIN accounts a ON a.id=p.account_id
               ORDER BY p.created_at DESC"""
        ).fetchall()]
        accounts = [dict(row) for row in db.execute("SELECT * FROM accounts ORDER BY created_at DESC").fetchall()]
        episode_rows = [dict(row) for row in db.execute(
            """SELECT e.*, c.title AS content_title FROM episodes e
               LEFT JOIN content c ON c.id=e.content_id
               ORDER BY e.season,e.episode_number"""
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
        stats = {
            "movies": db.execute("SELECT COUNT(*) FROM content WHERE type='movie' AND active=1").fetchone()[0],
            "serials": db.execute("SELECT COUNT(*) FROM content WHERE type='serial' AND active=1").fetchone()[0],
            "anime": db.execute("SELECT COUNT(*) FROM content WHERE type='anime' AND active=1").fetchone()[0],
            "tv": db.execute("SELECT COUNT(*) FROM content WHERE type='tv' AND active=1").fetchone()[0],
            "users": db.execute("SELECT COUNT(*) FROM accounts").fetchone()[0],
            "paid_users": db.execute("SELECT COUNT(*) FROM accounts WHERE subscription_status='paid'").fetchone()[0],
            "views": db.execute("SELECT COUNT(*) FROM views").fetchone()[0],
            "payments": db.execute("SELECT COUNT(*) FROM payments").fetchone()[0],
            "comments": db.execute("SELECT COUNT(*) FROM comments").fetchone()[0],
        }
        top_views = [dict(row) for row in db.execute(
            """SELECT COALESCE(c.title,v.channel_name,'Nomalum') AS name, COUNT(*) AS total
               FROM views v LEFT JOIN content c ON c.id=v.content_id
               GROUP BY name ORDER BY total DESC LIMIT 10"""
        ).fetchall()]
        least_views = [dict(row) for row in db.execute(
            """SELECT COALESCE(c.title,v.channel_name,'Nomalum') AS name, COUNT(*) AS total
               FROM views v LEFT JOIN content c ON c.id=v.content_id
               WHERE COALESCE(c.title,v.channel_name,'') != ''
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

        language_views = []
        for code, label in CHANNEL_LANGUAGE_LABELS.items():
            language_count = db.execute(
                """SELECT COUNT(*) FROM views v
                   JOIN content c ON c.id=v.content_id
                   WHERE c.type='tv' AND c.language=?""",
                (code,),
            ).fetchone()[0]
            if language_count == 0:
                language_count = db.execute(
                    """SELECT COUNT(*) FROM views v
                       JOIN content c ON c.id=v.content_id
                       WHERE c.type='tv' AND c.genre LIKE ?""",
                    (f"%{label}%",),
                ).fetchone()[0]
            language_views.append({"code": code, "label": label, "total": language_count})

        catalog_language_stats = []
        for code, label in CHANNEL_LANGUAGE_LABELS.items():
            counts = {}
            for content_type in ("movie", "serial", "anime"):
                count = db.execute(
                    """SELECT COUNT(*) FROM content
                       WHERE type=? AND active=1
                       AND (language=? OR genre LIKE ?)""",
                    (content_type, code, f"%{label}%"),
                ).fetchone()[0]
                counts[content_type] = count
            catalog_language_stats.append({"code": code, "label": label, **counts})

        analytics = {
            "daily_views": daily_views,
            "language_views": language_views,
            "top_views": top_views,
            "least_views": least_views,
            "catalog_language_stats": catalog_language_stats,
        }
    return render_template(
        "admin.html",
        settings=settings,
        catalog=[item for item in content if item["type"] == "movie"],
        anime=[item for item in content if item["type"] == "anime"],
        serials=[item for item in content if item["type"] == "serial"],
        premiere_items=sorted(
            [item for item in content if item["type"] in ("movie", "serial", "anime") and item["active"]],
            key=lambda item: (item.get("year") or "", item.get("title") or ""),
            reverse=True,
        ),
        premiere_ids=premiere_ids,
        content=content,
        plans=plans,
        payments=payments,
        accounts=accounts,
        episodes=episode_rows,
        shorts=short_rows,
        comments=comment_rows,
        contact_requests=contact_rows,
        social_links_text="\n".join(
            f"{item['name']} | {item['url']}" for item in configured_social_links(settings)
        ),
        stats=stats,
        top_views=top_views,
        analytics=analytics,
    )


@app.post("/admin/login")
def admin_login():
    data = request.form
    username = data.get("username", "").encode("utf-8")
    password = data.get("password", "").encode("utf-8")
    if (
        ADMIN_USERNAME
        and ADMIN_PASSWORD
        and hmac.compare_digest(username, ADMIN_USERNAME.encode("utf-8"))
        and hmac.compare_digest(password, ADMIN_PASSWORD.encode("utf-8"))
    ):
        session["admin_authenticated"] = True
        return redirect(url_for("admin"))
    return render_template("admin_login.html", error="Login yoki parol noto'g'ri")


@app.post("/admin/logout")
def admin_logout():
    session.pop("admin_authenticated", None)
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
    settings["free_uzbek_channels"] = str(data.get("free_uzbek_channels", "true")).lower() in ("true", "1", "on")
    save_settings(settings)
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
    try:
        social_links = parse_social_links(data.get("social_links", ""))
    except ValueError as error:
        return jsonify({"ok": False, "error": str(error)}), 400
    contact_email = str(data.get("contact_email", "")).strip()
    if contact_email and (
        len(contact_email) > 254
        or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", contact_email)
    ):
        return jsonify({"ok": False, "error": "Murojaat email manzili noto‘g‘ri."}), 400

    settings = get_settings()
    settings["social_links"] = social_links
    settings["contact_email"] = contact_email
    save_settings(settings)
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


@app.post("/admin/telegram/webhook/setup")
def admin_telegram_webhook_setup():
    if not session.get("admin_authenticated"):
        return jsonify({"ok": False, "error": "Admin sessiyasi kerak"}), 403
    settings = get_settings()
    bot_token = os.environ.get("TELEGRAM_BOT_TOKEN") or settings.get("bot_token", "")
    webhook_base_url = str(settings.get("telegram_webhook_base_url", "")).rstrip("/")
    if not bot_token:
        return jsonify({"ok": False, "error": "Avval Telegram bot tokenini kiriting"}), 400
    if not webhook_base_url:
        return jsonify({"ok": False, "error": "Avval ommaviy HTTPS domenini kiriting"}), 400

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
            "allowed_updates": ["message"],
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
    complete_provider_login("Google", subject, str(user.get("name", "")))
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
    if not account["password_hash"].startswith(("scrypt:", "pbkdf2:")):
        with get_db() as db:
            db.execute(
                "UPDATE accounts SET password_hash=? WHERE id=?",
                (hash_password(password), account["id"]),
            )
    session.clear()
    session["authenticated"] = True
    session["account_id"] = account["id"]
    session["provider"] = account["provider"] or "ID"
    return jsonify({"ok": True, "public_id": public_id})


def telegram_bot_send_message(bot_token, chat_id, text):
    telegram_api_request(bot_token, "sendMessage", {
        "chat_id": chat_id,
        "text": text,
    })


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


def telegram_bot_message_reply(message):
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
    if command == "/start":
        if argument.startswith("link_"):
            code = argument[5:]
            if not re.fullmatch(r"[A-Za-z0-9_-]{20,64}", code):
                return chat_id, "Ulash havolasi noto‘g‘ri. Sayt profilidan yangi havola oling."
            _, reply = telegram_bot_link_account(subject, code)
            return chat_id, reply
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


@app.post("/telegram/webhook")
def telegram_webhook():
    settings = get_settings()
    bot_token = os.environ.get("TELEGRAM_BOT_TOKEN") or settings.get("bot_token", "")
    secret_token = str(settings.get("telegram_webhook_secret", ""))
    if not bot_token or not secret_token:
        return jsonify({"ok": False, "error": "Telegram webhook sozlanmagan"}), 503
    supplied_secret = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
    if not hmac.compare_digest(supplied_secret, secret_token):
        return jsonify({"ok": False, "error": "Webhook tasdiqlanmadi"}), 403
    update = request.get_json(silent=True)
    if not isinstance(update, dict) or not str(update.get("update_id", "")).isdigit():
        return jsonify({"ok": False, "error": "Telegram update noto‘g‘ri"}), 400

    update_id = str(update["update_id"])
    message = update.get("message")
    if not isinstance(message, dict):
        return jsonify({"ok": True})
    with get_db() as db:
        inserted = db.execute(
            "INSERT OR IGNORE INTO telegram_bot_updates (update_id,received_at) VALUES (?,?)",
            (update_id, datetime.utcnow().isoformat()),
        )
        if inserted.rowcount == 0:
            return jsonify({"ok": True, "duplicate": True})

    try:
        reply = telegram_bot_message_reply(message)
        if reply:
            telegram_bot_send_message(bot_token, reply[0], reply[1])
    except (RuntimeError, sqlite3.Error):
        with get_db() as db:
            db.execute("DELETE FROM telegram_bot_updates WHERE update_id=?", (update_id,))
        return jsonify({"ok": False, "error": "Telegram xabarini qayta ishlashda xatolik"}), 502
    return jsonify({"ok": True})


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
        "display_name": account["display_name"] or "Husanboy",
        "avatar": account["avatar"] or "",
        "provider": account["provider"] or "ID",
        "has_password": bool(account["password_hash"]),
    })


@app.post("/admin/content")
def admin_content_save():
    if not session.get("admin_authenticated"):
        return jsonify({"ok": False, "error": "Admin sessiyasi kerak"}), 403
    data = request.get_json(silent=True) or {}
    content_id = str(data.get("id", "")).strip() or str(uuid.uuid4())
    if not str(data.get("title", "")).strip():
        return jsonify({"ok": False, "error": "Nomi majburiy"}), 400
    content_type = str(data.get("type", "movie")).strip()
    try:
        min_age = int(data.get("min_age", 0) or 0)
    except (TypeError, ValueError):
        return jsonify({"ok": False, "error": "Yosh toifasini tanlang"}), 400
    if min_age not in (0, 7, 12, 16, 18):
        return jsonify({"ok": False, "error": "Yosh toifasi 0+, 7+, 12+, 16+ yoki 18+ bo‘lishi kerak"}), 400
    if content_type == "tv":
        min_age = 0
    genre = str(data.get("genre", "")).strip()
    content_language = ""
    if content_type == "tv":
        content_language = str(data.get("tv_language", "")).strip()
        if content_language not in CHANNEL_LANGUAGE_LABELS:
            content_language = channel_language_code(genre)
        genre = str(data.get("tv_group", genre)).strip()
        if genre.casefold() in {label.casefold() for label in CHANNEL_LANGUAGE_LABELS.values()}:
            genre = ""
        if not str(data.get("video_url", "")).strip():
            return jsonify({"ok": False, "error": "Kanal havolasi majburiy"}), 400
    elif content_type == "movie":
        content_language = str(data.get("movie_language", "")).strip()
        if content_language not in MOVIE_LANGUAGE_LABELS:
            content_language = ""
    screenshot_urls = [
        line.strip()
        for line in str(data.get("screenshots", "")).splitlines()
        if line.strip()
    ]
    if len(screenshot_urls) > 15:
        return jsonify({"ok": False, "error": "Ko‘pi bilan 15 ta screenshot URL kiriting"}), 400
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
    }
    with get_db() as db:
        db.execute("""
            INSERT INTO content (
                id,type,title,year,genre,summary,language,poster,video_url,quality,active,sort_order,created_at,min_age,
                original_title,russian_title,country,release_date,world_premiere,duration,director,writer,producer,operator,editor,cast,screenshots,backdrop,download_url,telegram_download_url,google_play_url,app_store_url,kp_rating,imdb_rating
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(id) DO UPDATE SET
                type=excluded.type,title=excluded.title,year=excluded.year,genre=excluded.genre,summary=excluded.summary,language=excluded.language,
                poster=excluded.poster,video_url=excluded.video_url,quality=excluded.quality,
                active=excluded.active,sort_order=excluded.sort_order,min_age=excluded.min_age,
                original_title=excluded.original_title,russian_title=excluded.russian_title,country=excluded.country,
                release_date=excluded.release_date,world_premiere=excluded.world_premiere,duration=excluded.duration,
                director=excluded.director,writer=excluded.writer,producer=excluded.producer,
                operator=excluded.operator,editor=excluded.editor,cast=excluded.cast,screenshots=excluded.screenshots,
                backdrop=excluded.backdrop,download_url=excluded.download_url,telegram_download_url=excluded.telegram_download_url,
                google_play_url=excluded.google_play_url,app_store_url=excluded.app_store_url,
                kp_rating=excluded.kp_rating,imdb_rating=excluded.imdb_rating
        """, (
            content_id, content_type, str(data.get("title", "")).strip(),
            str(data.get("year", "")).strip(), genre,
            str(data.get("summary", "")).strip(), content_language,
            str(data.get("poster", "")).strip(), str(data.get("video_url", "")).strip(),
            str(data.get("quality", "4K")).strip(), int(data.get("active", 1)),
            int(data.get("sort_order", 0)), datetime.utcnow().isoformat(), min_age,
            details["original_title"], details["russian_title"], details["country"], details["release_date"],
            details["world_premiere"], details["duration"],
            details["director"], details["writer"], details["producer"], details["operator"],
            details["editor"], details["cast"], details["screenshots"], details["backdrop"],
            details["download_url"], details["telegram_download_url"], details["google_play_url"], details["app_store_url"],
            details["kp_rating"], details["imdb_rating"],
        ))
    CHANNEL_CACHE.clear()
    return jsonify({"ok": True, "id": content_id})


@app.post("/admin/content/delete")
def admin_content_delete():
    if not session.get("admin_authenticated"):
        return jsonify({"ok": False, "error": "Admin sessiyasi kerak"}), 403
    data = request.get_json(silent=True) or {}
    with get_db() as db:
        content_id = str(data.get("id", ""))
        db.execute("DELETE FROM shorts WHERE content_id=?", (content_id,))
        db.execute("DELETE FROM content WHERE id=?", (content_id,))
    CHANNEL_CACHE.clear()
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

    CHANNEL_CACHE.clear()
    settings = get_settings()
    settings["catalog_import_completed"] = True
    settings["catalog_import_version"] = 1
    settings["catalog_import_counts"] = imported
    save_settings(settings)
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
    data = request.get_json(silent=True) or {}
    episode_id = str(data.get("id", "")).strip() or str(uuid.uuid4())
    if not str(data.get("content_id", "")).strip():
        return jsonify({"ok": False, "error": "Serial yoki anime tanlanmagan"}), 400
    with get_db() as db:
        db.execute("""
            INSERT INTO episodes (id,content_id,title,season,episode_number,video_url,sort_order)
            VALUES (?,?,?,?,?,?,?)
            ON CONFLICT(id) DO UPDATE SET
                content_id=excluded.content_id,title=excluded.title,season=excluded.season,
                episode_number=excluded.episode_number,video_url=excluded.video_url,
                sort_order=excluded.sort_order
        """, (
            episode_id, str(data["content_id"]), str(data.get("title", "")).strip(),
            int(data.get("season", 1)), int(data.get("episode_number", 1)),
            str(data.get("video_url", "")).strip(), int(data.get("sort_order", 0)),
        ))
    return jsonify({"ok": True, "id": episode_id})


@app.post("/admin/episode/delete")
def admin_episode_delete():
    if not session.get("admin_authenticated"):
        return jsonify({"ok": False, "error": "Admin sessiyasi kerak"}), 403
    data = request.get_json(silent=True) or {}
    with get_db() as db:
        db.execute("DELETE FROM episodes WHERE id=?", (str(data.get("id", "")),))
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
    account_id = session.get("account_id")
    with get_db() as db:
        db.execute(
            "INSERT INTO views (id,account_id,content_id,channel_name,viewed_at) VALUES (?,?,?,?,?)",
            (str(uuid.uuid4()), account_id, str(data.get("content_id", "")).strip(),
             str(data.get("channel_name", "")).strip(), datetime.utcnow().isoformat()),
        )
        if account_id:
            db.execute(
                "INSERT INTO watch_history (id,account_id,content_id,channel_name,viewed_at) VALUES (?,?,?,?,?)",
                (str(uuid.uuid4()), account_id, str(data.get("content_id", "")).strip(),
                 str(data.get("channel_name", "")).strip(), datetime.utcnow().isoformat()),
            )
    return jsonify({"ok": True})


@app.post("/api/comments")
def add_comment():
    if not session.get("authenticated"):
        return jsonify({"ok": False, "error": "Avval tizimga kiring"}), 401
    data = request.get_json(silent=True) or {}
    text = str(data.get("text", "")).strip()
    content_id = str(data.get("content_id", "")).strip()
    video_id = str(data.get("video_id", "")).strip() or content_id
    if not text:
        return jsonify({"ok": False, "error": "Izoh bo'sh bo'lishi mumkin emas"}), 400
    with get_db() as db:
        db.execute(
            "INSERT INTO comments (id,account_id,content_id,video_id,text,created_at) VALUES (?,?,?,?,?,?)",
            (str(uuid.uuid4()), session.get("account_id"), content_id, video_id,
             text, datetime.utcnow().isoformat()),
        )
    return jsonify({"ok": True})


@app.get("/api/episodes")
def list_episodes():
    content_id = str(request.args.get("content_id", "")).strip()
    with get_db() as db:
        rows = db.execute(
            """SELECT id,title,season,episode_number,video_url
               FROM episodes WHERE content_id=? ORDER BY sort_order,season,episode_number""",
            (content_id,),
        ).fetchall()
    return jsonify({"ok": True, "episodes": [dict(row) for row in rows]})


@app.get("/api/comments")
def list_comments():
    content_id = str(request.args.get("content_id", "")).strip()
    video_id = str(request.args.get("video_id", "")).strip()
    with get_db() as db:
        if video_id:
            rows = db.execute(
                "SELECT text,created_at FROM comments WHERE video_id=? ORDER BY created_at DESC LIMIT 100",
                (video_id,),
            ).fetchall()
        else:
            rows = db.execute(
                "SELECT text,created_at FROM comments WHERE content_id=? AND (video_id='' OR video_id IS NULL) ORDER BY created_at DESC LIMIT 100",
                (content_id,),
            ).fetchall()
    return jsonify({"ok": True, "comments": [dict(row) for row in rows]})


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
            FROM watch_history h LEFT JOIN content c ON c.id=h.content_id
            WHERE h.account_id=? ORDER BY h.viewed_at DESC LIMIT 100
        """, (account_id,)).fetchall()
        transactions = db.execute(
            "SELECT * FROM balance_transactions WHERE account_id=? ORDER BY created_at DESC",
            (account_id,),
        ).fetchall()
    return jsonify({
        "ok": True,
        "profile": {
            "display_name": account["display_name"] or "Husanboy",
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
    bot_token = os.environ.get("TELEGRAM_BOT_TOKEN") or settings.get("bot_token", "")
    bot_username = (os.environ.get("TELEGRAM_BOT_USERNAME") or settings.get("bot_username", "")).lstrip("@")
    if not bot_token or not settings.get("telegram_webhook_active"):
        return jsonify({"ok": False, "error": "Telegram bot hali webhook bilan ulanmagan"}), 503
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
    display_name = str(data.get("display_name", "")).strip()[:40]
    with get_db() as db:
        db.execute(
            "UPDATE accounts SET display_name=? WHERE id=?",
            (display_name or "Husanboy", account["id"]),
        )
    return jsonify({"ok": True})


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
    account = get_or_create_account(session.get("provider", ""))
    upload_dir = Path(__file__).resolve().parent / "static" / "uploads" / "avatars"
    upload_dir.mkdir(parents=True, exist_ok=True)
    filename = f"{account['id']}_{secure_filename(uploaded.filename)}"
    upload_dir.joinpath(filename).write_bytes(uploaded.read())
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

    upload_dir = Path(__file__).resolve().parent / "static" / "uploads" / "payments"
    upload_dir.mkdir(parents=True, exist_ok=True)
    filename = f"{payment_id}_{secure_filename(uploaded.filename)}"
    upload_dir.joinpath(filename).write_bytes(uploaded.read())
    proof_url = f"/static/uploads/payments/{quote(filename)}"
    with get_db() as db:
        payment = db.execute(
            "SELECT account_id FROM payments WHERE id=?",
            (payment_id,),
        ).fetchone()
        if not payment or payment["account_id"] != session.get("account_id"):
            return jsonify({"ok": False, "error": "To‘lov topilmadi"}), 404
        db.execute("UPDATE payments SET proof=? WHERE id=?", (proof_url, payment_id))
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


CHANNEL_CACHE = {}
CHANNEL_CACHE_TTL_SECONDS = 300
CHANNEL_CATALOG_CACHE = {}
CHANNEL_CATALOG_CACHE_TTL_SECONDS = 900
def load_channel_catalog(language):
    cached = CHANNEL_CATALOG_CACHE.get(language)
    if cached and time.monotonic() - cached["time"] < CHANNEL_CATALOG_CACHE_TTL_SECONDS:
        return [dict(channel) for channel in cached["channels"]]

    language_file = CHANNEL_LANGUAGE_FILES[language]
    with urlopen(
        f"https://iptv-org.github.io/iptv/languages/{language_file}.m3u",
        timeout=8,
    ) as response:
        playlist = response.read().decode("utf-8", errors="replace")

    channels = []
    current = None
    blocked_terms = ("18+", "18 plus", "adult", "xxx", "porn", "bcs", "british crime")
    for line in playlist.splitlines():
        line = line.strip()
        if line.startswith("#EXTINF"):
            current = {
                "name": line.rsplit(",", 1)[-1].strip() or "Nomsiz kanal",
                "logo": "",
                "group": "",
            }
            for key, field in (("tvg-logo=", "logo"), ("group-title=", "group")):
                marker_index = line.find(key)
                if marker_index < 0:
                    continue
                start = marker_index + len(key)
                quote = line[start:start + 1]
                if quote in ("'", '"'):
                    end = line.find(quote, start + 1)
                    current[field] = line[start + 1:end] if end >= 0 else ""
                else:
                    end = line.find(" ", start)
                    current[field] = line[start:end if end >= 0 else None]
        elif line and not line.startswith("#") and current:
            current["url"] = line
            name = current["name"].lower()
            parsed_url = urlparse(line)
            if (
                parsed_url.scheme in ("http", "https")
                and parsed_url.hostname
                and not any(term in name for term in blocked_terms)
            ):
                channels.append(current)
            current = None

    unique = []
    seen = set()
    for channel in channels:
        key = (channel["name"].casefold(), channel["url"])
        if key not in seen:
            seen.add(key)
            unique.append(channel)
    CHANNEL_CATALOG_CACHE[language] = {
        "time": time.monotonic(),
        "channels": [dict(channel) for channel in unique],
    }
    return unique


def save_catalog_channel(db, channel, language):
    existing = db.execute(
        "SELECT id,genre,language FROM content WHERE type='tv' AND video_url=?",
        (channel["url"],),
    ).fetchone()
    group = str(channel.get("group", "")).strip()
    if existing:
        channel_id = existing["id"]
        db.execute(
            "UPDATE content SET active=1,genre=?,language=? WHERE id=?",
            (
                group or existing["genre"] or "",
                existing["language"] or language,
                channel_id,
            ),
        )
        return channel_id, False

    channel_id = str(uuid.uuid4())
    db.execute(
        """INSERT INTO content
           (id,type,title,year,genre,language,poster,video_url,quality,active,sort_order)
           VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
        (
            channel_id, "tv", channel["name"], "",
            group, language, str(channel.get("logo", "")).strip(),
            channel["url"], "HD", 1, 0,
        ),
    )
    return channel_id, True


@app.get("/admin/channels/catalog")
def admin_channel_catalog():
    if not session.get("admin_authenticated"):
        return jsonify({"ok": False, "error": "Admin sessiyasi kerak"}), 403
    language = str(request.args.get("lang", "")).strip().lower()
    if language not in CHANNEL_LANGUAGE_FILES:
        return jsonify({"ok": False, "error": "Noto'g'ri kanal tili"}), 400
    try:
        catalog = load_channel_catalog(language)
    except OSError as error:
        return jsonify({"ok": False, "error": f"Kanal katalogini yuklab bo'lmadi: {error}"}), 502

    with get_db() as db:
        saved = {
            row["video_url"]: bool(row["active"])
            for row in db.execute(
                "SELECT video_url,active FROM content WHERE type='tv' AND video_url IS NOT NULL"
            ).fetchall()
        }
    for channel in catalog:
        channel["added"] = saved.get(channel["url"], False)
        channel["existing"] = channel["url"] in saved
    return jsonify({"ok": True, "channels": catalog, "count": len(catalog)})


@app.post("/admin/channels/import")
def admin_channel_import():
    if not session.get("admin_authenticated"):
        return jsonify({"ok": False, "error": "Admin sessiyasi kerak"}), 403
    data = request.get_json(silent=True) or {}
    language = str(data.get("language", "")).strip().lower()
    if language not in CHANNEL_LANGUAGE_FILES:
        return jsonify({"ok": False, "error": "Noto'g'ri kanal tili"}), 400
    try:
        catalog = load_channel_catalog(language)
    except OSError as error:
        return jsonify({"ok": False, "error": f"Kanal katalogini yuklab bo'lmadi: {error}"}), 502

    added = 0
    with get_db() as db:
        for channel in catalog:
            _, was_added = save_catalog_channel(db, channel, language)
            added += int(was_added)
    CHANNEL_CACHE.clear()
    return jsonify({"ok": True, "total": len(catalog), "added": added})


@app.post("/admin/channels/import-all")
def admin_channel_import_all():
    if not session.get("admin_authenticated"):
        return jsonify({"ok": False, "error": "Admin sessiyasi kerak"}), 403

    catalogs = {}
    try:
        with ThreadPoolExecutor(max_workers=len(CHANNEL_LANGUAGE_FILES)) as executor:
            futures = {
                language: executor.submit(load_channel_catalog, language)
                for language in CHANNEL_LANGUAGE_FILES
            }
            for language, future in futures.items():
                catalogs[language] = future.result()
    except OSError as error:
        return jsonify({"ok": False, "error": f"Kanal kataloglarini yuklab bo'lmadi: {error}"}), 502

    added = 0
    counts = {}
    with get_db() as db:
        for language, catalog in catalogs.items():
            counts[language] = len(catalog)
            for channel in catalog:
                _, was_added = save_catalog_channel(db, channel, language)
                added += int(was_added)
    CHANNEL_CACHE.clear()
    return jsonify({"ok": True, "counts": counts, "added": added})


@app.post("/admin/channels/add")
def admin_channel_add():
    if not session.get("admin_authenticated"):
        return jsonify({"ok": False, "error": "Admin sessiyasi kerak"}), 403
    data = request.get_json(silent=True) or {}
    title = str(data.get("name", "")).strip()
    video_url = str(data.get("url", "")).strip()
    language = str(data.get("language", "")).strip().lower()
    parsed_url = urlparse(video_url)
    if not title or not video_url:
        return jsonify({"ok": False, "error": "Kanal nomi va havolasi majburiy"}), 400
    if language not in CHANNEL_LANGUAGE_LABELS:
        return jsonify({"ok": False, "error": "Noto'g'ri kanal tili"}), 400
    if parsed_url.scheme not in ("http", "https") or not parsed_url.hostname:
        return jsonify({"ok": False, "error": "Kanal havolasi http yoki https bo'lishi kerak"}), 400

    with get_db() as db:
        channel_id, _ = save_catalog_channel(db, {
            "name": title,
            "url": video_url,
            "logo": data.get("logo", ""),
            "group": data.get("group", ""),
        }, language)
    CHANNEL_CACHE.clear()
    return jsonify({"ok": True, "id": channel_id})


@app.get("/admin/channels/managed")
def admin_managed_channels():
    if not session.get("admin_authenticated"):
        return jsonify({"ok": False, "error": "Admin sessiyasi kerak"}), 403
    language = str(request.args.get("lang", "all")).strip().lower()
    if language != "all" and language not in CHANNEL_LANGUAGE_FILES:
        return jsonify({"ok": False, "error": "Noto'g'ri kanal tili"}), 400
    try:
        page = max(1, int(request.args.get("page", "1")))
    except ValueError:
        return jsonify({"ok": False, "error": "Sahifa raqami noto'g'ri"}), 400
    query = str(request.args.get("q", "")).strip().casefold()[:100]
    page_size = 50

    with get_db() as db:
        rows = [dict(row) for row in db.execute(
            "SELECT * FROM content WHERE type='tv' ORDER BY title"
        ).fetchall()]

    channels = []
    for row in rows:
        code = channel_language_code(row.get("language") or row.get("genre"))
        searchable = f"{row.get('title', '')} {row.get('genre', '')} {row.get('video_url', '')}".casefold()
        if language != "all" and code != language:
            continue
        if query and query not in searchable:
            continue
        row["language_label"] = CHANNEL_LANGUAGE_LABELS[code]
        channels.append(row)

    total = len(channels)
    pages = max(1, (total + page_size - 1) // page_size)
    page = min(page, pages)
    start = (page - 1) * page_size
    return jsonify({
        "ok": True,
        "channels": channels[start:start + page_size],
        "page": page,
        "pages": pages,
        "total": total,
    })


@app.get("/api/channels")
def channels():
    language = str(request.args.get("lang", "all")).strip().lower()
    if language != "all" and language not in CHANNEL_LANGUAGE_FILES:
        return jsonify({"ok": False, "error": "Noto'g'ri kanal tili"}), 400
    cached = CHANNEL_CACHE.get(language)
    if cached and (datetime.utcnow() - cached["time"]).total_seconds() < CHANNEL_CACHE_TTL_SECONDS:
        return jsonify({"ok": True, "channels": cached["channels"]})

    public_language_codes = {
        "uz": "uzb",
        "tr": "tur",
        "ko": "kor",
        "en": "eng",
        "ru": "rus",
        "kk": "kaz",
    }
    with get_db() as db:
        saved_channels = [dict(row) for row in db.execute(
            "SELECT * FROM content WHERE type='tv' AND active=1 ORDER BY sort_order,title"
        ).fetchall()]

    result = []
    blocked_terms = ("18+", "18 plus", "adult", "xxx", "porn", "bcs", "british crime")
    for channel in saved_channels:
        code = channel_language_code(channel.get("language") or channel.get("genre"))
        if language != "all" and code != language:
            continue
        if not channel.get("video_url"):
            continue
        if any(term in (channel.get("title") or "").lower() for term in blocked_terms):
            continue
        result.append({
            "name": channel["title"],
            "logo": channel.get("poster") or "",
            "group": channel.get("genre") or CHANNEL_LANGUAGE_LABELS[code],
            "url": channel["video_url"],
            "language": public_language_codes[code],
        })

    CHANNEL_CACHE[language] = {"time": datetime.utcnow(), "channels": result}
    return jsonify({"ok": True, "channels": result})


def safe_remote_url(raw_url):
    if not raw_url:
        return None
    parsed = urlparse(raw_url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return None
    host = parsed.hostname.lower()
    if host in ("localhost", "127.0.0.1", "::1"):
        return None
    try:
        for address in {item[4][0] for item in socket.getaddrinfo(host, None)}:
            ip_address = ipaddress.ip_address(address)
            if ip_address.is_private or ip_address.is_loopback:
                return None
    except (socket.gaierror, ValueError):
        return None
    return raw_url


CHANNEL_PROXY_TIMEOUT_SECONDS = 8


def inspect_channel_source(raw_url):
    remote_url = safe_remote_url(raw_url)
    if not remote_url:
        return {
            "available": False,
            "status": 0,
            "message": "Kanal havolasi noto'g'ri yoki ruxsat etilmagan.",
        }

    parsed = urlparse(remote_url)
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131 Safari/537.36",
        "Accept": "*/*",
        "Range": "bytes=0-4095",
        "Referer": f"{parsed.scheme}://{parsed.netloc}/",
    }
    try:
        with urlopen(
            Request(remote_url, headers=headers),
            timeout=CHANNEL_PROXY_TIMEOUT_SECONDS,
        ) as upstream:
            status = upstream.getcode() or 200
            prefix = upstream.read(4096)
            content_type = (upstream.headers.get("Content-Type") or "").lower()
            is_hls = ".m3u8" in parsed.path.lower() or "mpegurl" in content_type
            if not prefix:
                return {
                    "available": False,
                    "status": status,
                    "message": "Kanal manbasi bo'sh javob qaytardi.",
                }
            if is_hls and not prefix.lstrip().startswith(b"#EXTM3U"):
                return {
                    "available": False,
                    "status": status,
                    "message": "Kanal manbasi yaroqli HLS ro'yxatini qaytarmadi.",
                }
            return {
                "available": 200 <= status < 300,
                "status": status,
                "message": "Kanal manbasi javob berdi." if 200 <= status < 300
                else f"Kanal manbasi HTTP {status} qaytardi.",
            }
    except HTTPError as error:
        return {
            "available": False,
            "status": error.code,
            "message": f"Kanal manbasi HTTP {error.code} qaytardi.",
        }
    except (TimeoutError, socket.timeout):
        return {
            "available": False,
            "status": 0,
            "message": f"Kanal manbasiga {CHANNEL_PROXY_TIMEOUT_SECONDS} soniyada ulanib bo'lmadi.",
        }
    except URLError as error:
        if isinstance(error.reason, (TimeoutError, socket.timeout)):
            message = f"Kanal manbasiga {CHANNEL_PROXY_TIMEOUT_SECONDS} soniyada ulanib bo'lmadi."
        else:
            message = "Kanal manbasi bilan aloqa o'rnatilmadi."
        return {"available": False, "status": 0, "message": message}
    except OSError:
        return {
            "available": False,
            "status": 0,
            "message": "Kanal manbasi bilan aloqa o'rnatilmadi.",
        }


@app.post("/admin/channels/check")
def admin_channel_check():
    if not session.get("admin_authenticated"):
        return jsonify({"ok": False, "error": "Admin sessiyasi kerak"}), 403
    data = request.get_json(silent=True) or {}
    source_url = str(data.get("url", "")).strip()
    if not source_url:
        return jsonify({"ok": False, "error": "Kanal havolasi majburiy"}), 400
    return jsonify({"ok": True, **inspect_channel_source(source_url)})


@app.get("/api/channel_proxy")
def channel_proxy():
    remote_url = safe_remote_url(str(request.args.get("url", "")).strip())
    if not remote_url:
        return jsonify({"ok": False, "error": "Noto'g'ri kanal havolasi"}), 400

    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131 Safari/537.36",
        "Accept": "*/*",
        "Referer": f"{urlparse(remote_url).scheme}://{urlparse(remote_url).netloc}/",
    }
    if request.headers.get("Range"):
        headers["Range"] = request.headers["Range"]

    upstream = None
    try:
        upstream = urlopen(
            Request(remote_url, headers=headers),
            timeout=CHANNEL_PROXY_TIMEOUT_SECONDS,
        )
        status = upstream.getcode() or 200
        content_type = (upstream.headers.get("Content-Type") or "application/octet-stream").split(";")[0].strip()
        response_headers = {}
        for key in ("Content-Length", "Content-Range", "Accept-Ranges", "Cache-Control"):
            value = upstream.headers.get(key)
            if value:
                response_headers[key] = value

        prefix = upstream.read(16)
        is_manifest = (
            ".m3u8" in remote_url.lower()
            or "mpegurl" in content_type
            or prefix.lstrip().startswith(b"#EXTM3U")
        )

        if is_manifest:
            manifest_base_url = upstream.geturl()
            body = prefix + upstream.read()
            text = body.decode("utf-8", errors="replace")
            proxy_base = f"{request.host_url.rstrip('/')}/api/channel_proxy?url="
            rewritten = []
            for line in text.splitlines():
                stripped = line.strip()
                if stripped and not stripped.startswith("#"):
                    absolute = urljoin(manifest_base_url, stripped)
                    rewritten.append(f"{proxy_base}{quote(absolute, safe='')}")
                elif stripped.startswith("#") and 'URI="' in stripped:
                    rewritten.append(re.sub(
                        r'URI="([^"]+)"',
                        lambda match: f'URI="{proxy_base}{quote(urljoin(manifest_base_url, match.group(1)), safe="")}"',
                        line,
                    ))
                else:
                    rewritten.append(line)
            body = "\n".join(rewritten).encode("utf-8")
            content_type = "application/vnd.apple.mpegurl"
            response_headers["Content-Length"] = str(len(body))
            response_headers.pop("Content-Range", None)
            upstream.close()
            upstream = None

        response_headers["Content-Type"] = content_type
        response_headers["Access-Control-Allow-Origin"] = "*"
        response_headers["Cache-Control"] = "no-cache"
        if is_manifest:
            return app.response_class(body, status=status, headers=response_headers)

        def stream_response():
            try:
                if prefix:
                    yield prefix
                while True:
                    chunk = upstream.read(64 * 1024)
                    if not chunk:
                        break
                    yield chunk
            finally:
                upstream.close()

        return app.response_class(stream_response(), status=status, headers=response_headers)
    except HTTPError as error:
        if upstream is not None:
            upstream.close()
        app.logger.warning("Channel source refused request with HTTP %s", error.code)
        return jsonify({
            "ok": False,
            "error": "Kanal manbasi so‘rovni rad etdi.",
            "source_status": error.code,
        }), 502
    except (TimeoutError, socket.timeout):
        if upstream is not None:
            upstream.close()
        app.logger.warning("Channel source timed out")
        return jsonify({
            "ok": False,
            "error": "Kanal manbasiga ulanish vaqti tugadi.",
            "error_code": "timeout",
        }), 504
    except URLError as error:
        if upstream is not None:
            upstream.close()
        if isinstance(error.reason, (TimeoutError, socket.timeout)):
            app.logger.warning("Channel source timed out")
            return jsonify({
                "ok": False,
                "error": "Kanal manbasiga ulanish vaqti tugadi.",
                "error_code": "timeout",
            }), 504
        app.logger.warning("Channel source connection failed")
        return jsonify({
            "ok": False,
            "error": "Kanal manbasi bilan aloqa o'rnatilmadi.",
            "error_code": "upstream_unavailable",
        }), 502
    except OSError:
        if upstream is not None:
            upstream.close()
        app.logger.warning("Channel source connection failed")
        return jsonify({
            "ok": False,
            "error": "Kanal manbasi bilan aloqa o'rnatilmadi.",
            "error_code": "upstream_unavailable",
        }), 502
    except Exception:
        if upstream is not None:
            upstream.close()
        app.logger.exception("Unexpected channel proxy failure")
        return jsonify({
            "ok": False,
            "error": "Kanal oqimini yuklab bo'lmadi.",
            "error_code": "proxy_error",
        }), 502


if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=5000,
        debug=os.environ.get("FLASK_DEBUG", "").lower() in {"1", "true", "yes"},
        use_reloader=False,
    )