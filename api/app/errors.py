"""Unified API error model and FastAPI exception handlers."""

from typing import Any

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel


class ErrorBody(BaseModel):
    """Unified error response schema: {code, message, fields}."""

    code: str
    message: str
    fields: dict[str, str] = {}


class AppError(Exception):
    """Domain or HTTP application error serialized in unified ErrorBody format."""

    def __init__(
        self,
        *,
        status_code: int,
        code: str,
        message: str,
        fields: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.fields = fields or {}


def _error_response(
    status_code: int,
    *,
    code: str,
    message: str,
    fields: dict[str, str] | None = None,
) -> JSONResponse:
    payload = ErrorBody(code=code, message=message, fields=fields or {}).model_dump()
    return JSONResponse(status_code=status_code, content=payload)


def register_exception_handlers(app: FastAPI) -> None:
    """Attach global exception handlers that never leak stack traces."""

    @app.exception_handler(AppError)
    async def handle_app_error(_request: Request, exc: AppError) -> JSONResponse:
        return _error_response(
            exc.status_code,
            code=exc.code,
            message=exc.message,
            fields=exc.fields,
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        fields: dict[str, str] = {}
        for err in exc.errors():
            loc_parts = [str(part) for part in err.get("loc", ()) if part != "body"]
            key = ".".join(loc_parts) if loc_parts else "request"
            fields[key] = str(err.get("msg", "Invalid value"))
        return _error_response(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="VALIDATION_ERROR",
            message="Request validation failed",
            fields=fields,
        )

    @app.exception_handler(HTTPException)
    async def handle_http_exception(_request: Request, exc: HTTPException) -> JSONResponse:
        detail: Any = exc.detail
        message = str(detail) if detail else "HTTP error"
        return _error_response(
            exc.status_code,
            code=f"HTTP_{exc.status_code}",
            message=message,
            fields={},
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(_request: Request, _exc: Exception) -> JSONResponse:
        return _error_response(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            code="INTERNAL_ERROR",
            message="An unexpected internal error occurred",
            fields={},
        )
