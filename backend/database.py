"""SmartBiz AI — PostgreSQL (Supabase) & SQLite persistence for CRM, analytics, and RBAC."""

import logging
import os
import re
import sqlite3
from collections import Counter, defaultdict
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Iterator
from urllib.parse import urlsplit

from dotenv import load_dotenv

try:
    import psycopg
    from psycopg.rows import dict_row
except ImportError:  # pragma: no cover - fallback when psycopg is unavailable
    psycopg = None  # type: ignore[assignment]
    dict_row = None  # type: ignore[assignment]

logger = logging.getLogger(__name__)

ROOT_DIR = Path(__file__).resolve().parent.parent
ENV_PATH = ROOT_DIR / ".env"
DEFAULT_DB_PATH = ROOT_DIR / "backend" / "smartbiz.db"

ENQUIRY_STATUSES = (
    "new",
    "reviewed",
    "contacted",
    "in_progress",
    "converted",
    "archived",
)
ENQUIRY_PRIORITIES = ("low", "normal", "high", "urgent")
PREFERRED_CHANNELS = ("email", "phone", "whatsapp")
ENQUIRY_SOURCES = (
    "home_form",
    "contact_form",
    "callback_request",
    "chatbot",
    "admin_manual",
)
USER_ROLES = ("owner", "manager", "viewer")

_ENQUIRY_COLUMNS = (
    ("phone", "TEXT NOT NULL DEFAULT ''"),
    ("company", "TEXT NOT NULL DEFAULT ''"),
    ("preferred_contact", "TEXT NOT NULL DEFAULT 'email'"),
    ("source", "TEXT NOT NULL DEFAULT 'contact_form'"),
    ("priority", "TEXT NOT NULL DEFAULT 'normal'"),
    ("internal_notes", "TEXT NOT NULL DEFAULT ''"),
    ("follow_up_at", "TEXT NOT NULL DEFAULT ''"),
    ("last_contacted_at", "TEXT NOT NULL DEFAULT ''"),
    ("updated_at", "TEXT NOT NULL DEFAULT ''"),
)

_ADMIN_USER_COLUMNS = (
    ("firebase_uid", "TEXT"),
    ("email", "TEXT"),
    ("role", "TEXT NOT NULL DEFAULT 'owner'"),
    ("display_name", "TEXT NOT NULL DEFAULT ''"),
    ("is_active", "INTEGER NOT NULL DEFAULT 1"),
    ("last_login_at", "TEXT NOT NULL DEFAULT ''"),
    ("updated_at", "TEXT NOT NULL DEFAULT ''"),
    ("created_by", "TEXT NOT NULL DEFAULT ''"),
)

_INITIALIZED_TARGETS: set[str] = set()


class DatabaseError(RuntimeError):
    """Raised when reading or writing database records fails."""


class AdminAlreadyExistsError(ValueError):
    """Raised when attempting to enroll an administrator when one already exists."""


class UserAlreadyExistsError(ValueError):
    """Raised when attempting to add a duplicate team member email."""


class OwnerProtectedError(PermissionError):
    """Raised when attempting to deactivate, downgrade, or remove the primary owner."""


def normalize_enquiry_status(value: str) -> str:
    """Normalize a human or canonical status string into one of the six allowed statuses."""
    cleaned = re.sub(r"[\s-]+", "_", (value or "").strip().lower())
    if cleaned not in ENQUIRY_STATUSES:
        raise ValueError(
            "Invalid status. Allowed values: new, reviewed, contacted, in_progress, converted, archived."
        )
    return cleaned


def normalize_priority(value: str) -> str:
    cleaned = (value or "").strip().lower()
    if cleaned not in ENQUIRY_PRIORITIES:
        raise ValueError("Invalid priority. Allowed values: low, normal, high, urgent.")
    return cleaned


def normalize_channel(value: str) -> str:
    cleaned = (value or "").strip().lower()
    if cleaned not in PREFERRED_CHANNELS:
        raise ValueError(
            "Invalid preferred contact channel. Allowed values: email, phone, whatsapp."
        )
    return cleaned


def normalize_user_role(value: str, *, allow_owner: bool = False) -> str:
    cleaned = (value or "").strip().lower()
    allowed = USER_ROLES if allow_owner else ("manager", "viewer")
    if cleaned not in allowed:
        raise ValueError(f"Invalid role. Allowed values: {', '.join(allowed)}.")
    return cleaned


def is_production_environment() -> bool:
    """Return True when running in a deployed production environment."""
    app_env = (os.getenv("APP_ENV") or "").strip().lower()
    render_flag = (os.getenv("RENDER") or "").strip().lower()
    return app_env in {"production", "prod"} or render_flag == "true"


def _is_local_database_target(raw_url: str) -> bool:
    """Return True when the PostgreSQL URL targets a local loopback host."""
    try:
        hostname = (urlsplit(raw_url).hostname or "").strip().lower()
    except ValueError:
        hostname = ""
    if hostname in {"localhost", "127.0.0.1", "::1"}:
        return True
    return bool(
        re.search(
            r"(?:^|\s)host\s*=\s*(localhost|127\.0\.0\.1|::1)(?:\s|$)",
            raw_url,
            re.IGNORECASE,
        )
    )


def get_database_url() -> str | None:
    """Return a normalized PostgreSQL URL from DATABASE_URL, or None for SQLite fallback."""
    load_dotenv(dotenv_path=ENV_PATH)
    raw_url = (os.getenv("DATABASE_URL") or "").strip()
    if not raw_url:
        return None
    if raw_url.startswith("postgres://"):
        raw_url = "postgresql://" + raw_url[len("postgres://") :]

    allow_remote_dev = (os.getenv("ALLOW_REMOTE_DB_IN_DEV") or "").strip().lower() == "true"
    if (
        not is_production_environment()
        and not allow_remote_dev
        and not _is_local_database_target(raw_url)
    ):
        raise DatabaseError(
            "Refusing to connect to a remote DATABASE_URL outside production. "
            "Use local SQLite, connect to localhost PostgreSQL, or set APP_ENV=production / RENDER=true."
        )
    return raw_url


def _assert_sqlite_allowed() -> None:
    """Block silent SQLite fallback when running in production without DATABASE_URL."""
    if is_production_environment():
        raise DatabaseError(
            "DATABASE_URL is required in production; SQLite fallback is disabled."
        )


def is_postgres() -> bool:
    """Return True when PostgreSQL (DATABASE_URL) is configured."""
    return get_database_url() is not None


def get_database_path() -> Path:
    """Resolve the configured SQLite database file path (non-production only)."""
    load_dotenv(dotenv_path=ENV_PATH)
    _assert_sqlite_allowed()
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


class _UnifiedDbSession:
    """Thin parameterized query adapter over a single PostgreSQL or SQLite transaction."""

    def __init__(self, conn: Any, *, pg_mode: bool):
        self.conn = conn
        self.pg_mode = pg_mode

    def _adapt_sql(self, sql: str) -> str:
        if self.pg_mode:
            return sql
        adapted = sql.replace("ILIKE", "LIKE").replace("%s", "?")
        return adapted

    def execute(self, sql: str, params: tuple[Any, ...] | list[Any] = ()) -> Any:
        adapted = self._adapt_sql(sql)
        return self.conn.execute(adapted, params)

    def fetchone(self, sql: str, params: tuple[Any, ...] | list[Any] = ()) -> dict[str, Any] | None:
        row = self.execute(sql, params).fetchone()
        return dict(row) if row is not None else None

    def fetchall(self, sql: str, params: tuple[Any, ...] | list[Any] = ()) -> list[dict[str, Any]]:
        rows = self.execute(sql, params).fetchall()
        return [dict(r) for r in rows]

    def insert_returning_id(self, pg_sql: str, params: tuple[Any, ...] | list[Any]) -> int:
        if self.pg_mode:
            row = self.conn.execute(pg_sql, params).fetchone()
            if not row:
                raise DatabaseError("Insert did not return a row ID.")
            return int(row["id"])
        sqlite_sql = re.sub(r"\s+RETURNING\s+id\s*$", "", pg_sql.strip(), flags=re.IGNORECASE)
        cur = self.execute(sqlite_sql, params)
        return int(cur.lastrowid)


@contextmanager
def _db_transaction(
    *,
    ensure_init: bool = True,
    error_message: str = "Database operation failed.",
) -> Iterator[_UnifiedDbSession]:
    """Open an isolated transaction for either PostgreSQL or SQLite."""
    if ensure_init:
        _ensure_initialized()

    database_url = get_database_url()
    if database_url is not None:
        try:
            with _connect_postgres(database_url) as conn:
                with conn.transaction():
                    yield _UnifiedDbSession(conn, pg_mode=True)
        except (DatabaseError, AdminAlreadyExistsError, UserAlreadyExistsError, OwnerProtectedError, ValueError):
            raise
        except Exception as exc:
            logger.error("%s (%s)", error_message, type(exc).__name__)
            raise DatabaseError(error_message) from exc
        return

    db_path = get_database_path()
    conn = _open_sqlite_connection(db_path)
    try:
        conn.isolation_level = None
        conn.execute("BEGIN IMMEDIATE")
        session = _UnifiedDbSession(conn, pg_mode=False)
        yield session
        conn.execute("COMMIT")
    except (DatabaseError, AdminAlreadyExistsError, UserAlreadyExistsError, OwnerProtectedError, ValueError):
        try:
            conn.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        raise
    except sqlite3.Error as exc:
        try:
            conn.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        logger.error("%s (%s)", error_message, type(exc).__name__)
        raise DatabaseError(error_message) from exc
    finally:
        conn.close()


def _ensure_initialized() -> None:
    """Ensure the active database target has its schema and additive columns initialized."""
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


def _add_missing_columns(
    session: _UnifiedDbSession,
    table_name: str,
    columns: tuple[tuple[str, str], ...],
) -> None:
    """Add new columns safely without modifying or deleting existing records."""
    if session.pg_mode:
        for col_name, col_def in columns:
            session.execute(
                f"ALTER TABLE {table_name} ADD COLUMN IF NOT EXISTS {col_name} {col_def}"
            )
        return

    existing = {
        row["name"]
        for row in session.fetchall(f"PRAGMA table_info({table_name})")
    }
    for col_name, col_def in columns:
        if col_name not in existing:
            session.execute(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_def}")


def init_db() -> str:
    """Create database tables, additive columns, and indexes safely for PostgreSQL or SQLite."""
    database_url = get_database_url()
    pg_mode = database_url is not None
    pk_type = "SERIAL PRIMARY KEY" if pg_mode else "INTEGER PRIMARY KEY AUTOINCREMENT"

    with _db_transaction(ensure_init=False, error_message="Unable to initialize enquiry storage.") as db:
        db.execute(
            f"""
            CREATE TABLE IF NOT EXISTS enquiries (
                id {pk_type},
                name TEXT NOT NULL,
                email TEXT NOT NULL,
                service TEXT NOT NULL,
                message TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'new',
                created_at TEXT NOT NULL
            )
            """
        )
        _add_missing_columns(db, "enquiries", _ENQUIRY_COLUMNS)

        db.execute(
            "CREATE INDEX IF NOT EXISTS idx_enquiries_status ON enquiries (status)"
        )
        db.execute(
            "CREATE INDEX IF NOT EXISTS idx_enquiries_created_at ON enquiries (created_at DESC, id DESC)"
        )
        db.execute(
            "CREATE INDEX IF NOT EXISTS idx_enquiries_priority ON enquiries (priority)"
        )
        db.execute(
            "CREATE INDEX IF NOT EXISTS idx_enquiries_follow_up_at ON enquiries (follow_up_at)"
        )

        db.execute(
            f"""
            CREATE TABLE IF NOT EXISTS enquiry_activities (
                id {pk_type},
                enquiry_id INTEGER NOT NULL,
                actor_email TEXT NOT NULL DEFAULT '',
                actor_role TEXT NOT NULL DEFAULT 'system',
                action_type TEXT NOT NULL,
                summary TEXT NOT NULL DEFAULT '',
                details TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            )
            """
        )
        db.execute(
            "CREATE INDEX IF NOT EXISTS idx_enquiry_activities_enquiry_id ON enquiry_activities (enquiry_id, created_at DESC, id DESC)"
        )

        db.execute(
            f"""
            CREATE TABLE IF NOT EXISTS admin_users (
                id {pk_type},
                username TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                firebase_uid TEXT,
                email TEXT,
                created_at TEXT NOT NULL
            )
            """
        )
        _add_missing_columns(db, "admin_users", _ADMIN_USER_COLUMNS)

        db.execute(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS idx_admin_users_firebase_uid
            ON admin_users (firebase_uid)
            WHERE firebase_uid IS NOT NULL
            """
        )
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS app_settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )

    if pg_mode and database_url is not None:
        _INITIALIZED_TARGETS.add(f"pg:{hash(database_url)}")
        return "postgresql"

    db_path = get_database_path()
    _INITIALIZED_TARGETS.add(f"sqlite:{db_path}")
    return str(db_path)


def _record_activity(
    db: _UnifiedDbSession,
    *,
    enquiry_id: int,
    actor_email: str,
    actor_role: str,
    action_type: str,
    summary: str,
    details: str = "",
    created_at: str | None = None,
) -> dict[str, Any]:
    ts = created_at or datetime.now(timezone.utc).isoformat()
    activity_id = db.insert_returning_id(
        """
        INSERT INTO enquiry_activities
            (enquiry_id, actor_email, actor_role, action_type, summary, details, created_at)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
        RETURNING id
        """,
        (enquiry_id, actor_email, actor_role, action_type, summary, details, ts),
    )
    return {
        "id": activity_id,
        "enquiry_id": enquiry_id,
        "actor_email": actor_email,
        "actor_role": actor_role,
        "action_type": action_type,
        "summary": summary,
        "details": details,
        "created_at": ts,
    }


def save_enquiry(
    name: str,
    email: str,
    service: str,
    message: str,
    *,
    phone: str = "",
    company: str = "",
    preferred_contact: str = "email",
    source: str = "contact_form",
    priority: str = "normal",
    action_type: str = "created",
    activity_summary: str = "Enquiry submitted from website.",
) -> int:
    """Persist a validated customer enquiry or callback request alongside its initial activity."""
    created_at = datetime.now(timezone.utc).isoformat()
    clean_channel = normalize_channel(preferred_contact)
    clean_priority = normalize_priority(priority)
    clean_source = source if source in ENQUIRY_SOURCES else "contact_form"

    with _db_transaction(error_message="Unable to save enquiry at this time.") as db:
        enquiry_id = db.insert_returning_id(
            """
            INSERT INTO enquiries (
                name, email, phone, company, preferred_contact, service,
                source, priority, message, status, internal_notes,
                follow_up_at, last_contacted_at, created_at, updated_at
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 'new', '', '', '', %s, %s)
            RETURNING id
            """,
            (
                name,
                email,
                phone,
                company,
                clean_channel,
                service,
                clean_source,
                clean_priority,
                message,
                created_at,
                created_at,
            ),
        )
        _record_activity(
            db,
            enquiry_id=enquiry_id,
            actor_email=email or phone or "visitor",
            actor_role="customer",
            action_type=action_type,
            summary=activity_summary,
            details=f"Service: {service} | Channel: {clean_channel}",
            created_at=created_at,
        )
        return enquiry_id


def _escape_like(term: str) -> str:
    """Escape LIKE/ILIKE wildcard characters."""
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _parse_follow_up_date(raw_value: str) -> datetime | None:
    """Parse an ISO date or datetime follow-up string as UTC midnight/datetime."""
    cleaned = (raw_value or "").strip()
    if not cleaned:
        return None
    try:
        if len(cleaned) == 10 and re.match(r"^\d{4}-\d{2}-\d{2}$", cleaned):
            return datetime.fromisoformat(cleaned).replace(tzinfo=timezone.utc) + timedelta(days=1) - timedelta(seconds=1)
        dt = datetime.fromisoformat(cleaned.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        return None


def _is_follow_up_pending(row: dict[str, Any]) -> bool:
    return bool((row.get("follow_up_at") or "").strip()) and row.get("status") not in (
        "converted",
        "archived",
    )


def _is_follow_up_overdue(row: dict[str, Any], now_utc: datetime) -> bool:
    if not _is_follow_up_pending(row):
        return False
    parsed = _parse_follow_up_date(str(row.get("follow_up_at") or ""))
    return bool(parsed is not None and parsed < now_utc)


def list_enquiries(
    status_filter: str | None = None,
    search: str | None = None,
    *,
    service_filter: str | None = None,
    priority_filter: str | None = None,
    source_filter: str | None = None,
    follow_up_filter: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
) -> tuple[list[dict[str, object]], dict[str, int]]:
    """Return filtered enquiries (newest first) alongside summary counts."""
    clean_search = (search or "").strip()
    where_clauses: list[str] = []
    params: list[object] = []

    if status_filter and status_filter in ENQUIRY_STATUSES:
        where_clauses.append("status = %s")
        params.append(status_filter)

    if service_filter and service_filter.strip() and service_filter.strip().lower() != "all":
        where_clauses.append("service = %s")
        params.append(service_filter.strip())

    if priority_filter and priority_filter in ENQUIRY_PRIORITIES:
        where_clauses.append("priority = %s")
        params.append(priority_filter)

    if source_filter and source_filter in ENQUIRY_SOURCES:
        where_clauses.append("source = %s")
        params.append(source_filter)

    if date_from and date_from.strip():
        where_clauses.append("created_at >= %s")
        params.append(date_from.strip())

    if date_to and date_to.strip():
        bound_to = date_to.strip()
        if len(bound_to) == 10:
            bound_to = f"{bound_to}T23:59:59.999999+00:00"
        where_clauses.append("created_at <= %s")
        params.append(bound_to)

    if clean_search:
        pattern = f"%{_escape_like(clean_search)}%"
        where_clauses.append(
            "(name ILIKE %s ESCAPE '\\' OR email ILIKE %s ESCAPE '\\' "
            "OR phone ILIKE %s ESCAPE '\\' OR company ILIKE %s ESCAPE '\\' "
            "OR service ILIKE %s ESCAPE '\\' OR message ILIKE %s ESCAPE '\\' "
            "OR internal_notes ILIKE %s ESCAPE '\\')"
        )
        params.extend([pattern] * 7)

    where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""

    with _db_transaction(error_message="Unable to load enquiries right now.") as db:
        counts_row = db.fetchone(
            """
            SELECT
                COUNT(*) AS total,
                COALESCE(SUM(CASE WHEN status = 'new' THEN 1 ELSE 0 END), 0) AS new_count,
                COALESCE(SUM(CASE WHEN status = 'reviewed' THEN 1 ELSE 0 END), 0) AS reviewed_count
            FROM enquiries
            """
        )
        rows = db.fetchall(
            f"""
            SELECT
                id, name, email, phone, company, preferred_contact, service,
                source, priority, message, status, internal_notes,
                follow_up_at, last_contacted_at, created_at, updated_at
            FROM enquiries
            {where_sql}
            ORDER BY created_at DESC, id DESC
            """,
            params,
        )

    now_utc = datetime.now(timezone.utc)
    if follow_up_filter == "pending":
        rows = [r for r in rows if _is_follow_up_pending(r)]
    elif follow_up_filter == "overdue":
        rows = [r for r in rows if _is_follow_up_overdue(r, now_utc)]
    elif follow_up_filter == "unscheduled":
        rows = [r for r in rows if not (r.get("follow_up_at") or "").strip()]

    counts = {
        "total": int(counts_row["total"]) if counts_row else 0,
        "new": int(counts_row["new_count"]) if counts_row else 0,
        "reviewed": int(counts_row["reviewed_count"]) if counts_row else 0,
    }
    return rows, counts


def get_status_breakdown() -> dict[str, int]:
    """Return counts across all six CRM enquiry statuses."""
    counts = {status: 0 for status in ENQUIRY_STATUSES}
    with _db_transaction(error_message="Unable to load enquiry breakdown.") as db:
        rows = db.fetchall("SELECT status, COUNT(*) AS cnt FROM enquiries GROUP BY status")
    for row in rows:
        key = str(row["status"])
        if key in counts:
            counts[key] = int(row["cnt"])
    counts["total"] = sum(counts.values())
    return counts


def get_enquiry_detail(enquiry_id: int) -> dict[str, Any] | None:
    """Return full enquiry details, chronological activity history, and related customer enquiries."""
    with _db_transaction(error_message="Unable to load customer enquiry details.") as db:
        enquiry = db.fetchone(
            """
            SELECT
                id, name, email, phone, company, preferred_contact, service,
                source, priority, message, status, internal_notes,
                follow_up_at, last_contacted_at, created_at, updated_at
            FROM enquiries
            WHERE id = %s
            """,
            (enquiry_id,),
        )
        if not enquiry:
            return None

        activities = db.fetchall(
            """
            SELECT id, enquiry_id, actor_email, actor_role, action_type, summary, details, created_at
            FROM enquiry_activities
            WHERE enquiry_id = %s
            ORDER BY created_at DESC, id DESC
            """,
            (enquiry_id,),
        )

        related: list[dict[str, Any]] = []
        clean_email = str(enquiry.get("email") or "").strip().lower()
        clean_phone = re.sub(r"\D", "", str(enquiry.get("phone") or ""))
        if clean_email:
            related = db.fetchall(
                """
                SELECT id, service, status, priority, source, created_at
                FROM enquiries
                WHERE LOWER(email) = %s AND id <> %s
                ORDER BY created_at DESC, id DESC
                """,
                (clean_email, enquiry_id),
            )
        elif len(clean_phone) >= 7:
            candidates = db.fetchall(
                """
                SELECT id, phone, service, status, priority, source, created_at
                FROM enquiries
                WHERE phone <> '' AND id <> %s
                ORDER BY created_at DESC, id DESC
                """,
                (enquiry_id,),
            )
            related = [
                {k: v for k, v in item.items() if k != "phone"}
                for item in candidates
                if re.sub(r"\D", "", str(item.get("phone") or "")) == clean_phone
            ]

    return {
        "enquiry": enquiry,
        "activities": activities,
        "related_enquiries": related,
    }


def update_enquiry_status(
    enquiry_id: int,
    status: str,
    *,
    actor_email: str = "system",
    actor_role: str = "owner",
) -> dict[str, object] | None:
    """Update an enquiry's status (backwards-compatible wrapper)."""
    return update_enquiry(
        enquiry_id,
        {"status": status},
        actor_email=actor_email,
        actor_role=actor_role,
    )


def update_enquiry(
    enquiry_id: int,
    updates: dict[str, Any],
    *,
    actor_email: str,
    actor_role: str,
) -> dict[str, object] | None:
    """Update CRM fields on an enquiry and record activity history atomically."""
    now_iso = datetime.now(timezone.utc).isoformat()

    with _db_transaction(error_message="Unable to update enquiry details.") as db:
        existing = db.fetchone(
            """
            SELECT
                id, name, email, phone, company, preferred_contact, service,
                source, priority, message, status, internal_notes,
                follow_up_at, last_contacted_at, created_at, updated_at
            FROM enquiries
            WHERE id = %s
            """,
            (enquiry_id,),
        )
        if not existing:
            return None

        merged = dict(existing)
        activity_logs: list[tuple[str, str, str]] = []

        if "status" in updates and updates["status"] is not None:
            new_status = normalize_enquiry_status(str(updates["status"]))
            if new_status != existing["status"]:
                merged["status"] = new_status
                activity_logs.append(
                    (
                        "status_changed",
                        f"Status updated from '{existing['status']}' to '{new_status}'.",
                        "",
                    )
                )

        if "priority" in updates and updates["priority"] is not None:
            new_priority = normalize_priority(str(updates["priority"]))
            if new_priority != existing["priority"]:
                merged["priority"] = new_priority
                activity_logs.append(
                    (
                        "priority_changed",
                        f"Priority changed from '{existing['priority']}' to '{new_priority}'.",
                        "",
                    )
                )

        if "preferred_contact" in updates and updates["preferred_contact"] is not None:
            new_channel = normalize_channel(str(updates["preferred_contact"]))
            if new_channel != existing["preferred_contact"]:
                merged["preferred_contact"] = new_channel
                activity_logs.append(
                    (
                        "profile_updated",
                        f"Preferred channel updated to '{new_channel}'.",
                        "",
                    )
                )

        for field_name in ("name", "email", "phone", "company", "service"):
            if field_name in updates and updates[field_name] is not None:
                val = str(updates[field_name]).strip()
                if field_name == "email":
                    val = val.lower()
                if val != str(existing.get(field_name) or ""):
                    merged[field_name] = val
                    if not any(log[0] == "profile_updated" for log in activity_logs):
                        activity_logs.append(
                            ("profile_updated", "Customer profile details updated.", "")
                        )

        if "internal_notes" in updates and updates["internal_notes"] is not None:
            new_notes = str(updates["internal_notes"]).strip()
            if new_notes != str(existing.get("internal_notes") or ""):
                merged["internal_notes"] = new_notes
                activity_logs.append(
                    ("note_added", "Internal customer notes updated.", new_notes[:300])
                )

        if "follow_up_at" in updates and updates["follow_up_at"] is not None:
            new_fu = str(updates["follow_up_at"]).strip()
            if new_fu != str(existing.get("follow_up_at") or ""):
                merged["follow_up_at"] = new_fu
                summary = (
                    f"Follow-up scheduled for {new_fu}."
                    if new_fu
                    else "Follow-up reminder cleared."
                )
                activity_logs.append(("follow_up_scheduled", summary, ""))

        if updates.get("log_contact"):
            merged["last_contacted_at"] = now_iso
            if merged["status"] == "new":
                merged["status"] = "contacted"
            activity_logs.append(
                ("contact_logged", "Outbound customer contact logged.", "")
            )
        elif "last_contacted_at" in updates and updates["last_contacted_at"] is not None:
            merged["last_contacted_at"] = str(updates["last_contacted_at"]).strip()

        merged["updated_at"] = now_iso

        db.execute(
            """
            UPDATE enquiries
            SET name = %s,
                email = %s,
                phone = %s,
                company = %s,
                preferred_contact = %s,
                service = %s,
                priority = %s,
                status = %s,
                internal_notes = %s,
                follow_up_at = %s,
                last_contacted_at = %s,
                updated_at = %s
            WHERE id = %s
            """,
            (
                merged["name"],
                merged["email"],
                merged["phone"],
                merged["company"],
                merged["preferred_contact"],
                merged["service"],
                merged["priority"],
                merged["status"],
                merged["internal_notes"],
                merged["follow_up_at"],
                merged["last_contacted_at"],
                merged["updated_at"],
                enquiry_id,
            ),
        )

        for action_type, summary, details in activity_logs:
            _record_activity(
                db,
                enquiry_id=enquiry_id,
                actor_email=actor_email,
                actor_role=actor_role,
                action_type=action_type,
                summary=summary,
                details=details,
                created_at=now_iso,
            )

        updated_row = db.fetchone(
            """
            SELECT
                id, name, email, phone, company, preferred_contact, service,
                source, priority, message, status, internal_notes,
                follow_up_at, last_contacted_at, created_at, updated_at
            FROM enquiries
            WHERE id = %s
            """,
            (enquiry_id,),
        )
        return updated_row


def add_enquiry_activity(
    enquiry_id: int,
    *,
    actor_email: str,
    actor_role: str,
    action_type: str,
    summary: str,
    details: str = "",
    mark_contacted: bool = False,
) -> dict[str, Any] | None:
    """Append an explicit note or contact log to an enquiry's activity history."""
    now_iso = datetime.now(timezone.utc).isoformat()
    with _db_transaction(error_message="Unable to record enquiry activity.") as db:
        existing = db.fetchone(
            "SELECT id, status FROM enquiries WHERE id = %s", (enquiry_id,)
        )
        if not existing:
            return None

        if mark_contacted:
            next_status = "contacted" if existing["status"] == "new" else existing["status"]
            db.execute(
                "UPDATE enquiries SET last_contacted_at = %s, status = %s, updated_at = %s WHERE id = %s",
                (now_iso, next_status, now_iso, enquiry_id),
            )
        else:
            db.execute(
                "UPDATE enquiries SET updated_at = %s WHERE id = %s",
                (now_iso, enquiry_id),
            )

        activity = _record_activity(
            db,
            enquiry_id=enquiry_id,
            actor_email=actor_email,
            actor_role=actor_role,
            action_type=action_type,
            summary=summary,
            details=details,
            created_at=now_iso,
        )
        return {"activity": activity, "updated_at": now_iso}


def delete_enquiry(enquiry_id: int) -> bool:
    """Delete an enquiry and its associated activity logs by ID."""
    with _db_transaction(error_message="Unable to delete enquiry.") as db:
        db.execute("DELETE FROM enquiry_activities WHERE enquiry_id = %s", (enquiry_id,))
        cursor = db.execute("DELETE FROM enquiries WHERE id = %s", (enquiry_id,))
        return bool(cursor.rowcount and cursor.rowcount > 0)


def get_analytics_data(period_days: int = 30) -> dict[str, Any]:
    """Compute summary KPIs, follow-up alerts, service mix, and time-series trends."""
    with _db_transaction(error_message="Unable to compute dashboard analytics.") as db:
        rows = db.fetchall(
            """
            SELECT id, email, phone, service, source, priority, status, follow_up_at, created_at
            FROM enquiries
            ORDER BY created_at DESC, id DESC
            """
        )

    now_utc = datetime.now(timezone.utc)
    cutoff_utc = now_utc - timedelta(days=period_days)

    status_counts = {s: 0 for s in ENQUIRY_STATUSES}
    service_counts: dict[str, dict[str, int]] = defaultdict(lambda: {"count": 0, "converted": 0})
    source_counts: Counter[str] = Counter()
    priority_counts: Counter[str] = Counter()
    customer_keys: set[str] = set()

    pending_follow_ups = 0
    overdue_follow_ups = 0
    period_enquiries = 0
    period_status_counts = {s: 0 for s in ENQUIRY_STATUSES}
    period_service_counts: dict[str, dict[str, int]] = defaultdict(
        lambda: {"count": 0, "converted": 0}
    )
    period_source_counts: Counter[str] = Counter()
    period_priority_counts: Counter[str] = Counter()
    period_customer_keys: set[str] = set()

    daily_map: dict[str, dict[str, int]] = {}
    for offset in range(13, -1, -1):
        day_label = (now_utc - timedelta(days=offset)).strftime("%Y-%m-%d")
        daily_map[day_label] = {"label": day_label, "count": 0, "converted": 0}

    weekly_labels: list[str] = []
    seen_weeks: set[str] = set()
    for offset in range(7, -1, -1):
        dt_w = now_utc - timedelta(weeks=offset)
        iso_year, iso_week, _ = dt_w.isocalendar()
        w_label = f"{iso_year}-W{iso_week:02d}"
        if w_label not in seen_weeks:
            seen_weeks.add(w_label)
            weekly_labels.append(w_label)
    weekly_map = {lbl: {"label": lbl, "count": 0, "converted": 0} for lbl in weekly_labels}

    monthly_labels: list[str] = []
    cur_y, cur_m = now_utc.year, now_utc.month
    for _ in range(6):
        monthly_labels.append(f"{cur_y:04d}-{cur_m:02d}")
        cur_m -= 1
        if cur_m == 0:
            cur_m = 12
            cur_y -= 1
    monthly_labels.reverse()
    monthly_map = {lbl: {"label": lbl, "count": 0, "converted": 0} for lbl in monthly_labels}

    for row in rows:
        status = str(row.get("status") or "new")
        if status in status_counts:
            status_counts[status] += 1

        svc = str(row.get("service") or "Other").strip() or "Other"
        service_counts[svc]["count"] += 1
        if status == "converted":
            service_counts[svc]["converted"] += 1

        src = str(row.get("source") or "contact_form")
        source_counts[src] += 1

        prio = str(row.get("priority") or "normal")
        priority_counts[prio] += 1

        email_key = str(row.get("email") or "").strip().lower()
        phone_key = re.sub(r"\D", "", str(row.get("phone") or ""))
        if email_key:
            customer_keys.add(f"email:{email_key}")
        elif phone_key:
            customer_keys.add(f"phone:{phone_key}")
        else:
            customer_keys.add(f"id:{row['id']}")

        if _is_follow_up_pending(row):
            pending_follow_ups += 1
            if _is_follow_up_overdue(row, now_utc):
                overdue_follow_ups += 1

        created_raw = str(row.get("created_at") or "").strip()
        try:
            created_dt = datetime.fromisoformat(created_raw.replace("Z", "+00:00"))
            if created_dt.tzinfo is None:
                created_dt = created_dt.replace(tzinfo=timezone.utc)
            created_dt = created_dt.astimezone(timezone.utc)
        except ValueError:
            created_dt = None

        if created_dt is not None:
            if created_dt >= cutoff_utc:
                period_enquiries += 1
                period_status_counts[status] = period_status_counts.get(status, 0) + 1
                period_service_counts[svc]["count"] += 1
                if status == "converted":
                    period_service_counts[svc]["converted"] += 1
                period_source_counts[src] += 1
                period_priority_counts[prio] += 1
                if email_key:
                    period_customer_keys.add(f"email:{email_key}")
                elif phone_key:
                    period_customer_keys.add(f"phone:{phone_key}")
                else:
                    period_customer_keys.add(f"id:{row['id']}")

            d_lbl = created_dt.strftime("%Y-%m-%d")
            if d_lbl in daily_map:
                daily_map[d_lbl]["count"] += 1
                if status == "converted":
                    daily_map[d_lbl]["converted"] += 1

            iso_y, iso_w, _ = created_dt.isocalendar()
            w_lbl = f"{iso_y}-W{iso_w:02d}"
            if w_lbl in weekly_map:
                weekly_map[w_lbl]["count"] += 1
                if status == "converted":
                    weekly_map[w_lbl]["converted"] += 1

            m_lbl = created_dt.strftime("%Y-%m")
            if m_lbl in monthly_map:
                monthly_map[m_lbl]["count"] += 1
                if status == "converted":
                    monthly_map[m_lbl]["converted"] += 1

    total = len(rows)
    converted = status_counts["converted"]
    conversion_rate = round((converted / total) * 100.0, 1) if total > 0 else 0.0

    service_distribution = sorted(
        [
            {"service": k, "count": v["count"], "converted": v["converted"]}
            for k, v in service_counts.items()
        ],
        key=lambda item: (-item["count"], item["service"]),
    )

    period_converted = period_status_counts["converted"]
    period_conversion_rate = (
        round((period_converted / period_enquiries) * 100.0, 1)
        if period_enquiries > 0
        else 0.0
    )
    period_service_distribution = sorted(
        [
            {"service": k, "count": v["count"], "converted": v["converted"]}
            for k, v in period_service_counts.items()
        ],
        key=lambda item: (-item["count"], item["service"]),
    )

    return {
        "summary": {
            "total_enquiries": total,
            "period_enquiries": period_enquiries,
            "period_days": period_days,
            "new_enquiries": status_counts["new"],
            "reviewed_enquiries": status_counts["reviewed"],
            "contacted_enquiries": status_counts["contacted"],
            "in_progress_enquiries": status_counts["in_progress"],
            "converted_enquiries": converted,
            "archived_enquiries": status_counts["archived"],
            "unique_customers": len(customer_keys),
            "pending_follow_ups": pending_follow_ups,
            "overdue_follow_ups": overdue_follow_ups,
            "conversion_rate": conversion_rate,
        },
        "period_metrics": {
            "period_days": period_days,
            "total_enquiries": period_enquiries,
            "unique_customers": len(period_customer_keys),
            "converted_enquiries": period_converted,
            "conversion_rate": period_conversion_rate,
            "callback_requests": period_source_counts.get("callback_request", 0),
            "status_breakdown": period_status_counts,
            "service_distribution": period_service_distribution,
            "source_distribution": [
                {"source": k, "count": v}
                for k, v in sorted(period_source_counts.items(), key=lambda x: (-x[1], x[0]))
            ],
            "priority_distribution": [
                {"priority": p, "count": period_priority_counts.get(p, 0)}
                for p in ENQUIRY_PRIORITIES
            ],
        },
        "status_breakdown": status_counts,
        "service_distribution": service_distribution,
        "source_distribution": [
            {"source": k, "count": v}
            for k, v in sorted(source_counts.items(), key=lambda x: (-x[1], x[0]))
        ],
        "priority_distribution": [
            {"priority": p, "count": priority_counts.get(p, 0)} for p in ENQUIRY_PRIORITIES
        ],
        "trends": {
            "daily": list(daily_map.values()),
            "weekly": [weekly_map[lbl] for lbl in weekly_labels],
            "monthly": [monthly_map[lbl] for lbl in monthly_labels],
        },
    }


def _row_to_admin_user(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": int(row["id"]),
        "username": str(row.get("username") or ""),
        "email": str(row.get("email") or ""),
        "display_name": str(row.get("display_name") or ""),
        "role": str(row.get("role") or "owner"),
        "firebase_uid": str(row.get("firebase_uid") or ""),
        "firebase_uid_bound": bool((row.get("firebase_uid") or "").strip()),
        "is_active": bool(int(row["is_active"]) if row.get("is_active") is not None else 1),
        "last_login_at": str(row.get("last_login_at") or ""),
        "created_at": str(row.get("created_at") or ""),
        "updated_at": str(row.get("updated_at") or ""),
        "created_by": str(row.get("created_by") or ""),
    }


def has_bound_firebase_admin() -> bool:
    """Return True if the primary Owner account already has a bound Firebase UID."""
    with _db_transaction(error_message="Unable to verify administrator enrollment status.") as db:
        row = db.fetchone(
            """
            SELECT COUNT(*) AS cnt
            FROM admin_users
            WHERE role = 'owner' AND firebase_uid IS NOT NULL AND firebase_uid <> ''
            """
        )
        return bool(row and int(row["cnt"]) > 0)


def get_bound_firebase_admin() -> dict[str, str] | None:
    """Return the bound Firebase Owner record, or None if not enrolled yet."""
    with _db_transaction(error_message="Unable to load administrator record.") as db:
        row = db.fetchone(
            """
            SELECT id, username, firebase_uid, email, role, display_name, is_active, last_login_at
            FROM admin_users
            WHERE role = 'owner' AND firebase_uid IS NOT NULL AND firebase_uid <> ''
            ORDER BY id ASC
            LIMIT 1
            """
        )
        if not row:
            return None
        return {
            "id": str(row["id"]),
            "username": str(row["username"]),
            "firebase_uid": str(row["firebase_uid"]),
            "email": str(row["email"] or ""),
            "role": str(row["role"] or "owner"),
            "display_name": str(row["display_name"] or ""),
            "is_active": "1" if int(row.get("is_active") if row.get("is_active") is not None else 1) else "0",
            "last_login_at": str(row.get("last_login_at") or ""),
        }


def get_admin_user_by_email(email: str) -> dict[str, Any] | None:
    """Look up an administrator or authorized team user by case-insensitive email."""
    clean_email = (email or "").strip().lower()
    if not clean_email:
        return None
    with _db_transaction(error_message="Unable to load user record.") as db:
        row = db.fetchone(
            """
            SELECT id, username, firebase_uid, email, role, display_name,
                   is_active, last_login_at, created_at, updated_at, created_by
            FROM admin_users
            WHERE LOWER(email) = %s
            ORDER BY id ASC
            LIMIT 1
            """,
            (clean_email,),
        )
        return _row_to_admin_user(row) if row else None


def get_admin_user_by_uid(firebase_uid: str) -> dict[str, Any] | None:
    """Look up an active/inactive user record by bound Firebase UID."""
    clean_uid = (firebase_uid or "").strip()
    if not clean_uid:
        return None
    with _db_transaction(error_message="Unable to load user session record.") as db:
        row = db.fetchone(
            """
            SELECT id, username, firebase_uid, email, role, display_name,
                   is_active, last_login_at, created_at, updated_at, created_by
            FROM admin_users
            WHERE firebase_uid = %s
            LIMIT 1
            """,
            (clean_uid,),
        )
        return _row_to_admin_user(row) if row else None


def touch_admin_last_login(user_id: int, *, bind_uid: str | None = None) -> dict[str, Any] | None:
    """Update last_login_at and optionally bind firebase_uid on first verified sign-in."""
    now_iso = datetime.now(timezone.utc).isoformat()
    with _db_transaction(error_message="Unable to update login timestamp.") as db:
        if bind_uid:
            db.execute(
                """
                UPDATE admin_users
                SET firebase_uid = COALESCE(NULLIF(firebase_uid, ''), %s),
                    last_login_at = %s,
                    updated_at = %s
                WHERE id = %s
                """,
                (bind_uid, now_iso, now_iso, user_id),
            )
        else:
            db.execute(
                "UPDATE admin_users SET last_login_at = %s, updated_at = %s WHERE id = %s",
                (now_iso, now_iso, user_id),
            )
        row = db.fetchone(
            """
            SELECT id, username, firebase_uid, email, role, display_name,
                   is_active, last_login_at, created_at, updated_at, created_by
            FROM admin_users
            WHERE id = %s
            """,
            (user_id,),
        )
        return _row_to_admin_user(row) if row else None


def bind_firebase_admin(firebase_uid: str, email: str) -> dict[str, str]:
    """Atomically bind a verified Firebase UID to the existing (or new) sole Owner row."""
    now_iso = datetime.now(timezone.utc).isoformat()
    with _db_transaction(error_message="Unable to complete administrator enrollment.") as db:
        if db.pg_mode:
            db.execute("LOCK TABLE admin_users IN EXCLUSIVE MODE")

        bound_row = db.fetchone(
            """
            SELECT id FROM admin_users
            WHERE role = 'owner' AND firebase_uid IS NOT NULL AND firebase_uid <> ''
            LIMIT 1
            """
        )
        if bound_row:
            raise AdminAlreadyExistsError("An administrator account is already enrolled.")

        existing_row = db.fetchone(
            "SELECT id, username FROM admin_users ORDER BY id ASC LIMIT 1"
        )
        if existing_row:
            db.execute(
                """
                UPDATE admin_users
                SET firebase_uid = %s,
                    email = %s,
                    role = 'owner',
                    is_active = 1,
                    last_login_at = %s,
                    updated_at = %s
                WHERE id = %s
                """,
                (firebase_uid, email, now_iso, now_iso, int(existing_row["id"])),
            )
            username = str(existing_row["username"])
        else:
            db.execute(
                """
                INSERT INTO admin_users (
                    username, password_hash, firebase_uid, email, role,
                    display_name, is_active, last_login_at, created_at, updated_at, created_by
                )
                VALUES (%s, 'firebase-auth-managed', %s, %s, 'owner', 'Owner', 1, %s, %s, %s, 'enrollment')
                """,
                (email, firebase_uid, email, now_iso, now_iso, now_iso),
            )
            username = email

        return {
            "username": username,
            "firebase_uid": firebase_uid,
            "email": email,
            "role": "owner",
        }


def list_admin_users() -> list[dict[str, Any]]:
    """Return Owner and authorized team member profiles without exposing secrets."""
    with _db_transaction(error_message="Unable to load team members.") as db:
        rows = db.fetchall(
            """
            SELECT id, username, firebase_uid, email, role, display_name,
                   is_active, last_login_at, created_at, updated_at, created_by
            FROM admin_users
            ORDER BY CASE WHEN role = 'owner' THEN 0 ELSE 1 END, id ASC
            """
        )
    result = []
    for row in rows:
        item = _row_to_admin_user(row)
        item.pop("firebase_uid", None)
        result.append(item)
    return result


def create_team_user(
    *,
    email: str,
    display_name: str,
    role: str,
    created_by: str,
) -> dict[str, Any]:
    """Authorize a new Manager or Viewer account by email (Owner only)."""
    clean_email = (email or "").strip().lower()
    clean_name = (display_name or "").strip()
    clean_role = normalize_user_role(role, allow_owner=False)
    now_iso = datetime.now(timezone.utc).isoformat()

    with _db_transaction(error_message="Unable to create team member.") as db:
        existing = db.fetchone(
            "SELECT id FROM admin_users WHERE LOWER(email) = %s OR LOWER(username) = %s LIMIT 1",
            (clean_email, clean_email),
        )
        if existing:
            raise UserAlreadyExistsError("A user with this email address already exists.")

        user_id = db.insert_returning_id(
            """
            INSERT INTO admin_users (
                username, password_hash, firebase_uid, email, role,
                display_name, is_active, last_login_at, created_at, updated_at, created_by
            )
            VALUES (%s, 'firebase-auth-managed', NULL, %s, %s, %s, 1, '', %s, %s, %s)
            RETURNING id
            """,
            (clean_email, clean_email, clean_role, clean_name, now_iso, now_iso, created_by),
        )
        row = db.fetchone(
            """
            SELECT id, username, firebase_uid, email, role, display_name,
                   is_active, last_login_at, created_at, updated_at, created_by
            FROM admin_users
            WHERE id = %s
            """,
            (user_id,),
        )
        user_dict = _row_to_admin_user(row)
        user_dict.pop("firebase_uid", None)
        return user_dict


def update_team_user(
    user_id: int,
    *,
    display_name: str | None = None,
    role: str | None = None,
    is_active: bool | None = None,
) -> dict[str, Any] | None:
    """Update a team member's display name, role, or activation state (Owner protected)."""
    now_iso = datetime.now(timezone.utc).isoformat()

    with _db_transaction(error_message="Unable to update team member.") as db:
        existing = db.fetchone(
            """
            SELECT id, username, firebase_uid, email, role, display_name,
                   is_active, last_login_at, created_at, updated_at, created_by
            FROM admin_users
            WHERE id = %s
            """,
            (user_id,),
        )
        if not existing:
            return None

        if str(existing.get("role") or "") == "owner":
            raise OwnerProtectedError("The primary Owner account cannot be modified or deactivated.")

        next_name = str(display_name).strip() if display_name is not None else str(existing.get("display_name") or "")
        next_role = normalize_user_role(role, allow_owner=False) if role is not None else str(existing["role"])
        next_active = (1 if is_active else 0) if is_active is not None else int(existing.get("is_active") or 1)

        db.execute(
            """
            UPDATE admin_users
            SET display_name = %s, role = %s, is_active = %s, updated_at = %s
            WHERE id = %s
            """,
            (next_name, next_role, next_active, now_iso, user_id),
        )
        updated = db.fetchone(
            """
            SELECT id, username, firebase_uid, email, role, display_name,
                   is_active, last_login_at, created_at, updated_at, created_by
            FROM admin_users
            WHERE id = %s
            """,
            (user_id,),
        )
        return _row_to_admin_user(updated) if updated else None


def delete_team_user(user_id: int) -> dict[str, Any] | None:
    """Remove an authorized Manager or Viewer account (Owner protected)."""
    with _db_transaction(error_message="Unable to remove team member.") as db:
        existing = db.fetchone(
            "SELECT id, role, email, firebase_uid FROM admin_users WHERE id = %s",
            (user_id,),
        )
        if not existing:
            return None

        if str(existing.get("role") or "") == "owner":
            raise OwnerProtectedError("The primary Owner account cannot be deleted.")

        db.execute("DELETE FROM admin_users WHERE id = %s", (user_id,))
        return {
            "id": int(existing["id"]),
            "email": str(existing.get("email") or ""),
            "firebase_uid": str(existing.get("firebase_uid") or ""),
        }


def get_or_create_secret_key(generator_fn: Callable[[], str]) -> str:
    """Return a persisted secret key from app_settings, generating one if absent."""
    candidate_secret = generator_fn()
    updated_at = datetime.now(timezone.utc).isoformat()

    with _db_transaction(error_message="Unable to configure session signing key.") as db:
        row = db.fetchone("SELECT value FROM app_settings WHERE key = 'secret_key'")
        if row and str(row["value"]).strip():
            return str(row["value"]).strip()

        if db.pg_mode:
            db.execute(
                """
                INSERT INTO app_settings (key, value, updated_at)
                VALUES ('secret_key', %s, %s)
                ON CONFLICT (key) DO NOTHING
                """,
                (candidate_secret, updated_at),
            )
            row = db.fetchone("SELECT value FROM app_settings WHERE key = 'secret_key'")
            if not row or not str(row["value"]).strip():
                raise DatabaseError("Unable to configure session signing key.")
            return str(row["value"]).strip()

        db.execute(
            """
            INSERT OR REPLACE INTO app_settings (key, value, updated_at)
            VALUES ('secret_key', %s, %s)
            """,
            (candidate_secret, updated_at),
        )
        return candidate_secret


def get_session_version() -> int:
    """Return the current admin session version."""
    with _db_transaction(error_message="Unable to verify session state.") as db:
        row = db.fetchone("SELECT value FROM app_settings WHERE key = 'session_version'")
        return int(row["value"]) if row else 1
