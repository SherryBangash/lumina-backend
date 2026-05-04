import os
from sqlalchemy import create_engine, inspect
from dotenv import load_dotenv

load_dotenv()
db_url = os.getenv("DATABASE_URL", "postgresql://postgres:postgres123@localhost:5432/lumina_db")
engine = create_engine(db_url)
inspector = inspect(engine)

for table_name in ["outbox_events", "order_items"]:
    print(f"--- Table: {table_name} ---")
    columns = inspector.get_columns(table_name)
    for column in columns:
        print(f"Column: {column['name']}, Type: {column['type']}, Nullable: {column['nullable']}")
