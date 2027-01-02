import io
import json
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, Mock, patch
from urllib.parse import parse_qs, quote, urlparse

_saved_database_url = os.environ.get("DATABASE_URL")
os.environ["DATABASE_URL"] = ""
import main as zenvio
if _saved_database_url is None:
    os.environ.pop("DATABASE_URL", None)
else:
    os.environ["DATABASE_URL"] = _saved_database_url


class AuthenticationTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.original_db_file = zenvio.DB_FILE
        zenvio.DB_FILE = Path(self.temp_dir.name) / "test.db"
        r2_configured_patcher = patch.object(zenvio, "R2_CONFIGURED", False)
        r2_configured_patcher.start()
        self.addCleanup(r2_configured_patcher.stop)
        with zenvio.get_db() as db:
            db.executescript("""
                CREATE TABLE accounts (
                    id TEXT PRIMARY KEY,
                    provider TEXT,
                    phone TEXT,
                    subscription_status TEXT DEFAULT 'trial',
                    subscription_start TEXT,
                    subscription_end TEXT,
                    created_at TEXT
                );
                CREATE TABLE payments (
                    id TEXT PRIMARY KEY,
                    account_id TEXT,
                    plan_id TEXT,
                    amount TEXT,
                    provider TEXT,
                    status TEXT,
                    proof TEXT,
                    created_at TEXT
                );
                CREATE TABLE content (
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
                    imdb_rating TEXT NOT NULL DEFAULT '',
                    kinochilar_rating TEXT NOT NULL DEFAULT ''
                );
                CREATE TABLE episodes (
                    id TEXT PRIMARY KEY,
                    content_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    season INTEGER DEFAULT 1,
                    episode_number INTEGER DEFAULT 1,
                    video_url TEXT,
                    backup_video_url TEXT NOT NULL DEFAULT '',
                    sort_order INTEGER DEFAULT 0
                );
                CREATE TABLE views (
                    id TEXT PRIMARY KEY,
                    account_id TEXT,
                    content_id TEXT,
                    channel_name TEXT,
                    viewed_at TEXT
                );
                CREATE TABLE video_reactions (
                    id TEXT PRIMARY KEY,
                    account_key TEXT NOT NULL,
                    video_id TEXT NOT NULL,
                    reaction TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    UNIQUE(account_key, video_id)
                );
                CREATE TABLE content_ratings (
                    id TEXT PRIMARY KEY,
                    account_key TEXT NOT NULL,
                    content_id TEXT NOT NULL,
                    rating INTEGER NOT NULL,
                    created_at TEXT NOT NULL,
                    UNIQUE(account_key, content_id)
                );
                CREATE TABLE shorts (
                    id TEXT PRIMARY KEY,
                    content_id TEXT NOT NULL,
                    start_seconds INTEGER NOT NULL,
                    end_seconds INTEGER NOT NULL,
                    active INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL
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
                CREATE TABLE comment_reactions (
                    id TEXT PRIMARY KEY,
                    account_key TEXT NOT NULL,
                    comment_id TEXT NOT NULL,
                    reaction TEXT NOT NULL CHECK (reaction IN ('good','bad')),
                    created_at TEXT NOT NULL,
                    UNIQUE(account_key, comment_id)
                );
                CREATE TABLE watch_history (
                    id TEXT PRIMARY KEY,
                    account_id TEXT NOT NULL,
                    content_id TEXT,
                    channel_name TEXT,
                    viewed_at TEXT NOT NULL
                );
                CREATE TABLE favorites (
                    id TEXT PRIMARY KEY,
                    account_id TEXT NOT NULL,
                    content_id TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE plans (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    days INTEGER NOT NULL,
                    price TEXT NOT NULL,
                    active INTEGER DEFAULT 1
                );
                CREATE TABLE account_identities (
                    provider TEXT NOT NULL,
                    subject TEXT NOT NULL,
                    account_id TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    PRIMARY KEY (provider, subject)
                );
                CREATE TABLE bank_payment_events (
                    provider_transaction_id TEXT PRIMARY KEY,
                    account_id TEXT NOT NULL,
                    amount TEXT NOT NULL,
                    payment_id TEXT,
                    received_at TEXT NOT NULL
                );
                CREATE TABLE balance_transactions (
                    id TEXT PRIMARY KEY,
                    account_id TEXT NOT NULL,
                    amount TEXT NOT NULL,
                    direction TEXT NOT NULL,
                    description TEXT,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE telegram_bot_updates (
                    update_id TEXT PRIMARY KEY,
                    received_at TEXT NOT NULL
                );
                CREATE TABLE telegram_link_codes (
                    code TEXT PRIMARY KEY,
                    account_id TEXT NOT NULL,
                    expires_at TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE contact_requests (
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
                CREATE TABLE video_sync_jobs (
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
                CREATE TABLE app_settings (
                    setting_key TEXT PRIMARY KEY,
                    setting_value TEXT NOT NULL
                );
            """)
        zenvio.ensure_account_columns()
        zenvio.app.config["TESTING"] = True
        self.client = zenvio.app.test_client()

    def test_homepage_does_not_generate_or_render_catalog_codes(self):
        with zenvio.get_db() as db:
            db.executemany(
                "INSERT INTO content (id,type,title,active) VALUES (?,?,?,1)",
                [
                    ("code-check-movie", "movie", "Kodsiz kino"),
                    ("code-check-serial", "serial", "Kodsiz serial"),
                    ("code-check-anime", "anime", "Kodsiz anime"),
                ],
            )
        response = self.client.get("/")

        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response.headers["Cache-Control"])
        self.assertEqual(response.headers["Cloudflare-CDN-Cache-Control"], "no-store")
        html = response.get_data(as_text=True)
        self.assertNotIn("KOD ", html)
        self.assertNotIn("catalog-code", html)
        self.assertNotIn("data-catalog-code", html)

    def test_watch_player_uses_custom_controls_without_overflow_menu(self):
        response = self.client.get("/")

        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn(
            'controlslist="nodownload noplaybackrate noremoteplayback" disablepictureinpicture',
            html,
        )
        self.assertIn(
            'id="detailInlineVideo" controlslist="nodownload noplaybackrate noremoteplayback" disablepictureinpicture',
            html,
        )
        self.assertNotIn('id="videoPlayer" controls ', html)
        self.assertNotIn('id="detailInlineVideo" controls ', html)
        self.assertIn('id="videoSeek" type="range"', html)
        self.assertIn('id="detailInlineSeek" type="range"', html)
        self.assertIn('id="detailInlineCenterPlay"', html)
        self.assertIn('id="detailInlineFullscreen"', html)
        self.assertLess(html.index('id="detailInlineStage"'), html.index('id="detailInlineControls"'))
        self.assertIn('id="videoVolume" type="range" min="0" max="1"', html)
        self.assertIn('id="detailInlineVolume" type="range" min="0" max="1"', html)
        self.assertNotIn('id="videoQualityToggle"', html)
        self.assertNotIn('id="detailInlineQualityToggle"', html)

    def test_homepage_loads_stylesheet_before_first_paint(self):
        response = self.client.get("/")

        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertRegex(
            html,
            r'<link rel="stylesheet" href="/static/css/app\.css\?v=[^"]+" fetchpriority="high">',
        )
        self.assertNotIn('rel="preload" as="style"', html)
        self.assertIn(
            '<section class="content-section home-shelf public-view active" data-view="home">',
            html,
        )
        self.assertNotIn('rel="preconnect" href="/static/"', html)

    def test_account_settings_displays_kinoon_copyright_and_contact_action(self):
        response = self.client.get("/")

        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn('id="accountCopyrightSection"', html)
        self.assertIn('id="accountCopyrightYear"', html)
        self.assertIn("Barcha huquqlar himoyalangan.", html)
        self.assertIn(
            'data-footer-panel="dmca">Mualliflik huquqi bo‘yicha murojaat',
            html,
        )

    def test_admin_page_is_not_cached(self):
        with self.client.session_transaction() as browser_session:
            browser_session["admin_authenticated"] = True

        response = self.client.get("/admin")

        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response.headers["Cache-Control"])
        self.assertEqual(response.headers["Cloudflare-CDN-Cache-Control"], "no-store")
        page = response.get_data(as_text=True)
        self.assertRegex(page, r'<script defer src="/static/js/error-reporting\.js\?v=1"></script>')
        self.assertRegex(page, r'<script defer src="/static/js/admin\.js\?v=[^"]+"></script>')
        self.assertIn('href="/static/css/admin.css?v=admin-responsive-20270102-v11"', page)
        self.assertIn('img/admin-icons/movie-tr-turk.webp', page)
        self.assertIn('img/admin-empty-cinema.webp', page)
        self.assertIn('src="/static/js/admin.js?v=admin-episode-file-20261231-v1"', page)

    def test_admin_login_uses_small_stylesheet_and_no_prefilled_credentials(self):
        response = self.client.get("/admin")

        self.assertEqual(response.status_code, 200)
        page = response.get_data(as_text=True)
        self.assertIn(
            'href="/static/css/admin-login.css?v=admin-login-20261225-v2"',
            page,
        )
        self.assertNotIn("/static/css/admin.css", page)
        self.assertNotIn('value="admin"', page)
        self.assertNotIn('value="123456"', page)
        self.assertIn('name="username" autocomplete="username" required', page)
        self.assertIn('name="password" autocomplete="current-password" required', page)
        css = self.client.get("/static/css/admin-login.css?v=admin-login-20261225-v2")
        self.assertEqual(css.status_code, 200)
        self.assertLess(len(css.data), 4096)
        self.assertIn("max-age=31536000", css.headers["Cache-Control"])
        css.close()

    def test_admin_trailing_slash_redirects_to_private_canonical_route(self):
        response = self.client.get("/admin/", follow_redirects=False)

        self.assertEqual(response.status_code, 308)
        self.assertEqual(urlparse(response.headers["Location"]).path, "/admin")
        page = self.client.get(response.headers["Location"], follow_redirects=True)
        self.assertEqual(page.status_code, 200)
        self.assertIn(
            'name="robots" content="noindex, nofollow, noarchive"',
            page.get_data(as_text=True),
        )

    def test_admin_panel_uses_telegram_env_config_without_exposing_token(self):
        with self.client.session_transaction() as browser_session:
            browser_session["admin_authenticated"] = True
        zenvio._cached_admin.cache_clear()
        with patch.object(zenvio, "get_settings", return_value={}), \
                patch.object(zenvio, "TELEGRAM_BOT_USERNAME", "kino_test_bot"), \
                patch.object(zenvio, "TELEGRAM_WEBHOOK_BASE_URL", "https://kinoonuz.uz"), \
                patch.dict(os.environ, {"TELEGRAM_BOT_TOKEN": "test-token-must-not-render"}):
            response = self.client.get("/admin")
        zenvio._cached_admin.cache_clear()

        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn("kino_test_bot", html)
        self.assertIn("https://t.me/kino_test_bot", html)
        self.assertIn("https://kinoonuz.uz", html)
        self.assertIn(".env dagi token ishlatiladi", html)
        self.assertNotIn("test-token-must-not-render", html)

    def test_admin_panel_defaults_to_user_telegram_bot(self):
        with self.client.session_transaction() as browser_session:
            browser_session["admin_authenticated"] = True
        zenvio._cached_admin.cache_clear()
        with patch.object(zenvio, "get_settings", return_value={}), \
                patch.object(zenvio, "TELEGRAM_BOT_USERNAME", ""), \
                patch.dict(os.environ, {"TELEGRAM_BOT_TOKEN": ""}):
            response = self.client.get("/admin")
        zenvio._cached_admin.cache_clear()

        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn("kinoonuz_bot", html)
        self.assertIn(
            "https://t.me/kinoonuz_bot?start=_tgr_sZzcC200MWFi",
            html,
        )

    def test_health_endpoint_checks_database(self):
        response = self.client.get("/health")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), {"status": "ok"})
        self.assertEqual(response.headers["Cache-Control"], "no-store")

    def test_health_endpoint_reports_database_failure(self):
        with patch.object(zenvio, "get_db", side_effect=RuntimeError("database unavailable")):
            response = self.client.get("/health")

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.get_json(), {"status": "unhealthy"})

    def test_homepage_catalog_data_includes_anime_episode_preview(self):
        with zenvio.get_db() as db:
            db.execute(
                "INSERT INTO content (id,type,title,active) VALUES (?,?,?,1)",
                ("anime-with-episodes", "anime", "Qismlari bor anime"),
            )
            db.executemany(
                """INSERT INTO episodes
                   (id,content_id,title,season,episode_number,video_url)
                   VALUES (?,?,?,?,?,?)""",
                [
                    ("anime-preview-1", "anime-with-episodes", "Birinchi qism", 1, 1, "https://cdn.example/1.mp4"),
                    ("anime-preview-2", "anime-with-episodes", "Ikkinchi qism", 1, 2, ""),
                ],
            )
        zenvio._cached_home.cache_clear()
        self.addCleanup(zenvio._cached_home.cache_clear)

        response = self.client.get("/")
        html = response.get_data(as_text=True)
        search_data = re.search(
            r'<script id="searchData" type="application/json">(.*?)</script>',
            html,
            re.DOTALL,
        )
        self.assertIsNotNone(search_data)
        anime_items = json.loads(search_data.group(1))
        anime = next(item for item in anime_items if item["id"] == "anime-with-episodes")

        self.assertEqual(anime["episode_count"], 2)
        self.assertEqual(
            [episode["title"] for episode in anime["episodes_preview"]],
            ["Birinchi qism", "Ikkinchi qism"],
        )
        self.assertEqual(
            [episode["has_video"] for episode in anime["episodes_preview"]],
            [True, False],
        )

    def test_homepage_embeds_catalog_json_only_once(self):
        response = self.client.get("/")
        html = response.get_data(as_text=True)

        self.assertEqual(html.count('<script id="searchData"'), 1)
        for catalog_id in (
            "rankingData",
            "newestData",
            "recommendationData",
            "exploreData",
            "mostLikedData",
        ):
            self.assertNotIn(f'<script id="{catalog_id}"', html)
        self.assertNotIn("cdn.jsdelivr.net/npm/hls.js", html)

    def test_homepage_includes_adsense_verification_and_loader(self):
        response = self.client.get("/")
        html = response.get_data(as_text=True)

        self.assertIn(
            '<meta name="google-adsense-account" content="ca-pub-7202855457849185">',
            html,
        )
        self.assertIn(
            "pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client=ca-pub-7202855457849185",
            html,
        )

    def test_homepage_uses_backup_video_url_when_primary_url_is_missing(self):
        backup_url = "https://media.example.com/content/videos/backup.mp4"
        with zenvio.get_db() as db:
            db.execute(
                """INSERT INTO content
                   (id,type,title,video_url,backup_video_url,active)
                   VALUES (?,?,?,?,?,1)""",
                ("backup-video", "movie", "Zaxira manbali kino", "", backup_url),
            )
        zenvio._cached_home.cache_clear()
        self.addCleanup(zenvio._cached_home.cache_clear)

        response = self.client.get("/")
        html = response.get_data(as_text=True)
        search_data = re.search(
            r'<script id="searchData" type="application/json">(.*?)</script>',
            html,
            re.DOTALL,
        )
        self.assertIsNotNone(search_data)
        item = next(
            item for item in json.loads(search_data.group(1))
            if item["id"] == "backup-video"
        )

        self.assertEqual(item["video_url"], backup_url)

    def test_r2_direct_upload_accepts_supported_transcoding_formats(self):
        with self.client.session_transaction() as browser_session:
            browser_session["admin_authenticated"] = True

        r2 = Mock()
        r2.generate_presigned_url.return_value = "https://r2.example/upload-token"
        with (
            patch.object(zenvio, "R2_CONFIGURED", True),
            patch.object(zenvio, "R2_BUCKET_NAME", "test-bucket"),
            patch.object(zenvio, "R2_PUBLIC_URL", "https://media.example.com"),
            patch.object(zenvio, "r2_client", return_value=r2),
        ):
            for extension in (".mp4", ".webm", ".mov", ".mkv", ".ts"):
                with self.subTest(extension=extension):
                    response = self.client.post(
                        "/admin/create-r2-video-upload",
                        json={"filename": f"movie{extension}", "size": 1024},
                    )
                    self.assertEqual(response.status_code, 200)

            rejected = self.client.post(
                "/admin/create-r2-video-upload",
                json={"filename": "movie.exe", "size": 1024},
            )

        self.assertEqual(rejected.status_code, 400)

    def test_watch_route_redirects_to_client_side_player(self):
        response = self.client.get("/watch/test-movie")

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["Location"], "/#watch/test-movie")

    def test_database_initialization_preserves_active_catalog_content(self):
        with zenvio.get_db() as db:
            db.execute(
                "INSERT INTO content (id,type,title,active) VALUES (?,?,?,1)",
                ("persistent-anime", "anime", "Saqlanadigan anime"),
            )

        zenvio.init_db()

        with zenvio.get_db() as db:
            saved = db.execute(
                "SELECT title,active FROM content WHERE id=?",
                ("persistent-anime",),
            ).fetchone()
        self.assertIsNotNone(saved)
        self.assertEqual(saved["title"], "Saqlanadigan anime")
        self.assertEqual(saved["active"], 1)

    def test_admin_login_creates_a_permanent_session(self):
        with (
            patch.object(zenvio, "ADMIN_USERNAME", "site-admin"),
            patch.object(zenvio, "ADMIN_PASSWORD", "strong-password"),
        ):
            response = self.client.post(
                "/admin/login",
                data={"username": "site-admin", "password": "strong-password"},
            )

        self.assertEqual(response.status_code, 302)
        with self.client.session_transaction() as browser_session:
            self.assertTrue(browser_session.permanent)
            self.assertTrue(browser_session["admin_authenticated"])

    def test_admin_password_change_requires_current_password_and_updates_login(self):
        new_password = "Kinoon yangi parol o‘zbekcha"
        unauthorized = self.client.post(
            "/admin/change-password",
            json={
                "current_password": "initial-admin-password",
                "new_password": new_password,
                "confirm_password": new_password,
            },
        )
        self.assertEqual(unauthorized.status_code, 403)

        with self.client.session_transaction() as browser_session:
            browser_session["admin_authenticated"] = True

        with (
            patch.object(zenvio, "ADMIN_USERNAME", "site-admin"),
            patch.object(zenvio, "ADMIN_PASSWORD", "initial-admin-password"),
        ):
            wrong_current = self.client.post(
                "/admin/change-password",
                json={
                    "current_password": "incorrect-password",
                    "new_password": new_password,
                    "confirm_password": new_password,
                },
            )
            weak_password = self.client.post(
                "/admin/change-password",
                json={
                    "current_password": "initial-admin-password",
                    "new_password": "too-short",
                    "confirm_password": "too-short",
                },
            )
            mismatched_passwords = self.client.post(
                "/admin/change-password",
                json={
                    "current_password": "initial-admin-password",
                    "new_password": new_password,
                    "confirm_password": "different new password",
                },
            )
            changed = self.client.post(
                "/admin/change-password",
                json={
                    "current_password": "initial-admin-password",
                    "new_password": new_password,
                    "confirm_password": new_password,
                },
            )
            logged_out = self.client.post("/admin/logout")
            old_login = self.client.post(
                "/admin/login",
                data={"username": "site-admin", "password": "initial-admin-password"},
            )
            new_login = self.client.post(
                "/admin/login",
                data={"username": "site-admin", "password": new_password},
            )

        self.assertEqual(wrong_current.status_code, 400)
        self.assertEqual(weak_password.status_code, 400)
        self.assertEqual(mismatched_passwords.status_code, 400)
        self.assertEqual(changed.status_code, 200)
        self.assertEqual(logged_out.status_code, 302)
        self.assertEqual(old_login.status_code, 200)
        self.assertEqual(new_login.status_code, 302)
        with self.client.session_transaction() as browser_session:
            self.assertTrue(browser_session["admin_authenticated"])
        with zenvio.get_db() as db:
            saved_auth = json.loads(db.execute(
                "SELECT setting_value FROM app_settings WHERE setting_key=?",
                ("admin_auth",),
            ).fetchone()["setting_value"])
        self.assertTrue(
            zenvio.verify_password(
                new_password,
                saved_auth["password_hash"],
            )
        )
        self.assertNotIn(new_password, saved_auth["password_hash"])

    def test_admin_session_refresh_requires_authentication_and_renews_cookie(self):
        unauthorized = self.client.get("/admin/session")
        self.assertEqual(unauthorized.status_code, 401)

        with self.client.session_transaction() as browser_session:
            browser_session["admin_authenticated"] = True

        response = self.client.get("/admin/session")

        self.assertEqual(response.status_code, 200)
        self.assertIn("Expires=", response.headers["Set-Cookie"])
        with self.client.session_transaction() as browser_session:
            self.assertTrue(browser_session.permanent)

    def tearDown(self):
        zenvio.DB_FILE = self.original_db_file
        self.temp_dir.cleanup()

    def test_postgresql_adapter_translates_sqlite_queries_and_rows(self):
        query, parameters = zenvio.prepare_postgresql_query(
            "PRAGMA table_info(content)"
        )
        self.assertIn("information_schema.columns", query)
        self.assertEqual(parameters, ("content",))

        query, parameters = zenvio.prepare_postgresql_query(
            "INSERT OR IGNORE INTO telegram_bot_updates (update_id,received_at) VALUES (?,?)"
        )
        self.assertIn("ON CONFLICT DO NOTHING", query)
        self.assertIn("VALUES (%s,%s)", query)
        self.assertIsNone(parameters)

        row = zenvio.PostgreSQLRow(("id", "title"), (7, "Anime"))
        self.assertEqual(row[0], 7)
        self.assertEqual(row["title"], "Anime")
        self.assertEqual(dict(row), {"id": 7, "title": "Anime"})

    def test_admin_settings_are_migrated_and_saved_in_postgresql(self):
        settings_file = Path(self.temp_dir.name) / "admin_settings.json"
        settings_file.write_text(
            json.dumps({"contact_email": "owner@example.com"}),
            encoding="utf-8",
        )
        db = Mock()
        db.execute.return_value.fetchone.return_value = None
        db_context = MagicMock()
        db_context.__enter__.return_value = db
        db_context.__exit__.return_value = False

        with patch.object(zenvio, "DATABASE_URL", "postgresql://configured"):
            with patch.object(zenvio, "SETTINGS_FILE", settings_file):
                with patch.object(zenvio, "get_db", return_value=db_context):
                    settings = zenvio.get_settings()
                    zenvio.save_settings({"contact_email": "new@example.com"})

        self.assertEqual(settings, {"contact_email": "owner@example.com"})
        self.assertIn("app_settings", db.execute.call_args_list[0].args[0])
        self.assertEqual(db.execute.call_args_list[0].args[1], ("admin",))
        self.assertIn("app_settings", db.execute.call_args_list[1].args[0])
        self.assertIn("app_settings", db.execute.call_args_list[2].args[0])
        self.assertEqual(
            json.loads(db.execute.call_args_list[2].args[1][1]),
            {"contact_email": "new@example.com"},
        )

    def test_admin_settings_save_only_numeric_telegram_admin_ids(self):
        with self.client.session_transaction() as browser_session:
            browser_session["admin_authenticated"] = True
        settings = {}
        saved = {}
        with patch.object(zenvio, "get_settings", return_value=settings), \
                patch.object(zenvio, "save_settings", side_effect=lambda value: saved.update(value)):
            response = self.client.post(
                "/admin/settings",
                json={"telegram_admin_ids": "123456789, 987654321"},
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(saved["telegram_admin_ids"], ["123456789", "987654321"])

        with patch.object(zenvio, "get_settings", return_value={}), \
                patch.object(zenvio, "save_settings") as save_settings:
            invalid = self.client.post(
                "/admin/settings",
                json={"telegram_admin_ids": "admin-id"},
            )
        self.assertEqual(invalid.status_code, 400)
        save_settings.assert_not_called()

    def test_admin_video_upload_stores_cloud_url_and_metadata(self):
        with zenvio.get_db() as db:
            db.execute("""
                CREATE TABLE r2_media_objects (
                    path TEXT PRIMARY KEY,
                    storage_key TEXT NOT NULL UNIQUE,
                    public_url TEXT NOT NULL UNIQUE,
                    content_type TEXT NOT NULL,
                    byte_size INTEGER NOT NULL
                )
            """)

        client = Mock()
        uploaded = Mock(filename="test.mp4", stream=io.BytesIO(b"video"))
        with patch.object(zenvio, "DATABASE_URL", ""):
            with patch.object(zenvio, "R2_CONFIGURED", True):
                with patch.object(zenvio, "R2_BUCKET_NAME", "test-bucket"):
                    with patch.object(zenvio, "R2_PUBLIC_URL", "https://media.example.com"):
                        with patch.object(zenvio, "r2_client", return_value=client):
                            public_url = zenvio.save_admin_media_upload(uploaded, "video")
                        with zenvio.get_db() as db:
                            stored = db.execute(
                                "SELECT storage_key,public_url,byte_size FROM r2_media_objects"
                            ).fetchone()

        self.assertTrue(public_url.startswith("https://media.example.com/content/videos/"))
        self.assertEqual(stored["public_url"], public_url)
        self.assertEqual(stored["byte_size"], 5)
        self.assertTrue(stored["storage_key"].startswith("content/videos/"))
        with patch.object(zenvio, "R2_PUBLIC_URL", "https://media.example.com"):
            self.assertTrue(zenvio.is_uploaded_video_url(public_url))
            self.assertFalse(zenvio.is_uploaded_video_url("https://other.example/video.mp4"))
        client.upload_fileobj.assert_called_once()
        self.assertEqual(
            client.upload_fileobj.call_args.kwargs["ExtraArgs"]["CacheControl"],
            "public, max-age=31536000, immutable",
        )

    def test_admin_lists_all_video_types_and_deletes_content_with_episodes(self):
        with zenvio.get_db() as db:
            db.execute(
                "INSERT INTO content (id,type,title,summary,active) VALUES (?,?,?,?,?)",
                ("movie-one", "movie", "Sinov kino", "", 1),
            )
            db.execute(
                "INSERT INTO content (id,type,title,summary,active) VALUES (?,?,?,?,?)",
                ("serial-one", "serial", "Sinov serial", "", 1),
            )
            db.execute(
                """INSERT INTO episodes
                   (id,content_id,title,season,episode_number,video_url,sort_order)
                   VALUES (?,?,?,?,?,?,?)""",
                ("episode-one", "serial-one", "Birinchi qism", 1, 1, "/media/episode.mp4", 1),
            )
        with self.client.session_transaction() as browser_session:
            browser_session["admin_authenticated"] = True

        page = self.client.get("/admin")
        page_text = page.get_data(as_text=True)
        self.assertEqual(page.status_code, 200)
        self.assertIn('name="robots" content="noindex, nofollow, noarchive"', page_text)
        self.assertIn("Barcha videolar", page_text)
        self.assertIn("Sinov kino", page_text)
        self.assertIn("Sinov serial — Birinchi qism", page_text)

        response = self.client.post("/admin/content/delete", json={"id": "serial-one"})
        self.assertEqual(response.status_code, 200)
        with zenvio.get_db() as db:
            self.assertIsNone(db.execute(
                "SELECT id FROM content WHERE id='serial-one'"
            ).fetchone())
            self.assertIsNone(db.execute(
                "SELECT id FROM episodes WHERE id='episode-one'"
            ).fetchone())

    def test_search_console_sitemap_and_robots_are_available(self):
        robots = self.client.get("/robots.txt")
        sitemap = self.client.get("/sitemap.xml")

        self.assertEqual(robots.status_code, 200)
        robots_text = robots.get_data(as_text=True)
        self.assertIn("Disallow: /admin", robots_text)
        self.assertIn("Disallow: /upload", robots_text)
        self.assertIn("Sitemap: https://kinoonuz.uz/sitemap.xml", robots_text)
        self.assertNotIn("Agentmap:", robots_text)
        self.assertIn("max-age=3600", robots.headers["Cache-Control"])
        self.assertEqual(sitemap.status_code, 200)
        self.assertIn("<loc>https://kinoonuz.uz/</loc>", sitemap.get_data(as_text=True))

    def test_agentic_discovery_resources_are_available(self):
        llms = self.client.get("/llms.txt")

        self.assertEqual(llms.status_code, 200)
        llms_text = llms.get_data(as_text=True)
        self.assertIn("# KINOON", llms_text)
        self.assertIn("[KINOON bosh sahifasi](https://kinoonuz.uz/)", llms_text)
        self.assertIn("max-age=3600", llms.headers["Cache-Control"])

        ard = self.client.get("/.well-known/ard.json")
        catalog = self.client.get("/.well-known/ai-catalog.json")

        self.assertEqual(ard.status_code, 200)
        self.assertEqual(catalog.status_code, 200)
        self.assertEqual(ard.get_json(), catalog.get_json())
        self.assertEqual(ard.mimetype, "application/ai-catalog+json")
        self.assertEqual(ard.get_json()["specVersion"], "1.0")
        self.assertEqual(len(ard.get_json()["entries"]), 1)
        self.assertEqual(ard.get_json()["entries"][0]["type"], "text/plain")

    def test_google_site_verification_file_is_served_at_root(self):
        response = self.client.get("/google2454a9a8a8be55ce.html")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.get_data(as_text=True).strip(),
            "google-site-verification: google2454a9a8a8be55ce.html",
        )
        response.close()

    def test_google_oauth_redirect_contains_configured_client_and_callback(self):
        environment = {
            "GOOGLE_CLIENT_ID": "test-google-client",
            "GOOGLE_CLIENT_SECRET": "test-google-secret",
            "GOOGLE_REDIRECT_URI": "http://127.0.0.1:5000/auth/google/callback",
        }
        with patch.dict(os.environ, environment, clear=False):
            response = self.client.get("/auth/google")

        self.assertEqual(response.status_code, 302)
        location = urlparse(response.headers["Location"])
        query = parse_qs(location.query)
        self.assertEqual(location.scheme, "https")
        self.assertEqual(location.netloc, "accounts.google.com")
        self.assertEqual(query["client_id"], ["test-google-client"])
        self.assertEqual(
            query["redirect_uri"],
            ["http://127.0.0.1:5000/auth/google/callback"],
        )
        self.assertTrue(query["state"][0])

    def test_google_oauth_callback_rejects_invalid_state(self):
        response = self.client.get(
            "/auth/google/callback?code=test-code&state=invalid-state"
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(urlparse(response.headers["Location"]).path, "/")
        with self.client.session_transaction() as session:
            self.assertEqual(session["auth_error"], "oauth_state_invalid")

    def test_google_oauth_callback_saves_google_profile_picture(self):
        picture_url = "https://lh3.googleusercontent.com/a/test-profile"
        environment = {
            "GOOGLE_CLIENT_ID": "test-google-client",
            "GOOGLE_CLIENT_SECRET": "test-google-secret",
            "GOOGLE_REDIRECT_URI": "http://127.0.0.1:5000/auth/google/callback",
        }
        with self.client.session_transaction() as browser_session:
            browser_session["google_oauth_state"] = "valid-state"
            browser_session["google_link_account_id"] = None

        with patch.dict(os.environ, environment, clear=False):
            with patch.object(
                zenvio, "post_form_json", return_value={"access_token": "test-access-token"}
            ), patch.object(
                zenvio,
                "get_json",
                return_value={
                    "sub": "google-user-123",
                    "name": "Google User",
                    "picture": picture_url,
                },
            ):
                response = self.client.get(
                    "/auth/google/callback?code=test-code&state=valid-state"
                )

        self.assertEqual(response.status_code, 302)
        with self.client.session_transaction() as browser_session:
            account_id = browser_session["account_id"]
        with zenvio.get_db() as db:
            account = db.execute(
                "SELECT display_name,avatar FROM accounts WHERE id=?",
                (account_id,),
            ).fetchone()
        self.assertEqual(account["display_name"], "Google User")
        self.assertEqual(account["avatar"], picture_url)
        profile_response = self.client.get("/api/subscription")
        self.assertEqual(profile_response.status_code, 200)
        self.assertEqual(profile_response.get_json()["avatar"], picture_url)

        updated_picture_url = "https://lh3.googleusercontent.com/a/updated-profile"
        with zenvio.app.test_request_context("/"):
            zenvio.complete_provider_login(
                "Google", "google-user-123", "Google User", updated_picture_url
            )
        with zenvio.get_db() as db:
            account = db.execute(
                "SELECT avatar FROM accounts WHERE id=?",
                (account_id,),
            ).fetchone()
            db.execute(
                "UPDATE accounts SET avatar=? WHERE id=?",
                ("/static/uploads/avatars/custom.png", account_id),
            )
        self.assertEqual(account["avatar"], updated_picture_url)

        with zenvio.app.test_request_context("/"):
            zenvio.complete_provider_login(
                "Google", "google-user-123", "Google User", picture_url
            )
        with zenvio.get_db() as db:
            account = db.execute(
                "SELECT avatar FROM accounts WHERE id=?",
                (account_id,),
            ).fetchone()
        self.assertEqual(account["avatar"], "/static/uploads/avatars/custom.png")
        self.assertEqual(
            zenvio.google_profile_picture_url("http://lh3.googleusercontent.com/photo"),
            "",
        )

    def test_profile_avatar_rejects_files_over_five_megabytes(self):
        with self.client.session_transaction() as browser_session:
            browser_session["authenticated"] = True
            browser_session["provider"] = "Google"
        response = self.client.post(
            "/api/profile/avatar",
            data={
                "avatar": (
                    io.BytesIO(b"x" * (5 * 1024 * 1024 + 1)),
                    "profile.png",
                    "image/png",
                )
            },
            content_type="multipart/form-data",
        )

        self.assertEqual(response.status_code, 413)
        self.assertEqual(
            response.get_json()["error"],
            "Rasm hajmi 5 MB dan oshmasin",
        )

    def test_apple_oauth_reports_missing_configuration(self):
        environment = {
            "APPLE_SERVICE_ID": "",
            "APPLE_TEAM_ID": "",
            "APPLE_KEY_ID": "",
            "APPLE_PRIVATE_KEY": "",
            "APPLE_PRIVATE_KEY_PATH": "",
        }
        with patch.dict(os.environ, environment, clear=False):
            response = self.client.get("/auth/apple")

        self.assertEqual(response.status_code, 302)
        self.assertEqual(urlparse(response.headers["Location"]).path, "/")
        with self.client.session_transaction() as session:
            self.assertEqual(session["auth_error"], "apple_not_configured")

    def test_homepage_includes_configured_search_console_verification(self):
        settings = {
            "featured_content_ids": [],
            "telegram_link": "",
            "bot_username": "",
            "bot_token": "",
            "carousel_interval_seconds": 20,
        }
        with patch.object(zenvio, "get_settings", return_value=settings), patch.dict(
            os.environ, {"GOOGLE_SITE_VERIFICATION": "test-verification-token"}
        ):
            response = self.client.get("/")

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            '<meta name="google-site-verification" content="test-verification-token">',
            response.get_data(as_text=True),
        )

    def test_homepage_renders_brand_icons_for_social_links(self):
        settings = {
            "featured_content_ids": [],
            "telegram_link": "",
            "bot_username": "",
            "bot_token": "",
            "carousel_interval_seconds": 20,
            "social_links": [
                {"name": "Telegram", "url": "https://t.me/kinoon"},
                {"name": "Instagram", "url": "https://instagram.com/kinoon"},
                {"name": "YouTube", "url": "https://youtube.com/@kinoon"},
            ],
        }
        with patch.object(zenvio, "get_settings", return_value=settings):
            response = self.client.get("/")

        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        for network in ("telegram", "instagram", "youtube"):
            self.assertIn(f"home-social-icon is-{network}", html)
            self.assertIn(f"footer-social-icon is-{network}", html)
        self.assertEqual(html.count('class="social-brand-svg"'), 6)

    def test_video_upload_page_requires_admin_session(self):
        response = self.client.get("/upload")

        self.assertEqual(response.status_code, 302)
        self.assertEqual(urlparse(response.headers["Location"]).path, "/admin")

    def test_bunny_video_upload_page_requires_admin_session(self):
        response = self.client.get("/admin/bunny-video-upload")

        self.assertEqual(response.status_code, 302)
        self.assertEqual(urlparse(response.headers["Location"]).path, "/admin")

    def test_bunny_video_upload_page_and_admin_link_render(self):
        with self.client.session_transaction() as browser_session:
            browser_session["admin_authenticated"] = True

        page = self.client.get("/admin/bunny-video-upload")
        admin = self.client.get("/admin")
        home = self.client.get("/")

        self.assertEqual(page.status_code, 200)
        page_html = page.get_data(as_text=True)
        self.assertIn("Video yuklash", page_html)
        self.assertIn('class="bunny-upload-page"', page_html)
        self.assertIn("video-dropzone", page_html)
        self.assertIn('id="uploadContentType"', page_html)
        self.assertIn('id="videoTitle"', page_html)
        self.assertIn('fetch("/admin/content"', page_html)
        self.assertNotIn('videoLink.target = "_blank"', page_html)
        self.assertEqual(admin.status_code, 200)
        admin_html = admin.get_data(as_text=True)
        self.assertIn("/admin/bunny-video-upload", admin_html)
        self.assertEqual(home.status_code, 200)
        home_html = home.get_data(as_text=True)
        self.assertNotIn('class="header-upload-btn"', home_html)
        self.assertNotIn('class="player-upload-btn"', home_html)

    def test_episode_content_options_returns_fresh_admin_catalog(self):
        response = self.client.get("/admin/episode-content-options")
        self.assertEqual(response.status_code, 403)

        with self.client.session_transaction() as browser_session:
            browser_session["admin_authenticated"] = True
        with zenvio.get_db() as db:
            db.executemany(
                "INSERT INTO content (id,type,title) VALUES (?,?,?)",
                [
                    ("fresh-anime", "anime", "Yangi anime"),
                    ("fresh-serial", "serial", "Yangi serial"),
                    ("fresh-movie", "movie", "Yangi kino"),
                ],
            )

        response = self.client.get("/admin/episode-content-options")

        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response.headers["Cache-Control"])
        self.assertEqual(
            {
                (item["id"], item["type"], item["title"])
                for item in response.get_json()["content"]
            },
            {
                ("fresh-anime", "anime", "Yangi anime"),
                ("fresh-serial", "serial", "Yangi serial"),
                ("fresh-movie", "movie", "Yangi kino"),
            },
        )

    def test_bunny_video_upload_creation_requires_admin_session(self):
        response = self.client.post(
            "/admin/create-video-upload",
            json={"title": "Sinov video"},
        )

        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.get_json()["error"], "Admin sifatida tizimga kiring")

    def test_bunny_video_upload_creation_reports_missing_server_config(self):
        with self.client.session_transaction() as browser_session:
            browser_session["admin_authenticated"] = True
        with (
            patch.object(zenvio, "BUNNY_LIBRARY_ID", ""),
            patch.object(zenvio, "BUNNY_API_KEY", ""),
        ):
            response = self.client.post(
                "/admin/create-video-upload",
                json={"title": "Sinov video"},
            )

        self.assertEqual(response.status_code, 503)
        self.assertIn("BUNNY_LIBRARY_ID", response.get_json()["error"])
        self.assertIn("BUNNY_API_KEY", response.get_json()["error"])

    def test_r2_video_upload_creation_requires_admin_session(self):
        response = self.client.post(
            "/admin/create-r2-video-upload",
            json={"filename": "video.mp4", "size": 10},
        )

        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.get_json()["error"], "Admin sifatida tizimga kiring")

    def test_r2_mp4_remains_playable_while_sync_is_queued(self):
        video_url = "https://media.example.com/content/videos/episode.mp4"
        with zenvio.get_db() as db:
            db.execute(
                "INSERT INTO content (id,type,title) VALUES (?,?,?)",
                ("anime-direct-mp4", "anime", "MP4 anime"),
            )
            db.execute(
                """INSERT INTO episodes
                   (id,content_id,title,season,episode_number,video_url)
                   VALUES (?,?,?,?,?,?)""",
                ("episode-direct-mp4", "anime-direct-mp4", "1-qism", 1, 1, video_url),
            )
            db.execute(
                """INSERT INTO video_sync_jobs
                   (id,owner_type,owner_id,content_id,title,r2_public_url,storage_key,
                    content_type,byte_size,status,created_at,updated_at,next_attempt_at)
                   VALUES (?,?,?,?,?,?,?,?,?,'queued',?,?,?)""",
                (
                    "job-direct-mp4", "episode", "episode-direct-mp4",
                    "anime-direct-mp4", "1-qism", video_url,
                    "content/videos/episode.mp4", "video/mp4", 10,
                    "2026-01-01", "2026-01-01", "2026-01-01",
                ),
            )
        with patch.object(zenvio, "R2_PUBLIC_URL", "https://media.example.com"):
            self.assertFalse(zenvio.r2_video_sync_is_pending(video_url, "queued"))
            self.assertIsNone(
                zenvio.enqueue_bunny_video_sync(
                    Mock(), "episode", "episode-id", "anime-id", "1-qism", video_url
                )
            )
            response = self.client.get(
                "/api/episodes?content_id=anime-direct-mp4"
            )
        self.assertEqual(response.status_code, 200)
        episode = response.get_json()["episodes"][0]
        self.assertEqual(episode["content_id"], "anime-direct-mp4")
        self.assertEqual(episode["video_url"], video_url)

    def test_catalog_version_is_available_and_increments_after_update(self):
        initial = self.client.get("/api/catalog-version")
        self.assertEqual(initial.status_code, 200)
        initial_revision = initial.get_json()["revision"]

        zenvio.bump_catalog_revision()

        updated = self.client.get("/api/catalog-version")
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.get_json()["revision"], initial_revision + 1)

    def test_episode_api_returns_all_four_episodes(self):
        with zenvio.get_db() as db:
            db.execute("""
                INSERT INTO content (id,type,title,active,sort_order,created_at)
                VALUES (?,?,?,?,?,?)
                ON CONFLICT(id) DO UPDATE SET active=excluded.active,title=excluded.title
            """, ("anime-all-episodes", "anime", "Test Anime", 1, 0, "2026-01-01"))
            for episode_number in range(1, 5):
                db.execute("""
                    INSERT INTO episodes
                        (id,content_id,title,season,episode_number,video_url,backup_video_url,sort_order)
                    VALUES (?,?,?,?,?,?,?,?)
                    ON CONFLICT(id) DO UPDATE SET video_url=excluded.video_url
                """, (
                    f"anime-all-e{episode_number}",
                    "anime-all-episodes",
                    f"{episode_number}-qism",
                    1,
                    episode_number,
                    f"https://media.example.com/anime/{episode_number}.mp4",
                    "",
                    episode_number,
                ))

        response = self.client.get("/api/episodes?content_id=anime-all-episodes")
        self.assertEqual(response.status_code, 200)
        episodes = response.get_json()["episodes"]
        self.assertEqual(len(episodes), 4)
        self.assertEqual(
            [episode["episode_number"] for episode in episodes],
            [1, 2, 3, 4],
        )

    def test_bunny_video_upload_creation_returns_tus_signature(self):
        with self.client.session_transaction() as browser_session:
            browser_session["admin_authenticated"] = True
        bunny_video = io.BytesIO(b'{"guid":"bunny-video-id"}')
        with (
            patch.object(zenvio, "BUNNY_LIBRARY_ID", "library-id"),
            patch.object(zenvio, "BUNNY_API_KEY", "secret-api-key"),
            patch.object(zenvio, "time") as mocked_time,
            patch.object(zenvio, "urlopen", return_value=bunny_video) as mocked_urlopen,
        ):
            mocked_time.time.return_value = 1_700_000_000
            response = self.client.post(
                "/admin/create-video-upload",
                json={"title": "  Sinov video  "},
            )

        self.assertEqual(response.status_code, 200)
        result = response.get_json()
        expiration = 1_700_000_000 + 86400
        expected_signature = zenvio.hashlib.sha256(
            f"library-idsecret-api-key{expiration}bunny-video-id".encode("utf-8")
        ).hexdigest()
        self.assertEqual(result["videoId"], "bunny-video-id")
        self.assertEqual(result["libraryId"], "library-id")
        self.assertEqual(result["expirationTime"], expiration)
        self.assertEqual(result["signature"], expected_signature)
        self.assertEqual(
            result["embedUrl"],
            "https://player.mediadelivery.net/embed/library-id/bunny-video-id",
        )
        bunny_request = mocked_urlopen.call_args.args[0]
        self.assertEqual(json.loads(bunny_request.data), {"title": "Sinov video"})
        self.assertEqual(bunny_request.get_header("Accesskey"), "secret-api-key")

    def test_bunny_video_status_requires_admin_session(self):
        response = self.client.get("/admin/video-upload-status/bunny-video-id")

        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.get_json()["error"], "Admin sifatida tizimga kiring")

    def test_bunny_video_status_returns_encoding_progress(self):
        with self.client.session_transaction() as browser_session:
            browser_session["admin_authenticated"] = True
        bunny_video = io.BytesIO(b'{"status":3,"encodeProgress":68}')
        with (
            patch.object(zenvio, "BUNNY_LIBRARY_ID", "library-id"),
            patch.object(zenvio, "BUNNY_API_KEY", "secret-api-key"),
            patch.object(zenvio, "urlopen", return_value=bunny_video) as mocked_urlopen,
        ):
            response = self.client.get("/admin/video-upload-status/bunny-video-id")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), {"status": 3, "encodeProgress": 68})
        bunny_request = mocked_urlopen.call_args.args[0]
        self.assertEqual(
            bunny_request.full_url,
            "https://video.bunnycdn.com/library/library-id/videos/bunny-video-id",
        )
        self.assertEqual(bunny_request.get_header("Accesskey"), "secret-api-key")

    def test_bunny_video_status_rejects_invalid_id(self):
        with self.client.session_transaction() as browser_session:
            browser_session["admin_authenticated"] = True
        with patch.object(zenvio, "urlopen") as mocked_urlopen:
            response = self.client.get("/admin/video-upload-status/invalid!id")

        self.assertEqual(response.status_code, 400)
        mocked_urlopen.assert_not_called()

    def test_admin_does_not_save_bunny_video_before_processing_is_ready(self):
        with self.client.session_transaction() as browser_session:
            browser_session["admin_authenticated"] = True
        with (
            patch.object(zenvio, "BUNNY_LIBRARY_ID", "12345"),
            patch.object(zenvio, "bunny_api_request", return_value={"status": 3}),
        ):
            response = self.client.post("/admin/content", json={
                "type": "movie",
                "title": "Hali tayyor bo‘lmagan video",
                "video_url": "https://player.mediadelivery.net/embed/12345/video-guid",
                "bunny_video_id": "video-guid",
            })

        self.assertEqual(response.status_code, 409)
        self.assertIn("hali tayyor emas", response.get_json()["error"])
        with zenvio.get_db() as db:
            saved = db.execute(
                "SELECT 1 FROM content WHERE title=?",
                ("Hali tayyor bo‘lmagan video",),
            ).fetchone()
        self.assertIsNone(saved)

    def test_admin_saves_bunny_video_after_server_verifies_ready(self):
        with self.client.session_transaction() as browser_session:
            browser_session["admin_authenticated"] = True
        with (
            patch.object(zenvio, "BUNNY_LIBRARY_ID", "12345"),
            patch.object(zenvio, "bunny_api_request", return_value={"status": 4}),
            patch.object(zenvio, "bump_catalog_revision"),
        ):
            response = self.client.post("/admin/content", json={
                "type": "movie",
                "title": "Tayyor video",
                "video_url": "https://player.mediadelivery.net/embed/12345/video-guid",
                "bunny_video_id": "video-guid",
            })

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["content"]["video_url"],
                         "https://player.mediadelivery.net/embed/12345/video-guid")
        with zenvio.get_db() as db:
            saved = db.execute(
                "SELECT video_url FROM content WHERE title=?",
                ("Tayyor video",),
            ).fetchone()
        self.assertEqual(
            saved["video_url"],
            "https://player.mediadelivery.net/embed/12345/video-guid",
        )

    def test_bunny_video_upload_rejects_empty_title_without_calling_bunny(self):
        with self.client.session_transaction() as browser_session:
            browser_session["admin_authenticated"] = True
        with patch.object(zenvio, "urlopen") as mocked_urlopen:
            response = self.client.post(
                "/admin/create-video-upload",
                json={"title": "   "},
            )

        self.assertEqual(response.status_code, 400)
        mocked_urlopen.assert_not_called()

    def test_video_upload_saves_allowed_video_in_configured_media_directory(self):
        upload_dir = Path(self.temp_dir.name) / "uploads"
        with patch.object(zenvio, "MEDIA_UPLOAD_DIR", upload_dir), patch.object(zenvio, "R2_CONFIGURED", False):
            with self.client.session_transaction() as browser_session:
                browser_session["admin_authenticated"] = True
            response = self.client.post(
                "/upload",
                data={"video": (io.BytesIO(b"video-data"), "sample.mkv")},
                content_type="multipart/form-data",
            )

        self.assertEqual(response.status_code, 200)
        page = response.get_data(as_text=True)
        self.assertIn("Video saqlandi", page)
        self.assertIn("<video controls preload=\"metadata\">", page)
        self.assertIn("<source src=\"/media/videos/", page)
        self.assertTrue((upload_dir / "videos").is_dir())
        uploaded_files = list((upload_dir / "videos").iterdir())
        self.assertEqual(len(uploaded_files), 1)
        self.assertEqual(uploaded_files[0].suffix, ".mkv")
        self.assertEqual(uploaded_files[0].read_bytes(), b"video-data")

    def test_video_upload_rejects_disallowed_extensions(self):
        with self.client.session_transaction() as browser_session:
            browser_session["admin_authenticated"] = True
        response = self.client.post(
            "/upload",
            data={"video": (io.BytesIO(b"not-a-video"), "sample.exe")},
            content_type="multipart/form-data",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("Fayl formati noto‘g‘ri", response.get_data(as_text=True))

    def test_admin_dashboard_renders_current_upload_and_responsive_ui(self):
        with self.client.session_transaction() as browser_session:
            browser_session["admin_authenticated"] = True
        response = self.client.get("/admin")

        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertNotIn("Yangi video yuklash tizimi", html)
        self.assertNotIn("upload-pipeline", html)
        self.assertNotIn("sozlanmagan yoki public URL", html)
        self.assertIn("Boshqaruv paneli", html)
        self.assertIn("mobile-design-8", html)
        self.assertIn('class="admin-hero"', html)
        self.assertIn("dashboard-stat-grid", html)
        self.assertIn('class="nav-icon"', html)
        self.assertIn('class="admin-nav-svg"', html)
        self.assertIn('class="admin-empty-icon"', html)
        self.assertIn('id="adminPasswordForm"', html)
        self.assertIn('id="mobileNavToggle"', html)
        self.assertIn('class="mobile-bottom-nav"', html)

    def test_local_and_r2_uploaded_videos_are_available_in_premium_selection(self):
        with self.client.session_transaction() as browser_session:
            browser_session["admin_authenticated"] = True
        with zenvio.get_db() as db:
            db.execute(
                "INSERT INTO content (id,type,title,video_url) VALUES (?,?,?,?)",
                ("local-premium-test", "anime", "Lokal anime", "/media/videos/test.mp4"),
            )
            db.execute(
                "INSERT INTO content (id,type,title,video_url) VALUES (?,?,?,?)",
                (
                    "r2-premium-test",
                    "anime",
                    "R2 anime",
                    "https://media.example.com/content/videos/test.mp4",
                ),
            )

        with patch.object(zenvio, "R2_PUBLIC_URL", "https://media.example.com"):
            response = self.client.post(
                "/admin/premium-content",
                json={"content_ids": ["local-premium-test", "r2-premium-test"]},
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["count"], 2)
        with zenvio.get_db() as db:
            premium_values = {
                row["id"]: row["premium"]
                for row in db.execute(
                    "SELECT id,premium FROM content WHERE id IN (?,?)",
                    ("local-premium-test", "r2-premium-test"),
                ).fetchall()
            }
        self.assertEqual(premium_values, {
            "local-premium-test": 1,
            "r2-premium-test": 1,
        })

    def test_login_methods_include_google_and_id_but_not_apple_or_telegram(self):
        settings = {
            "featured_content_ids": [],
            "telegram_link": "",
            "bot_username": "",
            "bot_token": "",
            "carousel_interval_seconds": 20,
        }
        with patch.object(zenvio, "get_settings", return_value=settings):
            response = self.client.get("/")

        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        auth_choices = html.split('<div id="authChoose">', 1)[1].split("</div>", 1)[0]
        self.assertIn('data-auth="google"', auth_choices)
        self.assertIn('id="idLoginChoice"', auth_choices)
        self.assertIn('id="registerFromWelcome"', auth_choices)
        self.assertNotIn("Apple", auth_choices)
        self.assertNotIn("iCloud", auth_choices)
        self.assertNotIn("Telegram", auth_choices)
        self.assertNotIn('id="telegramStep"', html)

    def create_payment_account(self):
        registration = self.client.post(
            "/api/auth/account/register",
            json={"password": "valid-password"},
        )
        self.assertEqual(registration.status_code, 200)
        with zenvio.get_db() as db:
            account = db.execute(
                "SELECT id FROM accounts WHERE public_id=?",
                (registration.get_json()["public_id"],),
            ).fetchone()
        return account["id"]

    def test_homepage_uses_kinoon_brand_without_premium_or_balance_ui(self):
        settings = {
            "featured_content_ids": [],
            "telegram_link": "",
            "bot_username": "",
            "bot_token": "",
            "carousel_interval_seconds": 20,
        }
        with patch.object(zenvio, "get_settings", return_value=settings):
            response = self.client.get("/")

        self.assertEqual(response.status_code, 200)
        page = response.get_data(as_text=True)
        self.assertIn('<html lang="uz">', page)
        self.assertIn("<title>KINOON — Kino va seriallar</title>", page)
        self.assertIn('name="description"', page)
        self.assertIn('rel="canonical" href="https://kinoonuz.uz/"', page)
        self.assertIn('rel="ard" href="https://kinoonuz.uz/.well-known/ard.json"', page)
        self.assertIn('class="brand-mark"', page)
        self.assertIn("img/app.js?v=player-controls-20270102-v20", page)
        self.assertIn("css/app.css?v=player-controls-20270102-v19", page)
        self.assertIn('id="searchPanelFormHost"', page)
        self.assertEqual(page.count('id="searchForm"'), 1)
        self.assertEqual(page.count('id="catalogSearch"'), 1)
        self.assertNotIn('id="searchPanelForm"', page)
        self.assertNotIn("Premium", page)
        self.assertNotIn("Balans", page)
        self.assertIn('class="site-footer"', page)
        self.assertIn('data-footer-panel="contact"', page)

    def test_contact_form_requires_contact_method_and_consent(self):
        response = self.client.post("/api/contact", json={
            "name": "Test User",
            "privacy_consent": "yes",
        })
        self.assertEqual(response.status_code, 400)
        self.assertIn("email yoki telefon", response.get_json()["error"].lower())

        response = self.client.post("/api/contact", json={
            "name": "Test User",
            "email": "test@example.com",
        })
        self.assertEqual(response.status_code, 400)
        self.assertIn("rozilik", response.get_json()["error"].lower())

    def test_contact_form_saves_personal_data_and_reports_missing_smtp(self):
        with patch.object(zenvio, "get_settings", return_value={"contact_email": "owner@example.com"}):
            with patch.dict(os.environ, {
                "CONTACT_SMTP_HOST": "",
                "CONTACT_SMTP_USER": "",
                "CONTACT_EMAIL_FROM": "",
            }):
                response = self.client.post("/api/contact", json={
                    "name": "Test User",
                    "email": "test@example.com",
                    "phone": "+998 90 123 45 67",
                    "origin": "Toshkent",
                    "location": "Samarqand",
                    "message": "Salom",
                    "privacy_consent": "yes",
                })

        self.assertEqual(response.status_code, 201)
        result = response.get_json()
        self.assertTrue(result["saved"])
        self.assertFalse(result["email_sent"])
        self.assertIn("SMTP", result["notification"])
        with zenvio.get_db() as db:
            row = db.execute(
                "SELECT name,email,phone,origin,location,message FROM contact_requests"
            ).fetchone()
        self.assertEqual(tuple(row), (
            "Test User", "test@example.com", "+998 90 123 45 67",
            "Toshkent", "Samarqand", "Salom",
        ))

    def test_admin_can_save_footer_links_and_contact_email(self):
        with self.client.session_transaction() as browser_session:
            browser_session["admin_authenticated"] = True
        with patch.object(zenvio, "get_settings", return_value={"existing": "kept"}):
            with patch.object(zenvio, "save_settings") as save_settings:
                response = self.client.post("/admin/footer-settings", json={
                    "social_links": "YouTube | https://youtube.com/@kinoon\nInstagram | https://instagram.com/kinoon",
                    "contact_email": "owner@example.com",
                })
                invalid_response = self.client.post("/admin/footer-settings", json={
                    "social_links": "Bad link | javascript:alert(1)",
                    "contact_email": "owner@example.com",
                })

        self.assertEqual(response.status_code, 200)
        self.assertEqual(invalid_response.status_code, 400)
        save_settings.assert_called_once()
        saved = save_settings.call_args.args[0]
        self.assertEqual(saved["existing"], "kept")
        self.assertEqual(saved["contact_email"], "owner@example.com")
        self.assertEqual(saved["social_links"][0]["name"], "YouTube")
        self.assertEqual(saved["social_links"][1]["url"], "https://instagram.com/kinoon")

    def test_admin_can_save_separate_social_links_and_preserve_other_links(self):
        with self.client.session_transaction() as browser_session:
            browser_session["admin_authenticated"] = True
        existing_settings = {
            "social_links": [
                {"name": "Telegram", "url": "https://t.me/old"},
                {"name": "TikTok", "url": "https://tiktok.com/@kinoon"},
            ],
        }
        with patch.object(zenvio, "get_settings", return_value=existing_settings):
            with patch.object(zenvio, "save_settings") as save_settings:
                response = self.client.post("/admin/footer-settings", json={
                    "telegram_url": "https://t.me/kinoon",
                    "instagram_url": "https://instagram.com/kinoon",
                    "youtube_url": "https://youtube.com/@kinoon",
                    "other_social_links": "",
                    "contact_email": "owner@example.com",
                })
                invalid_response = self.client.post("/admin/footer-settings", json={
                    "telegram_url": "javascript:alert(1)",
                    "instagram_url": "",
                    "youtube_url": "",
                    "other_social_links": "",
                    "contact_email": "owner@example.com",
                })

        self.assertEqual(response.status_code, 200)
        self.assertEqual(invalid_response.status_code, 400)
        save_settings.assert_called_once()
        saved_links = save_settings.call_args.args[0]["social_links"]
        self.assertEqual(
            saved_links,
            [
                {"name": "Telegram", "url": "https://t.me/kinoon"},
                {"name": "Instagram", "url": "https://instagram.com/kinoon"},
                {"name": "YouTube", "url": "https://youtube.com/@kinoon"},
            ],
        )

    def test_admin_episode_table_has_edit_and_delete_actions(self):
        with self.client.session_transaction() as browser_session:
            browser_session["admin_authenticated"] = True
        anime_response = self.client.post("/admin/content", json={
            "type": "anime",
            "title": "Tahrirlanadigan anime",
            "active": 1,
        })
        episode_response = self.client.post("/admin/episode", json={
            "content_id": anime_response.get_json()["id"],
            "title": "Tahrirlanadigan qism",
            "season": 12,
            "episode_number": 7,
            "video_url": "https://example.com/episode.mp4",
            "sort_order": 7,
        })
        self.assertEqual(episode_response.status_code, 200)
        episodes = self.client.get(
            f"/api/episodes?content_id={anime_response.get_json()['id']}"
        ).get_json()["episodes"]
        self.assertEqual(episodes[0]["season"], 12)
        self.assertEqual(episodes[0]["content_id"], anime_response.get_json()["id"])
        user_client = zenvio.app.test_client()
        user_episodes = user_client.get(
            f"/api/episodes?content_id={anime_response.get_json()['id']}"
        ).get_json()["episodes"]
        self.assertEqual(user_episodes[0]["title"], "Tahrirlanadigan qism")
        admin = self.client.get("/admin")
        self.assertEqual(admin.status_code, 200)
        html = admin.get_data(as_text=True)
        self.assertIn('data-title="Tahrirlanadigan qism"', html)
        self.assertIn('class="episode-edit"', html)
        self.assertIn('aria-label=', html)
        self.assertIn('class="episode-delete"', html)
        self.assertIn('id="episodeModalTitle"', html)

    def test_admin_episode_metadata_update_without_video_keeps_existing_video(self):
        with self.client.session_transaction() as browser_session:
            browser_session["admin_authenticated"] = True
        anime_response = self.client.post("/admin/content", json={
            "type": "anime",
            "title": "Video saqlanadigan anime",
            "active": 1,
        })
        content_id = anime_response.get_json()["id"]
        video_url = "https://media.example.com/episode-one.mp4"
        episode_response = self.client.post("/admin/episode", json={
            "content_id": content_id,
            "title": "Birinchi qism",
            "season": 1,
            "episode_number": 1,
            "video_url": video_url,
        })
        self.assertEqual(episode_response.status_code, 200)

        update_response = self.client.post("/admin/episode", json={
            "id": episode_response.get_json()["id"],
            "content_id": content_id,
            "title": "Birinchi qism yangilandi",
            "season": 1,
            "episode_number": 1,
            "video_url": "",
        })

        self.assertEqual(update_response.status_code, 200)
        with zenvio.get_db() as db:
            episode = db.execute(
                "SELECT video_url FROM episodes WHERE id=?",
                (episode_response.get_json()["id"],),
            ).fetchone()
        self.assertEqual(episode["video_url"], video_url)

    def test_admin_episode_form_uses_file_upload_instead_of_url_input(self):
        with self.client.session_transaction() as browser_session:
            browser_session["admin_authenticated"] = True

        response = self.client.get("/admin")
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        form_start = html.index('<form class="content-modal episode-modal" id="episodeForm">')
        form_end = html.index("</form>", form_start)
        episode_form = html[form_start:form_end]
        self.assertIn('id="episodeVideoFile"', episode_form)
        self.assertIn('type="hidden" name="video_url"', episode_form)
        self.assertNotIn("episodeVideoUrl", episode_form)

    def test_admin_cannot_save_episode_for_missing_parent(self):
        with self.client.session_transaction() as browser_session:
            browser_session["admin_authenticated"] = True

        response = self.client.post("/admin/episode", json={
            "content_id": "missing-anime",
            "title": "Birinchi qism",
            "season": 1,
            "episode_number": 1,
        })

        self.assertEqual(response.status_code, 404)
        self.assertIn("bazada topilmadi", response.get_json()["error"])
        with zenvio.get_db() as db:
            count = db.execute(
                "SELECT COUNT(*) FROM episodes WHERE content_id=?",
                ("missing-anime",),
            ).fetchone()[0]
        self.assertEqual(count, 0)

    def test_admin_rejects_episode_when_selected_id_and_title_do_not_match(self):
        with self.client.session_transaction() as browser_session:
            browser_session["admin_authenticated"] = True
        with zenvio.get_db() as db:
            db.executemany(
                "INSERT INTO content (id,type,title) VALUES (?,?,?)",
                [
                    ("solo-leveling", "anime", "Solo Leveling"),
                    ("other-anime", "anime", "Boshqa anime"),
                ],
            )

        response = self.client.post("/admin/episode", json={
            "content_id": "other-anime",
            "content_type": "anime",
            "content_title": "Solo Leveling",
            "title": "1-qism",
            "season": 1,
            "episode_number": 1,
        })

        self.assertEqual(response.status_code, 409)
        self.assertIn("Tanlangan kontent yangilangan", response.get_json()["error"])
        with zenvio.get_db() as db:
            count = db.execute(
                "SELECT COUNT(*) FROM episodes WHERE content_id IN (?,?)",
                ("solo-leveling", "other-anime"),
            ).fetchone()[0]
        self.assertEqual(count, 0)

    def test_admin_episode_save_recovers_stale_id_by_unique_title_and_type(self):
        with self.client.session_transaction() as browser_session:
            browser_session["admin_authenticated"] = True
        with zenvio.get_db() as db:
            db.execute(
                "INSERT INTO content (id,type,title) VALUES (?,?,?)",
                ("anime-current-id", "anime", "Yagona anime"),
            )

        response = self.client.post("/admin/episode", json={
            "content_id": "stale-anime-id",
            "content_type": "anime",
            "content_title": "Yagona anime",
            "title": "Birinchi qism",
            "season": 1,
            "episode_number": 1,
        })

        self.assertEqual(response.status_code, 200)
        with zenvio.get_db() as db:
            episode = db.execute(
                "SELECT content_id FROM episodes WHERE id=?",
                (response.get_json()["id"],),
            ).fetchone()
        self.assertEqual(episode["content_id"], "anime-current-id")

    def test_admin_episode_save_matches_stale_title_with_apostrophe_variants(self):
        with self.client.session_transaction() as browser_session:
            browser_session["admin_authenticated"] = True
        with zenvio.get_db() as db:
            db.execute(
                "INSERT INTO content (id,type,title) VALUES (?,?,?)",
                ("anime-apostrophe-id", "anime", "Yolgʻizlikda daraja ko‘tarish"),
            )

        response = self.client.post("/admin/episode", json={
            "content_id": "stale-anime-id",
            "content_type": "anime",
            "content_title": "Yolg‘izlikda daraja ko‘tarish",
            "title": "Birinchi qism",
            "season": 1,
            "episode_number": 1,
        })

        self.assertEqual(response.status_code, 200)
        with zenvio.get_db() as db:
            episode = db.execute(
                "SELECT content_id FROM episodes WHERE id=?",
                (response.get_json()["id"],),
            ).fetchone()
        self.assertEqual(episode["content_id"], "anime-apostrophe-id")

    def test_admin_episode_save_rejects_ambiguous_stale_title(self):
        with self.client.session_transaction() as browser_session:
            browser_session["admin_authenticated"] = True
        with zenvio.get_db() as db:
            db.executemany(
                "INSERT INTO content (id,type,title) VALUES (?,?,?)",
                [
                    ("anime-duplicate-1", "anime", "Bir xil anime"),
                    ("anime-duplicate-2", "anime", "Bir xil anime"),
                ],
            )

        response = self.client.post("/admin/episode", json={
            "content_id": "stale-anime-id",
            "content_type": "anime",
            "content_title": "Bir xil anime",
            "title": "Birinchi qism",
            "season": 1,
            "episode_number": 1,
        })

        self.assertEqual(response.status_code, 409)
        with zenvio.get_db() as db:
            count = db.execute(
                "SELECT COUNT(*) FROM episodes WHERE title=?",
                ("Birinchi qism",),
            ).fetchone()[0]
        self.assertEqual(count, 0)

    def test_video_reaction_switching_moves_vote_between_counts(self):
        good_response = self.client.post("/api/reactions/toggle", json={
            "video_id": "reaction-switch-test",
            "reaction": "good",
        })
        self.assertEqual(good_response.status_code, 200)
        good_data = good_response.get_json()
        self.assertEqual(
            (good_data["selected"], good_data["good"], good_data["bad"]),
            ("good", 1, 0),
        )

        bad_response = self.client.post("/api/reactions/toggle", json={
            "video_id": "reaction-switch-test",
            "reaction": "bad",
        })
        self.assertEqual(bad_response.status_code, 200)
        bad_data = bad_response.get_json()
        self.assertEqual(
            (bad_data["selected"], bad_data["good"], bad_data["bad"]),
            ("bad", 0, 1),
        )

    def test_episode_api_returns_backup_urls_and_episodes_without_video_urls(self):
        with zenvio.get_db() as db:
            db.execute(
                "INSERT INTO content (id,type,title) VALUES (?,?,?)",
                ("anime-with-backups", "anime", "Backup URL test"),
            )
            db.executemany(
                """INSERT INTO episodes
                   (id,content_id,title,season,episode_number,video_url,backup_video_url,sort_order)
                   VALUES (?,?,?,?,?,?,?,?)""",
                [
                    (
                        "episode-no-video",
                        "anime-with-backups",
                        "No video yet",
                        1,
                        3,
                        "",
                        "",
                        3,
                    ),
                    (
                        "episode-with-primary",
                        "anime-with-backups",
                        "Primary video",
                        1,
                        1,
                        "https://player.mediadelivery.net/embed/12345/episode",
                        "https://media.example.com/episodes/one.mp4",
                        1,
                    ),
                    (
                        "episode-backup-only",
                        "anime-with-backups",
                        "Backup only",
                        1,
                        2,
                        "",
                        "https://media.example.com/episodes/two.mp4",
                        2,
                    ),
                ],
            )

        response = self.client.get(
            "/api/episodes?content_id=anime-with-backups"
        )
        self.assertEqual(response.status_code, 200)
        episodes = response.get_json()["episodes"]
        self.assertEqual(len(episodes), 3)
        self.assertEqual(
            episodes[0]["backup_video_url"],
            "https://media.example.com/episodes/one.mp4",
        )
        self.assertEqual(
            episodes[1]["video_url"],
            "https://media.example.com/episodes/two.mp4",
        )
        self.assertEqual(episodes[2]["video_url"], "")
        self.assertIn("no-store", response.headers["Cache-Control"].lower())

    def test_episode_api_hides_episodes_for_inactive_content(self):
        with zenvio.get_db() as db:
            db.execute(
                "INSERT INTO content (id,type,title,active) VALUES (?,?,?,0)",
                ("inactive-anime", "anime", "Faol bo‘lmagan test anime"),
            )
            db.execute(
                """INSERT INTO episodes
                   (id,content_id,title,season,episode_number,video_url)
                   VALUES (?,?,?,?,?,?)""",
                ("inactive-anime-episode", "inactive-anime", "1-qism", 1, 1, ""),
            )

        response = self.client.get("/api/episodes?content_id=inactive-anime")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["episodes"], [])

    def test_admin_remuxes_transport_stream_uploads_disguised_as_mp4(self):
        with self.client.session_transaction() as browser_session:
            browser_session["admin_authenticated"] = True
        media_dir = Path(self.temp_dir.name) / "media"
        transport_stream = bytearray(564)
        for offset in (0, 188, 376):
            transport_stream[offset] = 0x47

        def fake_ffmpeg(command, **_kwargs):
            Path(command[-1]).write_bytes(b"remuxed-mp4")

        with patch.object(zenvio, "MEDIA_UPLOAD_DIR", media_dir), patch.object(
            zenvio.subprocess, "run", side_effect=fake_ffmpeg
        ) as run_ffmpeg:
            response = self.client.post(
                "/admin/content",
                data={
                    "type": "anime",
                    "title": "MPEG-TS upload",
                    "video_file": (io.BytesIO(transport_stream), "episode.ts"),
                },
                content_type="multipart/form-data",
            )
            self.assertEqual(response.status_code, 200)
            content_id = response.get_json()["id"]
            with zenvio.get_db() as db:
                video_url = db.execute(
                    "SELECT video_url FROM content WHERE id=?", (content_id,)
                ).fetchone()["video_url"]
            media_response = self.client.get(video_url)
            self.assertEqual(media_response.get_data(), b"remuxed-mp4")
            self.assertTrue(video_url.endswith(".mp4"))
            media_response.close()

        command = run_ffmpeg.call_args.args[0]
        self.assertIn("-c", command)
        self.assertIn("copy", command)

    def test_admin_groups_episodes_by_parent_and_separates_content_types(self):
        with self.client.session_transaction() as browser_session:
            browser_session["admin_authenticated"] = True
        with zenvio.get_db() as db:
            db.executemany(
                "INSERT INTO content (id,type,title,summary,active) VALUES (?,?,?,?,1)",
                [
                    ("anime-one", "anime", "Birinchi anime", ""),
                    ("anime-two", "anime", "Ikkinchi anime", ""),
                    ("serial-one", "serial", "Birinchi serial", ""),
                    ("movie-one", "movie", "Birinchi kino", ""),
                ],
            )
            db.executemany(
                """INSERT INTO episodes
                   (id,content_id,title,season,episode_number) VALUES (?,?,?,?,?)""",
                [
                    ("anime-episode-one", "anime-one", "1-qism", 1, 1),
                    ("anime-episode-two", "anime-two", "1-qism", 1, 1),
                    ("serial-episode-one", "serial-one", "1-qism", 1, 1),
                    ("movie-episode-one", "movie-one", "1-qism", 1, 1),
                ],
            )

        response = self.client.get("/admin")
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn('id="movie-episodes-panel"', html)
        self.assertIn('class="episode-group-heading"', html)
        for title in ("Birinchi anime", "Ikkinchi anime", "Birinchi serial", "Birinchi kino"):
            self.assertIn(title, html)
        self.assertIn('data-type="anime" data-content-id="anime-one"', html)
        self.assertIn('data-type="anime" data-content-id="anime-two"', html)
        self.assertIn('data-type="serial" data-content-id="serial-one"', html)
        self.assertIn('data-type="movie" data-content-id="movie-one"', html)
        self.assertIn('value="anime-one" data-type="anime"', html)
        self.assertIn('value="serial-one" data-type="serial"', html)
        self.assertIn('value="movie-one" data-type="movie"', html)

    def test_admin_can_save_anime_with_uploaded_media_and_add_episode(self):
        with self.client.session_transaction() as browser_session:
            browser_session["admin_authenticated"] = True
        media_dir = Path(self.temp_dir.name) / "media"

        with patch.object(zenvio, "MEDIA_UPLOAD_DIR", media_dir), patch.object(zenvio, "R2_CONFIGURED", True):
            content_response = self.client.post(
                "/admin/content",
                data={
                    "server_media_fallback": "1",
                    "type": "anime",
                    "title": "Hech kim ishonmaydigan ma'buda",
                    "video_url": "",
                    "poster": "",
                    "video_file": (io.BytesIO(b"video-data"), "movie.mp4"),
                    "poster_file": (io.BytesIO(b"poster-data"), "poster.png"),
                },
                content_type="multipart/form-data",
            )
            self.assertEqual(content_response.status_code, 200)
            content_id = content_response.get_json()["id"]

            with zenvio.get_db() as db:
                content = db.execute(
                    "SELECT type,title,video_url,poster FROM content WHERE id=?",
                    (content_id,),
                ).fetchone()
            self.assertEqual(content["type"], "anime")
            self.assertEqual(content["title"], "Hech kim ishonmaydigan ma'buda")
            self.assertTrue(content["video_url"].startswith("/media/videos/"))
            self.assertTrue(content["poster"].startswith("/media/images/"))
            self.assertEqual(len(list((media_dir / "videos").iterdir())), 1)
            self.assertEqual(len(list((media_dir / "images").iterdir())), 1)
            video_response = self.client.get(content["video_url"])
            self.assertEqual(video_response.get_data(), b"video-data")
            self.assertEqual(video_response.mimetype, "video/mp4")
            video_response.close()

            video_range_response = self.client.get(
                content["video_url"], headers={"Range": "bytes=0-4"}
            )
            self.assertEqual(video_range_response.status_code, 206)
            self.assertEqual(video_range_response.get_data(), b"video")
            self.assertEqual(video_range_response.headers["Content-Range"], "bytes 0-4/10")
            video_range_response.close()

            episode_response = self.client.post(
                "/admin/episode",
                data={
                    "server_media_fallback": "1",
                    "content_id": content_id,
                    "title": "1-qism",
                    "season": "1",
                    "episode_number": "1",
                    "video_url": "",
                    "video_file": (io.BytesIO(b"episode-data"), "episode.webm"),
                },
                content_type="multipart/form-data",
            )
            self.assertEqual(episode_response.status_code, 200)
            with zenvio.get_db() as db:
                episode = db.execute(
                    "SELECT video_url FROM episodes WHERE id=?",
                    (episode_response.get_json()["id"],),
                ).fetchone()
            episode_response = self.client.get(episode["video_url"])
            self.assertEqual(episode_response.get_data(), b"episode-data")
            episode_response.close()

    def test_production_video_upload_uses_r2_instead_of_local_fallback(self):
        upload = Mock(
            filename="movie.mp4",
            stream=io.BytesIO(b"video-data"),
        )
        public_url = "https://cdn.example.com/content/videos/movie.mp4"

        with patch.object(zenvio, "IS_PRODUCTION", True), patch.object(
            zenvio, "R2_CONFIGURED", True
        ), patch.object(zenvio, "save_r2_media", return_value=public_url) as save_r2:
            result = zenvio.save_admin_media_upload(upload, "video", prefer_local=True)

        self.assertEqual(result, public_url)
        save_r2.assert_called_once()

    def test_admin_can_save_anime_with_server_video_url(self):
        with self.client.session_transaction() as browser_session:
            browser_session["admin_authenticated"] = True
        video_url = "https://media.example.com/anime/episode-1.mp4"

        response = self.client.post("/admin/content", json={
            "type": "anime",
            "title": "URL orqali anime",
            "video_url": video_url,
        })

        self.assertEqual(response.status_code, 200)
        with zenvio.get_db() as db:
            content = db.execute(
                "SELECT type,title,video_url FROM content WHERE id=?",
                (response.get_json()["id"],),
            ).fetchone()
        self.assertEqual(content["type"], "anime")
        self.assertEqual(content["title"], "URL orqali anime")
        self.assertEqual(content["video_url"], video_url)
        admin_html = self.client.get("/admin").get_data(as_text=True)
        self.assertIn('name="video_url" inputmode="url"', admin_html)
        self.assertNotIn('name="video_url" type="hidden"', admin_html)

    def test_r2_fallback_url_persists_as_the_anime_playback_source(self):
        with self.client.session_transaction() as browser_session:
            browser_session["admin_authenticated"] = True
        fallback_url = "https://media.example.com/content/videos/fallback.mp4"

        response = self.client.post("/admin/content", json={
            "type": "anime",
            "title": "R2 fallback anime",
            "video_url": fallback_url,
        })

        self.assertEqual(response.status_code, 200)
        with zenvio.get_db() as db:
            content = db.execute(
                "SELECT video_url,backup_video_url FROM content WHERE id=?",
                (response.get_json()["id"],),
            ).fetchone()
        self.assertEqual(content["video_url"], fallback_url)
        self.assertEqual(content["backup_video_url"], "")
        self.assertIn(f'data-video="{fallback_url}"', self.client.get("/").get_data(as_text=True))

    def test_bunny_stream_video_is_recognized_as_uploaded_media(self):
        self.assertTrue(
            zenvio.is_uploaded_video_url(
                "https://player.mediadelivery.net/embed/12345/abcdef12-3456-7890-abcd-ef1234567890"
            )
        )
        self.assertFalse(
            zenvio.is_uploaded_video_url(
                "https://player.mediadelivery.net.example.com/embed/12345/video-id"
            )
        )

    def test_video_upload_saves_to_r2_and_uses_bunny_for_playback(self):
        with self.client.session_transaction() as browser_session:
            browser_session["admin_authenticated"] = True
        with zenvio.get_db() as db:
            db.execute("""
                CREATE TABLE r2_media_objects (
                    path TEXT PRIMARY KEY,
                    storage_key TEXT NOT NULL UNIQUE,
                    public_url TEXT NOT NULL UNIQUE,
                    content_type TEXT NOT NULL,
                    byte_size INTEGER NOT NULL
                )
            """)

        r2 = Mock()
        r2.generate_presigned_url.return_value = "https://r2.example/upload-token"
        r2.head_object.return_value = {
            "ContentLength": 11,
            "ContentType": "video/mp4",
        }
        with (
            patch.object(zenvio, "R2_CONFIGURED", True),
            patch.object(zenvio, "R2_BUCKET_NAME", "test-bucket"),
            patch.object(zenvio, "R2_PUBLIC_URL", "https://media.example.com"),
            patch.object(zenvio, "r2_client", return_value=r2),
        ):
            upload_response = self.client.post(
                "/admin/create-r2-video-upload",
                json={"filename": "anime.mp4", "size": 11},
            )
            self.assertEqual(upload_response.status_code, 200)
            upload = upload_response.get_json()
            content_response = self.client.post(
                "/admin/content",
                json={
                    "type": "anime",
                    "title": "Bunny va R2 sinovi",
                    "video_url": "https://player.mediadelivery.net/embed/12345/video-guid",
                    "backup_video_token": upload["uploadToken"],
                },
            )

        self.assertEqual(content_response.status_code, 200)
        with zenvio.get_db() as db:
            content = db.execute(
                "SELECT video_url,backup_video_url FROM content WHERE id=?",
                (content_response.get_json()["id"],),
            ).fetchone()
            stored_media = db.execute(
                "SELECT public_url,byte_size FROM r2_media_objects"
            ).fetchone()
        self.assertEqual(
            content["video_url"],
            "https://player.mediadelivery.net/embed/12345/video-guid",
        )
        self.assertEqual(content["backup_video_url"], stored_media["public_url"])
        self.assertTrue(
            stored_media["public_url"].startswith(
                "https://media.example.com/content/videos/"
            )
        )
        self.assertEqual(stored_media["byte_size"], 11)
        r2.head_object.assert_called_once()

    def test_episode_video_upload_saves_bunny_and_r2_urls(self):
        with self.client.session_transaction() as browser_session:
            browser_session["admin_authenticated"] = True
        with zenvio.get_db() as db:
            db.execute("""
                CREATE TABLE r2_media_objects (
                    path TEXT PRIMARY KEY,
                    storage_key TEXT NOT NULL UNIQUE,
                    public_url TEXT NOT NULL UNIQUE,
                    content_type TEXT NOT NULL,
                    byte_size INTEGER NOT NULL
                )
            """)
            db.execute(
                "INSERT INTO content (id,type,title) VALUES (?,?,?)",
                ("anime-for-r2-episode", "anime", "R2 anime test"),
            )

        r2 = Mock()
        r2.generate_presigned_url.return_value = "https://r2.example/upload-token"
        r2.head_object.return_value = {
            "ContentLength": 11,
            "ContentType": "video/mp4",
        }
        with (
            patch.object(zenvio, "R2_CONFIGURED", True),
            patch.object(zenvio, "R2_BUCKET_NAME", "test-bucket"),
            patch.object(zenvio, "R2_PUBLIC_URL", "https://media.example.com"),
            patch.object(zenvio, "r2_client", return_value=r2),
        ):
            upload_response = self.client.post(
                "/admin/create-r2-video-upload",
                json={"filename": "episode.mp4", "size": 11},
            )
            episode_response = self.client.post(
                "/admin/episode",
                json={
                    "content_id": "anime-for-r2-episode",
                    "title": "Birinchi qism",
                    "video_url": "https://player.mediadelivery.net/embed/12345/episode-guid",
                    "backup_video_token": upload_response.get_json()["uploadToken"],
                },
            )

        self.assertEqual(episode_response.status_code, 200)
        with zenvio.get_db() as db:
            episode = db.execute(
                "SELECT video_url,backup_video_url FROM episodes WHERE id=?",
                (episode_response.get_json()["id"],),
            ).fetchone()
        self.assertEqual(
            episode["video_url"],
            "https://player.mediadelivery.net/embed/12345/episode-guid",
        )
        self.assertTrue(
            episode["backup_video_url"].startswith(
                "https://media.example.com/content/videos/"
            )
        )

    def test_r2_admin_uploads_enqueue_content_and_episode_sync_jobs(self):
        with self.client.session_transaction() as browser_session:
            browser_session["admin_authenticated"] = True
        with zenvio.get_db() as db:
            db.execute("""
                CREATE TABLE r2_media_objects (
                    path TEXT PRIMARY KEY,
                    storage_key TEXT NOT NULL UNIQUE,
                    public_url TEXT NOT NULL UNIQUE,
                    content_type TEXT NOT NULL,
                    byte_size INTEGER NOT NULL
                )
            """)
            db.executemany(
                """INSERT INTO r2_media_objects
                   (path,storage_key,public_url,content_type,byte_size)
                   VALUES (?,?,?,?,?)""",
                [
                    (
                        "content/videos/movie.mkv",
                        "content/videos/movie.mkv",
                        "https://media.example.com/content/videos/movie.mkv",
                        "video/x-matroska",
                        123,
                    ),
                    (
                        "content/videos/episode.mkv",
                        "content/videos/episode.mkv",
                        "https://media.example.com/content/videos/episode.mkv",
                        "video/x-matroska",
                        456,
                    ),
                ],
            )

        with patch.object(zenvio, "R2_PUBLIC_URL", "https://media.example.com"):
            content_response = self.client.post(
                "/admin/content",
                json={
                    "type": "movie",
                    "title": "Navbatdagi kino",
                    "video_url": "https://media.example.com/content/videos/movie.mkv",
                },
            )
            episode_response = self.client.post(
                "/admin/episode",
                json={
                    "content_id": content_response.get_json()["id"],
                    "title": "Navbatdagi qism",
                    "video_url": "https://media.example.com/content/videos/episode.mkv",
                },
            )
            episodes_response = self.client.get(
                f"/api/episodes?content_id={content_response.get_json()['id']}"
            )
            homepage_response = self.client.get("/")
            sync_list_response = self.client.get("/admin/video-sync")
            zenvio._cached_admin.cache_clear()
            admin_response = self.client.get("/admin")

        self.assertEqual(content_response.status_code, 200)
        self.assertEqual(episode_response.status_code, 200)
        self.assertEqual(content_response.get_json()["sync"]["status"], "queued")
        self.assertEqual(episode_response.get_json()["sync"]["status"], "queued")
        self.assertEqual(sync_list_response.status_code, 200)
        self.assertEqual(len(sync_list_response.get_json()["jobs"]), 2)
        self.assertEqual(admin_response.status_code, 200)
        self.assertIn('data-video-sync-status="queued"', admin_response.get_data(as_text=True))
        self.assertEqual(episodes_response.status_code, 200)
        episode = episodes_response.get_json()["episodes"][0]
        self.assertEqual(episode["video_url"], "")
        self.assertEqual(episode["backup_video_url"], "")
        search_data = re.search(
            r'<script id="searchData" type="application/json">(.*?)</script>',
            homepage_response.get_data(as_text=True),
            re.DOTALL,
        )
        self.assertIsNotNone(search_data)
        catalog = json.loads(search_data.group(1))
        queued_movie = next(item for item in catalog if item["title"] == "Navbatdagi kino")
        self.assertEqual(queued_movie["video_url"], "")
        with zenvio.get_db() as db:
            jobs = db.execute(
                "SELECT owner_type,status,storage_key,byte_size FROM video_sync_jobs ORDER BY owner_type"
            ).fetchall()
        self.assertEqual(
            [
                (job["owner_type"], job["status"], job["storage_key"], job["byte_size"])
                for job in jobs
            ],
            [
                ("content", "queued", "content/videos/movie.mkv", 123),
                ("episode", "queued", "content/videos/episode.mkv", 456),
            ],
        )

    def test_bunny_sync_streams_r2_video_and_switches_playback_after_processing(self):
        source_url = "https://media.example.com/content/videos/queued.mp4"
        with zenvio.get_db() as db:
            db.execute(
                "INSERT INTO content (id,type,title,video_url) VALUES (?,?,?,?)",
                ("queued-content", "movie", "Navbatdagi kino", source_url),
            )
            db.execute(
                """INSERT INTO video_sync_jobs
                   (id,owner_type,owner_id,content_id,title,r2_public_url,storage_key,
                    content_type,byte_size,status,progress,attempts,last_error,created_at,
                    updated_at,next_attempt_at)
                   VALUES (?,?,?,?,?,?,?,?,?,'sending',0,1,'',?,?,?)""",
                (
                    "sync-job", "content", "queued-content", "queued-content",
                    "Navbatdagi kino", source_url, "content/videos/queued.mp4",
                    "video/mp4", 5, "2025-01-01", "2025-01-01", "2025-01-01",
                ),
            )
        r2 = Mock()
        r2.get_object.return_value = {"Body": io.BytesIO(b"video")}
        bunny_responses = [
            {"guid": "bunny-video-id"},
            {"status": 4, "encodeProgress": 100},
        ]
        with (
            patch.object(zenvio, "BUNNY_LIBRARY_ID", "library-id"),
            patch.object(zenvio, "BUNNY_API_KEY", "test-api-key"),
            patch.object(zenvio, "R2_BUCKET_NAME", "test-bucket"),
            patch.object(zenvio, "r2_client", return_value=r2),
            patch.object(zenvio, "bunny_api_request", side_effect=bunny_responses) as bunny_api,
            patch.object(zenvio.requests, "put", return_value=Mock(ok=True)) as bunny_upload,
        ):
            zenvio.process_bunny_sync_job({
                "id": "sync-job",
                "owner_type": "content",
                "owner_id": "queued-content",
                "content_id": "queued-content",
                "title": "Navbatdagi kino",
                "r2_public_url": source_url,
                "storage_key": "content/videos/queued.mp4",
                "content_type": "video/mp4",
                "byte_size": 5,
                "bunny_video_id": "",
                "bunny_url": "",
                "attempts": 1,
            })

        with zenvio.get_db() as db:
            content = db.execute(
                "SELECT video_url,backup_video_url FROM content WHERE id='queued-content'"
            ).fetchone()
            job = db.execute(
                "SELECT status,progress,bunny_video_id FROM video_sync_jobs WHERE id='sync-job'"
            ).fetchone()
        self.assertEqual(
            content["video_url"],
            "https://player.mediadelivery.net/embed/library-id/bunny-video-id",
        )
        self.assertEqual(content["backup_video_url"], source_url)
        self.assertEqual((job["status"], job["progress"], job["bunny_video_id"]), ("ready", 100, "bunny-video-id"))
        r2.get_object.assert_called_once_with(
            Bucket="test-bucket",
            Key="content/videos/queued.mp4",
        )
        bunny_upload.assert_called_once()
        self.assertEqual(bunny_api.call_count, 2)

    def test_admin_can_retry_failed_video_sync_jobs(self):
        with self.client.session_transaction() as browser_session:
            browser_session["admin_authenticated"] = True
        with zenvio.get_db() as db:
            db.execute(
                """INSERT INTO video_sync_jobs
                   (id,owner_type,owner_id,content_id,title,r2_public_url,storage_key,
                    content_type,byte_size,status,progress,attempts,last_error,created_at,
                    updated_at,next_attempt_at)
                   VALUES (?,?,?,?,?,?,?,?,?,'failed',0,5,'Bunny error',?,?,?)""",
                (
                    "retry-job", "content", "retry-content", "retry-content",
                    "Retry video", "https://media.example.com/video.mp4",
                    "content/videos/retry.mp4", "video/mp4", 5,
                    "2025-01-01", "2025-01-01", "2025-01-01",
                ),
            )

        response = self.client.post("/admin/video-sync/retry-job/retry")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["status"], "queued")
        with zenvio.get_db() as db:
            job = db.execute(
                "SELECT status,attempts,last_error FROM video_sync_jobs WHERE id='retry-job'"
            ).fetchone()
        self.assertEqual((job["status"], job["attempts"], job["last_error"]), ("queued", 0, ""))

    def test_video_upload_shows_r2_failure_reason(self):
        with self.client.session_transaction() as browser_session:
            browser_session["admin_authenticated"] = True
        with zenvio.get_db() as db:
            db.execute("""
                CREATE TABLE r2_media_objects (
                    path TEXT PRIMARY KEY,
                    storage_key TEXT NOT NULL UNIQUE,
                    public_url TEXT NOT NULL UNIQUE,
                    content_type TEXT NOT NULL,
                    byte_size INTEGER NOT NULL
                )
            """)
        r2 = Mock()
        r2.generate_presigned_url.return_value = "https://r2.example/upload-token"
        r2.head_object.side_effect = zenvio.ClientError(
            {
                "Error": {
                    "Code": "AccessDenied",
                    "Message": "R2 read permission is required",
                }
            },
            "HeadObject",
        )
        with (
            patch.object(zenvio, "R2_CONFIGURED", True),
            patch.object(zenvio, "R2_BUCKET_NAME", "test-bucket"),
            patch.object(zenvio, "R2_PUBLIC_URL", "https://media.example.com"),
            patch.object(zenvio, "r2_client", return_value=r2),
        ):
            upload_response = self.client.post(
                "/admin/create-r2-video-upload",
                json={"filename": "anime.mp4", "size": 11},
            )
            content_response = self.client.post(
                "/admin/content",
                json={
                    "type": "anime",
                    "title": "R2 xato sinovi",
                    "video_url": "https://player.mediadelivery.net/embed/12345/video-guid",
                    "backup_video_token": upload_response.get_json()["uploadToken"],
                },
            )

        self.assertEqual(content_response.status_code, 502)
        self.assertIn("AccessDenied", content_response.get_json()["error"])
        self.assertIn("R2 read permission is required", content_response.get_json()["error"])

    def test_admin_rejects_unsafe_or_malformed_anime_video_url(self):
        with self.client.session_transaction() as browser_session:
            browser_session["admin_authenticated"] = True

        for video_url in ("javascript:alert(1)", "https://[invalid"):
            with self.subTest(video_url=video_url):
                response = self.client.post("/admin/content", json={
                    "type": "anime",
                    "title": "Noto‘g‘ri video URL",
                    "video_url": video_url,
                })
                self.assertEqual(response.status_code, 400)
                self.assertIn("Video URL", response.get_json()["error"])

    def test_persistent_data_dir_migration_copies_existing_database(self):
        project_dir = Path(self.temp_dir.name) / "project"
        volume_dir = Path(self.temp_dir.name) / "volume"
        project_dir.mkdir()
        legacy_db_file = project_dir / "zenvio.db"
        db = zenvio.sqlite3.connect(legacy_db_file)
        try:
            db.execute("CREATE TABLE saved_content (title TEXT NOT NULL)")
            db.execute("INSERT INTO saved_content (title) VALUES ('Saqlangan anime')")
            db.commit()
        finally:
            db.close()

        with patch.object(zenvio, "PROJECT_ROOT", project_dir), patch.object(
            zenvio, "DB_FILE", volume_dir / "zenvio.db"
        ):
            zenvio.migrate_legacy_database_to_data_dir()
            with zenvio.get_db() as db:
                saved_title = db.execute(
                    "SELECT title FROM saved_content"
                ).fetchone()["title"]

        self.assertEqual(saved_title, "Saqlangan anime")

    def test_admin_can_restore_referenced_media_files_without_changing_urls(self):
        poster_filename = "a" * 32 + ".jpg"
        video_filename = "b" * 32 + ".mp4"
        nested_poster_filename = "c" * 32 + ".png"
        nested_video_filename = "d" * 32 + ".mkv"
        media_dir = Path(self.temp_dir.name) / "persistent-media"
        with zenvio.get_db() as db:
            db.execute(
                """INSERT INTO content (id,type,title,poster,video_url)
                   VALUES (?,?,?,?,?)""",
                (
                    "restore-content",
                    "anime",
                    "Tiklanadigan anime",
                    f"/media/{poster_filename}",
                    f"/media/{video_filename}",
                ),
            )
            db.execute(
                """INSERT INTO content (id,type,title,poster,video_url)
                   VALUES (?,?,?,?,?)""",
                (
                    "restore-nested-content",
                    "anime",
                    "Papkalarga ajratilgan media",
                    f"/media/images/{nested_poster_filename}",
                    f"/media/videos/{nested_video_filename}",
                ),
            )

        with patch.object(zenvio, "MEDIA_UPLOAD_DIR", media_dir):
            unauthorized = self.client.post("/admin/media/restore")
            self.assertEqual(unauthorized.status_code, 403)

            with self.client.session_transaction() as browser_session:
                browser_session["admin_authenticated"] = True

            for filename, contents, media_url, media_subdirectory in (
                (poster_filename, b"poster", f"/media/{poster_filename}", ""),
                (video_filename, b"video", f"/media/{video_filename}", ""),
                (
                    nested_poster_filename,
                    b"nested-poster",
                    f"/media/images/{nested_poster_filename}",
                    "images",
                ),
                (
                    nested_video_filename,
                    b"nested-video",
                    f"/media/videos/{nested_video_filename}",
                    "videos",
                ),
            ):
                response = self.client.post(
                    "/admin/media/restore",
                    data={"media_file": (io.BytesIO(contents), filename)},
                    content_type="multipart/form-data",
                )
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.get_json()["restored"])
                media_response = self.client.get(media_url)
                self.assertEqual(media_response.get_data(), contents)
                media_response.close()
                self.assertTrue(
                    (media_dir / media_subdirectory / filename).is_file()
                    if media_subdirectory
                    else (media_dir / filename).is_file()
                )

            skipped = self.client.post(
                "/admin/media/restore",
                data={"media_file": (io.BytesIO(b"orphan"), "c" * 32 + ".jpg")},
                content_type="multipart/form-data",
            )
            self.assertEqual(skipped.status_code, 200)
            self.assertTrue(skipped.get_json()["skipped"])

    def test_admin_upload_rejects_unsupported_video_and_hides_user_payment_panels(self):
        with self.client.session_transaction() as browser_session:
            browser_session["admin_authenticated"] = True

        rejected = self.client.post(
            "/admin/content",
            data={
                "type": "movie",
                "title": "Unsupported file",
                "video_file": (io.BytesIO(b"not-a-video"), "video.exe"),
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(rejected.status_code, 400)
        self.assertIn("format", rejected.get_json()["error"].lower())

        admin = self.client.get("/admin")
        self.assertEqual(admin.status_code, 200)
        self.assertNotIn(b'data-panel="users"', admin.data)
        self.assertNotIn(b'data-panel="payments"', admin.data)
        self.assertNotIn(b'id="users-panel"', admin.data)
        self.assertNotIn(b'id="payments-panel"', admin.data)
        self.assertNotIn(b'id="paymentCardForm"', admin.data)
        self.assertIn(b'name="telegram_url"', admin.data)
        self.assertIn(b'name="instagram_url"', admin.data)
        self.assertIn(b'name="youtube_url"', admin.data)

    def test_video_upload_limit_is_five_gibibytes(self):
        expected_limit = 5 * 1024 ** 3
        self.assertEqual(zenvio.MAX_VIDEO_UPLOAD_BYTES, expected_limit)
        self.assertEqual(zenvio.MEDIA_UPLOAD_LIMITS["video"], expected_limit)
        self.assertEqual(
            zenvio.app.config["MAX_CONTENT_LENGTH"],
            expected_limit + zenvio.MAX_POSTER_UPLOAD_BYTES + 1024 * 1024,
        )

        with self.client.session_transaction() as browser_session:
            browser_session["admin_authenticated"] = True
        with patch.dict(zenvio.MEDIA_UPLOAD_LIMITS, {"video": 1}):
            response = self.client.post(
                "/admin/content",
                data={
                    "type": "movie",
                    "title": "Hajmi katta video",
                    "video_file": (io.BytesIO(b"video"), "movie.mp4"),
                },
                content_type="multipart/form-data",
            )
        self.assertEqual(response.status_code, 400)
        self.assertIn("5 GB", response.get_json()["error"])

    def test_admin_panels_split_content_and_select_uploaded_premium_videos(self):
        with self.client.session_transaction() as browser_session:
            browser_session["admin_authenticated"] = True
        with zenvio.get_db() as db:
            db.executemany(
                """INSERT INTO content (id,type,title,language,video_url)
                   VALUES (?,?,?,?,?)""",
                [
                    ("movie-tr", "movie", "Turk film", "tr", "/media/turk.mp4"),
                    ("anime-file", "anime", "Anime fayli", "", "/media/anime.mp4"),
                    ("remote-movie", "movie", "Masofaviy video", "tr", "https://example.com/movie.mp4"),
                ],
            )
            db.execute(
                """INSERT INTO episodes (id,content_id,title,video_url)
                   VALUES ('serial-episode','serial-1','1-qism','/media/episode.mp4')"""
            )
            db.execute(
                """INSERT INTO content (id,type,title) VALUES ('serial-1','serial','Serial')"""
            )

        admin = self.client.get("/admin")
        self.assertEqual(admin.status_code, 200)
        for panel_id in (
            "movies-tr-panel",
            "movies-kk-panel",
            "movies-uz-panel",
            "movies-en-panel",
            "movies-ru-panel",
            "serial-episodes-panel",
            "anime-panel",
            "premium-panel",
        ):
            self.assertIn(f'id="{panel_id}"'.encode(), admin.data)
        anime_panel = admin.data.split(b'id="anime-panel"', 1)[1].split(b"</section>", 1)[0]
        self.assertIn(b"Anime qismlari", anime_panel)
        self.assertIn(b'value="movie-tr"', admin.data)
        self.assertIn(b'value="anime-file"', admin.data)
        self.assertNotIn(b'name="content_ids" value="remote-movie"', admin.data)

        saved = self.client.post(
            "/admin/premium-content",
            json={"content_ids": ["movie-tr", "anime-file"]},
        )
        self.assertEqual(saved.status_code, 200)
        self.assertEqual(saved.get_json()["count"], 2)
        rejected = self.client.post(
            "/admin/premium-content",
            json={"content_ids": ["remote-movie"]},
        )
        self.assertEqual(rejected.status_code, 400)
        with zenvio.get_db() as db:
            premium_ids = {
                row["id"]
                for row in db.execute("SELECT id FROM content WHERE premium=1").fetchall()
            }
        self.assertEqual(premium_ids, {"movie-tr", "anime-file"})

    def test_contact_requests_can_only_be_deleted_by_admin(self):
        request_id = "contact-request-1"
        with zenvio.get_db() as db:
            db.execute(
                """INSERT INTO contact_requests
                   (id,name,email,consent_at,created_at)
                   VALUES (?,?,?,?,?)""",
                (request_id, "Test User", "test@example.com", "2026-01-01", "2026-01-01"),
            )
        self.assertEqual(
            self.client.post(f"/admin/contact/{request_id}/delete").status_code,
            403,
        )
        with self.client.session_transaction() as browser_session:
            browser_session["admin_authenticated"] = True
        response = self.client.post(f"/admin/contact/{request_id}/delete")
        self.assertEqual(response.status_code, 200)
        with zenvio.get_db() as db:
            self.assertIsNone(db.execute(
                "SELECT id FROM contact_requests WHERE id=?",
                (request_id,),
            ).fetchone())

    def test_catalog_import_adds_official_videos_and_serial_episodes(self):
        with self.client.session_transaction() as browser_session:
            browser_session["admin_authenticated"] = True
        with patch.object(
            zenvio,
            "get_settings",
            side_effect=[
                {
                    "catalog_import_completed": True,
                    "catalog_import_counts": {"movie": 27, "serial": 719},
                },
                {},
            ],
        ), patch.object(zenvio, "save_settings"):
            response = self.client.post("/admin/catalog/import")

        self.assertEqual(response.status_code, 200)
        imported = response.get_json()["imported"]
        self.assertEqual(imported, {
            "movie": 44,
            "serial": 5,
            "anime": 10,
            "episodes": 37,
        })
        with zenvio.get_db() as db:
            self.assertEqual(
                db.execute(
                    "SELECT COUNT(*) FROM content WHERE video_url LIKE 'https://www.youtube-nocookie.com/embed/%'"
                ).fetchone()[0],
                59,
            )
            self.assertEqual(
                db.execute("SELECT COUNT(*) FROM episodes").fetchone()[0],
                37,
            )
            self.assertEqual(
                db.execute(
                    "SELECT COUNT(*) FROM content WHERE type='movie' AND language='kk'"
                ).fetchone()[0],
                4,
            )

    def test_demo_importers_and_posters_are_removed(self):
        for endpoint in (
            "/admin/catalog/demo-anime/import",
            "/admin/catalog/demo-movies-serials/import",
        ):
            self.assertEqual(self.client.post(endpoint).status_code, 404)
        for poster_url in (
            "/demo/poster/demo-anime-0001.svg",
            "/demo/poster/demo-movie-uz-001.svg",
            "/demo/poster/demo-serial-ru-001.svg",
        ):
            self.assertEqual(self.client.get(poster_url).status_code, 404)

    def test_live_tv_routes_and_admin_ui_are_removed(self):
        home = self.client.get("/")
        self.assertEqual(home.status_code, 200)
        for label in (b"Onlayn TV", b"Jonli TV", b"data-section=\"tv\""):
            self.assertNotIn(label, home.data)

        with self.client.session_transaction() as browser_session:
            browser_session["admin_authenticated"] = True
        admin = self.client.get("/admin")
        self.assertEqual(admin.status_code, 200)
        for label in (b"TV kanallar", b"TV kanal", b"channelCatalog"):
            self.assertNotIn(label, admin.data)

        for method, endpoint in (
            (self.client.get, "/api/channels"),
            (self.client.get, "/api/channel_proxy"),
            (self.client.get, "/admin/channels/managed"),
            (self.client.get, "/admin/channels/catalog"),
            (self.client.post, "/admin/channels/check"),
        ):
            self.assertEqual(method(endpoint).status_code, 404)

        rejected = self.client.post(
            "/admin/content",
            json={"type": "tv", "title": "Cannot add live TV"},
        )
        self.assertEqual(rejected.status_code, 400)

    def test_live_tv_purge_removes_channel_data_but_preserves_other_content(self):
        account_id = self.create_payment_account()
        with zenvio.get_db() as db:
            db.execute(
                "INSERT INTO content (id,type,title) VALUES (?,?,?)",
                ("legacy-tv", "tv", "Legacy channel"),
            )
            db.execute(
                "INSERT INTO content (id,type,title) VALUES (?,?,?)",
                ("regular-movie", "movie", "Regular movie"),
            )
            db.execute(
                "INSERT INTO views (id,account_id,content_id,channel_name,viewed_at) VALUES (?,?,?,?,?)",
                ("tv-view", account_id, "legacy-tv", "Legacy channel", "2026-01-01"),
            )
            db.execute(
                "INSERT INTO views (id,account_id,content_id,channel_name,viewed_at) VALUES (?,?,?,?,?)",
                ("orphan-channel-view", account_id, "", "Old external channel", "2026-01-02"),
            )
            db.execute(
                "INSERT INTO views (id,account_id,content_id,viewed_at) VALUES (?,?,?,?)",
                ("movie-view", account_id, "regular-movie", "2026-01-03"),
            )
            db.execute(
                "INSERT INTO watch_history (id,account_id,content_id,channel_name,viewed_at) VALUES (?,?,?,?,?)",
                ("tv-history", account_id, "legacy-tv", "Legacy channel", "2026-01-01"),
            )
            db.execute(
                "INSERT INTO watch_history (id,account_id,content_id,viewed_at) VALUES (?,?,?,?)",
                ("movie-history", account_id, "regular-movie", "2026-01-03"),
            )
            db.execute(
                "INSERT INTO favorites (id,account_id,content_id,created_at) VALUES (?,?,?,?)",
                ("tv-favorite", account_id, "legacy-tv", "2026-01-01"),
            )
            db.execute(
                "INSERT INTO favorites (id,account_id,content_id,created_at) VALUES (?,?,?,?)",
                ("movie-favorite", account_id, "regular-movie", "2026-01-03"),
            )
            db.execute(
                "INSERT INTO comments (id,account_id,content_id,video_id,text,created_at) VALUES (?,?,?,?,?,?)",
                ("tv-comment", account_id, "legacy-tv", "legacy-tv", "Old comment", "2026-01-01"),
            )
            db.execute(
                "INSERT INTO video_reactions (id,account_key,video_id,reaction,created_at) VALUES (?,?,?,?,?)",
                ("tv-reaction", account_id, "legacy-tv", "good", "2026-01-01"),
            )
            db.execute(
                "INSERT INTO content_ratings (id,account_key,content_id,rating,created_at) VALUES (?,?,?,?,?)",
                ("tv-rating", account_id, "legacy-tv", 5, "2026-01-01"),
            )
            db.execute(
                "INSERT INTO episodes (id,content_id,title) VALUES (?,?,?)",
                ("tv-episode", "legacy-tv", "Old episode"),
            )
            db.execute(
                "INSERT INTO shorts (id,content_id,start_seconds,end_seconds,created_at) VALUES (?,?,?,?,?)",
                ("tv-short", "legacy-tv", 0, 10, "2026-01-01"),
            )

            zenvio.purge_live_tv_content(db)

            self.assertEqual(db.execute("SELECT COUNT(*) FROM content WHERE type='tv'").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM views WHERE id LIKE 'tv-%' OR id='orphan-channel-view'").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM watch_history WHERE id='tv-history'").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM favorites WHERE id='tv-favorite'").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM comments WHERE id='tv-comment'").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM video_reactions WHERE id='tv-reaction'").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM content_ratings WHERE id='tv-rating'").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM episodes WHERE id='tv-episode'").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM shorts WHERE id='tv-short'").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM content WHERE id='regular-movie'").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM views WHERE id='movie-view'").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM watch_history WHERE id='movie-history'").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM favorites WHERE id='movie-favorite'").fetchone()[0], 1)

    def post_order_webhook(self, order_id, amount, transaction_id):
        with patch.object(
            zenvio,
            "get_settings",
            return_value={"payment_webhook_secret": "test-webhook-secret"},
        ):
            return self.client.post(
                "/api/payment/webhook",
                json={
                    "order_id": order_id,
                    "amount": amount,
                    "provider": "Anorbank",
                    "provider_transaction_id": transaction_id,
                },
                headers={"X-ZENVIO-Webhook-Secret": "test-webhook-secret"},
            )

    def test_order_id_webhook_activates_premium_without_user_id_note(self):
        account_id = self.create_payment_account()
        with zenvio.get_db() as db:
            db.execute(
                "INSERT INTO plans (id,name,days,price,active) VALUES (?,?,?,?,1)",
                ("1month", "1 oylik", 30, "99000"),
            )
            db.execute(
                """INSERT INTO payments
                   (id,account_id,plan_id,amount,provider,status,created_at)
                   VALUES (?,?,?,?,?,'pending',?)""",
                ("order-premium", account_id, "1month", "99000", "Anorbank", "2026-01-01"),
            )

        rejected = self.post_order_webhook("order-premium", "98999", "txn-wrong")
        self.assertEqual(rejected.status_code, 400)
        with zenvio.get_db() as db:
            self.assertEqual(
                db.execute(
                    "SELECT status FROM payments WHERE id='order-premium'"
                ).fetchone()["status"],
                "pending",
            )

        paid = self.post_order_webhook("order-premium", "99000", "txn-premium")
        self.assertEqual(paid.status_code, 200)
        self.assertEqual(paid.get_json()["credited_to"], "premium")
        with zenvio.get_db() as db:
            self.assertEqual(
                db.execute(
                    "SELECT status FROM payments WHERE id='order-premium'"
                ).fetchone()["status"],
                "paid",
            )
            self.assertEqual(
                db.execute(
                    "SELECT subscription_status FROM accounts WHERE id=?",
                    (account_id,),
                ).fetchone()["subscription_status"],
                "paid",
            )

        duplicate = self.post_order_webhook("order-premium", "99000", "txn-premium")
        self.assertEqual(duplicate.status_code, 200)
        self.assertTrue(duplicate.get_json()["duplicate"])

    def test_order_id_webhook_credits_balance_to_the_order_owner(self):
        account_id = self.create_payment_account()
        with zenvio.get_db() as db:
            db.execute(
                """INSERT INTO payments
                   (id,account_id,plan_id,amount,provider,status,created_at)
                   VALUES (?,?,?,?,?,'pending',?)""",
                ("order-balance", account_id, "balance", "50000", "Anorbank", "2026-01-01"),
            )

        response = self.post_order_webhook("order-balance", "50000", "txn-balance")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["credited_to"], "balance")
        with zenvio.get_db() as db:
            self.assertEqual(
                db.execute(
                    "SELECT balance FROM accounts WHERE id=?",
                    (account_id,),
                ).fetchone()["balance"],
                "50000",
            )

    def test_telegram_bot_checks_payments_only_for_linked_account(self):
        account_id = self.create_payment_account()
        with zenvio.get_db() as db:
            public_id = db.execute(
                "SELECT public_id FROM accounts WHERE id=?",
                (account_id,),
            ).fetchone()["public_id"]
            db.execute(
                "INSERT INTO account_identities (provider,subject,account_id,created_at) VALUES (?,?,?,?)",
                ("Telegram", "123456789", account_id, "2026-01-01"),
            )
            db.execute(
                """INSERT INTO payments
                   (id,account_id,plan_id,amount,provider,status,created_at)
                   VALUES (?,?,?,?,?,'paid',?)""",
                ("telegram-payment", account_id, "balance", "25000", "Anorbank", "2026-01-01"),
            )
            db.execute("UPDATE accounts SET balance='25000' WHERE id=?", (account_id,))

        with patch.object(
            zenvio,
            "get_settings",
            return_value={
                "bot_token": "test-token",
                "telegram_webhook_secret": "test-webhook-secret",
            },
        ), patch.object(zenvio, "telegram_bot_send_message") as send_message:
            response = self.client.post(
                "/telegram/webhook",
                json={
                    "update_id": 1001,
                    "message": {
                        "chat": {"id": 123456789, "type": "private"},
                        "from": {"id": 123456789},
                        "text": public_id,
                    },
                },
                headers={"X-Telegram-Bot-Api-Secret-Token": "test-webhook-secret"},
            )
            self.assertEqual(response.status_code, 200)
            self.assertEqual(send_message.call_count, 1)
            reply = send_message.call_args.args[2]
            self.assertIn("Balans: 25 000 so‘m", reply)
            self.assertIn("25 000 so‘m — to‘landi", reply)

            duplicate = self.client.post(
                "/telegram/webhook",
                json={
                    "update_id": 1001,
                    "message": {
                        "chat": {"id": 123456789, "type": "private"},
                        "from": {"id": 123456789},
                        "text": public_id,
                    },
                },
                headers={"X-Telegram-Bot-Api-Secret-Token": "test-webhook-secret"},
            )
            self.assertTrue(duplicate.get_json()["duplicate"])
            self.assertEqual(send_message.call_count, 1)

            unauthorized = self.client.post(
                "/telegram/webhook",
                json={"update_id": 1002, "message": {}},
                headers={"X-Telegram-Bot-Api-Secret-Token": "wrong-secret"},
            )
            self.assertEqual(unauthorized.status_code, 403)

    def test_telegram_start_payload_returns_download_links_for_content_and_episodes(self):
        with zenvio.get_db() as db:
            db.execute(
                """INSERT INTO content
                   (id,type,title,video_url,active)
                   VALUES ('telegram-video','movie','Telegram video','/media/videos/movie.mp4',1)"""
            )
            db.execute(
                """INSERT INTO content
                   (id,type,title,active)
                   VALUES ('telegram-show','anime','Telegram show',1)"""
            )
            db.execute(
                """INSERT INTO episodes
                   (id,content_id,title,video_url)
                   VALUES ('telegram-episode','telegram-show','1-qism','/media/videos/episode.mp4')"""
            )

        settings = {
            "telegram_admin_ids": [],
            "telegram_webhook_base_url": "https://kinoonuz.uz",
        }
        for video_id, expected_url in (
            ("telegram-video", "https://kinoonuz.uz/download-video/content/telegram-video"),
            ("telegram-episode", "https://kinoonuz.uz/download-video/episode/telegram-episode"),
        ):
            reply = zenvio.telegram_bot_message_reply({
                "chat": {"id": 123456789, "type": "private"},
                "from": {"id": 987654321},
                "text": f"/start {video_id}",
            }, settings)
            self.assertEqual(reply[0], 123456789)
            self.assertIn("yuklab olish", reply[1].lower())
            self.assertEqual(
                reply[2]["inline_keyboard"][0][0]["url"],
                expected_url,
            )

    def test_telegram_admin_menu_requires_configured_id_and_exposes_management_actions(self):
        message = {
            "chat": {"id": 123456789, "type": "private"},
            "from": {"id": 123456789},
            "text": "/admin",
        }
        with patch.object(
            zenvio,
            "get_settings",
            return_value={"telegram_admin_ids": ["123456789"]},
        ):
            reply = zenvio.telegram_bot_message_reply(message)
        self.assertEqual(reply[0], 123456789)
        self.assertIn("boshqaruv menyusi", reply[1])
        self.assertTrue(any(
            button["callback_data"] == "admin:catalog"
            for row in reply[2]["inline_keyboard"]
            for button in row
        ))

        message["from"]["id"] = 987654321
        message["chat"]["id"] = 987654321
        with patch.object(zenvio, "get_settings", return_value={"telegram_admin_ids": []}):
            denied = zenvio.telegram_bot_message_reply(message)
        self.assertIn("admin ruxsati", denied[1])

    def test_telegram_admin_can_add_anime_and_validate_video_urls(self):
        settings = {"telegram_admin_ids": ["123456789"]}
        message = {
            "chat": {"id": 123456789, "type": "private"},
            "from": {"id": 123456789},
            "text": "/anime_add Bot orqali qo‘shilgan anime",
        }
        with patch.object(zenvio, "get_settings", return_value=settings), \
                patch.object(zenvio, "save_settings"):
            added = zenvio.telegram_bot_message_reply(message)
            self.assertIn("Anime qo‘shildi", added[1])
            content_id = added[1].split("ID: ", 1)[1]
            with zenvio.get_db() as db:
                saved = db.execute(
                    "SELECT type,title FROM content WHERE id=?",
                    (content_id,),
                ).fetchone()
            self.assertEqual((saved["type"], saved["title"]), ("anime", "Bot orqali qo‘shilgan anime"))

            message["text"] = f"/video_url {content_id} | https://media.example/video.mp4"
            updated = zenvio.telegram_bot_message_reply(message)
            self.assertEqual(updated[1], "Video URL saqlandi.")
            message["text"] = f"/video_url {content_id} | javascript:alert(1)"
            rejected = zenvio.telegram_bot_message_reply(message)
            self.assertIn("HTTPS_VIDEO_URL", rejected[1])

    def test_telegram_admin_delete_confirmation_is_authorized_and_removes_anime(self):
        content_id = "telegram-admin-delete"
        with zenvio.get_db() as db:
            db.execute(
                "INSERT INTO content (id,type,title,active) VALUES (?,'anime',?,1)",
                (content_id, "O‘chiriladigan anime"),
            )
        with patch.object(
            zenvio,
            "get_settings",
            return_value={
                "bot_token": "test-token",
                "telegram_webhook_secret": "test-webhook-secret",
                "telegram_admin_ids": ["123456789"],
            },
        ), patch.object(zenvio, "save_settings"), \
                patch.object(zenvio, "telegram_api_request") as api_request, \
                patch.object(zenvio, "telegram_bot_send_message") as send_message:
            response = self.client.post(
                "/telegram/webhook",
                json={
                    "update_id": 1201,
                    "callback_query": {
                        "id": "callback-1",
                        "from": {"id": 123456789},
                        "message": {"chat": {"id": 123456789, "type": "private"}},
                        "data": f"admin:delconfirm:{content_id}",
                    },
                },
                headers={"X-Telegram-Bot-Api-Secret-Token": "test-webhook-secret"},
            )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(any(
            call.args[1] == "answerCallbackQuery"
            for call in api_request.call_args_list
        ))
        self.assertIn("Anime o‘chirildi", send_message.call_args.args[2])
        with zenvio.get_db() as db:
            self.assertIsNone(db.execute(
                "SELECT id FROM content WHERE id=?",
                (content_id,),
            ).fetchone())

    def test_profile_link_code_connects_telegram_identity(self):
        account_id = self.create_payment_account()
        settings = {
            "bot_token": "test-token",
            "bot_username": "zenvio_test_bot",
            "telegram_webhook_active": True,
            "telegram_webhook_secret": "test-webhook-secret",
        }
        with patch.object(zenvio, "get_settings", return_value=settings):
            link_response = self.client.post("/api/profile/telegram-link-code")
        self.assertEqual(link_response.status_code, 200)
        bot_url = link_response.get_json()["bot_url"]
        start_payload = parse_qs(urlparse(bot_url).query)["start"][0]

        with patch.object(
            zenvio,
            "get_settings",
            return_value=settings,
        ), patch.object(zenvio, "telegram_bot_send_message"):
            linked = self.client.post(
                "/telegram/webhook",
                json={
                    "update_id": 1003,
                    "message": {
                        "chat": {"id": 987654321, "type": "private"},
                        "from": {"id": 987654321},
                        "text": f"/start {start_payload}",
                    },
                },
                headers={"X-Telegram-Bot-Api-Secret-Token": "test-webhook-secret"},
            )
        self.assertEqual(linked.status_code, 200)
        with zenvio.get_db() as db:
            identity = db.execute(
                "SELECT account_id FROM account_identities WHERE provider='Telegram' AND subject='987654321'"
            ).fetchone()
        self.assertEqual(identity["account_id"], account_id)

    def test_admin_configures_telegram_webhook_on_public_https_domain(self):
        with self.client.session_transaction() as browser_session:
            browser_session["admin_authenticated"] = True
        settings = {
            "bot_token": "test-token",
            "telegram_webhook_base_url": "https://kino.example",
        }
        saved = {}

        def capture_settings(updated):
            saved.update(updated)

        with patch.object(zenvio, "get_settings", return_value=settings), \
                patch.object(zenvio, "save_settings", side_effect=capture_settings), \
                patch.object(zenvio, "telegram_api_request", return_value={"ok": True}) as api_request:
            response = self.client.post("/admin/telegram/webhook/setup")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            api_request.call_args.args[1:],
            (
                "setWebhook",
                {
                    "url": "https://kino.example/telegram/webhook",
                    "secret_token": saved["telegram_webhook_secret"],
                    "allowed_updates": ["message", "callback_query"],
                },
            ),
        )

    def test_admin_can_save_multiple_telegram_bots_with_separate_admins(self):
        with self.client.session_transaction() as browser_session:
            browser_session["admin_authenticated"] = True
        saved = {}

        def capture_settings(updated):
            saved.clear()
            saved.update(updated)

        with patch.object(zenvio, "get_settings", return_value={}), \
                patch.object(zenvio, "save_settings", side_effect=capture_settings), \
                patch.dict(os.environ, {"TELEGRAM_BOT_TOKEN": "", "TELEGRAM_BOT_USERNAME": ""}):
            first = self.client.post("/admin/telegram/bots", json={
                "username": "kino_first_bot",
                "token": "first-secret-token",
                "admin_ids": "123456789",
            })
            second = self.client.post("/admin/telegram/bots", json={
                "username": "kino_second_bot",
                "token": "second-secret-token",
                "admin_ids": "987654321",
            })

        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        bots = saved["telegram_bots"]
        self.assertEqual(len(bots), 2)
        self.assertEqual(bots[0]["admin_ids"], ["123456789"])
        self.assertEqual(bots[1]["admin_ids"], ["987654321"])
        self.assertNotIn("first-secret-token", first.get_data(as_text=True))
        self.assertNotIn("second-secret-token", second.get_data(as_text=True))

    def test_multi_bot_webhook_uses_its_own_secret_and_admin_allowlist(self):
        with self.client.session_transaction() as browser_session:
            browser_session["admin_authenticated"] = True
        bot_id = "bot-first"
        settings = {"telegram_bots": [{
            "id": bot_id,
            "username": "kino_first_bot",
            "token": "first-secret-token",
            "admin_ids": ["123456789"],
            "webhook_active": True,
            "webhook_secret": "first-webhook-secret",
        }]}
        with patch.object(zenvio, "get_settings", return_value=settings), \
                patch.object(zenvio, "telegram_bot_send_message") as send_message:
            response = self.client.post(
                f"/telegram/webhook/{bot_id}",
                json={
                    "update_id": 4501,
                    "message": {
                        "chat": {"id": 123456789, "type": "private"},
                        "from": {"id": 123456789},
                        "text": "/admin",
                    },
                },
                headers={"X-Telegram-Bot-Api-Secret-Token": "first-webhook-secret"},
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(send_message.call_args.args[0], "first-secret-token")
        self.assertIn("boshqaruv menyusi", send_message.call_args.args[2].lower())

    def test_multi_bot_webhook_setup_sets_unique_route_and_active_state(self):
        with self.client.session_transaction() as browser_session:
            browser_session["admin_authenticated"] = True
        settings = {
            "telegram_webhook_base_url": "https://kino.example",
            "telegram_bots": [{
                "id": "bot-first",
                "username": "kino_first_bot",
                "token": "first-secret-token",
                "admin_ids": ["123456789"],
                "webhook_active": False,
            }],
        }
        with patch.object(zenvio, "get_settings", return_value=settings), \
                patch.object(zenvio, "save_settings"), \
                patch.object(zenvio, "telegram_api_request", return_value={"ok": True}) as api_request:
            response = self.client.post("/admin/telegram/bots/bot-first/webhook/setup")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["webhook_url"], "https://kino.example/telegram/webhook/bot-first")
        self.assertEqual(api_request.call_args.args[0], "first-secret-token")
        self.assertEqual(api_request.call_args.args[1], "setWebhook")
        self.assertTrue(settings["telegram_bots"][0]["webhook_active"])

    def test_admin_configures_webhook_using_env_token_and_default_site_url(self):
        with self.client.session_transaction() as browser_session:
            browser_session["admin_authenticated"] = True
        settings = {}
        with patch.object(zenvio, "get_settings", return_value=settings), \
                patch.object(zenvio, "save_settings"), \
                patch.object(zenvio, "TELEGRAM_WEBHOOK_BASE_URL", "https://kinoonuz.uz"), \
                patch.dict(os.environ, {"TELEGRAM_BOT_TOKEN": "environment-token"}), \
                patch.object(zenvio, "telegram_api_request", return_value={"ok": True}) as api_request:
            response = self.client.post("/admin/telegram/webhook/setup")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            api_request.call_args.args[0:2],
            ("environment-token", "setWebhook"),
        )
        self.assertEqual(
            api_request.call_args.args[2]["url"],
            "https://kinoonuz.uz/telegram/webhook",
        )
        self.assertEqual(
            api_request.call_args.args[2]["allowed_updates"],
            ["message", "callback_query"],
        )

    def test_id_account_registration_and_login_keep_server_data(self):
        response = self.client.post(
            "/api/auth/account/register",
            json={"password": "valid-password"},
        )
        self.assertEqual(response.status_code, 200)
        public_id = response.get_json()["public_id"]

        with zenvio.get_db() as db:
            db.execute("UPDATE accounts SET balance='42000' WHERE public_id=?", (public_id,))
        self.client.post("/api/logout")

        login = self.client.post(
            "/api/auth/account/login",
            json={"public_id": public_id, "password": "valid-password"},
        )
        self.assertEqual(login.status_code, 200)
        subscription = self.client.get("/api/subscription").get_json()
        self.assertEqual(subscription["public_id"], public_id)
        self.assertEqual(subscription["balance"], 42000)

    def test_password_change_requires_and_checks_current_password(self):
        registration = self.client.post(
            "/api/auth/account/register",
            json={"password": "old-password"},
        )
        self.assertEqual(registration.status_code, 200)
        with zenvio.get_db() as db:
            account = db.execute(
                "SELECT id,password_hash FROM accounts WHERE public_id=?",
                (registration.get_json()["public_id"],),
            ).fetchone()
        original_hash = account["password_hash"]

        missing = self.client.post(
            "/api/profile/password",
            json={"current_password": "", "new_password": "new-password"},
        )
        self.assertEqual(missing.status_code, 400)

        rejected = self.client.post(
            "/api/profile/password",
            json={"current_password": "wrong-password", "new_password": "new-password"},
        )
        self.assertEqual(rejected.status_code, 401)
        with zenvio.get_db() as db:
            current_hash = db.execute(
                "SELECT password_hash FROM accounts WHERE id=?",
                (account["id"],),
            ).fetchone()["password_hash"]
        self.assertEqual(current_hash, original_hash)
        self.assertTrue(zenvio.verify_password("old-password", current_hash))

        updated = self.client.post(
            "/api/profile/password",
            json={"current_password": "old-password", "new_password": "new-password"},
        )
        self.assertEqual(updated.status_code, 200)
        with zenvio.get_db() as db:
            new_hash = db.execute(
                "SELECT password_hash FROM accounts WHERE id=?",
                (account["id"],),
            ).fetchone()["password_hash"]
        self.assertTrue(zenvio.verify_password("new-password", new_hash))

    def test_unknown_id_is_reported_as_unregistered(self):
        response = self.client.post(
            "/api/auth/account/login",
            json={"public_id": "7654321", "password": "password"},
        )
        self.assertEqual(response.status_code, 404)
        self.assertFalse(response.get_json()["registered"])

    def test_google_sign_in_requests_account_selection_and_consent(self):
        with patch.dict(os.environ, {
            "GOOGLE_CLIENT_ID": "test-client-id",
            "GOOGLE_CLIENT_SECRET": "test-client-secret",
            "GOOGLE_REDIRECT_URI": "http://127.0.0.1:5000/auth/google/callback",
        }):
            response = self.client.get("/auth/google")
        self.assertEqual(response.status_code, 302)
        query = parse_qs(urlparse(response.location).query)
        self.assertEqual(query["prompt"], ["select_account consent"])
        self.assertEqual(
            query["redirect_uri"],
            ["http://127.0.0.1:5000/auth/google/callback"],
        )

    def test_apple_client_secret_accepts_private_key_from_environment(self):
        private_key = "private-key-line-1\\nprivate-key-line-2"
        with patch.dict(os.environ, {
            "APPLE_SERVICE_ID": "test-service-id",
            "APPLE_TEAM_ID": "test-team-id",
            "APPLE_KEY_ID": "test-key-id",
            "APPLE_PRIVATE_KEY": private_key,
        }), patch.object(zenvio.jwt, "encode", return_value="client-secret") as encode:
            result = zenvio.create_apple_client_secret()

        self.assertEqual(result, "client-secret")
        self.assertEqual(
            encode.call_args.args[1],
            "private-key-line-1\nprivate-key-line-2",
        )

    def test_movie_language_is_saved_for_homepage_shelves(self):
        with self.client.session_transaction() as browser_session:
            browser_session["admin_authenticated"] = True
        response = self.client.post(
            "/admin/content",
            json={
                "type": "movie",
                "title": "Turk kino",
                "movie_language": "tr",
                "summary": "Qisqacha tavsif",
                "year": "2026",
                "active": 1,
                "sort_order": 0,
            },
        )
        self.assertEqual(response.status_code, 200)
        with zenvio.get_db() as db:
            row = db.execute(
                "SELECT language,summary FROM content WHERE id=?",
                (response.get_json()["id"],),
            ).fetchone()
        self.assertEqual(row["language"], "tr")
        self.assertEqual(row["summary"], "Qisqacha tavsif")
        self.assertEqual(zenvio.movie_language_code("English"), "en")
        self.assertEqual(zenvio.movie_language_code("Qozoqcha"), "kk")
        serial_response = self.client.post(
            "/admin/content",
            json={
                "type": "serial",
                "title": "O‘zbek seriali",
                "language": "uz",
                "active": 1,
                "sort_order": 0,
            },
        )
        self.assertEqual(serial_response.status_code, 200)
        with zenvio.get_db() as db:
            serial = db.execute(
                "SELECT language FROM content WHERE id=?",
                (serial_response.get_json()["id"],),
            ).fetchone()
        self.assertEqual(serial["language"], "uz")

    def test_content_entry_fields_are_visible_before_optional_details(self):
        with self.client.session_transaction() as browser_session:
            browser_session["admin_authenticated"] = True

        response = self.client.get("/admin")

        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        optional_details_start = html.index('<details class="content-detail-fields">')
        for field in (
            "language",
            "country",
            "duration",
            "kp_rating",
            "imdb_rating",
            "kinochilar_rating",
            "director",
            "cast",
        ):
            field_position = html.index(f'name="{field}"')
            self.assertLess(field_position, optional_details_start)

    def test_new_catalog_content_gets_date_and_edits_keep_original_date(self):
        with self.client.session_transaction() as browser_session:
            browser_session["admin_authenticated"] = True
        response = self.client.post("/admin/content", json={
            "type": "movie",
            "title": "Yangi kino",
            "active": 1,
        })
        self.assertEqual(response.status_code, 200)
        content_id = response.get_json()["id"]
        with zenvio.get_db() as db:
            original_date = db.execute(
                "SELECT created_at FROM content WHERE id=?",
                (content_id,),
            ).fetchone()["created_at"]
        self.assertTrue(original_date)
        response = self.client.post("/admin/content", json={
            "id": content_id,
            "type": "movie",
            "title": "Yangilangan kino",
            "active": 1,
        })
        self.assertEqual(response.status_code, 200)
        with zenvio.get_db() as db:
            saved = db.execute(
                "SELECT title,created_at FROM content WHERE id=?",
                (content_id,),
            ).fetchone()
        self.assertEqual(saved["title"], "Yangilangan kino")
        self.assertEqual(saved["created_at"], original_date)

    def test_content_age_rating_is_saved_and_validated(self):
        with self.client.session_transaction() as browser_session:
            browser_session["admin_authenticated"] = True
        response = self.client.post("/admin/content", json={
            "type": "anime",
            "title": "Yosh bo‘yicha anime",
            "min_age": 16,
            "active": 1,
        })
        self.assertEqual(response.status_code, 200)
        with zenvio.get_db() as db:
            saved_age = db.execute(
                "SELECT min_age FROM content WHERE id=?",
                (response.get_json()["id"],),
            ).fetchone()["min_age"]
        self.assertEqual(saved_age, 16)

        invalid = self.client.post("/admin/content", json={
            "type": "movie",
            "title": "Noto‘g‘ri yosh",
            "min_age": 15,
            "active": 1,
        })
        self.assertEqual(invalid.status_code, 400)

    def test_uploaded_anime_is_persisted_and_gets_direct_download(self):
        with self.client.session_transaction() as browser_session:
            browser_session["admin_authenticated"] = True
        response = self.client.post("/admin/content", json={
            "type": "anime",
            "title": "Saqlanuvchi anime",
            "year": "2026",
            "video_url": "/media/videos/anime-test.mp4",
            "active": 1,
        })
        self.assertEqual(response.status_code, 200)
        content_id = response.get_json()["id"]
        with zenvio.get_db() as db:
            saved = db.execute(
                "SELECT type,title,active,video_url,download_url FROM content WHERE id=?",
                (content_id,),
            ).fetchone()
        self.assertEqual(saved["type"], "anime")
        self.assertEqual(saved["title"], "Saqlanuvchi anime")
        self.assertEqual(saved["active"], 1)
        self.assertEqual(saved["video_url"], "/media/videos/anime-test.mp4")
        self.assertEqual(saved["download_url"], "/media/videos/anime-test.mp4")

        home = self.client.get("/")
        self.assertEqual(home.status_code, 200)
        self.assertIn("Saqlanuvchi anime", home.get_data(as_text=True))

    def test_r2_video_download_streams_as_attachment(self):
        public_url = "https://media.example.com/content/videos/download-test.mp4"
        with zenvio.get_db() as db:
            db.execute("""
                CREATE TABLE r2_media_objects (
                    path TEXT PRIMARY KEY,
                    storage_key TEXT NOT NULL UNIQUE,
                    public_url TEXT NOT NULL UNIQUE,
                    content_type TEXT NOT NULL,
                    byte_size INTEGER NOT NULL
                )
            """)
            db.execute(
                "INSERT INTO content (id,type,title,video_url) VALUES (?,?,?,?)",
                ("r2-download", "movie", "Download video", public_url),
            )
            db.execute(
                """INSERT INTO r2_media_objects
                   (path,storage_key,public_url,content_type,byte_size)
                   VALUES (?,?,?,?,?)""",
                (
                    "content/videos/download-test.mp4",
                    "content/videos/download-test.mp4",
                    public_url,
                    "video/mp4",
                    5,
                ),
            )

        body = Mock()
        body.iter_chunks.return_value = [b"video"]
        cloud_client = Mock()
        cloud_client.get_object.return_value = {
            "Body": body,
            "ContentType": "video/mp4",
            "ContentLength": 5,
        }
        with (
            patch.object(zenvio, "R2_PUBLIC_URL", "https://media.example.com"),
            patch.object(zenvio, "R2_BUCKET_NAME", "test-bucket"),
            patch.object(zenvio, "r2_client", return_value=cloud_client),
        ):
            response = self.client.get(
                "/download-video/content/r2-download",
                buffered=True,
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, b"video")
        self.assertTrue(response.headers["Content-Disposition"].startswith("attachment;"))
        self.assertEqual(response.headers["X-KINOON-Download"], "attachment")
        cloud_client.get_object.assert_called_once_with(
            Bucket="test-bucket",
            Key="content/videos/download-test.mp4",
        )

    def test_content_detail_metadata_is_saved_and_updated(self):
        with self.client.session_transaction() as browser_session:
            browser_session["admin_authenticated"] = True
        response = self.client.post("/admin/content", json={
            "type": "movie",
            "title": "Batafsil kino",
            "original_title": "Original title",
            "russian_title": "Русское название",
            "country": "O‘zbekiston",
            "release_date": "2025-11-07",
            "world_premiere": "2025-10-25",
            "duration": "2 soat",
            "kp_rating": "8.1",
            "imdb_rating": "7.9",
            "kinochilar_rating": "9.5",
            "director": "Rejissyor",
            "writer": "Ssenariy muallifi",
            "producer": "Prodyuser",
            "operator": "Operator",
            "editor": "Montajchi",
            "cast": "Birinchi aktyor\nIkkinchi aktyor",
            "screenshots": "https://example.com/still-1.jpg\n\nhttps://example.com/still-2.jpg",
            "backdrop": "https://example.com/backdrop.jpg",
            "download_url": "https://example.com/video.mp4",
            "telegram_download_url": "https://t.me/KINOON_Bot?start=video-1",
            "google_play_url": "https://play.google.com/store/apps/details?id=example.kinoon",
            "app_store_url": "https://apps.apple.com/app/kinoon/id123456",
            "active": 1,
        })
        self.assertEqual(response.status_code, 200)
        content_id = response.get_json()["id"]
        with zenvio.get_db() as db:
            saved = db.execute(
                'SELECT original_title,russian_title,country,release_date,world_premiere,duration,kp_rating,imdb_rating,kinochilar_rating,director,writer,producer,operator,editor,"cast",screenshots,backdrop,download_url,telegram_download_url,google_play_url,app_store_url FROM content WHERE id=?',
                (content_id,),
            ).fetchone()
        self.assertEqual(saved["original_title"], "Original title")
        self.assertEqual(saved["russian_title"], "Русское название")
        self.assertEqual(saved["country"], "O‘zbekiston")
        self.assertEqual(saved["release_date"], "2025-11-07")
        self.assertEqual(saved["world_premiere"], "2025-10-25")
        self.assertEqual(saved["kp_rating"], "8.1")
        self.assertEqual(saved["kinochilar_rating"], "9.5")
        self.assertEqual(saved["cast"], "Birinchi aktyor\nIkkinchi aktyor")
        self.assertEqual(
            saved["screenshots"],
            "https://example.com/still-1.jpg\nhttps://example.com/still-2.jpg",
        )
        self.assertEqual(saved["backdrop"], "https://example.com/backdrop.jpg")
        self.assertEqual(saved["download_url"], "https://example.com/video.mp4")
        self.assertEqual(saved["telegram_download_url"], "https://t.me/KINOON_Bot?start=video-1")
        self.assertEqual(
            saved["google_play_url"],
            "https://play.google.com/store/apps/details?id=example.kinoon",
        )
        self.assertEqual(saved["app_store_url"], "https://apps.apple.com/app/kinoon/id123456")

        updated = self.client.post("/admin/content", json={
            "id": content_id,
            "type": "movie",
            "title": "Yangilangan batafsil kino",
            "director": "Yangi rejissyor",
            "cast": "Uchinchi aktyor",
            "active": 1,
        })
        self.assertEqual(updated.status_code, 200)
        with zenvio.get_db() as db:
            changed = db.execute(
                'SELECT title,director,"cast" FROM content WHERE id=?',
                (content_id,),
            ).fetchone()
        self.assertEqual(changed["title"], "Yangilangan batafsil kino")
        self.assertEqual(changed["director"], "Yangi rejissyor")
        self.assertEqual(changed["cast"], "Uchinchi aktyor")

        fifteen_screenshots = "\n".join(
            f"https://example.com/still-{index}.jpg"
            for index in range(15)
        )
        exact_limit = self.client.post("/admin/content", json={
            "type": "serial",
            "title": "15 lavhali serial",
            "screenshots": fifteen_screenshots,
            "active": 1,
        })
        self.assertEqual(exact_limit.status_code, 200)
        with zenvio.get_db() as db:
            saved_stills = db.execute(
                "SELECT screenshots FROM content WHERE id=?",
                (exact_limit.get_json()["id"],),
            ).fetchone()["screenshots"].splitlines()
        self.assertEqual(len(saved_stills), 15)

        too_many_screenshots = self.client.post("/admin/content", json={
            "type": "serial",
            "title": "Screenshot limiti",
            "screenshots": "\n".join(
                f"https://example.com/still-{index}.jpg"
                for index in range(16)
            ),
            "active": 1,
        })
        self.assertEqual(too_many_screenshots.status_code, 400)

    def test_video_comments_are_publicly_posted_and_listed_for_the_content(self):
        with zenvio.get_db() as db:
            db.execute(
                "INSERT INTO content (id,type,title,active) VALUES ('comment-movie','movie','Izohli kino',1)"
            )
        response = self.client.post("/api/comments", json={
            "content_id": "comment-movie",
            "video_id": "comment-video",
            "text": "Yaxshi kino",
        })
        self.assertEqual(response.status_code, 200)
        public_response = zenvio.app.test_client().get(
            "/api/comments?content_id=comment-movie&video_id=comment-video"
        )
        self.assertIn("no-store", public_response.headers["Cache-Control"])
        comments = public_response.get_json()["comments"]
        self.assertEqual([comment["text"] for comment in comments], ["Yaxshi kino"])

    def test_comments_support_one_level_replies_for_the_same_video(self):
        with zenvio.get_db() as db:
            db.execute(
                "INSERT INTO content (id,type,title,active) VALUES ('thread-movie','movie','Javoblar',1)"
            )
        root_response = self.client.post("/api/comments", json={
            "content_id": "thread-movie",
            "video_id": "thread-video",
            "text": "Asosiy izoh",
        })
        self.assertEqual(root_response.status_code, 200)
        root = self.client.get(
            "/api/comments?content_id=thread-movie&video_id=thread-video"
        ).get_json()["comments"][0]
        self.assertIsNone(root["parent_id"])

        reply_response = self.client.post("/api/comments", json={
            "content_id": "thread-movie",
            "video_id": "thread-video",
            "parent_id": root["id"],
            "text": "Javob izohi",
        })
        self.assertEqual(reply_response.status_code, 200)
        comments = self.client.get(
            "/api/comments?content_id=thread-movie&video_id=thread-video"
        ).get_json()["comments"]
        reply = next(comment for comment in comments if comment["text"] == "Javob izohi")
        self.assertEqual(reply["parent_id"], root["id"])

        nested_reply = self.client.post("/api/comments", json={
            "content_id": "thread-movie",
            "video_id": "thread-video",
            "parent_id": reply["id"],
            "text": "Chuqur javob",
        })
        wrong_video_reply = self.client.post("/api/comments", json={
            "content_id": "thread-movie",
            "video_id": "other-video",
            "parent_id": root["id"],
            "text": "Boshqa videodagi javob",
        })
        self.assertEqual(nested_reply.status_code, 400)
        self.assertEqual(wrong_video_reply.status_code, 404)

    def test_comment_reactions_toggle_and_are_unique_per_visitor(self):
        with zenvio.get_db() as db:
            db.execute(
                "INSERT INTO content (id,type,title,active) VALUES ('reaction-movie','movie','Reaksiyalar',1)"
            )
        self.client.post("/api/comments", json={
            "content_id": "reaction-movie",
            "video_id": "reaction-video",
            "text": "Baho beriladigan izoh",
        })
        comment = self.client.get(
            "/api/comments?content_id=reaction-movie&video_id=reaction-video"
        ).get_json()["comments"][0]
        reaction_url = f"/api/comments/{comment['id']}/reaction"

        liked = self.client.post(reaction_url, json={"reaction": "good"}).get_json()
        self.assertEqual((liked["selected"], liked["good"], liked["bad"]), ("good", 1, 0))
        switched = self.client.post(reaction_url, json={"reaction": "bad"}).get_json()
        self.assertEqual((switched["selected"], switched["good"], switched["bad"]), ("bad", 0, 1))
        removed = self.client.post(reaction_url, json={"reaction": "bad"}).get_json()
        self.assertEqual((removed["selected"], removed["good"], removed["bad"]), ("", 0, 0))

        invalid = self.client.post(reaction_url, json={"reaction": "other"})
        missing = self.client.post("/api/comments/missing/reaction", json={"reaction": "good"})
        self.assertEqual(invalid.status_code, 400)
        self.assertEqual(missing.status_code, 404)

    def test_video_comments_include_registered_commenter_profile_for_everyone(self):
        picture_url = "https://lh3.googleusercontent.com/a/commenter-profile"
        with zenvio.get_db() as db:
            db.execute(
                "INSERT INTO content (id,type,title,active) VALUES ('profile-comment-movie','movie','Profil izohli kino',1)"
            )
            db.execute(
                """INSERT INTO accounts
                   (id,public_id,provider,subscription_status,created_at,display_name,avatar)
                   VALUES (?,?,?,?,?,?,?)""",
                (
                    "profile-comment-account",
                    "1234567",
                    "Google",
                    "trial",
                    "2027-01-02T00:00:00",
                    "Google User",
                    picture_url,
                ),
            )
        with self.client.session_transaction() as browser_session:
            browser_session["authenticated"] = True
            browser_session["account_id"] = "profile-comment-account"
            browser_session["provider"] = "Google"
        response = self.client.post("/api/comments", json={
            "content_id": "profile-comment-movie",
            "video_id": "profile-comment-movie",
            "text": "Profil rasmi bilan izoh",
        })
        self.assertEqual(response.status_code, 200)

        public_response = zenvio.app.test_client().get(
            "/api/comments?content_id=profile-comment-movie&video_id=profile-comment-movie"
        )
        self.assertEqual(public_response.status_code, 200)
        comment = public_response.get_json()["comments"][0]
        self.assertEqual(comment["display_name"], "Google User")
        self.assertEqual(comment["public_id"], "1234567")
        self.assertEqual(comment["avatar"], picture_url)

    def test_guest_comment_follows_new_account_and_saved_full_name(self):
        with zenvio.get_db() as db:
            db.execute(
                "INSERT INTO content (id,type,title,active) VALUES ('claim-comment-movie','movie','Izoh egasini aniqlash',1)"
            )
        guest_comment = self.client.post("/api/comments", json={
            "content_id": "claim-comment-movie",
            "video_id": "claim-comment-movie",
            "text": "Ro‘yxatdan oldingi izoh",
        })
        self.assertEqual(guest_comment.status_code, 200)

        registration = self.client.post(
            "/api/auth/account/register",
            json={"password": "valid-password"},
        )
        self.assertEqual(registration.status_code, 200)
        subscription = self.client.get("/api/subscription").get_json()
        self.assertEqual(subscription["display_name"], "")
        missing_last_name = self.client.post("/api/profile/update", json={
            "first_name": "Hasanboy",
            "last_name": "",
        })
        self.assertEqual(missing_last_name.status_code, 400)
        profile_update = self.client.post("/api/profile/update", json={
            "first_name": "Hasanboy",
            "last_name": "Mamadov",
        })
        self.assertEqual(profile_update.status_code, 200)
        self.assertEqual(profile_update.get_json()["display_name"], "Hasanboy Mamadov")

        owner_comments = self.client.get(
            "/api/comments?content_id=claim-comment-movie&video_id=claim-comment-movie"
        ).get_json()["comments"]
        self.assertEqual(owner_comments[0]["display_name"], "Hasanboy Mamadov")
        self.assertTrue(owner_comments[0]["is_mine"])

        public_comments = zenvio.app.test_client().get(
            "/api/comments?content_id=claim-comment-movie&video_id=claim-comment-movie"
        ).get_json()["comments"]
        self.assertEqual(public_comments[0]["display_name"], "Hasanboy Mamadov")
        self.assertFalse(public_comments[0]["is_mine"])
        self.assertEqual(
            self.client.delete(f"/api/comments/{owner_comments[0]['id']}").status_code,
            200,
        )

    def test_comment_author_can_delete_their_comment_but_other_users_cannot(self):
        with zenvio.get_db() as db:
            db.execute(
                "INSERT INTO content (id,type,title,active) VALUES ('delete-comment-movie','movie','Izohni o‘chirish',1)"
            )
        with self.client.session_transaction() as browser_session:
            browser_session["authenticated"] = True
            browser_session["account_id"] = "comment-owner"
        response = self.client.post("/api/comments", json={
            "content_id": "delete-comment-movie",
            "video_id": "delete-comment-movie",
            "text": "Muallif o‘chira oladigan izoh",
        })
        self.assertEqual(response.status_code, 200)
        owner_list = self.client.get(
            "/api/comments?content_id=delete-comment-movie&video_id=delete-comment-movie"
        ).get_json()["comments"]
        self.assertTrue(owner_list[0]["is_mine"])
        comment_id = owner_list[0]["id"]

        other_client = zenvio.app.test_client()
        with other_client.session_transaction() as browser_session:
            browser_session["authenticated"] = True
            browser_session["account_id"] = "different-user"
        denied = other_client.delete(f"/api/comments/{comment_id}")
        self.assertEqual(denied.status_code, 404)

        deleted = self.client.delete(f"/api/comments/{comment_id}")
        self.assertEqual(deleted.status_code, 200)
        remaining = other_client.get(
            "/api/comments?content_id=delete-comment-movie&video_id=delete-comment-movie"
        ).get_json()["comments"]
        self.assertEqual(remaining, [])

        guest_client = zenvio.app.test_client()
        guest_response = guest_client.post("/api/comments", json={
            "content_id": "delete-comment-movie",
            "video_id": "guest-comment-video",
            "text": "Mehmon izohi",
        })
        self.assertEqual(guest_response.status_code, 200)
        guest_list = guest_client.get(
            "/api/comments?content_id=delete-comment-movie&video_id=guest-comment-video"
        ).get_json()["comments"]
        self.assertTrue(guest_list[0]["is_mine"])
        self.assertEqual(
            guest_client.delete(f"/api/comments/{guest_list[0]['id']}").status_code,
            200,
        )

    def test_star_rating_is_unique_per_guest_and_can_be_updated(self):
        with zenvio.get_db() as db:
            db.execute(
                "INSERT INTO content (id,type,title,active) VALUES ('rated-movie','movie','Baholangan kino',1)"
            )
        first = self.client.post("/api/ratings", json={
            "content_id": "rated-movie",
            "rating": 5,
        })
        updated = self.client.post("/api/ratings", json={
            "content_id": "rated-movie",
            "rating": 3,
        })
        invalid = self.client.post("/api/ratings", json={
            "content_id": "rated-movie",
            "rating": 6,
        })
        status = self.client.get("/api/ratings?content_id=rated-movie").get_json()

        self.assertEqual(first.status_code, 200)
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(invalid.status_code, 400)
        self.assertEqual(status["rating_count"], 1)
        self.assertEqual(status["rating_average"], 3)
        self.assertEqual(status["selected"], 3)

    def test_shorts_are_admin_managed_and_validate_clip_duration(self):
        with zenvio.get_db() as db:
            db.execute(
                "INSERT INTO content (id,type,title,video_url,active) VALUES ('short-movie','movie','Short kino','https://example.com/movie.mp4',1)"
            )
        forbidden = self.client.post("/admin/shorts", json={
            "content_id": "short-movie",
            "start_seconds": 10,
            "end_seconds": 25,
        })
        with self.client.session_transaction() as browser_session:
            browser_session["admin_authenticated"] = True
        invalid = self.client.post("/admin/shorts", json={
            "content_id": "short-movie",
            "start_seconds": 10,
            "end_seconds": 200,
        })
        saved = self.client.post("/admin/shorts", json={
            "content_id": "short-movie",
            "start_seconds": 10,
            "end_seconds": 25,
        })
        clips = self.client.get("/api/shorts").get_json()["shorts"]

        self.assertEqual(forbidden.status_code, 403)
        self.assertEqual(invalid.status_code, 400)
        self.assertEqual(saved.status_code, 200)
        self.assertEqual(len(clips), 1)
        self.assertEqual((clips[0]["start_seconds"], clips[0]["end_seconds"]), (10, 25))

    def test_actor_directory_includes_unique_names_for_every_region(self):
        actor_groups = json.loads(
            (Path(__file__).resolve().parents[1] / "static" / "actors.json").read_text(
                encoding="utf-8"
            )
        )
        names = [name for group in actor_groups for name in group["names"]]
        self.assertEqual(len(actor_groups), 10)
        self.assertEqual(len(names), 309)
        self.assertEqual(len({name.casefold() for name in names}), len(names))
        self.assertEqual(
            {group["region"]: len(group["names"]) for group in actor_groups},
            {
                "AQSh va Hollywood": 60,
                "Turkiya": 35,
                "Janubiy Koreya": 35,
                "Hindiston": 45,
                "Xitoy va Gonkong": 25,
                "Yaponiya": 18,
                "Fransiya va Yevropa": 31,
                "Rossiya": 20,
                "O‘zbekiston": 20,
                "Arab davlatlari va Eron": 20,
            },
        )
        self.assertIn("Leonardo DiCaprio", names)
        self.assertIn("Burak Özçivit", names)
        self.assertIn("Lee Min-ho", names)
        self.assertIn("Rayhon Gʻaniyeva", names)
        self.assertIn("Elnaz Shakerdoost", names)

        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn('data-view="actors"', html)
        self.assertNotIn('data-section="actors"', html)
        self.assertNotIn('data-mobile-menu-section="actors"', html)
        sidebar = re.search(r'<nav class="desktop-sidebar-nav">(.*?)</nav>', html, re.S)
        self.assertIsNotNone(sidebar)
        self.assertNotIn("Turk kinolari", sidebar.group(1))
        self.assertNotIn("KINOON AI", sidebar.group(1))
        self.assertNotIn("Aktyorlar", sidebar.group(1))
        self.assertNotIn(
            '<button type="button" data-open-ai><span aria-hidden="true">✧</span>KINOON AI</button>',
            html,
        )

    def test_homepage_carousel_prioritizes_featured_movie_serial_and_anime(self):
        rows = [
            ("movie-uz", "movie", "O‘zbek kino", "uz", 1),
            ("serial-tr", "serial", "Turk serial", "", 1),
            ("anime-jp", "anime", "Anime", "", 1),
            ("inactive-movie", "movie", "Nofaol kino", "ru", 0),
        ]
        with zenvio.get_db() as db:
            db.executemany(
                """INSERT INTO content (id,type,title,language,active,sort_order)
                   VALUES (?,?,?,?,?,0)""",
                rows,
            )
            db.executemany(
                "INSERT INTO views (id,content_id,viewed_at) VALUES (?,?,?)",
                [
                    ("anime-view-1", "anime-jp", "2026-11-29T10:00:00"),
                    ("anime-view-2", "anime-jp", "2026-11-29T10:01:00"),
                    ("movie-view-1", "movie-uz", "2026-11-29T10:02:00"),
                ],
            )
        settings = {
            "featured_content_ids": ["serial-tr"],
            "carousel_interval_seconds": 10,
            "telegram_link": "",
            "bot_username": "",
            "bot_token": "",
        }
        with patch.object(zenvio, "get_settings", return_value=settings):
            response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertNotIn("home-category-grid", html)
        carousel_json = re.search(
            r'<script id="premiereData" type="application/json">(.*?)</script>',
            html,
        )
        self.assertIsNotNone(carousel_json)
        carousel_items = json.loads(carousel_json.group(1))
        self.assertEqual(
            [item["id"] for item in carousel_items],
            ["serial-tr", "anime-jp", "movie-uz"],
        )
        self.assertIn('data-carousel-interval="10"', html)
        search_json = re.search(
            r'<script id="searchData" type="application/json">(.*?)</script>',
            html,
        )
        self.assertIsNotNone(search_json)
        search_items = json.loads(search_json.group(1))
        self.assertEqual(
            {item["id"] for item in search_items},
            {"movie-uz", "serial-tr", "anime-jp"},
        )
        self.assertNotIn('id="catalogLanguageFilters"', html)
        for sidebar_filter in (
            'data-section="catalog" data-language="en"',
            'data-section="serials" data-language="uz"',
            'data-section="serials" data-language="tr"',
            'data-section="serials" data-language="kk"',
            'data-section="serials" data-language="ru"',
        ):
            self.assertIn(sidebar_filter, html)
        self.assertIn('Animelar', html)
        self.assertIn('id="catalogBrowseGrid"', html)
        self.assertIn('id="catalogSearch"', html)
        self.assertIn('data-view="search"', html)
        self.assertIn('id="serialBrowseGrid"', html)
        self.assertIn('id="animeBrowseGrid"', html)

    def test_premiere_selection_accepts_active_movies_serials_and_anime(self):
        with self.client.session_transaction() as browser_session:
            browser_session["admin_authenticated"] = True
        with zenvio.get_db() as db:
            db.executemany(
                "INSERT INTO content (id,type,title,active) VALUES (?,?,?,1)",
                [
                    ("premiere-movie", "movie", "Kino"),
                    ("premiere-anime", "anime", "Anime"),
                    ("premiere-serial", "serial", "Serial"),
                ],
            )
        with patch.object(zenvio, "get_settings", return_value={}), patch.object(
            zenvio, "save_settings"
        ) as save_settings:
            response = self.client.post(
                "/admin/homepage/premieres",
                json={"content_ids": ["premiere-movie", "premiere-anime", "premiere-serial"]},
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["count"], 3)
        save_settings.assert_called_once_with({
            "featured_content_ids": ["premiere-movie", "premiere-anime", "premiere-serial"],
        })

    def test_guest_can_browse_without_auth_modal_and_register_from_profile_icon(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn('id="authModal" data-auth-error="" hidden', html)
        self.assertIn('aria-label="Kirish yoki ro‘yxatdan o‘tish"', html)
        self.assertIn('id="registerFromWelcome"', html)
        self.assertIn('id="introScreen"', html)
        self.assertIn('class="intro-wordmark">KINOON</div>', html)
        self.assertIn('id="skipIntro"', html)
        self.assertIn('id="createdFirstName"', html)
        self.assertIn('id="createdLastName"', html)
        self.assertIn('id="profileFirstNameInput"', html)
        self.assertIn('id="profileLastNameInput"', html)

    def test_guest_view_is_recorded_without_account_watch_history(self):
        with zenvio.get_db() as db:
            db.execute(
                "INSERT INTO content (id,type,title) VALUES (?,?,?)",
                ("guest-movie", "movie", "Guest movie"),
            )
        response = self.client.post("/api/view", json={"content_id": "guest-movie"})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.get_json()["ok"])
        with zenvio.get_db() as db:
            view = db.execute(
                "SELECT account_id,content_id FROM views ORDER BY viewed_at DESC LIMIT 1"
            ).fetchone()
            history_count = db.execute(
                "SELECT COUNT(*) FROM watch_history"
            ).fetchone()[0]
        self.assertIsNone(view["account_id"])
        self.assertEqual(view["content_id"], "guest-movie")
        self.assertEqual(history_count, 0)

    def test_guest_watch_history_syncs_to_signed_in_account(self):
        unauthorized = self.client.post(
            "/api/profile/sync-watch-history",
            json={"history": [{"content_id": "guest-movie", "viewed_at": "2026-12-07T10:00:00Z"}]},
        )
        self.assertEqual(unauthorized.status_code, 401)

        self.create_payment_account()
        with zenvio.get_db() as db:
            db.execute(
                "INSERT INTO content (id,type,title) VALUES (?,?,?)",
                ("guest-movie", "movie", "Guest movie"),
            )

        history = [
            {"content_id": "guest-movie", "viewed_at": "2026-12-07T10:00:00Z"},
            {"channel_name": "Legacy TV", "viewed_at": "2026-12-07T10:00:00Z"},
        ]
        response = self.client.post(
            "/api/profile/sync-watch-history",
            json={"history": history},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["imported"], 1)

        duplicate = self.client.post(
            "/api/profile/sync-watch-history",
            json={"history": history},
        )
        self.assertEqual(duplicate.status_code, 200)
        self.assertEqual(duplicate.get_json()["imported"], 0)

        profile = self.client.get("/api/profile").get_json()
        self.assertEqual(profile["history"][0]["title"], "Guest movie")

    def test_telegram_login_verification_endpoint_is_removed(self):
        response = self.client.post("/api/auth/telegram/verify", json={})
        self.assertEqual(response.status_code, 404)


if __name__ == "__main__":
    unittest.main()
