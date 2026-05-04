"""Authentication routes: signup, login, refresh, logout, and account settings."""

import logging
from datetime import timedelta
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.dependencies import CurrentSession, CurrentUser
from app.repositories.crud import AddressCRUD, UserCRUD
from app.models import PasswordResetToken
from app.db.session import get_db
from app.schemas.user import (
    PasswordResetConfirm,
    PasswordResetRequest,
    TokenResponse,
    UserAddressCreate,
    UserAddressResponse,
    UserAddressUpdate,
    UserCreate,
    UserLogin,
    UserPasswordChange,
    UserProfileUpdate,
    UserResponse,
)
from app.services.auth_service import AuthService
from app.core.dependencies import get_auth_service
from app.services.audit import write_audit_log
from app.services.auth_sessions import create_session, revoke_password_reset_token, revoke_session, rotate_session
from app.services.redis import get_redis_cache
from app.core.security import create_refresh_token, hash_refresh_token
from app.utils.datetime import utc_now

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/auth", tags=["Authentication"])


def _clean_optional_text(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


def _address_label(payload: UserAddressCreate | UserAddressUpdate) -> str:
    raw_label = getattr(payload, "label", None)
    if raw_label:
        cleaned = raw_label.strip()
        if cleaned:
            return cleaned

    city = getattr(payload, "city", None)
    recipient = getattr(payload, "recipient_name", None)

    if isinstance(city, str) and city.strip():
        return f"{city.strip()} Address"
    if isinstance(recipient, str) and recipient.strip():
        return f"{recipient.strip()} Address"
    return "Address"


def _refresh_cookie_secure() -> bool:
    return settings.backend_url.startswith("https://")


def _user_response(user: UserResponse | object) -> UserResponse:
    return UserResponse.model_validate(
        {
            "id": getattr(user, "id"),
            "email": getattr(user, "email"),
            "full_name": getattr(user, "full_name", None),
            "phone_number": getattr(user, "phone_number", None),
            "role": getattr(user, "role"),
            "roles": list(getattr(user, "role_names", [getattr(user, "role")])),
            "is_active": getattr(user, "is_active"),
            "seller_status": getattr(user, "seller_status", None),
            "created_at": getattr(user, "created_at"),
        }
    )


def _set_refresh_cookie(response: Response, refresh_token: str) -> None:
    response.set_cookie(
        key=settings.refresh_cookie_name,
        value=refresh_token,
        httponly=True,
        secure=_refresh_cookie_secure(),
        samesite="lax",
        max_age=settings.refresh_token_expiration_days * 24 * 60 * 60,
        path="/",
    )


def _clear_refresh_cookie(response: Response) -> None:
    response.delete_cookie(settings.refresh_cookie_name, path="/")


def _rate_limit_or_429(key: str, *, limit: int, window_seconds: int) -> None:
    allowed = get_redis_cache().set_rate_limit(key, limit=limit, window=window_seconds)
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many requests, please try again later",
        )


def _request_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


@router.post("/signup", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def signup(
    user_data: UserCreate,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> TokenResponse:
    """Register a new user account and create a revocable session."""
    ip_address = _request_ip(request)
    _rate_limit_or_429(f"auth:signup:ip:{ip_address}", limit=10, window_seconds=300)

    # Public signup must never mint privileged admin accounts.
    if user_data.role == "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin accounts cannot be created via public signup",
        )

    existing_user = UserCRUD.get_user_by_email(db, user_data.email)
    if existing_user:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email already registered",
        )

    user = UserCRUD.create_user(
        db,
        email=user_data.email,
        password=user_data.password,
        full_name=user_data.full_name,
        role=user_data.role,
    )
    if not user:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to create user",
        )

    tokens = create_session(db, user=user, request=request)
    write_audit_log(
        db,
        actor_id=user.id,
        actor_role=user.role,
        action="auth.signup",
        target_type="user",
        target_id=user.id,
        metadata={"ip_address": ip_address},
    )
    db.commit()
    db.refresh(user)
    _set_refresh_cookie(response, tokens.refresh_token)

    return TokenResponse(
        access_token=tokens.access_token,
        token_type="bearer",
        user=_user_response(user),
        expires_in_seconds=settings.jwt_expiration_seconds,
    )


@router.post("/login", response_model=TokenResponse)
def login(
    credentials: UserLogin,
    request: Request,
    response: Response,
    auth_service: AuthService = Depends(get_auth_service),
) -> TokenResponse:
    """Authenticate user and create a revocable session."""
    ip_address = _request_ip(request)
    normalized_email = credentials.email.strip().lower()
    _rate_limit_or_429(f"auth:login:ip:{ip_address}", limit=20, window_seconds=300)
    _rate_limit_or_429(f"auth:login:email:{normalized_email}", limit=8, window_seconds=300)

    # All domain rules, DB queries, auditing, and hashing are strictly decoupled
    # and managed behind a single generic DI factory service pattern!
    user, tokens = auth_service.login(request=request, email=normalized_email, password=credentials.password)
    
    _set_refresh_cookie(response, tokens.refresh_token)

    return TokenResponse(
        access_token=tokens.access_token,
        token_type="bearer",
        user=_user_response(user),
        expires_in_seconds=settings.jwt_expiration_seconds,
    )


@router.post("/refresh", response_model=TokenResponse)
def refresh_access_token(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> TokenResponse:
    """Rotate a refresh token into a new access token and session."""
    ip_address = _request_ip(request)
    _rate_limit_or_429(f"auth:refresh:ip:{ip_address}", limit=30, window_seconds=300)

    refresh_token = request.cookies.get(settings.refresh_cookie_name)
    if not refresh_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token missing",
        )

    rotated = rotate_session(db, refresh_token=refresh_token, request=request)
    if not rotated:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token is invalid or expired",
        )

    user, tokens = rotated
    write_audit_log(
        db,
        actor_id=user.id,
        actor_role=user.role,
        action="auth.refresh",
        target_type="session",
        target_id=tokens.session.id,
        metadata={"ip_address": ip_address},
    )
    db.commit()
    db.refresh(user)
    _set_refresh_cookie(response, tokens.refresh_token)

    return TokenResponse(
        access_token=tokens.access_token,
        token_type="bearer",
        user=_user_response(user),
        expires_in_seconds=settings.jwt_expiration_seconds,
    )


@router.post("/logout", status_code=status.HTTP_200_OK)
def logout(
    response: Response,
    current_user: CurrentUser,
    current_session: CurrentSession,
    db: Session = Depends(get_db),
) -> dict:
    """Revoke the current session and clear the refresh cookie."""
    revoke_session(db, current_session)
    write_audit_log(
        db,
        actor_id=current_user.id,
        actor_role=current_user.role,
        action="auth.logout",
        target_type="session",
        target_id=current_session.id,
    )
    db.commit()
    _clear_refresh_cookie(response)
    return {"message": "Successfully logged out"}


@router.post("/password-reset/request", status_code=status.HTTP_202_ACCEPTED)
def request_password_reset(
    payload: PasswordResetRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> dict:
    """Create a one-time password reset token when the user exists."""
    ip_address = _request_ip(request)
    _rate_limit_or_429(f"auth:reset-request:ip:{ip_address}", limit=10, window_seconds=900)
    _rate_limit_or_429(
        f"auth:reset-request:email:{payload.email.strip().lower()}",
        limit=5,
        window_seconds=900,
    )

    user = UserCRUD.get_user_by_email(db, payload.email.strip().lower())
    if user and user.is_active:
        raw_token = create_refresh_token()
        reset_token = PasswordResetToken(
            user_id=user.id,
            token_hash=hash_refresh_token(raw_token),
            expires_at=utc_now() + timedelta(minutes=settings.password_reset_expiration_minutes),
        )
        db.add(reset_token)
        write_audit_log(
            db,
            actor_id=user.id,
            actor_role=user.role,
            action="auth.password_reset_requested",
            target_type="user",
            target_id=user.id,
            metadata={"ip_address": ip_address},
        )
        db.commit()
        if settings.debug:
            return {"message": "Password reset requested", "token": raw_token}

    return {"message": "If the account exists, a password reset instruction has been created"}


@router.post("/password-reset/confirm", status_code=status.HTTP_200_OK)
def confirm_password_reset(
    payload: PasswordResetConfirm,
    db: Session = Depends(get_db),
) -> dict:
    """Complete password reset and revoke existing sessions."""
    token_hash = hash_refresh_token(payload.token)
    record = (
        db.query(PasswordResetToken)
        .filter(PasswordResetToken.token_hash == token_hash)
        .first()
    )
    if not record or record.used_at is not None or record.expires_at <= utc_now():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Password reset token is invalid or expired",
        )

    user = record.user
    updated_user = UserCRUD.update_password(db, user, payload.password)
    if not updated_user:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to update password",
        )

    for session in user.auth_sessions:
        revoke_session(db, session)
    revoke_password_reset_token(record)
    write_audit_log(
        db,
        actor_id=user.id,
        actor_role=user.role,
        action="auth.password_reset_completed",
        target_type="user",
        target_id=user.id,
    )
    db.commit()
    return {"message": "Password updated successfully"}


@router.get("/me", response_model=UserResponse)
def get_current_user_profile(
    current_user: CurrentUser,
) -> UserResponse:
    """Get current authenticated user's profile."""
    return _user_response(current_user)


@router.patch("/me", response_model=UserResponse)
def update_current_user_profile(
    payload: UserProfileUpdate,
    current_user: CurrentUser,
    db: Session = Depends(get_db),
) -> UserResponse:
    """Update editable fields on the current user's profile."""
    updates = payload.model_dump(exclude_unset=True)
    if not updates:
        return _user_response(current_user)

    user = UserCRUD.update_profile(
        db,
        current_user,
        full_name=_clean_optional_text(updates["full_name"]) if "full_name" in updates else None,
        phone_number=(
            _clean_optional_text(updates["phone_number"])
            if "phone_number" in updates
            else None
        ),
    )
    if not user:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to update profile",
        )


    write_audit_log(
        db,
        actor_id=user.id,
        actor_role=user.role,
        action="user.profile_updated",
        target_type="user",
        target_id=user.id,
    )
    db.commit()
    return _user_response(user)


@router.post("/change-password", status_code=status.HTTP_200_OK)
def change_password(
    payload: UserPasswordChange,
    current_user: CurrentUser,
    db: Session = Depends(get_db),
) -> dict:
    """Change the current user's password after verifying the current one."""
    from app.core.security import verify_password
    
    if not verify_password(payload.current_password, current_user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Incorrect current password",
        )

    updated_user = UserCRUD.update_password(db, current_user, payload.new_password)
    if not updated_user:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to update password",
        )

    write_audit_log(
        db,
        actor_id=current_user.id,
        actor_role=current_user.role,
        action="user.password_changed",
        target_type="user",
        target_id=current_user.id,
    )
    db.commit()
    return {"message": "Password changed successfully"}


@router.get("/addresses", response_model=list[UserAddressResponse])
def list_saved_addresses(
    current_user: CurrentUser,
    db: Session = Depends(get_db),
) -> list[UserAddressResponse]:
    """List saved addresses for the current user."""
    addresses = AddressCRUD.list_addresses(db, current_user.id)
    return [UserAddressResponse.model_validate(address) for address in addresses]


@router.post("/addresses", response_model=UserAddressResponse, status_code=status.HTTP_201_CREATED)
def create_saved_address(
    payload: UserAddressCreate,
    current_user: CurrentUser,
    db: Session = Depends(get_db),
) -> UserAddressResponse:
    """Create a new saved address for the current user."""
    address = AddressCRUD.create_address(
        db,
        current_user.id,
        {
            "label": _address_label(payload),
            "recipient_name": payload.recipient_name.strip(),
            "line1": payload.line1.strip(),
            "line2": _clean_optional_text(payload.line2),
            "city": payload.city.strip(),
            "state": payload.state.strip(),
            "postal_code": payload.postal_code.strip(),
            "country": payload.country.strip(),
            "phone_number": _clean_optional_text(payload.phone_number),
            "is_default": payload.is_default,
        },
    )
    if not address:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to save address",
        )

    write_audit_log(
        db,
        actor_id=current_user.id,
        actor_role=current_user.role,
        action="user.address_created",
        target_type="address",
        target_id=address.id,
    )
    db.commit()
    return UserAddressResponse.model_validate(address)


@router.api_route(
    "/addresses/{address_id}",
    methods=["PUT", "PATCH"],
    response_model=UserAddressResponse,
)
def update_saved_address(
    address_id: int,
    payload: UserAddressUpdate,
    current_user: CurrentUser,
    db: Session = Depends(get_db),
) -> UserAddressResponse:
    """Update an existing saved address."""
    address = AddressCRUD.get_address(db, address_id, current_user.id)
    if not address:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Address not found",
        )

    updates = payload.model_dump(exclude_unset=True)
    if not updates:
        return UserAddressResponse.model_validate(address)

    normalized_updates = {
        key: _clean_optional_text(value) if isinstance(value, str) else value
        for key, value in updates.items()
    }
    if "label" in updates:
        normalized_updates["label"] = _address_label(payload)

    updated_address = AddressCRUD.update_address(db, address, normalized_updates)
    if not updated_address:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to update address",
        )

    write_audit_log(
        db,
        actor_id=current_user.id,
        actor_role=current_user.role,
        action="user.address_updated",
        target_type="address",
        target_id=address_id,
    )
    db.commit()
    return UserAddressResponse.model_validate(updated_address)


@router.delete("/addresses/{address_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_saved_address(
    address_id: int,
    current_user: CurrentUser,
    db: Session = Depends(get_db),
) -> Response:
    """Delete a saved address."""
    address = AddressCRUD.get_address(db, address_id, current_user.id)
    if not address:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Address not found",
        )

    deleted = AddressCRUD.delete_address(db, address)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to delete address",
        )

    write_audit_log(
        db,
        actor_id=current_user.id,
        actor_role=current_user.role,
        action="user.address_deleted",
        target_type="address",
        target_id=address_id,
    )
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
