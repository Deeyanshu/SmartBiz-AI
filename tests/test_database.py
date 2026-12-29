"""Automated tests for SmartBiz AI PostgreSQL (psycopg v3) and SQLite database modes."""

import os
import re
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend import auth, database
from backend.app import app
from backend.firebase_auth import FirebaseVerificationError


class _PgToSqliteCursor:
    """Minimal cursor wrapper adapting psycopg v3 SQL syntax to an in-memory SQLite test DB."""

    def __init__(self, sqlite_conn: sqlite3.Connection, sql: str, params: tuple | list = ()):
        adapted = sql
        adapted = adapted.replace("SERIAL PRIMARY KEY", "INTEGER PRIMARY KEY AUTOINCREMENT")
        adapted = adapted.replace("ILIKE", "LIKE")
        adapted = re.sub(r"LOCK TABLE\s+[\w,\s]+\s+IN\s+EXCLUSIVE\s+MODE", "SELECT 1", adapted)
        adapted = adapted.replace("%s", "?")

        self._rows: list[dict] = []
        self.rowcount = 0

        if "ON CONFLICT (key) DO NOTHING" in adapted:
            adapted = adapted.replace("INSERT INTO", "INSERT OR IGNORE INTO").replace(
                "ON CONFLICT (key) DO NOTHING", ""
            )
        elif "ON CONFLICT (key) DO UPDATE" in adapted:
            adapted = adapted.replace("INSERT INTO", "INSERT OR REPLACE INTO")
            adapted = re.sub(r"ON CONFLICT\s*\(key\)\s*DO UPDATE.+", "", adapted, flags=re.DOTALL)

        add_col_match = re.match(
            r"^\s*ALTER\s+TABLE\s+(\w+)\s+ADD\s+COLUMN\s+IF\s+NOT\s+EXISTS\s+(\w+)\s+(.+)$",
            adapted.strip(),
            flags=re.IGNORECASE,
        )
        if add_col_match:
            table_name, col_name, col_def = add_col_match.groups()
            cols = {
                row[1]
                for row in sqlite_conn.execute(f"PRAGMA table_info({table_name})").fetchall()
            }
            if col_name in cols:
                self._rows = []
                self.rowcount = 0
                return
            adapted = f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_def}"

        returning_match = re.search(r"\bRETURNING\s+(.+)$", adapted, flags=re.IGNORECASE | re.DOTALL)
        if returning_match and adapted.lstrip().upper().startswith("INSERT"):
            base_sql = adapted[: returning_match.start()].strip()
            tbl_match = re.search(r"\bINSERT\s+(?:OR\s+\w+\s+)?INTO\s+(\w+)", base_sql, flags=re.IGNORECASE)
            table_name = tbl_match.group(1) if tbl_match else "enquiries"
            cur = sqlite_conn.execute(base_sql, params)
            self.rowcount = cur.rowcount
            row = sqlite_conn.execute(
                f"SELECT id FROM {table_name} WHERE id = ?", (cur.lastrowid,)
            ).fetchone()
            self._rows = [dict(row)] if row else []
        elif returning_match and adapted.lstrip().upper().startswith("UPDATE"):
            base_sql = adapted[: returning_match.start()].strip()
            tbl_match = re.search(r"\bUPDATE\s+(\w+)", base_sql, flags=re.IGNORECASE)
            table_name = tbl_match.group(1) if tbl_match else "enquiries"
            cols = returning_match.group(1).strip()
            cur = sqlite_conn.execute(base_sql, params)
            self.rowcount = cur.rowcount
            if cur.rowcount > 0:
                target_id = params[-1]
                row = sqlite_conn.execute(
                    f"SELECT {cols} FROM {table_name} WHERE id = ?", (target_id,)
                ).fetchone()
                self._rows = [dict(row)] if row else []
        else:
            cur = sqlite_conn.execute(adapted, params)
            self.rowcount = cur.rowcount
            if cur.description:
                self._rows = [dict(r) for r in cur.fetchall()]

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self):
        return list(self._rows)


class _FakePgTx:
    def __init__(self, conn):
        self._conn = conn

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        if exc_type:
            self._conn._sqlite.rollback()
        else:
            self._conn._sqlite.commit()
        return False


class _FakePgConnection:
    """In-memory psycopg v3 connection stand-in verifying Transaction Pooler options."""

    def __init__(self, sqlite_conn: sqlite3.Connection):
        self._sqlite = sqlite_conn
        self.closed = False

    def execute(self, sql: str, params=()):
        return _PgToSqliteCursor(self._sqlite, sql, params)

    def transaction(self):
        return _FakePgTx(self)

    def close(self):
        self.closed = True


class SmartBizDatabaseTests(unittest.TestCase):
    def setUp(self):
        database._INITIALIZED_TARGETS.clear()
        auth._REVOKED_JTIS.clear()
        self._orig_env = os.environ.copy()
        self._orig_db_load_dotenv = database.load_dotenv
        self._orig_auth_load_dotenv = auth.load_dotenv
        database.load_dotenv = lambda *a, **kw: False
        auth.load_dotenv = lambda *a, **kw: False
        os.environ.pop("DATABASE_URL", None)
        os.environ["ADMIN_EMAIL"] = "owner@smartbiz-ai.example"
        os.environ["SECRET_KEY"] = "replace-with-a-secure-random-secret"

    def tearDown(self):
        database.load_dotenv = self._orig_db_load_dotenv
        auth.load_dotenv = self._orig_auth_load_dotenv
        os.environ.clear()
        os.environ.update(self._orig_env)
        database._INITIALIZED_TARGETS.clear()

    def _run_full_app_flow(self):
        token_claims = {
            "tok-google-admin": {
                "uid": "firebase-uid-admin-1",
                "email": "owner@smartbiz-ai.example",
                "email_verified": True,
                "provider": "google.com",
                "has_google_identity": True,
            },
            "tok-password-unlinked": {
                "uid": "firebase-uid-unlinked",
                "email": "owner@smartbiz-ai.example",
                "email_verified": True,
                "provider": "password",
                "has_google_identity": False,
            },
            "tok-password-admin": {
                "uid": "firebase-uid-admin-1",
                "email": "owner@smartbiz-ai.example",
                "email_verified": True,
                "provider": "password",
                "has_google_identity": True,
            },
            "tok-wrong-email": {
                "uid": "firebase-uid-other",
                "email": "attacker@example.com",
                "email_verified": True,
                "provider": "google.com",
                "has_google_identity": True,
            },
            "tok-hijack-uid": {
                "uid": "firebase-uid-hijack",
                "email": "owner@smartbiz-ai.example",
                "email_verified": True,
                "provider": "google.com",
                "has_google_identity": True,
            },
        }

        def fake_verify_token(id_token: str) -> dict:
            if id_token not in token_claims:
                raise FirebaseVerificationError("Invalid or expired Firebase authentication token.")
            return dict(token_claims[id_token])

        with patch("backend.auth.verify_firebase_id_token", side_effect=fake_verify_token):
            with patch("backend.auth.is_firebase_session_valid", return_value=True):
                with TestClient(app) as client:
                    # First-time setup status
                    self.assertEqual(
                        client.get("/api/admin/setup-status").json(),
                        {"setup_required": True, "enrolled": False},
                    )

                # Unauthorized email rejected on enrollment and login
                self.assertEqual(
                    client.post(
                        "/api/admin/verify-enrollment-google",
                        json={"id_token": "tok-wrong-email"},
                    ).status_code,
                    403,
                )
                self.assertEqual(
                    client.post(
                        "/api/admin/login",
                        json={"id_token": "tok-wrong-email"},
                    ).status_code,
                    403,
                )

                # Password login without Google ownership blocked before enrollment binds UID
                self.assertEqual(
                    client.post(
                        "/api/admin/login",
                        json={"id_token": "tok-password-unlinked"},
                    ).status_code,
                    403,
                )

                # Invalid token rejected with 401
                self.assertEqual(
                    client.post(
                        "/api/admin/login",
                        json={"id_token": "tok-invalid-123456"},
                    ).status_code,
                    401,
                )

                # Authorized Google verification + enrollment
                r_verify = client.post(
                    "/api/admin/verify-enrollment-google",
                    json={"id_token": "tok-google-admin"},
                )
                self.assertEqual(r_verify.status_code, 200)
                self.assertTrue(r_verify.json()["authorized"])

                r_enroll = client.post(
                    "/api/admin/enroll",
                    json={"id_token": "tok-password-admin"},
                )
                self.assertEqual(r_enroll.status_code, 201)
                self.assertEqual(
                    client.get("/api/admin/setup-status").json(),
                    {"setup_required": False, "enrolled": True},
                )

                # Duplicate enrollment blocked
                self.assertEqual(
                    client.post(
                        "/api/admin/enroll",
                        json={"id_token": "tok-google-admin"},
                    ).status_code,
                    409,
                )
                self.assertEqual(
                    client.post(
                        "/api/admin/verify-enrollment-google",
                        json={"id_token": "tok-google-admin"},
                    ).status_code,
                    409,
                )

                # Logout enrolled session to test fresh sign-in checks
                enroll_csrf = r_enroll.json()["csrf_token"]
                self.assertEqual(
                    client.post(
                        "/api/admin/logout",
                        headers={"X-CSRF-Token": enroll_csrf},
                    ).status_code,
                    200,
                )

                # Unauthenticated admin API rejected
                self.assertEqual(client.get("/api/admin/enquiries").status_code, 401)

                # Different Firebase UID with same email rejected even after login
                self.assertEqual(
                    client.post(
                        "/api/admin/login",
                        json={"id_token": "tok-hijack-uid"},
                    ).status_code,
                    403,
                )

                # Valid login with enrolled Firebase account (Remember Me = True)
                r_login = client.post(
                    "/api/admin/login",
                    json={"id_token": "tok-password-admin", "remember_me": True},
                )
                self.assertEqual(r_login.status_code, 200)
                csrf = r_login.json()["csrf_token"]

                # Create customer enquiries
                r_e1 = client.post(
                    "/api/enquiries",
                    json={
                        "name": "Jordan Lee",
                        "email": "Jordan@Example.com",
                        "service": "AI Customer Support",
                        "message": "Interested in integrating Gemini support on our site.",
                    },
                )
                r_e2 = client.post(
                    "/api/enquiries",
                    json={
                        "name": "Taylor Chen",
                        "email": "taylor@example.com",
                        "service": "Custom Web Development",
                        "message": "Need a responsive corporate website redesign.",
                    },
                )
                self.assertEqual(r_e1.status_code, 201)
                self.assertEqual(r_e2.status_code, 201)
                id1 = r_e1.json()["id"]

                # List & counts
                r_list = client.get("/api/admin/enquiries")
                self.assertEqual(r_list.status_code, 200)
                self.assertEqual(r_list.json()["counts"], {"total": 2, "new": 2, "reviewed": 0})

                # Case-insensitive search
                r_search = client.get("/api/admin/enquiries", params={"search": "jordan"})
                self.assertEqual(r_search.status_code, 200)
                self.assertEqual(len(r_search.json()["enquiries"]), 1)

                # CSRF check
                self.assertEqual(
                    client.patch(f"/api/admin/enquiries/{id1}", json={"status": "reviewed"}).status_code,
                    403,
                )

                # Status update
                r_patch = client.patch(
                    f"/api/admin/enquiries/{id1}",
                    json={"status": "reviewed"},
                    headers={"X-CSRF-Token": csrf},
                )
                self.assertEqual(r_patch.status_code, 200)
                self.assertEqual(r_patch.json()["enquiry"]["status"], "reviewed")

                # Filter by reviewed
                r_rev = client.get("/api/admin/enquiries", params={"status": "reviewed"})
                self.assertEqual(r_rev.status_code, 200)
                self.assertEqual(r_rev.json()["counts"], {"total": 2, "new": 1, "reviewed": 1})
                self.assertEqual(len(r_rev.json()["enquiries"]), 1)

                # Delete enquiry
                r_del = client.delete(
                    f"/api/admin/enquiries/{id1}",
                    headers={"X-CSRF-Token": csrf},
                )
                self.assertEqual(r_del.status_code, 200)
                self.assertEqual(
                    client.get("/api/admin/enquiries").json()["counts"],
                    {"total": 1, "new": 1, "reviewed": 0},
                )

                # Logout & revocation
                self.assertEqual(
                    client.post("/api/admin/logout", headers={"X-CSRF-Token": csrf}).status_code,
                    200,
                )
                self.assertEqual(client.get("/api/admin/enquiries").status_code, 401)

    def test_sqlite_fallback_full_flow(self):
        """When DATABASE_URL is unset, SmartBiz AI uses SQLite fallback seamlessly."""
        with tempfile.TemporaryDirectory() as tmpdir:
            os.environ["DATABASE_PATH"] = str(Path(tmpdir) / "fallback.db")
            self.assertFalse(database.is_postgres())
            self._run_full_app_flow()

    def test_postgres_transaction_pooler_mode_full_flow(self):
        """When DATABASE_URL is set, SmartBiz AI uses psycopg v3 with Transaction Pooler flags."""
        pooler_url = "postgres://postgres.demo:SecretPass@aws-0-us-east-1.pooler.supabase.com:6543/postgres"
        os.environ["ALLOW_REMOTE_DB_IN_DEV"] = "true"
        os.environ["DATABASE_URL"] = pooler_url
        self.assertTrue(database.is_postgres())
        self.assertTrue(database.get_database_url().startswith("postgresql://"))

        mem_sqlite = sqlite3.connect(":memory:", check_same_thread=False)
        mem_sqlite.row_factory = sqlite3.Row
        connect_calls: list[dict] = []

        def fake_connect(conninfo, **kwargs):
            connect_calls.append({"conninfo": conninfo, "kwargs": kwargs})
            return _FakePgConnection(mem_sqlite)

        try:
            with patch.object(database.psycopg, "connect", side_effect=fake_connect):
                self._run_full_app_flow()

            self.assertGreater(len(connect_calls), 0)
            for call in connect_calls:
                self.assertTrue(call["conninfo"].startswith("postgresql://"))
                self.assertIsNone(call["kwargs"].get("prepare_threshold"))
                self.assertEqual(call["kwargs"].get("sslmode"), "require")
                self.assertEqual(call["kwargs"].get("connect_timeout"), 10)
                self.assertIs(call["kwargs"].get("row_factory"), database.dict_row)
        finally:
            mem_sqlite.close()

    def test_postgres_errors_do_not_expose_database_url(self):
        """Database failures must never expose DATABASE_URL credentials in errors or responses."""
        secret_url = "postgresql://postgres.ref:SuperSecretDBPass123@aws-0-eu.pooler.supabase.com:6543/postgres"
        os.environ["ALLOW_REMOTE_DB_IN_DEV"] = "true"
        os.environ["DATABASE_URL"] = secret_url

        def failing_connect(*_args, **_kwargs):
            raise RuntimeError(f"Connection failed for {secret_url}")

        with patch.object(database.psycopg, "connect", side_effect=failing_connect):
            with self.assertRaises(database.DatabaseError) as ctx:
                database.init_db()
            self.assertNotIn("SuperSecretDBPass123", str(ctx.exception))
            self.assertNotIn("pooler.supabase.com", str(ctx.exception))

            client = TestClient(app, raise_server_exceptions=False)
            resp = client.post(
                "/api/enquiries",
                json={
                    "name": "Alex Morgan",
                    "email": "alex@example.com",
                    "service": "Custom Web Development",
                    "message": "Testing error safety when database is unreachable.",
                },
            )
            self.assertEqual(resp.status_code, 500)
            self.assertNotIn("SuperSecretDBPass123", resp.text)
            self.assertNotIn("pooler.supabase.com", resp.text)


if __name__ == "__main__":
    unittest.main()
