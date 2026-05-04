from sqlalchemy import text
from app.db.session import engine
from app.db.base import Base
import app.models

def recreate_tables():
    with engine.connect() as conn:
        print("Dropping email_logs...")
        conn.execute(text('DROP TABLE IF EXISTS email_logs CASCADE'))
        conn.commit()
    
    print("Creating all tables...")
    Base.metadata.create_all(bind=engine)
    print("Done!")

if __name__ == "__main__":
    recreate_tables()
