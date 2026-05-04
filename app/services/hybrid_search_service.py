"""
Enterprise Hybrid AI Search Engine — Phase 2
============================================
Pipeline:
  1. Redis cache check   → immediate return if hot query
  2. LLM Query Understanding → intent, entities, rewritten query
  3. Parallel retrieval:
       A. ElasticSearch  (keyword precision — brands, SKUs, exact names)
       B. Weaviate       (semantic recall — "gift for a gamer")
  4. Score fusion        → Reciprocal Rank Fusion (RRF)
  5. Engagement Rerank   → CTR + rating + stock boost
  6. Result hydration    → PostgreSQL full product data
  7. Cache write         → Store result in Redis for 5 min
"""

import hashlib
import json
import logging
import time
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import Product
from app.services.embeddings import get_embeddings_service

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# 1. ElasticSearch Client (with graceful fallback)
# ---------------------------------------------------------------------------

def _get_es_client():
    try:
        from elasticsearch import Elasticsearch
        client = Elasticsearch(settings.elasticsearch_url, request_timeout=3)
        return client
    except Exception as e:
        logger.warning(f"ElasticSearch unavailable: {e}")
        return None


def _ensure_es_index(es) -> bool:
    """Create the product index with proper mappings if it does not exist."""
    index = settings.elasticsearch_index
    try:
        if es.indices.exists(index=index):
            return True
        es.indices.create(
            index=index,
            settings={"number_of_shards": 1, "number_of_replicas": 0},
            mappings={
                "properties": {
                    "product_id":  {"type": "integer"},
                    "name":        {"type": "text", "analyzer": "standard", "boost": 3},
                    "description": {"type": "text", "analyzer": "standard"},
                    "category":    {"type": "keyword"},
                    "price_cents": {"type": "integer"},
                    "rating_avg":  {"type": "float"},
                    "stock":       {"type": "integer"},
                    "is_active":   {"type": "boolean"},
                    "tags":        {"type": "keyword"},
                }
            },
        )
        logger.info(f"Created ElasticSearch index: {index}")
        return True
    except Exception as e:
        logger.error(f"ES index creation failed: {e}")
        return False


def index_product_es(product: Product):
    """Index or update a single product in ElasticSearch."""
    es = _get_es_client()
    if not es:
        return
    try:
        _ensure_es_index(es)
        doc = {
            "product_id": product.id,
            "name": product.name,
            "description": product.description or "",
            "price_cents": product.price_cents,
            "rating_avg": float(product.rating_avg or 0),
            "stock": product.stock or 0,
            "is_active": product.is_active,
        }
        es.index(index=settings.elasticsearch_index, id=str(product.id), document=doc)
    except Exception as e:
        logger.error(f"ES index product {product.id} failed: {e}")


def bulk_index_products_es(products: List[Product]):
    """Bulk index all products into ElasticSearch."""
    es = _get_es_client()
    if not es:
        return
    try:
        from elasticsearch.helpers import bulk
        _ensure_es_index(es)
        actions = [
            {
                "_index": settings.elasticsearch_index,
                "_id": str(p.id),
                "_source": {
                    "product_id": p.id,
                    "name": p.name,
                    "description": p.description or "",
                    "price_cents": p.price_cents,
                    "rating_avg": float(p.rating_avg or 0),
                    "stock": p.stock or 0,
                    "is_active": p.is_active,
                }
            }
            for p in products
        ]
        success, failed = bulk(es, actions, raise_on_error=False)
        logger.info(f"ES bulk index: {success} success, {len(failed)} failed")
    except Exception as e:
        logger.error(f"ES bulk index failed: {e}")


# ---------------------------------------------------------------------------
# 2. LLM Query Understanding (with graceful no-LLM fallback)
# ---------------------------------------------------------------------------

class QueryUnderstanding:
    """Extracts intent, entities, and rewrites the query for better retrieval."""

    def parse(self, raw_query: str) -> Dict[str, Any]:
        """Parse a user query into structured intent."""
        query = raw_query.strip()
        result = {
            "original": query,
            "rewritten": query,
            "intent": "search",
            "filters": {},
            "is_semantic": len(query.split()) >= 3,
        }

        q_lower = query.lower()

        # Price extraction — "under 5000", "below 3000", "less than 2000"
        import re
        price_match = re.search(r"(?:under|below|less than|max|upto|up to)\s*(?:rs\.?|pkr)?\s*(\d[\d,]*)", q_lower)
        if price_match:
            price_str = price_match.group(1).replace(",", "")
            result["filters"]["max_price_cents"] = int(price_str) * 100

        min_price_match = re.search(r"(?:above|over|more than|min|atleast|at least)\s*(?:rs\.?|pkr)?\s*(\d[\d,]*)", q_lower)
        if min_price_match:
            price_str = min_price_match.group(1).replace(",", "")
            result["filters"]["min_price_cents"] = int(price_str) * 100

        # In-stock intent
        if any(kw in q_lower for kw in ["in stock", "available", "buy now"]):
            result["filters"]["in_stock"] = True

        # Intent classification
        if any(kw in q_lower for kw in ["track", "where is", "my order", "order status"]):
            result["intent"] = "order_query"
        elif any(kw in q_lower for kw in ["compare", " vs ", "versus", "difference between"]):
            result["intent"] = "compare"
        elif any(kw in q_lower for kw in ["gift", "present for", "birthday", "anniversary"]):
            result["intent"] = "gift_search"
            result["is_semantic"] = True

        # Query rewriting — remove filter phrases for cleaner retrieval
        rewritten = re.sub(
            r"\b(?:under|below|less than|above|over|more than|rs\.?|pkr|in stock|available)\s*\d*",
            "", query, flags=re.IGNORECASE
        ).strip()
        result["rewritten"] = rewritten if rewritten else query

        return result


# ---------------------------------------------------------------------------
# 3. Reciprocal Rank Fusion
# ---------------------------------------------------------------------------

def reciprocal_rank_fusion(
    keyword_ids: List[int],
    semantic_ids: List[int],
    k: int = 60,
    keyword_weight: float = 0.4,
    semantic_weight: float = 0.6,
) -> List[Tuple[int, float]]:
    """
    Fuse keyword and semantic ranked lists using Reciprocal Rank Fusion.
    Returns list of (product_id, score) sorted descending.
    """
    scores: Dict[int, float] = {}

    for rank, pid in enumerate(keyword_ids):
        scores[pid] = scores.get(pid, 0.0) + keyword_weight * (1.0 / (k + rank + 1))

    for rank, pid in enumerate(semantic_ids):
        scores[pid] = scores.get(pid, 0.0) + semantic_weight * (1.0 / (k + rank + 1))

    return sorted(scores.items(), key=lambda x: x[1], reverse=True)


# ---------------------------------------------------------------------------
# 4. Engagement Reranker
# ---------------------------------------------------------------------------

def engagement_rerank(
    fused: List[Tuple[int, float]],
    products_map: Dict[int, Product],
) -> List[Tuple[int, float]]:
    """
    Boost score based on product quality signals:
      - rating_avg  → up to +0.15 boost
      - stock level → low stock gives small urgency boost
      - review count → trust signal
    """
    reranked = []
    for pid, base_score in fused:
        p = products_map.get(pid)
        if not p:
            continue
        rating = float(p.rating_avg or 0)
        stock = int(p.stock or 0)
        reviews = int(p.rating_count or 0)

        rating_boost = (rating / 5.0) * 0.15          # Max +0.15
        stock_boost = 0.02 if 0 < stock <= 10 else 0  # Urgency
        trust_boost = min(reviews / 500.0, 0.05)       # Max +0.05

        final_score = base_score + rating_boost + stock_boost + trust_boost
        reranked.append((pid, final_score))

    return sorted(reranked, key=lambda x: x[1], reverse=True)


# ---------------------------------------------------------------------------
# 5. Redis Search Cache
# ---------------------------------------------------------------------------

def _get_redis():
    try:
        import redis as redis_lib
        r = redis_lib.from_url(settings.redis_url)
        r.ping()
        return r
    except Exception:
        return None


def _cache_key(query: str, filters: Dict) -> str:
    payload = json.dumps({"q": query.lower().strip(), "f": filters}, sort_keys=True)
    return f"search:{hashlib.md5(payload.encode()).hexdigest()}"


# ---------------------------------------------------------------------------
# 6. Main Hybrid Search Service
# ---------------------------------------------------------------------------

class HybridSearchService:
    """
    Enterprise-grade hybrid search combining:
    - ElasticSearch (keyword)
    - Weaviate (semantic vector)
    - RRF score fusion
    - Engagement reranking
    - Redis caching
    """

    def __init__(self, db: Session):
        self.db = db
        self.embeddings = get_embeddings_service()
        self.query_understander = QueryUnderstanding()
        self.es = _get_es_client()

    def search(
        self,
        raw_query: str,
        limit: int = 20,
        min_price: Optional[int] = None,
        max_price: Optional[int] = None,
        in_stock: Optional[bool] = None,
    ) -> Dict[str, Any]:
        """Full hybrid search pipeline."""
        t_start = time.time()

        # ── 1. Query Understanding ──────────────────────────────────────────
        parsed = self.query_understander.parse(raw_query)

        # Merge explicit API filters with LLM-extracted ones
        filters = parsed["filters"].copy()
        if min_price is not None:
            filters["min_price_cents"] = min_price
        if max_price is not None:
            filters["max_price_cents"] = max_price
        if in_stock is not None:
            filters["in_stock"] = in_stock

        rewritten_query = parsed["rewritten"]

        # ── 2. Cache Check ──────────────────────────────────────────────────
        cache_key = _cache_key(rewritten_query, filters)
        redis = _get_redis()
        if redis:
            cached = redis.get(cache_key)
            if cached:
                logger.debug(f"Search cache HIT for: {raw_query}")
                result = json.loads(cached)
                result["meta"]["cache_hit"] = True
                return result

        # ── 3A. Keyword Search (ElasticSearch) ──────────────────────────────
        keyword_ids = self._keyword_search(rewritten_query, filters, limit * 2)

        # ── 3B. Semantic Search (Weaviate) ───────────────────────────────────
        semantic_ids = self._semantic_search(rewritten_query, filters, limit * 2)

        # ── 4. Score Fusion (RRF) ────────────────────────────────────────────
        fused = reciprocal_rank_fusion(keyword_ids, semantic_ids)

        # ── 5. Hydrate from PostgreSQL ────────────────────────────────────────
        all_ids = [pid for pid, _ in fused[:limit * 2]]
        products_map = self._hydrate(all_ids, filters)

        # Remove IDs that didn't pass DB filters
        fused = [(pid, score) for pid, score in fused if pid in products_map]

        # ── 6. Engagement Rerank ──────────────────────────────────────────────
        reranked = engagement_rerank(fused, products_map)

        # ── 7. Final Slice + Build Response ──────────────────────────────────
        final_ids = [pid for pid, _ in reranked[:limit]]
        products = [products_map[pid] for pid in final_ids if pid in products_map]

        # Fallback: SQL keyword search if both AI engines return nothing
        if not products:
            products = self._sql_fallback(rewritten_query, filters, limit)

        latency_ms = int((time.time() - t_start) * 1000)

        result = {
            "success": True,
            "query": raw_query,
            "parsed_intent": parsed["intent"],
            "filters_applied": filters,
            "total": len(products),
            "products": products,
            "meta": {
                "latency_ms": latency_ms,
                "keyword_hits": len(keyword_ids),
                "semantic_hits": len(semantic_ids),
                "cache_hit": False,
                "rewritten_query": rewritten_query,
            }
        }

        # ── 8. Cache Write ─────────────────────────────────────────────────
        if redis and products:
            serializable = {**result, "products": [p.id for p in products]}
            redis.setex(cache_key, settings.search_cache_ttl_seconds, json.dumps(serializable))

        logger.info(
            f"Hybrid search '{raw_query}' → {len(products)} results "
            f"({len(keyword_ids)} kw, {len(semantic_ids)} sem) in {latency_ms}ms"
        )

        return result

    def _keyword_search(self, query: str, filters: Dict, limit: int) -> List[int]:
        """ElasticSearch multi-match keyword search."""
        if not self.es:
            return []
        try:
            must_clauses = [{
                "multi_match": {
                    "query": query,
                    "fields": ["name^3", "description", "category^2"],
                    "type": "best_fields",
                    "fuzziness": "AUTO",
                    "minimum_should_match": "60%",
                }
            }]
            filter_clauses = [{"term": {"is_active": True}}]

            if "in_stock" in filters and filters["in_stock"]:
                filter_clauses.append({"range": {"stock": {"gt": 0}}})
            if "min_price_cents" in filters:
                filter_clauses.append({"range": {"price_cents": {"gte": filters["min_price_cents"]}}})
            if "max_price_cents" in filters:
                filter_clauses.append({"range": {"price_cents": {"lte": filters["max_price_cents"]}}})

            resp = self.es.search(
                index=settings.elasticsearch_index,
                query={"bool": {"must": must_clauses, "filter": filter_clauses}},
                size=limit,
                source=["product_id"],
                request_timeout=2,
            )
            return [hit["_source"]["product_id"] for hit in resp["hits"]["hits"]]
        except Exception as e:
            logger.warning(f"ES keyword search failed: {e}")
            return []

    def _semantic_search(self, query: str, filters: Dict, limit: int) -> List[int]:
        """Weaviate vector semantic search."""
        try:
            from app.services.vector_store import get_vector_store
            embedding = self.embeddings.embed_text(query)
            vector_store = get_vector_store()
            results = vector_store.search(embedding, limit=limit)
            return [r["product_id"] for r in results if r.get("product_id")]
        except Exception as e:
            logger.warning(f"Semantic search failed: {e}")
            return []

    def _hydrate(self, product_ids: List[int], filters: Dict) -> Dict[int, Product]:
        """Fetch full product records from PostgreSQL applying DB-level filters."""
        if not product_ids:
            return {}
        query = self.db.query(Product).filter(
            Product.id.in_(product_ids),
            Product.is_active == True,
        )
        if "in_stock" in filters and filters["in_stock"]:
            query = query.filter(Product.stock > 0)
        if "min_price_cents" in filters:
            query = query.filter(Product.price_cents >= filters["min_price_cents"])
        if "max_price_cents" in filters:
            query = query.filter(Product.price_cents <= filters["max_price_cents"])

        return {p.id: p for p in query.all()}

    def _sql_fallback(self, query: str, filters: Dict, limit: int) -> List[Product]:
        """Pure SQL ILIKE fallback when both vector engines return nothing."""
        try:
            from sqlalchemy import or_
            q = self.db.query(Product).filter(
                Product.is_active == True,
                or_(
                    Product.name.ilike(f"%{query}%"),
                    Product.description.ilike(f"%{query}%"),
                )
            )
            if "in_stock" in filters and filters["in_stock"]:
                q = q.filter(Product.stock > 0)
            if "min_price_cents" in filters:
                q = q.filter(Product.price_cents >= filters["min_price_cents"])
            if "max_price_cents" in filters:
                q = q.filter(Product.price_cents <= filters["max_price_cents"])
            return q.limit(limit).all()
        except Exception as e:
            logger.error(f"SQL fallback search failed: {e}")
            return []

    def index_product(self, product: Product):
        """Index product in both ElasticSearch and Weaviate."""
        index_product_es(product)

        try:
            from app.services.vector_store import get_vector_store
            embedding = self.embeddings.embed_text(f"{product.name} {product.description or ''}")
            vector_store = get_vector_store()
            vector_store.upsert(
                product_id=product.id,
                vector_id=str(product.id),
                name=product.name,
                description=product.description or "",
                price_cents=product.price_cents,
                embedding=embedding,
            )
        except Exception as e:
            logger.error(f"Weaviate index failed for product {product.id}: {e}")


_service_cache: Dict[int, "HybridSearchService"] = {}


def get_hybrid_search_service(db: Session) -> HybridSearchService:
    return HybridSearchService(db)
