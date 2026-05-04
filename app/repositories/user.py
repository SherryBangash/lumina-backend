from typing import Optional
from sqlalchemy.orm import Session
from app.models import User, UserRole, PasswordResetToken
from app.repositories.base import BaseRepository
from app.repositories.interfaces import IUserRepository

class UserRepository(BaseRepository[User], IUserRepository):
    def __init__(self):
        super().__init__(User)
        
    def get_by_email(self, db: Session, email: str) -> Optional[User]:
        return db.query(User).filter(User.email == email).first()

    def get_by_reset_token_hash(self, db: Session, token_hash: str) -> Optional[PasswordResetToken]:
        return db.query(PasswordResetToken).filter(PasswordResetToken.token_hash == token_hash).first()

user_repo = UserRepository()
