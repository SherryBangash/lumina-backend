"""
Search Event Consumer — Phase 1 (Fixed)
Consumes product Kafka events and syncs BOTH ElasticSearch + Weaviate indexes.
"""
import json
import logging
import asyncio
from aiokafka import AIOKafkaConsumer

from app.core.config import settings
from app.db.session import SessionLocal
from app.models import Product

logger = logging.getLogger(__name__)


class SearchEventConsumer:
    """Consumes product events from Kafka and syncs the hybrid search index (ES + Weaviate)."""

    def __init__(self):
        self.consumer = None
        # Subscribe to all product lifecycle events
        self.topics = [
            f"{settings.kafka_topic_prefix}product_created",
            f"{settings.kafka_topic_prefix}product_updated",
            f"{settings.kafka_topic_prefix}product_moderated",
        ]

    async def start(self):
        self.consumer = AIOKafkaConsumer(
            *self.topics,
            bootstrap_servers=settings.kafka_bootstrap_servers,
            group_id="search_index_sync_group",
            value_deserializer=lambda v: json.loads(v.decode("utf-8")),
            auto_offset_reset="earliest",
        )
        try:
            await self.consumer.start()
            logger.info(f"Search Event Consumer started on topics: {self.topics}")
            async for msg in self.consumer:
                await self._process_message(msg)
        finally:
            if self.consumer:
                await self.consumer.stop()
                logger.info("Search Event Consumer stopped.")

    async def _process_message(self, msg):
        topic = msg.topic
        payload = msg.value
        product_id = payload.get("product_id")

        if not product_id:
            logger.warning(f"Search Consumer: No product_id in payload for topic {topic}")
            return

        logger.info(f"Search Consumer: Syncing product {product_id} from event {topic}")

        with SessionLocal() as db:
            product = db.query(Product).filter(Product.id == product_id).first()
            if not product:
                logger.warning(f"Search Consumer: Product {product_id} not found in DB — skipping.")
                return

            # Use HybridSearchService to index into BOTH ElasticSearch + Weaviate
            from app.services.hybrid_search_service import HybridSearchService
            svc = HybridSearchService(db)
            svc.index_product(product)
            logger.info(f"Search Consumer: Product {product_id} synced to ES + Weaviate.")


async def run_search_consumer():
    """Background task wrapper with auto-restart on failure."""
    if not settings.enable_kafka:
        logger.info("Kafka is disabled via config. Search Consumer will not start.")
        return

    while True:
        consumer = SearchEventConsumer()
        try:
            await consumer.start()
        except Exception as e:
            logger.error(f"Search Consumer crashed: {e}. Restarting in 10s...")
            await asyncio.sleep(10)


if __name__ == "__main__":
    asyncio.run(run_search_consumer())
