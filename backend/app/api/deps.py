"""FastAPI dependency injection helpers for database and JWT auth."""

from fastapi import Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import AuthenticationError, AuthorizationError
from app.core.security import decode_access_token, oauth2_scheme
from app.db.session import get_db
from app.models.enums import UserRole
from app.models.user import User


def get_current_user(
    token: str | None = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> User:
    """Resolve and verify the currently authenticated user from a Bearer JWT."""
    if not token:
        raise AuthenticationError("Missing bearer authentication token")

    payload = decode_access_token(token)
    email = str(payload["sub"]).strip().lower()

    user = db.scalar(select(User).where(User.email == email))
    if user is None or not user.is_active:
        raise AuthenticationError("User account is inactive or no longer exists")
    return user


def get_current_admin(current_user: User = Depends(get_current_user)) -> User:
    """Require admin privileges for protected management routes."""
    if current_user.role != UserRole.ADMIN.value:
        raise AuthorizationError("Admin privileges required")
    return current_user
