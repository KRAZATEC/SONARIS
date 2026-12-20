import asyncio
from uuid import UUID

from fastapi import FastAPI, Response
from starlette.concurrency import run_in_threadpool

from backend.app.spatial import Limit, Offset
from sonaris.config import Settings
from sonaris.contracts import UncertaintyKind
from sonaris.inference import InferenceError, Manifest, Page, Record, Request, Source
from sonaris.storage import reconstruction as store


class Uncertainty(Record):
    cell_id: UUID
    supported: bool
    uncertainty_kind: UncertaintyKind
    uncertainty: float | None
    reason: str | None


class Layer(Record):
    run_id: UUID
    offset: int
    calibrated: bool = False
    cells: list[Uncertainty]


def reconstruction_routes(app: FastAPI, settings: Settings) -> None:
    busy = asyncio.Lock()

    @app.post("/api/v1/reconstructions", status_code=201)
    async def create(request: Request) -> Manifest:
        if busy.locked():
            raise InferenceError("RECONSTRUCTION_BUSY", 409)
        async with busy:
            return await run_in_threadpool(store.reconstruct, settings, request)

    @app.get("/api/v1/reconstructions/{run_id}")
    def field(run_id: UUID, offset: Offset = 0, limit: Limit = 100) -> Page:
        return store.page(settings, run_id, offset, limit)

    @app.get("/api/v1/reconstructions/{run_id}/sources")
    def sources(run_id: UUID, offset: Offset = 0, limit: Limit = 100) -> list[Source]:
        return store.sources_page(settings, run_id, offset, limit)

    @app.get("/api/v1/reconstructions/{run_id}/uncertainty")
    def uncertainty(run_id: UUID, offset: Offset = 0, limit: Limit = 100) -> Layer:
        data = store.page(settings, run_id, offset, limit)
        return Layer(
            run_id=run_id,
            offset=offset,
            cells=[
                Uncertainty(
                    cell_id=p.cell_id,
                    supported=p.supported,
                    uncertainty_kind=p.uncertainty_kind,
                    uncertainty=p.uncertainty,
                    reason=p.reason,
                )
                for p in data.cells
            ],
        )

    @app.get(
        "/api/v1/reconstructions/{run_id}/artifact",
        response_class=Response,
        responses={200: {"content": {"application/octet-stream": {}}}},
    )
    def download(run_id: UUID) -> Response:
        manifest = store.get_manifest(settings, run_id)
        return Response(
            store.read_field(settings, manifest),
            media_type="application/octet-stream",
            headers={
                "Cache-Control": "no-store",
                "Content-Disposition": f'attachment; filename="{manifest.artifact_id}.npz"',
                "X-Content-Type-Options": "nosniff",
            },
        )
