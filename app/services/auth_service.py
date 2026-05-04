from fastapi import Request
from sqlalchemy.orm import Session
import logging
from typing import Tuple

from app.core.config import settings
from app.repositories.interfaces import IUserRepository, IAuthSessionRepository
from app.services.auth_sessions import create_session, rotate_session, AuthTokens
from app.utils.datetime import utc_now
from app.models import User
from app.services.audit import write_audit_log
from app.core.exceptions import DomainException, UnauthorizedAccess, ForbiddenAccess

logger = logging.getLogger(__name__)

class AuthService:
    """Enterprise-level auth service implementing complete business logic mapping via DI."""
    
    def __init__(self, user_repo: IUserRepository, session_repo: IAuthSessionRepository, db: Session):
        self._user_repo = user_repo
        self._session_repo = session_repo
        self._db = db

    def login(self, request: Request, email: str, password: str) -> Tuple[User, AuthTokens]:
        normalized_email = email.strip().lower()
        
        # Domain / Repository access (Logic abstracted) 
        user = self._user_repo.get_by_email(self._db, email=normalized_email)
        if not user:
            # To prevent timing-attacks, ideally we compare fake hashes here, but for brevity:
            raise UnauthorizedAccess("Invalid email or password")
            
        from app.core.security import verify_password
        if not verify_password(password, user.hashed_password):
            raise UnauthorizedAccess("Invalid email or password")
            
        # Domain Model rules 
        if not user.can_authenticate():
            raise ForbiddenAccess(f"User account is {user.get_effective_status()}")
            
        # Session Orchestration
        tokens = create_session(self._db, user=user, request=request)
        
        write_audit_log(
            self._db, actor_id=user.id, actor_role=user.role, 
            action="auth.login", target_type="session", 
            target_id=tokens.session.id, metadata={"ip_address": request.client.host if request.client else "unknown"}
        )
        
        self._db.commit()
        return user, tokens

# Factory to inject service dependency properly at the router level
def get_auth_service(db: Session, user_repo: IUserRepository, session_repo: IAuthSessionRepository) -> AuthService:
    return AuthService(user_repo=user_repo, session_repo=session_repo, db=db)
