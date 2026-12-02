"""Authentication router: JWT login and current-user profile."""

import logging

from fastapi import APIRouter, Depends, Request
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_admin
from app.core.config import get_settings
from app.core.exceptions import AuthenticationError
from app.core.security import create_access_token, verify_password
from app.db.session import get_db
from app.models.user import User
from app.schemas.auth import LoginRequest, TokenResponse, UserRead

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/auth", tags=["Authentication"])

_LOGIN_OPENAPI_EXTRA = {
    "requestBody": {
        "required": True,
        "content": {
            "application/json": {
                "schema": {
                    "type": "object",
                    "required": ["email", "password"],
                    "properties": {
                        "email": {"type": "string", "format": "email"},
                        "password": {"type": "string", "format": "password"},
                    },
                }
            },
            "application/x-www-form-urlencoded": {
                "schema": {
                    "type": "object",
                    "required": ["username", "password"],
                    "properties": {
                        "username": {"type": "string", "description": "Admin email address"},
                        "password": {"type": "string", "format": "password"},
                    },
                }
            },
        },
    }
}


@router.post(
    "/login",
    response_model=TokenResponse,
    summary="Admin login (JSON or OAuth2 form)",
    openapi_extra=_LOGIN_OPENAPI_EXTRA,
)
async def login(request: Request, db: Session = Depends(get_db)) -> TokenResponse:
    """Authenticate an admin user and issue a JWT bearer token.

    Accepts either JSON (`{"email": "...", "password": "..."}`) or
    `application/x-www-form-urlencoded` (`username`, `password`) so Swagger `/docs`
    OAuth2 authorization works directly.
    """
    content_type = (request.headers.get("content-type") or "").lower()

    if "application/x-www-form-urlencoded" in content_type or "multipart/form-data" in content_type:
        form = await request.form()
        raw_email = str(form.get("username") or form.get("email") or "").strip()
        raw_password = str(form.get("password") or "")
        try:
            credentials = LoginRequest(email=raw_email, password=raw_password)
        except ValidationError as exc:
            raise RequestValidationError(exc.errors()) from exc
    else:
        try:
            body = await request.json()
        except Exception as exc:
            raise AuthenticationError("Invalid login request payload") from exc
        try:
            credentials = LoginRequest.model_validate(body)
        except ValidationError as exc:
            raise RequestValidationError(exc.errors()) from exc

    normalized_email = credentials.email.strip().lower()
    user = db.scalar(select(User).where(User.email == normalized_email))
    if user is None or not user.is_active:
        logger.warning("Failed login attempt", extra={"email": normalized_email})
        raise AuthenticationError("Invalid email or password")

    if not verify_password(credentials.password, user.hashed_password):
        logger.warning("Failed login attempt (bad password)", extra={"email": normalized_email})
        raise AuthenticationError("Invalid email or password")

    settings = get_settings()
    token = create_access_token(subject=user.email, role=user.role)
    logger.info("Admin login succeeded", extra={"email": user.email})
    return TokenResponse(
        access_token=token,
        token_type="bearer",
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    )


@router.get("/me", response_model=UserRead, summary="Get authenticated admin profile")
def read_current_admin(current_user: User = Depends(get_current_admin)) -> User:
    """Return profile metadata for the authenticated admin user."""
    return current_user
