"""Chatbot and multi-turn conversation endpoints."""
import logging

from fastapi import APIRouter, Depends, HTTPException

from app.core.dependencies import get_current_customer
from app.db.session import get_db
from app.models import User
from app.schemas.chatbot import ChatRequest, ChatResponse, ConversationCreateResponse, ConversationResponse, ConversationsListResponse
from app.services.chatbot_service import ChatbotService
from app.utils.datetime import utc_now

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/chat", tags=["chatbot"])


@router.post("/conversations", response_model=ConversationCreateResponse, status_code=201)
def create_conversation(
    current_user: User = Depends(get_current_customer),
    db = Depends(get_db),
):
    """Create new conversation thread."""
    try:
        chatbot = ChatbotService(db)
        conv_id = chatbot.create_conversation(current_user.id)
        if not conv_id:
            raise HTTPException(status_code=500, detail="Failed to create conversation")
        
        return ConversationCreateResponse(
            conversation_id=conv_id,
            created_at=utc_now(),
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Create conversation error: %s", e)
        raise HTTPException(status_code=500, detail="Failed to create conversation")


@router.post("/message", response_model=ChatResponse)
def send_message(
    request: ChatRequest,
    current_user: User = Depends(get_current_customer),
    db = Depends(get_db),
):
    """Send chat message and get response."""
    try:
        chatbot = ChatbotService(db)
        response, products = chatbot.generate_response(
            current_user.id,
            request.conversation_id,
            request.message,
        )

        if not response:
            raise HTTPException(status_code=500, detail="Failed to generate response")

        return ChatResponse(
            assistant_response=response,
            conversation_id=request.conversation_id,
            suggested_products=[{"id": p, "name": f"Product {p}"} for p in products],
            timestamp=utc_now(),
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Send message error: %s", e)
        raise HTTPException(status_code=500, detail="Failed to send chat message")


@router.get("/conversations", response_model=ConversationsListResponse)
def list_conversations(
    current_user: User = Depends(get_current_customer),
    db = Depends(get_db),
):
    """Get all conversations for user."""
    try:
        chatbot = ChatbotService(db)
        conversations = chatbot.get_all_conversations(current_user.id)
        return ConversationsListResponse(
            conversations=conversations,
            total=len(conversations),
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error("List conversations error: %s", e)
        raise HTTPException(status_code=500, detail="Failed to list conversations")


@router.delete("/conversations/{conversation_id}", status_code=204)
def delete_conversation(
    conversation_id: str,
    current_user: User = Depends(get_current_customer),
    db = Depends(get_db),
):
    """Delete conversation."""
    try:
        chatbot = ChatbotService(db)
        success = chatbot.delete_conversation(current_user.id, conversation_id)
        if not success:
            raise HTTPException(status_code=404, detail="Conversation not found")
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Delete conversation error: %s", e)
        raise HTTPException(status_code=500, detail="Failed to delete conversation")
