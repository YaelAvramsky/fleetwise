"""API-02: one error envelope, ``{"error": {"code", "message", "details"}}``,
and the status codes BR/DATA/UIR require (400/404/409/422/503).
"""

from __future__ import annotations

from fastapi import FastAPI, Request, status
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import ValidationError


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


def _envelope(code: str, message: str, details: dict[str, object]) -> dict[str, object]:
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
            content=_envelope(exc.code, exc.message, exc.details),
        )

    @app.exception_handler(RequestValidationError)
    async def _handle_request_validation_error(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content=_envelope(
                "VALIDATION_ERROR", "הבקשה אינה תקינה", {"errors": exc.errors()}
            ),
        )

    @app.exception_handler(ValidationError)
    async def _handle_pydantic_validation_error(
        _request: Request, exc: ValidationError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content=_envelope(
                "VALIDATION_ERROR", "הבקשה אינה תקינה", {"errors": exc.errors()}
            ),
        )
