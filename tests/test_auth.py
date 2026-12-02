import hashlib
import hmac
import io
import json
import os
import re
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, quote, urlparse

import main as zenvio


class AuthenticationTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.original_db_file = zenvio.DB_FILE
        zenvio.DB_FILE = Path(self.temp_dir.name) / "test.db"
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
                    quality TEXT DEFAULT '4K',
                    active INTEGER DEFAULT 1,
                    sort_order INTEGER DEFAULT 0
                );
                CREATE TABLE episodes (
                    id TEXT PRIMARY KEY,
                    content_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    season INTEGER DEFAULT 1,
                    episode_number INTEGER DEFAULT 1,
                    video_url TEXT,
                    sort_order INTEGER DEFAULT 0
                );
                CREATE TABLE views (
                    id TEXT PRIMARY KEY,
                    account_id TEXT,
                    content_id TEXT,
                    channel_name TEXT,
                    viewed_at TEXT
                );
                CREATE TABLE watch_history (
                    id TEXT PRIMARY KEY,
                    account_id TEXT NOT NULL,
                    content_id TEXT,
                    channel_name TEXT,
                    viewed_at TEXT NOT NULL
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
            """)
        zenvio.ensure_account_columns()
        zenvio.app.config["TESTING"] = True
        self.client = zenvio.app.test_client()

    def tearDown(self):
        zenvio.DB_FILE = self.original_db_file
        self.temp_dir.cleanup()

    def test_search_console_sitemap_and_robots_are_available(self):
        robots = self.client.get("/robots.txt")
        sitemap = self.client.get("/sitemap.xml")

        self.assertEqual(robots.status_code, 200)
        self.assertIn("Sitemap: https://kinoon.uz/sitemap.xml", robots.get_data(as_text=True))
        self.assertEqual(sitemap.status_code, 200)
        self.assertIn("<loc>https://kinoon.uz/</loc>", sitemap.get_data(as_text=True))

    def test_google_site_verification_file_is_served_at_root(self):
        response = self.client.get("/google2454a9a8a8be55ce.html")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.get_data(as_text=True).strip(),
            "google-site-verification: google2454a9a8a8be55ce.html",
        )
        response.close()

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
        self.assertIn("<title>KINOON — Kino va seriallar</title>", page)
        self.assertIn('class="brand-mark"', page)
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

    def test_admin_channel_list_is_paginated_and_not_rendered_in_full(self):
        with zenvio.get_db() as db:
            for index in range(55):
                db.execute(
                    """INSERT INTO content
                       (id,type,title,language,video_url,active,sort_order)
                       VALUES (?,?,?,?,?,?,?)""",
                    (
                        f"tv-{index}", "tv", f"Test channel {index:02d}", "uz",
                        f"https://stream.example/{index}.m3u8", 1, index,
                    ),
                )
            db.execute("""
                CREATE TABLE comments (
                    id TEXT PRIMARY KEY,
                    content_id TEXT,
                    text TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
            """)
        with self.client.session_transaction() as browser_session:
            browser_session["admin_authenticated"] = True

        page = self.client.get("/admin")
        first_page = self.client.get("/admin/channels/managed?lang=uz&page=1")
        second_page = self.client.get("/admin/channels/managed?lang=uz&page=2")

        self.assertEqual(page.status_code, 200)
        self.assertLess(len(page.data), 500_000)
        self.assertNotIn(b"Test channel 00", page.data)
        self.assertEqual(first_page.get_json()["total"], 55)
        self.assertEqual(len(first_page.get_json()["channels"]), 50)
        self.assertEqual(first_page.get_json()["pages"], 2)
        self.assertEqual(len(second_page.get_json()["channels"]), 5)

    def test_admin_channel_check_requires_admin_and_checks_hls_playlist(self):
        url = "https://stream.example/live/index.m3u8"
        self.assertEqual(
            self.client.post("/admin/channels/check", json={"url": url}).status_code,
            403,
        )
        with self.client.session_transaction() as browser_session:
            browser_session["admin_authenticated"] = True

        upstream = io.BytesIO(b"#EXTM3U\n#EXTINF:6,\nsegment.ts\n")
        upstream.headers = {"Content-Type": "application/vnd.apple.mpegurl"}
        upstream.getcode = lambda: 200
        with patch.object(zenvio, "safe_remote_url", return_value=url):
            with patch.object(zenvio, "urlopen", return_value=upstream) as open_source:
                response = self.client.post("/admin/channels/check", json={"url": url})

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.get_json()["available"])
        self.assertEqual(response.get_json()["status"], 200)
        self.assertEqual(
            open_source.call_args.kwargs["timeout"],
            zenvio.CHANNEL_PROXY_TIMEOUT_SECONDS,
        )
        self.assertTrue(upstream.closed)

    def test_channel_proxy_returns_a_fast_timeout_error(self):
        source_url = "https://stream.example/live/index.m3u8"
        with patch.object(zenvio, "safe_remote_url", return_value=source_url):
            with patch.object(zenvio, "urlopen", side_effect=TimeoutError):
                response = self.client.get(
                    f"/api/channel_proxy?url={quote(source_url, safe='')}"
                )

        self.assertEqual(response.status_code, 504)
        self.assertEqual(response.get_json()["error_code"], "timeout")

    def test_channel_proxy_streams_binary_segments_and_closes_upstream(self):
        class FakeUpstream(io.BytesIO):
            def __init__(self, body):
                super().__init__(body)
                self.headers = {
                    "Content-Type": "video/mp2t",
                    "Content-Length": str(len(body)),
                    "Content-Range": f"bytes 0-{len(body) - 1}/{len(body)}",
                    "Accept-Ranges": "bytes",
                }
                self.read_sizes = []

            def read(self, size=-1):
                self.read_sizes.append(size)
                return super().read(size)

            def getcode(self):
                return 206

        body = b"x" * 100_000
        upstream = FakeUpstream(body)
        with patch.object(zenvio, "safe_remote_url", return_value="https://cdn.example/live.ts"):
            with patch.object(zenvio, "urlopen", return_value=upstream) as open_source:
                response = self.client.get(
                    "/api/channel_proxy?url=https%3A%2F%2Fcdn.example%2Flive.ts"
                )

        self.assertEqual(response.status_code, 206)
        self.assertEqual(response.data, body)
        self.assertEqual(response.headers["Content-Range"], f"bytes 0-{len(body) - 1}/{len(body)}")
        self.assertEqual(upstream.read_sizes[0], 16)
        self.assertTrue(all(size == 64 * 1024 for size in upstream.read_sizes[1:]))
        self.assertTrue(upstream.closed)
        self.assertEqual(
            open_source.call_args.kwargs["timeout"],
            zenvio.CHANNEL_PROXY_TIMEOUT_SECONDS,
        )

    def test_channel_proxy_rewrites_hls_manifest_urls(self):
        class FakeUpstream(io.BytesIO):
            def __init__(self):
                super().__init__(b"#EXTM3U\nsegment.ts\n")
                self.headers = {"Content-Type": "application/vnd.apple.mpegurl"}

            def getcode(self):
                return 200

            def geturl(self):
                return "https://cdn.example/actual/live/index.m3u8"

        with patch.object(zenvio, "safe_remote_url", return_value="https://cdn.example/live/index.m3u8"):
            with patch.object(zenvio, "urlopen", return_value=FakeUpstream()):
                response = self.client.get(
                    "/api/channel_proxy?url=https%3A%2F%2Fcdn.example%2Flive%2Findex.m3u8"
                )

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"#EXTM3U", response.data)
        self.assertIn(b"/api/channel_proxy?url=", response.data)
        self.assertIn(b"segment.ts", response.data)
        proxy_uri = next(
            line for line in response.get_data(as_text=True).splitlines()
            if "/api/channel_proxy?url=" in line
        )
        self.assertEqual(
            parse_qs(urlparse(proxy_uri).query)["url"][0],
            "https://cdn.example/actual/live/segment.ts",
        )

    def test_channel_proxy_preserves_percent_encoded_source_url(self):
        source_url = "https://cdn.example/live%2Fsegment.m3u8?token=a%2Bb%3D"
        upstream = io.BytesIO(b"#EXTM3U\n")
        upstream.headers = {"Content-Type": "application/vnd.apple.mpegurl"}
        upstream.getcode = lambda: 200
        upstream.geturl = lambda: source_url
        with patch.object(zenvio, "safe_remote_url", return_value=source_url) as validate_url:
            with patch.object(zenvio, "urlopen", return_value=upstream):
                response = self.client.get(
                    f"/api/channel_proxy?url={quote(source_url, safe='')}"
                )

        self.assertEqual(response.status_code, 200)
        validate_url.assert_called_once_with(source_url)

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
                    "allowed_updates": ["message"],
                },
            ),
        )
        self.assertTrue(saved["telegram_webhook_active"])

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

    def test_google_sign_in_asks_google_to_show_account_chooser(self):
        with patch.dict(os.environ, {
            "GOOGLE_CLIENT_ID": "test-client-id",
            "GOOGLE_CLIENT_SECRET": "test-client-secret",
            "GOOGLE_REDIRECT_URI": "http://127.0.0.1:5000/auth/google/callback",
        }):
            response = self.client.get("/auth/google")
        self.assertEqual(response.status_code, 302)
        query = parse_qs(urlparse(response.location).query)
        self.assertEqual(query["prompt"], ["select_account"])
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

    def test_homepage_carousel_prioritizes_movies_and_anime_only(self):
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
            ["anime-jp", "movie-uz"],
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
        for language in ("uz", "ru", "en", "kk", "tr"):
            self.assertIn(f'id="movies-{language}"', html)
        self.assertIn('id="catalogSearch"', html)
        self.assertIn('data-view="search"', html)
        self.assertIn('aria-label="Tanlangan kino"', html)
        self.assertIn('aria-label="Tanlangan serial"', html)
        self.assertIn('aria-label="Tanlangan anime"', html)

    def test_premiere_selection_rejects_serials(self):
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
                json={"content_ids": ["premiere-movie", "premiere-anime"]},
            )
            rejected = self.client.post(
                "/admin/homepage/premieres",
                json={"content_ids": ["premiere-serial"]},
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["count"], 2)
        self.assertEqual(rejected.status_code, 400)
        save_settings.assert_called_once_with({
            "featured_content_ids": ["premiere-movie", "premiere-anime"],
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

    def test_guest_view_is_recorded_without_account_watch_history(self):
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

    def test_telegram_identity_is_verified_and_reuses_the_same_account(self):
        bot_token = "test-bot-token"
        old_token = os.environ.get("TELEGRAM_BOT_TOKEN")
        os.environ["TELEGRAM_BOT_TOKEN"] = bot_token
        try:
            login_data = {
                "id": 123456789,
                "first_name": "Test",
                "auth_date": int(time.time()),
            }
            login_data["hash"] = hmac.new(
                hashlib.sha256(bot_token.encode("utf-8")).digest(),
                "\n".join(
                    f"{key}={value}" for key, value in sorted(login_data.items())
                ).encode("utf-8"),
                hashlib.sha256,
            ).hexdigest()

            first = self.client.post("/api/auth/telegram/verify", json=login_data)
            self.assertEqual(first.status_code, 200)
            account_id = self.client.get("/api/subscription").get_json()["public_id"]
            with zenvio.get_db() as db:
                db.execute(
                    "UPDATE accounts SET balance='99000' WHERE public_id=?",
                    (account_id,),
                )
            self.client.post("/api/logout")

            second = self.client.post("/api/auth/telegram/verify", json=login_data)
            self.assertEqual(second.status_code, 200)
            subscription = self.client.get("/api/subscription").get_json()
            self.assertEqual(subscription["public_id"], account_id)
            self.assertEqual(subscription["balance"], 99000)

            self.client.post("/api/logout")
            login_data["hash"] = "invalid"
            invalid = self.client.post("/api/auth/telegram/verify", json=login_data)
            self.assertEqual(invalid.status_code, 401)
        finally:
            if old_token is None:
                os.environ.pop("TELEGRAM_BOT_TOKEN", None)
            else:
                os.environ["TELEGRAM_BOT_TOKEN"] = old_token


if __name__ == "__main__":
    unittest.main()
