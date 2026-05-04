import importlib
import sys
import os

def check_imports():
    print("Checking all critical backend imports...")
    modules = [
        "app.models.user",
        "app.models.catalog",
        "app.models.sales",
        "app.models.finance",
        "app.models.logistics",
        "app.models.system",
        "app.services.auth_service",
        "app.services.order_service",
        "app.services.inventory_service",
        "app.services.payment_methods",
        "app.services.return_service",
        "app.services.shipment_service",
        "app.services.picking_service",
        "app.services.loyalty_service",
        "app.services.review_service",
        "app.services.search_service",
        "app.services.recommendation_engine",
        "app.services.monitoring_service",
        "app.api.auth",
        "app.api.products",
        "app.api.orders_secure",
        "app.api.webhooks",
        "app.api.fulfillment",
        "app.api.returns",
        "app.api.monitoring",
    ]
    
    failed = []
    for mod in modules:
        try:
            importlib.import_module(mod)
            print(f"OK: {mod}")
        except Exception as e:
            print(f"FAIL: {mod} ({e})")
            failed.append((mod, str(e)))
            
    if failed:
        print(f"\nTotal failures: {len(failed)}")
        for m, e in failed:
            print(f" - {m}: {e}")
        sys.exit(1)
    else:
        print("\nAll imports successful! 10/10")

if __name__ == "__main__":
    sys.path.append(os.getcwd())
    check_imports()
