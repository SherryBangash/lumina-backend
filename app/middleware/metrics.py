"""
Phase 4: Prometheus Metrics Middleware
======================================
Exposes real-time observability metrics for the FastAPI backend.
"""
import time
from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware
from prometheus_client import Counter, Histogram

# ─── Metrics Definitions ──────────────────────────────────────────────────────

REQUEST_COUNT = Counter(
    "http_requests_total",
    "Total HTTP requests",
    ["method", "endpoint", "http_status"]
)

REQUEST_LATENCY = Histogram(
    "http_request_duration_seconds",
    "HTTP request latency",
    ["method", "endpoint"]
)

CONCIERGE_ACTION_COUNT = Counter(
    "concierge_actions_total",
    "Concierge actions triggered by agents",
    ["agent_name", "action_type"]
)

SEARCH_LATENCY = Histogram(
    "search_execution_duration_seconds",
    "Hybrid search execution latency",
    ["search_type"]
)

class PrometheusMiddleware(BaseHTTPMiddleware):
    """Middleware to track request counts and latencies."""
    async def dispatch(self, request: Request, call_next):
        method = request.method
        
        # Group dynamic paths (e.g. /api/v1/products/123 -> /api/v1/products/{id})
        # Simplified: just use the path for now unless it's a known dynamic route
        path = request.url.path
        if path.startswith("/api/v1/products/") and len(path.split("/")) == 5:
            endpoint = "/api/v1/products/{id}"
        else:
            endpoint = path
            
        start_time = time.time()
        
        try:
            response = await call_next(request)
            status = response.status_code
        except Exception as e:
            status = 500
            raise e
        finally:
            latency = time.time() - start_time
            REQUEST_COUNT.labels(method=method, endpoint=endpoint, http_status=status).inc()
            REQUEST_LATENCY.labels(method=method, endpoint=endpoint).observe(latency)
            
        return response
