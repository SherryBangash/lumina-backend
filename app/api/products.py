"""Product CRUD endpoints — Smart Search (SQL-first with optional Hybrid AI)."""
import logging

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.dependencies import CurrentSeller
from app.db.session import get_db
from app.models import Category, Product, SearchLog
from app.schemas.product import (
    CategoryResponse,
    ProductCreate,
    ProductResponse,
    ProductUpdate,
)
from app.services.product_service import product_service
from app.services.smart_search_service import get_smart_search

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/products", tags=["Products"])


@router.get("/search")
def search_products(
    q: str,
    limit: int = 20,
    min_price: int | None = None,
    max_price: int | None = None,
    in_stock: bool | None = None,
    db: Session = Depends(get_db),
) -> dict:
    """
    Smart AI Search — SQL-first with optional Hybrid AI enrichment.
    Always returns results; gracefully degrades when ES/Weaviate are unavailable.
    """
    results_count = 0
    latency_ms = 0
    try:
        svc = get_smart_search(db)
        result = svc.search(
            raw_query=q,
            limit=limit,
            max_price=max_price,
            min_price=min_price,
            in_stock=in_stock,
        )
        products = result["data"]
        results_count = len(products)
        latency_ms = result["meta"]["latency_ms"]
        return {
            "success": True,
            "query": result["query"],
            "intent": result["intent"],
            "meta": result["meta"],
            "data": [ProductResponse.model_validate(p) for p in products],
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Search error: %s", e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Search is temporarily unavailable. Please try again.",
        )
    finally:
        try:
            db.add(SearchLog(query=q, results_count=results_count, latency_ms=latency_ms))
            db.commit()
        except Exception:
            pass


@router.get("/semantic-search")
def semantic_search_products(
    q: str,
    limit: int = 20,
    min_price: int | None = None,
    max_price: int | None = None,
    db: Session = Depends(get_db),
) -> dict:
    """Alias for /search — routes through hybrid engine (semantic-biased)."""
    return search_products(q=q, limit=limit, min_price=min_price, max_price=max_price, db=db)


@router.get("/categories")
def list_categories(
    db: Session = Depends(get_db),
) -> dict:
    """List product categories for product forms and catalog metadata."""
    try:
        # For simplicity, fetching directly; ideally would be in CategoryService
        categories = db.query(Category).order_by(Category.name.asc()).all()

        return {
            "success": True,
            "data": [CategoryResponse.model_validate(category) for category in categories],
        }

    except Exception as e:
        logger.error("Product categories error: %s", e)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to list categories",
        )


@router.post("", response_model=dict, status_code=status.HTTP_201_CREATED)
def create_product(
    request: ProductCreate,
    seller: CurrentSeller,
    db: Session = Depends(get_db),
) -> dict:
    """Create new product with auto-embedding."""
    try:
        product = product_service.create_product(db, seller.id, request)
        return {
            "success": True,
            "data": ProductResponse.model_validate(product),
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Product create error: %s", e)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to create product",
        )


@router.get("/{product_id}")
def get_product(
    product_id: int,
    db: Session = Depends(get_db),
) -> dict:
    """Get product by ID."""
    try:
        product = product_service.get_product_or_error(db, product_id)
        return {
            "success": True,
            "data": ProductResponse.model_validate(product),
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Product detail error: %s", e)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to get product",
        )


@router.get("/{product_id}/similar")
def get_similar_products(
    product_id: int,
    limit: int = 5,
    db: Session = Depends(get_db),
) -> dict:
    """Find similar products using Smart Search based on the product's name/category."""
    try:
        product = product_service.get_product_or_error(db, product_id)
        svc = get_smart_search(db)
        result = svc.search(
            raw_query=product.name,
            limit=limit + 1,
        )
        similar = [p for p in result["data"] if p.id != product_id][:limit]
        return {
            "success": True,
            "data": [ProductResponse.model_validate(p) for p in similar],
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Similar products error: %s", e)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to discover similar products",
        )


@router.get("")
def list_products(
    skip: int = 0,
    limit: int = 20,
    category_id: int | None = None,
    min_price: int | None = None,
    max_price: int | None = None,
    in_stock: bool | None = None,
    sort_by: str | None = "featured",
    db: Session = Depends(get_db),
) -> dict:
    """List all active products with filters."""
    try:
        products = product_service.list_products(
            db, 
            skip=skip, 
            limit=limit,
            category_id=category_id,
            min_price=min_price,
            max_price=max_price,
            in_stock=in_stock,
            sort_by=sort_by
        )
        return {
            "success": True,
            "data": [ProductResponse.model_validate(p) for p in products],
        }
    except Exception as e:
        import traceback
        traceback.print_exc()
        logger.error("Product list error: %s", e)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to list products",
        )


@router.get("/{product_id}/recommendations")
def get_product_recommendations(
    product_id: int,
    limit: int = 4,
    db: Session = Depends(get_db),
) -> dict:
    """Return related products for the product detail page."""
    try:
        recommendations = product_service.get_recommendations(db, product_id, limit)
        return {
            "success": True,
            "data": [ProductResponse.model_validate(item) for item in recommendations],
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Product recommendations error: %s", e)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to fetch recommendations",
        )


@router.put("/{product_id}")
def update_product(
    product_id: int,
    request: ProductUpdate,
    seller: CurrentSeller,
    db: Session = Depends(get_db),
) -> dict:
    """Update product."""
    try:
        product = product_service.update_product(db, product_id, seller.id, seller.role, request)
        return {
            "success": True,
            "data": ProductResponse.model_validate(product),
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Product update error: %s", e)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to update product",
        )


@router.delete("/{product_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_product(
    product_id: int,
    seller: CurrentSeller,
    db: Session = Depends(get_db),
):
    """Delete product (soft delete)."""
    try:
        product_service.delete_product(db, product_id, seller.id, seller.role)
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Product delete error: %s", e)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to delete product",
        )
