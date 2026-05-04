from enum import Enum
from typing import Set, Dict

class OrderState(str, Enum):
    """Order lifecycle states as per Phase 0 requirements."""
    DRAFT = "draft"
    RESERVED = "reserved"
    PENDING_PAYMENT = "pending_payment"
    PAID = "paid"
    CONFIRMED = "confirmed"
    PACKED = "packed"
    SHIPPED = "shipped"
    DELIVERED = "delivered"
    CANCELLED = "cancelled"
    REFUNDED = "refunded"
    PARTIALLY_REFUNDED = "partially_refunded"

class PaymentState(str, Enum):
    """Payment status lifecycle as per Phase 0 requirements."""
    PENDING = "pending"
    PROCESSING = "processing"
    SUCCESS = "success"
    FAILED = "failed"
    REFUNDED = "refunded"

class OrderStateMachine:
    VALID_TRANSITIONS: Dict[OrderState, Set[OrderState]] = {
        OrderState.DRAFT: {OrderState.RESERVED, OrderState.CANCELLED},
        OrderState.RESERVED: {OrderState.PENDING_PAYMENT, OrderState.CANCELLED, OrderState.DRAFT},
        OrderState.PENDING_PAYMENT: {OrderState.PAID, OrderState.CANCELLED, OrderState.RESERVED},
        OrderState.PAID: {OrderState.CONFIRMED, OrderState.REFUNDED},
        OrderState.CONFIRMED: {OrderState.PACKED, OrderState.CANCELLED, OrderState.REFUNDED},
        OrderState.PACKED: {OrderState.SHIPPED, OrderState.CANCELLED, OrderState.REFUNDED},
        OrderState.SHIPPED: {OrderState.DELIVERED, OrderState.REFUNDED, OrderState.PARTIALLY_REFUNDED},
        OrderState.DELIVERED: {OrderState.REFUNDED, OrderState.PARTIALLY_REFUNDED},
        OrderState.PARTIALLY_REFUNDED: {OrderState.REFUNDED},
        OrderState.CANCELLED: set(),
        OrderState.REFUNDED: set(),
    }

    @classmethod
    def can_transition(cls, current_state: OrderState, next_state: OrderState) -> bool:
        if current_state == next_state:
            return True
        if current_state not in cls.VALID_TRANSITIONS:
            return False
        return next_state in cls.VALID_TRANSITIONS[current_state]

    @classmethod
    def transition(cls, current_state: str, next_state: str) -> str:
        try:
            current_enum = OrderState(current_state)
            next_enum = OrderState(next_state)
        except ValueError:
            # Fallback for dynamic strings if needed, but we should enforce enums
            raise ValueError(f"Invalid state: {current_state} or {next_state}")
        
        if not cls.can_transition(current_enum, next_enum):
            raise ValueError(f"Invalid order state transition from {current_enum} to {next_enum}")
        return next_enum.value

class PaymentStateMachine:
    VALID_TRANSITIONS: Dict[PaymentState, Set[PaymentState]] = {
        PaymentState.PENDING: {PaymentState.PROCESSING, PaymentState.SUCCESS, PaymentState.FAILED},
        PaymentState.PROCESSING: {PaymentState.SUCCESS, PaymentState.FAILED},
        PaymentState.SUCCESS: {PaymentState.REFUNDED},
        PaymentState.FAILED: {PaymentState.PENDING}, # Re-try
        PaymentState.REFUNDED: set(),
    }

    @classmethod
    def can_transition(cls, current_state: PaymentState, next_state: PaymentState) -> bool:
        if current_state == next_state:
            return True
        if current_state not in cls.VALID_TRANSITIONS:
            return False
        return next_state in cls.VALID_TRANSITIONS[current_state]

    @classmethod
    def transition(cls, current_state: str, next_state: str) -> str:
        try:
            current_enum = PaymentState(current_state)
            next_enum = PaymentState(next_state)
        except ValueError:
            raise ValueError(f"Invalid status: {current_state} or {next_state}")
        
        if not cls.can_transition(current_enum, next_enum):
            raise ValueError(f"Invalid payment status transition from {current_enum} to {next_enum}")
        return next_enum.value
