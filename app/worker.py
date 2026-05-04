"""Standalone Outbox Worker Process. 

Designed for horizontal scaling — can be run in multiple instances 
on different nodes using SKIP LOCKED concurrency.
"""
import time
import signal
import logging
import sys
import os

# Add parent directory to path to allow absolute imports
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.db.session import SessionLocal
from app.services.events import OutboxProcessor

from app.core.config import settings

# Logging Configuration
logging.basicConfig(
    level=getattr(logging, settings.log_level),
    format='%(asctime)s [%(levelname)s] %(name)s: %(message)s',
    handlers=[logging.StreamHandler(sys.stdout)]
)
logger = logging.getLogger("outbox-worker")

class GracefulExit:
    def __init__(self):
        self.kill_now = False
        signal.signal(signal.SIGINT, self.exit_gracefully)
        signal.signal(signal.SIGTERM, self.exit_gracefully)

    def exit_gracefully(self, *args):
        logger.info("Termination signal received. Shutting down gracefully...")
        self.kill_now = True

def run_worker():
    exit_handler = GracefulExit()
    # Phase 3 Partitioning: Read priority from environment (None = All)
    priority_env = os.getenv("OUTBOX_PRIORITY")
    target_priority = int(priority_env) if priority_env is not None else None
    
    priority_label = f"Priority: {target_priority}" if target_priority is not None else "All Priorities"
    logger.info(f"Lumina Outbox Worker started ({priority_label}). Interval: {settings.outbox_polling_interval_seconds}s. Scanning...")
    
    while not exit_handler.kill_now:
        try:
            with SessionLocal() as db:
                # 1. Process Outbox Events (Events -> External Systems)
                processor = OutboxProcessor(db)
                processed_count = processor.process_pending_events(limit=50, priority=target_priority)
                
                # 2. Cleanup Expired Inventory Reservations
                from app.services.inventory_service import inventory_service
                inventory_service.release_expired_reservations(db)
                
                if processed_count > 0:
                    logger.info(f"Processed {processed_count} events.")
                    # If we found events, loop immediately without sleeping to clear the queue
                    continue
                
        except Exception as e:
            logger.error(f"Worker iteration failed: {e}")
            time.sleep(10) # Wait a bit longer on connection errors
        
        # Sleep if no events found
        time.sleep(settings.outbox_polling_interval_seconds)


    logger.info("Outbox Worker stopped.")

if __name__ == "__main__":
    run_worker()
