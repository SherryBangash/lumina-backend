"""AI search and chat endpoints."""
import logging

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import desc, or_
from sqlalchemy.orm import Session

from app.models import Product
from app.db.session import get_db
from app.schemas.search import (
    ChatRequest,
    ChatResponse,
    ProductSearchResult,
    SearchRequest,
    SearchResponse,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/search", tags=["Search & Chat"])


def _fallback_search(db: Session, query: str, limit: int) -> list[ProductSearchResult]:
    """Fallback SQL search when vector search is unavailable."""
    search_term = f"%{query.strip()}%"
    products = (
        db.query(Product)
        .filter(
            Product.is_active.is_(True),
            or_(
                Product.name.ilike(search_term),
                Product.description.ilike(search_term),
            ),
        )
        .order_by(Product.rating_avg.desc(), Product.rating_count.desc())
        .limit(limit)
        .all()
    )

    return [
        ProductSearchResult(
            product_id=product.id,
            name=product.name,
            description=product.description,
            price_cents=product.price_cents,
            similarity_score=0.5,
        )
        for product in products
    ]


def _hydrate_vector_results(db: Session, vector_results: list[dict]) -> list[ProductSearchResult]:
    """Batch-hydrate vector search IDs to avoid N+1 queries."""
    product_ids = [r.get("product_id") for r in vector_results if r.get("product_id") is not None]
    if not product_ids:
        return []

    products = (
        db.query(Product)
        .filter(Product.id.in_(product_ids), Product.is_active.is_(True))
        .all()
    )
    by_id = {product.id: product for product in products}

    results: list[ProductSearchResult] = []
    for result in vector_results:
        product_id = result.get("product_id")
        product = by_id.get(product_id)
        if not product:
            continue
        results.append(
            ProductSearchResult(
                product_id=product.id,
                name=product.name,
                description=product.description,
                price_cents=product.price_cents,
                similarity_score=result.get("similarity_score", 0.0),
            )
        )
    return results


@router.post("/", response_model=SearchResponse)
def search_products(
    request: SearchRequest,
    db: Session = Depends(get_db),
) -> SearchResponse:
    """Search for products using AI when available, else SQL fallback."""
    try:
        logger.info("Search query: %s (limit: %s)", request.query, request.limit)

        try:
            from app.services.ai_engine import get_ai_engine

            ai_engine = get_ai_engine()
            vector_results = ai_engine.search_products(request.query, limit=request.limit)

            results = _hydrate_vector_results(db, vector_results)
        except Exception as exc:
            logger.warning("AI search unavailable, using SQL fallback: %s", exc)
            results = _fallback_search(db, request.query, request.limit)

        logger.info("Search found %s products", len(results))
        return SearchResponse(results=results, total=len(results), query=request.query)

    except Exception as exc:
        logger.error("Search error: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Search failed",
        )


@router.post("/chat", response_model=ChatResponse)
def chat_with_ai(
    request: ChatRequest,
    db: Session = Depends(get_db),
) -> ChatResponse:
    """Chat endpoint for product discovery."""
    try:
        logger.info("Chat query: %s", request.query)

        try:
            from app.services.ai_engine import get_ai_engine

            ai_engine = get_ai_engine()
            vector_results = ai_engine.search_products(request.query, limit=5)

            products = []
            if request.include_products:
                products = _hydrate_vector_results(db, vector_results)
        except Exception as exc:
            logger.warning("AI chat unavailable, using SQL fallback: %s", exc)
            products = _fallback_search(db, request.query, 5) if request.include_products else []

        if products:
            chat_response = (
                f"I found {len(products)} products that match your request. "
                "Would you like to inspect any of them?"
            )
        else:
            chat_response = (
                "I could not find products matching that request. "
                "Try a more specific phrase or browse the catalog."
            )

        return ChatResponse(
            response=chat_response,
            products=products if products else None,
        )

    except Exception as exc:
        logger.error("Chat error: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Chat failed",
        )


@router.get("/trending")
def get_trending_products(
    limit: int = 10,
    db: Session = Depends(get_db),
) -> dict:
    """Get trending products."""
    try:
        safe_limit = max(1, min(limit, 50))
        logger.info("Fetching trending products (limit: %s)", safe_limit)

        products = (
            db.query(Product)
            .filter_by(is_active=True)
            .order_by(desc(Product.created_at))
            .limit(safe_limit)
            .all()
        )

        return {
            "success": True,
            "data": [
                {
                    "product_id": product.id,
                    "name": product.name,
                    "price_cents": product.price_cents,
                }
                for product in products
            ],
        }

    except Exception as exc:
        logger.error("Trending error: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to fetch trending products",
        )
