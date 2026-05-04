"""Main FastAPI application entry point with security middleware."""
import warnings

# Uvicorn reload imports this module in a child process; suppress runs before any router pulls Authlib.
try:
    import authlib.deprecate  # noqa: F401

    from authlib.deprecate import AuthlibDeprecationWarning

    warnings.filterwarnings("ignore", category=AuthlibDeprecationWarning)
except ImportError:
    pass

import asyncio
import importlib
import logging
import app.core.logging  # Initializes structured JSON logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from slowapi import Limiter
from slowapi.util import get_remote_address

from app.core.config import settings
from app.db.session import engine
from app.middleware.csrf import setup_csrf_protection
from app.middleware.correlation import CorrelationIDMiddleware
from app.middleware.metrics import PrometheusMiddleware
from app.core.exceptions import setup_exception_handlers
from app.routes.registry import ROUTER_MODULES
from app.infrastructure.kafka import producer_manager
from prometheus_client import make_asgi_app

logger = logging.getLogger(__name__)
APP_VERSION = "0.2.0"

# Initialize rate limiter
limiter = Limiter(key_func=get_remote_address)

def _redact_db_url(raw_url: str) -> str:
    """Redact DB credentials for startup logging."""
    if "@" not in raw_url or "://" not in raw_url:
        return raw_url
    scheme, rest = raw_url.split("://", 1)
    if "@" not in rest:
        return raw_url
    _, host = rest.split("@", 1)
    return f"{scheme}://***:***@{host}"


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application startup and shutdown events."""
    logger.info("Starting %s...", settings.app_name)
    db_url = settings.database_url
    logger.info("Database URL (redacted): %s", _redact_db_url(db_url))
    
    if "localhost" in db_url or "127.0.0.1" in db_url:
        logger.warning("!!! WARNING: You are connecting to a LOCAL database. If this is Railway, check your DATABASE_URL environment variable !!!")

    # Retry logic for DB connection (helpful in cloud environments)
    max_retries = 3
    retry_delay = 5
    connected = False
    
    for i in range(max_retries):
        try:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            logger.info("Database connected successfully")
            connected = True
            break
        except Exception as exc:
            logger.warning(f"Database connection attempt {i+1}/{max_retries} failed. Retrying in {retry_delay}s...")
            if i < max_retries - 1:
                import time
                time.sleep(retry_delay)
            else:
                logger.error("Final database connection attempt failed.")
                raise RuntimeError("CRITICAL: Could not connect to database. Ensure DATABASE_URL is correct in Railway.") from exc

    # Start Kafka Producer
    await producer_manager.start()

    # Background Tasks: Event Outbox Processor
    async def run_outbox_processor():
        """Reliable background task for processing the event outbox."""
        if not settings.enable_outbox_worker:
            logger.info("Internal Outbox Worker is disabled via config.")
            return

        logger.info(f"Starting Internal Outbox Worker (Interval: {settings.outbox_polling_interval_seconds}s)")
        while True:
            try:
                from app.db.session import SessionLocal
                from app.services.events import OutboxProcessor
                with SessionLocal() as db:
                    processor = OutboxProcessor(db)
                    processed_count = await processor.process_pending_events()
                    if processed_count > 0:
                        logger.info(f"Outbox processor: handled {processed_count} events")
            except Exception as e:
                logger.error(f"Outbox processor error: {e}")
            
            await asyncio.sleep(settings.outbox_polling_interval_seconds)

            
    outbox_task = asyncio.create_task(run_outbox_processor())
    
    # Start Search Consumer
    from app.services.search_consumer import run_search_consumer
    search_consumer_task = asyncio.create_task(run_search_consumer())

    yield
    
    # Cancel background tasks on shutdown
    outbox_task.cancel()
    search_consumer_task.cancel()
    try:
        await asyncio.gather(outbox_task, search_consumer_task, return_exceptions=True)
    except asyncio.CancelledError:
        logger.info("Background threads stopped")

    logger.info("Shutting down %s...", settings.app_name)
    await producer_manager.stop()
    engine.dispose()
    logger.info("Application shutdown complete")


app = FastAPI(
    title=settings.app_name,
    description=f"{settings.app_name} API",
    version=APP_VERSION,
    debug=settings.debug,
    lifespan=lifespan,
)

# Register rate limiter with app
app.state.limiter = limiter

# Add CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Add CSRF protection middleware
setup_csrf_protection(app)

# Add Correlation ID middleware (E2E tracing)
app.add_middleware(CorrelationIDMiddleware)

# Add Prometheus metrics middleware
app.add_middleware(PrometheusMiddleware)

# Expose Prometheus metrics endpoint
metrics_app = make_asgi_app()
app.mount("/metrics", metrics_app)

# Register global exception handlers
setup_exception_handlers(app)

# Register routers
registered_routers: list[str] = []
skipped_routers: dict[str, str] = {}

for module_name in ROUTER_MODULES:
    try:
        module = importlib.import_module(module_name)
        if hasattr(module, "router"):
            app.include_router(module.router)
            registered_routers.append(module_name)
        else:
            logger.error("Module %s has no 'router' attribute", module_name)
            skipped_routers[module_name] = "No 'router' attribute"
    except ImportError as exc:
        logger.error("Failed to import router %s: %s", module_name, exc)
        skipped_routers[module_name] = str(exc)
        # In development, we might want to know exactly what's failing
        if settings.debug:
            raise
    except Exception as exc:
        logger.exception("Unexpected error during router %s registration: %s", module_name, exc)
        skipped_routers[module_name] = str(exc)
        if settings.debug:
            raise

logger.info("Routers registered: %s", len(registered_routers))
if skipped_routers:
    logger.warning("Routers skipped: %s", skipped_routers)

logger.info(
    "Security features enabled: CSRF protection and rate limiting; webhook verification is available on confirm handlers"
)


@app.get("/health", tags=["Health"])
async def health_check():
    """Health check endpoint."""
    return {
        "status": "ok",
        "app_name": settings.app_name,
        "version": APP_VERSION,
        "debug": settings.debug,
        "registered_routers": registered_routers,
        "skipped_routers": skipped_routers,
        "security": {
            "csrf_protection": "enabled",
            "rate_limiting": "enabled",
            "webhook_signature_verification": "available_on_confirm_handlers"
        }
    }


@app.get("/", tags=["Info"])
async def root():
    """API information."""
    return {
        "name": settings.app_name,
        "version": APP_VERSION,
        "docs": "/docs",
        "redoc": "/redoc",
        "registered_routers": registered_routers,
    }
