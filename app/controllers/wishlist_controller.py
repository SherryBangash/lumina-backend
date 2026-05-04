"""Wishlist HTTP controller helpers."""
from __future__ import annotations

from app.schemas.wishlist import WishlistItemResponse, WishlistResponse
from app.services.wishlist_service import WishlistService


def add_wishlist_item(service: WishlistService, *, user_id: int, product_id: int) -> dict:
    """Controller-level add wrapper preserving response shape."""
    was_added = service.add_item(user_id=user_id, product_id=product_id)
    if not was_added:
        return {"success": False, "detail": "Already in wishlist"}
    return {"success": True, "product_id": product_id}


def list_wishlist_items(service: WishlistService, *, user_id: int) -> WishlistResponse:
    """Controller-level list wrapper preserving response model."""
    items = service.get_items(user_id=user_id)
    wishlist_items = [
        WishlistItemResponse(
            id=item.id,
            product_id=item.product.id,
            product_name=item.product.name,
            product_price_cents=item.product.price_cents,
            product_rating=item.product.rating_avg,
            product_image_url=item.product.image_urls.split(',')[0].strip() if item.product.image_urls else None,
            added_at=item.created_at,
        )
        for item in items
    ]
    return WishlistResponse(items=wishlist_items, total=len(wishlist_items))
