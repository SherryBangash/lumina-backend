"""Session-backed auth helpers with refresh-token rotation."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta

from fastapi import Request
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import create_access_token, create_refresh_token, hash_refresh_token
from app.models import AuthSession, PasswordResetToken, User
from app.utils.datetime import utc_now
from app.repositories.auth_session import session_repo
from app.repositories.user import user_repo

@dataclass
class AuthTokens:
    """Issued auth token bundle."""

    access_token: str
    refresh_token: str
    session: AuthSession


def _access_token_payload(user: User, session: AuthSession) -> dict:
    return {
        "sub": user.id,
        "email": user.email,
        "role": user.role,
        "roles": user.role_names,
        "sid": session.id,
    }


def _session_expiry() -> tuple[timedelta, timedelta]:
    return (
        timedelta(seconds=settings.jwt_expiration_seconds),
        timedelta(days=settings.refresh_token_expiration_days),
    )


def create_session(
    db: Session,
    *,
    user: User,
    request: Request | None = None,
    token_family: str | None = None,
    previous_session: AuthSession | None = None,
) -> AuthTokens:
    """Create a new auth session and issue access/refresh tokens."""
    access_delta, refresh_delta = _session_expiry()
    refresh_token = create_refresh_token()
    
    session_data = {
        "user_id": user.id,
        "token_family": token_family or create_refresh_token(),
        "refresh_token_hash": hash_refresh_token(refresh_token),
        "user_agent": request.headers.get("user-agent") if request else None,
        "ip_address": request.client.host if request and request.client else None,
        "expires_at": utc_now() + refresh_delta,
        "previous_session_id": previous_session.id if previous_session else None,
    }
    
    session = session_repo.create(db, obj_in=session_data)

    access_token = create_access_token(
        data=_access_token_payload(user, session),
        expires_delta=access_delta,
    )
    return AuthTokens(access_token=access_token, refresh_token=refresh_token, session=session)


def get_active_session(db: Session, session_id: int) -> AuthSession | None:
    """Fetch an active, non-revoked session by id."""
    return session_repo.get_active_session(db, session_id)


def rotate_session(
    db: Session,
    *,
    refresh_token: str,
    request: Request | None = None,
) -> tuple[User, AuthTokens] | None:
    """Rotate a refresh token into a new session in the same family."""
    token_hash = hash_refresh_token(refresh_token)
    
    current_session = session_repo.get_by_hash(db, token_hash)
    if not current_session:
        return None
    if current_session.revoked_at is not None or current_session.expires_at <= utc_now():
        return None

    user = user_repo.get(db, current_session.user_id)
    if not user or not user.is_active:
        return None

    # Mark old session revoked in current transaction to reduce rotation race windows.
    now = utc_now()
    current_session.revoked_at = now
    current_session.last_used_at = now
    db.add(current_session)
    db.flush()
    
    tokens = create_session(
        db,
        user=user,
        request=request,
        token_family=current_session.token_family,
        previous_session=current_session,
    )
    return user, tokens


def revoke_session(db: Session, session: AuthSession | None) -> None:
    """Revoke a live session."""
    if session and session.revoked_at is None:
        session_repo.update(db, db_obj=session, obj_in={"revoked_at": utc_now()})


def revoke_password_reset_token(db: Session, token: PasswordResetToken) -> None:
    """Mark a password reset token as used."""
    # Assume we use bare sqlalchemy obj updates or a repository here, but for now:
    token.used_at = utc_now()
    db.add(token)
