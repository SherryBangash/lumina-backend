from app.db.session import SessionLocal
from app.models import Product
from app.schemas.product import ProductResponse
import logging

def test_validation():
    db = SessionLocal()
    products = db.query(Product).limit(10).all()
    for p in products:
        try:
            ProductResponse.model_validate(p)
            print(f"Product {p.id} validated OK")
        except Exception as e:
            print(f"Product {p.id} FAILED validation: {e}")
    db.close()

if __name__ == "__main__":
    test_validation()
