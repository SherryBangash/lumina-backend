"""Advanced chatbot service with multi-turn conversations and context memory."""
import json
import logging
import uuid
from typing import List, Optional, Tuple

from sqlalchemy.orm import Session

from app.models import ConversationHistory, Product
from app.utils.datetime import utc_now, utc_now_iso

logger = logging.getLogger(__name__)


class ChatbotService:
    """Multi-turn conversational AI with product context."""

    def __init__(self, db: Session):
        """Initialize chatbot service."""
        self.db = db
        self.max_messages_per_conversation = 50
        self.context_limit = 3000

    def create_conversation(self, user_id: int) -> str:
        """Create new conversation thread."""
        conversation_id = str(uuid.uuid4())
        
        try:
            conv = ConversationHistory(
                user_id=user_id,
                conversation_id=conversation_id,
                messages=json.dumps([
                    {
                        "role": "assistant",
                        "content": "Hello! How can I help you find the perfect product today?",
                        "timestamp": utc_now_iso(),
                    }
                ]),
            )
            self.db.add(conv)
            self.db.commit()
            return conversation_id
        except Exception as e:
            logger.error("Create conversation error: %s", e)
            return None

    def add_message(
        self,
        user_id: int,
        conversation_id: str,
        message: str,
        role: str = "user",
    ) -> bool:
        """Add message to conversation."""
        try:
            conv = self.db.query(ConversationHistory).filter(
                ConversationHistory.user_id == user_id,
                ConversationHistory.conversation_id == conversation_id,
            ).first()

            if not conv:
                return False

            messages = json.loads(conv.messages)

            # Check message limit
            if len(messages) >= self.max_messages_per_conversation:
                messages = messages[-self.max_messages_per_conversation + 1:]

            # Add new message
            messages.append({
                "role": role,
                "content": message,
                "timestamp": utc_now_iso(),
            })

            conv.messages = json.dumps(messages)
            conv.updated_at = utc_now()
            self.db.commit()
            return True

        except Exception as e:
            logger.error("Add message error: %s", e)
            self.db.rollback()
            return False

    def generate_response(
        self,
        user_id: int,
        conversation_id: str,
        user_message: str,
    ) -> Tuple[Optional[str], List[int]]:
        """Generate chatbot response with relevant products."""
        try:
            # Add user message
            self.add_message(user_id, conversation_id, user_message, role="user")

            # Get conversation context
            conv = self.db.query(ConversationHistory).filter(
                ConversationHistory.user_id == user_id,
                ConversationHistory.conversation_id == conversation_id,
            ).first()

            if not conv:
                return None, []

            messages = json.loads(conv.messages)

            # Build context for LLM
            context = self._build_context(messages)

            # Search for relevant products
            relevant_products = self._search_products(user_message, user_id)

            # Generate response (simulated - in production: call Ollama/LLM API)
            response = self._simulate_response(user_message, relevant_products)

            # Save response
            self.add_message(user_id, conversation_id, response, role="assistant")

            # Update conversation with product context
            if relevant_products:
                conv.context_products = json.dumps([p.id for p in relevant_products])
                self.db.commit()

            product_ids = [p.id for p in relevant_products]
            return response, product_ids

        except Exception as e:
            logger.error("Generate response error: %s", e)
            return None, []

    def _build_context(self, messages: List[dict]) -> str:
        """Build conversation context for LLM."""
        context = ""
        for msg in messages[-5:]:  # Last 5 messages for context window
            role = msg["role"].upper()
            content = msg["content"]
            context += f"{role}: {content}\n"
        return context

    def _search_products(self, query: str, user_id: int, limit: int = 5) -> List[Product]:
        """Search for relevant products based on query."""
        try:
            # Simple keyword search (in production: use semantic search via Weaviate)
            products = (
                self.db.query(Product)
                .filter(Product.is_active.is_(True))
                .filter(
                    (Product.name.ilike(f"%{query}%")) |
                    (Product.description.ilike(f"%{query}%"))
                )
                .order_by(Product.rating_avg.desc())
                .limit(limit)
                .all()
            )
            return products
        except Exception as e:
            logger.error("Product search error: %s", e)
            return []

    def _simulate_response(self, user_message: str, products: List[Product]) -> str:
        """Generate conversational response."""
        # Simulated responses - in production: call LLM
        if any(word in user_message.lower() for word in ["help", "hi", "hello"]):
            return "I''d be happy to help! Are you looking for any specific products?"

        if products:
            product_names = ", ".join([p.name for p in products[:3]])
            return f"I found some great options for you: {product_names}. Would you like more details?"

        if any(word in user_message.lower() for word in ["price", "cost", "expensive"]):
            return "We have options at all price points. What''s your budget?"

        return "That''s interesting! Let me find some products that might interest you."

    def get_conversation_history(
        self,
        user_id: int,
        conversation_id: str,
    ) -> List[dict]:
        """Get conversation messages."""
        try:
            conv = self.db.query(ConversationHistory).filter(
                ConversationHistory.user_id == user_id,
                ConversationHistory.conversation_id == conversation_id,
            ).first()

            if not conv:
                return []

            return json.loads(conv.messages)

        except Exception as e:
            logger.error("Get history error: %s", e)
            return []

    def get_all_conversations(self, user_id: int) -> List[dict]:
        """Get all conversations for user."""
        try:
            conversations = self.db.query(ConversationHistory).filter(
                ConversationHistory.user_id == user_id
            ).order_by(ConversationHistory.updated_at.desc()).all()

            return [
                {
                    "conversation_id": c.conversation_id,
                    "title": c.title or "Untitled",
                    "created_at": c.created_at.isoformat(),
                    "updated_at": c.updated_at.isoformat(),
                    "message_count": len(json.loads(c.messages)),
                }
                for c in conversations
            ]

        except Exception as e:
            logger.error("Get conversations error: %s", e)
            return []

    def delete_conversation(self, user_id: int, conversation_id: str) -> bool:
        """Delete conversation."""
        try:
            conv = self.db.query(ConversationHistory).filter(
                ConversationHistory.user_id == user_id,
                ConversationHistory.conversation_id == conversation_id,
            ).first()

            if conv:
                self.db.delete(conv)
                self.db.commit()
                return True
            return False

        except Exception as e:
            logger.error("Delete conversation error: %s", e)
            self.db.rollback()
            return False

    def set_conversation_title(self, user_id: int, conversation_id: str, title: str) -> bool:
        """Set conversation title."""
        try:
            conv = self.db.query(ConversationHistory).filter(
                ConversationHistory.user_id == user_id,
                ConversationHistory.conversation_id == conversation_id,
            ).first()

            if conv:
                conv.title = title[:255]
                self.db.commit()
                return True
            return False

        except Exception as e:
            logger.error("Set title error: %s", e)
            self.db.rollback()
            return False
