"""Explicit development seeding helpers."""
import logging

from app.core.security import hash_password
from app.models import Category, Product, User, UserRole, RewardQuest
from app.db.session import SessionLocal

logger = logging.getLogger(__name__)

SEED_USERS = (
    {
        "email": "admin@example.com",
        "password": "admin123",
        "full_name": "Admin User",
        "role": "admin",
    },
    {
        "email": "seller@example.com",
        "password": "seller123",
        "full_name": "Seller User",
        "role": "seller",
    },
    {
        "email": "customer@example.com",
        "password": "customer123",
        "full_name": "Customer User",
        "role": "customer",
    },
)

SEED_CATEGORIES = (
    {"name": "Electronics", "description": "Electronic gadgets and devices"},
    {"name": "Clothing", "description": "Apparel and fashion essentials"},
    {"name": "Books", "description": "Books and educational resources"},
)

SEED_PRODUCTS = (
    {
        "name": "Wireless Headphones",
        "description": "Over-ear wireless headphones with clear sound and all-day comfort.",
        "category_name": "Electronics",
        "price_cents": 12999,
        "stock": 25,
    },
    {
        "name": "Everyday Hoodie",
        "description": "Soft midweight hoodie designed for daily wear and layering.",
        "category_name": "Clothing",
        "price_cents": 5999,
        "stock": 40,
    },
    {
        "name": "AI Commerce Playbook",
        "description": "Practical guide to launching and scaling AI-powered online stores.",
        "category_name": "Books",
        "price_cents": 2499,
        "stock": 100,
    },
)


def seed_development_data() -> None:
    """Seed local development data without creating duplicates."""
    db = SessionLocal()
    try:
        seeded_users: dict[str, User] = {}
        seeded_categories: dict[str, Category] = {}

        for spec in SEED_USERS:
            user = db.query(User).filter(User.email == spec["email"]).first()
            if user is None:
                user = User(
                    email=spec["email"],
                    hashed_password=hash_password(spec["password"]),
                    full_name=spec["full_name"],
                    role=spec["role"],
                    is_active=True,
                    seller_status="approved" if spec["role"] == "seller" else None,
                )
                db.add(user)
                db.flush()
                db.add(UserRole(user_id=user.id, role=spec["role"]))
                logger.info("Seeded user %s", spec["email"])
            seeded_users[spec["email"]] = user

        for spec in SEED_CATEGORIES:
            category = db.query(Category).filter(Category.name == spec["name"]).first()
            if category is None:
                category = Category(name=spec["name"], description=spec["description"])
                db.add(category)
                db.flush()
                logger.info("Seeded category %s", spec["name"])
            seeded_categories[spec["name"]] = category

        seller = seeded_users["seller@example.com"]
        for spec in SEED_PRODUCTS:
            product = (
                db.query(Product)
                .filter(Product.seller_id == seller.id, Product.name == spec["name"])
                .first()
            )
            if product is None:
                category = seeded_categories[spec["category_name"]]
                db.add(
                    Product(
                        seller_id=seller.id,
                        category_id=category.id,
                        name=spec["name"],
                        description=spec["description"],
                        price_cents=spec["price_cents"],
                        stock=spec["stock"],
                        is_active=True,
                    )
                )
                logger.info("Seeded product %s", spec["name"])
        
        # Seed Reward Quests
        quests = [
            {"title": "The Curator", "desc": "Review 3 products you have purchased.", "points": 150},
            {"title": "Early Adopter", "desc": "Place 5 orders in the Lumina ecosystem.", "points": 500},
            {"title": "Profile Catalyst", "desc": "Complete all optional profile fields.", "points": 50},
        ]
        for q in quests:
            existing = db.query(RewardQuest).filter(RewardQuest.title == q["title"]).first()
            if not existing:
                db.add(RewardQuest(
                    title=q["title"],
                    description=q["desc"],
                    points_reward=q["points"],
                    requirement_type="GENERIC",
                    requirement_value=0
                ))

        db.commit()
    except Exception:
        db.rollback()
        logger.exception("Failed to seed development data")
        raise
    finally:
        db.close()
