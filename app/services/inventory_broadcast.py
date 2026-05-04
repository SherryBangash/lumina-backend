import logging
from typing import List, Dict, Any
from app.services.websocket_manager import get_connection_manager

logger = logging.getLogger(__name__)

async def broadcast_stock_update(product_id: int, available_stock: int):
    """Broadcast current available stock to all connected clients."""
    manager = get_connection_manager()
    message = {
        "type": "inventory.update",
        "data": {
            "product_id": product_id,
            "available_stock": available_stock,
            "timestamp": "now" # In real app use ISO format
        }
    }
    await manager.broadcast_to_all(message)

async def broadcast_bulk_stock_updates(updates: List[Dict[str, Any]]):
    """Broadcast multiple stock updates in one message."""
    manager = get_connection_manager()
    message = {
        "type": "inventory.bulk_update",
        "data": updates
    }
    await manager.broadcast_to_all(message)
