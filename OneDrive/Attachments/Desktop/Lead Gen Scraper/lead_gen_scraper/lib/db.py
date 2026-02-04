"""
Database module - Async PostgreSQL connection pool for Leads Finder
Following the SkinStack pattern for high-performance database operations
"""
import asyncio
from typing import Optional, Any
from contextlib import asynccontextmanager
import asyncpg

from .settings import settings


class DatabasePool:
    """Async PostgreSQL connection pool manager"""

    def __init__(self, database_url: Optional[str] = None):
        self.database_url = database_url or settings.database_url
        self.pool: Optional[asyncpg.Pool] = None
        self._lock = asyncio.Lock()

    async def connect(self, min_size: int = 5, max_size: int = 20) -> None:
        """Create connection pool"""
        async with self._lock:
            if self.pool is not None:
                return

            self.pool = await asyncpg.create_pool(
                self.database_url,
                min_size=min_size,
                max_size=max_size,
                command_timeout=60,
                statement_cache_size=100,
            )
            print(f"[DB] Connection pool created (min={min_size}, max={max_size})")

    async def close(self) -> None:
        """Close connection pool"""
        async with self._lock:
            if self.pool:
                await self.pool.close()
                self.pool = None
                print("[DB] Connection pool closed")

    @asynccontextmanager
    async def acquire(self):
        """Acquire a connection from the pool"""
        if self.pool is None:
            await self.connect()

        async with self.pool.acquire() as connection:
            yield connection

    async def execute(self, query: str, *args) -> str:
        """Execute a query"""
        async with self.acquire() as conn:
            return await conn.execute(query, *args)

    async def fetch(self, query: str, *args) -> list:
        """Fetch multiple rows"""
        async with self.acquire() as conn:
            return await conn.fetch(query, *args)

    async def fetchrow(self, query: str, *args) -> Optional[asyncpg.Record]:
        """Fetch a single row"""
        async with self.acquire() as conn:
            return await conn.fetchrow(query, *args)

    async def fetchval(self, query: str, *args) -> Any:
        """Fetch a single value"""
        async with self.acquire() as conn:
            return await conn.fetchval(query, *args)

    async def executemany(self, query: str, args: list) -> None:
        """Execute a query multiple times with different arguments"""
        async with self.acquire() as conn:
            await conn.executemany(query, args)

    async def run_migrations(self, migrations_dir: str = "sql/migrations") -> None:
        """Run pending migrations"""
        import os
        from pathlib import Path

        migrations_path = Path(migrations_dir)
        if not migrations_path.exists():
            print(f"[DB] Migrations directory not found: {migrations_dir}")
            return

        async with self.acquire() as conn:
            # Get applied migrations
            try:
                applied = await conn.fetch(
                    "SELECT version FROM schema_migrations ORDER BY version"
                )
                applied_versions = {row["version"] for row in applied}
            except asyncpg.UndefinedTableError:
                applied_versions = set()

            # Find and run pending migrations
            migration_files = sorted(migrations_path.glob("*.sql"))
            for migration_file in migration_files:
                # Extract version from filename (e.g., 001_leads_base.sql -> 1)
                version = int(migration_file.stem.split("_")[0])

                if version in applied_versions:
                    continue

                print(f"[DB] Running migration: {migration_file.name}")
                sql = migration_file.read_text()
                await conn.execute(sql)
                print(f"[DB] Migration {version} completed")

    async def health_check(self) -> bool:
        """Check database connectivity"""
        try:
            result = await self.fetchval("SELECT 1")
            return result == 1
        except Exception as e:
            print(f"[DB] Health check failed: {e}")
            return False


# Global database instance
db = DatabasePool()


async def get_db() -> DatabasePool:
    """FastAPI dependency for database access"""
    if db.pool is None:
        await db.connect()
    return db
