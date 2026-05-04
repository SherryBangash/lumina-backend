"""WebSocket connection manager for real-time updates."""
import json
import logging
from typing import Set

logger = logging.getLogger(__name__)


class ConnectionManager:
    """Manage WebSocket connections and broadcasts."""

    def __init__(self):
        """Initialize connection manager."""
        self.active_connections: dict[str, list] = {}  # user_id -> [connections]
        self.subscriptions: dict[str, Set[str]] = {}  # channel -> {user_ids}

    async def connect(self, user_id: str, websocket):
        """Accept and register WebSocket connection."""
        await websocket.accept()
        if user_id not in self.active_connections:
            self.active_connections[user_id] = []
        self.active_connections[user_id].append(websocket)
        logger.info(
            "User %s connected - Total: %s",
            user_id,
            len(self.active_connections[user_id]),
        )

    def disconnect(self, user_id: str, websocket):
        """Remove disconnected WebSocket."""
        if user_id in self.active_connections:
            self.active_connections[user_id].remove(websocket)
            if not self.active_connections[user_id]:
                del self.active_connections[user_id]
        logger.info("User %s disconnected", user_id)

    async def broadcast_to_user(self, user_id: str, message: dict):
        """Send message to all connections of a user."""
        if user_id not in self.active_connections:
            return
        
        disconnected = []
        for connection in self.active_connections[user_id]:
            try:
                await connection.send_json(message)
            except Exception as e:
                logger.error("Send error to %s: %s", user_id, e)
                disconnected.append(connection)
        
        # Clean up disconnected
        for conn in disconnected:
            self.active_connections[user_id].remove(conn)


    async def broadcast_to_all(self, message: dict):
        """Broadcast message to all connected clients."""
        for user_id in list(self.active_connections.keys()):
            await self.broadcast_to_user(user_id, message)

    async def broadcast_to_channel(self, channel: str, message: dict):
        """Broadcast to all users subscribed to a channel."""
        if channel not in self.subscriptions:
            return
        
        for user_id in self.subscriptions[channel]:
            await self.broadcast_to_user(user_id, message)

    def subscribe(self, user_id: str, channel: str):
        """Subscribe user to channel (orders, notifications, etc)."""
        if channel not in self.subscriptions:
            self.subscriptions[channel] = set()
        self.subscriptions[channel].add(user_id)
        logger.info("User %s subscribed to %s", user_id, channel)

    def unsubscribe(self, user_id: str, channel: str):
        """Unsubscribe user from channel."""
        if channel in self.subscriptions:
            self.subscriptions[channel].discard(user_id)

    def get_connections_count(self) -> int:
        """Get total active connections."""
        return sum(len(conns) for conns in self.active_connections.values())


# Singleton manager
_manager: ConnectionManager = None


def get_connection_manager() -> ConnectionManager:
    """Get WebSocket connection manager singleton."""
    global _manager
    if _manager is None:
        _manager = ConnectionManager()
    return _manager
