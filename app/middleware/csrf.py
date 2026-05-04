"""CSRF protection middleware for state-changing operations."""
import logging
import secrets
from fastapi import FastAPI, Request, HTTPException, status
from starlette.middleware.base import BaseHTTPMiddleware
from app.core.config import settings

logger = logging.getLogger(__name__)

CSRF_HEADER_NAME = "X-CSRF-Token"
CSRF_COOKIE_NAME = "csrf_token"
CSRF_PARAM_NAME = "_csrf"


class CSRFProtectionMiddleware(BaseHTTPMiddleware):
    """
    CSRF protection middleware.
    
    - Generates random CSRF tokens for GET requests
    - Validates CSRF tokens on POST/PUT/DELETE/PATCH requests
    - Stores token in httpOnly cookie for easy access
    """
    
    EXEMPT_PATHS = {
        "/health",
        "/docs",
        "/redoc",
        "/openapi.json",
        "/api/v1/webhooks/jazzcash/confirm",
        "/api/v1/webhooks/easypaisa/confirm",
        "/api/v1/auth/login",
        "/api/v1/auth/register",
        "/api/v1/auth/signup",
        "/api/v1/auth/password-reset",
        "/api/v1/auth/refresh",
        # JWT-protected endpoints: Bearer token auth already prevents CSRF
        # since tokens are manually attached (not auto-sent like cookies).
        "/api/v1/concierge",
        "/api/v1/chat",
        "/api/v1/orders",
        "/api/v1/wishlist",
        "/api/v1/search",
        "/api/v1/reviews",
        "/api/v1/auth/me",
        "/api/v1/auth/addresses",
        "/api/v1/notifications",
        "/api/v1/auth/logout",
        # Seller/admin bearer-token APIs (non-cookie auth in frontend)
        "/api/v1/products",
        "/api/v1/seller",
        "/api/v1/fulfillment",
        "/api/v1/admin",
        "/api/v1/inventory",
        "/api/v1/replenishment",
        "/api/v1/analytics",
        "/api/v1/affiliate",
        "/api/v1/growth",
    }
    
    async def dispatch(self, request: Request, call_next):
        is_exempt = any(
            request.url.path.startswith(exempt) or request.url.path == exempt
            for exempt in self.EXEMPT_PATHS
        )
        
        if request.method == "GET":
            response = await call_next(request)
            if not is_exempt and request.url.path.startswith("/api/"):
                csrf_token = secrets.token_urlsafe(32)
                # In debug mode (development), allow insecure cookies and Lax samesite
                cookie_kwargs = {
                    "httponly": True,
                    "secure": not settings.debug,  # Only secure in production
                    "samesite": "Lax" if settings.debug else "Strict",
                    "max_age": 3600,
                }
                response.set_cookie(CSRF_COOKIE_NAME, csrf_token, **cookie_kwargs)
            return response
        
        if request.method in ("POST", "PUT", "DELETE", "PATCH"):
            if is_exempt:
                return await call_next(request)
            
            csrf_token = request.headers.get(CSRF_HEADER_NAME)
            
            if not csrf_token:
                try:
                    form = await request.form()
                    csrf_token = form.get(CSRF_PARAM_NAME)
                except Exception:
                    pass
            
            if not csrf_token:
                csrf_token = request.query_params.get(CSRF_PARAM_NAME)
            
            stored_token = request.cookies.get(CSRF_COOKIE_NAME)
            
            if not stored_token or not csrf_token or stored_token != csrf_token:
                logger.warning(
                    "CSRF validation failed for %s %s (IP: %s)",
                    request.method,
                    request.url.path,
                    request.client.host if request.client else "unknown"
                )
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Invalid CSRF token"
                )
            
            return await call_next(request)
        
        return await call_next(request)


def setup_csrf_protection(app: FastAPI) -> None:
    """
    Add CSRF protection middleware to the application.
    """
    app.add_middleware(CSRFProtectionMiddleware)
    logger.info("CSRF protection middleware enabled")
