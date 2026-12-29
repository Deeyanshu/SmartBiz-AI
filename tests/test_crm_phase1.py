"""Phase 1 tests: backwards-compatible CRM migrations, callbacks, analytics, and RBAC."""

import os
import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend import auth, database, firebase_auth
from backend.app import app
from tests.test_database import _FakePgConnection


class SmartBizCrmPhase1Tests(unittest.TestCase):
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
        os.environ["SECRET_KEY"] = "phase1-crm-secret-key-with-at-least-32-bytes"

    def tearDown(self):
        database.load_dotenv = self._orig_db_load
        auth.load_dotenv = self._orig_auth_load
        firebase_auth.load_dotenv = self._orig_fb_load
        os.environ.clear()
        os.environ.update(self._orig_env)
        database._INITIALIZED_TARGETS.clear()

    def test_backward_compatible_migration_preserves_existing_records(self):
        """Upgrading an existing v1 database preserves all enquiries and Owner admin row."""
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "legacy_v1.db"
            os.environ["DATABASE_PATH"] = str(db_path)

            conn = sqlite3.connect(db_path)
            conn.execute(
                """
                CREATE TABLE enquiries (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    email TEXT NOT NULL,
                    service TEXT NOT NULL,
                    message TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'new',
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE admin_users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT NOT NULL UNIQUE,
                    password_hash TEXT NOT NULL,
                    firebase_uid TEXT,
                    email TEXT,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                "INSERT INTO enquiries (name, email, service, message, status, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (
                    "Legacy Client",
                    "legacy@client.example",
                    "Custom Web Development",
                    "Original message must survive migration.",
                    "reviewed",
                    "2026-02-01T10:00:00+00:00",
                ),
            )
            conn.execute(
                "INSERT INTO admin_users (username, password_hash, firebase_uid, email, created_at) VALUES (?, ?, ?, ?, ?)",
                (
                    "owner_legacy",
                    "firebase-auth-managed",
                    "uid-owner-preserved",
                    "owner@smartbiz-ai.example",
                    "2026-01-15T09:00:00+00:00",
                ),
            )
            conn.commit()
            conn.close()

            database.init_db()

            self.assertTrue(database.has_bound_firebase_admin())
            owner = database.get_bound_firebase_admin()
            self.assertIsNotNone(owner)
            self.assertEqual(owner["firebase_uid"], "uid-owner-preserved")
            self.assertEqual(owner["role"], "owner")
            self.assertEqual(owner["is_active"], "1")

            rows, counts = database.list_enquiries()
            self.assertEqual(counts, {"total": 1, "new": 0, "reviewed": 1})
            self.assertEqual(rows[0]["name"], "Legacy Client")
            self.assertEqual(rows[0]["preferred_contact"], "email")
            self.assertEqual(rows[0]["priority"], "normal")
            self.assertEqual(rows[0]["status"], "reviewed")

    def _run_crm_rbac_analytics_suite(self):
        token_claims = {
            "tok-owner-1234": {
                "uid": "uid-owner-1",
                "email": "owner@smartbiz-ai.example",
                "email_verified": True,
                "provider": "google.com",
                "has_google_identity": True,
            },
            "tok-manager-1234": {
                "uid": "uid-manager-1",
                "email": "manager@smartbiz-ai.example",
                "email_verified": True,
                "provider": "google.com",
                "has_google_identity": True,
            },
            "tok-viewer-1234": {
                "uid": "uid-viewer-1",
                "email": "viewer@smartbiz-ai.example",
                "email_verified": True,
                "provider": "google.com",
                "has_google_identity": True,
            },
            "tok-stranger-1234": {
                "uid": "uid-stranger-1",
                "email": "stranger@example.com",
                "email_verified": True,
                "provider": "google.com",
                "has_google_identity": True,
            },
        }

        with (
            patch(
                "backend.auth.verify_firebase_id_token",
                side_effect=lambda t: dict(token_claims[t]),
            ),
            patch("backend.auth.is_firebase_session_valid", return_value=True),
            patch("backend.app.revoke_firebase_refresh_tokens") as mock_fb_revoke,
        ):
            # 1. Owner signs in via Google first (binds UID automatically)
            with TestClient(app) as owner_client:
                r_owner_login = owner_client.post(
                    "/api/admin/login", json={"id_token": "tok-owner-1234", "remember_me": False}
                )
                self.assertEqual(r_owner_login.status_code, 200)
                owner_data = r_owner_login.json()
                self.assertEqual(owner_data["role"], "owner")
                self.assertTrue(owner_data["permissions"]["can_manage_users"])
                owner_csrf = owner_data["csrf_token"]

                # Public registration stays locked
                self.assertEqual(
                    owner_client.post("/api/admin/enroll", json={"id_token": "tok-stranger-1234"}).status_code,
                    409,
                )

                # Uninvited user rejected
                self.assertEqual(
                    owner_client.post("/api/admin/login", json={"id_token": "tok-stranger-1234"}).status_code,
                    403,
                )

                # Owner authorizes Manager and Viewer team members
                r_mgr_add = owner_client.post(
                    "/api/admin/users",
                    headers={"X-CSRF-Token": owner_csrf},
                    json={"email": "manager@smartbiz-ai.example", "display_name": "Alex Manager", "role": "manager"},
                )
                self.assertEqual(r_mgr_add.status_code, 201)
                mgr_id = r_mgr_add.json()["user"]["id"]

                r_vwr_add = owner_client.post(
                    "/api/admin/users",
                    headers={"X-CSRF-Token": owner_csrf},
                    json={"email": "viewer@smartbiz-ai.example", "display_name": "Sam Viewer", "role": "viewer"},
                )
                self.assertEqual(r_vwr_add.status_code, 201)
                vwr_id = r_vwr_add.json()["user"]["id"]

                # Cannot add owner role or duplicate owner email
                self.assertEqual(
                    owner_client.post(
                        "/api/admin/users",
                        headers={"X-CSRF-Token": owner_csrf},
                        json={"email": "other@smartbiz-ai.example", "display_name": "Bad", "role": "owner"},
                    ).status_code,
                    422,
                )
                self.assertEqual(
                    owner_client.post(
                        "/api/admin/users",
                        headers={"X-CSRF-Token": owner_csrf},
                        json={"email": "owner@smartbiz-ai.example", "display_name": "Dup", "role": "manager"},
                    ).status_code,
                    400,
                )

                # 2. Public enquiries & callback requests
                # Phone/WhatsApp preferred contact without phone must fail cleanly
                self.assertEqual(
                    owner_client.post(
                        "/api/enquiries",
                        json={
                            "name": "No Phone Lead",
                            "email": "nophone@example.com",
                            "preferred_contact": "whatsapp",
                            "service": "Business Automation",
                            "message": "Interested in automation via WhatsApp.",
                        },
                    ).status_code,
                    422,
                )

                r_e1 = owner_client.post(
                    "/api/enquiries",
                    json={
                        "name": "Priya Nair",
                        "email": "priya@acme.example",
                        "phone": "+91 9876543210",
                        "company": "Acme Retail",
                        "preferred_contact": "whatsapp",
                        "service": "AI Customer Support",
                        "source": "contact_form",
                        "message": "=FORMULA_TEST Want a Gemini support widget for Acme Retail.",
                    },
                )
                self.assertEqual(r_e1.status_code, 201)
                id1 = r_e1.json()["id"]

                # Repeat customer second enquiry + callback request
                r_e2 = owner_client.post(
                    "/api/enquiries",
                    json={
                        "name": "Priya Nair",
                        "email": "priya@acme.example",
                        "service": "Technical SEO and Digital Growth",
                        "source": "home_form",
                        "message": "Also looking for technical SEO cleanup.",
                    },
                )
                self.assertEqual(r_e2.status_code, 201)
                id2 = r_e2.json()["id"]

                r_cb = owner_client.post(
                    "/api/callbacks",
                    json={
                        "name": "Rohan Verma",
                        "phone": "919988776655",
                        "preferred_contact": "phone",
                        "preferred_time": "Tomorrow 11am IST",
                        "service": "Custom Web Development",
                        "company": "Verma Logistics",
                        "message": "Discuss B2B portal revamp.",
                    },
                )
                self.assertEqual(r_cb.status_code, 201)
                cb_id = r_cb.json()["id"]

            # 3. Manager & Viewer isolated browser sessions
            with TestClient(app) as mgr_client, TestClient(app) as vwr_client, TestClient(app) as owner_client:
                owner_login = owner_client.post("/api/admin/login", json={"id_token": "tok-owner-1234"})
                owner_csrf = owner_login.json()["csrf_token"]

                mgr_login = mgr_client.post("/api/admin/login", json={"id_token": "tok-manager-1234"})
                self.assertEqual(mgr_login.status_code, 200)
                mgr_csrf = mgr_login.json()["csrf_token"]
                self.assertEqual(mgr_login.json()["role"], "manager")
                self.assertFalse(mgr_login.json()["permissions"]["can_delete_enquiries"])

                vwr_login = vwr_client.post("/api/admin/login", json={"id_token": "tok-viewer-1234"})
                self.assertEqual(vwr_login.status_code, 200)
                vwr_csrf = vwr_login.json()["csrf_token"]
                self.assertEqual(vwr_login.json()["role"], "viewer")
                self.assertFalse(vwr_login.json()["permissions"]["can_edit_enquiries"])

                # Viewer can read analytics, details, and CSV, but CANNOT edit, delete, or manage users
                self.assertEqual(vwr_client.get("/api/admin/analytics").status_code, 200)
                self.assertEqual(vwr_client.get(f"/api/admin/enquiries/{id1}").status_code, 200)
                self.assertEqual(
                    vwr_client.patch(
                        f"/api/admin/enquiries/{id1}",
                        headers={"X-CSRF-Token": vwr_csrf},
                        json={"status": "reviewed"},
                    ).status_code,
                    403,
                )
                self.assertEqual(
                    vwr_client.post(
                        f"/api/admin/enquiries/{id1}/notes",
                        headers={"X-CSRF-Token": vwr_csrf},
                        json={"note": "Viewer cannot write notes"},
                    ).status_code,
                    403,
                )
                self.assertEqual(vwr_client.get("/api/admin/users").status_code, 403)

                # Manager CAN update CRM fields, all 6 statuses, follow-ups, and notes
                past_date = (datetime.now(timezone.utc) - timedelta(days=2)).strftime("%Y-%m-%d")
                future_date = (datetime.now(timezone.utc) + timedelta(days=3)).strftime("%Y-%m-%d")

                r_patch1 = mgr_client.patch(
                    f"/api/admin/enquiries/{id1}",
                    headers={"X-CSRF-Token": mgr_csrf},
                    json={
                        "status": "In Progress",
                        "priority": "urgent",
                        "follow_up_at": past_date,
                        "internal_notes": "Sent initial architecture proposal.",
                        "log_contact": True,
                    },
                )
                self.assertEqual(r_patch1.status_code, 200)
                self.assertEqual(r_patch1.json()["enquiry"]["status"], "in_progress")
                self.assertEqual(r_patch1.json()["enquiry"]["priority"], "urgent")
                self.assertTrue(r_patch1.json()["enquiry"]["last_contacted_at"])

                r_note = mgr_client.post(
                    f"/api/admin/enquiries/{id1}/notes",
                    headers={"X-CSRF-Token": mgr_csrf},
                    json={"note": "Client confirmed WhatsApp follow-up.", "action_type": "contact_logged", "contact_channel": "whatsapp"},
                )
                self.assertEqual(r_note.status_code, 201)

                # Move id2 -> converted and cb_id -> contacted + future follow-up
                self.assertEqual(
                    mgr_client.patch(
                        f"/api/admin/enquiries/{id2}",
                        headers={"X-CSRF-Token": mgr_csrf},
                        json={"status": "converted"},
                    ).status_code,
                    200,
                )
                self.assertEqual(
                    mgr_client.patch(
                        f"/api/admin/enquiries/{cb_id}",
                        headers={"X-CSRF-Token": mgr_csrf},
                        json={"status": "contacted", "follow_up_at": future_date},
                    ).status_code,
                    200,
                )

                # Manager CANNOT delete enquiries or manage team users
                self.assertEqual(
                    mgr_client.delete(
                        f"/api/admin/enquiries/{cb_id}",
                        headers={"X-CSRF-Token": mgr_csrf},
                    ).status_code,
                    403,
                )
                self.assertEqual(mgr_client.get("/api/admin/users").status_code, 403)

                # Detail endpoint returns timeline + related customer enquiries
                r_detail = owner_client.get(f"/api/admin/enquiries/{id1}")
                self.assertEqual(r_detail.status_code, 200)
                detail_body = r_detail.json()
                self.assertGreaterEqual(len(detail_body["activities"]), 4)
                self.assertEqual(len(detail_body["related_enquiries"]), 1)
                self.assertEqual(detail_body["related_enquiries"][0]["id"], id2)

                # Analytics metrics & trends
                r_ana = owner_client.get("/api/admin/analytics")
                self.assertEqual(r_ana.status_code, 200)
                ana = r_ana.json()
                self.assertEqual(ana["summary"]["total_enquiries"], 3)
                self.assertEqual(ana["summary"]["unique_customers"], 2)
                self.assertEqual(ana["summary"]["converted_enquiries"], 1)
                self.assertEqual(ana["summary"]["conversion_rate"], 33.3)
                self.assertEqual(ana["summary"]["pending_follow_ups"], 2)
                self.assertEqual(ana["summary"]["overdue_follow_ups"], 1)
                self.assertEqual(len(ana["trends"]["daily"]), 14)
                self.assertEqual(len(ana["trends"]["weekly"]), 8)
                self.assertEqual(len(ana["trends"]["monthly"]), 6)

                # Follow-up & priority filtering + CSV formula escaping
                r_overdue = owner_client.get("/api/admin/enquiries", params={"follow_up": "overdue"})
                self.assertEqual([e["id"] for e in r_overdue.json()["enquiries"]], [id1])

                r_csv = vwr_client.get("/api/admin/enquiries/export.csv")
                self.assertEqual(r_csv.status_code, 200)
                self.assertIn("'=FORMULA_TEST", r_csv.text)

                # Owner can delete archived/test enquiry, after verifying archived status works
                self.assertEqual(
                    owner_client.patch(
                        f"/api/admin/enquiries/{cb_id}",
                        headers={"X-CSRF-Token": owner_csrf},
                        json={"status": "archived"},
                    ).status_code,
                    200,
                )
                self.assertEqual(
                    owner_client.delete(
                        f"/api/admin/enquiries/{cb_id}",
                        headers={"X-CSRF-Token": owner_csrf},
                    ).status_code,
                    200,
                )

                # Role downgrade takes effect immediately on existing session
                self.assertEqual(
                    owner_client.patch(
                        f"/api/admin/users/{mgr_id}",
                        headers={"X-CSRF-Token": owner_csrf},
                        json={"role": "viewer"},
                    ).status_code,
                    200,
                )
                self.assertEqual(mgr_client.get("/api/admin/me").json()["role"], "viewer")
                self.assertEqual(
                    mgr_client.patch(
                        f"/api/admin/enquiries/{id1}",
                        headers={"X-CSRF-Token": mgr_csrf},
                        json={"priority": "low"},
                    ).status_code,
                    403,
                )

                # Deactivating a team member revokes their active session and blocks re-login immediately
                self.assertEqual(
                    owner_client.patch(
                        f"/api/admin/users/{mgr_id}",
                        headers={"X-CSRF-Token": owner_csrf},
                        json={"is_active": False},
                    ).status_code,
                    200,
                )
                mock_fb_revoke.assert_called_with("uid-manager-1")
                self.assertEqual(mgr_client.get("/api/admin/me").status_code, 401)
                self.assertEqual(mgr_client.get("/api/admin/enquiries").status_code, 401)
                self.assertEqual(
                    mgr_client.post("/api/admin/login", json={"id_token": "tok-manager-1234"}).status_code,
                    403,
                )

                # Removing viewer revokes their existing session immediately
                self.assertEqual(
                    owner_client.delete(
                        f"/api/admin/users/{vwr_id}",
                        headers={"X-CSRF-Token": owner_csrf},
                    ).status_code,
                    200,
                )
                self.assertEqual(vwr_client.get("/api/admin/me").status_code, 401)

                # Owner account is protected from deletion or deactivation
                owner_row_id = [
                    u["id"] for u in owner_client.get("/api/admin/users").json()["users"] if u["role"] == "owner"
                ][0]
                self.assertEqual(
                    owner_client.patch(
                        f"/api/admin/users/{owner_row_id}",
                        headers={"X-CSRF-Token": owner_csrf},
                        json={"is_active": False},
                    ).status_code,
                    403,
                )
                self.assertEqual(
                    owner_client.delete(
                        f"/api/admin/users/{owner_row_id}",
                        headers={"X-CSRF-Token": owner_csrf},
                    ).status_code,
                    403,
                )

    def test_crm_rbac_analytics_sqlite(self):
        """Full Phase 1 CRM, analytics, callback, and RBAC suite passes on SQLite."""
        with tempfile.TemporaryDirectory() as tmpdir:
            os.environ["DATABASE_PATH"] = str(Path(tmpdir) / "crm_phase1.db")
            self._run_crm_rbac_analytics_suite()

    def test_crm_rbac_analytics_postgres_pooler(self):
        """Full Phase 1 CRM, analytics, callback, and RBAC suite passes on mocked Supabase Postgres."""
        os.environ["ALLOW_REMOTE_DB_IN_DEV"] = "true"
        os.environ["DATABASE_URL"] = "postgresql://postgres.ref:Pass@aws-0-us-east-1.pooler.supabase.com:6543/postgres"
        mem_sqlite = sqlite3.connect(":memory:", check_same_thread=False)
        mem_sqlite.row_factory = sqlite3.Row

        try:
            with patch.object(
                database.psycopg,
                "connect",
                side_effect=lambda conninfo, **kw: _FakePgConnection(mem_sqlite),
            ):
                self._run_crm_rbac_analytics_suite()
        finally:
            mem_sqlite.close()
