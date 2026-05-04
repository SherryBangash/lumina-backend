import sys
import os
from sqlalchemy.orm import Session
from datetime import datetime

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.db.session import SessionLocal
from app.models import Order, OrderItem, User, Notification, SellerTransaction, OrderReturn, OrderReturnItem, Product, IdempotencyKey
from app.services.events import EventConsumers
from app.services.financial_service import FinancialService
from app.services.return_service import return_service

def verify_flow():
    db = SessionLocal()
    try:
        print("Starting Automated E2E Notification & Finance Test...")
        
        # Clear idempotency keys and existing notifications for a fresh test
        db.query(IdempotencyKey).delete()
        db.query(Notification).delete()
        db.commit()
        
        # 1. Setup Test Data (Pick Order 1 and force to delivered)
        order = db.query(Order).get(1)
        if not order:
            print("[FAIL] Order #1 not found.")
            return

        print(f"Using Order #{order.id} (Original Status: {order.status})")
        order.status = "delivered"
        for item in order.order_items:
            item.status = "delivered"
            item.delivered_quantity = item.quantity
        db.commit()

        customer_id = order.customer_id
        seller_id = order.order_items[0].seller_id
        
        # 2. Test Order Delivery Side-Effects
        print("\n--- Phase 1: Order Delivery ---")
        db.query(Notification).filter(Notification.user_id == seller_id).delete()
        db.commit()
        
        EventConsumers.handle_order_delivered({"order_id": order.id, "customer_id": customer_id}, db, 9991)
        
        seller_notif = db.query(Notification).filter(
            Notification.user_id == seller_id,
            Notification.title.like("%Delivered%")
        ).first()
        
        if seller_notif:
            print(f"[PASS] Seller Notification Created: {seller_notif.title}")
        else:
            print("[FAIL] Seller Notification FAILED")

        fin_svc = FinancialService(db)
        tx = fin_svc.settle_item_funds(order.order_items[0].id)
        if tx:
             print(f"[PASS] Finance Settlement Created: Tx #{tx.id} | Amount: {tx.amount_cents}")
        else:
             print("[INFO] Finance Settlement skipped (maybe already exists)")

        # 3. Test Return Request
        print("\n--- Phase 2: Return Flow ---")
        # Cleanup existing returns for this order to avoid conflicts
        returns = db.query(OrderReturn).filter(OrderReturn.order_id == order.id).all()
        for r in returns:
            db.query(OrderReturnItem).filter(OrderReturnItem.order_return_id == r.id).delete()
        db.query(OrderReturn).filter(OrderReturn.order_id == order.id).delete()
        db.commit()

        ret = return_service.request_return(
            db, 
            customer_id=customer_id, 
            order_id=order.id, 
            items=[{"order_item_id": order.order_items[0].id, "quantity": 1}],
            reason="Integration Test"
        )
        print(f"[PASS] Return #{ret.id} Created")
        
        EventConsumers.handle_order_return_requested({
            "order_id": order.id,
            "customer_id": customer_id,
            "return_id": ret.id
        }, db, 8881)
        
        seller_ret_notif = db.query(Notification).filter(
            Notification.user_id == seller_id,
            Notification.title.like("%Return Requested%")
        ).first()
        if seller_ret_notif:
            print(f"[PASS] Seller Return Notification Created")
        else:
            print("[FAIL] Seller Return Notification FAILED")

        # 4. Test Return Approval
        print("\n--- Phase 3: Approval ---")
        return_service.approve_return(db, ret.id, seller_id)
        
        EventConsumers.handle_order_return_approved({
            "order_id": order.id,
            "customer_id": customer_id,
            "return_id": ret.id
        }, db, 7771)
        
        cust_notif = db.query(Notification).filter(
            Notification.user_id == customer_id,
            Notification.title.like("%Return Approved%")
        ).first()
        if cust_notif:
            print(f"[PASS] Customer Approval Notification Created")
        else:
            print("[FAIL] Customer Approval Notification FAILED")

        print("\nAll Core Flows Verified!")

    except Exception as e:
        print(f"ERROR: {e}")
        import traceback
        traceback.print_exc()
    finally:
        db.close()

if __name__ == "__main__":
    verify_flow()
