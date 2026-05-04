import pytest
from typing import Optional, Any
from unittest.mock import MagicMock

# Import the interfaces and models
from app.repositories.interfaces import IUserRepository, IAuthSessionRepository
from app.models import User, AuthSession
from app.services.auth_service import AuthService
from app.core.exceptions import UnauthorizedAccess, ForbiddenAccess

class MockUserRepository(IUserRepository):
    """In-memory testing mock for user repository without a real DB."""
    def __init__(self, users=None):
        self.users = users or []

    def get(self, db: Any, id: Any) -> Optional[User]: pass
    def create(self, db: Any, obj_in: Any) -> Any: pass
    def update(self, db: Any, *, db_obj: Any, obj_in: Any) -> Any: pass
    def remove(self, db: Any, *, id: Any) -> Optional[Any]: pass
    
    def get_by_email(self, db: Any, *, email: str) -> Optional[User]:
        return next((u for u in self.users if u.email == email), None)

    def get_by_reset_token_hash(self, db: Any, *, token_hash: str) -> Optional[Any]:
        pass

class MockAuthSessionRepository(IAuthSessionRepository):
    def get(self, db: Any, id: Any) -> Optional[AuthSession]: pass
    def create(self, db: Any, obj_in: Any) -> Any: pass
    def update(self, db: Any, *, db_obj: Any, obj_in: Any) -> Any: pass
    def remove(self, db: Any, *, id: Any) -> Optional[Any]: pass
    def get_by_hash(self, db: Any, *, token_hash: str) -> Optional[AuthSession]: pass
    def get_active_session(self, db: Any, *, session_id: int) -> Optional[AuthSession]: pass

def test_auth_service_rejects_inactive_user():
    # Arrange domain models
    inactive_user = User(id=1, email="test@example.com", is_active=False)
    inactive_user.hashed_password = "fake_hash"  # This bypasses the password check implicitly for this mock

    mock_db = MagicMock()
    # Provide nested transaction mock
    mock_db.in_transaction.return_value = False
    context_manager_mock = MagicMock()
    mock_db.begin.return_value = context_manager_mock

    user_repo = MockUserRepository([inactive_user])
    session_repo = MockAuthSessionRepository()
    
    auth_service = AuthService(user_repo, session_repo, mock_db)
    mock_request = MagicMock()

    # Stub the security verification globally
    import app.core.security
    app.core.security.verify_password = MagicMock(return_value=True)

    # Act & Assert
    with pytest.raises(ForbiddenAccess) as exc_info:
        auth_service.login(mock_request, "test@example.com", "password")

    assert "inactive" in str(exc_info.value)
    
def test_auth_service_rejects_invalid_email():
    mock_db = MagicMock()
    mock_db.in_transaction.return_value = False
    mock_db.begin.return_value = MagicMock()

    user_repo = MockUserRepository([])
    session_repo = MockAuthSessionRepository()
    
    auth_service = AuthService(user_repo, session_repo, mock_db)
    
    with pytest.raises(UnauthorizedAccess):
        auth_service.login(MagicMock(), "missing@example.com", "password")
