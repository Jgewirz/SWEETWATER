"""
Redis client module - Caching and rate limiting for Leads Finder
"""
import asyncio
from typing import Optional, Tuple, Any
import redis.asyncio as redis

from .settings import settings


class RedisClient:
    """Async Redis client for caching and rate limiting"""

    def __init__(self, redis_url: Optional[str] = None):
        self.redis_url = redis_url or settings.redis_url
        self.client: Optional[redis.Redis] = None
        self._lock = asyncio.Lock()

    async def connect(self) -> None:
        """Create Redis connection"""
        async with self._lock:
            if self.client is not None:
                return

            self.client = redis.from_url(
                self.redis_url,
                encoding="utf-8",
                decode_responses=True,
            )
            print(f"[Redis] Connected to {self.redis_url}")

    async def close(self) -> None:
        """Close Redis connection"""
        async with self._lock:
            if self.client:
                await self.client.close()
                self.client = None
                print("[Redis] Connection closed")

    async def _ensure_connected(self) -> redis.Redis:
        """Ensure Redis is connected"""
        if self.client is None:
            await self.connect()
        return self.client

    async def get(self, key: str) -> Optional[str]:
        """Get a value"""
        client = await self._ensure_connected()
        return await client.get(key)

    async def set(
        self,
        key: str,
        value: str,
        ttl: Optional[int] = None,
    ) -> bool:
        """Set a value with optional TTL"""
        client = await self._ensure_connected()
        return await client.set(key, value, ex=ttl)

    async def delete(self, key: str) -> int:
        """Delete a key"""
        client = await self._ensure_connected()
        return await client.delete(key)

    async def exists(self, key: str) -> bool:
        """Check if key exists"""
        client = await self._ensure_connected()
        return await client.exists(key) > 0

    async def incr(self, key: str) -> int:
        """Increment a counter"""
        client = await self._ensure_connected()
        return await client.incr(key)

    async def expire(self, key: str, ttl: int) -> bool:
        """Set TTL on a key"""
        client = await self._ensure_connected()
        return await client.expire(key, ttl)

    async def check_rate_limit(
        self,
        key: str,
        limit: int,
        window_seconds: int,
    ) -> Tuple[bool, int]:
        """
        Check if within rate limit.
        Returns (allowed, current_count)
        """
        client = await self._ensure_connected()

        # Use atomic increment
        count = await client.incr(key)

        # Set expiry on first increment
        if count == 1:
            await client.expire(key, window_seconds)

        allowed = count <= limit
        return allowed, count

    async def get_rate_limit_remaining(
        self,
        key: str,
        limit: int,
    ) -> int:
        """Get remaining requests in rate limit window"""
        client = await self._ensure_connected()
        count = await client.get(key)
        if count is None:
            return limit
        return max(0, limit - int(count))

    async def cache_get(self, key: str) -> Optional[Any]:
        """Get cached value (JSON decoded)"""
        import json

        value = await self.get(key)
        if value:
            try:
                return json.loads(value)
            except json.JSONDecodeError:
                return value
        return None

    async def cache_set(
        self,
        key: str,
        value: Any,
        ttl: int = 3600,
    ) -> bool:
        """Set cached value (JSON encoded)"""
        import json

        if isinstance(value, (dict, list)):
            value = json.dumps(value)
        return await self.set(key, str(value), ttl=ttl)

    async def add_to_set(self, key: str, *values: str) -> int:
        """Add values to a set"""
        client = await self._ensure_connected()
        return await client.sadd(key, *values)

    async def is_member(self, key: str, value: str) -> bool:
        """Check if value is in set"""
        client = await self._ensure_connected()
        return await client.sismember(key, value)

    async def get_set_members(self, key: str) -> set:
        """Get all members of a set"""
        client = await self._ensure_connected()
        return await client.smembers(key)

    async def health_check(self) -> bool:
        """Check Redis connectivity"""
        try:
            client = await self._ensure_connected()
            return await client.ping()
        except Exception as e:
            print(f"[Redis] Health check failed: {e}")
            return False


# Global Redis instance
redis_client = RedisClient()


async def get_redis() -> RedisClient:
    """FastAPI dependency for Redis access"""
    if redis_client.client is None:
        await redis_client.connect()
    return redis_client
