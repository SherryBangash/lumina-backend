import logging
import sys
import os
import json
from datetime import timedelta

# Add the current directory to sys.path to allow importing from 'app'
sys.path.append(os.getcwd())

from sqlalchemy.orm import Session
from app.db.session import SessionLocal, engine
from app.db.base import Base
from app.models import (
    Category, Product, User, Order, OrderItem, UserRole,
    FraudScoreLog, InventoryForecast, AuditLog
)
from app.repositories.crud import UserCRUD, ProductCRUD, OrderCRUD
from app.utils.datetime import utc_now

# Setup logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

def seed_data():
    db = SessionLocal()
    try:
        logger.info("Starting enterprise database seeding...")
        
        # Ensure all tables are created
        Base.metadata.create_all(bind=engine)
        logger.info("Database tables created/verified.")

        # 1. Create Categories
        categories_data = [
            {"name": "Computing", "description": "Laptops, desktops, and computing accessories"},
            {"name": "Mobile", "description": "Smartphones and mobile accessories"},
            {"name": "Audio", "description": "Headphones, speakers, and audio equipment"},
            {"name": "Wearables", "description": "Smartwatches and fitness trackers"},
            {"name": "Photography", "description": "Cameras and photography gear"},
            {"name": "Components", "description": "PC parts and components"},
            {"name": "Electronics", "description": "Gadgets, laptops, and more"},
            {"name": "Fashion", "description": "Clothing, shoes, and accessories"},
            {"name": "Home & Kitchen", "description": "Furniture and kitchen appliances"},
            {"name": "Books", "description": "Fiction, non-fiction, and textbooks"},
        ]
        
        categories = {}
        for cat_data in categories_data:
            cat = db.query(Category).filter(Category.name == cat_data["name"]).first()
            if not cat:
                cat = Category(**cat_data)
                db.add(cat)
                db.flush()
                logger.info(f"Created category: {cat.name}")
            categories[cat_data["name"]] = cat

        # 2. Create Users (Admin, Seller, Customer)
        users_to_create = [
            # Admin
            {"email": "admin@lumina.ai", "password": "password123", "full_name": "System Admin", "role": "admin"},
            
            # Sellers
            {"email": "seller1@example.com", "password": "password123", "full_name": "Tech Gadgets Store", "role": "seller"},
            {"email": "seller2@example.com", "password": "password123", "full_name": "Fashion Hub", "role": "seller"},
            {"email": "seller3@example.com", "password": "password123", "full_name": "Compute Master", "role": "seller"},
            {"email": "seller4@example.com", "password": "password123", "full_name": "Mobile World", "role": "seller"},
            {"email": "seller5@example.com", "password": "password123", "full_name": "Audio Phile", "role": "seller"},
            {"email": "seller6@example.com", "password": "password123", "full_name": "Wearable Tech", "role": "seller"},
            {"email": "seller7@example.com", "password": "password123", "full_name": "Photo Pro", "role": "seller"},
            {"email": "seller8@example.com", "password": "password123", "full_name": "PC Builder Components", "role": "seller"},
            {"email": "seller9@example.com", "password": "password123", "full_name": "Gadget Universe", "role": "seller"},
            {"email": "seller10@example.com", "password": "password123", "full_name": "Style & Wear", "role": "seller"},
            
            # Customers
            {"email": "customer1@example.com", "password": "password123", "full_name": "John Doe", "role": "customer"},
            {"email": "customer2@example.com", "password": "password123", "full_name": "Jane Smith", "role": "customer"},
            {"email": "fraudster@example.com", "password": "password123", "full_name": "Suspicious User", "role": "customer"},
        ]

        created_users = {}
        for u_data in users_to_create:
            user = db.query(User).filter(User.email == u_data["email"]).first()
            if not user:
                user = UserCRUD.create_user(
                    db, 
                    email=u_data["email"], 
                    password=u_data["password"], 
                    full_name=u_data["full_name"], 
                    role=u_data["role"]
                )
                logger.info(f"Created user: {u_data['email']} ({u_data['role']})")
            else:
                logger.info(f"User already exists: {u_data['email']}")
            created_users[u_data["email"]] = user

        # 3. Create Products
        products_data = [
            {
                "seller_id": created_users["seller1@example.com"].id,
                "category_id": categories["Electronics"].id,
                "name": "Lumina Pro Laptop",
                "description": "High performance laptop for developers.",
                "price": 1200.00,
                "stock": 5, # Low stock for Phase 6 replenishment demo
                "image_urls": "https://images.unsplash.com/photo-1496181133206-80ce9b88a853"
            },
            {
                "seller_id": created_users["seller1@example.com"].id,
                "category_id": categories["Electronics"].id,
                "name": "Wireless Noise Cancelling Headphones",
                "description": "Premium audio experience with long battery life.",
                "price": 250.00,
                "stock": 10, # Low stock for demo
                "image_urls": "https://images.unsplash.com/photo-1505740420928-5e560c06d30e"
            },
            {
                "seller_id": created_users["seller2@example.com"].id,
                "category_id": categories["Fashion"].id,
                "name": "Classic Leather Jacket",
                "description": "Timeless style for any season.",
                "price": 85.00,
                "stock": 30,
                "image_urls": "https://images.unsplash.com/photo-1551028150-64b9f398f678"
            }
        ]

        product_names = [
            "Pro Laptop", "Gaming Desktop", "Wireless Mouse", "Mechanical Keyboard", "Monitor 4K", "USB-C Hub", "External SSD", "Webcam 1080p", "Laptop Stand", "Mouse Pad",
            "Smartphone", "Phone Case", "Screen Protector", "Fast Charger", "Wireless Charger", "Power Bank", "Car Mount", "Phone Gimbal", "Bluetooth Earpiece", "Selfie Stick",
            "Noise Cancelling Headphones", "Wireless Earbuds", "Bluetooth Speaker", "Soundbar", "Microphone", "Audio Interface", "Record Player", "Amplifier", "Studio Monitors", "Audio Cables",
            "Smartwatch", "Fitness Tracker", "Heart Rate Monitor", "Smart Ring", "Running Watch", "Smart Glasses", "VR Headset", "Smart Clothing", "Sleep Tracker", "Posture Corrector",
            "Mirrorless Camera", "DSLR Camera", "Action Camera", "Camera Lens", "Tripod", "Camera Bag", "Lighting Kit", "Memory Card", "Drone", "Camera Strap",
            "CPU", "GPU", "Motherboard", "RAM", "Power Supply", "PC Case", "CPU Cooler", "Case Fan", "Thermal Paste", "Sound Card",
            "Tablet", "E-Reader", "Smart Display", "Smart Speaker", "Smart Plug", "Smart Bulb", "Security Camera", "Smart Lock", "Smart Thermostat", "Robot Vacuum",
            "T-Shirt", "Jeans", "Sneakers", "Jacket", "Sweater", "Dress", "Sunglasses", "Watch", "Backpack", "Hat",
            "Router", "Mesh WiFi", "Network Switch", "NAS", "Ethernet Cable", "WiFi Adapter", "Print Server", "Modem", "Smart Hub", "Smart Switch",
            "Belt", "Wallet", "Socks", "Gloves", "Scarf", "Tie", "Cufflinks", "Bracelet", "Necklace", "Earrings"
        ]
        
        categories_map = {
            "seller1": "Electronics",
            "seller2": "Fashion",
            "seller3": "Computing",
            "seller4": "Mobile",
            "seller5": "Audio",
            "seller6": "Wearables",
            "seller7": "Photography",
            "seller8": "Components",
            "seller9": "Computing",
            "seller10": "Fashion"
        }
        
        for i in range(1, 11):
            seller_email = f"seller{i}@example.com"
            seller_key = f"seller{i}"
            category_name = categories_map.get(seller_key, "Electronics")
            for j in range(10):
                prod_idx = (i-1)*10 + j
                name_prefix = product_names[prod_idx] if prod_idx < len(product_names) else f"Product {prod_idx}"
                products_data.append({
                    "seller_id": created_users[seller_email].id,
                    "category_id": categories[category_name].id,
                    "name": f"{name_prefix} {i}-{j}",
                    "description": f"High quality {name_prefix.lower()} from {seller_key}. Great value and performance.",
                    "price": 10.0 + (j * 15.0) + (i * 5.0),
                    "stock": 20 + j * 5,
                    "image_urls": f"https://picsum.photos/seed/{category_name.lower().replace(' ', '')}{prod_idx}/400/400"
                })

        created_products = []
        for p_data in products_data:
            prod = db.query(Product).filter(Product.name == p_data["name"]).first()
            if not prod:
                prod = ProductCRUD.create_product(db, **p_data)
                logger.info(f"Created product: {prod.name}")
            created_products.append(prod)

        # 4. Phase 5 Seed: Risk/Fraud Logs for Admin Dashboard
        if db.query(FraudScoreLog).count() == 0:
            fraud_logs = [
                FraudScoreLog(
                    user_id=created_users["fraudster@example.com"].id,
                    fraud_score=0.85,
                    reason="High velocity new account from unusual IP",
                    ip_address="192.168.1.100",
                    action="flag"
                ),
                FraudScoreLog(
                    user_id=created_users["customer2@example.com"].id,
                    fraud_score=0.42,
                    reason="New shipping address detected",
                    ip_address="192.168.1.105",
                    action="monitor"
                )
            ]
            db.add_all(fraud_logs)
            logger.info("Seeded Fraud Risk Logs for Admin Control Center.")

        # 5. Phase 6 Seed: Inventory Forecasts for Seller Dashboard
        if db.query(InventoryForecast).count() == 0:
            forecasts = [
                InventoryForecast(
                    product_id=created_products[0].id,
                    forecast_days=30,
                    predicted_demand=45,
                    confidence_score=0.92,
                    recommended_stock=60,
                    alert_low_stock=True,
                    alert_overstock=False
                ),
                InventoryForecast(
                    product_id=created_products[1].id,
                    forecast_days=30,
                    predicted_demand=32,
                    confidence_score=0.88,
                    recommended_stock=50,
                    alert_low_stock=True,
                    alert_overstock=False
                )
            ]
            db.add_all(forecasts)
            logger.info("Seeded Inventory Forecasts for Seller Replenishment Center.")

        # 6. Audit Logs for Compliance Dashboards
        if db.query(AuditLog).count() == 0:
            audits = [
                AuditLog(
                    actor_id=created_users["admin@lumina.ai"].id,
                    action="CONTROL_ENGINE_SUSPEND",
                    resource_type="USER",
                    resource_id=str(created_users["fraudster@example.com"].id),
                    payload=json.dumps({"reason": "High fraud score (0.85)", "performed_by": "System Agent"})
                ),
                AuditLog(
                    actor_id=created_users["admin@lumina.ai"].id,
                    action="MARKETPLACE_HEALTH_CHECK",
                    resource_type="PLATFORM",
                    resource_id="ALL",
                    payload=json.dumps({"status": "Green", "kpi_sync": "Success"})
                )
            ]
            db.add_all(audits)
            logger.info("Seeded Audit Logs for Enterprise Ledger.")

        db.commit()
        logger.info("Enterprise Seeding completed successfully!")

    except Exception as e:
        db.rollback()
        logger.error(f"Error during seeding: {e}")
        raise e
    finally:
        db.close()

if __name__ == "__main__":
    seed_data()
