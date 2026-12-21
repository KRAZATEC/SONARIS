from datetime import UTC, datetime
from hashlib import sha256
from threading import Lock
from typing import Annotated
from uuid import UUID

from fastapi import FastAPI, Header, Query, Response
from pydantic import AwareDatetime

from sonaris.application import (
    Experiment,
    ExperimentResult,
    Sampling,
    Spectrum,
    Ticket,
    queue,
    studio,
    world,
)
from sonaris.config import Settings
from sonaris.contracts import Job
from sonaris.inference import InferenceError, Record
from sonaris.sdk import Local
from sonaris.storage import engine_for
from sonaris.storage.sampling import Ranking, recommend
from sonaris.storage.spatial import artifact

Key = Annotated[
    str | None, Header(alias="Idempotency-Key", pattern="^[A-Za-z0-9._:-]{1,128}$")
]


class Observation(Record):
    recording_id: UUID
    cell_id: UUID | None
    observed_at_utc: datetime | None
    start_ms: int
    end_ms: int
    class_id: str
    score: float
    score_kind: str
    provenance_kind: str
    model_id: UUID


class Observations(Record):
    items: list[Observation]
    next_cursor: int | None


def platform_routes(app: FastAPI, settings: Settings) -> None:
    @app.get("/api/v1/world")
    def world_view(scenario_id: UUID | None = None) -> world.World:
        from sonaris.storage.scenarios import MissingScenario

        try:
            return (
                world.from_run(settings, scenario_id)
                if scenario_id
                else world.fixture()
            )
        except MissingScenario as exc:
            raise InferenceError("SCENARIO_NOT_FOUND", 404) from exc
        except LookupError as exc:
            raise InferenceError("RUN_REQUIRED", 409) from exc
        except ImportError as exc:
            raise InferenceError("GEOSPATIAL_UNAVAILABLE", 503) from exc

    @app.post("/api/v1/world/import")
    def import_world(asset: world.Asset) -> world.World:
        try:
            return world.import_scene(asset)
        except ImportError as exc:
            raise InferenceError("GEOSPATIAL_UNAVAILABLE", 503) from exc

    @app.get("/api/v1/studio/demo")
    def preview() -> studio.Demo:
        try:
            return studio.preview()
        except ImportError as exc:
            raise InferenceError("GEOSPATIAL_UNAVAILABLE", 503) from exc

    demo_lock = Lock()

    @app.post("/api/v1/studio/demo/{session_id}", status_code=201)
    def demo(session_id: UUID) -> studio.Demo:
        if not demo_lock.acquire(blocking=False):
            raise InferenceError("DEMO_BUSY", 409)
        try:
            return studio.create(settings, session_id)
        finally:
            demo_lock.release()

    @app.get(
        "/api/v1/studio/fixture",
        response_class=Response,
        responses={200: {"content": {"audio/wav": {}}}},
    )
    def fixture() -> Response:
        return Response(studio.signal(5, 8)[1], media_type="audio/wav")

    @app.get("/api/v1/jobs/{job_id}")
    def job(job_id: UUID) -> Job:
        return queue.get(settings, job_id)

    @app.post("/api/v1/jobs/{job_id}/cancel")
    def cancel(job_id: UUID, key: Key = None) -> Job:
        return queue.cancel(settings, job_id, key)

    @app.post("/api/v1/experiments", status_code=202)
    def experiment(spec: Experiment, key: Key = None) -> Ticket:
        return queue.submit(settings, "experiment", spec, key)

    @app.get("/api/v1/experiments/{experiment_id}/results")
    def results(experiment_id: UUID) -> ExperimentResult:
        return Local(settings).results(experiment_id)

    @app.post("/api/v1/sampling/recommend")
    def sampling(spec: Sampling, key: Key = None) -> Ranking:
        return recommend(
            settings, spec.reconstruction_id, spec.plan, spec.pool, key=key
        )

    @app.get("/api/v1/recordings/{recording_id}/spectrogram")
    def spectrogram(recording_id: UUID) -> Spectrum:
        with engine_for(settings).connect() as db:
            data = db.exec_driver_sql(
                "SELECT data FROM spectra WHERE recording_id=?", (str(recording_id),)
            ).scalar()
        if not data:
            raise InferenceError("SPECTRUM_NOT_FOUND", 404)
        return Spectrum.model_validate_json(data)

    @app.get("/api/v1/observations")
    def observations(
        environment_id: UUID | None = None,
        cell_id: UUID | None = None,
        class_id: Annotated[str | None, Query(max_length=64)] = None,
        start: AwareDatetime | None = None,
        end: AwareDatetime | None = None,
        cursor: Annotated[int, Query(ge=0, lt=2**63)] = 0,
        limit: Annotated[int, Query(ge=1, le=500)] = 100,
    ) -> Observations:
        if start and end and end <= start:
            raise InferenceError("INVALID_INTERVAL")
        sql = """SELECT o.rowid,r.id AS recording_id,r.location_id AS cell_id,r.observed_at_utc,
            s.start_ms,s.end_ms,o.class_id,o.score,o.score_kind,o.provenance_kind,o.model_id
            FROM observations o JOIN segments s ON s.id=o.segment_id JOIN recordings r ON r.id=s.recording_id
            WHERE o.rowid>?"""
        args: list[object] = [cursor]
        for clause, value in (
            ("r.environment_id=?", environment_id),
            ("r.location_id=?", cell_id),
            ("o.class_id=?", class_id),
            ("r.observed_at_utc>=?", start),
            ("r.observed_at_utc<?", end),
        ):
            if value is not None:
                sql += " AND " + clause
                args.append(
                    value.astimezone(UTC).isoformat()
                    if isinstance(value, datetime)
                    else str(value)
                )
        with engine_for(settings).connect() as db:
            rows = (
                db.exec_driver_sql(
                    sql + " ORDER BY o.rowid LIMIT ?", (*args, limit + 1)
                )
                .mappings()
                .all()
            )
        return Observations(
            items=[
                Observation.model_validate(
                    {k: v for k, v in row.items() if k != "rowid"}
                )
                for row in rows[:limit]
            ],
            next_cursor=rows[limit - 1]["rowid"] if len(rows) > limit else None,
        )

    @app.get(
        "/api/v1/artifacts/{artifact_id}",
        response_class=Response,
        responses={
            200: {
                "content": {"application/geo+json": {}, "application/octet-stream": {}}
            }
        },
    )
    def download(artifact_id: UUID) -> Response:
        with engine_for(settings).connect() as db:
            parquet = db.exec_driver_sql(
                "SELECT content,sha256 FROM experiment_files WHERE id=?",
                (str(artifact_id),),
            ).first()
            field = db.exec_driver_sql(
                "SELECT size,sha256 FROM artifacts WHERE id=? AND retention='reconstruction'",
                (str(artifact_id),),
            ).first()
        mime = "application/octet-stream"
        if parquet:
            data, digest = parquet
        elif field:
            size, digest = field
            try:
                path = settings.artifact(str(artifact_id))
                if not 0 < size <= 16_000_000 or path.stat().st_size != size:
                    raise ValueError
                with path.open("rb") as f:
                    data = f.read(size + 1)
            except (ValueError, OSError) as exc:
                raise InferenceError("ARTIFACT_DAMAGED", 409) from exc
        else:
            data = artifact(settings, artifact_id)
            digest = sha256(data).hexdigest()
            mime = "application/geo+json"
        if sha256(data).hexdigest() != digest:
            raise InferenceError("ARTIFACT_DAMAGED", 409)
        return Response(
            data,
            media_type=mime,
            headers={
                "X-Content-Type-Options": "nosniff",
                "Content-Disposition": f'attachment; filename="{artifact_id}"',
                "Cache-Control": "no-store",
            },
        )
