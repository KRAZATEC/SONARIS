import logging
import re
import time
from collections.abc import Awaitable, Callable
from http import HTTPStatus
from typing import Literal
from uuid import UUID, uuid4

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from starlette.exceptions import HTTPException

from backend.app.audio import routes
from backend.app.platform import platform_routes
from backend.app.reconstruction import reconstruction_routes
from backend.app.scenarios import scenario_routes
from backend.app.spatial import spatial_routes
from sonaris.acoustic.audio import AudioError
from sonaris.application import Availability, queue
from sonaris.config import Settings
from sonaris.geospatial import SpatialError
from sonaris.inference import InferenceError
from sonaris.storage import Diagnostics, diagnose


class Error(BaseModel):
    code: str
    message: str
    request_id: UUID = Field(default_factory=uuid4)
    details: dict[str, str] | None = None


class Ready(Diagnostics):
    services: Availability


class Health(BaseModel):
    schema_version: Literal[1] = 1
    status: Literal["ok"] = "ok"


def error(status: int, code: str, message: str) -> JSONResponse:
    body = Error(code=code, message=message)
    return JSONResponse(
        body.model_dump(mode="json", exclude_none=True),
        status_code=status,
        headers={"X-Request-ID": str(body.request_id), "Cache-Control": "no-store"},
    )


def create_app() -> FastAPI:
    settings = Settings.load()
    app = FastAPI(
        title="SONARIS",
        version="1",
        openapi_url="/api/v1/openapi.json",
        docs_url=None,
        redoc_url=None,
        responses={code: {"model": Error} for code in (403, 404, 409, 413, 422, 503)},
    )

    @app.middleware("http")
    async def local_only(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        host = request.headers.get("host", "")
        origin = request.headers.get("origin")
        if (
            not re.fullmatch(r"(?:localhost|127[.]0[.]0[.]1)(?::[0-9]{1,5})?", host)
            or len(request.headers.getlist("host")) != 1
            or len(request.headers.getlist("origin")) > 1
            or (origin is not None and origin != f"http://{host}")
            or request.headers.get("sec-fetch-site", "same-origin")
            not in {"same-origin", "none"}
            or (
                request.method not in {"GET", "HEAD"}
                and (origin is not None or "sec-fetch-site" in request.headers)
                and request.headers.get("x-sonaris-request") != "1"
            )
        ):
            return error(403, "FORBIDDEN", "Local requests only")
        if len(request.headers.getlist("idempotency-key")) > 1:
            return error(422, "INVALID_KEY", "Provide one idempotency key")
        if request.method in {"POST", "PUT", "DELETE"}:
            limit = (
                settings.max_bytes + 16384
                if request.url.path == "/api/v1/recordings"
                else 2_000_000
            )
            chunks = bytearray()
            async for chunk in request.stream():
                if len(chunks) + len(chunk) > limit:
                    return error(413, "INPUT_TOO_LARGE", "Request too large")
                chunks.extend(chunk)
            request._body = bytes(chunks)
            del chunks
        started = time.monotonic()
        try:
            response = await call_next(request)
        except Exception:  # noqa: BLE001 - prevent server tracebacks containing user inputs
            response = error(500, "INTERNAL_ERROR", "Internal error")
        token = response.headers.get("X-Request-ID", str(uuid4()))
        response.headers["X-Request-ID"] = token
        response.headers["Cache-Control"] = "no-store"
        logging.getLogger(__name__).info(
            '{"request_id":"%s","status":%d,"duration_ms":%d}',
            token,
            response.status_code,
            (time.monotonic() - started) * 1000,
        )
        return response

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException) -> JSONResponse:
        status = HTTPStatus(exc.status_code)
        return error(status, status.name, status.phrase)

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, exc: RequestValidationError) -> JSONResponse:
        return error(422, "INVALID_REQUEST", "Invalid request")

    @app.exception_handler(Exception)
    async def unexpected(request: Request, exc: Exception) -> JSONResponse:
        return error(500, "INTERNAL_ERROR", "Internal error")

    @app.get("/api/v1/healthz")
    def health() -> Health:
        return Health()

    @app.get("/api/v1/readyz", responses={503: {"model": Error}})
    def readiness() -> Ready:
        report = diagnose(settings)
        if report.status != "ready":
            raise HTTPException(503)
        return Ready(**report.model_dump(), services=queue.status(settings))

    @app.exception_handler(AudioError)
    async def audio_error(request: Request, exc: AudioError) -> JSONResponse:
        return error(exc.status, exc.code, exc.code.replace("_", " ").capitalize())

    routes(app, settings)

    @app.exception_handler(SpatialError)
    async def spatial_error(request: Request, exc: SpatialError) -> JSONResponse:
        return error(exc.status, exc.code, exc.code.replace("_", " ").capitalize())

    spatial_routes(app, settings)

    @app.exception_handler(InferenceError)
    async def inference_error(request: Request, exc: InferenceError) -> JSONResponse:
        message = (
            "Reduce training cells in this component or choose graph"
            if exc.code == "GP_CAP_EXCEEDED"
            else exc.code.replace("_", " ").capitalize()
        )
        return error(exc.status, exc.code, message)

    reconstruction_routes(app, settings)
    scenario_routes(app, settings)
    platform_routes(app, settings)
    return app
