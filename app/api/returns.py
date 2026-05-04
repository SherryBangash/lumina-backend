"""Returns & Refunds API — Phase 5: Customer Post-Purchase Lifecycle."""
import logging
from typing import List, Dict, Any
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from pydantic import BaseModel
from app.core.dependencies import CurrentCustomer, CurrentSeller
from app.db.session import get_db
from app.models import OrderReturn, Order, OrderItem, OrderReturnItem
from app.services.return_service import return_service
from app.schemas.order import OrderReturnResponse # Assuming we have or will create this

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/returns", tags=["Returns"])

class ReturnRequest(BaseModel):
    order_id: int
    items: List[dict] # [{"order_item_id": 1, "quantity": 1}]
    reason: str

@router.post("", status_code=status.HTTP_201_CREATED)
def create_return_request(
    request: ReturnRequest,
    customer: CurrentCustomer,
    db: Session = Depends(get_db),
):
    """Customers initiate a return for a delivered order."""
    try:
        ret = return_service.request_return(
            db, 
            customer_id=customer.id, 
            order_id=request.order_id, 
            items=request.items, 
            reason=request.reason
        )
        return {"success": True, "return_id": ret.id, "status": ret.status}
    except HTTPException as e:
        raise e
    except Exception as e:
        logger.error(f"Return request failed: {e}")
        raise HTTPException(status_code=500, detail="Failed to create return request")

@router.get("/my-returns")
def list_my_returns(
    customer: CurrentCustomer,
    db: Session = Depends(get_db),
):
    """Customers view their return history."""
    returns = db.query(OrderReturn).filter(OrderReturn.customer_id == customer.id).all()
    return {"success": True, "data": returns}

@router.get("/seller-pending")
def list_seller_pending_returns(
    seller: CurrentSeller,
    db: Session = Depends(get_db),
):
    """Sellers view returns pending their approval."""
    # This requires a join with OrderItem
    returns = (
        db.query(OrderReturn)
        .join(OrderReturn.items)
        .join(OrderReturnItem.order_item)
        .filter(OrderItem.seller_id == seller.id)
        .distinct()
        .all()
    )
    return {"success": True, "data": returns}

@router.post("/{return_id}/approve")
def approve_return(
    return_id: int,
    seller: CurrentSeller,
    db: Session = Depends(get_db),
):
    """Sellers approve a return request."""
    ret = return_service.approve_return(db, return_id, seller.id)
    return {"success": True, "status": ret.status}

@router.post("/{return_id}/reject")
def reject_return(
    return_id: int,
    payload: Dict[str, str],
    seller: CurrentSeller,
    db: Session = Depends(get_db),
):
    """Sellers reject a return request."""
    ret = return_service.reject_return(db, return_id, seller.id, notes=payload.get("notes"))
    return {"success": True, "status": ret.status}

@router.post("/{return_id}/receive")
def mark_as_received(
    return_id: int,
    seller: CurrentSeller,
    db: Session = Depends(get_db),
):
    """Sellers confirm they have received the returned items."""
    ret = db.query(OrderReturn).filter(OrderReturn.id == return_id).first()
    if not ret:
        raise HTTPException(status_code=404, detail="Return not found")
    
    # Check ownership
    for item in ret.items:
        if item.order_item.seller_id == seller.id:
            item.status = "received"
    
    if all(item.status == "received" for item in ret.items):
        ret.status = "received"
    
    db.commit()
    return {"success": True, "status": ret.status}

@router.post("/{return_id}/refund")
def issue_refund(
    return_id: int,
    db: Session = Depends(get_db),
):
    """Final step: Admin or System issues the actual refund."""
    # For now, anyone can trigger for demo purposes, usually Admin only
    refund = return_service.process_refund(db, return_id)
    return {"success": True, "refund_id": refund.id, "amount": refund.amount_cents}
