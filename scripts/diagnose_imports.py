"""Diagnose backend imports and router wiring."""

import importlib
import os
import sys
import traceback

CURRENT_DIR = os.path.dirname(__file__)
BACKEND_ROOT = os.path.abspath(os.path.join(CURRENT_DIR, ".."))
sys.path.insert(0, BACKEND_ROOT)

from app.routes.registry import ROUTER_MODULES

print("=" * 60)
print("BACKEND IMPORT DIAGNOSTICS")
print("=" * 60)

core_modules = [
    "app.core.config",
    "app.db.session",
    "app.db.base",
    "app.models",
    "app.schemas.order",
    "app.core.dependencies",
    "app.core.security",
    "app.core.state_machines",
    "app.services.payment_methods",
    "app.services.events",
    "app.services.audit",
    "app.services.checkout_service",
    "app.middleware.csrf",
    "app.middleware.correlation",
    "app.core.exceptions",
]

print("\n--- CORE MODULES ---")
for mod_name in core_modules:
    try:
        importlib.import_module(mod_name)
        print(f"  OK: {mod_name}")
    except Exception:
        print(f"  FAIL: {mod_name}")
        traceback.print_exc()
        print()

print("\n--- ROUTER MODULES ---")
failed = []
for mod_name in ROUTER_MODULES:
    try:
        importlib.import_module(mod_name)
        print(f"  OK: {mod_name}")
    except Exception:
        print(f"  FAIL: {mod_name}")
        traceback.print_exc()
        print()
        failed.append(mod_name)

print("\n" + "=" * 60)
print(f"TOTAL: {len(ROUTER_MODULES)} routers, {len(failed)} failed")
if failed:
    print("FAILED:")
    for failed_module in failed:
        print(f"  - {failed_module}")
print("=" * 60)
