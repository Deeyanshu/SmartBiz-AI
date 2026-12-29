"""Phase 3 tests: CRM frontend security invariants, Emerald auth assets, and UI-to-API contracts."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend import auth, database, firebase_auth
from backend.app import app

ROOT_DIR = Path(__file__).resolve().parent.parent


class SmartBizCrmPhase3Tests(unittest.TestCase):
    def setUp(self):
        database._INITIALIZED_TARGETS.clear()
        auth._REVOKED_JTIS.clear()
        self._orig_env = os.environ.copy()
        self._orig_db_load = database.load_dotenv
        self._orig_auth_load = auth.load_dotenv
        self._orig_fb_load = firebase_auth.load_dotenv
        database.load_dotenv = lambda *a, **kw: False
        auth.load_dotenv = lambda *a, **kw: False
        firebase_auth.load_dotenv = lambda *a, **kw: False

        os.environ.pop("DATABASE_URL", None)
        os.environ["ADMIN_EMAIL"] = "owner@smartbiz-ai.example"
        os.environ["SECRET_KEY"] = "phase3-crm-secret-key-with-at-least-32-bytes"

    def tearDown(self):
        database.load_dotenv = self._orig_db_load
        auth.load_dotenv = self._orig_auth_load
        firebase_auth.load_dotenv = self._orig_fb_load
        os.environ.clear()
        os.environ.update(self._orig_env)
        database._INITIALIZED_TARGETS.clear()

    def test_auth_and_crm_html_pages_preserve_seo_branding_and_crm_structure(self):
        """Auth & CRM pages match Emerald styling, preserve noindex, and include all CRM sections."""
        for page_name in ("admin.html", "admin-setup.html", "forgot-password.html"):
            html_text = (ROOT_DIR / "frontend" / page_name).read_text(encoding="utf-8")
            self.assertIn('<meta name="robots" content="noindex, nofollow" />', html_text)
            self.assertIn('href="/assets/favicon.svg"', html_text)
            self.assertIn("Plus+Jakarta+Sans", html_text)
            self.assertNotIn("internship", html_text.lower())
            self.assertNotIn("student", html_text.lower())
            self.assertNotIn("college", html_text.lower())

        admin_html = (ROOT_DIR / "frontend" / "admin.html").read_text(encoding="utf-8")
        for expected_id in (
            "crmSidebar",
            "crmViewOverview",
            "crmViewCustomers",
            "crmViewEnquiries",
            "crmViewCallbacks",
            "crmViewFollowups",
            "crmViewUsers",
            "crmViewProfile",
            "customerDrawer",
            "unsavedChangesModal",
            "deleteModal",
            "addUserModal",
            "deleteUserModal",
            "followupModal",
            "exportCsvBtn",
        ):
            self.assertIn(f'id="{expected_id}"', admin_html)

        css_text = (ROOT_DIR / "frontend" / "css" / "style.css").read_text(encoding="utf-8")
        for css_token in (".crm-shell", ".crm-sidebar", ".crm-drawer", ".crm-kpi-grid"):
            self.assertIn(css_token, css_text)

    def test_crm_scripts_enforce_safe_dom_and_no_pii_storage(self):
        """CRM JavaScript uses zero innerHTML/outerHTML/insertAdjacentHTML and no PII localStorage."""
        for script_name in ("admin.js", "admin-charts.js"):
            js_text = (ROOT_DIR / "frontend" / "js" / script_name).read_text(encoding="utf-8")
            self.assertNotIn("innerHTML", js_text)
            self.assertNotIn("outerHTML", js_text)
            self.assertNotIn("insertAdjacentHTML", js_text)
            self.assertNotIn("localStorage", js_text)
            self.assertNotIn("sessionStorage", js_text)

        admin_js = (ROOT_DIR / "frontend" / "js" / "admin.js").read_text(encoding="utf-8")
        self.assertIn("textContent", admin_js)
        self.assertIn("clearPrivateDashboardState", admin_js)
        self.assertIn("response.status === 401", admin_js)

    def test_crm_drawer_followup_clear_and_deactivated_session_revocation(self):
        """Follow-up clear/set, contact logging, and deactivated user 401 revocation work end-to-end."""
        with tempfile.TemporaryDirectory() as tmpdir:
            os.environ["DATABASE_PATH"] = str(Path(tmpdir) / "phase3_crm.db")
            os.environ["FIREBASE_SERVICE_ACCOUNT_JSON"] = ""

            claims = {
                "owner-token-0003": {
                    "uid": "uid-owner-3",
                    "email": "owner@smartbiz-ai.example",
                    "email_verified": True,
                    "provider": "google.com",
                    "has_google_identity": True,
                    "auth_time": 1_750_000_000,
                },
                "mgr-token-0003": {
                    "uid": "uid-mgr-3",
                    "email": "manager@smartbiz-ai.example",
                    "email_verified": True,
                    "provider": "password",
                    "has_google_identity": False,
                    "auth_time": 1_750_000_000,
                },
                "viewer-token-0003": {
                    "uid": "uid-viewer-3",
                    "email": "viewer@smartbiz-ai.example",
                    "email_verified": True,
                    "provider": "password",
                    "has_google_identity": False,
                    "auth_time": 1_750_000_000,
                },
            }

            with patch(
                "backend.auth.verify_firebase_id_token",
                side_effect=lambda tok: dict(claims[tok]),
            ):
                with patch("backend.auth.is_firebase_session_valid", return_value=True):
                    with patch("backend.app.revoke_firebase_refresh_tokens"):
                        with TestClient(app) as client:
                            # Enroll owner and log in
                            self.assertEqual(
                                client.post(
                                    "/api/admin/login", json={"id_token": "owner-token-0003"}
                                ).status_code,
                                200,
                            )
                            me_owner = client.get("/api/admin/me").json()
                            self.assertEqual(me_owner["role"], "owner")
                            owner_csrf = me_owner["csrf_token"]

                            # Submit a public enquiry and request a callback
                            enq_res = client.post(
                                "/api/enquiries",
                                json={
                                    "name": "Phase Three Test Client",
                                    "email": "client3@example.com",
                                    "phone": "+919876500111",
                                    "company": "Northstar Systems",
                                    "preferred_contact": "whatsapp",
                                    "service": "AI Customer Support",
                                    "message": "Need CRM assistant integration.",
                                },
                            )
                            self.assertEqual(enq_res.status_code, 201)
                            enq_id = enq_res.json()["id"]

                            # Add Manager & Viewer users as Owner
                            r_mgr = client.post(
                                "/api/admin/users",
                                headers={"X-CSRF-Token": owner_csrf},
                                json={
                                    "email": "manager@smartbiz-ai.example",
                                    "display_name": "CRM Manager",
                                    "role": "manager",
                                },
                            )
                            self.assertEqual(r_mgr.status_code, 201)
                            mgr_id = r_mgr.json()["user"]["id"]

                            r_viewer = client.post(
                                "/api/admin/users",
                                headers={"X-CSRF-Token": owner_csrf},
                                json={
                                    "email": "viewer@smartbiz-ai.example",
                                    "display_name": "CRM Viewer",
                                    "role": "viewer",
                                },
                            )
                            self.assertEqual(r_viewer.status_code, 201)

                            # Log in as Viewer: ensure read-only permissions & 403 on mutations
                            self.assertEqual(
                                client.post(
                                    "/api/admin/login", json={"id_token": "viewer-token-0003"}
                                ).status_code,
                                200,
                            )
                            me_viewer = client.get("/api/admin/me").json()
                            self.assertFalse(me_viewer["permissions"]["can_edit_enquiries"])
                            self.assertFalse(me_viewer["permissions"]["can_delete_enquiries"])
                            self.assertFalse(me_viewer["permissions"]["can_manage_users"])
                            viewer_csrf = me_viewer["csrf_token"]
                            self.assertEqual(client.get("/api/admin/analytics").status_code, 200)
                            self.assertEqual(
                                client.patch(
                                    f"/api/admin/enquiries/{enq_id}",
                                    headers={"X-CSRF-Token": viewer_csrf},
                                    json={"status": "reviewed"},
                                ).status_code,
                                403,
                            )

                            # Log in as Manager: schedule follow-up, clear it, log contact, verify 403 on delete
                            with TestClient(app) as mgr_client:
                                self.assertEqual(
                                    mgr_client.post(
                                        "/api/admin/login", json={"id_token": "mgr-token-0003"}
                                    ).status_code,
                                    200,
                                )
                                mgr_me = mgr_client.get("/api/admin/me").json()
                                self.assertTrue(mgr_me["permissions"]["can_edit_enquiries"])
                                self.assertFalse(mgr_me["permissions"]["can_delete_enquiries"])
                                mgr_csrf = mgr_me["csrf_token"]

                                # Schedule YYYY-MM-DD follow-up
                                upd1 = mgr_client.patch(
                                    f"/api/admin/enquiries/{enq_id}",
                                    headers={"X-CSRF-Token": mgr_csrf},
                                    json={"follow_up_at": "2026-12-31", "priority": "urgent"},
                                )
                                self.assertEqual(upd1.status_code, 200)
                                self.assertEqual(upd1.json()["enquiry"]["follow_up_at"], "2026-12-31")

                                # Clear follow-up with empty string ""
                                upd2 = mgr_client.patch(
                                    f"/api/admin/enquiries/{enq_id}",
                                    headers={"X-CSRF-Token": mgr_csrf},
                                    json={"follow_up_at": ""},
                                )
                                self.assertEqual(upd2.status_code, 200)
                                self.assertEqual(upd2.json()["enquiry"]["follow_up_at"], "")

                                # Log explicit contact
                                upd3 = mgr_client.patch(
                                    f"/api/admin/enquiries/{enq_id}",
                                    headers={"X-CSRF-Token": mgr_csrf},
                                    json={"log_contact": True},
                                )
                                self.assertEqual(upd3.status_code, 200)
                                self.assertEqual(upd3.json()["enquiry"]["status"], "contacted")
                                self.assertTrue(bool(upd3.json()["enquiry"]["last_contacted_at"]))

                                # Manager cannot delete
                                self.assertEqual(
                                    mgr_client.delete(
                                        f"/api/admin/enquiries/{enq_id}",
                                        headers={"X-CSRF-Token": mgr_csrf},
                                    ).status_code,
                                    403,
                                )

                                # Owner deactivates Manager -> Manager session immediately returns 401
                                self.assertEqual(
                                    client.post(
                                        "/api/admin/login", json={"id_token": "owner-token-0003"}
                                    ).status_code,
                                    200,
                                )
                                owner_csrf2 = client.get("/api/admin/me").json()["csrf_token"]
                                deact = client.patch(
                                    f"/api/admin/users/{mgr_id}",
                                    headers={"X-CSRF-Token": owner_csrf2},
                                    json={"is_active": False},
                                )
                                self.assertEqual(deact.status_code, 200)

                                self.assertEqual(
                                    mgr_client.get("/api/admin/me").status_code, 401
                                )
                                self.assertEqual(
                                    mgr_client.get("/api/admin/analytics").status_code, 401
                                )

    def test_analytics_period_metrics_respects_date_filter_and_preserves_lifetime(self):
        """period_metrics reflects only enquiries within period_days while summary retains lifetime counts."""
        from datetime import datetime, timedelta, timezone

        with tempfile.TemporaryDirectory() as tmpdir:
            os.environ["DATABASE_PATH"] = str(Path(tmpdir) / "phase3_period_analytics.db")
            os.environ["FIREBASE_SERVICE_ACCOUNT_JSON"] = ""
            database.init_db()

            now = datetime.now(timezone.utc)
            old_ts = (now - timedelta(days=45)).isoformat()
            recent_ts = (now - timedelta(days=2)).isoformat()

            with database._db_transaction(error_message="seed") as db:
                db.execute(
                    """
                    INSERT INTO enquiries (
                        name, email, phone, company, preferred_contact, service,
                        source, priority, message, status, follow_up_at,
                        last_contacted_at, created_at, updated_at
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        "Old Client",
                        "old@example.com",
                        "+14155550001",
                        "Old Corp",
                        "email",
                        "Website Maintenance",
                        "contact_form",
                        "low",
                        "Older enquiry",
                        "converted",
                        "",
                        old_ts,
                        old_ts,
                        old_ts,
                    ),
                )
                db.execute(
                    """
                    INSERT INTO enquiries (
                        name, email, phone, company, preferred_contact, service,
                        source, priority, message, status, follow_up_at,
                        last_contacted_at, created_at, updated_at
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        "Recent Client",
                        "recent@example.com",
                        "+14155550002",
                        "Recent Co",
                        "whatsapp",
                        "AI Customer Support",
                        "callback_request",
                        "urgent",
                        "Recent callback",
                        "new",
                        "",
                        "",
                        recent_ts,
                        recent_ts,
                    ),
                )

            ana_7 = database.get_analytics_data(period_days=7)
            self.assertEqual(ana_7["summary"]["total_enquiries"], 2)
            self.assertEqual(ana_7["period_metrics"]["total_enquiries"], 1)
            self.assertEqual(ana_7["period_metrics"]["callback_requests"], 1)
            self.assertEqual(ana_7["period_metrics"]["converted_enquiries"], 0)
            self.assertEqual(
                [s["service"] for s in ana_7["period_metrics"]["service_distribution"]],
                ["AI Customer Support"],
            )

            ana_90 = database.get_analytics_data(period_days=90)
            self.assertEqual(ana_90["summary"]["total_enquiries"], 2)
            self.assertEqual(ana_90["period_metrics"]["total_enquiries"], 2)
            self.assertEqual(ana_90["period_metrics"]["converted_enquiries"], 1)

    def test_production_mode_blocks_silent_sqlite_fallback_when_database_url_missing(self):
        """Production (APP_ENV=production or RENDER=true) must never fall back to SQLite when DATABASE_URL is absent."""
        with tempfile.TemporaryDirectory() as tmpdir:
            sqlite_candidate = Path(tmpdir) / "should_never_exist.db"
            os.environ["DATABASE_PATH"] = str(sqlite_candidate)
            os.environ.pop("DATABASE_URL", None)

            for flag_name, flag_val in (("APP_ENV", "production"), ("RENDER", "true")):
                os.environ.pop("APP_ENV", None)
                os.environ.pop("RENDER", None)
                os.environ[flag_name] = flag_val
                with self.assertRaises(database.DatabaseError) as ctx:
                    database.init_db()
                self.assertIn("DATABASE_URL is required in production", str(ctx.exception))
                self.assertFalse(sqlite_candidate.exists())

    def test_dev_mode_blocks_accidental_remote_production_migrations(self):
        """Local dev startup must refuse remote DATABASE_URL unless production or explicit opt-in is set."""
        os.environ.pop("APP_ENV", None)
        os.environ.pop("RENDER", None)
        os.environ.pop("ALLOW_REMOTE_DB_IN_DEV", None)
        remote_dsn = "postgresql://postgres.prodref:SuperSecretPw99@aws-0-us-east-1.pooler.supabase.com:6543/postgres"
        os.environ["DATABASE_URL"] = remote_dsn

        with patch.object(database.psycopg, "connect") as mock_connect:
            with self.assertRaises(database.DatabaseError) as ctx:
                database.init_db()
            self.assertIn("Refusing to connect to a remote DATABASE_URL outside production", str(ctx.exception))
            self.assertNotIn("SuperSecretPw99", str(ctx.exception))
            self.assertNotIn("pooler.supabase.com", str(ctx.exception))
            mock_connect.assert_not_called()

        # Localhost PostgreSQL targets remain allowed in development mode
        os.environ["DATABASE_URL"] = "postgresql://user:pass@127.0.0.1:5432/localdb"
        self.assertEqual(
            database.get_database_url(),
            "postgresql://user:pass@127.0.0.1:5432/localdb",
        )

        # Render production environment allows remote DATABASE_URL cleanly
        os.environ["DATABASE_URL"] = remote_dsn
        os.environ["RENDER"] = "true"
        self.assertEqual(database.get_database_url(), remote_dsn)

        # Explicit opt-in flag also works when intentionally requested in dev
        os.environ.pop("RENDER", None)
        os.environ["ALLOW_REMOTE_DB_IN_DEV"] = "true"
        self.assertEqual(database.get_database_url(), remote_dsn)


if __name__ == "__main__":
    unittest.main()
