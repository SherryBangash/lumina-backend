"""AI engine for embeddings generation and search orchestration."""
import logging
from typing import List, Optional

from app.core.config import settings
from app.services.embeddings import get_embeddings_service
from app.services.vector_store import get_vector_store

logger = logging.getLogger(__name__)


class AIEngine:
    """Main AI orchestration engine."""

    def __init__(self):
        """Initialize AI engine with embeddings and vector store."""
        self.embeddings_service = get_embeddings_service()
        self.vector_store = get_vector_store()
        logger.info("AI engine initialized")

    def embed_product(self, product_id: int, name: str, description: str, price_cents: int) -> Optional[str]:
        """Generate embedding for a product and store it in Weaviate."""
        try:
            # Combine name and description for better embedding context
            text = f"{name}. {description}"
            embedding = self.embeddings_service.embed_text(text)

            # Create deterministic vector_id from product_id
            vector_id = f"product_{product_id}"

            # Upsert to Weaviate
            success = self.vector_store.upsert(
                product_id=product_id,
                vector_id=vector_id,
                name=name,
                description=description,
                price_cents=price_cents,
                embedding=embedding,
            )

            if success:
                logger.info("Generated and stored embedding for product %s", product_id)
                return vector_id
            else:
                logger.error("Failed to store embedding for product %s", product_id)
                return None
        except Exception as e:
            logger.error("Failed to embed product %s: %s", product_id, e)
            return None

    def search_products(self, query: str, limit: int = 10) -> List[dict]:
        """Search for products using natural language query."""
        try:
            # Convert query to embedding
            embedding = self.embeddings_service.embed_text(query)

            # Search Weaviate
            results = self.vector_store.search(embedding, limit=limit)

            logger.info("Search query '%s' returned %s results", query, len(results))
            return results
        except Exception as e:
            logger.error("Search failed for query '%s': %s", query, e)
            return []

    def get_similar_products(self, product_id: int, limit: int = 5) -> List[dict]:
        """Discovery Phase 3: Find products semantically similar to a specific ID."""
        try:
            vector_id = f"product_{product_id}"
            # We use nearObject to find items similar to the given vector_id
            results = self.vector_store.search_similar(vector_id, limit=limit)
            return results
        except Exception as e:
            logger.error(f"Failed to find similar products for {product_id}: {e}")
            return []

    def delete_product_embedding(self, product_id: int) -> bool:
        """Delete product embedding from Weaviate."""
        try:
            vector_id = f"product_{product_id}"
            success = self.vector_store.delete(vector_id)
            if success:
                logger.info("Deleted embedding for product %s", product_id)
            return success
        except Exception as e:
            logger.error("Failed to delete embedding for product %s: %s", product_id, e)
            return False


# Global instance
_ai_engine: Optional[AIEngine] = None


def get_ai_engine() -> AIEngine:
    """Get or create global AI engine instance."""
    global _ai_engine
    if _ai_engine is None:
        _ai_engine = AIEngine()
    return _ai_engine
