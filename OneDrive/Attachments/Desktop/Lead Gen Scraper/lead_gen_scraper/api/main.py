"""
FastAPI Application - Lead Gen Scraper API
Main entry point for the API server
"""
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from ..lib.db import db
from ..lib.redis_client import redis_client
from ..lib.settings import settings

from .routes import leads, collections, niches, health, enrichment


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan - startup and shutdown"""
    # Startup
    print(f"[API] Starting {settings.app_name}...")
    await db.connect()
    await redis_client.connect()

    # Run migrations
    await db.run_migrations("sql/migrations")

    print(f"[API] {settings.app_name} ready!")

    yield

    # Shutdown
    print(f"[API] Shutting down {settings.app_name}...")
    await db.close()
    await redis_client.close()


# Create FastAPI app
app = FastAPI(
    title=settings.app_name,
    description="High-performance leads finder with niche customization",
    version="0.1.0",
    lifespan=lifespan,
)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Configure for production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include routers
app.include_router(health.router, tags=["Health"])
app.include_router(leads.router, prefix="/api/leads", tags=["Leads"])
app.include_router(collections.router, prefix="/api/collections", tags=["Collections"])
app.include_router(niches.router, prefix="/api/niches", tags=["Niches"])
app.include_router(enrichment.router, tags=["Enrichment"])


@app.get("/")
async def root():
    """Root endpoint"""
    return {
        "name": settings.app_name,
        "version": "0.1.0",
        "status": "running",
    }


def run():
    """Run the server"""
    import uvicorn

    uvicorn.run(
        "lead_gen_scraper.api.main:app",
        host=settings.api_host,
        port=settings.api_port,
        reload=settings.debug,
    )


if __name__ == "__main__":
    run()
