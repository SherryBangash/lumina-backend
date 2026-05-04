"""Application configuration loaded from environment variables."""
import logging
import os
from typing import Optional

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings from .env file."""

    # App
    app_name: str = "AI-Powered E-Commerce Platform"
    debug: bool = False
    # SQL statement logging to stdout (very noisy). Set SQLALCHEMY_ECHO=true only when debugging queries.
    sqlalchemy_echo: bool = False
    enable_outbox_worker: bool = True # Set to False if running standalone worker process
    outbox_polling_interval_seconds: int = 5 # Frequency of event scans

    # Kafka
    enable_kafka: bool = True
    kafka_bootstrap_servers: str = "localhost:9092"
    kafka_topic_prefix: str = "lumina_"

    # ElasticSearch (Hybrid Search)
    elasticsearch_url: str = "http://localhost:9200"
    elasticsearch_index: str = "lumina_products"

    # Search Cache
    search_cache_ttl_seconds: int = 300  # 5 minutes
    redis_url: str = "redis://localhost:6379/0"


    # Database
    # Read from the DATABASE_URL environment variable, which Railway injects automatically
    # when a Postgres service is linked.  The localhost string is a local-dev fallback only
    # and must never be used in a deployed environment.
    database_url: str = os.environ.get(
        "DATABASE_URL",
        "postgresql://postgres:postgres123@localhost:5432/lumina_db",
    )
    database_pool_min_size: int = 5
    database_pool_max_size: int = 20

    # JWT & Security
    jwt_secret_key: str = ""
    jwt_algorithm: str = "HS256"
    jwt_expiration_seconds: int = 900  # 15 minutes
    refresh_token_expiration_days: int = 14
    refresh_cookie_name: str = "refresh_token"
    password_reset_expiration_minutes: int = 30

    # Embeddings
    embeddings_model_name: str = "all-MiniLM-L6-v2"  # Local model, no API calls
    embeddings_cache_dir: Optional[str] = None

    # Weaviate Vector DB
    # Read from WEAVIATE_URL.  Defaults to Railway's internal DNS name so the service
    # works out-of-the-box when Weaviate is deployed in the same Railway project.
    weaviate_url: str = os.environ.get(
        "WEAVIATE_URL",
        "http://weaviate.railway.internal:8080",
    )
    weaviate_index_name: str = "Product"

    # Phase 4: Logistics Simulation
    simulation_mode: bool = True
    # Ollama (Local LLM)
    ollama_url: str = "http://localhost:11434"
    ollama_model_name: str = "llama2"  # Download: ollama pull llama2

    # File Storage
    file_storage_path: str = "./backend/static/images"

    # JazzCash & Easypaisa Payment Webhooks
    jazzcash_webhook_secret: str = ""
    easypaisa_webhook_secret: str = ""
    payment_verification_timeout_seconds: int = 300  # 5 minutes
    stripe_secret_key: str = ""
    stripe_webhook_secret: str = ""

    # CORS & URLs
    backend_url: str = "http://localhost:8000"
    frontend_url: str = "http://localhost:3000"
    
    # SMTP Settings
    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from_name: str = "Lumina Marketplace"
    email_enabled: bool = False
    cors_allowed_origins: str = (
        "http://localhost:3000,"
        "http://127.0.0.1:3000,"
        "http://localhost:3001,"
        "http://127.0.0.1:3001"
    )

    # Logging
    log_level: str = "INFO"

    @field_validator("debug", mode="before")
    @classmethod
    def parse_debug_flag(cls, value: object) -> bool:
        """Accept common deployment mode strings for DEBUG values."""
        if isinstance(value, bool):
            return value
        if value is None:
            return False

        normalized = str(value).strip().lower()
        if normalized in {"1", "true", "yes", "on", "debug", "development", "dev"}:
            return True
        if normalized in {"0", "false", "no", "off", "release", "production", "prod"}:
            return False

        raise ValueError("debug must be a boolean or a recognized environment mode")

    @property
    def cors_origins(self) -> list[str]:
        """Return the configured frontend origins as a de-duplicated list."""
        origins: list[str] = []

        for raw_value in (self.frontend_url, self.cors_allowed_origins):
            for origin in str(raw_value).split(","):
                normalized = origin.strip().rstrip("/")
                if normalized and normalized not in origins:
                    origins.append(normalized)

        return origins

    model_config = SettingsConfigDict(
        env_file=".env",
        case_sensitive=False,
        extra="ignore",
    )


# Global settings instance
settings = Settings()

# Configure logging
logging.basicConfig(
    level=getattr(logging, settings.log_level),
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
# Keep SQLAlchemy engine/pool noise at WARNING unless echo is explicitly enabled.
if not settings.sqlalchemy_echo:
    logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)
    logging.getLogger("sqlalchemy.pool").setLevel(logging.WARNING)
logger = logging.getLogger(__name__)

