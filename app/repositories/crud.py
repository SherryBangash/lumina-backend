"""CRUD operations for database models."""
import logging
from typing import Any, List, Optional

from sqlalchemy.orm import Session

from app.core.security import hash_password, verify_password
from app.models import (
    Category,
    Order,
    OrderItem,
    PasswordResetToken,
    Product,
    User,
    UserAddress,
    UserRole,
    InventoryReservation,
)
from datetime import timedelta
from app.utils.datetime import utc_now
from app.services.events import EventPublisher, EventTypes

logger = logging.getLogger(__name__)


class UserCRUD:
    """User database operations."""

    @staticmethod
    def create_user(
        db: Session,
        email: str,
        password: str,
        full_name: str,
        role: str = "customer",
    ) -> Optional[User]:
        """Create a new user."""
        try:
            user = User(
                email=email,
                hashed_password=hash_password(password),
                full_name=full_name,
                role=role,
                seller_status="approved" if role == "seller" else None,
            )
            db.add(user)
            db.flush()
            db.add(UserRole(user_id=user.id, role=role))
            db.commit()
            db.refresh(user)
            logger.info("Created user: %s", email)
            return user
        except Exception as e:
            db.rollback()
            logger.error("Failed to create user: %s", e)
            return None

    @staticmethod
    def get_user_by_email(db: Session, email: str) -> Optional[User]:
        """Get user by email."""
        return db.query(User).filter(User.email == email).first()

    @staticmethod
    def get_user_by_id(db: Session, user_id: int) -> Optional[User]:
        """Get user by ID."""
        return db.query(User).filter(User.id == user_id).first()

    @staticmethod
    def authenticate_user(db: Session, email: str, password: str) -> Optional[User]:
        """Authenticate user by email and password."""
        user = UserCRUD.get_user_by_email(db, email)
        if user and verify_password(password, user.hashed_password):
            return user
        return None

    @staticmethod
    def update_password(db: Session, user: User, password: str) -> Optional[User]:
        """Update a user's password."""
        try:
            user.hashed_password = hash_password(password)
            user.updated_at = utc_now()
            db.commit()
            db.refresh(user)
            return user
        except Exception as e:
            db.rollback()
            logger.error("Failed to update password: %s", e)
            return None

    @staticmethod
    def ensure_role(db: Session, user: User, role: str) -> None:
        """Ensure a user has a role membership."""
        exists = (
            db.query(UserRole)
            .filter(UserRole.user_id == user.id, UserRole.role == role)
            .first()
        )
        if exists:
            return
        db.add(UserRole(user_id=user.id, role=role))

    @staticmethod
    def update_profile(
        db: Session,
        user: User,
        *,
        full_name: Optional[str] = None,
        phone_number: Optional[str] = None,
    ) -> Optional[User]:
        """Update editable profile fields for an existing user."""
        try:
            if full_name is not None:
                user.full_name = full_name
            if phone_number is not None:
                user.phone_number = phone_number

            db.commit()
            db.refresh(user)
            logger.info("Updated profile for user %s", user.email)
            return user
        except Exception as e:
            db.rollback()
            logger.error("Failed to update user profile: %s", e)
            return None


class AddressCRUD:
    """Saved address database operations."""

    @staticmethod
    def list_addresses(db: Session, user_id: int) -> List[UserAddress]:
        """List a user's saved addresses with default first."""
        return (
            db.query(UserAddress)
            .filter(UserAddress.user_id == user_id)
            .order_by(UserAddress.is_default.desc(), UserAddress.updated_at.desc())
            .all()
        )

    @staticmethod
    def get_address(db: Session, address_id: int, user_id: int) -> Optional[UserAddress]:
        """Get a specific address owned by the user."""
        return (
            db.query(UserAddress)
            .filter(
                UserAddress.id == address_id,
                UserAddress.user_id == user_id,
            )
            .first()
        )

    @staticmethod
    def _apply_default_state(
        db: Session,
        user_id: int,
        *,
        make_default: bool,
        exclude_address_id: Optional[int] = None,
    ) -> None:
        """Ensure only one default address exists per user."""
        if not make_default:
            return

        query = db.query(UserAddress).filter(UserAddress.user_id == user_id)
        if exclude_address_id is not None:
            query = query.filter(UserAddress.id != exclude_address_id)

        query.update({"is_default": False}, synchronize_session=False)

    @staticmethod
    def create_address(
        db: Session,
        user_id: int,
        payload: dict[str, Any],
    ) -> Optional[UserAddress]:
        """Create a new saved address."""
        try:
            existing_addresses = AddressCRUD.list_addresses(db, user_id)
            make_default = bool(payload.get("is_default")) or not existing_addresses
            AddressCRUD._apply_default_state(db, user_id, make_default=make_default)

            address = UserAddress(
                user_id=user_id,
                label=payload["label"],
                recipient_name=payload["recipient_name"],
                line1=payload["line1"],
                line2=payload.get("line2"),
                city=payload["city"],
                state=payload["state"],
                postal_code=payload["postal_code"],
                country=payload["country"],
                phone_number=payload.get("phone_number"),
                is_default=make_default,
            )
            db.add(address)
            db.commit()
            db.refresh(address)
            logger.info("Created address %s for user %s", address.id, user_id)
            return address
        except Exception as e:
            db.rollback()
            logger.error("Failed to create user address: %s", e)
            return None

    @staticmethod
    def update_address(
        db: Session,
        address: UserAddress,
        payload: dict[str, Any],
    ) -> Optional[UserAddress]:
        """Update an existing saved address."""
        try:
            if "is_default" in payload and payload["is_default"]:
                AddressCRUD._apply_default_state(
                    db,
                    address.user_id,
                    make_default=True,
                    exclude_address_id=address.id,
                )

            for field, value in payload.items():
                setattr(address, field, value)

            db.commit()
            db.refresh(address)
            logger.info("Updated address %s for user %s", address.id, address.user_id)
            return address
        except Exception as e:
            db.rollback()
            logger.error("Failed to update user address: %s", e)
            return None

    @staticmethod
    def delete_address(db: Session, address: UserAddress) -> bool:
        """Delete a saved address and keep a default if any remain."""
        try:
            user_id = address.user_id
            was_default = address.is_default
            db.delete(address)
            db.flush()

            if was_default:
                next_address = (
                    db.query(UserAddress)
                    .filter(UserAddress.user_id == user_id)
                    .order_by(UserAddress.updated_at.desc())
                    .first()
                )
                if next_address:
                    next_address.is_default = True

            db.commit()
            logger.info("Deleted address %s for user %s", address.id, user_id)
            return True
        except Exception as e:
            db.rollback()
            logger.error("Failed to delete user address: %s", e)
            return False


class ProductCRUD:
    """Product database operations."""

    @staticmethod
    def create_product(
        db: Session,
        seller_id: int,
        name: str,
        description: str,
        price: float,
        category_id: int,
        stock: int = 0,
        image_urls: Optional[str] = None,
    ) -> Optional[Product]:
        """Create a new product."""
        try:
            product = Product(
                seller_id=seller_id,
                name=name,
                description=description,
                price=price,
                category_id=category_id,
                stock=stock,
                image_urls=image_urls,
            )
            db.add(product)
            db.commit()
            db.refresh(product)
            logger.info("Created product: %s (ID: %s)", name, product.id)
            
            # Emit event for AI-driven SEO automation
            publisher = EventPublisher(db)
            publisher.publish(EventTypes.PRODUCT_CREATED, {"product_id": product.id, "name": product.name})
            
            return product
        except Exception as e:
            db.rollback()
            logger.error("Failed to create product: %s", e)
            return None

    @staticmethod
    def get_product(db: Session, product_id: int) -> Optional[Product]:
        """Get product by ID."""
        return db.query(Product).filter(Product.id == product_id).first()

    @staticmethod
    def list_products(
        db: Session,
        skip: int = 0,
        limit: int = 10,
        seller_id: Optional[int] = None,
    ) -> List[Product]:
        """List products with optional filtering."""
        query = db.query(Product).filter(Product.is_active.is_(True))
        if seller_id:
            query = query.filter(Product.seller_id == seller_id)
        return query.offset(skip).limit(limit).all()

    @staticmethod
    def update_product_vector_id(
        db: Session,
        product_id: int,
        vector_id: str,
    ) -> bool:
        """Update product vector_id after embedding."""
        try:
            product = ProductCRUD.get_product(db, product_id)
            if product:
                product.vector_id = vector_id
                db.commit()
                logger.info("Updated product %s vector_id", product_id)
                return True
            return False
        except Exception as e:
            db.rollback()
            logger.error("Failed to update vector_id: %s", e)
            return False


class OrderCRUD:
    """Order database operations."""

    @staticmethod
    def create_order(
        db: Session,
        customer_id: int | None,
        items: List[dict],
        checkout_details: Optional[dict[str, Any]] = None,
    ) -> Optional[Order]:
        """Create an order with items."""
        try:
            total_amount = 0.0
            checkout_details = checkout_details or {}
            order = Order(
                customer_id=customer_id,
                total_amount=0.0,
                status="pending",
                contact_email=checkout_details.get("contact_email"),
                shipping_first_name=checkout_details.get("shipping_first_name"),
                shipping_last_name=checkout_details.get("shipping_last_name"),
                shipping_address=checkout_details.get("shipping_address"),
                shipping_address_line2=checkout_details.get("shipping_address_line2"),
                shipping_city=checkout_details.get("shipping_city"),
                shipping_state=checkout_details.get("shipping_state"),
                shipping_postal_code=checkout_details.get("shipping_postal_code"),
                shipping_country=checkout_details.get("shipping_country"),
                shipping_phone_number=checkout_details.get("shipping_phone_number"),
                shipping_method=checkout_details.get("shipping_method"),
                guest_tracking_token_hash=checkout_details.get("guest_tracking_token_hash"),
                guest_tracking_expires_at=checkout_details.get("guest_tracking_expires_at"),
            )
            db.add(order)
            db.flush()

            for item in items:
                product_id = item["product_id"]
                quantity = item["quantity"]
                
                product = ProductCRUD.get_product(db, product_id)
                if not product:
                    raise ValueError(f"Product {product_id} not found")
                
                if product.stock < quantity:
                    raise ValueError(f"Insufficient stock for product {product_id}")

                order_item = OrderItem(
                    order_id=order.id,
                    product_id=product_id,
                    seller_id=product.seller_id,
                    product_name_snapshot=product.name,
                    product_image_url_snapshot=product.image_urls,
                    quantity=quantity,
                    unit_price=product.price,
                    status="pending",
                )
                db.add(order_item)
                total_amount += float(product.price) * quantity
                
                # Create a temporary inventory reservation (valid for 30 minutes)
                reservation = InventoryReservation(
                    product_id=product_id,
                    order_id=order.id,
                    session_id=checkout_details.get("session_id", "web"),
                    quantity=quantity,
                    status="reserved",
                    expires_at=utc_now() + timedelta(minutes=30)
                )
                db.add(reservation)

            order.total_amount = total_amount
            db.commit()
            db.refresh(order)
            logger.info("Created order %s with %s items", order.id, len(items))
            return order
        except Exception as e:
            db.rollback()
            logger.error("Failed to create order: %s", e)
            return None

    @staticmethod
    def list_order_items_for_seller(db: Session, seller_id: int) -> List[OrderItem]:
        """List fulfillment-scoped order items for a seller."""
        return (
            db.query(OrderItem)
            .filter(OrderItem.seller_id == seller_id)
            .order_by(OrderItem.created_at.desc(), OrderItem.id.desc())
            .all()
        )

    @staticmethod
    def get_order(db: Session, order_id: int) -> Optional[Order]:
        """Get order by ID."""
        return db.query(Order).filter(Order.id == order_id).first()

    @staticmethod
    def update_order_status(
        db: Session,
        order_id: int,
        status: str,
        payment_intent_id: Optional[str] = None,
    ) -> bool:
        """Update order status."""
        try:
            order = OrderCRUD.get_order(db, order_id)
            if order:
                order.status = status
                if payment_intent_id:
                    order.stripe_payment_intent_id = payment_intent_id
                db.commit()
                logger.info("Updated order %s status to %s", order_id, status)
                return True
            return False
        except Exception as e:
            db.rollback()
            logger.error("Failed to update order status: %s", e)
            return False
