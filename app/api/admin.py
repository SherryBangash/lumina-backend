"""Admin endpoints."""
import logging
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status, Body
from sqlalchemy.orm import Session, selectinload
from sqlalchemy import func, or_

from app.core.dependencies import CurrentAdmin, get_current_admin
from app.models import Category, FraudScoreLog, Order, Product, User, UserRole
from app.db.session import get_db
from app.schemas.admin import FraudReviewUpdate
from app.schemas.order import OrderResponse, OrderStatusUpdate
from app.schemas.product import (
    CategoryCreate,
    CategoryResponse,
    CategoryUpdate,
    ProductModerationUpdate,
    ProductResponse,
)
from app.schemas.user import SellerApprovalUpdate, UserStatusUpdate
from app.services.audit import write_audit_log
from app.services.order_workflow import cancel_order, derive_order_status
from app.services.financial_service import FinancialService
from app.utils.datetime import utc_now
from app.validators.admin import AdminCreateRequest
from app.services.events import EventPublisher, EventTypes

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/admin", tags=["Admin"])


def _clean_optional_text(value: str | None) -> str | None:
    if value is None:
        return None

    cleaned = value.strip()
    return cleaned or None


def _serialize_fraud_log(log: FraudScoreLog, user_email: str | None) -> dict:
    return {
        "id": log.id,
        "user_id": log.user_id,
        "user_email": user_email or "",
        "order_id": log.order_id,
        "fraud_score": log.fraud_score,
        "risk_factors": log.risk_factors,
        "ip_address": log.ip_address,
        "device_fingerprint": log.device_fingerprint,
        "action": log.action,
        "created_at": log.created_at.isoformat(),
    }


@router.get("/analytics")
def get_analytics(
    admin: CurrentAdmin,
    db: Session = Depends(get_db),
) -> dict:
    """Get admin analytics."""
    try:
        logger.info("Fetching admin analytics")
        
        total_users = db.query(func.count(User.id)).scalar() or 0
        total_products = db.query(func.count(Product.id)).scalar() or 0
        total_orders = db.query(func.count(Order.id)).scalar() or 0
        
        total_revenue_amount = (
            db.query(func.sum(Order.total_amount))
            .filter(Order.status.in_(["paid", "shipped", "delivered"]))
            .scalar() or 0
        )
        total_revenue = int(float(total_revenue_amount) * 100)
        
        return {
            "success": True,
            "data": {
                "total_users": total_users,
                "total_products": total_products,
                "total_orders": total_orders,
                "total_revenue_cents": total_revenue,
                "total_revenue_usd": f"${total_revenue / 100:.2f}",
            },
        }
        
    except Exception as e:
        logger.error("Admin analytics error: %s", e)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to fetch analytics",
        )


@router.get("/products")
def list_products(
    admin: CurrentAdmin,
    skip: int = 0,
    limit: int = 50,
    q: str | None = None,
    is_active: bool | None = None,
    stock_state: Literal["in_stock", "out_of_stock", "low_stock"] | None = None,
    db: Session = Depends(get_db),
) -> dict:
    """List products for admin moderation."""
    try:
        skip = max(0, skip)
        limit = min(100, max(1, limit))

        query = db.query(Product)

        if q:
            search_term = f"%{q.strip()}%"
            query = query.filter(
                or_(
                    Product.name.ilike(search_term),
                    Product.description.ilike(search_term),
                )
            )

        if is_active is not None:
            query = query.filter(Product.is_active == is_active)

        if stock_state == "in_stock":
            query = query.filter(Product.stock > 0)
        elif stock_state == "out_of_stock":
            query = query.filter(Product.stock <= 0)
        elif stock_state == "low_stock":
            query = query.filter(Product.stock > 0, Product.stock <= 5)

        products = (
            query
            .order_by(Product.created_at.desc(), Product.id.desc())
            .offset(skip)
            .limit(limit)
            .all()
        )

        return {
            "success": True,
            "data": [ProductResponse.model_validate(product) for product in products],
        }
    except Exception as e:
        logger.error("Admin products error: %s", e)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to list products",
        )


@router.patch("/products/{product_id}")
def update_product_moderation(
    product_id: int,
    payload: ProductModerationUpdate,
    admin: CurrentAdmin,
    db: Session = Depends(get_db),
) -> dict:
    """Update admin-controlled moderation fields for a product."""
    try:
        product = db.query(Product).filter(Product.id == product_id).first()
        if not product:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Product not found",
            )

        product.is_active = payload.is_active
        write_audit_log(
            db,
            actor_id=admin.id,
            actor_role="admin",
            action="admin.product_moderated",
            target_type="product",
            target_id=product.id,
            metadata={"is_active": payload.is_active},
        )
        db.commit()
        db.refresh(product)

        # Publish Moderation Event
        publisher = EventPublisher(db)
        publisher.publish(EventTypes.PRODUCT_MODERATED, {
            "product_id": product.id,
            "seller_id": product.seller_id,
            "is_active": product.is_active,
            "product_name": product.name
        })

        return {
            "success": True,
            "data": ProductResponse.model_validate(product),
        }
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        logger.error("Admin product moderation error: %s", e)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to update product moderation state",
        )


@router.get("/users")
def list_users(
    admin: CurrentAdmin,
    skip: int = 0,
    limit: int = 50,
    q: str | None = None,
    role: Literal["admin", "seller", "customer"] | None = None,
    is_active: bool | None = None,
    db: Session = Depends(get_db),
) -> dict:
    """List all users (admin only)."""
    try:
        skip = max(0, skip)
        limit = min(100, max(1, limit))

        query = db.query(User)

        if q:
            search_term = f"%{q.strip()}%"
            query = query.filter(
                or_(
                    User.email.ilike(search_term),
                    User.full_name.ilike(search_term),
                )
            )

        if role:
            query = query.filter(or_(User.role == role, User.roles.any(UserRole.role == role)))

        if is_active is not None:
            query = query.filter(User.is_active == is_active)

        users = (
            query
            .order_by(User.created_at.desc(), User.id.desc())
            .offset(skip)
            .limit(limit)
            .all()
        )

        return {
            "success": True,
            "data": [
                {
                    "id": u.id,
                    "email": u.email,
                    "full_name": u.full_name,
                    "role": u.role,
                    "roles": u.role_names,
                    "is_active": u.is_active,
                    "seller_status": u.seller_status,
                    "customer_segment": u.customer_segment,
                }
                for u in users
            ],
        }
        
    except Exception as e:
        logger.error("Admin users error: %s", e)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to list users",
        )


@router.get("/sellers")
def list_sellers(
    admin: CurrentAdmin,
    skip: int = 0,
    limit: int = 50,
    seller_status: Literal["pending", "approved", "rejected", "suspended"] | None = None,
    db: Session = Depends(get_db),
) -> dict:
    """List seller accounts for admin review flows."""
    try:
        skip = max(0, skip)
        limit = min(100, max(1, limit))

        query = (
            db.query(User)
            .join(UserRole, UserRole.user_id == User.id)
            .filter(UserRole.role == "seller")
        )

        if seller_status:
            query = query.filter(User.seller_status == seller_status)

        sellers = (
            query
            .order_by(User.created_at.desc(), User.id.desc())
            .offset(skip)
            .limit(limit)
            .all()
        )

        return {
            "success": True,
            "data": [
                {
                    "id": seller.id,
                    "email": seller.email,
                    "full_name": seller.full_name,
                    "role": seller.role,
                    "roles": seller.role_names,
                    "is_active": seller.is_active,
                    "seller_status": seller.seller_status,
                    "created_at": seller.created_at.isoformat(),
                }
                for seller in sellers
            ],
        }
    except Exception as e:
        logger.error("Admin sellers error: %s", e)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to list sellers",
        )


@router.get("/orders")
def list_orders(
    admin: CurrentAdmin,
    skip: int = 0,
    limit: int = 50,
    q: str | None = None,
    status_filter: Literal["pending", "paid", "shipped", "delivered", "cancelled"] | None = None,
    db: Session = Depends(get_db),
) -> dict:
    """List orders for platform operations."""
    try:
        skip = max(0, skip)
        limit = min(100, max(1, limit))

        query = (
            db.query(Order)
            .options(selectinload(Order.order_items))
            .outerjoin(User, User.id == Order.customer_id)
        )

        if q:
            search_term = f"%{q.strip()}%"
            query = query.filter(
                or_(
                    User.email.ilike(search_term),
                    Order.contact_email.ilike(search_term),
                    Order.shipping_first_name.ilike(search_term),
                    Order.shipping_last_name.ilike(search_term),
                )
            )

        if status_filter:
            query = query.filter(Order.status == status_filter)

        orders = (
            query
            .order_by(Order.created_at.desc(), Order.id.desc())
            .offset(skip)
            .limit(limit)
            .all()
        )

        return {
            "success": True,
            "data": [OrderResponse.model_validate(order) for order in orders],
        }
    except Exception as e:
        logger.error("Admin orders error: %s", e)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to list orders",
        )


@router.patch("/orders/{order_id}")
def update_order_status(
    order_id: int,
    payload: OrderStatusUpdate,
    admin: CurrentAdmin,
    db: Session = Depends(get_db),
) -> dict:
    """Apply workflow-safe admin order operations."""
    try:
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

        derived_status = derive_order_status(order)
        audit_action = "admin.order_status_synchronized"

        if payload.status == "cancelled":
            cancel_order(order, fulfillment_notes="Cancelled by admin review")
            audit_action = "admin.order_cancelled"
        elif payload.status != derived_status:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    "Order status is derived from item workflow. "
                    f"The current item-derived status is {derived_status}. "
                    "Use item fulfillment updates or cancel the order before shipment."
                ),
            )
        else:
            order.status = derived_status

        write_audit_log(
            db,
            actor_id=admin.id,
            actor_role="admin",
            action=audit_action,
            target_type="order",
            target_id=order.id,
            metadata={
                "requested_status": payload.status,
                "derived_status": derive_order_status(order),
            },
        )
        db.commit()
        db.refresh(order)

        return {
            "success": True,
            "data": OrderResponse.model_validate(order),
        }
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        logger.error("Admin order update error: %s", e)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to update order status",
        )


@router.get("/categories")
def list_categories(
    admin: CurrentAdmin,
    db: Session = Depends(get_db),
) -> dict:
    """List categories for admin management."""
    try:
        categories = db.query(Category).order_by(Category.name.asc()).all()
        return {
            "success": True,
            "data": [CategoryResponse.model_validate(category) for category in categories],
        }
    except Exception as e:
        logger.error("Admin categories error: %s", e)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to list categories",
        )


@router.post("/categories", status_code=status.HTTP_201_CREATED)
def create_category(
    payload: CategoryCreate,
    admin: CurrentAdmin,
    db: Session = Depends(get_db),
) -> dict:
    """Create a new product category."""
    try:
        normalized_name = payload.name.strip()
        existing = (
            db.query(Category)
            .filter(func.lower(Category.name) == normalized_name.lower())
            .first()
        )
        if existing:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Category name already exists",
            )

        if payload.parent_id is not None:
            parent = db.query(Category).filter(Category.id == payload.parent_id).first()
            if not parent:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Parent category not found",
                )

        category = Category(
            name=normalized_name,
            description=_clean_optional_text(payload.description),
            parent_id=payload.parent_id,
        )
        db.add(category)
        db.flush()
        write_audit_log(
            db,
            actor_id=admin.id,
            actor_role="admin",
            action="admin.category_created",
            target_type="category",
            target_id=category.id,
        )
        db.commit()
        db.refresh(category)

        return {
            "success": True,
            "data": CategoryResponse.model_validate(category),
        }
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        logger.error("Create category error: %s", e)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to create category",
        )


@router.put("/categories/{category_id}")
def update_category(
    category_id: int,
    payload: CategoryUpdate,
    admin: CurrentAdmin,
    db: Session = Depends(get_db),
) -> dict:
    """Update an existing product category."""
    try:
        category = db.query(Category).filter(Category.id == category_id).first()
        if not category:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Category not found",
            )

        updates = payload.model_dump(exclude_unset=True)

        if "name" in updates:
            normalized_name = updates["name"].strip()
            existing = (
                db.query(Category)
                .filter(
                    func.lower(Category.name) == normalized_name.lower(),
                    Category.id != category_id,
                )
                .first()
            )
            if existing:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Category name already exists",
                )
            category.name = normalized_name

        if "description" in updates:
            category.description = _clean_optional_text(updates["description"])

        if "parent_id" in updates:
            parent_id = updates["parent_id"]
            if parent_id == category_id:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Category cannot be its own parent",
                )
            if parent_id is not None:
                parent = db.query(Category).filter(Category.id == parent_id).first()
                if not parent:
                    raise HTTPException(
                        status_code=status.HTTP_404_NOT_FOUND,
                        detail="Parent category not found",
                    )
            category.parent_id = parent_id

        write_audit_log(
            db,
            actor_id=admin.id,
            actor_role="admin",
            action="admin.category_updated",
            target_type="category",
            target_id=category.id,
        )
        db.commit()
        db.refresh(category)

        return {
            "success": True,
            "data": CategoryResponse.model_validate(category),
        }
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        logger.error("Update category error: %s", e)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to update category",
        )


@router.get("/fraud")
def list_fraud_logs(
    admin: CurrentAdmin,
    skip: int = 0,
    limit: int = 50,
    min_score: float = 0.0,
    action: Literal["monitor", "flag", "block"] | None = None,
    db: Session = Depends(get_db),
) -> dict:
    """List fraud logs for admin review."""
    try:
        skip = max(0, skip)
        limit = min(100, max(1, limit))
        min_score = min(1.0, max(0.0, min_score))

        query = (
            db.query(FraudScoreLog, User.email)
            .join(User, User.id == FraudScoreLog.user_id)
            .filter(FraudScoreLog.fraud_score >= min_score)
        )

        if action:
            query = query.filter(FraudScoreLog.action == action)

        logs = (
            query
            .order_by(FraudScoreLog.created_at.desc(), FraudScoreLog.id.desc())
            .offset(skip)
            .limit(limit)
            .all()
        )

        return {
            "success": True,
            "data": [
                _serialize_fraud_log(log, email)
                for log, email in logs
            ],
        }
    except Exception as e:
        logger.error("Fraud logs error: %s", e)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to list fraud logs",
        )


@router.patch("/fraud/{fraud_log_id}")
def update_fraud_log(
    fraud_log_id: int,
    payload: FraudReviewUpdate,
    admin: CurrentAdmin,
    db: Session = Depends(get_db),
) -> dict:
    """Resolve a fraud review item with an admin action."""
    try:
        fraud_log = db.query(FraudScoreLog).filter(FraudScoreLog.id == fraud_log_id).first()
        if not fraud_log:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Fraud log not found",
            )

        user = db.query(User).filter(User.id == fraud_log.user_id).first()
        if not user:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="User not found for fraud log",
            )

        order = None
        if payload.cancel_linked_order:
            if fraud_log.order_id is None:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="This fraud log does not have a linked order to cancel",
                )

            order = (
                db.query(Order)
                .options(selectinload(Order.order_items))
                .filter(Order.id == fraud_log.order_id)
                .first()
            )
            if not order:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Linked order not found",
                )

        previous_action = fraud_log.action
        fraud_log.action = payload.action

        user_suspended = False
        if payload.action == "block":
            if user.is_active:
                user.is_active = False
                user.suspended_at = utc_now()
                user_suspended = True
            if not user.suspension_reason:
                user.suspension_reason = "Blocked during fraud review"
            if user.has_role("seller"):
                user.seller_status = "suspended"

        order_cancelled = False
        if order is not None:
            cancel_order(order, fulfillment_notes="Cancelled during fraud review")
            order_cancelled = True

        write_audit_log(
            db,
            actor_id=admin.id,
            actor_role="admin",
            action="admin.fraud_review_updated",
            target_type="fraud_score_log",
            target_id=fraud_log.id,
            metadata={
                "previous_action": previous_action,
                "action": payload.action,
                "user_suspended": user_suspended,
                "cancel_linked_order": order_cancelled,
            },
        )
        db.commit()
        db.refresh(fraud_log)

        return {
            "success": True,
            "data": _serialize_fraud_log(fraud_log, user.email),
        }
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        logger.error("Fraud review update error: %s", e)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to update fraud review",
        )


@router.patch("/users/{user_id}/status")
def update_user_status(
    user_id: int,
    payload: UserStatusUpdate,
    admin: CurrentAdmin,
    db: Session = Depends(get_db),
) -> dict:
    """Suspend or reactivate a user account."""
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    user.is_active = payload.is_active
    user.suspended_at = None if payload.is_active else utc_now()
    user.suspension_reason = _clean_optional_text(payload.suspension_reason)
    write_audit_log(
        db,
        actor_id=admin.id,
        actor_role="admin",
        action="admin.user_status_updated",
        target_type="user",
        target_id=user.id,
        metadata={"is_active": payload.is_active},
    )
    db.commit()
    db.refresh(user)
    return {
        "success": True,
        "data": {
            "id": user.id,
            "email": user.email,
            "full_name": user.full_name,
            "role": user.role,
            "roles": user.role_names,
            "is_active": user.is_active,
            "seller_status": user.seller_status,
        },
    }


@router.patch("/sellers/{user_id}/approval")
def update_seller_approval(
    user_id: int,
    payload: SellerApprovalUpdate,
    admin: CurrentAdmin,
    db: Session = Depends(get_db),
) -> dict:
    """Approve, reject, or suspend a seller account."""
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Seller not found")
    if not user.has_role("seller"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="User is not a seller")

    user.seller_status = payload.seller_status
    user.is_active = payload.seller_status != "suspended"
    write_audit_log(
        db,
        actor_id=admin.id,
        actor_role="admin",
        action="admin.seller_approval_updated",
        target_type="user",
        target_id=user.id,
        metadata={"seller_status": payload.seller_status},
    )
    db.commit()
    db.refresh(user)
    return {
        "success": True,
        "data": {
            "id": user.id,
            "email": user.email,
            "full_name": user.full_name,
            "role": user.role,
            "roles": user.role_names,
            "is_active": user.is_active,
            "seller_status": user.seller_status,
        },
    }

@router.post("/create", status_code=status.HTTP_201_CREATED)
def create_priority_admin(
    admin: CurrentAdmin,
    payload: AdminCreateRequest = Body(...),
    db: Session = Depends(get_db),
) -> dict:
    """Create a new administrative account (Admin only)."""
    try:
        from app.core.security import get_password_hash
        
        email = payload.email
        password = payload.password
        full_name = payload.full_name

        existing = db.query(User).filter(User.email == email).first()
        if existing:
            raise HTTPException(status_code=409, detail="Account already exists")

        new_user = User(
            email=email,
            hashed_password=get_password_hash(password),
            full_name=full_name,
            role="admin",
            is_active=True
        )
        db.add(new_user)
        db.flush()
        
        # Add admin role record
        from app.models import UserRole
        db.add(UserRole(user_id=new_user.id, role="admin"))
        
        write_audit_log(
            db,
            actor_id=admin.id,
            actor_role="admin",
            action="admin.priority_account_created",
            target_type="user",
            target_id=new_user.id,
            metadata={"email": email}
        )
        db.commit()
        
        return {"success": True, "user_id": new_user.id}
        
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        logger.error("Admin creation failed: %s", e)
        raise HTTPException(500, detail="Failed to create admin account")


@router.get("/orders/{order_id}")
def get_order_details(
    order_id: int,
    admin: CurrentAdmin,
    db: Session = Depends(get_db)
) -> dict:
    """Get full platform-wide order details for investigation."""
    order = (
        db.query(Order)
        .options(selectinload(Order.order_items))
        .filter(Order.id == order_id)
        .first()
    )
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
        
    return {
        "success": True,
        "data": OrderResponse.model_validate(order)
    }

@router.post("/orders/{order_id}/confirm-cod")
def confirm_cod_payout(
    order_id: int,
    admin: CurrentAdmin,
    db: Session = Depends(get_db)
) -> dict:
    """Manually confirm that cash for a COD order was received."""
    fin_svc = FinancialService(db)
    success = fin_svc.confirm_cod_payment(order_id, admin.id)
    
    if not success:
        raise HTTPException(
            status_code=400, 
            detail="Could not confirm COD payment. Verify order exists and is COD."
        )
        
    return {"success": True, "message": "COD payment recorded. Fulfillment unblocked."}

