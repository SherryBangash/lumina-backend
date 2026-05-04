import contextvars
from typing import Optional

# Global context for multi-tenancy isolation
# This allows the repository layer to automatically filter by tenant (seller_id)
# without passing it through every function call.
tenant_context: contextvars.ContextVar[Optional[int]] = contextvars.ContextVar("tenant_id", default=None)

def set_tenant_id(tenant_id: Optional[int]) -> contextvars.Token:
    """Safely bind a tenant ID to the current execution context."""
    return tenant_context.set(tenant_id)

def get_tenant_id() -> Optional[int]:
    """Retrieve the active tenant ID from the current context."""
    return tenant_context.get()
