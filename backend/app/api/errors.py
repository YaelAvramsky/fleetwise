"""API-02: one error envelope, ``{"error": {"code", "message", "details"}}``,
and the status codes BR/DATA/UIR require (400/404/409/422/503).

Every failure gets the envelope and a Hebrew message, including the ones no
route raises itself: an unknown path or method, a body over the size limit,
the database being down, and any unexpected exception (500). The 500 and 503
messages never include the exception text (SEC-04).
"""

from __future__ import annotations

import logging

from fastapi import FastAPI, Request, status
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from sqlalchemy.exc import DBAPIError, InterfaceError, OperationalError
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger(__name__)

INTERNAL_ERROR_MESSAGE = "אירעה שגיאה פנימית בשרת. נסו שוב בעוד רגע."
DATABASE_UNAVAILABLE_MESSAGE = "מסד הנתונים אינו זמין כרגע. נסו שוב בעוד רגע."
PAYLOAD_TOO_LARGE_MESSAGE = "הבקשה גדולה מדי."

_HTTP_ERRORS: dict[int, tuple[str, str]] = {
    status.HTTP_404_NOT_FOUND: ("NOT_FOUND", "הכתובת המבוקשת לא נמצאה."),
    status.HTTP_405_METHOD_NOT_ALLOWED: ("METHOD_NOT_ALLOWED", "הפעולה אינה נתמכת בכתובת זו."),
    status.HTTP_413_REQUEST_ENTITY_TOO_LARGE: ("PAYLOAD_TOO_LARGE", PAYLOAD_TOO_LARGE_MESSAGE),
}


class ApiError(Exception):
    """Every handled API failure is one of these - the handler below is the
    only place that renders the envelope, so callers never format JSON."""

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        details: dict[str, object] | None = None,
    ) -> None:
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details or {}
        super().__init__(message)


def not_found(code: str, message: str, **details: object) -> ApiError:
    return ApiError(status.HTTP_404_NOT_FOUND, code, message, details)


def conflict(code: str, message: str, **details: object) -> ApiError:
    return ApiError(status.HTTP_409_CONFLICT, code, message, details)


def unprocessable(code: str, message: str, **details: object) -> ApiError:
    return ApiError(status.HTTP_422_UNPROCESSABLE_ENTITY, code, message, details)


def bad_request(code: str, message: str, **details: object) -> ApiError:
    return ApiError(status.HTTP_400_BAD_REQUEST, code, message, details)


def envelope(code: str, message: str, details: dict[str, object]) -> dict[str, object]:
    # `details` sometimes carries pydantic's raw `.errors()` output, which can
    # embed non-JSON types (Decimal, UUID, bytes...) in its "ctx"/"input"
    # fields - jsonable_encoder is what FastAPI itself uses to make those
    # safe for the stdlib `json` module JSONResponse calls underneath.
    return {"error": {"code": code, "message": message, "details": jsonable_encoder(details)}}


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _handle_api_error(_request: Request, exc: ApiError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=envelope(exc.code, exc.message, exc.details),
        )

    @app.exception_handler(RequestValidationError)
    async def _handle_request_validation_error(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content=envelope(
                "VALIDATION_ERROR", "הבקשה אינה תקינה", {"errors": exc.errors()}
            ),
        )

    @app.exception_handler(ValidationError)
    async def _handle_pydantic_validation_error(
        _request: Request, exc: ValidationError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content=envelope(
                "VALIDATION_ERROR", "הבקשה אינה תקינה", {"errors": exc.errors()}
            ),
        )

    @app.exception_handler(StarletteHTTPException)
    async def _handle_http_exception(
        _request: Request, exc: StarletteHTTPException
    ) -> JSONResponse:
        code, message = _HTTP_ERRORS.get(exc.status_code, ("HTTP_ERROR", "הבקשה נכשלה."))
        return JSONResponse(
            status_code=exc.status_code,
            content=envelope(code, message, {}),
            headers=exc.headers,
        )

    @app.exception_handler(DBAPIError)
    async def _handle_database_error(request: Request, exc: DBAPIError) -> JSONResponse:
        if not exc.connection_invalidated and not isinstance(
            exc, OperationalError | InterfaceError
        ):
            raise exc  # not an outage: the generic 500 handler below takes it
        logger.warning(
            "database_unavailable method=%s path=%s error=%s",
            request.method,
            request.url.path,
            type(exc.orig).__name__ if exc.orig is not None else type(exc).__name__,
        )
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content=envelope("DATABASE_UNAVAILABLE", DATABASE_UNAVAILABLE_MESSAGE, {}),
        )

    @app.exception_handler(Exception)
    async def _handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        # Starlette re-raises after this response, so the server (uvicorn) still
        # logs the traceback, sanitised by app.logging_config; this line ties
        # it to the request.
        logger.error(
            "unhandled_error method=%s path=%s error=%s",
            request.method,
            request.url.path,
            type(exc).__name__,
        )
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=envelope("INTERNAL_ERROR", INTERNAL_ERROR_MESSAGE, {}),
        )
