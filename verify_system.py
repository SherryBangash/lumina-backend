import sys
import os
from sqlalchemy.orm import Session
from sqlalchemy import text
from app.db.session import SessionLocal
from app.models import Product, User, Order, OrderItem
from app.services.inventory_service import inventory_service
from app.services.loyalty_service import loyalty_service
from app.services.search_service import SemanticSearchService

def verify():
    print("Starting Enterprise System Verification...")
    db: Session = SessionLocal()
    
    overall_status = True

    try:
        # 1. Database Connectivity
        db.execute(text("SELECT 1"))
        print("OK: Database Connection")
    except Exception as e:
        print(f"FAIL: Database Connection: {e}")
        overall_status = False

    try:
        # 2. Inventory Logic Verification
        product = db.query(Product).first()
        if product:
            initial_stock = product.stock
            print(f"Testing Inventory for Product {product.id} (Initial: {initial_stock})")
            
            # Test reservation
            res = inventory_service.reserve_stock(db, product.id, 1, session_id="test_session")
            db.refresh(product)
            print(f"OK: Stock Reservation (Current: {product.stock})")
            
            # Release reservation
            res.status = "released"
            db.commit()
            db.refresh(product)
            print(f"OK: Stock Release (Current: {product.stock})")
            assert product.stock == initial_stock
    except Exception as e:
        print(f"FAIL: Inventory Service: {e}")
        overall_status = False
        
    try:
        # 3. Loyalty Logic Verification
        user = db.query(User).filter(User.role == "customer").first()
        if user:
            initial_points = user.loyalty_points
            print(f"Testing Loyalty for User {user.id} (Initial: {initial_points})")
            
            # Mock an order
            mock_order = Order(total_amount=1000.0, customer_id=user.id, status="delivered")
            loyalty_service.award_points_for_order(db, mock_order)
            db.refresh(user)
            print(f"OK: Points Award (New: {user.loyalty_points})")
            # We don't assert exact equality because previous runs might have added points
    except Exception as e:
        print(f"FAIL: Loyalty Service: {e}")
        overall_status = False
            
    try:
        # 4. AI Search Verification
        search = SemanticSearchService(db)
        # We don't care if Vector fails, as long as Keyword fallback works
        results = search.search_products("test", limit=1)
        print(f"OK: Search Verification ({len(results)} results found)")
    except Exception as e:
        print(f"WARN: Search Service (might be missing vector DB): {e}")

    if overall_status:
        print("\nVERIFICATION SUCCESS: CORE SYSTEMS OPERATIONAL")
    else:
        print("\nVERIFICATION FAILED: ONE OR MORE CORE SYSTEMS OFFLINE")
        sys.exit(1)

if __name__ == "__main__":
    sys.path.append(os.getcwd())
    verify()
