"""Treasury API — Phase 5: Seller Wallet & Financial Ledger."""
import logging
from typing import List, Dict, Any
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.dependencies import CurrentSeller
from app.db.session import get_db
from app.models import SellerTransaction, User

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/treasury", tags=["Treasury"])

@router.get("/balance")
def get_balance(
    seller: CurrentSeller,
    db: Session = Depends(get_db),
):
    """Sellers view their current clearable earnings."""
    # Refresh seller from DB to get latest balance
    db.refresh(seller)
    return {
        "success": True,
        "balance_cents": seller.balance_cents,
        "currency": "PKR",
        "formatted_balance": f"Rs. {seller.balance_cents / 100:,.2f}"
    }

@router.get("/transactions")
def get_transactions(
    seller: CurrentSeller,
    skip: int = 0,
    limit: int = 50,
    db: Session = Depends(get_db),
):
    """Sellers view their immutable fiscal ledger."""
    transactions = (
        db.query(SellerTransaction)
        .filter(SellerTransaction.seller_id == seller.id)
        .order_by(SellerTransaction.created_at.desc())
        .offset(skip)
        .limit(limit)
        .all()
    )
    
    return {
        "success": True,
        "data": [
            {
                "id": tx.id,
                "amount_cents": tx.amount_cents,
                "gross_amount_cents": tx.gross_amount_cents,
                "commission_cents": tx.commission_cents,
                "type": tx.transaction_type,
                "status": tx.status,
                "created_at": tx.created_at.isoformat(),
                "order_item_id": tx.order_item_id,
            }
            for tx in transactions
        ]
    }
