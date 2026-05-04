import os
import sys
import time

CURRENT_DIR = os.path.dirname(__file__)
BACKEND_ROOT = os.path.abspath(os.path.join(CURRENT_DIR, ".."))
sys.path.append(BACKEND_ROOT)

from app.db.session import SessionLocal
from app.models import User
from app.services.concierge_service import ConciergeService

print("--- Starting Real DB Test ---")
db = SessionLocal()
try:
    user = db.query(User).filter(User.email == "customer1@example.com").first()
    if not user:
        print("User 'customer1@example.com' not found. Trying any user...")
        user = db.query(User).first()
        if not user:
            print("No users in DB.")
            sys.exit(1)

    print(f"Using user: {user.email} (ID: {user.id})")
    service = ConciergeService(db)

    start_time = time.time()
    print("Processing message: 'Find black sneakers under $120'...")
    response = service.process_message(user_id=user.id, message="Find black sneakers under $120")
    end_time = time.time()

    print(f"DONE in {end_time - start_time:.4f} seconds")
    print("--- Response ---")
    print(f"Action: {response.action}")
    print(f"Assistant Message: {response.assistant_message}")
    print(f"Suggested Products: {len(response.suggested_products)}")
    print(f"Confidence: {response.confidence_score}")
    print(f"Validation: {response.validation.status}")

except Exception as exc:
    print(f"CRITICAL ERROR: {exc}")
    import traceback

    traceback.print_exc()
finally:
    db.close()
