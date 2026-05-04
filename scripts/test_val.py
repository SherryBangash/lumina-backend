
import os
import sys

# Add backend to path
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.db.session import SessionLocal
from app.models.catalog import Product
from app.schemas.product import ProductResponse

def test_validation():
    db = SessionLocal()
    try:
        product = db.query(Product).first()
        if not product:
            print("No product found in DB to test.")
            return
        
        print(f"Testing product: {product.name} (ID: {product.id})")
        print(f"Model price: {product.price}")
        
        # Test if property works
        try:
            print(f"Model price_cents (property): {product.price_cents}")
        except AttributeError as e:
            print(f"Property Access FAILED: {e}")
            return
        
        try:
            resp = ProductResponse.model_validate(product)
            print("Validation successful!")
            # print(resp.model_dump())
        except Exception as e:
            print(f"Validation FAILED: {e}")
            import traceback
            traceback.print_exc()
            
    finally:
        db.close()

if __name__ == "__main__":
    test_validation()
