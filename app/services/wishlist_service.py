"""Wishlist domain service."""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.models import Product, Wishlist


class WishlistService:
    """Business logic for customer wishlist operations."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def add_item(self, *, user_id: int, product_id: int) -> bool:
        """Add a product to wishlist. Returns False if already present."""
        product = self.db.query(Product).filter(Product.id == product_id).first()
        if not product:
            raise ValueError("product_not_found")

        existing = (
            self.db.query(Wishlist)
            .filter(Wishlist.user_id == user_id, Wishlist.product_id == product_id)
            .first()
        )
        if existing:
            return False

        self.db.add(Wishlist(user_id=user_id, product_id=product_id))
        self.db.commit()
        return True

    def get_items(self, *, user_id: int) -> list[Wishlist]:
        """Return wishlist rows for a user."""
        return self.db.query(Wishlist).filter(Wishlist.user_id == user_id).all()

    def remove_item(self, *, user_id: int, product_id: int) -> bool:
        """Remove a wishlist item. Returns False if not found."""
        wishlist_item = (
            self.db.query(Wishlist)
            .filter(Wishlist.user_id == user_id, Wishlist.product_id == product_id)
            .first()
        )
        if not wishlist_item:
            return False

        self.db.delete(wishlist_item)
        self.db.commit()
        return True
