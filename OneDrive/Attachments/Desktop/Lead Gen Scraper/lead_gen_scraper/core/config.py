"""
Configuration Management - Centralized settings for all components.
"""
import os
from dataclasses import dataclass, field
from typing import Optional, Dict, Any
from functools import lru_cache


@dataclass
class DatabaseConfig:
    """Database configuration."""
    url: str = ""
    pool_size: int = 10
    max_overflow: int = 20
    echo: bool = False


@dataclass
class RedisConfig:
    """Redis configuration."""
    url: str = "redis://localhost:6379/0"
    prefix: str = "leadgen:"


@dataclass
class ApifyConfig:
    """Apify API configuration."""
    token: str = ""
    default_timeout: int = 300
    max_memory_mb: int = 4096


@dataclass
class ScrapingConfig:
    """Scraping behavior configuration."""
    # Rate limits
    requests_per_second: float = 1.0
    requests_per_minute: int = 30
    requests_per_hour: int = 500

    # Timeouts
    request_timeout: float = 30.0
    connect_timeout: float = 10.0

    # Retries
    max_retries: int = 3
    retry_delay: float = 1.0

    # Proxy
    use_proxy: bool = False
    proxy_url: Optional[str] = None

    # User agent rotation
    rotate_user_agent: bool = True


@dataclass
class EmailConfig:
    """Email verification configuration."""
    smtp_enabled: bool = True
    smtp_timeout: float = 15.0
    catchall_check: bool = True

    # API fallbacks
    hunter_api_key: Optional[str] = None
    neverbounce_api_key: Optional[str] = None
    clearbit_api_key: Optional[str] = None


@dataclass
class IntentConfig:
    """Intent detection configuration."""
    enable_hiring: bool = True
    enable_news: bool = True
    enable_tech: bool = True

    # Thresholds
    min_intent_score: int = 25
    hot_threshold: int = 80
    warm_threshold: int = 50

    # News lookback
    news_days_back: int = 90


@dataclass
class Config:
    """Main configuration container."""
    # Environment
    environment: str = "development"
    debug: bool = False
    log_level: str = "INFO"

    # Sub-configs
    database: DatabaseConfig = field(default_factory=DatabaseConfig)
    redis: RedisConfig = field(default_factory=RedisConfig)
    apify: ApifyConfig = field(default_factory=ApifyConfig)
    scraping: ScrapingConfig = field(default_factory=ScrapingConfig)
    email: EmailConfig = field(default_factory=EmailConfig)
    intent: IntentConfig = field(default_factory=IntentConfig)

    # Paths
    output_dir: str = "output"
    cache_dir: str = ".cache"

    @classmethod
    def from_env(cls) -> 'Config':
        """Load configuration from environment variables."""
        config = cls(
            environment=os.getenv('ENVIRONMENT', 'development'),
            debug=os.getenv('DEBUG', 'false').lower() == 'true',
            log_level=os.getenv('LOG_LEVEL', 'INFO'),
            output_dir=os.getenv('OUTPUT_DIR', 'output'),
        )

        # Database
        config.database = DatabaseConfig(
            url=os.getenv('DATABASE_URL', ''),
            pool_size=int(os.getenv('DB_POOL_SIZE', '10')),
        )

        # Redis
        config.redis = RedisConfig(
            url=os.getenv('REDIS_URL', 'redis://localhost:6379/0'),
        )

        # Apify
        config.apify = ApifyConfig(
            token=os.getenv('APIFY_API_TOKEN', ''),
            default_timeout=int(os.getenv('APIFY_TIMEOUT', '300')),
        )

        # Scraping
        config.scraping = ScrapingConfig(
            requests_per_second=float(os.getenv('RATE_LIMIT_RPS', '1.0')),
            use_proxy=os.getenv('USE_PROXY', 'false').lower() == 'true',
            proxy_url=os.getenv('PROXY_URL'),
        )

        # Email
        config.email = EmailConfig(
            smtp_enabled=os.getenv('SMTP_ENABLED', 'true').lower() == 'true',
            hunter_api_key=os.getenv('HUNTER_API_KEY'),
            neverbounce_api_key=os.getenv('NEVERBOUNCE_API_KEY'),
            clearbit_api_key=os.getenv('CLEARBIT_API_KEY'),
        )

        # Intent
        config.intent = IntentConfig(
            enable_hiring=os.getenv('INTENT_HIRING', 'true').lower() == 'true',
            enable_news=os.getenv('INTENT_NEWS', 'true').lower() == 'true',
            enable_tech=os.getenv('INTENT_TECH', 'true').lower() == 'true',
        )

        return config

    def validate(self) -> bool:
        """Validate configuration."""
        errors = []

        if not self.database.url:
            errors.append("DATABASE_URL is required")

        if not self.apify.token:
            errors.append("APIFY_API_TOKEN is required for scraping")

        if errors:
            raise ValueError(f"Configuration errors: {', '.join(errors)}")

        return True


@lru_cache()
def get_config() -> Config:
    """Get cached configuration instance."""
    from dotenv import load_dotenv
    load_dotenv()

    config = Config.from_env()
    return config
