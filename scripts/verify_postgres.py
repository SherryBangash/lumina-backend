import os
import sys
from sqlalchemy import create_engine, inspect
from dotenv import load_dotenv

# Add the parent directory to sys.path
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.core.config import settings

def verify_postgres():
    print(f"--- Starting System Verification for: {settings.app_name} ---")
    
    # Normalize URL for psycopg v3
    url = settings.database_url
    if url.startswith("postgresql://"):
        url = url.replace("postgresql://", "postgresql+psycopg://", 1)
        
    print(f"DATABASE: Connecting to: {url.split('@')[-1]}")
    
    try:
        # 1. Test Connection
        engine = create_engine(url)
        connection = engine.connect()
        print("[SUCCESS] Connection Successful!")
        
        # 2. Check Tables
        inspector = inspect(engine)
        tables = inspector.get_table_names()
        
        required_tables = ["users", "products", "orders", "order_items", "categories", "fraud_score_logs", "inventory_forecasts"]
        
        print("\n[TABLE CHECK]:")
        for table in required_tables:
            if table in tables:
                columns = [c['name'] for c in inspector.get_columns(table)]
                print(f"  - {table}: [OK] FOUND ({len(columns)} columns)")
            else:
                print(f"  - {table}: [MISSING]")
        
        # 3. Check Data
        from sqlalchemy.orm import sessionmaker
        from app.models import User, Product
        
        Session = sessionmaker(bind=engine)
        session = Session()
        
        user_count = session.query(User).count()
        product_count = session.query(Product).count()
        
        print("\n[SEED DATA CHECK]:")
        print(f"  - Users found: {user_count}")
        print(f"  - Products found: {product_count}")
        
        if user_count > 0 and product_count > 0:
            print("\n[COMPLETE] ALL SYSTEMS OPERATIONAL: Database is migrated and seeded!")
        else:
            print("\n[WARNING] Database connected but data is missing. Please run seed_db.py")
            
        session.close()
        connection.close()
        
    except Exception as e:
        print(f"\n[ERROR]: {e}")

if __name__ == "__main__":
    verify_postgres()
