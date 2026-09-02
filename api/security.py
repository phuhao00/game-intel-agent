"""API key authentication for mutating endpoints."""

from __future__ import annotations

import logging
import re

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from api.config import settings

logger = logging.getLogger(__name__)

# Mutating routes that should require API key when configured
_PROTECTED = re.compile(
    r"^/api/(crawl|ua/refresh|industry/refresh|seed|db/(seed|tables/.+/truncate|tables/.+/batch-delete))",
    re.I,
)
_WRITE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


class ApiKeyMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        cfg = settings()
        api_key = cfg["api_key"]
        require = cfg["require_api_key"]

        if require and not api_key:
            logger.error("REQUIRE_API_KEY=1 but API_KEY is empty")
            return JSONResponse(status_code=500, content={"detail": "API_KEY not configured"})

        if api_key and request.method in _WRITE_METHODS and _PROTECTED.match(request.url.path):
            provided = request.headers.get("X-API-Key") or request.headers.get("Authorization", "").removeprefix("Bearer ").strip()
            if provided != api_key:
                return JSONResponse(status_code=401, content={"detail": "Invalid or missing API key"})

        return await call_next(request)
