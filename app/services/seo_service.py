"""SEO optimization service with metadata generation and structured data."""
import json
import logging
import re
from typing import Optional

from sqlalchemy.orm import Session

from app.models import Product, SEOMetadata

logger = logging.getLogger(__name__)


class SEOService:
    """SEO metadata generation and optimization."""

    def __init__(self, db: Session):
        """Initialize SEO service."""
        self.db = db

    def generate_product_slug(self, product_name: str) -> str:
        """Generate URL-friendly slug from product name."""
        slug = product_name.lower()
        slug = re.sub(r"[^\\w\\s-]", "", slug)
        slug = re.sub(r"[\\s_]+", "-", slug)
        slug = re.sub(r"-+", "-", slug).strip("-")
        return slug

    def create_seo_metadata(
        self,
        product_id: int,
        meta_title: Optional[str] = None,
        meta_description: Optional[str] = None,
        meta_keywords: Optional[str] = None,
    ) -> Optional[SEOMetadata]:
        """Create SEO metadata for product."""
        try:
            product = self.db.query(Product).filter(Product.id == product_id).first()
            if not product:
                return None

            slug = self.generate_product_slug(product.name)

            # Auto-generate if not provided
            if not meta_title:
                meta_title = f"{product.name} | Buy Online"[:60]
            if not meta_description:
                meta_description = product.description[:160] if product.description else ""
            if not meta_keywords:
                meta_keywords = f"{product.name}, {product.category.name if product.category else ''}"

            # Generate JSON-LD structured data
            structured_data = self._generate_json_ld(product, meta_title, meta_description)

            metadata = SEOMetadata(
                product_id=product_id,
                slug=slug,
                meta_title=meta_title,
                meta_description=meta_description,
                meta_keywords=meta_keywords,
                canonical_url=f"https://example.com/products/{slug}",
                structured_data=json.dumps(structured_data),
            )
            self.db.add(metadata)
            self.db.flush()

            logger.info("Created SEO metadata for product %s", product_id)
            return metadata

        except Exception as e:
            logger.error("Create metadata error: %s", e)
            self.db.rollback()
            return None

    def _generate_json_ld(self, product: Product, title: str, description: str) -> dict:
        """Generate JSON-LD structured data for rich snippets."""
        return {
            "@context": "https://schema.org/",
            "@type": "Product",
            "name": product.name,
            "description": description,
            "image": product.image_urls.split(",")[0] if product.image_urls else None,
            "brand": {"@type": "Brand", "name": product.seller.full_name or "Unknown"},
            "offers": {
                "@type": "Offer",
                "url": f"https://example.com/products/{product.id}",
                "priceCurrency": "USD",
                "price": round(product.price_cents / 100, 2),
                "availability": "InStock" if product.stock > 0 else "OutOfStock",
            },
            "aggregateRating": {
                "@type": "AggregateRating",
                "ratingValue": product.rating_avg,
                "reviewCount": product.rating_count,
            } if product.rating_count > 0 else None,
        }

    def get_seo_metadata(self, product_id: int) -> Optional[dict]:
        """Get SEO metadata for product."""
        try:
            metadata = self.db.query(SEOMetadata).filter(
                SEOMetadata.product_id == product_id
            ).first()

            if not metadata:
                return None

            return {
                "slug": metadata.slug,
                "meta_title": metadata.meta_title,
                "meta_description": metadata.meta_description,
                "meta_keywords": metadata.meta_keywords,
                "canonical_url": metadata.canonical_url,
                "structured_data": json.loads(metadata.structured_data),
            }

        except Exception as e:
            logger.error("Get metadata error: %s", e)
            return None

    def generate_sitemap(self) -> str:
        """Generate XML sitemap."""
        try:
            products = self.db.query(Product).filter(
                Product.is_active.is_(True)
            ).all()

            sitemap = '<?xml version="1.0" encoding="UTF-8"?>\n'
            sitemap += '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'

            for product in products:
                metadata = self.db.query(SEOMetadata).filter(
                    SEOMetadata.product_id == product.id
                ).first()

                if metadata:
                    sitemap += "  <url>\n"
                    sitemap += f"    <loc>{metadata.canonical_url}</loc>\n"
                    sitemap += f"    <lastmod>{product.updated_at.isoformat()}</lastmod>\n"
                    sitemap += "    <priority>0.8</priority>\n"
                    sitemap += "  </url>\n"

            sitemap += "</urlset>"
            return sitemap

        except Exception as e:
            logger.error("Generate sitemap error: %s", e)
            return ""

    def update_metadata(
        self,
        product_id: int,
        meta_title: Optional[str] = None,
        meta_description: Optional[str] = None,
        meta_keywords: Optional[str] = None,
    ) -> bool:
        """Update SEO metadata."""
        try:
            metadata = self.db.query(SEOMetadata).filter(
                SEOMetadata.product_id == product_id
            ).first()

            if not metadata:
                return False

            if meta_title:
                metadata.meta_title = meta_title[:60]
            if meta_description:
                metadata.meta_description = meta_description[:160]
            if meta_keywords:
                metadata.meta_keywords = meta_keywords

            self.db.flush()

            return True

        except Exception as e:
            logger.error("Update metadata error: %s", e)
            self.db.rollback()
            return False
