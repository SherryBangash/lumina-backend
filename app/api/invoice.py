import logging
from fastapi import APIRouter, Depends, HTTPException, status, Response
from sqlalchemy.orm import Session, selectinload
from sqlalchemy import text

from app.core.dependencies import get_current_user, get_optional_user
from app.models import Order, User
from app.db.session import get_db
from app.services.invoice_generator import InvoiceGenerator
from app.services.audit import write_audit_log

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/invoices", tags=["Invoices"])

from typing import Optional
from app.core.security import decode_token

@router.get("/{order_id}")
def download_invoice(
    order_id: int,
    token: Optional[str] = None,
    current_user: Optional[User] = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    """
    Generates and returns a PDF invoice for the specified order.
    Access Control:
    - Token in Query: If valid token is provided, uses that.
    - Bearer Token: Otherwise uses the optional current_user.
    """
    try:
        user = current_user
        if not user and token:
            payload = decode_token(token)
            if payload:
                user_id = payload.get("sub")
                if user_id:
                    user = db.query(User).filter(User.id == int(user_id)).first()

        if not user:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Could not validate credentials",
            )
        order = (
            db.query(Order)
            .options(selectinload(Order.order_items))
            .filter(Order.id == order_id)
            .first()
        )
        
        if not order:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Order not found",
            )

        # RBAC Check
        has_access = False
        if user.has_role("admin"):
            has_access = True
        elif user.has_role("seller"):
            # Check if any item in the order belongs to this seller
            for item in order.order_items:
                if item.seller_id == user.id:
                    has_access = True
                    break
        else: # customer
            if order.customer_id == user.id:
                has_access = True

        if not has_access:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to access this invoice",
            )

        # Generate PDF
        pdf_bytes = InvoiceGenerator.generate_order_invoice(order)
        
        if not pdf_bytes:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Failed to generate invoice PDF",
            )

        # Audit Log
        write_audit_log(
            db,
            actor_id=user.id,
            actor_role=user.role,
            action="invoice_downloaded",
            target_type="order",
            target_id=str(order.id),
            metadata={"order_id": order.id}
        )
        db.commit()

        # Return PDF Response
        filename = f"invoice_{order.id}.pdf"
        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"'
            }
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.exception("Error in download_invoice: %s", e)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An unexpected error occurred while generating the invoice",
        )
