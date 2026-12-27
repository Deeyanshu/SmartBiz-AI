"""SmartBiz AI — SQLite database setup and enquiry persistence."""

import logging
import os
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

logger = logging.getLogger(__name__)

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = Path("backend/smartbiz.db")


class DatabaseError(RuntimeError):
    """Raised when a local database operation fails."""


class AdminAlreadyExistsError(RuntimeError):
    """Raised when attempting first-time setup after an admin already exists."""


def get_database_path() -> Path:
    """Resolve the configured SQLite database file path."""
    raw_path = (os.getenv("DATABASE_PATH") or "").strip()
    configured = Path(raw_path) if raw_path else DEFAULT_DB_PATH
    if not configured.is_absolute():
        configured = ROOT_DIR / configured
    return configured


def _open_connection(db_path: Path) -> sqlite3.Connection:
    """Create a raw SQLite connection after ensuring the parent directory exists."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path, timeout=10)
    conn.row_factory = sqlite3.Row
    return conn


@contextmanager
def _connect(db_path: Path) -> Iterator[sqlite3.Connection]:
    """Yield a SQLite connection and always close it cleanly on exit."""
    conn = _open_connection(db_path)
    try:
        yield conn
    finally:
        conn.close()


def init_db() -> Path:
    """Create the SQLite database file and enquiries table if missing."""
    db_path = get_database_path()
    try:
        with _connect(db_path) as conn:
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
                CREATE TABLE IF NOT EXISTS admin_users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT NOT NULL UNIQUE,
                    password_hash TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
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
    except sqlite3.Error as exc:
        logger.error("Failed to initialize enquiries database (%s)", type(exc).__name__)
        raise DatabaseError("Unable to initialize enquiry storage.") from exc

    return db_path


def save_enquiry(name: str, email: str, service: str, message: str) -> int:
    """Persist a validated customer enquiry and return its generated row ID."""
    db_path = init_db()
    created_at = datetime.now(timezone.utc).isoformat()

    try:
        with _connect(db_path) as conn:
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
        logger.error("Failed to save enquiry record (%s)", type(exc).__name__)
        raise DatabaseError("Unable to save enquiry at this time.") from exc


def _escape_like(term: str) -> str:
    """Escape SQLite LIKE wildcard characters."""
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def list_enquiries(
    status_filter: str | None = None,
    search: str | None = None,
) -> tuple[list[dict[str, object]], dict[str, int]]:
    """Return filtered enquiries (newest first) alongside total/new/reviewed counts."""
    db_path = init_db()
    where_clauses: list[str] = []
    params: list[object] = []

    if status_filter in {"new", "reviewed"}:
        where_clauses.append("status = ?")
        params.append(status_filter)

    clean_search = (search or "").strip()
    if clean_search:
        pattern = f"%{_escape_like(clean_search)}%"
        where_clauses.append(
            "(name LIKE ? ESCAPE '\\' OR email LIKE ? ESCAPE '\\' OR service LIKE ? ESCAPE '\\' OR message LIKE ? ESCAPE '\\')"
        )
        params.extend([pattern, pattern, pattern, pattern])

    where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""

    try:
        with _connect(db_path) as conn:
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
        logger.error("Failed to list enquiries (%s)", type(exc).__name__)
        raise DatabaseError("Unable to load enquiries right now.") from exc

    counts = {
        "total": int(counts_row["total"]) if counts_row else 0,
        "new": int(counts_row["new_count"]) if counts_row else 0,
        "reviewed": int(counts_row["reviewed_count"]) if counts_row else 0,
    }
    enquiries = [dict(row) for row in rows]
    return enquiries, counts


def update_enquiry_status(enquiry_id: int, status: str) -> dict[str, object] | None:
    """Update an enquiry's review status and return the updated row, or None if missing."""
    if status not in {"new", "reviewed"}:
        raise ValueError("Invalid enquiry status.")

    db_path = init_db()
    try:
        with _connect(db_path) as conn:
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
        logger.error("Failed to update enquiry status (%s)", type(exc).__name__)
        raise DatabaseError("Unable to update enquiry status.") from exc


def delete_enquiry(enquiry_id: int) -> bool:
    """Delete an enquiry by ID and return True if a row was removed."""
    db_path = init_db()
    try:
        with _connect(db_path) as conn:
            cursor = conn.execute(
                "DELETE FROM enquiries WHERE id = ?",
                (enquiry_id,),
            )
            conn.commit()
            return cursor.rowcount > 0
    except sqlite3.Error as exc:
        logger.error("Failed to delete enquiry (%s)", type(exc).__name__)
        raise DatabaseError("Unable to delete enquiry.") from exc


def has_admin_user() -> bool:
    """Return True if at least one admin user exists in SQLite."""
    db_path = init_db()
    try:
        with _connect(db_path) as conn:
            row = conn.execute("SELECT COUNT(*) AS cnt FROM admin_users").fetchone()
            return bool(row and int(row["cnt"]) > 0)
    except sqlite3.Error as exc:
        logger.error("Failed to check admin account status (%s)", type(exc).__name__)
        raise DatabaseError("Unable to verify admin setup status.") from exc


def get_admin_user() -> dict[str, str] | None:
    """Return the first configured admin record from SQLite for backend verification."""
    db_path = init_db()
    try:
        with _connect(db_path) as conn:
            row = conn.execute(
                "SELECT username, password_hash FROM admin_users ORDER BY id ASC LIMIT 1"
            ).fetchone()
            if not row:
                return None
            return {
                "username": str(row["username"]),
                "password_hash": str(row["password_hash"]),
            }
    except sqlite3.Error as exc:
        logger.error("Failed to load admin record (%s)", type(exc).__name__)
        raise DatabaseError("Unable to load admin credentials.") from exc


def create_first_admin(username: str, password_hash: str) -> None:
    """Atomically insert the sole admin user if no admin exists yet."""
    db_path = init_db()
    created_at = datetime.now(timezone.utc).isoformat()
    conn = _open_connection(db_path)
    try:
        conn.isolation_level = None
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT COUNT(*) AS cnt FROM admin_users").fetchone()
        if row and int(row["cnt"]) > 0:
            conn.execute("ROLLBACK")
            raise AdminAlreadyExistsError("An administrator account is already configured.")

        conn.execute(
            """
            INSERT INTO admin_users (username, password_hash, created_at)
            VALUES (?, ?, ?)
            """,
            (username, password_hash, created_at),
        )
        conn.execute("COMMIT")
    except AdminAlreadyExistsError:
        raise
    except sqlite3.Error as exc:
        try:
            conn.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        logger.error("Failed to create admin account (%s)", type(exc).__name__)
        raise DatabaseError("Unable to complete admin setup.") from exc
    finally:
        conn.close()


def get_or_create_secret_key(generator_fn: Callable[[], str]) -> str:
    """Return a persisted secret key from SQLite app_settings, generating one if absent."""
    db_path = init_db()
    conn = _open_connection(db_path)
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
        logger.error("Failed to access persisted secret key (%s)", type(exc).__name__)
        raise DatabaseError("Unable to configure session signing key.") from exc
    finally:
        conn.close()
