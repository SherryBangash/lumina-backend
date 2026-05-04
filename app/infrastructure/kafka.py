import json
import logging
from typing import Any, Dict
from aiokafka import AIOKafkaProducer
from app.core.config import settings

logger = logging.getLogger(__name__)

class KafkaProducerManager:
    _instance: "KafkaProducerManager" = None
    _producer: AIOKafkaProducer = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super(KafkaProducerManager, cls).__new__(cls)
        return cls._instance

    async def start(self):
        if not settings.enable_kafka:
            logger.info("Kafka is disabled via config. Skipping producer start.")
            return

        if self._producer is None:
            self._producer = AIOKafkaProducer(
                bootstrap_servers=settings.kafka_bootstrap_servers,
                value_serializer=lambda v: json.dumps(v, default=str).encode("utf-8")
            )
            try:
                await self._producer.start()
                logger.info("Kafka Producer started successfully")
            except Exception as e:
                logger.error(f"Failed to start Kafka Producer: {e}")
                self._producer = None

    async def stop(self):
        if self._producer:
            await self._producer.stop()
            self._producer = None
            logger.info("Kafka Producer stopped")

    async def send_event(self, topic: str, key: str, value: Dict[str, Any]):
        if self._producer is None:
            await self.start()
        
        if self._producer:
            full_topic = f"{settings.kafka_topic_prefix}{topic}"
            try:
                await self._producer.send_and_wait(full_topic, key=key.encode("utf-8"), value=value)
                logger.debug(f"Event sent to Kafka: {full_topic}")
            except Exception as e:
                logger.error(f"Failed to send event to Kafka: {e}")

producer_manager = KafkaProducerManager()
