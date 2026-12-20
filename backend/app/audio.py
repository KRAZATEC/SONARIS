import asyncio
from collections.abc import AsyncGenerator
from uuid import UUID, uuid4

from fastapi import FastAPI, Request, Response
from pydantic import AwareDatetime, BaseModel, ConfigDict
from python_multipart.exceptions import MultipartParseError
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser

from sonaris.acoustic.audio import AudioError, Metadata, decode
from sonaris.acoustic.models import Grouping, Yamnet
from sonaris.config import Settings
from sonaris.geospatial import Location
from sonaris.storage.audio import Result, analyze, delete, observations


class Upload(BaseModel):
    recording_id: UUID
    metadata: Metadata
    expires_in_seconds: int = 120


class Options(BaseModel):
    observed_at: AwareDatetime | None = None
    location: Location | None = None
    model_config = ConfigDict(extra="forbid")
    retain_raw: bool = False
    synthetic_input: bool = False
    grouping: Grouping = Grouping()
    model_id: UUID | None = None


FORM = {
    "requestBody": {
        "required": True,
        "content": {
            "multipart/form-data": {
                "schema": {
                    "type": "object",
                    "required": ["file"],
                    "properties": {"file": {"type": "string", "format": "binary"}},
                }
            }
        },
    }
}


def routes(app: FastAPI, settings: Settings) -> None:
    pending: dict[UUID, bytes] = {}
    busy = asyncio.Lock()

    @app.post("/api/v1/recordings", status_code=201, openapi_extra=FORM)
    async def upload(request: Request) -> Upload:
        if busy.locked() or pending:
            raise AudioError("UPLOAD_BUSY", 409)
        async with busy:
            if (
                request.headers.get("content-type", "").split(";")[0].lower()
                != "multipart/form-data"
            ):
                raise AudioError("INVALID_MULTIPART")
            # Bound even chunked bodies before allocating any multipart spool.
            limit = settings.max_bytes + 16384
            body = bytearray()
            async for chunk in request.stream():
                if len(body) + len(chunk) > limit:
                    raise AudioError("UPLOAD_LIMIT", 413)
                body.extend(chunk)

            async def chunks() -> AsyncGenerator[bytes]:
                yield bytes(body)
                yield b""

            parser = MultiPartParser(
                request.headers, chunks(), max_files=1, max_fields=0
            )
            parser.spool_max_size = limit
            try:
                form = await parser.parse()
                try:
                    file = form.get("file")
                    if not isinstance(file, UploadFile):
                        raise AudioError("INVALID_MULTIPART")
                    raw = await file.read(settings.max_bytes + 1)
                finally:
                    await form.close()
            except (MultiPartException, MultipartParseError) as exc:
                raise AudioError("INVALID_MULTIPART") from exc
            audio = await run_in_threadpool(
                decode, raw, settings.max_bytes, settings.max_seconds
            )
            rid = uuid4()
            pending[rid] = raw
            asyncio.get_running_loop().call_later(120, pending.pop, rid, None)
            return Upload(recording_id=rid, metadata=audio.meta)

    def process(rid: UUID, raw: bytes, options: Options) -> Result:
        return analyze(
            settings,
            raw,
            Yamnet(settings, options.model_id),
            options.grouping,
            retain=options.retain_raw,
            synthetic_input=options.synthetic_input,
            location=options.location,
            observed_at=options.observed_at,
            recording_id=rid,
        )

    @app.post("/api/v1/recordings/{recording_id}/analyze")
    async def classify(recording_id: UUID, options: Options | None = None) -> Result:
        if busy.locked():
            raise AudioError("UPLOAD_BUSY", 409)
        async with busy:
            raw = pending.pop(recording_id, None)
            if raw is None:
                raise AudioError("RECORDING_NOT_FOUND", 404)
            return await run_in_threadpool(
                process, recording_id, raw, options or Options()
            )

    @app.get("/api/v1/recordings/{recording_id}/observations")
    def get(recording_id: UUID) -> Result:
        return observations(settings, recording_id)

    @app.delete("/api/v1/recordings/{recording_id}", status_code=204)
    async def remove(recording_id: UUID) -> Response:
        if pending.pop(recording_id, None) is None:
            await run_in_threadpool(delete, settings, recording_id)
        return Response(status_code=204)
