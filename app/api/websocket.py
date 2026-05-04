"""WebSocket endpoint for real-time updates."""
import logging
import json

from fastapi import APIRouter, WebSocket, WebSocketDisconnect, Query, Depends, HTTPException

from app.core.security import decode_token
from app.core.dependencies import get_current_admin
from app.models import User
from app.db.session import get_db
from app.services.websocket_manager import get_connection_manager
from app.utils.datetime import utc_now_iso

logger = logging.getLogger(__name__)
router = APIRouter(tags=["websocket"])

manager = get_connection_manager()


async def _handle_socket_connection(websocket: WebSocket, token: str) -> None:
    """Shared websocket connection flow."""
    payload = decode_token(token)
    
    if not payload:
        await websocket.close(code=4001, reason="Invalid token")
        return

    user_id = payload.get("sub")

    if not user_id:
        await websocket.close(code=4001, reason="Unauthorized")
        return


    try:
        await manager.connect(str(user_id), websocket)
        manager.subscribe(str(user_id), "notifications")
        manager.subscribe(str(user_id), "orders")
        manager.subscribe(str(user_id), "inventory")

        while True:
            data = await websocket.receive_text()
            message = json.loads(data)
            if message.get("type") == "ping":
                await websocket.send_json({"type": "pong", "timestamp": utc_now_iso()})
    except WebSocketDisconnect:
        logger.info("WebSocket disconnected gracefully: %s", user_id)
    except Exception as e:
        logger.error("WebSocket runtime error for %s: %s", user_id, e)
    finally:
        manager.disconnect(str(user_id), websocket)


@router.websocket("/ws/notifications/{token}")
async def websocket_endpoint_legacy(websocket: WebSocket, token: str, db=Depends(get_db)):
    """WebSocket endpoint for real-time notifications."""
    try:
        await _handle_socket_connection(websocket, token)
    except Exception as exc:
        logger.error("WebSocket error: %s", exc)
        try:
            await websocket.close(code=4000, reason="Server error")
        except RuntimeError:
            logger.debug("WebSocket close skipped because the connection was already closed")


@router.websocket("/ws/notifications")
async def websocket_endpoint(websocket: WebSocket, token: str = Query(...), db=Depends(get_db)):
    """Preferred WebSocket endpoint using query token instead of URL path token."""
    try:
        await _handle_socket_connection(websocket, token)
    except Exception as exc:
        logger.error("WebSocket error: %s", exc)
        try:
            await websocket.close(code=4000, reason="Server error")
        except RuntimeError:
            logger.debug("WebSocket close skipped because the connection was already closed")


@router.post("/notify/{user_id}")
async def send_notification(
    user_id: int,
    message: dict,
    _admin: User = Depends(get_current_admin),
):
    """Send notification to user via WebSocket."""
    try:
        await manager.broadcast_to_user(str(user_id), {
            "type": "notification",
            "data": message,
            "timestamp": utc_now_iso(),
        })
        return {"success": True}
    except Exception as e:
        logger.error("Send notification error: %s", e)
        raise HTTPException(status_code=500, detail="Failed to send notification")
