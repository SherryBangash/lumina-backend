"""Redis caching and session management service."""
import json
import logging
from collections import deque
from time import monotonic
from typing import Any, Optional

try:
    import redis
except ImportError:
    redis = None

logger = logging.getLogger(__name__)


class RedisCache:
    """Redis caching layer for performance optimization."""

    def __init__(self, url: str = "redis://localhost:6379/0"):
        """Initialize Redis client."""
        self._local_rate_limits: dict[str, deque[float]] = {}
        if redis is None:
            logger.warning("redis not installed - caching disabled")
            self.client = None
            return
        
        try:
            self.client = redis.from_url(url, decode_responses=True)
            self.client.ping()
            logger.info("Redis connected successfully")
        except Exception as e:
            logger.error("Redis connection failed: %s", e)
            self.client = None

    def set(self, key: str, value: Any, ttl: int = 3600) -> bool:
        """Set cache value with TTL in seconds."""
        if not self.client:
            return False
        try:
            if isinstance(value, (dict, list)):
                value = json.dumps(value)
            self.client.setex(key, ttl, value)
            return True
        except Exception as e:
            logger.error("Cache set error: %s", e)
            return False

    def get(self, key: str, parse_json: bool = False) -> Optional[Any]:
        """Get cache value."""
        if not self.client:
            return None
        try:
            value = self.client.get(key)
            if value and parse_json:
                return json.loads(value)
            return value
        except Exception as e:
            logger.error("Cache get error: %s", e)
            return None

    def delete(self, key: str) -> bool:
        """Delete cache key."""
        if not self.client:
            return False
        try:
            self.client.delete(key)
            return True
        except Exception as e:
            logger.error("Cache delete error: %s", e)
            return False

    def invalidate_pattern(self, pattern: str) -> int:
        """Invalidate all keys matching pattern."""
        if not self.client:
            return 0
        try:
            keys = self.client.keys(pattern)
            if keys:
                return self.client.delete(*keys)
            return 0
        except Exception as e:
            logger.error("Cache invalidate error: %s", e)
            return 0

    def increment(self, key: str, delta: int = 1) -> int:
        """Increment counter."""
        if not self.client:
            return 0
        try:
            return self.client.incrby(key, delta)
        except Exception as e:
            logger.error("Cache increment error: %s", e)
            return 0

    def set_rate_limit(self, key: str, limit: int, window: int) -> bool:
        """Set rate limiting with sliding window."""
        if not self.client:
            now = monotonic()
            bucket = self._local_rate_limits.setdefault(key, deque())
            while bucket and now - bucket[0] > window:
                bucket.popleft()
            bucket.append(now)
            return len(bucket) <= limit
        try:
            current = self.increment(key)
            if current == 1:
                self.client.expire(key, window)
            return current <= limit
        except Exception as e:
            logger.error("Rate limit error: %s", e)
            return True


# Singleton instance
_redis_cache: Optional[RedisCache] = None


def get_redis_cache() -> RedisCache:
    """Get or create Redis cache singleton."""
    global _redis_cache
    if _redis_cache is None:
        _redis_cache = RedisCache()
    return _redis_cache
