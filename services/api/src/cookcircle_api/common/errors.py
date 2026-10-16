"""RFC 9457 problem details with a stable machine-readable `code`."""

from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse


class ApiError(Exception):
    def __init__(
        self,
        status: int,
        code: str,
        title: str,
        detail: str | None = None,
        *,
        retryable: bool = False,
        headers: dict[str, str] | None = None,
        extra: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(title)
        self.status = status
        self.code = code
        self.title = title
        self.detail = detail
        self.retryable = retryable
        self.headers = headers or {}
        self.extra = extra or {}


def not_found(what: str = "Resource") -> ApiError:
    return ApiError(404, "not_found", f"{what} not found")


def forbidden(detail: str | None = None) -> ApiError:
    return ApiError(403, "forbidden", "You don't have access to this", detail)


def conflict(code: str, title: str, detail: str | None = None, **extra: Any) -> ApiError:
    return ApiError(409, code, title, detail, extra=extra)


def _problem(status: int, body: dict[str, Any], headers: dict[str, str] | None = None) -> JSONResponse:
    return JSONResponse(body, status_code=status, media_type="application/problem+json", headers=headers)


def problem_response(exc: ApiError) -> JSONResponse:
    """Return (not raise) an error so the request transaction still commits.

    Use only when a side effect must persist alongside the error, e.g. the age-gate lockout.
    """
    body: dict[str, Any] = {
        "type": f"https://cookcircle.app/problems/{exc.code}",
        "title": exc.title,
        "status": exc.status,
        "code": exc.code,
        "retryable": exc.retryable,
    }
    if exc.detail:
        body["detail"] = exc.detail
    body.update(exc.extra)
    return _problem(exc.status, body, exc.headers)


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def handle_api_error(_: Request, exc: ApiError) -> JSONResponse:
        return problem_response(exc)

    @app.exception_handler(RequestValidationError)
    async def handle_validation(_: Request, exc: RequestValidationError) -> JSONResponse:
        # Field paths and messages only; never echo submitted values back (may be personal data).
        errors = [{"loc": list(e["loc"]), "msg": e["msg"]} for e in exc.errors()]
        return _problem(
            422,
            {
                "type": "https://cookcircle.app/problems/validation_error",
                "title": "Some fields are invalid",
                "status": 422,
                "code": "validation_error",
                "retryable": False,
                "errors": errors,
            },
        )
