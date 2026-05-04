"""Enterprise Event-Driven Architecture (Publisher and Dispatcher)."""
import json
import logging
from typing import Dict, Any, Callable
from sqlalchemy.orm import Session
from datetime import datetime

from app.models import OutboxEvent, User, Order
from app.utils.datetime import utc_now
from app.core.config import settings
from app.services.email_service import EmailService
from app.services.analytics_service import AnalyticsService
from app.services.seo_service import SEOService
from app.services.growth_service import GrowthService
from app.services.tagging_service import TaggingService
from app.infrastructure.kafka import producer_manager
import asyncio

logger = logging.getLogger(__name__)

# Core Event Constants
class EventTypes:
    ORDER_CREATED = "ORDER_CREATED"
    PAYMENT_SUCCESS = "PAYMENT_SUCCESS"
    PAYMENT_FAILED = "PAYMENT_FAILED"
    ORDER_CONFIRMED = "ORDER_CONFIRMED"
    ORDER_SHIPPED = "ORDER_SHIPPED"
    ORDER_DELIVERED = "ORDER_DELIVERED"
    ITEM_PARTIALLY_SHIPPED = "ITEM_PARTIALLY_SHIPPED"
    ITEM_SHIPPED = "ITEM_SHIPPED"
    ITEM_DELIVERED = "ITEM_DELIVERED"
    PRODUCT_CREATED = "PRODUCT_CREATED"
    PRODUCT_MODERATED = "PRODUCT_MODERATED"
    USER_ACTIVE = "USER_ACTIVE"
    SEGMENT_REASSIGNED = "SEGMENT_REASSIGNED"
    SYSTEM_TICK = "SYSTEM_TICK"
    
    ORDER_RETURN_REQUESTED = "ORDER_RETURN_REQUESTED"
    ORDER_RETURN_APPROVED = "ORDER_RETURN_APPROVED"
    ORDER_RETURN_REJECTED = "ORDER_RETURN_REJECTED"
    
    # Priority Mapping
    PRIORITIES = {
        ORDER_CREATED: 0,
        PAYMENT_SUCCESS: 0,
        ORDER_CONFIRMED: 0,
        ORDER_SHIPPED: 0,
        ITEM_SHIPPED: 0,
        # Others default to 1
    }


class EventPublisher:
    """Publishes events reliably using Outbox Pattern."""
    
    def __init__(self, db: Session):
        self.db = db

    def publish(self, event_type: str, payload: Dict[str, Any]):
        """Append event to Outbox within the current database transaction."""
        priority = EventTypes.PRIORITIES.get(event_type, 1)
        outbox_entry = OutboxEvent(
            event_type=event_type,
            payload=json.dumps(payload, default=str),
            is_published=False,
            status="pending",
            priority=priority,
            retry_count=0,
            created_at=utc_now()
        )
        self.db.add(outbox_entry)



class EventConsumers:
    """Handlers for specific domain events."""

    _CIRCUIT_BREAKERS: Dict[str, int] = {} # consumer -> failure_count

    @staticmethod
    def circuit_breaker(threshold: int = 5):
        """Decorator to prevent repeated calls to failing consumers."""
        def decorator(func: Callable):
            def wrapper(*args, **kwargs):
                consumer_name = func.__name__
                if EventConsumers._CIRCUIT_BREAKERS.get(consumer_name, 0) >= threshold:
                    logger.error(f"Circuit Breaker OPEN for {consumer_name}. Skipping.")
                    raise Exception(f"Circuit Breaker open for {consumer_name}")
                
                try:
                    result = func(*args, **kwargs)
                    EventConsumers._CIRCUIT_BREAKERS[consumer_name] = 0 # Reset
                    return result
                except Exception as e:
                    EventConsumers._CIRCUIT_BREAKERS[consumer_name] = \
                        EventConsumers._CIRCUIT_BREAKERS.get(consumer_name, 0) + 1
                    raise e
            return wrapper
        return decorator

    @staticmethod
    def _deduplicate(db: Session, event_id: int, consumer_name: str) -> bool:
        """Prevent double-processing if a worker retries a partially successful event."""
        from app.models import IdempotencyKey
        key = f"outbox_{event_id}_{consumer_name}"
        if db.query(IdempotencyKey).filter_by(key=key).first():
            logger.warning(f"Duplicate event detected: {key}. Skipping.")
            return False

        # IdempotencyKey is shared with request-level idempotency and requires
        # non-null request metadata fields. Persist deterministic placeholders
        # so outbox consumer deduplication remains schema-compatible.
        db.add(
            IdempotencyKey(
                key=key,
                path=f"/internal/outbox/{event_id}",
                method="SYSTEM",
                response_body='{"source":"outbox-consumer"}',
                response_status=200,
            )
        )
        db.flush()
        return True

    @staticmethod
    def _create_notification(db: Session, user_id: int, title: str, body: str, type_name: str, action_url: str = None):
        """Create a persistent notification and broadcast it via WS."""
        from app.models.system import Notification
        from app.services.websocket_manager import get_connection_manager
        import asyncio

        # 1. Persist to DB
        notification = Notification(
            user_id=user_id,
            title=title,
            content=body,
            type=type_name,
            is_read=False,
        )
        db.add(notification)
        db.commit()

        # 2. Broadcast
        manager = get_connection_manager()
        async def notify():
            await manager.broadcast_to_user(str(user_id), {
                "type": "notification",
                "data": {
                    "id": notification.id,
                    "title": title,
                    "body": body,
                    "level": "success" if type_name in ("order", "delivery") else "info",
                    "action_url": action_url
                }
            })
        
        try:
            try:
                loop = asyncio.get_running_loop()
                loop.create_task(notify())
            except RuntimeError:
                asyncio.run(notify())
        except Exception as e:
            logger.error(f"Failed to send WS notification: {e}")

    @staticmethod
    @circuit_breaker(threshold=3)
    def handle_order_created(payload: Dict[str, Any], db: Session, event_id: int):
        if not EventConsumers._deduplicate(db, event_id, "handle_order_created"): return
        
        logger.info(f"Consumer handling ORDER_CREATED for order {payload.get('order_id')}")

        # Send confirmation email, trigger analytics, etc.
        user_id = payload.get("customer_id")
        if user_id:
            user = db.query(User).filter(User.id == user_id).first()
            if user:
                email_svc = EmailService(db)
                email_svc.send_transactional_email(
                    template_name="order_confirmation",
                    user=user,
                    subject="Your Order is Confirmed!",
                    context={"order_id": payload.get("order_id"), "total": payload.get("total_cents", 0) / 100}
                )
        
        analytics_svc = AnalyticsService(db)
        analytics_svc.track_event(event_type="action_order_placed", user_id=user_id, metadata={"order_id": payload.get("order_id")})

        # Persistent Notification + WebSocket
        if user_id:
            EventConsumers._create_notification(
                db=db,
                user_id=user_id,
                title=f"Order #LUM-{payload.get('order_id')} Placed!",
                body="Your premium collection has entered processing. Our AI agents are orchestrating your shipment.",
                type_name="order",
                action_url="/orders"
            )

    @staticmethod
    @circuit_breaker(threshold=3)
    def handle_payment_success(payload: Dict[str, Any], db: Session, event_id: int):
        if not EventConsumers._deduplicate(db, event_id, "handle_payment_success"): return
        
        logger.info(f"Consumer handling PAYMENT_SUCCESS for order {payload.get('order_id')}")

        order_id = payload.get("order_id")
        payment_method = payload.get("payment_method")
        
        order = db.query(Order).get(order_id)
        if not order:
            logger.error(f"Order {order_id} not found in consumer.")
            return

        user_id = order.customer_id
        
        analytics_svc = AnalyticsService(db)
        analytics_svc.track_event(event_type="payment_collected", user_id=user_id, metadata={"order_id": order_id, "method": payment_method})
        
        # Notify Sellers (Moved from MultiPaymentService for atomicity)
        email_svc = EmailService(db)
        # Load order items if not already loaded
        sellers = {item.seller_id for item in order.order_items}
        for s_id in sellers:
            seller_total = sum(item.price_cents * item.quantity for item in order.order_items if item.seller_id == s_id)
            try:
                email_svc.send_seller_order_alert(s_id, order.id, seller_total)
                EventConsumers._create_notification(
                    db=db,
                    user_id=s_id,
                    title=f"New Order #{order.id} Paid!",
                    body=f"You have received a new order. Total to fulfill: Rs. {seller_total / 100:.2f}.",
                    type_name="seller_order",
                    action_url=f"/seller/orders"
                )
            except Exception as e:
                logger.error(f"Failed to send seller alert for seller {s_id}: {e}")
                # We don't raise here as it's a non-critical side effect per item, 
                # but in a stricter system we might.

        # Autonomous Growth: Mark for background sync
        if order.customer_id:
            user = db.query(User).get(order.customer_id)
            if user:
                user.needs_segmentation = True
                db.commit()
                logger.info(f"User {user.id} marked for background growth segmentation.")


    @staticmethod
    @circuit_breaker(threshold=3)
    def handle_payment_failed(payload: Dict[str, Any], db: Session, event_id: int):
        if not EventConsumers._deduplicate(db, event_id, "handle_payment_failed"): return
        
        logger.warning(f"Consumer handling PAYMENT_FAILED for order {payload.get('order_id')}")

        # Send an email alerting customer to retry
        order = db.query(Order).filter(Order.id == payload.get("order_id")).first()
        if order and order.customer_id:
            user = db.query(User).filter(User.id == order.customer_id).first()
            if user:
                email_svc = EmailService(db)
                email_svc.send_transactional_email(
                    template_name="payment_failed",
                    user=user,
                    subject="Payment Failed for Your Order",
                    context={"order_id": order.id, "reason": payload.get("reason", "Unknown")}
                )
                EventConsumers._create_notification(
                    db=db,
                    user_id=user.id,
                    title=f"Payment Failed for Order #{order.id}",
                    body=f"Unfortunately, your payment failed. Reason: {payload.get('reason', 'Unknown')}. Please try again.",
                    type_name="payment",
                    action_url=f"/orders"
                )
                
            # Notify Admins for high-level oversight
            admins = db.query(User).filter(User.role == "admin", User.is_active == True).all()
            for admin in admins:
                EventConsumers._create_notification(
                    db=db,
                    user_id=admin.id,
                    title="Critical Alert: Payment Failure",
                    body=f"Order #{order.id} payment has failed. Reason: {payload.get('reason', 'Unknown')}. Fraud review may be required.",
                    type_name="admin_alert",
                    action_url="/admin/orders"
                )

    @staticmethod
    @circuit_breaker(threshold=5)
    def handle_product_created(payload: Dict[str, Any], db: Session, event_id: int):
        if not EventConsumers._deduplicate(db, event_id, "handle_product_created"): return
        
        logger.info(f"Consumer handling PRODUCT_CREATED for product {payload.get('product_id')}")

        # AI-driven SEO automation: Global discovery ghostwriter
        product_id = payload.get("product_id")
        if product_id:
            seo_svc = SEOService(db)
            seo_svc.create_seo_metadata(product_id=product_id)
            
            tag_svc = TaggingService(db)
            tag_svc.generate_product_tags(product_id=product_id)

            # Notify Admins for moderation
            admins = db.query(User).filter(User.role == "admin", User.is_active == True).all()
            for admin in admins:
                EventConsumers._create_notification(
                    db=db,
                    user_id=admin.id,
                    title="New Product Needs Moderation",
                    body=f"Product #{product_id} has been created and requires AI sentiment audit.",
                    type_name="admin_alert",
                    action_url="/admin/products"
                )

    @staticmethod
    @circuit_breaker(threshold=5)
    def handle_segment_reassigned(payload: Dict[str, Any], db: Session, event_id: int):
        if not EventConsumers._deduplicate(db, event_id, "handle_segment_reassigned"): return
        
        user_id = payload.get("user_id")
        new_segment = payload.get("new_segment")
        logger.info(f"Consumer handling SEGMENT_REASSIGNED for user {user_id}: -> {new_segment}")

        
        user = db.query(User).filter(User.id == user_id).first()
        if not user: return
        
        email_svc = EmailService(db)
        if new_segment == "VIP":
            email_svc.send_transactional_email(
                template_name="vip_welcome",
                user=user,
                subject="Welcome to Lumina VIP!",
                context={"name": user.full_name}
            )
        elif new_segment == "CHURN_RISK":
            email_svc.send_transactional_email(
                template_name="win_back_offer",
                user=user,
                subject="We Miss You - Exclusive Discount Inside",
                context={"name": user.full_name, "discount": "20% OFF"}
            )



    @staticmethod
    def handle_order_shipped(payload: Dict[str, Any], db: Session, event_id: int):
        if not EventConsumers._deduplicate(db, event_id, "handle_order_shipped"): return
        
        order_id = payload.get("order_id")
        item_id = payload.get("item_id")
        logger.info(f"Logistics Simulator: Item {item_id} (Order {order_id}) is now in transit.")

        # Persistent Notification + WebSocket + Email
        user_id = payload.get("customer_id")
        if user_id:
            EventConsumers._create_notification(
                db=db,
                user_id=user_id,
                title="Dispatch Orchestrated!",
                body=f"Item in Order #LUM-{order_id} is now with our carrier partners.",
                type_name="shipping",
                action_url=f"/track-order?orderId={order_id}"
            )
            
            user = db.query(User).filter(User.id == user_id).first()
            if user:
                email_svc = EmailService(db)
                email_svc.send_shipping_update(user.id, order_id, f"LUM-TRACK-{order_id}")

        # Future: Trigger real carrier API pings here

    @staticmethod
    def handle_order_delivered(payload: Dict[str, Any], db: Session, event_id: int):
        if not EventConsumers._deduplicate(db, event_id, "handle_order_delivered"): return
        
        order_id = payload.get("order_id")
        item_id = payload.get("item_id")
        logger.info(f"Logistics Simulator: Item {item_id} (Order {order_id}) has been delivered.")

        # Persistent Notification + WebSocket + Email
        user_id = payload.get("customer_id")
        if user_id:
            EventConsumers._create_notification(
                db=db,
                user_id=user_id,
                title="Delivery Confirmed!",
                body=f"Item in Order #LUM-{order_id} has been successfully delivered.",
                type_name="delivery",
                action_url=f"/track-order?orderId={order_id}"
            )
            
            user = db.query(User).filter(User.id == user_id).first()
            if user:
                email_svc = EmailService(db)
                email_svc.send_transactional_email(
                    template_name="order_delivered",
                    user=user,
                    subject=f"Order #LUM-{order_id} Delivered",
                    context={"order_id": order_id}
                )

        # Notify Seller(s)
        order = db.query(Order).get(order_id)
        if order:
            sellers = {item.seller_id for item in order.order_items}
            for s_id in sellers:
                EventConsumers._create_notification(
                    db=db,
                    user_id=s_id,
                    title="Order Delivered & Funds Released!",
                    body=f"Your items in Order #{order_id} have been delivered. Funds are now available in your ledger.",
                    type_name="seller_order",
                    action_url="/seller/orders"
                )

    @staticmethod
    def handle_order_return_requested(payload: Dict[str, Any], db: Session, event_id: int):
        if not EventConsumers._deduplicate(db, event_id, "handle_order_return_requested"): return
        
        order_id = payload.get("order_id")
        customer_id = payload.get("customer_id")
        logger.info(f"Return requested for order {order_id}")

        # Notify Seller(s)
        order = db.query(Order).get(order_id)
        if order:
            sellers = {item.seller_id for item in order.order_items}
            for s_id in sellers:
                EventConsumers._create_notification(
                    db=db,
                    user_id=s_id,
                    title="Return Requested",
                    body=f"A customer has requested a return for items in Order #{order_id}.",
                    type_name="seller_order",
                    action_url="/seller/orders"
                )
            
            # Notify Admin
            admins = db.query(User).filter(User.role == "admin", User.is_active == True).all()
            for admin in admins:
                EventConsumers._create_notification(
                    db=db,
                    user_id=admin.id,
                    title="Return Oversight Required",
                    body=f"Return request pending for Order #{order_id}.",
                    type_name="admin_alert",
                    action_url="/admin/orders"
                )

    @staticmethod
    def handle_order_return_approved(payload: Dict[str, Any], db: Session, event_id: int):
        if not EventConsumers._deduplicate(db, event_id, "handle_order_return_approved"): return
        
        customer_id = payload.get("customer_id")
        order_id = payload.get("order_id")

        if customer_id:
            EventConsumers._create_notification(
                db=db,
                user_id=customer_id,
                title="Return Approved",
                body=f"Good news! Your return request for Order #{order_id} has been approved.",
                type_name="order",
                action_url="/orders"
            )

    @staticmethod
    def handle_order_return_rejected(payload: Dict[str, Any], db: Session, event_id: int):
        if not EventConsumers._deduplicate(db, event_id, "handle_order_return_rejected"): return
        
        customer_id = payload.get("customer_id")
        order_id = payload.get("order_id")

        if customer_id:
            EventConsumers._create_notification(
                db=db,
                user_id=customer_id,
                title="Return Request Update",
                body=f"Your return request for Order #{order_id} has been reviewed and rejected.",
                type_name="order",
                action_url="/orders"
            )

    @staticmethod
    def handle_product_moderated(payload: Dict[str, Any], db: Session, event_id: int):
        if not EventConsumers._deduplicate(db, event_id, "handle_product_moderated"): return
        
        seller_id = payload.get("seller_id")
        product_name = payload.get("product_name")
        is_active = payload.get("is_active")

        status_text = "Approved & Live" if is_active else "Rejected/Suspended"
        
        EventConsumers._create_notification(
            db=db,
            user_id=seller_id,
            title=f"Product Moderation: {status_text}",
            body=f"Your product '{product_name}' has been reviewed by our team and is now {status_text.lower()}.",
            type_name="seller_alert",
            action_url="/seller/products"
        )

    @staticmethod
    def handle_system_tick(payload: Dict[str, Any], db: Session, event_id: int):
        if not EventConsumers._deduplicate(db, event_id, "handle_system_tick"): return
        
        logger.info("OutboxProcessor executing SYSTEM_TICK: Running background jobs.")

        
        # 1. Growth Segmentation (Phase 2)
        from app.services.growth_service import GrowthService
        growth_svc = GrowthService(db)
        growth_svc.run_batch_segmentation(limit=100)
        
        # 2. Autonomous Logistics Discovery (Phase 4) - Only if Simulation is ON
        if settings.simulation_mode:
            from app.services.order_workflow import apply_order_item_transition, reconcile_order_status
            from app.models import OrderItem, Order
            from datetime import timedelta
            
            # Find items shipped > 30s ago (Phase 4 simulation: 30s = 3 days)
            transit_cutoff = utc_now() - timedelta(seconds=30)
            shipped_items = db.query(OrderItem).filter(
                OrderItem.status == "shipped",
                OrderItem.shipped_at < transit_cutoff
            ).all()
            
            for item in shipped_items:
                try:
                    apply_order_item_transition(item, next_status="delivered")
                    order = db.query(Order).get(item.order_id)
                    reconcile_order_status(order)
                    db.commit()
                    logger.info(f"Autonomous Logistics: Item {item.id} transitioned to DELIVERED automatically.")
                    
                    # Phase 5: Autonomous Financial Settlement
                    from app.services.financial_service import FinancialService
                    fin_svc = FinancialService(db)
                    fin_svc.settle_item_funds(item.id)
                except Exception as e:
                    logger.error(f"Failed to auto-deliver item {item.id}: {e}")
                    db.rollback()

        # 3. Inventory Reservation Expiry (Phase 4 Refinement)
        from app.models import InventoryReservation
        expired_count = db.query(InventoryReservation).filter(
            InventoryReservation.expires_at < utc_now()
        ).delete()
        if expired_count > 0:
            db.commit()
            logger.info(f"Background Maintenance: Cleaned up {expired_count} expired inventory reservations.")

        # 4. AI Replenishment Forecasting (Phase 6)
        from app.services.replenishment_service import ReplenishmentService
        # Run a sample forecast for items with low stock or high velocity
        # Future: Trigger notifications for sellers whose products are 'is_critical'
        replenish_svc = ReplenishmentService(db)
        logger.info("Background Maintenance: Running AI Replenishment Forecasting scan.")


# Dispatch map
DISPATCH_REGISTRY: Dict[str, Callable[[Dict[str, Any], Session], None]] = {
    EventTypes.ORDER_CREATED: EventConsumers.handle_order_created,
    EventTypes.PAYMENT_SUCCESS: EventConsumers.handle_payment_success,
    EventTypes.PAYMENT_FAILED: EventConsumers.handle_payment_failed,
    EventTypes.PRODUCT_CREATED: EventConsumers.handle_product_created,
    EventTypes.SEGMENT_REASSIGNED: EventConsumers.handle_segment_reassigned,
    EventTypes.ORDER_SHIPPED: EventConsumers.handle_order_shipped,
    EventTypes.ORDER_DELIVERED: EventConsumers.handle_order_delivered,
    EventTypes.SYSTEM_TICK: EventConsumers.handle_system_tick,
    EventTypes.ORDER_RETURN_REQUESTED: EventConsumers.handle_order_return_requested,
    EventTypes.ORDER_RETURN_APPROVED: EventConsumers.handle_order_return_approved,
    EventTypes.ORDER_RETURN_REJECTED: EventConsumers.handle_order_return_rejected,
    EventTypes.PRODUCT_MODERATED: EventConsumers.handle_product_moderated,
}

class OutboxProcessor:
    def __init__(self, db: Session):
        self.db = db

    async def process_pending_events(self, limit: int = 50, priority: int | None = None) -> int:
        """Fetch pending or stuck events and process them with retry logic."""
        import random
        from datetime import timedelta
        stuck_cutoff = utc_now() - timedelta(minutes=5)
        
        # Priority filter (Phase 3 Partitioning)
        filters = [
            OutboxEvent.is_published == False,
            (
                (OutboxEvent.status == "pending") | 
                ((OutboxEvent.status == "processing") & (OutboxEvent.last_attempted_at < stuck_cutoff))
            ),
            OutboxEvent.retry_count < 5
        ]
        if priority is not None:
            filters.append(OutboxEvent.priority == priority)

        events = (
            self.db.query(OutboxEvent)
            .filter(*filters)
            .order_by(OutboxEvent.priority.asc(), OutboxEvent.created_at.asc())
            .limit(limit)
            .with_for_update(skip_locked=True)
            .all()
        )
        
        processed_count = 0
        for event in events:
            # Exponential Backoff Check (Phase 3)
            # wait_time = 2 ^ retry_count + random_jitter
            if event.retry_count > 0:
                delay_sec = (2 ** event.retry_count) + random.uniform(0, 1)
                if event.last_attempted_at and utc_now() < (event.last_attempted_at + timedelta(seconds=delay_sec)):
                    continue # Not time yet
            processed_count += 1
            event.status = "processing"
            event.last_attempted_at = utc_now()
            self.db.flush() 
            
            try:
                payload = json.loads(event.payload)
                handler = DISPATCH_REGISTRY.get(event.event_type)
                
                if handler:
                    # PASS the event.id to the handler for consumer-side idempotency
                    handler(payload, self.db, event_id=event.id)
                else:
                    logger.warning(f"No consumer registered for event type: {event.event_type}")

                # Kafka Integration (Phase 1 Upgrade)
                topic = event.event_type.lower()
                await producer_manager.send_event(topic, key=str(event.id), value=payload)

                # Success
                event.is_published = True
                event.status = "published"
                event.published_at = utc_now()
                event.error_message = None
                self.db.commit()

            except Exception as e:
                logger.error(f"Failed to process outbox event {event.id}: {e}")
                self.db.rollback()
                
                failed_event = self.db.query(OutboxEvent).get(event.id)
                if not failed_event: continue
                
                failed_event.retry_count += 1
                failed_event.error_message = str(e)
                failed_event.status = "failed" if failed_event.retry_count >= 5 else "pending"
                self.db.commit()
                
        return processed_count


    def requeue_failed_events(self, event_ids: list[int] | None = None) -> int:
        """Manual Admin intervention: Re-queue failed events for another attempt."""
        query = self.db.query(OutboxEvent).filter(OutboxEvent.status == "failed")
        if event_ids:
            query = query.filter(OutboxEvent.id.in_(event_ids))
        
        events = query.all()
        for event in events:
            event.status = "pending"
            event.retry_count = 0 # Reset counter
            event.error_message = f"Manual re-queue at {utc_now()}"
            
        self.db.commit()
        return len(events)

    def cleanup_published_events(self, days: int = 7) -> int:
        """Maintenance: Delete events that have been successfully published to keep the table lean."""
        from datetime import timedelta
        cutoff = utc_now() - timedelta(days=days)
        
        deleted_count = self.db.query(OutboxEvent).filter(
            OutboxEvent.status == "published",
            OutboxEvent.published_at < cutoff
        ).delete()
        
        self.db.commit()
        return deleted_count


