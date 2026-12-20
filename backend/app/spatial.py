import asyncio
from typing import Annotated
from uuid import UUID

from fastapi import FastAPI, Query, Request, Response
from starlette.concurrency import run_in_threadpool

from sonaris.config import Settings
from sonaris.geospatial import (
    MAX_INPUT,
    Assignment,
    Cell,
    Edge,
    Environment,
    Location,
    Options,
    SpatialError,
)
from sonaris.storage import spatial, transaction

Offset = Annotated[int, Query(ge=0, le=1000000)]
Limit = Annotated[int, Query(ge=1, le=500)]
BODY = {
    "requestBody": {
        "required": True,
        "content": {"application/geo+json": {"schema": {"type": "object"}}},
    }
}


def spatial_routes(app: FastAPI, settings: Settings) -> None:
    busy = asyncio.Lock()

    @app.post("/api/v1/environments", status_code=201, openapi_extra=BODY)
    async def create(
        request: Request, options: Annotated[Options, Query()]
    ) -> Environment:
        if request.headers.get("content-type", "").split(";")[0].lower() not in {
            "application/geo+json",
            "application/json",
        }:
            raise SpatialError("GEOJSON_REQUIRED")
        if busy.locked():
            raise SpatialError("IMPORT_BUSY", 409)
        async with busy:
            body = bytearray()
            async for chunk in request.stream():
                if len(body) + len(chunk) > MAX_INPUT:
                    raise SpatialError("GEOMETRY_LIMIT", 413)
                body.extend(chunk)
            return await run_in_threadpool(
                spatial.import_environment, settings, bytes(body), options
            )

    @app.get("/api/v1/environments/{environment_id}")
    def get(environment_id: UUID) -> Environment:
        return spatial.environment(settings, environment_id)

    @app.get("/api/v1/environments/{environment_id}/cells")
    def cells(
        environment_id: UUID, offset: Offset = 0, limit: Limit = 100
    ) -> list[Cell]:
        get(environment_id)
        return spatial.cells(settings, environment_id, offset, limit)

    @app.get("/api/v1/environments/{environment_id}/edges")
    def edges(
        environment_id: UUID, offset: Offset = 0, limit: Limit = 100
    ) -> list[Edge]:
        return spatial.edges(settings, get(environment_id).graph.id, offset, limit)

    @app.get(
        "/api/v1/artifacts/{artifact_id}",
        response_class=Response,
        responses={200: {"content": {"application/geo+json": {}}}},
    )
    def download(artifact_id: UUID) -> Response:
        return Response(
            spatial.artifact(settings, artifact_id),
            media_type="application/geo+json",
            headers={
                "X-Content-Type-Options": "nosniff",
                "Content-Disposition": f'attachment; filename="{artifact_id}.geojson"',
                "Cache-Control": "no-store",
            },
        )

    @app.put("/api/v1/recordings/{recording_id}/location")
    def place(recording_id: UUID, location: Location) -> Assignment:
        assignment = spatial.locate(settings, location)
        with transaction(settings) as db:
            spatial.assign(db, recording_id, assignment)
        return assignment
