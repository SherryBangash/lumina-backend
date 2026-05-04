from typing import Optional
from sqlalchemy.orm import Session
from app.models import AuthSession
from app.repositories.base import BaseRepository
from app.repositories.interfaces import IAuthSessionRepository
from app.utils.datetime import utc_now

class AuthSessionRepository(BaseRepository[AuthSession], IAuthSessionRepository):
    def __init__(self):
        super().__init__(AuthSession)

    def get_by_hash(self, db: Session, token_hash: str) -> Optional[AuthSession]:
        return db.query(AuthSession).filter(AuthSession.refresh_token_hash == token_hash).first()

    def get_active_session(self, db: Session, session_id: int) -> Optional[AuthSession]:
        session = db.query(AuthSession).filter(AuthSession.id == session_id).first()
        if not session:
            return None
        if session.revoked_at is not None:
            return None
        if session.expires_at <= utc_now():
            return None
        return session

session_repo = AuthSessionRepository()
