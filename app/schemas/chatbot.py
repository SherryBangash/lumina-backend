from typing import List, Optional
from pydantic import BaseModel
from datetime import datetime

class ChatRequest(BaseModel):
    message: str
    conversation_id: str

class SuggestedProduct(BaseModel):
    id: int
    name: str

class ChatResponse(BaseModel):
    assistant_response: str
    conversation_id: str
    suggested_products: List[SuggestedProduct] = []
    timestamp: datetime

class ConversationCreateResponse(BaseModel):
    conversation_id: str
    created_at: datetime

class ConversationResponse(BaseModel):
    conversation_id: str
    last_message: Optional[str] = None
    updated_at: datetime

class ConversationsListResponse(BaseModel):
    conversations: List[ConversationResponse]
    total: int
