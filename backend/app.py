"""SmartBiz AI — FastAPI backend application."""

import csv
import io
import os
import re
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Literal

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

from backend.auth import (
    CSRF_HEADER_NAME,
    SESSION_COOKIE_NAME,
    AdminAuthConfigError,
    EnrollmentRequiredError,
    UnauthorizedAdminError,
    authenticate_firebase_admin,
    create_session_token,
    enroll_firebase_admin,
    get_authorized_admin_email,
    revoke_session_token,
    verify_csrf,
    verify_google_enrollment_token,
    verify_session_token,
)
from backend.chatbot import ChatbotConfigError, ChatbotServiceError, generate_reply
from backend.database import (
    AdminAlreadyExistsError,
    DatabaseError,
    OwnerProtectedError,
    UserAlreadyExistsError,
    add_enquiry_activity,
    create_team_user,
    delete_enquiry,
    delete_team_user,
    get_analytics_data,
    get_enquiry_detail,
    get_status_breakdown,
    has_bound_firebase_admin,
    init_db,
    list_admin_users,
    list_enquiries,
    normalize_enquiry_status,
    save_enquiry,
    update_enquiry,
    update_team_user,
)
from backend.firebase_auth import (
    FirebaseConfigError,
    FirebaseVerificationError,
    get_public_firebase_config,
    revoke_firebase_refresh_tokens,
)

ROOT_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIR = ROOT_DIR / "frontend"
ENV_PATH = ROOT_DIR / ".env"

load_dotenv(dotenv_path=ENV_PATH)

EMAIL_REGEX = re.compile(
    r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+$"
)
PHONE_ALLOWED_REGEX = re.compile(r"^[0-9+\-()\s]{7,32}$")
DATE_REGEX = re.compile(r"^\d{4}-\d{2}-\d{2}(?:[T ][0-9:.+-Z]+)?$")


def _validate_clean_email(value: str, *, allow_empty: bool = False) -> str:
    cleaned = (value or "").strip().lower()
    if not cleaned:
        if allow_empty:
            return ""
        raise ValueError("Please provide a valid email address.")
    if "\r" in cleaned or "\n" in cleaned or ".." in cleaned or not EMAIL_REGEX.match(cleaned):
        raise ValueError("Please provide a valid email address.")
    return cleaned


def _validate_phone(value: str, *, required: bool = False) -> str:
    cleaned = (value or "").strip()
    if not cleaned:
        if required:
            raise ValueError("Please provide a valid phone or WhatsApp number.")
        return ""
    digits = re.sub(r"\D", "", cleaned)
    if not PHONE_ALLOWED_REGEX.match(cleaned) or len(digits) < 7 or len(digits) > 15:
        raise ValueError("Please provide a valid phone number (7 to 15 digits).")
    return cleaned


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Ensure database tables, additive columns, and indexes are initialized on startup."""
    init_db()
    yield


app = FastAPI(title="SmartBiz AI", version="1.1.0", lifespan=lifespan)


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)


class ChatResponse(BaseModel):
    reply: str


class EnquiryRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    email: str = Field(..., min_length=5, max_length=254)
    phone: str = Field(default="", max_length=32)
    company: str = Field(default="", max_length=120)
    preferred_contact: Literal["email", "phone", "whatsapp"] = "email"
    service: str = Field(..., min_length=2, max_length=120)
    source: Literal["home_form", "contact_form", "chatbot", "callback_request"] = "contact_form"
    message: str = Field(..., min_length=5, max_length=3000)

    @field_validator("name", "phone", "company", "service", "message", mode="before")
    @classmethod
    def strip_text(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, value: object) -> object:
        return value.strip().lower() if isinstance(value, str) else value

    @field_validator("email")
    @classmethod
    def validate_email_format(cls, value: str) -> str:
        return _validate_clean_email(value, allow_empty=False)

    @field_validator("phone")
    @classmethod
    def validate_phone_format(cls, value: str) -> str:
        return _validate_phone(value, required=False)


class CallbackRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    phone: str = Field(..., min_length=7, max_length=32)
    preferred_contact: Literal["phone", "whatsapp"] = "phone"
    preferred_time: str = Field(default="", max_length=80)
    service: str = Field(default="Callback Request", max_length=120)
    company: str = Field(default="", max_length=120)
    email: str = Field(default="", max_length=254)
    message: str = Field(default="", max_length=1500)

    @field_validator(
        "name", "phone", "preferred_time", "service", "company", "message", mode="before"
    )
    @classmethod
    def strip_text(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, value: object) -> object:
        return value.strip().lower() if isinstance(value, str) else value

    @field_validator("email")
    @classmethod
    def validate_optional_email(cls, value: str) -> str:
        return _validate_clean_email(value, allow_empty=True)

    @field_validator("phone")
    @classmethod
    def validate_required_phone(cls, value: str) -> str:
        return _validate_phone(value, required=True)


class EnquiryResponse(BaseModel):
    id: int
    status: str
    message: str


class FirebaseTokenRequest(BaseModel):
    id_token: str = Field(..., min_length=10, max_length=8192)
    remember_me: bool = False


class EnquiryUpdateRequest(BaseModel):
    status: str | None = Field(default=None, max_length=32)
    priority: Literal["low", "normal", "high", "urgent"] | None = None
    preferred_contact: Literal["email", "phone", "whatsapp"] | None = None
    name: str | None = Field(default=None, min_length=2, max_length=120)
    email: str | None = Field(default=None, max_length=254)
    phone: str | None = Field(default=None, max_length=32)
    company: str | None = Field(default=None, max_length=120)
    service: str | None = Field(default=None, min_length=2, max_length=120)
    internal_notes: str | None = Field(default=None, max_length=4000)
    follow_up_at: str | None = Field(default=None, max_length=64)
    last_contacted_at: str | None = Field(default=None, max_length=64)
    log_contact: bool = False

    @field_validator(
        "name",
        "phone",
        "company",
        "service",
        "internal_notes",
        "follow_up_at",
        "last_contacted_at",
        mode="before",
    )
    @classmethod
    def strip_opt_text(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value

    @field_validator("status")
    @classmethod
    def validate_opt_status(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return normalize_enquiry_status(value)

    @field_validator("email")
    @classmethod
    def validate_opt_email(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _validate_clean_email(value, allow_empty=True)

    @field_validator("phone")
    @classmethod
    def validate_opt_phone(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _validate_phone(value, required=False)

    @field_validator("follow_up_at")
    @classmethod
    def validate_follow_up_date(cls, value: str | None) -> str | None:
        if value is None or value == "":
            return value
        if not DATE_REGEX.match(value):
            raise ValueError("Follow-up date must be in YYYY-MM-DD or ISO-8601 format.")
        return value


class EnquiryNoteRequest(BaseModel):
    note: str = Field(..., min_length=1, max_length=2000)
    action_type: Literal["note_added", "contact_logged"] = "note_added"
    contact_channel: Literal["email", "phone", "whatsapp", ""] = ""

    @field_validator("note", mode="before")
    @classmethod
    def strip_note(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value


class TeamUserCreateRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=254)
    display_name: str = Field(default="", max_length=120)
    role: Literal["manager", "viewer"]

    @field_validator("display_name", mode="before")
    @classmethod
    def strip_display_name(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value

    @field_validator("email")
    @classmethod
    def validate_user_email(cls, value: str) -> str:
        return _validate_clean_email(value, allow_empty=False)


class TeamUserUpdateRequest(BaseModel):
    display_name: str | None = Field(default=None, max_length=120)
    role: Literal["manager", "viewer"] | None = None
    is_active: bool | None = None

    @field_validator("display_name", mode="before")
    @classmethod
    def strip_display_name(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value


def _is_https_request(request: Request) -> bool:
    forwarded_proto = request.headers.get("x-forwarded-proto", "").split(",")[0].strip().lower()
    return (
        request.url.scheme == "https"
        or forwarded_proto == "https"
        or os.getenv("APP_ENV", "").strip().lower() == "production"
    )


def _set_admin_session_cookie(
    response: Response,
    request: Request,
    token: str,
    ttl: int,
    remember_me: bool,
) -> None:
    cookie_kwargs: dict[str, Any] = {
        "key": SESSION_COOKIE_NAME,
        "value": token,
        "httponly": True,
        "samesite": "lax",
        "secure": _is_https_request(request),
        "path": "/",
    }
    if remember_me:
        cookie_kwargs["max_age"] = ttl
    response.set_cookie(**cookie_kwargs)


def require_admin_session(request: Request, response: Response) -> dict[str, Any]:
    """Dependency requiring a valid, active signed HttpOnly portal session cookie."""
    response.headers["Cache-Control"] = "no-store"
    token = request.cookies.get(SESSION_COOKIE_NAME)
    try:
        payload = verify_session_token(token)
    except DatabaseError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    if not payload:
        raise HTTPException(status_code=401, detail="Authentication required.")
    return payload


def require_admin_csrf(
    session: dict[str, Any] = Depends(require_admin_session),
    x_csrf_token: str | None = Header(default=None, alias=CSRF_HEADER_NAME),
) -> dict[str, Any]:
    """Dependency enforcing CSRF token verification on state-changing admin actions."""
    if not verify_csrf(session, x_csrf_token):
        raise HTTPException(status_code=403, detail="Invalid or missing CSRF token.")
    return session


def require_manager_session(
    session: dict[str, Any] = Depends(require_admin_session),
) -> dict[str, Any]:
    """Allow Owner and Manager roles."""
    if session.get("role") not in ("owner", "manager"):
        raise HTTPException(
            status_code=403,
            detail="Insufficient permissions. Manager or Owner role required.",
        )
    return session


def require_manager_csrf(
    session: dict[str, Any] = Depends(require_admin_csrf),
) -> dict[str, Any]:
    """Require Manager or Owner role plus valid CSRF token."""
    if session.get("role") not in ("owner", "manager"):
        raise HTTPException(
            status_code=403,
            detail="Insufficient permissions. Manager or Owner role required.",
        )
    return session


def require_owner_session(
    session: dict[str, Any] = Depends(require_admin_session),
) -> dict[str, Any]:
    """Allow Owner role only."""
    if session.get("role") != "owner":
        raise HTTPException(
            status_code=403,
            detail="Insufficient permissions. Owner role required.",
        )
    return session


def require_owner_csrf(
    session: dict[str, Any] = Depends(require_admin_csrf),
) -> dict[str, Any]:
    """Require Owner role plus valid CSRF token."""
    if session.get("role") != "owner":
        raise HTTPException(
            status_code=403,
            detail="Insufficient permissions. Owner role required.",
        )
    return session


def _safe_csv_cell(value: object) -> str:
    """Neutralize CSV formula injection characters when exporting user-supplied text."""
    text = str(value or "")
    if text and text[0] in ("=", "+", "-", "@", "\t", "\r"):
        return f"'{text}"
    return text


@app.get("/api/health")
def health_check() -> dict[str, str]:
    """Basic service health check endpoint."""
    return {"status": "ok"}


@app.post("/api/chat", response_model=ChatResponse)
def chat_endpoint(payload: ChatRequest) -> ChatResponse:
    """Process a visitor message using the Gemini customer assistant."""
    cleaned_message = payload.message.strip()
    if not cleaned_message:
        raise HTTPException(status_code=400, detail="Message cannot be empty.")

    try:
        reply = generate_reply(cleaned_message)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except ChatbotConfigError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ChatbotServiceError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    return ChatResponse(reply=reply)


@app.post("/api/enquiries", response_model=EnquiryResponse, status_code=201)
def create_enquiry(payload: EnquiryRequest) -> EnquiryResponse:
    """Validate and persist a customer enquiry with optional CRM contact details."""
    if payload.preferred_contact in ("phone", "whatsapp") and not payload.phone:
        raise HTTPException(
            status_code=422,
            detail="A valid phone number is required when phone or WhatsApp contact is selected.",
        )

    try:
        enquiry_id = save_enquiry(
            name=payload.name,
            email=payload.email,
            phone=payload.phone,
            company=payload.company,
            preferred_contact=payload.preferred_contact,
            service=payload.service,
            source=payload.source,
            priority="normal",
            message=payload.message,
            action_type="created",
            activity_summary="Customer enquiry submitted.",
        )
    except DatabaseError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    return EnquiryResponse(
        id=enquiry_id,
        status="received",
        message="Thank you! Your enquiry has been received by SmartBiz AI.",
    )


@app.post("/api/callbacks", response_model=EnquiryResponse, status_code=201)
def create_callback_request(payload: CallbackRequest) -> EnquiryResponse:
    """Validate and persist a customer callback request with phone/WhatsApp details."""
    msg_parts = []
    if payload.preferred_time:
        msg_parts.append(f"Preferred callback window: {payload.preferred_time}.")
    if payload.message:
        msg_parts.append(payload.message)
    combined_message = " ".join(msg_parts).strip() or "Customer requested a callback."

    try:
        enquiry_id = save_enquiry(
            name=payload.name,
            email=payload.email,
            phone=payload.phone,
            company=payload.company,
            preferred_contact=payload.preferred_contact,
            service=payload.service or "Callback Request",
            source="callback_request",
            priority="high",
            message=combined_message,
            action_type="callback_requested",
            activity_summary="Customer requested a callback.",
        )
    except DatabaseError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    return EnquiryResponse(
        id=enquiry_id,
        status="received",
        message="Callback request received! Our team will reach out via your preferred channel.",
    )


@app.get("/api/auth/firebase-config")
def firebase_public_config(response: Response) -> dict[str, Any]:
    """Return non-secret Firebase Web SDK settings for client initialization."""
    response.headers["Cache-Control"] = "no-store"
    return get_public_firebase_config()


@app.get("/api/admin/setup-status")
def admin_setup_status(response: Response) -> dict[str, bool]:
    """Report whether initial Firebase Owner enrollment is still required."""
    response.headers["Cache-Control"] = "no-store"
    try:
        enrolled = has_bound_firebase_admin()
        return {"setup_required": not enrolled, "enrolled": enrolled}
    except DatabaseError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/admin/verify-enrollment-google")
def admin_verify_enrollment_google(
    payload: FirebaseTokenRequest, response: Response
) -> dict[str, bool]:
    """Verify Google ownership of ADMIN_EMAIL before linking an email/password credential."""
    response.headers["Cache-Control"] = "no-store"
    try:
        verify_google_enrollment_token(payload.id_token)
    except AdminAlreadyExistsError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except (AdminAuthConfigError, FirebaseConfigError) as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except FirebaseVerificationError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    except UnauthorizedAdminError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except DatabaseError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    return {"authorized": True}


@app.post("/api/admin/enroll", status_code=201)
def admin_enroll(
    payload: FirebaseTokenRequest, request: Request, response: Response
) -> dict[str, Any]:
    """Bind the Google-verified Firebase UID to the primary Owner record once."""
    response.headers["Cache-Control"] = "no-store"
    try:
        admin_record = enroll_firebase_admin(payload.id_token)
    except AdminAlreadyExistsError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except (AdminAuthConfigError, FirebaseConfigError) as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except FirebaseVerificationError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    except UnauthorizedAdminError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except DatabaseError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    raw_auth_time = admin_record.get("auth_time")
    token, csrf_token, ttl = create_session_token(
        username=admin_record["username"],
        firebase_uid=admin_record["firebase_uid"],
        email=admin_record["email"],
        role="owner",
        remember_me=False,
        auth_time=int(raw_auth_time) if raw_auth_time else None,
    )
    _set_admin_session_cookie(response, request, token, ttl, remember_me=False)
    return {
        "enrolled": True,
        "authenticated": True,
        "username": admin_record["username"],
        "role": "owner",
        "csrf_token": csrf_token,
        "message": "Administrator account enrolled successfully. Redirecting to dashboard...",
    }


@app.post("/api/admin/login")
def admin_login(
    payload: FirebaseTokenRequest, request: Request, response: Response
) -> dict[str, Any]:
    """Verify a Firebase ID token for Owner or active team member and issue session cookie."""
    response.headers["Cache-Control"] = "no-store"
    try:
        admin_info = authenticate_firebase_admin(payload.id_token)
    except (AdminAuthConfigError, FirebaseConfigError) as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except FirebaseVerificationError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    except (UnauthorizedAdminError, EnrollmentRequiredError) as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except DatabaseError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    token, csrf_token, ttl = create_session_token(
        username=admin_info["username"],
        firebase_uid=admin_info["uid"],
        email=admin_info["email"],
        role=admin_info["role"],
        remember_me=payload.remember_me,
        auth_time=admin_info.get("auth_time"),
    )
    _set_admin_session_cookie(response, request, token, ttl, remember_me=payload.remember_me)
    return {
        "authenticated": True,
        "username": admin_info["username"],
        "email": admin_info["email"],
        "display_name": admin_info.get("display_name", ""),
        "role": admin_info["role"],
        "permissions": admin_info["permissions"],
        "csrf_token": csrf_token,
    }


@app.post("/api/admin/logout")
def admin_logout(
    request: Request,
    response: Response,
    _session: dict[str, Any] = Depends(require_admin_csrf),
) -> dict[str, bool]:
    """Revoke the current portal session and clear the session cookie."""
    revoke_session_token(request.cookies.get(SESSION_COOKIE_NAME))
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/", samesite="lax")
    return {"authenticated": False}


@app.get("/api/admin/me")
def admin_session_info(
    session: dict[str, Any] = Depends(require_admin_session),
) -> dict[str, Any]:
    """Verify the current session and return profile, role, permissions, and CSRF token."""
    return {
        "authenticated": True,
        "username": session["sub"],
        "email": session.get("email", ""),
        "display_name": session.get("display_name", ""),
        "role": session.get("role", "viewer"),
        "last_login_at": session.get("last_login_at", ""),
        "permissions": session.get("permissions", {}),
        "csrf_token": session["csrf"],
    }


@app.get("/api/admin/analytics")
def admin_analytics(
    period_days: int = Query(default=30, ge=7, le=365),
    _session: dict[str, Any] = Depends(require_admin_session),
) -> dict[str, Any]:
    """Return CRM summary metrics, follow-up counts, service mix, and trends."""
    try:
        return get_analytics_data(period_days=period_days)
    except DatabaseError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.get("/api/admin/enquiries/export.csv")
def admin_export_enquiries_csv(
    status: str = Query(default="all"),
    search: str = Query(default="", max_length=120),
    service: str = Query(default="all", max_length=120),
    priority: str = Query(default="all", max_length=20),
    source: str = Query(default="all", max_length=32),
    follow_up: Literal["all", "pending", "overdue", "unscheduled"] = Query(default="all"),
    _session: dict[str, Any] = Depends(require_admin_session),
) -> StreamingResponse:
    """Stream filtered customer enquiries as a CSV download for authenticated staff."""
    status_filter = None if status == "all" else normalize_enquiry_status(status)
    priority_filter = None if priority == "all" else priority
    source_filter = None if source == "all" else source
    fu_filter = None if follow_up == "all" else follow_up

    try:
        enquiries, _ = list_enquiries(
            status_filter=status_filter,
            search=search,
            service_filter=service,
            priority_filter=priority_filter,
            source_filter=source_filter,
            follow_up_filter=fu_filter,
        )
    except DatabaseError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "ID",
            "Name",
            "Email",
            "Phone",
            "Company",
            "Preferred Contact",
            "Service",
            "Source",
            "Priority",
            "Status",
            "Follow-Up At",
            "Last Contacted At",
            "Message",
            "Internal Notes",
            "Created At",
        ]
    )
    for item in enquiries:
        writer.writerow(
            [
                item["id"],
                _safe_csv_cell(item.get("name")),
                _safe_csv_cell(item.get("email")),
                _safe_csv_cell(item.get("phone")),
                _safe_csv_cell(item.get("company")),
                _safe_csv_cell(item.get("preferred_contact")),
                _safe_csv_cell(item.get("service")),
                _safe_csv_cell(item.get("source")),
                _safe_csv_cell(item.get("priority")),
                _safe_csv_cell(item.get("status")),
                _safe_csv_cell(item.get("follow_up_at")),
                _safe_csv_cell(item.get("last_contacted_at")),
                _safe_csv_cell(item.get("message")),
                _safe_csv_cell(item.get("internal_notes")),
                _safe_csv_cell(item.get("created_at")),
            ]
        )

    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="smartbiz-enquiries.csv"'},
    )


@app.get("/api/admin/enquiries")
def admin_list_enquiries(
    status: str = Query(default="all"),
    search: str = Query(default="", max_length=120),
    service: str = Query(default="all", max_length=120),
    priority: str = Query(default="all", max_length=20),
    source: str = Query(default="all", max_length=32),
    follow_up: Literal["all", "pending", "overdue", "unscheduled"] = Query(default="all"),
    date_from: str = Query(default="", max_length=40),
    date_to: str = Query(default="", max_length=40),
    _session: dict[str, Any] = Depends(require_admin_session),
) -> dict[str, Any]:
    """Return filtered customer enquiries and status counts (Viewer, Manager, Owner)."""
    try:
        status_filter = None if status == "all" else normalize_enquiry_status(status)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    priority_filter = None if priority == "all" else priority
    source_filter = None if source == "all" else source
    fu_filter = None if follow_up == "all" else follow_up

    try:
        enquiries, counts = list_enquiries(
            status_filter=status_filter,
            search=search,
            service_filter=service,
            priority_filter=priority_filter,
            source_filter=source_filter,
            follow_up_filter=fu_filter,
            date_from=date_from,
            date_to=date_to,
        )
        status_counts = get_status_breakdown()
    except DatabaseError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    return {"counts": counts, "status_counts": status_counts, "enquiries": enquiries}


@app.get("/api/admin/enquiries/{enquiry_id}")
def admin_enquiry_detail(
    enquiry_id: int,
    _session: dict[str, Any] = Depends(require_admin_session),
) -> dict[str, Any]:
    """Return full customer profile, activity log, and related enquiries."""
    if enquiry_id < 1:
        raise HTTPException(status_code=400, detail="Invalid enquiry ID.")

    try:
        detail = get_enquiry_detail(enquiry_id)
    except DatabaseError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    if not detail:
        raise HTTPException(status_code=404, detail="Enquiry not found.")
    return detail


@app.patch("/api/admin/enquiries/{enquiry_id}")
def admin_update_enquiry(
    enquiry_id: int,
    payload: EnquiryUpdateRequest,
    session: dict[str, Any] = Depends(require_manager_csrf),
) -> dict[str, Any]:
    """Update enquiry status, CRM fields, notes, follow-up, or contact log (Manager/Owner)."""
    if enquiry_id < 1:
        raise HTTPException(status_code=400, detail="Invalid enquiry ID.")

    updates = payload.model_dump(exclude_unset=True)
    if not updates:
        raise HTTPException(status_code=400, detail="No valid update fields supplied.")

    try:
        updated = update_enquiry(
            enquiry_id,
            updates,
            actor_email=str(session.get("email") or session.get("sub") or ""),
            actor_role=str(session.get("role") or "manager"),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except DatabaseError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    if not updated:
        raise HTTPException(status_code=404, detail="Enquiry not found.")

    return {"enquiry": updated}


@app.post("/api/admin/enquiries/{enquiry_id}/notes", status_code=201)
def admin_add_enquiry_note(
    enquiry_id: int,
    payload: EnquiryNoteRequest,
    session: dict[str, Any] = Depends(require_manager_csrf),
) -> dict[str, Any]:
    """Add an internal follow-up note or contact activity log (Manager/Owner)."""
    if enquiry_id < 1:
        raise HTTPException(status_code=400, detail="Invalid enquiry ID.")

    is_contact = payload.action_type == "contact_logged"
    channel_suffix = f" via {payload.contact_channel}" if payload.contact_channel else ""
    summary = (
        f"Outbound contact logged{channel_suffix}."
        if is_contact
        else "Internal follow-up note added."
    )

    try:
        result = add_enquiry_activity(
            enquiry_id,
            actor_email=str(session.get("email") or session.get("sub") or ""),
            actor_role=str(session.get("role") or "manager"),
            action_type=payload.action_type,
            summary=summary,
            details=payload.note,
            mark_contacted=is_contact,
        )
    except DatabaseError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    if not result:
        raise HTTPException(status_code=404, detail="Enquiry not found.")

    return result


@app.delete("/api/admin/enquiries/{enquiry_id}")
def admin_delete_enquiry(
    enquiry_id: int,
    _session: dict[str, Any] = Depends(require_owner_csrf),
) -> dict[str, Any]:
    """Permanently delete a customer enquiry and its activity history (Owner only)."""
    if enquiry_id < 1:
        raise HTTPException(status_code=400, detail="Invalid enquiry ID.")

    try:
        deleted = delete_enquiry(enquiry_id)
    except DatabaseError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    if not deleted:
        raise HTTPException(status_code=404, detail="Enquiry not found.")

    return {"deleted": True, "id": enquiry_id}


@app.get("/api/admin/users")
def admin_list_users(
    _session: dict[str, Any] = Depends(require_owner_session),
) -> dict[str, Any]:
    """List Owner and authorized team member accounts (Owner only)."""
    try:
        return {"users": list_admin_users()}
    except DatabaseError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/admin/users", status_code=201)
def admin_create_user(
    payload: TeamUserCreateRequest,
    session: dict[str, Any] = Depends(require_owner_csrf),
) -> dict[str, Any]:
    """Authorize a new Manager or Viewer account by verified email (Owner only)."""
    try:
        owner_email = get_authorized_admin_email()
    except AdminAuthConfigError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    if payload.email == owner_email:
        raise HTTPException(
            status_code=400,
            detail="The primary Owner email cannot be added as a separate team role.",
        )

    try:
        user = create_team_user(
            email=payload.email,
            display_name=payload.display_name,
            role=payload.role,
            created_by=str(session.get("email") or owner_email),
        )
    except UserAlreadyExistsError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except DatabaseError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    return {"user": user}


@app.patch("/api/admin/users/{user_id}")
def admin_update_user(
    user_id: int,
    payload: TeamUserUpdateRequest,
    _session: dict[str, Any] = Depends(require_owner_csrf),
) -> dict[str, Any]:
    """Update a team member's display name, role, or activation state (Owner only)."""
    if user_id < 1:
        raise HTTPException(status_code=400, detail="Invalid user ID.")

    updates = payload.model_dump(exclude_unset=True)
    if not updates:
        raise HTTPException(status_code=400, detail="No valid update fields supplied.")

    try:
        updated = update_team_user(
            user_id,
            display_name=updates.get("display_name"),
            role=updates.get("role"),
            is_active=updates.get("is_active"),
        )
    except OwnerProtectedError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except DatabaseError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    if not updated:
        raise HTTPException(status_code=404, detail="Team user not found.")

    bound_uid = str(updated.pop("firebase_uid", "") or "")
    if payload.is_active is False and bound_uid:
        revoke_firebase_refresh_tokens(bound_uid)

    return {"user": updated}


@app.delete("/api/admin/users/{user_id}")
def admin_delete_user(
    user_id: int,
    _session: dict[str, Any] = Depends(require_owner_csrf),
) -> dict[str, Any]:
    """Remove an authorized Manager or Viewer account (Owner only)."""
    if user_id < 1:
        raise HTTPException(status_code=400, detail="Invalid user ID.")

    try:
        removed = delete_team_user(user_id)
    except OwnerProtectedError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except DatabaseError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    if not removed:
        raise HTTPException(status_code=404, detail="Team user not found.")

    if removed.get("firebase_uid"):
        revoke_firebase_refresh_tokens(str(removed["firebase_uid"]))

    return {"deleted": True, "id": user_id}


@app.get("/robots.txt", include_in_schema=False)
def serve_robots() -> FileResponse:
    """Serve search crawler directives."""
    return FileResponse(FRONTEND_DIR / "robots.txt", media_type="text/plain")


@app.get("/sitemap.xml", include_in_schema=False)
def serve_sitemap() -> FileResponse:
    """Serve the XML sitemap for public pages."""
    return FileResponse(FRONTEND_DIR / "sitemap.xml", media_type="application/xml")


@app.get("/favicon.ico", include_in_schema=False)
def serve_favicon() -> FileResponse:
    """Serve the SmartBiz AI brand favicon."""
    return FileResponse(FRONTEND_DIR / "assets" / "favicon.svg", media_type="image/svg+xml")


@app.get("/")
def serve_homepage() -> FileResponse:
    """Serve the SmartBiz AI homepage."""
    return FileResponse(FRONTEND_DIR / "index.html")


if FRONTEND_DIR.is_dir():
    app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")


if __name__ == "__main__":
    import uvicorn

    host = os.getenv("HOST", "127.0.0.1")
    port = int(os.getenv("PORT", "5000"))
    uvicorn.run("backend.app:app", host=host, port=port, reload=False)
