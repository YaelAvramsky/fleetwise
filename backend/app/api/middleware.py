"""SEC-05: refuse an oversized request body before the app reads it."""

from __future__ import annotations

from fastapi import status
from fastapi.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from app.api.errors import PAYLOAD_TOO_LARGE_MESSAGE, envelope


class BodySizeLimitMiddleware:
    """Checks the declared ``Content-Length``. A body sent without one (chunked)
    is not counted here; a pilot deployment enforces the same cap at its
    reverse proxy (documented in SUMMARY.md)."""

    def __init__(self, app: ASGIApp, *, max_bytes: int) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            declared = dict(scope["headers"]).get(b"content-length")
            if declared is not None and (
                not declared.isdigit() or int(declared) > self.max_bytes
            ):
                response = JSONResponse(
                    status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                    content=envelope(
                        "PAYLOAD_TOO_LARGE", PAYLOAD_TOO_LARGE_MESSAGE, {"maxBytes": self.max_bytes}
                    ),
                )
                await response(scope, receive, send)
                return
        await self.app(scope, receive, send)
