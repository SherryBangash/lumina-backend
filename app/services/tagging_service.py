"""Autonomous Semantic Tagging Service — Phase 3: AI-Driven Metadata Enrichment."""
import logging
import re
from typing import List, Optional
import httpx
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import Product

logger = logging.getLogger(__name__)

class TaggingService:
    """Enriches products with semantic tags using local LLM or Lite heuristics."""

    def __init__(self, db: Session):
        self.db = db
        self.ollama_url = f"{settings.ollama_url}/api/generate"

    def generate_product_tags(self, product_id: int) -> List[str]:
        """Orchestrates tagging for a product, with Adaptive Lite fallback."""
        product = self.db.get(Product, product_id)
        if not product or not product.is_active:
            return []

        tags = []
        source = "FALLBACK"
        
        try:
            # 1. Attempt AI-Tagging (Ollama)
            tags = self._get_ai_tags(product.name, product.description)
            if tags:
                source = "AI"
                logger.info(f"AI Tagging success for product {product_id}: {tags}")
            else:
                raise Exception("Empty AI response")
        except Exception as e:
            logger.warning(f"AI Tagging failed for product {product_id}, falling back to Lite mode: {e}")
            # 2. Fallback to Lite Tagging
            tags = self._get_lite_tags(product.name, product.description)
            source = "FALLBACK"

        # Update core database with source tracking
        product.tags = ",".join(tags)
        product.tag_source = source
        self.db.flush()

        
        return tags

    def re_process_fallback_tags(self, limit: int = 10) -> int:
        """Adaptive Discovery: Re-run AI tagging for products that used fallback."""
        products = self.db.query(Product).filter(
            Product.tag_source == "FALLBACK",
            Product.is_active == True
        ).limit(limit).all()
        
        count = 0
        for product in products:
            tags = self.generate_product_tags(product.id)
            if tags: count += 1
            
        return count

    def _get_ai_tags(self, name: str, description: str) -> List[str]:
        """Calls local Ollama instance for semantic tags."""
        prompt = (
            f"Given the product name '{name}' and description '{description}', "
            "generate exactly 5 semantic tags (keywords) that categorize this item. "
            "Respond ONLY with a comma-separated list of tags."
        )
        
        try:
            with httpx.Client(timeout=10.0) as client:
                response = client.post(
                    self.ollama_url,
                    json={
                        "model": settings.ollama_model_name,
                        "prompt": prompt,
                        "stream": False
                    }
                )
                if response.status_code == 200:
                    text = response.json().get("response", "")
                    # Extract tags (comma separated)
                    tags = [t.strip().lower() for t in text.split(",") if t.strip()]
                    return tags[:7]
        except Exception:
            return []
        
        return []

    def _get_lite_tags(self, name: str, description: str) -> List[str]:
        """Deterministic keyword extraction for when AI is unavailable."""
        combined = f"{name} {description}".lower()
        # Common eCommerce categories/attributes for Lumina
        vocabulary = [
            "electronics", "tech", "wireless", "portable", "premium", "luxury",
            "activewear", "fitness", "home", "kitchen", "office", "gaming",
            "sustainable", "organic", "fashion", "accessories", "sleek", "modern"
        ]
        
        found = []
        for word in vocabulary:
            if re.search(rf"\b{word}\b", combined):
                found.append(word)
        
        # Add a few high-frequency nouns as tags
        tokens = re.findall(r"\b\w{4,}\b", combined)
        # Simple frequency-like addition
        for token in tokens:
            if token not in found and len(found) < 5:
                # Basic exclusion list could go here
                found.append(token)
                
        return sorted(list(set(found)))[:5]
