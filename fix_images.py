import os
import sys

# Add the current directory to sys.path to allow importing from 'app'
sys.path.append(os.getcwd())

from sqlalchemy.orm import Session
from app.db.session import SessionLocal
from app.models import Product, Category

def fix_images():
    db = SessionLocal()
    try:
        category_images = {
            "Computing": '["https://images.unsplash.com/photo-1496181133206-80ce9b88a853"]',
            "Mobile": '["https://images.unsplash.com/photo-1511707171634-5f897ff02aa9"]',
            "Audio": '["https://images.unsplash.com/photo-1505740420928-5e560c06d30e"]',
            "Wearables": '["https://images.unsplash.com/photo-1579586337278-3befd40fd17a"]',
            "Photography": '["https://images.unsplash.com/photo-1516035069371-29a1b244cc32"]',
            "Components": '["https://images.unsplash.com/photo-1591799264318-7e6ef8ddb7ea"]',
            "Electronics": '["https://images.unsplash.com/photo-1550009158-9effb6ba3570"]',
            "Fashion": '["https://images.unsplash.com/photo-1551028150-64b9f398f678"]',
            "Home & Kitchen": '["https://images.unsplash.com/photo-1556911220-bff31c812dba"]',
            "Books": '["https://images.unsplash.com/photo-1495446815901-a7297e633e8d"]',
        }

        products = db.query(Product).all()
        for prod in products:
            if prod.category and prod.category.name in category_images:
                # Update to high-quality image URL
                prod.image_urls = category_images[prod.category.name]
        
        db.commit()
        print("Updated product images successfully!")
    except Exception as e:
        db.rollback()
        print(f"Error: {e}")
    finally:
        db.close()

if __name__ == "__main__":
    fix_images()
