"""SmartBiz AI — Admin authentication, password hashing, and CSRF-protected sessions."""

import base64
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import time
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

from backend.database import (
    AdminAlreadyExistsError,
    create_first_admin,
    get_admin_user,
    get_or_create_secret_key,
    has_admin_user,
)

logger = logging.getLogger(__name__)

ROOT_DIR = Path(__file__).resolve().parent.parent
ENV_PATH = ROOT_DIR / ".env"

SESSION_COOKIE_NAME = "smartbiz_admin_session"
CSRF_HEADER_NAME = "X-CSRF-Token"
SESSION_TTL_SECONDS = 8 * 60 * 60
PBKDF2_ITERATIONS = 600_000
PLACEHOLDER_SECRET = "replace-with-a-secure-random-secret"
USERNAME_REGEX = re.compile(r"^[A-Za-z0-9._-]{3,64}$")

_REVOKED_JTIS: set[str] = set()


class AdminAuthConfigError(RuntimeError):
    """Raised when no admin account has been configured yet."""


def _get_signing_key() -> bytes:
    """Return the HMAC key for signing session cookies, auto-generating one in SQLite if needed."""
    load_dotenv(dotenv_path=ENV_PATH)

    configured = (os.getenv("SECRET_KEY") or "").strip()
    if configured and configured != PLACEHOLDER_SECRET and len(configured) >= 32:
        return configured.encode("utf-8")

    persisted = get_or_create_secret_key(lambda: secrets.token_urlsafe(48))
    return persisted.encode("utf-8")


def hash_password(password: str) -> str:
    """Hash a plaintext password using PBKDF2-HMAC-SHA256 with a random 16-byte salt."""
    if not password or len(password) < 8:
        raise ValueError("Password must be at least 8 characters long.")
    if len(password) > 128:
        raise ValueError("Password must be 128 characters or fewer.")
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        PBKDF2_ITERATIONS,
    )
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a plaintext password against a stored PBKDF2-SHA256 or scrypt hash."""
    if not password or not stored_hash:
        return False

    parts = stored_hash.strip().split("$")
    try:
        if parts[0] == "pbkdf2_sha256" and len(parts) == 4:
            iterations = int(parts[1])
            salt = bytes.fromhex(parts[2])
            expected = bytes.fromhex(parts[3])
            if iterations < 100_000 or len(salt) < 16 or len(expected) < 32:
                return False
            candidate = hashlib.pbkdf2_hmac(
                "sha256", password.encode("utf-8"), salt, iterations
            )
            return hmac.compare_digest(candidate, expected)

        if parts[0] == "scrypt" and len(parts) == 6:
            n_val, r_val, p_val = int(parts[1]), int(parts[2]), int(parts[3])
            salt = base64.b64decode(parts[4].encode("ascii"))
            expected = base64.b64decode(parts[5].encode("ascii"))
            if len(salt) < 16 or len(expected) < 32:
                return False
            candidate = hashlib.scrypt(
                password.encode("utf-8"),
                salt=salt,
                n=n_val,
                r=r_val,
                p=p_val,
                dklen=len(expected),
            )
            return hmac.compare_digest(candidate, expected)
    except (ValueError, TypeError):
        return False

    return False


def is_admin_configured() -> bool:
    """Return True if an admin account is configured via .env or SQLite."""
    load_dotenv(dotenv_path=ENV_PATH)
    env_user = (os.getenv("ADMIN_USERNAME") or "").strip()
    env_hash = (os.getenv("ADMIN_PASSWORD_HASH") or "").strip()
    if env_user and env_hash:
        return True
    return has_admin_user()


def setup_first_admin(username: str, password: str) -> None:
    """Create the initial administrator account if none is configured yet."""
    if is_admin_configured():
        raise AdminAlreadyExistsError("An administrator account is already configured.")

    clean_user = (username or "").strip()
    if not USERNAME_REGEX.match(clean_user):
        raise ValueError(
            "Username must be 3 to 64 characters and contain only letters, numbers, dots, underscores, or hyphens."
        )

    password_hash = hash_password(password)
    create_first_admin(clean_user, password_hash)
    _get_signing_key()


def _load_admin_credentials() -> tuple[str, str]:
    """Load configured admin username and password hash from .env or SQLite."""
    load_dotenv(dotenv_path=ENV_PATH)
    env_user = (os.getenv("ADMIN_USERNAME") or "").strip()
    env_hash = (os.getenv("ADMIN_PASSWORD_HASH") or "").strip()
    if env_user and env_hash:
        return env_user, env_hash

    db_admin = get_admin_user()
    if db_admin:
        return db_admin["username"], db_admin["password_hash"]

    raise AdminAuthConfigError(
        "No administrator account is configured yet. Complete first-time setup at /admin-setup.html."
    )


def authenticate_admin(username: str, password: str) -> str | None:
    """Validate admin credentials in constant time; return canonical username or None."""
    expected_user, expected_hash = _load_admin_credentials()
    clean_user = (username or "").strip()
    raw_password = password or ""

    if not clean_user or not raw_password or not expected_user or not expected_hash:
        return None

    user_ok = hmac.compare_digest(
        clean_user.encode("utf-8"), expected_user.encode("utf-8")
    )
    pass_ok = verify_password(raw_password, expected_hash)

    if user_ok and pass_ok:
        return expected_user
    return None


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(encoded: str) -> bytes:
    padding = "=" * (-len(encoded) % 4)
    return base64.urlsafe_b64decode((encoded + padding).encode("ascii"))


def create_session_token(username: str) -> tuple[str, str]:
    """Create a signed session token and matching CSRF token."""
    csrf_token = secrets.token_urlsafe(24)
    payload: dict[str, Any] = {
        "sub": username,
        "jti": secrets.token_urlsafe(16),
        "csrf": csrf_token,
        "exp": int(time.time()) + SESSION_TTL_SECONDS,
    }
    encoded_payload = _b64url_encode(
        json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    )
    signature = hmac.new(
        _get_signing_key(), encoded_payload.encode("ascii"), hashlib.sha256
    ).digest()
    token = f"{encoded_payload}.{_b64url_encode(signature)}"
    return token, csrf_token


def verify_session_token(token: str | None) -> dict[str, Any] | None:
    """Verify session signature, expiration, and revocation status."""
    if not token or "." not in token:
        return None

    encoded_payload, encoded_sig = token.split(".", 1)
    expected_sig = hmac.new(
        _get_signing_key(), encoded_payload.encode("ascii"), hashlib.sha256
    ).digest()

    try:
        provided_sig = _b64url_decode(encoded_sig)
    except (ValueError, TypeError):
        return None

    if not hmac.compare_digest(provided_sig, expected_sig):
        return None

    try:
        payload = json.loads(_b64url_decode(encoded_payload).decode("utf-8"))
    except (ValueError, UnicodeDecodeError, json.JSONDecodeError):
        return None

    if not isinstance(payload, dict):
        return None

    exp = payload.get("exp")
    jti = payload.get("jti")
    sub = payload.get("sub")
    csrf = payload.get("csrf")

    if (
        not isinstance(exp, int)
        or exp < int(time.time())
        or not isinstance(jti, str)
        or jti in _REVOKED_JTIS
        or not isinstance(sub, str)
        or not sub
        or not isinstance(csrf, str)
        or not csrf
    ):
        return None

    return payload


def revoke_session_token(token: str | None) -> None:
    """Invalidate a session token on logout."""
    payload = verify_session_token(token)
    if payload and isinstance(payload.get("jti"), str):
        _REVOKED_JTIS.add(payload["jti"])


def verify_csrf(session_payload: dict[str, Any], header_token: str | None) -> bool:
    """Verify CSRF header token matches the signed session's CSRF value."""
    expected = session_payload.get("csrf")
    if not isinstance(expected, str) or not header_token:
        return False
    return hmac.compare_digest(expected.encode("utf-8"), header_token.strip().encode("utf-8"))


if __name__ == "__main__":
    import getpass

    pw1 = getpass.getpass("Enter new admin password (min 8 chars): ")
    pw2 = getpass.getpass("Confirm admin password: ")
    if pw1 != pw2:
        raise SystemExit("Passwords do not match.")
    print(hash_password(pw1))
