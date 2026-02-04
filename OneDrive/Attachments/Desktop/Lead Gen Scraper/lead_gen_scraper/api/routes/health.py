"""
Health check endpoints
"""
from fastapi import APIRouter, Depends

from ...lib.db import db, get_db, DatabasePool
from ...lib.redis_client import redis_client, get_redis, RedisClient

router = APIRouter()


@router.get("/health")
async def health_check(
    database: DatabasePool = Depends(get_db),
    redis: RedisClient = Depends(get_redis),
):
    """Check health of all services"""
    db_healthy = await database.health_check()
    redis_healthy = await redis.health_check()

    status = "healthy" if (db_healthy and redis_healthy) else "degraded"

    return {
        "status": status,
        "services": {
            "database": "healthy" if db_healthy else "unhealthy",
            "redis": "healthy" if redis_healthy else "unhealthy",
        },
    }


@router.get("/health/db")
async def database_health(database: DatabasePool = Depends(get_db)):
    """Check database health"""
    healthy = await database.health_check()
    return {
        "service": "database",
        "status": "healthy" if healthy else "unhealthy",
    }


@router.get("/health/redis")
async def redis_health(redis: RedisClient = Depends(get_redis)):
    """Check Redis health"""
    healthy = await redis.health_check()
    return {
        "service": "redis",
        "status": "healthy" if healthy else "unhealthy",
    }
