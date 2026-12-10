"""Errors shaped like the contract's `Error` schema: {code, message, details, request_id}."""
import uuid

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException


class AppError(Exception):
    def __init__(self, status: int, code: str, message: str, details: dict | None = None):
        self.status, self.code, self.message, self.details = status, code, message, details or {}


def not_found(what: str = "resource") -> AppError:
    # Same response for "missing" and "belongs to another tenant" (no existence leaks).
    return AppError(404, "not_found", f"{what} not found")


def _body(request: Request, code: str, message: str, details: dict | None = None) -> dict:
    rid = request.headers.get("x-request-id") or uuid.uuid4().hex
    return {"code": code, "message": message, "details": details or {}, "request_id": rid}


def install(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app(request: Request, exc: AppError):
        return JSONResponse(_body(request, exc.code, exc.message, exc.details), status_code=exc.status)

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError):
        errors = [{"loc": list(e["loc"]), "msg": e["msg"]} for e in exc.errors()]
        return JSONResponse(_body(request, "validation_error", "invalid input", {"errors": errors}), status_code=422)

    @app.exception_handler(StarletteHTTPException)
    async def _http(request: Request, exc: StarletteHTTPException):
        code = {401: "unauthorized", 403: "forbidden", 404: "not_found", 405: "method_not_allowed"}.get(exc.status_code, "error")
        return JSONResponse(_body(request, code, str(exc.detail)), status_code=exc.status_code)
