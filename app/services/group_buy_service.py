"""Group-Buy Quest Service – Gamified social commerce logic."""
import logging
from datetime import timedelta
from typing import List, Optional
from sqlalchemy.orm import Session
from app.models import GroupBuySession, GroupBuyParticipant, Product, User, Order
from app.utils.datetime import utc_now

logger = logging.getLogger(__name__)

class GroupBuyService:
    def __init__(self, db: Session):
        self.db = db

    def create_session(self, product_id: int, creator_id: int, target: int = 5, discount: int = 20) -> GroupBuySession:
        session = GroupBuySession(
            product_id=product_id,
            creator_id=creator_id,
            target_participants=target,
            discount_percent=discount,
            expires_at=utc_now() + timedelta(hours=24),
            status="active"
        )
        self.db.add(session)
        self.db.commit()
        self.db.refresh(session)
        
        # Add creator as first participant
        self.join_session(session.id, creator_id)
        return session


    def join_session(self, session_id: int, user_id: int, referrer_id: Optional[int] = None) -> bool:
        session = self.db.query(GroupBuySession).filter(GroupBuySession.id == session_id, GroupBuySession.status == "active").first()
        if not session:
            return False
            
        if session.expires_at < utc_now():
            session.status = "expired"
            self.db.commit()
            return False

        existing = self.db.query(GroupBuyParticipant).filter_by(session_id=session_id, user_id=user_id).first()
        if existing:
            return True

        participant = GroupBuyParticipant(
            session_id=session_id, 
            user_id=user_id,
            referrer_id=referrer_id
        )
        self.db.add(participant)
        self.db.commit()
        
        # Check if target met
        count = self.db.query(GroupBuyParticipant).filter_by(session_id=session_id).count()
        if count >= session.target_participants:
            session.status = "success"
            self.db.commit()
            
        return True

    def get_active_sessions(self, product_id: Optional[int] = None) -> List[GroupBuySession]:
        query = self.db.query(GroupBuySession).filter(GroupBuySession.status == "active", GroupBuySession.expires_at > utc_now())
        if product_id:
            query = query.filter(GroupBuySession.product_id == product_id)
        return query.all()
