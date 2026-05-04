"""Wishlist and favorites endpoints."""

import logging

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.dependencies import CurrentCustomer
from app.controllers.wishlist_controller import add_wishlist_item, list_wishlist_items
from app.db.session import get_db
from app.schemas.wishlist import (
    WishlistItemCreate,
    WishlistResponse,
)
from app.services.wishlist_service import WishlistService

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/wishlist", tags=["wishlist"])


@router.post("/add", status_code=status.HTTP_201_CREATED)
def add_to_wishlist(
    item: WishlistItemCreate,
    current_user: CurrentCustomer,
    db: Session = Depends(get_db),
) -> dict:
    """Add product to wishlist."""
    try:
        service = WishlistService(db)
        result = add_wishlist_item(service, user_id=current_user.id, product_id=item.product_id)
        if not result.get("success"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=result.get("detail", "Already in wishlist"),
            )
        return result
    except ValueError as exc:
        if str(exc) == "product_not_found":
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found") from exc
        raise
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Add wishlist error: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to add wishlist item",
        )


@router.get("", response_model=WishlistResponse)
def get_wishlist(
    current_user: CurrentCustomer,
    db: Session = Depends(get_db),
) -> WishlistResponse:
    """Get user wishlist."""
    try:
        service = WishlistService(db)
        return list_wishlist_items(service, user_id=current_user.id)
    except Exception as exc:
        logger.error("Get wishlist error: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to load wishlist",
        )


@router.delete("/{product_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_from_wishlist(
    product_id: int,
    current_user: CurrentCustomer,
    db: Session = Depends(get_db),
) -> None:
    """Remove product from wishlist."""
    try:
        service = WishlistService(db)
        was_removed = service.remove_item(user_id=current_user.id, product_id=product_id)
        if not was_removed:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Item not in wishlist",
            )
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Remove wishlist error: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to remove wishlist item",
        )


@router.post("", status_code=status.HTTP_201_CREATED)
def add_to_wishlist_compat(
    item: WishlistItemCreate,
    current_user: CurrentCustomer,
    db: Session = Depends(get_db),
) -> dict:
    """Compatibility alias for clients that post to /wishlist."""
    return add_to_wishlist(item=item, current_user=current_user, db=db)
