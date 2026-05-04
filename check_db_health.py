from app.db.session import engine
from sqlalchemy import text
import logging

def check_db():
    try:
        with engine.connect() as conn:
            # Check for active queries
            queries = conn.execute(text("SELECT pid, state, query FROM pg_stat_activity WHERE state != 'idle'")).fetchall()
            print(f"Active/Busy Connections: {len(queries)}")
            for q in queries:
                print(f"PID: {q[0]}, State: {q[1]}, Query: {q[2][:50]}")
            
            # Check for locks
            locks = conn.execute(text("SELECT count(*) FROM pg_locks")).scalar()
            print(f"Total Locks: {locks}")
            
            # Simple ping
            conn.execute(text("SELECT 1"))
            print("DB Ping: OK")
    except Exception as e:
        print(f"DB Error: {e}")

if __name__ == "__main__":
    check_db()
