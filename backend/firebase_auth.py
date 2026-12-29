"""SmartBiz AI — Firebase Admin SDK initialization and ID token verification."""

import json
import logging
import os
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

try:
    import firebase_admin
    from firebase_admin import auth as fb_auth
    from firebase_admin import credentials
except ImportError:  # pragma: no cover - handled cleanly if firebase-admin is missing
    firebase_admin = None  # type: ignore[assignment]
    fb_auth = None  # type: ignore[assignment]
    credentials = None  # type: ignore[assignment]

logger = logging.getLogger(__name__)

ROOT_DIR = Path(__file__).resolve().parent.parent
ENV_PATH = ROOT_DIR / ".env"
DEFAULT_FIREBASE_PROJECT_ID = "smartbiz-ai-4a6b4"

_FIREBASE_APP_NAME = "smartbiz_admin_auth"


class FirebaseConfigError(RuntimeError):
    """Raised when Firebase Admin SDK credentials or settings are missing."""


class FirebaseVerificationError(ValueError):
    """Raised when a Firebase ID token is invalid, expired, revoked, or unverified."""


def get_project_id() -> str:
    """Return the configured Firebase project ID."""
    load_dotenv(dotenv_path=ENV_PATH)
    return (os.getenv("FIREBASE_PROJECT_ID") or "").strip() or DEFAULT_FIREBASE_PROJECT_ID


def get_public_firebase_config() -> dict[str, Any]:
    """Return non-secret Firebase Web SDK settings for the static frontend."""
    load_dotenv(dotenv_path=ENV_PATH)
    project_id = get_project_id()
    api_key = (os.getenv("FIREBASE_API_KEY") or "").strip()
    auth_domain = (
        (os.getenv("FIREBASE_AUTH_DOMAIN") or "").strip()
        or f"{project_id}.firebaseapp.com"
    )
    app_id = (os.getenv("FIREBASE_APP_ID") or "").strip()

    if not api_key:
        return {"configured": False, "config": None}

    config: dict[str, str] = {
        "apiKey": api_key,
        "authDomain": auth_domain,
        "projectId": project_id,
    }
    if app_id:
        config["appId"] = app_id

    return {"configured": True, "config": config}


def _get_firebase_app() -> Any:
    """Initialize and return the singleton Firebase Admin app without exposing secrets."""
    if firebase_admin is None or fb_auth is None or credentials is None:
        raise FirebaseConfigError("Firebase Admin SDK (firebase-admin) is not installed.")

    try:
        return firebase_admin.get_app(_FIREBASE_APP_NAME)
    except ValueError:
        pass

    load_dotenv(dotenv_path=ENV_PATH)
    project_id = get_project_id()
    sa_json = (os.getenv("FIREBASE_SERVICE_ACCOUNT_JSON") or "").strip()
    sa_path_raw = (os.getenv("GOOGLE_APPLICATION_CREDENTIALS") or "").strip()

    cred = None
    if sa_json:
        try:
            info = json.loads(sa_json)
        except json.JSONDecodeError as exc:
            logger.error("Invalid FIREBASE_SERVICE_ACCOUNT_JSON format.")
            raise FirebaseConfigError(
                "Firebase Admin service account JSON is invalid."
            ) from exc
        if not isinstance(info, dict) or not info.get("private_key") or not info.get("client_email"):
            raise FirebaseConfigError(
                "Firebase Admin service account JSON is incomplete."
            )
        try:
            cred = credentials.Certificate(info)
        except Exception as exc:
            logger.error("Invalid FIREBASE_SERVICE_ACCOUNT_JSON certificate (%s)", type(exc).__name__)
            raise FirebaseConfigError(
                "Firebase Admin service account JSON is invalid."
            ) from exc
    elif sa_path_raw:
        sa_path = Path(sa_path_raw)
        if not sa_path.is_absolute():
            sa_path = ROOT_DIR / sa_path
        if not sa_path.is_file():
            raise FirebaseConfigError(
                "Configured GOOGLE_APPLICATION_CREDENTIALS file was not found."
            )
        try:
            cred = credentials.Certificate(str(sa_path))
        except Exception as exc:
            logger.error(
                "Configured GOOGLE_APPLICATION_CREDENTIALS certificate failed (%s)",
                type(exc).__name__,
            )
            raise FirebaseConfigError(
                "Configured GOOGLE_APPLICATION_CREDENTIALS file is invalid or unreadable."
            ) from exc
    else:
        raise FirebaseConfigError(
            "Firebase Admin credentials are not configured. Set FIREBASE_SERVICE_ACCOUNT_JSON or GOOGLE_APPLICATION_CREDENTIALS."
        )

    try:
        return firebase_admin.initialize_app(
            cred,
            options={"projectId": project_id},
            name=_FIREBASE_APP_NAME,
        )
    except ValueError:
        return firebase_admin.get_app(_FIREBASE_APP_NAME)


def verify_firebase_id_token(id_token: str) -> dict[str, Any]:
    """Verify a Firebase ID token (checking revocation and email verification)."""
    token = (id_token or "").strip()
    if not token:
        raise FirebaseVerificationError("Missing Firebase authentication token.")

    app = _get_firebase_app()
    try:
        decoded = fb_auth.verify_id_token(token, app=app, check_revoked=True)
    except FirebaseConfigError:
        raise
    except Exception as exc:
        logger.warning("Firebase ID token verification rejected (%s)", type(exc).__name__)
        raise FirebaseVerificationError(
            "Authentication token is invalid, expired, or revoked."
        ) from exc

    uid = str(decoded.get("uid") or "").strip()
    email = str(decoded.get("email") or "").strip().lower()
    email_verified = bool(decoded.get("email_verified") is True)
    firebase_claims = decoded.get("firebase")
    provider = (
        str(firebase_claims.get("sign_in_provider") or "").strip()
        if isinstance(firebase_claims, dict)
        else ""
    )
    identities = (
        firebase_claims.get("identities")
        if isinstance(firebase_claims, dict) and isinstance(firebase_claims.get("identities"), dict)
        else {}
    )
    has_google_identity = provider == "google.com" or "google.com" in identities

    if not uid or not email:
        raise FirebaseVerificationError("Firebase account is missing a verified identity.")
    if not email_verified:
        raise FirebaseVerificationError(
            "Your email address must be verified before accessing the admin portal."
        )

    return {
        "uid": uid,
        "email": email,
        "email_verified": email_verified,
        "provider": provider,
        "has_google_identity": has_google_identity,
        "iat": int(decoded.get("iat") or 0),
        "auth_time": int(decoded.get("auth_time") or 0),
    }


def is_firebase_session_valid(
    uid: str,
    session_issued_at: int,
    expected_email: str | None = None,
) -> bool:
    """Confirm Firebase user is active, verified, and has not reset/revoked tokens since issue."""
    if not uid or session_issued_at <= 0:
        return False

    try:
        app = _get_firebase_app()
        user_record = fb_auth.get_user(uid, app=app)
    except Exception as exc:
        logger.warning("Firebase session validation rejected (%s)", type(exc).__name__)
        return False

    if not user_record or getattr(user_record, "disabled", False):
        return False

    if not getattr(user_record, "email_verified", False):
        return False

    record_email = str(getattr(user_record, "email", "") or "").strip().lower()
    if expected_email and record_email != expected_email.strip().lower():
        return False

    valid_after_ms = int(getattr(user_record, "tokens_valid_after_timestamp", 0) or 0)
    valid_after_sec = valid_after_ms // 1000
    if valid_after_sec > 0 and session_issued_at < valid_after_sec:
        return False

    return True


def revoke_firebase_refresh_tokens(uid: str) -> None:
    """Best-effort revocation of a Firebase user's refresh tokens on deactivation/removal."""
    clean_uid = (uid or "").strip()
    if not clean_uid:
        return

    try:
        app = _get_firebase_app()
        fb_auth.revoke_refresh_tokens(clean_uid, app=app)
    except Exception as exc:
        logger.warning(
            "Firebase refresh token revocation skipped (%s)",
            type(exc).__name__,
        )
