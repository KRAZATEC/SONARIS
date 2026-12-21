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
from backend.app.reconstruction import reconstruction_routes
from backend.app.scenarios import scenario_routes
from backend.app.spatial import spatial_routes
from sonaris.acoustic.audio import AudioError
from sonaris.config import Settings
from sonaris.geospatial import SpatialError
from sonaris.inference import InferenceError
from sonaris.storage import Diagnostics, diagnose


class Error(BaseModel):
    code: str
    message: str
    request_id: UUID = Field(default_factory=uuid4)
    details: dict[str, str] | None = None


class Health(BaseModel):
    schema_version: Literal[1] = 1
    status: Literal["ok"] = "ok"


def error(status: int, code: str, message: str) -> JSONResponse:
    body = Error(code=code, message=message)
    return JSONResponse(
        body.model_dump(mode="json", exclude_none=True), status_code=status
    )


def create_app() -> FastAPI:
    settings = Settings.load()
    app = FastAPI(
        title="SONARIS",
        version="1",
        openapi_url="/api/v1/openapi.json",
        docs_url=None,
        redoc_url=None,
    )

    @app.middleware("http")
    async def local_only(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        host = request.headers.get("host", "")
        origin = request.headers.get("origin")
        if host.split(":")[0] not in {"localhost", "127.0.0.1"} or (
            origin and origin != f"http://{host}"
        ):
            return error(403, "FORBIDDEN", "Local requests only")
        return await call_next(request)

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
    def readiness() -> Diagnostics:
        report = diagnose(settings)
        if report.status != "ready":
            raise HTTPException(503)
        return report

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
    return app
