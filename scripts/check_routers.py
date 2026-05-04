import importlib
import sys
import os

# Add parent dir to sys.path
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.routes.registry import ROUTER_MODULES

def check_imports():
    print("--- Starting Router Import Verification ---")
    failed = []
    for module_name in ROUTER_MODULES:
        try:
            importlib.import_module(module_name)
            print(f"  - {module_name}: OK")
        except ImportError as e:
            print(f"  - {module_name}: FAILED - {e}")
            failed.append((module_name, str(e)))
        except Exception as e:
            print(f"  - {module_name}: ERROR - {e}")
            failed.append((module_name, str(e)))
            
    print("\n--- Summary ---")
    if not failed:
        print("ALL ROUTERS IMPORTED SUCCESSFULLY!")
    else:
        print(f"{len(failed)} ROUTERS FAILED TO IMPORT.")
        for name, err in failed:
            print(f"  - {name}: {err}")

if __name__ == "__main__":
    check_imports()
