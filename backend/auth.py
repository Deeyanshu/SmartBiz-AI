"""SmartBiz AI — Firebase authentication, role-based access control, and CSRF sessions."""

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
    bind_firebase_admin,
    get_admin_user_by_email,
    get_admin_user_by_uid,
    get_bound_firebase_admin,
    get_or_create_secret_key,
    get_session_version,
    has_bound_firebase_admin,
    touch_admin_last_login,
)
from backend.firebase_auth import (
    FirebaseConfigError,
    FirebaseVerificationError,
    is_firebase_session_valid,
    verify_firebase_id_token,
)

logger = logging.getLogger(__name__)

ROOT_DIR = Path(__file__).resolve().parent.parent
ENV_PATH = ROOT_DIR / ".env"

SESSION_COOKIE_NAME = "smartbiz_admin_session"
CSRF_HEADER_NAME = "X-CSRF-Token"
SESSION_TTL_SECONDS = 8 * 60 * 60
REMEMBER_ME_TTL_SECONDS = 7 * 24 * 60 * 60
PLACEHOLDER_SECRET = "replace-with-a-secure-random-secret"
EMAIL_REGEX = re.compile(
    r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+$"
)

ROLE_PERMISSIONS: dict[str, dict[str, bool]] = {
    "owner": {
        "can_view_analytics": True,
        "can_view_enquiries": True,
        "can_edit_enquiries": True,
        "can_delete_enquiries": True,
        "can_manage_users": True,
    },
    "manager": {
        "can_view_analytics": True,
        "can_view_enquiries": True,
        "can_edit_enquiries": True,
        "can_delete_enquiries": False,
        "can_manage_users": False,
    },
    "viewer": {
        "can_view_analytics": True,
        "can_view_enquiries": True,
        "can_edit_enquiries": False,
        "can_delete_enquiries": False,
        "can_manage_users": False,
    },
}

_REVOKED_JTIS: set[str] = set()


class AdminAuthConfigError(RuntimeError):
    """Raised when ADMIN_EMAIL or Firebase Admin SDK configuration is missing."""


class UnauthorizedAdminError(PermissionError):
    """Raised when a Firebase-authenticated user is not authorized or is deactivated."""


class EnrollmentRequiredError(PermissionError):
    """Raised when sign-in is attempted before initial Owner Google enrollment binds UID."""


def get_role_permissions(role: str) -> dict[str, bool]:
    """Return a copy of the permission flags for the given role."""
    perms = ROLE_PERMISSIONS.get(role) or ROLE_PERMISSIONS["viewer"]
    return dict(perms)


def _get_signing_key() -> bytes:
    """Return the HMAC key for signing session cookies, auto-generating one if needed."""
    load_dotenv(dotenv_path=ENV_PATH)

    configured = (os.getenv("SECRET_KEY") or "").strip()
    if configured and configured != PLACEHOLDER_SECRET and len(configured) >= 32:
        return configured.encode("utf-8")

    persisted = get_or_create_secret_key(lambda: secrets.token_urlsafe(48))
    return persisted.encode("utf-8")


def get_authorized_admin_email() -> str:
    """Return the sole primary Owner email configured in ADMIN_EMAIL."""
    load_dotenv(dotenv_path=ENV_PATH)
    admin_email = (os.getenv("ADMIN_EMAIL") or "").strip().lower()
    if (
        not admin_email
        or "\r" in admin_email
        or "\n" in admin_email
        or ".." in admin_email
        or not EMAIL_REGEX.match(admin_email)
    ):
        raise AdminAuthConfigError(
            "Administrator authorization is not configured. Set ADMIN_EMAIL on the server."
        )
    return admin_email


def _is_primary_owner_email(email: str) -> bool:
    authorized_email = get_authorized_admin_email()
    candidate = (email or "").strip().lower()
    return hmac.compare_digest(
        candidate.encode("utf-8"), authorized_email.encode("utf-8")
    )


def _assert_authorized_owner_email(claims: dict[str, Any]) -> None:
    """Ensure the verified Firebase email strictly matches ADMIN_EMAIL."""
    token_email = str(claims.get("email") or "").strip().lower()
    if not _is_primary_owner_email(token_email):
        raise UnauthorizedAdminError(
            "This account is not authorized to enroll as the SmartBiz AI administrator."
        )


def _extract_session_auth_time(claims: dict[str, Any]) -> int:
    """Resolve the original authentication timestamp (preferring Firebase auth_time)."""
    now = int(time.time())
    raw_auth_time = int(claims.get("auth_time") or 0)
    raw_iat = int(claims.get("iat") or 0)
    candidates = [ts for ts in (raw_auth_time, raw_iat) if ts > 0]
    if not candidates:
        return now
    return min(now, min(candidates))


def verify_google_enrollment_token(id_token: str) -> dict[str, str]:
    """Verify Google ownership of ADMIN_EMAIL before linking an email/password credential."""
    if has_bound_firebase_admin():
        raise AdminAlreadyExistsError("An administrator account is already enrolled.")

    claims = verify_firebase_id_token(id_token)
    _assert_authorized_owner_email(claims)

    if claims.get("provider") != "google.com" and not claims.get("has_google_identity"):
        raise UnauthorizedAdminError(
            "Administrator enrollment requires signing in with Google first."
        )

    return {"uid": str(claims["uid"]), "email": str(claims["email"])}


def enroll_firebase_admin(id_token: str) -> dict[str, str]:
    """Bind the Google-verified Firebase UID to the primary Owner database record once."""
    if has_bound_firebase_admin():
        raise AdminAlreadyExistsError("An administrator account is already enrolled.")

    claims = verify_firebase_id_token(id_token)
    _assert_authorized_owner_email(claims)

    if not claims.get("has_google_identity") and claims.get("provider") != "google.com":
        raise UnauthorizedAdminError(
            "Administrator enrollment requires verifying ownership with Google first."
        )

    uid = str(claims["uid"])
    email = str(claims["email"])
    auth_time = _extract_session_auth_time(claims)
    if not is_firebase_session_valid(uid, auth_time, expected_email=email):
        raise FirebaseVerificationError(
            "Authentication session has been revoked. Please sign in again."
        )

    _get_signing_key()
    admin_record = bind_firebase_admin(uid, email)
    admin_record["auth_time"] = str(auth_time)
    return admin_record


def authenticate_firebase_admin(id_token: str) -> dict[str, Any]:
    """Verify a Firebase ID token for the primary Owner or an active authorized team member."""
    claims = verify_firebase_id_token(id_token)

    uid = str(claims["uid"])
    email = str(claims["email"])
    auth_time = _extract_session_auth_time(claims)
    if not is_firebase_session_valid(uid, auth_time, expected_email=email):
        raise FirebaseVerificationError(
            "Authentication session has been revoked. Please sign in again."
        )

    if _is_primary_owner_email(email):
        bound = get_bound_firebase_admin()
        if bound is None:
            if claims.get("provider") != "google.com" and not claims.get("has_google_identity"):
                raise EnrollmentRequiredError(
                    "Please verify your authorized Google account on /admin-setup.html before signing in with a password."
                )
            _get_signing_key()
            bound = bind_firebase_admin(uid, email)
            last_login_at = ""
            display_name = bound.get("display_name") or "Owner"
        else:
            if bound.get("is_active", "1") != "1":
                raise UnauthorizedAdminError("This administrator account is disabled.")
            if not hmac.compare_digest(
                uid.encode("utf-8"), bound["firebase_uid"].encode("utf-8")
            ):
                raise UnauthorizedAdminError(
                    "This Firebase account does not match the enrolled administrator."
                )
            touched = touch_admin_last_login(int(bound["id"]))
            last_login_at = touched["last_login_at"] if touched else bound.get("last_login_at", "")
            display_name = (touched or {}).get("display_name") or bound.get("display_name") or "Owner"

        return {
            "uid": uid,
            "email": email,
            "username": bound.get("username") or email,
            "display_name": display_name,
            "role": "owner",
            "last_login_at": last_login_at,
            "permissions": get_role_permissions("owner"),
            "auth_time": auth_time,
        }

    # Team member path (Manager / Viewer) — Owner must be enrolled first
    if not has_bound_firebase_admin():
        raise EnrollmentRequiredError(
            "Administrator enrollment must be completed before team sign-in is enabled."
        )

    team_user = get_admin_user_by_email(email)
    if not team_user or team_user.get("role") not in ("manager", "viewer"):
        raise UnauthorizedAdminError(
            "This account is not authorized to access the SmartBiz AI admin portal."
        )

    if not team_user.get("is_active"):
        raise UnauthorizedAdminError(
            "Your team account has been deactivated. Contact the administrator."
        )

    existing_uid = str(team_user.get("firebase_uid") or "").strip()
    if existing_uid:
        if not hmac.compare_digest(uid.encode("utf-8"), existing_uid.encode("utf-8")):
            raise UnauthorizedAdminError(
                "This Firebase account does not match the authorized team member."
            )
        updated = touch_admin_last_login(int(team_user["id"]))
    else:
        _get_signing_key()
        updated = touch_admin_last_login(int(team_user["id"]), bind_uid=uid)

    effective_user = updated or team_user
    role = str(effective_user["role"])
    return {
        "uid": uid,
        "email": email,
        "username": str(effective_user.get("username") or email),
        "display_name": str(effective_user.get("display_name") or ""),
        "role": role,
        "last_login_at": str(effective_user.get("last_login_at") or ""),
        "permissions": get_role_permissions(role),
        "auth_time": auth_time,
    }


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(encoded: str) -> bytes:
    padding = "=" * (-len(encoded) % 4)
    return base64.urlsafe_b64decode((encoded + padding).encode("ascii"))


def create_session_token(
    username: str,
    firebase_uid: str,
    email: str,
    role: str = "owner",
    remember_me: bool = False,
    auth_time: int | None = None,
) -> tuple[str, str, int]:
    """Create a signed session token bound to the enrolled UID, auth_time, role, and version."""
    ttl = REMEMBER_ME_TTL_SECONDS if remember_me else SESSION_TTL_SECONDS
    csrf_token = secrets.token_urlsafe(24)
    now = int(time.time())
    session_auth_time = int(auth_time) if auth_time and int(auth_time) > 0 else now
    payload: dict[str, Any] = {
        "sub": username,
        "uid": firebase_uid,
        "email": email,
        "role": role,
        "jti": secrets.token_urlsafe(16),
        "csrf": csrf_token,
        "ver": get_session_version(),
        "auth_time": session_auth_time,
        "iat": now,
        "exp": now + ttl,
    }
    encoded_payload = _b64url_encode(
        json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    )
    signature = hmac.new(
        _get_signing_key(), encoded_payload.encode("ascii"), hashlib.sha256
    ).digest()
    token = f"{encoded_payload}.{_b64url_encode(signature)}"
    return token, csrf_token, ttl


def verify_session_token(token: str | None) -> dict[str, Any] | None:
    """Verify session signature, expiry, live DB activation/role, and Firebase revocation."""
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
    auth_time = payload.get("auth_time")
    jti = payload.get("jti")
    sub = payload.get("sub")
    uid = payload.get("uid")
    email = str(payload.get("email") or "").strip().lower()
    csrf = payload.get("csrf")
    ver = payload.get("ver")

    if (
        not isinstance(exp, int)
        or exp < int(time.time())
        or not isinstance(auth_time, int)
        or auth_time <= 0
        or not isinstance(jti, str)
        or jti in _REVOKED_JTIS
        or not isinstance(sub, str)
        or not sub
        or not isinstance(uid, str)
        or not uid
        or not email
        or not isinstance(csrf, str)
        or not csrf
        or not isinstance(ver, int)
        or ver != get_session_version()
    ):
        return None

    db_user = get_admin_user_by_uid(uid)
    if not db_user or not db_user.get("is_active"):
        return None

    db_email = str(db_user.get("email") or "").strip().lower()
    if not db_email or not hmac.compare_digest(email.encode("utf-8"), db_email.encode("utf-8")):
        return None

    live_role = str(db_user.get("role") or "")
    if live_role == "owner":
        try:
            if not _is_primary_owner_email(db_email):
                return None
        except AdminAuthConfigError:
            return None
    elif live_role not in ("manager", "viewer"):
        return None

    if not is_firebase_session_valid(
        uid,
        auth_time,
        expected_email=db_email,
    ):
        return None

    payload["role"] = live_role
    payload["display_name"] = db_user.get("display_name") or ""
    payload["last_login_at"] = db_user.get("last_login_at") or ""
    payload["permissions"] = get_role_permissions(live_role)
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
