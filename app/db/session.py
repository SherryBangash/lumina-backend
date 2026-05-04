"""Database session and connection pooling."""
from typing import Generator

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker, Query

from app.core.config import settings


def normalize_database_url(database_url: str) -> str:
    """Normalize bare PostgreSQL URLs to the installed SQLAlchemy driver."""
    if database_url.startswith("postgresql://"):
        return database_url.replace("postgresql://", "postgresql+psycopg://", 1)
    return database_url


def create_app_engine(database_url: str | None = None) -> Engine:
    """Build the application engine for the configured database URL."""
    resolved_url = normalize_database_url(database_url or settings.database_url)
    engine_kwargs = {
        "pool_pre_ping": True,
        "echo": settings.sqlalchemy_echo,
    }

    if resolved_url.startswith("sqlite"):
        engine_kwargs["connect_args"] = {"check_same_thread": False}
    else:
        engine_kwargs["pool_size"] = settings.database_pool_min_size
        engine_kwargs["max_overflow"] = (
            settings.database_pool_max_size - settings.database_pool_min_size
        )

    return create_engine(resolved_url, **engine_kwargs)


engine = create_app_engine()

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

@event.listens_for(Query, "before_compile", retval=True)
def before_compile(query):
    """Intercept all queries to enforce tenant isolation."""
    from app.core.context import get_tenant_id
    tenant_id = get_tenant_id()
    
    if tenant_id is None:
        return query

    # Identify models in the query that have a 'seller_id' attribute
    for column in query.column_descriptions:
        entity = column['entity']
        if entity and hasattr(entity, 'seller_id'):
            # Some call sites add limit/offset before this hook runs; disable
            # SQLAlchemy's assertion to allow late tenant scoping safely.
            if query._limit_clause is not None or query._offset_clause is not None:
                query = query.enable_assertions(False)
            # Apply the tenant filter automatically
            query = query.filter(entity.seller_id == tenant_id)
            
    return query


def get_db() -> Generator[Session, None, None]:
    """Dependency to get database session."""
    from app.core.context import set_tenant_id
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
        # Ensure context is cleared at end of request for safety
        set_tenant_id(None)
