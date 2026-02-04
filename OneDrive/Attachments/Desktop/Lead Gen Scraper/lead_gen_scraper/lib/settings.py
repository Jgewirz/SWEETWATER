"""
Settings module - Pydantic environment configuration for Leads Finder
"""
from typing import Optional
from pydantic_settings import BaseSettings
from pydantic import PostgresDsn, field_validator


class Settings(BaseSettings):
    """Application settings from environment variables"""

    # Database (Neon PostgreSQL)
    database_url: str

    # Redis
    redis_url: str = "redis://localhost:6379/0"

    # App
    app_name: str = "LeadsFinder"
    debug: bool = False
    environment: str = "development"

    # API
    api_host: str = "0.0.0.0"
    api_port: int = 8001

    # Rate Limiting (global)
    global_rate_limit_per_minute: int = 100
    global_rate_limit_per_hour: int = 3000

    # Apify (primary scraping platform)
    apify_api_token: Optional[str] = None

    # Optional: Direct API keys
    google_places_api_key: Optional[str] = None
    yelp_api_key: Optional[str] = None

    # n8n Integration
    n8n_url: str = "http://localhost:5678"
    n8n_webhook_secret: Optional[str] = None

    # Collection defaults
    default_batch_size: int = 100
    max_companies_per_run: int = 1000
    enrichment_enabled: bool = True

    @field_validator("database_url")
    @classmethod
    def validate_database_url(cls, v: str) -> str:
        if not v.startswith("postgresql://") and not v.startswith("postgres://"):
            raise ValueError("database_url must be a PostgreSQL connection string")
        return v

    model_config = {
        "env_file": ".env",
        "env_file_encoding": "utf-8",
        "extra": "ignore",
        "case_sensitive": False,
    }


# Global settings instance
settings = Settings()
