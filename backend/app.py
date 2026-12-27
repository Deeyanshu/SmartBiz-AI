"""SmartBiz AI — FastAPI backend application."""

import os
import re
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Literal

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse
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
    revoke_session_token,
    verify_csrf,
    verify_google_enrollment_token,
    verify_session_token,
)
from backend.chatbot import ChatbotConfigError, ChatbotServiceError, generate_reply
from backend.database import (
    AdminAlreadyExistsError,
    DatabaseError,
    delete_enquiry,
    has_bound_firebase_admin,
    init_db,
    list_enquiries,
    save_enquiry,
    update_enquiry_status,
)
from backend.firebase_auth import (
    FirebaseConfigError,
    FirebaseVerificationError,
    get_public_firebase_config,
)

ROOT_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIR = ROOT_DIR / "frontend"
ENV_PATH = ROOT_DIR / ".env"

load_dotenv(dotenv_path=ENV_PATH)

EMAIL_REGEX = re.compile(
    r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+$"
)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Ensure database tables and indexes are initialized on application startup."""
    init_db()
    yield


app = FastAPI(title="SmartBiz AI", version="1.0.0", lifespan=lifespan)


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)


class ChatResponse(BaseModel):
    reply: str


class EnquiryRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    email: str = Field(..., min_length=5, max_length=254)
    service: str = Field(..., min_length=2, max_length=120)
    message: str = Field(..., min_length=5, max_length=3000)

    @field_validator("name", "service", "message", mode="before")
    @classmethod
    def strip_text(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip()
        return value

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip().lower()
        return value

    @field_validator("email")
    @classmethod
    def validate_email_format(cls, value: str) -> str:
        if "\r" in value or "\n" in value or ".." in value or not EMAIL_REGEX.match(value):
            raise ValueError("Please provide a valid email address.")
        return value


class EnquiryResponse(BaseModel):
    id: int
    status: str
    message: str


class FirebaseTokenRequest(BaseModel):
    id_token: str = Field(..., min_length=10, max_length=8192)
    remember_me: bool = False


class EnquiryStatusUpdateRequest(BaseModel):
    status: Literal["new", "reviewed"]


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
    """Dependency requiring a valid signed HttpOnly admin session cookie."""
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
    """Validate and persist a customer enquiry in the configured database."""
    try:
        enquiry_id = save_enquiry(
            name=payload.name,
            email=payload.email,
            service=payload.service,
            message=payload.message,
        )
    except DatabaseError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    return EnquiryResponse(
        id=enquiry_id,
        status="received",
        message="Thank you! Your enquiry has been received by SmartBiz AI.",
    )


@app.get("/api/auth/firebase-config")
def firebase_public_config(response: Response) -> dict[str, Any]:
    """Return non-secret Firebase Web SDK settings for client initialization."""
    response.headers["Cache-Control"] = "no-store"
    return get_public_firebase_config()


@app.get("/api/admin/setup-status")
def admin_setup_status(response: Response) -> dict[str, bool]:
    """Report whether initial Firebase administrator enrollment is still required."""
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
    """Bind the Google-verified Firebase UID to the administrator record once."""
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
        remember_me=False,
        auth_time=int(raw_auth_time) if raw_auth_time else None,
    )
    _set_admin_session_cookie(response, request, token, ttl, remember_me=False)
    return {
        "enrolled": True,
        "authenticated": True,
        "username": admin_record["username"],
        "csrf_token": csrf_token,
        "message": "Administrator account enrolled successfully. Redirecting to dashboard...",
    }


@app.post("/api/admin/login")
def admin_login(
    payload: FirebaseTokenRequest, request: Request, response: Response
) -> dict[str, Any]:
    """Verify a Firebase ID token, enforce ADMIN_EMAIL and bound UID, and issue session cookie."""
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
        remember_me=payload.remember_me,
        auth_time=admin_info.get("auth_time"),
    )
    _set_admin_session_cookie(response, request, token, ttl, remember_me=payload.remember_me)
    return {
        "authenticated": True,
        "username": admin_info["username"],
        "email": admin_info["email"],
        "csrf_token": csrf_token,
    }


@app.post("/api/admin/logout")
def admin_logout(
    request: Request,
    response: Response,
    _session: dict[str, Any] = Depends(require_admin_csrf),
) -> dict[str, bool]:
    """Revoke the current admin session and clear the session cookie."""
    revoke_session_token(request.cookies.get(SESSION_COOKIE_NAME))
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/", samesite="lax")
    return {"authenticated": False}


@app.get("/api/admin/me")
def admin_session_info(
    session: dict[str, Any] = Depends(require_admin_session),
) -> dict[str, Any]:
    """Verify the current admin session and return the session CSRF token."""
    return {
        "authenticated": True,
        "username": session["sub"],
        "email": session.get("email", ""),
        "csrf_token": session["csrf"],
    }


@app.get("/api/admin/enquiries")
def admin_list_enquiries(
    status: Literal["all", "new", "reviewed"] = Query(default="all"),
    search: str = Query(default="", max_length=120),
    _session: dict[str, Any] = Depends(require_admin_session),
) -> dict[str, Any]:
    """Return customer enquiries and summary counts for the authenticated admin."""
    status_filter = None if status == "all" else status
    try:
        enquiries, counts = list_enquiries(status_filter=status_filter, search=search)
    except DatabaseError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    return {"counts": counts, "enquiries": enquiries}


@app.patch("/api/admin/enquiries/{enquiry_id}")
def admin_update_enquiry(
    enquiry_id: int,
    payload: EnquiryStatusUpdateRequest,
    _session: dict[str, Any] = Depends(require_admin_csrf),
) -> dict[str, Any]:
    """Update an enquiry's status (new or reviewed)."""
    if enquiry_id < 1:
        raise HTTPException(status_code=400, detail="Invalid enquiry ID.")

    try:
        updated = update_enquiry_status(enquiry_id, payload.status)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except DatabaseError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    if not updated:
        raise HTTPException(status_code=404, detail="Enquiry not found.")

    return {"enquiry": updated}


@app.delete("/api/admin/enquiries/{enquiry_id}")
def admin_delete_enquiry(
    enquiry_id: int,
    _session: dict[str, Any] = Depends(require_admin_csrf),
) -> dict[str, Any]:
    """Delete a customer enquiry by ID."""
    if enquiry_id < 1:
        raise HTTPException(status_code=400, detail="Invalid enquiry ID.")

    try:
        deleted = delete_enquiry(enquiry_id)
    except DatabaseError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    if not deleted:
        raise HTTPException(status_code=404, detail="Enquiry not found.")

    return {"deleted": True, "id": enquiry_id}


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
