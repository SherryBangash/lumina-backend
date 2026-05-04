"""Dependency injection for authentication, RBAC, and services."""
import logging
import contextvars
from typing import Annotated, Optional

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError
from sqlalchemy.orm import Session

from app.core.security import decode_token
from app.models import AuthSession, User
from app.db.session import get_db
from app.services.auth_sessions import get_active_session

from app.repositories.interfaces import IUserRepository, IAuthSessionRepository
from app.repositories.order import IOrderRepository, order_repo as concrete_order_repo
from app.repositories.user import user_repo as concrete_user_repo
from app.repositories.auth_session import session_repo as concrete_session_repo
from app.services.auth_service import AuthService
from app.services.order_service import OrderService

logger = logging.getLogger(__name__)

security = HTTPBearer(auto_error=False)

from app.core.context import set_tenant_id

ROLE_PERMISSIONS: dict[str, set[str]] = {
    "admin": {"*"},
    "manager": {
        "dashboard:read",
        "orders:read",
        "orders:update",
        "analytics:read",
        "products:read",
        "products:update",
        "logistics:read",
        "logistics:update",
    },
    "staff": {
        "dashboard:read",
        "orders:read",
        "products:read",
        "logistics:read",
    },
    "seller": {
        "dashboard:read",
        "orders:read",
        "orders:update",
        "products:read",
        "products:update",
        "analytics:read",
        "payments:read",
        "payments:update",
        "logistics:read",
        "logistics:update",
    },
    "customer": {
        "orders:read",
        "profile:update",
    }
}

# Removed local get_tenant_id/set_tenant_id as they are in app.core.context


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(security),
    db: Session = Depends(get_db),
) -> User:
    """Extract and validate JWT token, return current user."""
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )

    if credentials is None:
        raise credentials_exception

    try:
        token_str = credentials.credentials
        payload = decode_token(token_str)

        if payload is None:
            raise credentials_exception

        user_id: Optional[int] = payload.get("sub")
        session_id: Optional[int] = payload.get("sid")
        if user_id is None or session_id is None:
            raise credentials_exception

        user_id = int(user_id)
        session_id = int(session_id)
    except (JWTError, ValueError) as e:
        logger.warning("JWT validation failed: %s", e)
        raise credentials_exception

    session = get_active_session(db, session_id)
    if session is None or session.user_id != user_id:
        raise credentials_exception

    user = db.query(User).filter(User.id == user_id).first()
    if user is None:
        logger.warning("User not found for ID: %s", user_id)
        raise credentials_exception

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is inactive",
        )

    logger.debug("Authenticated user: %s", user.email)
    # Bind tenant context if user is a seller
    if user.has_role("seller") or user.has_role("admin"):
        set_tenant_id(user.id if user.has_role("seller") else None)
    
    return user


async def get_current_session(
    credentials: HTTPAuthorizationCredentials | None = Depends(security),
    db: Session = Depends(get_db),
) -> AuthSession:
    """Return the current active auth session."""
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if credentials is None:
        raise credentials_exception

    try:
        payload = decode_token(credentials.credentials)
        session_id = int(payload["sid"]) if payload and payload.get("sid") else None
    except (TypeError, ValueError, KeyError):
        session_id = None

    if session_id is None:
        raise credentials_exception

    session = get_active_session(db, session_id)
    if session is None:
        raise credentials_exception

    return session


async def get_current_admin(
    current_user: Annotated[User, Depends(get_current_user)],
) -> User:
    """Verify current user is an admin."""
    if not current_user.has_role("admin"):
        logger.warning("Unauthorized admin attempt: %s", current_user.email)
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin access required",
        )
    return current_user


def require_permission(permission: str):
    """Return dependency function that enforces RBAC permission matrix."""
    async def dependency(current_user: Annotated[User, Depends(get_current_user)]) -> User:
        for role in current_user.role_names:
            allowed = ROLE_PERMISSIONS.get(role, set())
            if "*" in allowed or permission in allowed:
                return current_user
        logger.warning(
            "Permission denied for user_id=%s permission=%s roles=%s",
            current_user.id,
            permission,
            current_user.role_names,
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Missing permission: {permission}",
        )
    return dependency


async def get_current_seller(
    current_user: Annotated[User, Depends(get_current_user)],
) -> User:
    """Verify current user is a seller or admin."""
    if not current_user.has_role("seller") and not current_user.has_role("admin"):
        logger.warning("Unauthorized seller attempt: %s", current_user.email)
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Seller access required",
        )
    return current_user


async def get_current_customer(
    current_user: Annotated[User, Depends(get_current_user)],
) -> User:
    """Verify current user is authenticated."""
    return current_user


# Type aliases
CurrentUser = Annotated[User, Depends(get_current_user)]
CurrentAdmin = Annotated[User, Depends(get_current_admin)]
CurrentSeller = Annotated[User, Depends(get_current_seller)]
CurrentCustomer = Annotated[User, Depends(get_current_customer)]
CurrentSession = Annotated[AuthSession, Depends(get_current_session)]


# Providers / Factories for Repositories (DI bindings)
def get_user_repository() -> IUserRepository:
    """Dependency provider for User Repository."""
    return concrete_user_repo

def get_auth_session_repository() -> IAuthSessionRepository:
    """Dependency provider for Auth Session Repository."""
    return concrete_session_repo

def get_order_repository() -> IOrderRepository:
    return concrete_order_repo

# Providers / Factories for Services (DI bindings)
def get_auth_service(
    db: Session = Depends(get_db),
    user_repo: IUserRepository = Depends(get_user_repository),
    session_repo: IAuthSessionRepository = Depends(get_auth_session_repository),
) -> AuthService:
    """Dependency provider for Auth Service, instantiating the class dynamically."""
    return AuthService(user_repo=user_repo, session_repo=session_repo, db=db)

def get_order_service(
    db: Session = Depends(get_db),
    order_repo: IOrderRepository = Depends(get_order_repository),
) -> OrderService:
    return OrderService(order_repo=order_repo, db=db)


async def get_optional_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(security),
    db: Session = Depends(get_db),
) -> User | None:
    """Return the current user if authenticated, or None for guests."""
    if credentials is None:
        return None
    try:
        from app.core.security import decode_token
        from app.services.auth_sessions import get_active_session
        payload = decode_token(credentials.credentials)
        if payload is None:
            return None
        user_id = int(payload.get("sub", 0))
        session_id = int(payload.get("sid", 0))
        session = get_active_session(db, session_id)
        if session is None or session.user_id != user_id:
            return None
        return db.query(User).filter(User.id == user_id).first()
    except Exception:
        return None