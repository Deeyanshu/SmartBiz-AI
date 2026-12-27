"""SmartBiz AI — PostgreSQL (Supabase Transaction Pooler) and SQLite database layer."""

import logging
import os
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

try:
    import psycopg
    from psycopg.rows import dict_row
except ImportError:  # pragma: no cover - handled cleanly if psycopg is not installed
    psycopg = None  # type: ignore[assignment]
    dict_row = None  # type: ignore[assignment]

logger = logging.getLogger(__name__)

ROOT_DIR = Path(__file__).resolve().parent.parent
ENV_PATH = ROOT_DIR / ".env"
DEFAULT_DB_PATH = Path("backend/smartbiz.db")

_INITIALIZED_TARGETS: set[str] = set()


class DatabaseError(RuntimeError):
    """Raised when a database operation fails."""


class AdminAlreadyExistsError(RuntimeError):
    """Raised when attempting first-time setup after an admin already exists."""


def get_database_url() -> str | None:
    """Return the configured PostgreSQL DATABASE_URL from env/.env, or None for SQLite."""
    load_dotenv(dotenv_path=ENV_PATH)
    raw_url = (os.getenv("DATABASE_URL") or "").strip()
    if not raw_url:
        return None
    if raw_url.startswith("postgres://"):
        raw_url = "postgresql://" + raw_url[len("postgres://") :]
    return raw_url


def is_postgres() -> bool:
    """Return True when PostgreSQL (DATABASE_URL) is configured."""
    return get_database_url() is not None


def get_database_path() -> Path:
    """Resolve the configured SQLite database file path."""
    load_dotenv(dotenv_path=ENV_PATH)
    raw_path = (os.getenv("DATABASE_PATH") or "").strip()
    configured = Path(raw_path) if raw_path else DEFAULT_DB_PATH
    if not configured.is_absolute():
        configured = ROOT_DIR / configured
    return configured


def _open_sqlite_connection(db_path: Path) -> sqlite3.Connection:
    """Create a raw SQLite connection after ensuring the parent directory exists."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path, timeout=10)
    conn.row_factory = sqlite3.Row
    return conn


@contextmanager
def _connect_sqlite(db_path: Path) -> Iterator[sqlite3.Connection]:
    """Yield a SQLite connection and always close it cleanly on exit."""
    conn = _open_sqlite_connection(db_path)
    try:
        yield conn
    finally:
        conn.close()


@contextmanager
def _connect_postgres(database_url: str) -> Iterator[Any]:
    """Yield a psycopg v3 connection configured for Supabase Transaction Pooler."""
    if psycopg is None or dict_row is None:
        raise DatabaseError("PostgreSQL driver (psycopg) is not installed.")

    conn = psycopg.connect(
        database_url,
        prepare_threshold=None,
        sslmode="require",
        row_factory=dict_row,
        connect_timeout=10,
    )
    try:
        yield conn
    finally:
        conn.close()


def _ensure_initialized() -> None:
    """Ensure the active database target has its schema initialized."""
    database_url = get_database_url()
    if database_url is not None:
        key = f"pg:{hash(database_url)}"
        if key not in _INITIALIZED_TARGETS:
            init_db()
    else:
        db_path = get_database_path()
        key = f"sqlite:{db_path}"
        if not db_path.exists() or key not in _INITIALIZED_TARGETS:
            init_db()


def init_db() -> str:
    """Create database tables, columns, and indexes safely for PostgreSQL or SQLite."""
    database_url = get_database_url()

    if database_url is not None:
        try:
            with _connect_postgres(database_url) as conn:
                with conn.transaction():
                    conn.execute(
                        """
                        CREATE TABLE IF NOT EXISTS enquiries (
                            id SERIAL PRIMARY KEY,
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
                        CREATE INDEX IF NOT EXISTS idx_enquiries_status
                        ON enquiries (status)
                        """
                    )
                    conn.execute(
                        """
                        CREATE INDEX IF NOT EXISTS idx_enquiries_created_at
                        ON enquiries (created_at DESC, id DESC)
                        """
                    )
                    conn.execute(
                        """
                        CREATE TABLE IF NOT EXISTS admin_users (
                            id SERIAL PRIMARY KEY,
                            username TEXT NOT NULL UNIQUE,
                            password_hash TEXT NOT NULL,
                            firebase_uid TEXT,
                            email TEXT,
                            created_at TEXT NOT NULL
                        )
                        """
                    )
                    conn.execute(
                        "ALTER TABLE admin_users ADD COLUMN IF NOT EXISTS firebase_uid TEXT"
                    )
                    conn.execute(
                        "ALTER TABLE admin_users ADD COLUMN IF NOT EXISTS email TEXT"
                    )
                    conn.execute(
                        """
                        CREATE UNIQUE INDEX IF NOT EXISTS idx_admin_users_firebase_uid
                        ON admin_users (firebase_uid)
                        WHERE firebase_uid IS NOT NULL
                        """
                    )
                    conn.execute(
                        """
                        CREATE TABLE IF NOT EXISTS app_settings (
                            key TEXT PRIMARY KEY,
                            value TEXT NOT NULL,
                            updated_at TEXT NOT NULL
                        )
                        """
                    )
            _INITIALIZED_TARGETS.add(f"pg:{hash(database_url)}")
            return "postgresql"
        except DatabaseError:
            raise
        except Exception as exc:
            logger.error("Failed to initialize PostgreSQL database (%s)", type(exc).__name__)
            raise DatabaseError("Unable to initialize enquiry storage.") from exc

    db_path = get_database_path()
    try:
        with _connect_sqlite(db_path) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS enquiries (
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
                CREATE INDEX IF NOT EXISTS idx_enquiries_status
                ON enquiries (status)
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_enquiries_created_at
                ON enquiries (created_at DESC, id DESC)
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS admin_users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT NOT NULL UNIQUE,
                    password_hash TEXT NOT NULL,
                    firebase_uid TEXT,
                    email TEXT,
                    created_at TEXT NOT NULL
                )
                """
            )
            cols = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(admin_users)").fetchall()
            }
            if "firebase_uid" not in cols:
                conn.execute("ALTER TABLE admin_users ADD COLUMN firebase_uid TEXT")
            if "email" not in cols:
                conn.execute("ALTER TABLE admin_users ADD COLUMN email TEXT")
            conn.execute(
                """
                CREATE UNIQUE INDEX IF NOT EXISTS idx_admin_users_firebase_uid
                ON admin_users (firebase_uid)
                WHERE firebase_uid IS NOT NULL
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS app_settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.commit()
        _INITIALIZED_TARGETS.add(f"sqlite:{db_path}")
        return str(db_path)
    except sqlite3.Error as exc:
        logger.error("Failed to initialize SQLite database (%s)", type(exc).__name__)
        raise DatabaseError("Unable to initialize enquiry storage.") from exc


def save_enquiry(name: str, email: str, service: str, message: str) -> int:
    """Persist a validated customer enquiry and return its generated row ID."""
    _ensure_initialized()
    created_at = datetime.now(timezone.utc).isoformat()
    database_url = get_database_url()

    if database_url is not None:
        try:
            with _connect_postgres(database_url) as conn:
                with conn.transaction():
                    row = conn.execute(
                        """
                        INSERT INTO enquiries (name, email, service, message, status, created_at)
                        VALUES (%s, %s, %s, %s, 'new', %s)
                        RETURNING id
                        """,
                        (name, email, service, message, created_at),
                    ).fetchone()
                    if not row:
                        raise DatabaseError("Unable to save enquiry at this time.")
                    return int(row["id"])
        except DatabaseError:
            raise
        except Exception as exc:
            logger.error("Failed to save enquiry record in PostgreSQL (%s)", type(exc).__name__)
            raise DatabaseError("Unable to save enquiry at this time.") from exc

    db_path = get_database_path()
    try:
        with _connect_sqlite(db_path) as conn:
            cursor = conn.execute(
                """
                INSERT INTO enquiries (name, email, service, message, status, created_at)
                VALUES (?, ?, ?, ?, 'new', ?)
                """,
                (name, email, service, message, created_at),
            )
            conn.commit()
            return int(cursor.lastrowid)
    except sqlite3.Error as exc:
        logger.error("Failed to save enquiry record in SQLite (%s)", type(exc).__name__)
        raise DatabaseError("Unable to save enquiry at this time.") from exc


def _escape_like(term: str) -> str:
    """Escape LIKE/ILIKE wildcard characters."""
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def list_enquiries(
    status_filter: str | None = None,
    search: str | None = None,
) -> tuple[list[dict[str, object]], dict[str, int]]:
    """Return filtered enquiries (newest first) alongside total/new/reviewed counts."""
    _ensure_initialized()
    database_url = get_database_url()
    clean_search = (search or "").strip()

    if database_url is not None:
        where_clauses: list[str] = []
        params: list[object] = []

        if status_filter in {"new", "reviewed"}:
            where_clauses.append("status = %s")
            params.append(status_filter)

        if clean_search:
            pattern = f"%{_escape_like(clean_search)}%"
            where_clauses.append(
                "(name ILIKE %s ESCAPE '\\' OR email ILIKE %s ESCAPE '\\' OR service ILIKE %s ESCAPE '\\' OR message ILIKE %s ESCAPE '\\')"
            )
            params.extend([pattern, pattern, pattern, pattern])

        where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""

        try:
            with _connect_postgres(database_url) as conn:
                counts_row = conn.execute(
                    """
                    SELECT
                        COUNT(*) AS total,
                        COALESCE(SUM(CASE WHEN status = 'new' THEN 1 ELSE 0 END), 0) AS new_count,
                        COALESCE(SUM(CASE WHEN status = 'reviewed' THEN 1 ELSE 0 END), 0) AS reviewed_count
                    FROM enquiries
                    """
                ).fetchone()

                rows = conn.execute(
                    f"""
                    SELECT id, name, email, service, message, status, created_at
                    FROM enquiries
                    {where_sql}
                    ORDER BY created_at DESC, id DESC
                    """,
                    params,
                ).fetchall()
        except DatabaseError:
            raise
        except Exception as exc:
            logger.error("Failed to list enquiries from PostgreSQL (%s)", type(exc).__name__)
            raise DatabaseError("Unable to load enquiries right now.") from exc

        counts = {
            "total": int(counts_row["total"]) if counts_row else 0,
            "new": int(counts_row["new_count"]) if counts_row else 0,
            "reviewed": int(counts_row["reviewed_count"]) if counts_row else 0,
        }
        return [dict(row) for row in rows], counts

    db_path = get_database_path()
    where_clauses = []
    params = []

    if status_filter in {"new", "reviewed"}:
        where_clauses.append("status = ?")
        params.append(status_filter)

    if clean_search:
        pattern = f"%{_escape_like(clean_search)}%"
        where_clauses.append(
            "(name LIKE ? ESCAPE '\\' OR email LIKE ? ESCAPE '\\' OR service LIKE ? ESCAPE '\\' OR message LIKE ? ESCAPE '\\')"
        )
        params.extend([pattern, pattern, pattern, pattern])

    where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""

    try:
        with _connect_sqlite(db_path) as conn:
            counts_row = conn.execute(
                """
                SELECT
                    COUNT(*) AS total,
                    COALESCE(SUM(CASE WHEN status = 'new' THEN 1 ELSE 0 END), 0) AS new_count,
                    COALESCE(SUM(CASE WHEN status = 'reviewed' THEN 1 ELSE 0 END), 0) AS reviewed_count
                FROM enquiries
                """
            ).fetchone()

            rows = conn.execute(
                f"""
                SELECT id, name, email, service, message, status, created_at
                FROM enquiries
                {where_sql}
                ORDER BY created_at DESC, id DESC
                """,
                params,
            ).fetchall()
    except sqlite3.Error as exc:
        logger.error("Failed to list enquiries from SQLite (%s)", type(exc).__name__)
        raise DatabaseError("Unable to load enquiries right now.") from exc

    counts = {
        "total": int(counts_row["total"]) if counts_row else 0,
        "new": int(counts_row["new_count"]) if counts_row else 0,
        "reviewed": int(counts_row["reviewed_count"]) if counts_row else 0,
    }
    return [dict(row) for row in rows], counts


def update_enquiry_status(enquiry_id: int, status: str) -> dict[str, object] | None:
    """Update an enquiry's review status and return the updated row, or None if missing."""
    if status not in {"new", "reviewed"}:
        raise ValueError("Invalid enquiry status.")

    _ensure_initialized()
    database_url = get_database_url()

    if database_url is not None:
        try:
            with _connect_postgres(database_url) as conn:
                with conn.transaction():
                    row = conn.execute(
                        """
                        UPDATE enquiries
                        SET status = %s
                        WHERE id = %s
                        RETURNING id, name, email, service, message, status, created_at
                        """,
                        (status, enquiry_id),
                    ).fetchone()
                    return dict(row) if row else None
        except DatabaseError:
            raise
        except Exception as exc:
            logger.error("Failed to update enquiry status in PostgreSQL (%s)", type(exc).__name__)
            raise DatabaseError("Unable to update enquiry status.") from exc

    db_path = get_database_path()
    try:
        with _connect_sqlite(db_path) as conn:
            cursor = conn.execute(
                "UPDATE enquiries SET status = ? WHERE id = ?",
                (status, enquiry_id),
            )
            conn.commit()
            if cursor.rowcount == 0:
                return None

            row = conn.execute(
                """
                SELECT id, name, email, service, message, status, created_at
                FROM enquiries
                WHERE id = ?
                """,
                (enquiry_id,),
            ).fetchone()
            return dict(row) if row else None
    except sqlite3.Error as exc:
        logger.error("Failed to update enquiry status in SQLite (%s)", type(exc).__name__)
        raise DatabaseError("Unable to update enquiry status.") from exc


def delete_enquiry(enquiry_id: int) -> bool:
    """Delete an enquiry by ID and return True if a row was removed."""
    _ensure_initialized()
    database_url = get_database_url()

    if database_url is not None:
        try:
            with _connect_postgres(database_url) as conn:
                with conn.transaction():
                    cursor = conn.execute(
                        "DELETE FROM enquiries WHERE id = %s",
                        (enquiry_id,),
                    )
                    return bool(cursor.rowcount and cursor.rowcount > 0)
        except DatabaseError:
            raise
        except Exception as exc:
            logger.error("Failed to delete enquiry from PostgreSQL (%s)", type(exc).__name__)
            raise DatabaseError("Unable to delete enquiry.") from exc

    db_path = get_database_path()
    try:
        with _connect_sqlite(db_path) as conn:
            cursor = conn.execute(
                "DELETE FROM enquiries WHERE id = ?",
                (enquiry_id,),
            )
            conn.commit()
            return cursor.rowcount > 0
    except sqlite3.Error as exc:
        logger.error("Failed to delete enquiry from SQLite (%s)", type(exc).__name__)
        raise DatabaseError("Unable to delete enquiry.") from exc


def has_bound_firebase_admin() -> bool:
    """Return True if an administrator record already has a bound Firebase UID."""
    _ensure_initialized()
    database_url = get_database_url()

    if database_url is not None:
        try:
            with _connect_postgres(database_url) as conn:
                row = conn.execute(
                    "SELECT COUNT(*) AS cnt FROM admin_users WHERE firebase_uid IS NOT NULL AND firebase_uid <> ''"
                ).fetchone()
                return bool(row and int(row["cnt"]) > 0)
        except DatabaseError:
            raise
        except Exception as exc:
            logger.error("Failed to check bound Firebase admin in PostgreSQL (%s)", type(exc).__name__)
            raise DatabaseError("Unable to verify administrator enrollment status.") from exc

    db_path = get_database_path()
    try:
        with _connect_sqlite(db_path) as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS cnt FROM admin_users WHERE firebase_uid IS NOT NULL AND firebase_uid <> ''"
            ).fetchone()
            return bool(row and int(row["cnt"]) > 0)
    except sqlite3.Error as exc:
        logger.error("Failed to check bound Firebase admin in SQLite (%s)", type(exc).__name__)
        raise DatabaseError("Unable to verify administrator enrollment status.") from exc


def get_bound_firebase_admin() -> dict[str, str] | None:
    """Return the bound Firebase administrator record, or None if not enrolled yet."""
    _ensure_initialized()
    database_url = get_database_url()

    if database_url is not None:
        try:
            with _connect_postgres(database_url) as conn:
                row = conn.execute(
                    """
                    SELECT id, username, firebase_uid, email
                    FROM admin_users
                    WHERE firebase_uid IS NOT NULL AND firebase_uid <> ''
                    ORDER BY id ASC
                    LIMIT 1
                    """
                ).fetchone()
                if not row:
                    return None
                return {
                    "id": str(row["id"]),
                    "username": str(row["username"]),
                    "firebase_uid": str(row["firebase_uid"]),
                    "email": str(row["email"] or ""),
                }
        except DatabaseError:
            raise
        except Exception as exc:
            logger.error("Failed to load bound Firebase admin in PostgreSQL (%s)", type(exc).__name__)
            raise DatabaseError("Unable to load administrator record.") from exc

    db_path = get_database_path()
    try:
        with _connect_sqlite(db_path) as conn:
            row = conn.execute(
                """
                SELECT id, username, firebase_uid, email
                FROM admin_users
                WHERE firebase_uid IS NOT NULL AND firebase_uid <> ''
                ORDER BY id ASC
                LIMIT 1
                """
            ).fetchone()
            if not row:
                return None
            return {
                "id": str(row["id"]),
                "username": str(row["username"]),
                "firebase_uid": str(row["firebase_uid"]),
                "email": str(row["email"] or ""),
            }
    except sqlite3.Error as exc:
        logger.error("Failed to load bound Firebase admin in SQLite (%s)", type(exc).__name__)
        raise DatabaseError("Unable to load administrator record.") from exc


def bind_firebase_admin(firebase_uid: str, email: str) -> dict[str, str]:
    """Atomically bind a verified Firebase UID to the existing (or new) sole admin row."""
    _ensure_initialized()
    created_at = datetime.now(timezone.utc).isoformat()
    database_url = get_database_url()

    if database_url is not None:
        try:
            with _connect_postgres(database_url) as conn:
                with conn.transaction():
                    conn.execute("LOCK TABLE admin_users IN EXCLUSIVE MODE")
                    bound_row = conn.execute(
                        "SELECT id FROM admin_users WHERE firebase_uid IS NOT NULL AND firebase_uid <> '' LIMIT 1"
                    ).fetchone()
                    if bound_row:
                        raise AdminAlreadyExistsError(
                            "An administrator account is already enrolled."
                        )

                    existing_row = conn.execute(
                        "SELECT id, username FROM admin_users ORDER BY id ASC LIMIT 1"
                    ).fetchone()
                    if existing_row:
                        conn.execute(
                            "UPDATE admin_users SET firebase_uid = %s, email = %s WHERE id = %s",
                            (firebase_uid, email, int(existing_row["id"])),
                        )
                        username = str(existing_row["username"])
                    else:
                        conn.execute(
                            """
                            INSERT INTO admin_users (username, password_hash, firebase_uid, email, created_at)
                            VALUES (%s, 'firebase-auth-managed', %s, %s, %s)
                            """,
                            (email, firebase_uid, email, created_at),
                        )
                        username = email
                    return {"username": username, "firebase_uid": firebase_uid, "email": email}
        except (AdminAlreadyExistsError, DatabaseError):
            raise
        except Exception as exc:
            logger.error("Failed to bind Firebase admin in PostgreSQL (%s)", type(exc).__name__)
            raise DatabaseError("Unable to complete administrator enrollment.") from exc

    db_path = get_database_path()
    conn = _open_sqlite_connection(db_path)
    try:
        conn.isolation_level = None
        conn.execute("BEGIN IMMEDIATE")
        bound_row = conn.execute(
            "SELECT id FROM admin_users WHERE firebase_uid IS NOT NULL AND firebase_uid <> '' LIMIT 1"
        ).fetchone()
        if bound_row:
            conn.execute("ROLLBACK")
            raise AdminAlreadyExistsError("An administrator account is already enrolled.")

        existing_row = conn.execute(
            "SELECT id, username FROM admin_users ORDER BY id ASC LIMIT 1"
        ).fetchone()
        if existing_row:
            conn.execute(
                "UPDATE admin_users SET firebase_uid = ?, email = ? WHERE id = ?",
                (firebase_uid, email, int(existing_row["id"])),
            )
            username = str(existing_row["username"])
        else:
            conn.execute(
                """
                INSERT INTO admin_users (username, password_hash, firebase_uid, email, created_at)
                VALUES (?, 'firebase-auth-managed', ?, ?, ?)
                """,
                (email, firebase_uid, email, created_at),
            )
            username = email
        conn.execute("COMMIT")
        return {"username": username, "firebase_uid": firebase_uid, "email": email}
    except AdminAlreadyExistsError:
        raise
    except sqlite3.Error as exc:
        try:
            conn.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        logger.error("Failed to bind Firebase admin in SQLite (%s)", type(exc).__name__)
        raise DatabaseError("Unable to complete administrator enrollment.") from exc
    finally:
        conn.close()


def get_or_create_secret_key(generator_fn: Callable[[], str]) -> str:
    """Return a persisted secret key from app_settings, generating one if absent."""
    _ensure_initialized()
    database_url = get_database_url()

    if database_url is not None:
        candidate_secret = generator_fn()
        updated_at = datetime.now(timezone.utc).isoformat()
        try:
            with _connect_postgres(database_url) as conn:
                with conn.transaction():
                    conn.execute(
                        """
                        INSERT INTO app_settings (key, value, updated_at)
                        VALUES ('secret_key', %s, %s)
                        ON CONFLICT (key) DO NOTHING
                        """,
                        (candidate_secret, updated_at),
                    )
                    row = conn.execute(
                        "SELECT value FROM app_settings WHERE key = 'secret_key'"
                    ).fetchone()
                    if not row or not str(row["value"]).strip():
                        raise DatabaseError("Unable to configure session signing key.")
                    return str(row["value"]).strip()
        except DatabaseError:
            raise
        except Exception as exc:
            logger.error("Failed to access persisted secret key in PostgreSQL (%s)", type(exc).__name__)
            raise DatabaseError("Unable to configure session signing key.") from exc

    db_path = get_database_path()
    conn = _open_sqlite_connection(db_path)
    try:
        conn.isolation_level = None
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT value FROM app_settings WHERE key = 'secret_key'"
        ).fetchone()
        if row and str(row["value"]).strip():
            conn.execute("COMMIT")
            return str(row["value"]).strip()

        new_secret = generator_fn()
        updated_at = datetime.now(timezone.utc).isoformat()
        conn.execute(
            """
            INSERT OR REPLACE INTO app_settings (key, value, updated_at)
            VALUES ('secret_key', ?, ?)
            """,
            (new_secret, updated_at),
        )
        conn.execute("COMMIT")
        return new_secret
    except sqlite3.Error as exc:
        try:
            conn.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        logger.error("Failed to access persisted secret key in SQLite (%s)", type(exc).__name__)
        raise DatabaseError("Unable to configure session signing key.") from exc
    finally:
        conn.close()


def get_session_version() -> int:
    """Return the current admin session version."""
    _ensure_initialized()
    database_url = get_database_url()

    if database_url is not None:
        try:
            with _connect_postgres(database_url) as conn:
                row = conn.execute(
                    "SELECT value FROM app_settings WHERE key = 'session_version'"
                ).fetchone()
                return int(row["value"]) if row else 1
        except DatabaseError:
            raise
        except Exception as exc:
            logger.error("Failed to load session version in PostgreSQL (%s)", type(exc).__name__)
            raise DatabaseError("Unable to verify session state.") from exc

    db_path = get_database_path()
    try:
        with _connect_sqlite(db_path) as conn:
            row = conn.execute(
                "SELECT value FROM app_settings WHERE key = 'session_version'"
            ).fetchone()
            return int(row["value"]) if row else 1
    except sqlite3.Error as exc:
        logger.error("Failed to load session version in SQLite (%s)", type(exc).__name__)
        raise DatabaseError("Unable to verify session state.") from exc
