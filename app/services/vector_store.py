"""Vector database abstraction using Weaviate."""
import json
import logging
from typing import Any, Dict, List, Optional

from weaviate import Client
from weaviate.util import generate_uuid5

from app.core.config import settings

logger = logging.getLogger(__name__)


class WeaviateVectorStore:
    """Adapter for Weaviate vector database."""

    def __init__(self):
        """Initialize Weaviate client."""
        # Add timeout to prevent hangs if Weaviate is unreachable
        self.client = Client(
            settings.weaviate_url,
            timeout_config=(2, 5) # (connect, read)
        )
        self.index_name = settings.weaviate_index_name
        self._ensure_schema()

    def _ensure_schema(self):
        """Ensure the Product schema exists in Weaviate."""
        try:
            if self.client.schema.get(self.index_name):
                logger.info("Weaviate schema '%s' already exists", self.index_name)
                return
        except Exception:
            pass

        # Create schema
        class_obj = {
            "class": self.index_name,
            "description": "Product embeddings for semantic search",
            "properties": [
                {
                    "name": "product_id",
                    "description": "PostgreSQL product ID",
                    "dataType": ["int"],
                },
                {
                    "name": "name",
                    "description": "Product name",
                    "dataType": ["text"],
                },
                {
                    "name": "description",
                    "description": "Product description",
                    "dataType": ["text"],
                },
                {
                    "name": "price_cents",
                    "description": "Price in cents",
                    "dataType": ["int"],
                },
            ],
        }

        try:
            self.client.schema.create_class(class_obj)
            logger.info("Created Weaviate schema '%s'", self.index_name)
        except Exception as e:
            logger.error("Failed to create Weaviate schema: %s", e)

    def upsert(
        self,
        product_id: int,
        vector_id: str,
        name: str,
        description: str,
        price_cents: int,
        embedding: List[float],
    ) -> bool:
        """Upsert a product vector to Weaviate."""
        try:
            data_obj = {
                "product_id": product_id,
                "name": name,
                "description": description,
                "price_cents": price_cents,
            }

            # Use deterministic UUID based on product_id
            uuid = generate_uuid5(vector_id)

            self.client.data_object.create(
                data_object=data_obj,
                class_name=self.index_name,
                vector=embedding,
                uuid=uuid,
            )

            logger.info("Upserted product %s to Weaviate", product_id)
            return True
        except Exception as e:
            logger.error("Failed to upsert product %s: %s", product_id, e)
            return False

    def search(
        self,
        embedding: List[float],
        limit: int = 10,
    ) -> List[Dict[str, Any]]:
        """Search for similar products using embedding."""
        try:
            query = (
                self.client.query.get(self.index_name, ["product_id", "name", "description", "price_cents", "_additional {distance}"])
                .with_near_vector({"vector": embedding})
                .with_limit(limit)
                .do()
            )

            results = query.get("data", {}).get("Get", {}).get(self.index_name, [])
            logger.info("Search found %s results", len(results))
            return results
        except Exception as e:
            logger.error("Search failed: %s", e)
            return []

    def search_similar(
        self,
        vector_id: str,
        limit: int = 5,
    ) -> List[Dict[str, Any]]:
        """Find products similar to an existing object (vector_id)."""
        try:
            uuid = generate_uuid5(vector_id)
            query = (
                self.client.query.get(self.index_name, ["product_id", "name", "description", "price_cents", "_additional {distance}"])
                .with_near_object({"id": uuid})
                .with_limit(limit + 1) # +1 to skip self
                .do()
            )
            
            # Filter out the source product (distance 0 or same ID)
            results = query.get("data", {}).get("Get", {}).get(self.index_name, [])
            filtered = [r for r in results if r["_additional"]["distance"] > 0]
            
            return filtered[:limit]
        except Exception as e:
            logger.error(f"Similar search failed for {vector_id}: {e}")
            return []

    def delete(self, vector_id: str) -> bool:
        """Delete a product vector from Weaviate."""
        try:
            uuid = generate_uuid5(vector_id)
            self.client.data_object.delete(uuid, self.index_name)
            logger.info("Deleted vector %s from Weaviate", vector_id)
            return True
        except Exception as e:
            logger.error("Failed to delete vector %s: %s", vector_id, e)
            return False


# Global instance
_vector_store: Optional[WeaviateVectorStore] = None


def get_vector_store() -> WeaviateVectorStore:
    """Get or create global vector store instance."""
    global _vector_store
    if _vector_store is None:
        _vector_store = WeaviateVectorStore()
    return _vector_store
