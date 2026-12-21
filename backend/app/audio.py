import asyncio
from collections.abc import AsyncGenerator
from hashlib import sha256
from uuid import UUID, uuid4

from fastapi import FastAPI, HTTPException, Request, Response
from pydantic import BaseModel
from python_multipart.exceptions import MultipartParseError
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser

from backend.app.platform import Key
from sonaris.acoustic.audio import AudioError, Metadata, decode
from sonaris.acoustic.models import MODEL_ID
from sonaris.application import Analysis, Options, Ticket, queue
from sonaris.config import Settings
from sonaris.storage.audio import Result, delete, observations


class Upload(BaseModel):
    recording_id: UUID
    metadata: Metadata
    expires_in_seconds: int = 120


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
    async def upload(request: Request, key: Key = None) -> Upload:
        if busy.locked() or (pending and not key):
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
                    if (
                        not file.filename
                        or any(c in file.filename for c in ("/", chr(92), ":", chr(0)))
                        or len(file.filename) > 200
                    ):
                        raise AudioError("INVALID_FILENAME")
                    raw = await file.read(settings.max_bytes + 1)
                finally:
                    await form.close()
            except (MultiPartException, MultipartParseError) as exc:
                raise AudioError("INVALID_MULTIPART") from exc
            audio = await run_in_threadpool(
                decode, raw, settings.max_bytes, settings.max_seconds
            )
            rid = uuid4()
            if key:
                from sonaris.storage import transaction

                with transaction(settings) as db:
                    rid = UUID(
                        queue.retry(db, key, "upload:" + audio.meta.sha256, str(rid))
                    )
            if pending and rid not in pending:
                raise AudioError("UPLOAD_BUSY", 409)
            if queue.lookup_analysis(settings, rid):
                return Upload(
                    recording_id=rid, metadata=audio.meta, expires_in_seconds=0
                )
            pending[rid] = raw
            asyncio.get_running_loop().call_later(120, pending.pop, rid, None)
            return Upload(recording_id=rid, metadata=audio.meta)

    @app.post("/api/v1/recordings/{recording_id}/analyze", status_code=202)
    async def classify(
        recording_id: UUID, options: Options | None = None, key: Key = None
    ) -> Ticket:
        async with busy:
            raw = pending.get(recording_id)
            digest = (
                sha256(raw).hexdigest()
                if raw
                else await run_in_threadpool(
                    queue.lookup_analysis, settings, recording_id
                )
            )
            if not digest:
                raise AudioError("RECORDING_NOT_FOUND", 404)
            opts = options or Options()
            if opts.model_id not in (None, MODEL_ID):
                raise AudioError("MODEL_UNAVAILABLE", 503)
            ticket = await run_in_threadpool(
                queue.submit,
                settings,
                "analysis",
                Analysis(recording_id=recording_id, options=opts, sha256=digest),
                key,
                raw,
            )
            pending.pop(recording_id, None)
            return ticket

    @app.get("/api/v1/recordings/{recording_id}/observations")
    def get(recording_id: UUID) -> Result:
        return observations(settings, recording_id)

    @app.delete("/api/v1/recordings/{recording_id}", status_code=204)
    async def remove(
        recording_id: UUID, confirm: bool = False, key: Key = None
    ) -> Response:
        if not confirm:
            raise HTTPException(409)
        async with busy:
            if recording_id in pending:
                from sonaris.storage import transaction

                with transaction(settings) as db:
                    queue.retry(db, key, "delete:" + str(recording_id), str(uuid4()))
                pending.pop(recording_id, None)
            else:
                await run_in_threadpool(delete, settings, recording_id, key)
        return Response(status_code=204)
