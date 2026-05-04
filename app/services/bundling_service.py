"""Product bundling and volume discount service."""
import logging
from typing import List, Optional

from sqlalchemy.orm import Session

from app.models import Bundle, BundleItem, Product

logger = logging.getLogger(__name__)


class BundlingService:
    """Product bundling engine with dynamic pricing."""

    def __init__(self, db: Session):
        """Initialize bundling service."""
        self.db = db

    def create_bundle(
        self,
        name: str,
        description: Optional[str],
        product_ids: List[int],
        discount_percent: int = 0,
        bundle_price_cents: Optional[int] = None,
    ) -> Optional[Bundle]:
        """Create new product bundle."""
        try:
            # Verify all products exist
            products = self.db.query(Product).filter(Product.id.in_(product_ids)).all()
            if len(products) != len(product_ids):
                logger.error("Some products not found")
                return None

            # Create bundle
            bundle = Bundle(
                name=name,
                description=description,
                discount_percent=min(discount_percent, 100),
                bundle_price_cents=bundle_price_cents,
            )
            self.db.add(bundle)
            self.db.flush()

            # Add items to bundle
            for product_id in product_ids:
                item = BundleItem(
                    bundle_id=bundle.id,
                    product_id=product_id,
                    quantity=1,
                )
                self.db.add(item)

            self.db.commit()
            logger.info("Created bundle %s: %s", bundle.id, name)
            return bundle

        except Exception as e:
            logger.error("Create bundle error: %s", e)
            self.db.rollback()
            return None

    def get_bundle_details(self, bundle_id: int) -> Optional[dict]:
        """Get bundle with pricing details."""
        try:
            bundle = self.db.query(Bundle).filter(Bundle.id == bundle_id).first()
            if not bundle:
                return None

            items = self.db.query(BundleItem).filter(
                BundleItem.bundle_id == bundle_id
            ).all()

            products = [
                {
                    "id": item.product.id,
                    "name": item.product.name,
                    "price_cents": item.product.price_cents,
                    "quantity": item.quantity,
                }
                for item in items
            ]

            total_original_cents = sum(p["price_cents"] * p["quantity"] for p in products)
            bundle_price_cents = bundle.bundle_price_cents or int(
                total_original_cents * (1 - bundle.discount_percent / 100)
            )
            savings_cents = total_original_cents - bundle_price_cents

            return {
                "id": bundle.id,
                "name": bundle.name,
                "description": bundle.description,
                "products": products,
                "original_price_cents": total_original_cents,
                "bundle_price_cents": bundle_price_cents,
                "discount_percent": bundle.discount_percent,
                "savings_cents": savings_cents,
                "is_active": bundle.is_active,
            }

        except Exception as e:
            logger.error("Get bundle error: %s", e)
            return None

    def get_active_bundles(self, limit: int = 20) -> List[dict]:
        """Get active bundles."""
        try:
            bundles = self.db.query(Bundle).filter(
                Bundle.is_active.is_(True)
            ).limit(limit).all()

            return [
                {
                    "id": b.id,
                    "name": b.name,
                    "discount_percent": b.discount_percent,
                    "item_count": len(b.items),
                }
                for b in bundles
            ]

        except Exception as e:
            logger.error("Get bundles error: %s", e)
            return []

    def calculate_bundle_savings(self, bundle_id: int) -> Optional[dict]:
        """Calculate savings when buying bundle vs individual items."""
        bundle_details = self.get_bundle_details(bundle_id)
        if not bundle_details:
            return None

        return {
            "original_price_cents": bundle_details["original_price_cents"],
            "bundle_price_cents": bundle_details["bundle_price_cents"],
            "savings_cents": bundle_details["savings_cents"],
            "savings_percent": round(
                (bundle_details["savings_cents"] / bundle_details["original_price_cents"]) * 100, 1
            ) if bundle_details["original_price_cents"] > 0 else 0,
        }

    def get_complementary_bundles(self, product_id: int, limit: int = 5) -> List[dict]:
        """Get bundles containing a specific product."""
        try:
            bundles = (
                self.db.query(Bundle)
                .join(BundleItem, BundleItem.bundle_id == Bundle.id)
                .filter(BundleItem.product_id == product_id)
                .filter(Bundle.is_active.is_(True))
                .limit(limit)
                .all()
            )

            return [
                {
                    "id": b.id,
                    "name": b.name,
                    "discount_percent": b.discount_percent,
                }
                for b in bundles
            ]

        except Exception as e:
            logger.error("Get complementary bundles error: %s", e)
            return []

    def create_volume_discount_bundle(
        self,
        product_id: int,
        quantity: int,
        discount_percent: int,
    ) -> Optional[Bundle]:
        """Create a volume discount bundle for quantity purchases."""
        try:
            product = self.db.query(Product).filter(Product.id == product_id).first()
            if not product:
                return None

            bundle = Bundle(
                name=f"{product.name} x{quantity} Bundle",
                description=f"Save {discount_percent}% when buying {quantity} units",
                discount_percent=discount_percent,
            )
            self.db.add(bundle)
            self.db.flush()

            # Add product to bundle multiple times for quantity
            for _ in range(quantity):
                item = BundleItem(
                    bundle_id=bundle.id,
                    product_id=product_id,
                    quantity=1,
                )
                self.db.add(item)

            self.db.commit()
            return bundle

        except Exception as e:
            logger.error("Create volume bundle error: %s", e)
            self.db.rollback()
            return None

    def apply_bundle_discount(self, bundle_id: int, new_discount_percent: int) -> bool:
        """Update bundle discount."""
        try:
            bundle = self.db.query(Bundle).filter(Bundle.id == bundle_id).first()
            if bundle:
                bundle.discount_percent = min(new_discount_percent, 100)
                self.db.commit()
                return True
            return False
        except Exception as e:
            logger.error("Update discount error: %s", e)
            self.db.rollback()
            return False

    def deactivate_bundle(self, bundle_id: int) -> bool:
        """Deactivate bundle."""
        try:
            bundle = self.db.query(Bundle).filter(Bundle.id == bundle_id).first()
            if bundle:
                bundle.is_active = False
                self.db.commit()
                return True
            return False
        except Exception as e:
            logger.error("Deactivate bundle error: %s", e)
            self.db.rollback()
            return False
