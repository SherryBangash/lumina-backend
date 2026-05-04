import logging
import os
import sys

from sqlalchemy import text

CURRENT_DIR = os.path.dirname(__file__)
BACKEND_ROOT = os.path.abspath(os.path.join(CURRENT_DIR, ".."))
sys.path.append(BACKEND_ROOT)

from app.db.session import engine

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def run_migration() -> None:
    """Dynamic schema injection for PostgreSQL/SQLite."""
    logger.info("Connecting to database: %s", engine.url)

    with engine.connect() as conn:
        schema_changes = {
            "outbox_events": [
                ("status", "VARCHAR(20) DEFAULT 'pending'"),
                ("priority", "INTEGER DEFAULT 1"),
                ("retry_count", "INTEGER DEFAULT 0"),
                ("last_attempted_at", "TIMESTAMP"),
            ],
            "products": [("version_id", "INTEGER DEFAULT 1")],
            "order_items": [("version_id", "INTEGER DEFAULT 1")],
        }

        for table, columns in schema_changes.items():
            check_table = f"SELECT EXISTS (SELECT FROM information_schema.tables WHERE table_name = '{table}')"
            if "sqlite" in str(engine.url):
                check_table = f"SELECT name FROM sqlite_master WHERE type='table' AND name='{table}'"

            table_exists = conn.execute(text(check_table)).scalar()
            if not table_exists:
                logger.warning("Table %s not found, skipping...", table)
                continue

            for col_name, col_type in columns:
                check_col = (
                    f"SELECT EXISTS (SELECT FROM information_schema.columns WHERE table_name = '{table}' "
                    f"AND column_name = '{col_name}')"
                )
                if "sqlite" in str(engine.url):
                    check_col = f"SELECT COUNT(*) FROM pragma_table_info('{table}') WHERE name='{col_name}'"

                col_exists = conn.execute(text(check_col)).scalar()
                if not col_exists:
                    logger.info("Adding column %s to %s...", col_name, table)
                    try:
                        conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {col_name} {col_type}"))
                        conn.commit()
                    except Exception as exc:
                        logger.error("Error adding %s: %s", col_name, exc)
                else:
                    logger.info("Column %s already exists in %s", col_name, table)

        check_idemp = "SELECT EXISTS (SELECT FROM information_schema.tables WHERE table_name = 'idempotency_keys')"
        if "sqlite" in str(engine.url):
            check_idemp = "SELECT name FROM sqlite_master WHERE type='table' AND name='idempotency_keys'"

        if not conn.execute(text(check_idemp)).scalar():
            logger.info("Creating idempotency_keys table...")
            create_sql = """
                CREATE TABLE idempotency_keys (
                    id SERIAL PRIMARY KEY,
                    key VARCHAR(100) UNIQUE NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """
            if "sqlite" in str(engine.url):
                create_sql = create_sql.replace("SERIAL", "INTEGER").replace("TIMESTAMP", "DATETIME")

            conn.execute(text(create_sql))
            conn.commit()

    logger.info("Migration routine complete!")


if __name__ == "__main__":
    run_migration()
