"""Correlation ID middleware for end-to-end request tracing."""
import uuid
import logging
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

logger = logging.getLogger(__name__)


class CorrelationIDMiddleware(BaseHTTPMiddleware):
    """Injects a unique correlation ID into every request for E2E traceability.

    If the client sends an X-Correlation-ID header, we use it.
    Otherwise, we generate a new UUID. The ID is:
      1. Attached to the request state (accessible in services)
      2. Returned in the response header
      3. Injected into the logging context
    """

    HEADER_NAME = "X-Correlation-ID"

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        # Use client-provided ID or generate a new one
        correlation_id = request.headers.get(self.HEADER_NAME, str(uuid.uuid4()))

        # Attach to request state so services can access it
        request.state.correlation_id = correlation_id

        # Inject into logging context for structured logs
        logger.info(
            "request_start",
            extra={
                "correlation_id": correlation_id,
                "method": request.method,
                "path": request.url.path,
            },
        )

        response = await call_next(request)

        # Always return the correlation ID to the client
        response.headers[self.HEADER_NAME] = correlation_id
        return response
