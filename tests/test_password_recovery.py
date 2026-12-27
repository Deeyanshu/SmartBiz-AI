"""Automated tests for SmartBiz AI Firebase Admin authentication, enrollment, and recovery."""

import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend import auth, database, firebase_auth
from backend.app import app


class SmartBizFirebaseAuthTests(unittest.TestCase):
    def setUp(self):
        database._INITIALIZED_TARGETS.clear()
        auth._REVOKED_JTIS.clear()
        self._orig_env = os.environ.copy()
        self._orig_db_load_dotenv = database.load_dotenv
        self._orig_auth_load_dotenv = auth.load_dotenv
        self._orig_fb_load_dotenv = firebase_auth.load_dotenv
        database.load_dotenv = lambda *a, **kw: False
        auth.load_dotenv = lambda *a, **kw: False
        firebase_auth.load_dotenv = lambda *a, **kw: False

        os.environ.pop("DATABASE_URL", None)
        os.environ["ADMIN_EMAIL"] = "admin.owner@smartbiz-ai.example"
        os.environ["FIREBASE_PROJECT_ID"] = "smartbiz-ai-4a6b4"
        os.environ["FIREBASE_API_KEY"] = "public-web-api-key-placeholder"
        os.environ["FIREBASE_AUTH_DOMAIN"] = "smartbiz-ai-4a6b4.firebaseapp.com"
        os.environ["FIREBASE_APP_ID"] = "1:123456:web:abcdef"
        os.environ["SECRET_KEY"] = "test-secret-key-for-firebase-admin-auth-32"

    def tearDown(self):
        database.load_dotenv = self._orig_db_load_dotenv
        auth.load_dotenv = self._orig_auth_load_dotenv
        firebase_auth.load_dotenv = self._orig_fb_load_dotenv
        os.environ.clear()
        os.environ.update(self._orig_env)
        database._INITIALIZED_TARGETS.clear()

    def test_public_firebase_config_and_frontend_assets(self):
        """Public config endpoint returns safe Web SDK settings without exposing private secrets."""
        with tempfile.TemporaryDirectory() as tmpdir:
            os.environ["DATABASE_PATH"] = str(Path(tmpdir) / "config.db")
            os.environ["FIREBASE_SERVICE_ACCOUNT_JSON"] = '{"private_key":"TOP_SECRET_KEY"}'

            with TestClient(app) as client:
                r_cfg = client.get("/api/auth/firebase-config")
                self.assertEqual(r_cfg.status_code, 200)
                body = r_cfg.json()
                self.assertTrue(body["configured"])
                self.assertEqual(body["config"]["projectId"], "smartbiz-ai-4a6b4")
                self.assertEqual(body["config"]["apiKey"], "public-web-api-key-placeholder")
                self.assertNotIn("TOP_SECRET_KEY", r_cfg.text)
                self.assertNotIn("service_account", r_cfg.text.lower())

                # Verify unconfigured behavior when FIREBASE_API_KEY is absent
                os.environ.pop("FIREBASE_API_KEY", None)
                r_unconf = client.get("/api/auth/firebase-config")
                self.assertEqual(r_unconf.status_code, 200)
                self.assertEqual(r_unconf.json(), {"configured": False, "config": None})

                # Verify auth UI pages and Firebase client module load cleanly
                for asset in (
                    "/admin.html",
                    "/admin-setup.html",
                    "/forgot-password.html",
                    "/js/firebase-client.js",
                    "/js/admin.js",
                    "/js/admin-setup.js",
                    "/js/forgot-password.js",
                ):
                    r_asset = client.get(asset)
                    self.assertEqual(r_asset.status_code, 200, f"Failed loading {asset}")

    def test_existing_admin_row_preserved_on_first_verified_google_enrollment(self):
        """First Google enrollment binds firebase_uid to the existing admin_users record without deleting it."""
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "existing_admin.db"
            os.environ["DATABASE_PATH"] = str(db_path)

            # Seed a pre-existing legacy admin_users table and customer enquiry
            conn = sqlite3.connect(db_path)
            conn.execute(
                """
                CREATE TABLE admin_users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT NOT NULL UNIQUE,
                    password_hash TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                "INSERT INTO admin_users (username, password_hash, created_at) VALUES (?, ?, ?)",
                ("deeyanshu_legacy", "legacy-scrypt-hash", "2026-01-01T00:00:00+00:00"),
            )
            conn.commit()
            conn.close()

            claims = {
                "uid": "google-uid-primary",
                "email": "admin.owner@smartbiz-ai.example",
                "email_verified": True,
                "provider": "google.com",
                "has_google_identity": True,
            }

            with patch("backend.auth.verify_firebase_id_token", return_value=claims):
                with patch("backend.auth.is_firebase_session_valid", return_value=True):
                    with TestClient(app) as client:
                        # Setup required until Firebase UID is bound
                        self.assertEqual(
                            client.get("/api/admin/setup-status").json(),
                            {"setup_required": True, "enrolled": False},
                        )

                        # Enroll preserves username and binds firebase_uid
                        r_enroll = client.post(
                            "/api/admin/enroll",
                            json={"id_token": "valid-google-id-token-123456"},
                        )
                        self.assertEqual(r_enroll.status_code, 201)
                        self.assertEqual(r_enroll.json()["username"], "deeyanshu_legacy")
                        self.assertEqual(
                            client.get("/api/admin/setup-status").json(),
                            {"setup_required": False, "enrolled": True},
                        )

                    # Verify DB row kept original ID, username, and created_at
                    check_conn = sqlite3.connect(db_path)
                    row = check_conn.execute(
                        "SELECT id, username, password_hash, firebase_uid, email, created_at FROM admin_users"
                    ).fetchall()
                    check_conn.close()
                    self.assertEqual(len(row), 1)
                    self.assertEqual(row[0][0], 1)
                    self.assertEqual(row[0][1], "deeyanshu_legacy")
                    self.assertEqual(row[0][2], "legacy-scrypt-hash")
                    self.assertEqual(row[0][3], "google-uid-primary")
                    self.assertEqual(row[0][4], "admin.owner@smartbiz-ai.example")
                    self.assertEqual(row[0][5], "2026-01-01T00:00:00+00:00")

    def test_firebase_id_token_verification_checks_revocation_and_verified_email(self):
        """verify_firebase_id_token enforces check_revoked=True and rejects unverified emails."""
        decoded_valid = {
            "uid": "uid-123",
            "email": "Admin.Owner@SmartBiz-AI.Example",
            "email_verified": True,
            "firebase": {
                "sign_in_provider": "password",
                "identities": {"google.com": ["12345"], "email": ["admin.owner@smartbiz-ai.example"]},
            },
        }
        with patch.object(firebase_auth, "_get_firebase_app", return_value=object()):
            with patch.object(
                firebase_auth.fb_auth,
                "verify_id_token",
                return_value=decoded_valid,
            ) as mock_verify:
                claims = firebase_auth.verify_firebase_id_token("fake-jwt-token")
                mock_verify.assert_called_once_with(
                    "fake-jwt-token", app=mock_verify.call_args.kwargs["app"], check_revoked=True
                )
                self.assertEqual(claims["uid"], "uid-123")
                self.assertEqual(claims["email"], "admin.owner@smartbiz-ai.example")
                self.assertTrue(claims["has_google_identity"])

            # Unverified email must be rejected
            with patch.object(
                firebase_auth.fb_auth,
                "verify_id_token",
                return_value={
                    "uid": "uid-123",
                    "email": "admin.owner@smartbiz-ai.example",
                    "email_verified": False,
                    "firebase": {"sign_in_provider": "password", "identities": {}},
                },
            ):
                with self.assertRaises(firebase_auth.FirebaseVerificationError):
                    firebase_auth.verify_firebase_id_token("fake-jwt-unverified")

    def test_session_persistence_remember_me_and_logout_revocation(self):
        """Remember Me extends cookie Max-Age; logout revokes session cookie immediately."""
        with tempfile.TemporaryDirectory() as tmpdir:
            os.environ["DATABASE_PATH"] = str(Path(tmpdir) / "sessions.db")
            claims = {
                "uid": "uid-persistent-1",
                "email": "admin.owner@smartbiz-ai.example",
                "email_verified": True,
                "provider": "google.com",
                "has_google_identity": True,
            }

            with patch("backend.auth.verify_firebase_id_token", return_value=claims):
                with patch("backend.auth.is_firebase_session_valid", return_value=True):
                    with TestClient(app) as client:
                        # Standard sign-in (remember_me=False -> session cookie without persistent Max-Age)
                        r_session = client.post(
                            "/api/admin/login",
                            json={"id_token": "valid-google-token", "remember_me": False},
                        )
                        self.assertEqual(r_session.status_code, 200)
                        set_cookie_short = r_session.headers.get("set-cookie", "")
                        self.assertIn("HttpOnly", set_cookie_short)
                        self.assertNotIn("Max-Age=604800", set_cookie_short)

                        # Persistent sign-in (remember_me=True -> 7-day Max-Age)
                        r_remember = client.post(
                            "/api/admin/login",
                            json={"id_token": "valid-google-token", "remember_me": True},
                        )
                        self.assertEqual(r_remember.status_code, 200)
                        set_cookie_long = r_remember.headers.get("set-cookie", "")
                        self.assertIn("Max-Age=604800", set_cookie_long)

                        # Session valid across requests & preserves customer enquiries
                        self.assertEqual(client.get("/api/admin/me").status_code, 200)
                        self.assertEqual(
                            client.post(
                                "/api/enquiries",
                                json={
                                    "name": "Priya Sharma",
                                    "email": "priya@example.com",
                                    "service": "Business Automation",
                                    "message": "Looking to automate our enquiry workflow.",
                                },
                            ).status_code,
                            201,
                        )
                        self.assertEqual(
                            client.get("/api/admin/enquiries").json()["counts"]["total"],
                            1,
                        )

                        # Logout revokes token
                        csrf = r_remember.json()["csrf_token"]
                        saved_cookie = client.cookies.get(auth.SESSION_COOKIE_NAME)
                        self.assertEqual(
                            client.post("/api/admin/logout", headers={"X-CSRF-Token": csrf}).status_code,
                            200,
                        )
                        self.assertEqual(client.get("/api/admin/me").status_code, 401)

                        # Replaying old cookie after logout fails
                        client.cookies.set(auth.SESSION_COOKIE_NAME, saved_cookie)
                        self.assertEqual(client.get("/api/admin/enquiries").status_code, 401)

    def test_password_reset_invalidates_existing_backend_and_remember_me_sessions(self):
        """Firebase password resets update tokens_valid_after_timestamp and invalidate old sessions."""
        with tempfile.TemporaryDirectory() as tmpdir:
            os.environ["DATABASE_PATH"] = str(Path(tmpdir) / "reset_invalidation.db")
            os.environ["FIREBASE_SERVICE_ACCOUNT_JSON"] = ""
            t_login = 1_750_000_100
            t_reset = t_login + 60
            t_relogin = t_reset + 30

            user_state = {
                "uid": "uid-reset-1",
                "email": "admin.owner@smartbiz-ai.example",
                "email_verified": True,
                "disabled": False,
                "tokens_valid_after_timestamp": (t_login - 300) * 1000,
            }

            class _FakeUserRecord:
                def __init__(self, state: dict):
                    self.uid = state["uid"]
                    self.email = state["email"]
                    self.email_verified = state["email_verified"]
                    self.disabled = state["disabled"]
                    self.tokens_valid_after_timestamp = state["tokens_valid_after_timestamp"]

            claims_sequence = {
                "tok-before-reset": {
                    "uid": "uid-reset-1",
                    "email": "admin.owner@smartbiz-ai.example",
                    "email_verified": True,
                    "provider": "google.com",
                    "has_google_identity": True,
                    "iat": t_login,
                    "auth_time": t_login,
                },
                "tok-refreshed-stale-auth-after-reset": {
                    "uid": "uid-reset-1",
                    "email": "admin.owner@smartbiz-ai.example",
                    "email_verified": True,
                    "provider": "password",
                    "has_google_identity": True,
                    "iat": t_reset + 20,
                    "auth_time": t_login,
                },
                "tok-after-reset": {
                    "uid": "uid-reset-1",
                    "email": "admin.owner@smartbiz-ai.example",
                    "email_verified": True,
                    "provider": "password",
                    "has_google_identity": True,
                    "iat": t_relogin,
                    "auth_time": t_relogin,
                },
                "tok-refreshed-after-reset": {
                    "uid": "uid-reset-1",
                    "email": "admin.owner@smartbiz-ai.example",
                    "email_verified": True,
                    "provider": "password",
                    "has_google_identity": True,
                    "iat": t_relogin + 1800,
                    "auth_time": t_relogin,
                },
            }

            with patch(
                "backend.auth.verify_firebase_id_token",
                side_effect=lambda tok: dict(claims_sequence[tok]),
            ):
                with patch.object(firebase_auth, "_get_firebase_app", return_value=object()):
                    with patch.object(
                        firebase_auth.fb_auth,
                        "get_user",
                        side_effect=lambda _uid, app=None: _FakeUserRecord(user_state),
                    ):
                        with TestClient(app) as client:
                            # Issue both a Remember Me session before password reset
                            r_login = client.post(
                                "/api/admin/login",
                                json={"id_token": "tok-before-reset", "remember_me": True},
                            )
                            self.assertEqual(r_login.status_code, 200)
                            self.assertEqual(client.get("/api/admin/me").status_code, 200)

                            # Simulate Firebase password reset advancing tokens_valid_after_timestamp
                            user_state["tokens_valid_after_timestamp"] = t_reset * 1000

                            # Existing Remember Me cookie must now fail immediately
                            self.assertEqual(client.get("/api/admin/me").status_code, 401)
                            self.assertEqual(client.get("/api/admin/enquiries").status_code, 401)

                            # A refreshed token keeping the pre-reset auth_time must ALSO be rejected
                            r_stale_refresh = client.post(
                                "/api/admin/login",
                                json={
                                    "id_token": "tok-refreshed-stale-auth-after-reset",
                                    "remember_me": True,
                                },
                            )
                            self.assertEqual(r_stale_refresh.status_code, 401)

                            # Signing in with a fresh post-reset ID token restores access
                            r_relogin = client.post(
                                "/api/admin/login",
                                json={"id_token": "tok-after-reset", "remember_me": True},
                            )
                            self.assertEqual(r_relogin.status_code, 200)
                            self.assertEqual(client.get("/api/admin/me").status_code, 200)

                            # A valid post-reset token refresh (auth_time >= reset, later iat) continues working
                            r_valid_refresh = client.post(
                                "/api/admin/login",
                                json={"id_token": "tok-refreshed-after-reset", "remember_me": False},
                            )
                            self.assertEqual(r_valid_refresh.status_code, 200)
                            self.assertEqual(client.get("/api/admin/me").status_code, 200)

                            # Disabling the Firebase user must immediately revoke active sessions too
                            user_state["disabled"] = True
                            self.assertEqual(client.get("/api/admin/me").status_code, 401)

    def test_render_secret_file_credentials_loading_and_error_safety(self):
        """GOOGLE_APPLICATION_CREDENTIALS loads credentials safely without exposing paths or secrets."""
        with tempfile.TemporaryDirectory() as tmpdir:
            secret_file = Path(tmpdir) / "firebase-adminsdk.json"
            secret_file.write_text('{"project_id": "smartbiz-ai-4a6b4"}', encoding="utf-8")

            os.environ.pop("FIREBASE_SERVICE_ACCOUNT_JSON", None)
            os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = str(secret_file)

            with patch.object(firebase_auth.firebase_admin, "get_app", side_effect=ValueError):
                with patch.object(
                    firebase_auth.credentials, "Certificate", return_value="mock-cred"
                ) as mock_cert:
                    with patch.object(
                        firebase_auth.firebase_admin, "initialize_app", return_value="mock-app"
                    ) as mock_init:
                        app_obj = firebase_auth._get_firebase_app()
                        self.assertEqual(app_obj, "mock-app")
                        mock_cert.assert_called_once_with(str(secret_file))
                        mock_init.assert_called_once_with(
                            "mock-cred",
                            options={"projectId": "smartbiz-ai-4a6b4"},
                            name=firebase_auth._FIREBASE_APP_NAME,
                        )

            # Missing secret file raises safe FirebaseConfigError without leaking path
            os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = "/etc/secrets/nonexistent-adminsdk.json"
            with patch.object(firebase_auth.firebase_admin, "get_app", side_effect=ValueError):
                with self.assertRaises(firebase_auth.FirebaseConfigError) as ctx:
                    firebase_auth._get_firebase_app()
                self.assertNotIn("/etc/secrets", str(ctx.exception))

    def test_forgot_password_page_uses_firebase_reset_without_smtp(self):
        """Forgot password frontend uses Firebase sendResetEmail and contains no SMTP/Brevo coupling."""
        root = Path(__file__).resolve().parent.parent
        html_text = (root / "frontend" / "forgot-password.html").read_text(encoding="utf-8")
        js_text = (root / "frontend" / "js" / "forgot-password.js").read_text(encoding="utf-8")

        self.assertIn('type="module"', html_text)
        self.assertIn("sendResetEmail", js_text)
        self.assertIn("If an account matches this email address", js_text)
        self.assertNotIn("brevo", js_text.lower())
        self.assertNotIn("resetCode", html_text)

    def test_registration_links_hidden_by_default_and_gated_by_setup_status(self):
        """Create Account links stay hidden while loading/enrolled/failed and setup redirects when enrolled."""
        root = Path(__file__).resolve().parent.parent
        admin_html = (root / "frontend" / "admin.html").read_text(encoding="utf-8")
        forgot_html = (root / "frontend" / "forgot-password.html").read_text(encoding="utf-8")
        fc_js = (root / "frontend" / "js" / "firebase-client.js").read_text(encoding="utf-8")
        admin_js = (root / "frontend" / "js" / "admin.js").read_text(encoding="utf-8")
        forgot_js = (root / "frontend" / "js" / "forgot-password.js").read_text(encoding="utf-8")
        setup_js = (root / "frontend" / "js" / "admin-setup.js").read_text(encoding="utf-8")

        # Default HTML hides registration elements until setup-status explicitly permits enrollment
        self.assertIn('id="adminCreateAccountRow"', admin_html)
        self.assertIn('class="admin-secondary-links admin-auth-links is-hidden" id="adminCreateAccountRow"', admin_html)
        self.assertIn('class="admin-setup-notice is-hidden" id="adminSetupPrompt"', admin_html)
        self.assertIn('class="text-link-btn is-hidden" id="forgotCreateAccountLink"', forgot_html)

        # Shared check enforces setup_required === true && enrolled === false and fail-closed on errors
        self.assertIn("data.setup_required === true && data.enrolled === false", fc_js)
        self.assertIn("isEnrollmentAvailable", admin_js)
        self.assertIn("isEnrollmentAvailable", forgot_js)
        self.assertIn("isEnrollmentAvailable", setup_js)
        self.assertIn('window.location.replace("/admin.html")', setup_js)
