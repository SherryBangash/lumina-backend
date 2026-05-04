import os
import sys

import psycopg
from dotenv import load_dotenv

CURRENT_DIR = os.path.dirname(__file__)
BACKEND_ROOT = os.path.abspath(os.path.join(CURRENT_DIR, ".."))
sys.path.append(BACKEND_ROOT)

load_dotenv(os.path.join(BACKEND_ROOT, ".env"))

DATABASE_URL = os.getenv("DATABASE_URL")


def migrate() -> None:
    if not DATABASE_URL:
        print("DATABASE_URL not found in environment.")
        return

    url = DATABASE_URL
    if url.startswith("postgresql+psycopg://"):
        url = url.replace("postgresql+psycopg://", "postgresql://")

    print(f"Connecting to {url.split('@')[-1]}...")

    try:
        with psycopg.connect(url) as conn:
            with conn.cursor() as cur:
                print("Checking outbox_events columns...")
                cur.execute(
                    """
                    SELECT column_name
                    FROM information_schema.columns
                    WHERE table_name = 'outbox_events'
                    """
                )
                columns = [row[0] for row in cur.fetchall()]

                if not columns:
                    print("Table 'outbox_events' not found in Postgres. Verify schema.")
                else:
                    if "status" not in columns:
                        cur.execute("ALTER TABLE outbox_events ADD COLUMN status VARCHAR(20) DEFAULT 'pending'")
                    if "retry_count" not in columns:
                        cur.execute("ALTER TABLE outbox_events ADD COLUMN retry_count INTEGER DEFAULT 0")
                    if "last_attempted_at" not in columns:
                        cur.execute("ALTER TABLE outbox_events ADD COLUMN last_attempted_at TIMESTAMP")
                    if "error_message" not in columns:
                        cur.execute("ALTER TABLE outbox_events ADD COLUMN error_message TEXT")

                print("Checking idempotency_keys table...")
                cur.execute("SELECT 1 FROM information_schema.tables WHERE table_name = 'idempotency_keys'")
                if not cur.fetchone():
                    cur.execute(
                        """
                        CREATE TABLE idempotency_keys (
                            id SERIAL PRIMARY KEY,
                            key VARCHAR(100) UNIQUE NOT NULL,
                            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                        )
                        """
                    )

                conn.commit()
                print("Postgres migration completed successfully!")

    except Exception as exc:
        print(f"Migration failed: {exc}")


if __name__ == "__main__":
    migrate()
