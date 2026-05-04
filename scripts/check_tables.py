import os
import sqlite3

DB_PATH = os.path.join(os.path.dirname(__file__), "..", "local_dev.db")
DB_PATH = os.path.abspath(DB_PATH)


def check() -> None:
    if not os.path.exists(DB_PATH):
        print(f"DB not found at {DB_PATH}")
        return

    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table'")
    tables = [row[0] for row in cursor.fetchall()]
    print(f"Tables in {DB_PATH}: {tables}")

    for table in tables:
        cursor.execute(f"PRAGMA table_info({table})")
        cols = [row[1] for row in cursor.fetchall()]
        print(f"Table {table}: {cols}")

    conn.close()


if __name__ == "__main__":
    check()
