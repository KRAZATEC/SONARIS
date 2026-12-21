"""Select comparable recordings, fit outside the write lock and publish a checked snapshot."""

from collections import defaultdict
from collections.abc import Callable
from datetime import UTC, datetime
from hashlib import sha256
from statistics import fmean
from uuid import UUID, uuid4

from sqlalchemy import Connection

from sonaris.acoustic.models import MAPPING, ModelInfo
from sonaris.config import Settings
from sonaris.inference import InferenceError, Manifest, Page, Request, Sample, Source
from sonaris.inference.field import pack, unpack
from sonaris.storage import engine_for, publish, transaction
from sonaris.storage.spatial import load


def inputs(
    db: Connection, request: Request
) -> tuple[ModelInfo, list[Source], str | None]:
    cfg = request.config
    if cfg.class_id not in MAPPING:
        raise InferenceError("UNKNOWN_CLASS")
    meta = db.exec_driver_sql(
        "SELECT metadata FROM models WHERE id=?", (str(cfg.model_id),)
    ).scalar_one_or_none()
    if meta is None:
        raise InferenceError("MODEL_METADATA_NOT_FOUND", 404)
    model = ModelInfo.model_validate_json(meta)
    # The enum is closed. Never interpolate user text into SQL.
    clock = "r.created_at" if cfg.clock == "created_at" else "r.observed_at_utc"
    rows = db.exec_driver_sql(
        f"""SELECT r.id,r.sha256,r.location_id,{clock},s.preprocessing,
        o.provenance_kind,count(*),avg(o.score)
        FROM recordings r JOIN segments s ON s.recording_id=r.id
        JOIN observations o ON o.segment_id=s.id AND o.model_id=r.model_id
        WHERE r.environment_id=? AND r.location_id IS NOT NULL AND r.model_id=?
        AND o.class_id=? AND o.score_kind='RAW_SCORE'
        AND coalesce(json_extract(r.metadata,'$.input_origin'),'unspecified')=?
        AND {clock}>=? AND {clock}<?
        GROUP BY r.id,s.preprocessing,o.provenance_kind ORDER BY r.id LIMIT 10001""",
        (
            str(request.environment_id),
            str(cfg.model_id),
            cfg.class_id,
            cfg.input_origin,
            cfg.start.isoformat(),
            cfg.end.isoformat(),
        ),
    ).all()
    if len(rows) > 10000:
        raise InferenceError("TOO_MANY_RECORDINGS", 413)
    versions = {r[4] for r in rows}
    if len(versions) > 1 or any(r[5] != model.provenance_kind for r in rows):
        raise InferenceError("INCOMPATIBLE_RECORDINGS")
    sources = [
        Source(
            recording_id=UUID(r[0]),
            sha256=r[1],
            cell_id=UUID(r[2]),
            timestamp=r[3],
            frame_count=r[6],
            score=r[7],
            provenance=r[5],
        )
        for r in rows
    ]
    return model, sources, next(iter(versions), None)


def aggregate(sources: list[Source]) -> list[Sample]:
    groups: dict[UUID, list[Source]] = defaultdict(list)
    for source in sources:
        groups[source.cell_id].append(source)
    return [
        Sample(
            cell_id=key,
            score=fmean(s.score for s in group),
            count=len(group),
            provenance=group[0].provenance,
        )
        for key, group in groups.items()
    ]


def source_digest(sources: list[Source]) -> str:
    return sha256("\n".join(s.model_dump_json() for s in sources).encode()).hexdigest()


def reconstruct(
    settings: Settings,
    request: Request,
    finish: Callable[[Connection, str], None] | None = None,
    artifact_id: UUID | None = None,
    expected: str | None = None,
) -> Manifest:
    from sonaris.inference.estimators import fit

    bundle = load(settings, request.environment_id)
    env = bundle.environment
    with engine_for(settings).connect() as db:
        model, sources, version = inputs(db, request)
    if expected and expected != source_digest(sources):
        raise InferenceError("INPUTS_CHANGED", 409)
    cfg = request.config
    training = aggregate(sources)
    fitted = fit(bundle, training, cfg.parameters, request.seed)
    data = pack(fitted.cells)
    aid = artifact_id or uuid4()
    path = settings.artifact(str(aid))
    digest = sha256(data).hexdigest()
    source_json = [s.model_dump_json() for s in sources]
    manifest = Manifest(
        run_id=uuid4(),
        request=request,
        created_at=datetime.now(UTC),
        geometry_version=env.geometry_version,
        grid_version=env.grid_version,
        graph_version=env.graph.version,
        graph_id=env.graph.id,
        projected_crs=env.projected_crs,
        model_version=model.version,
        model_sha256=model.sha256,
        taxonomy_hash=model.taxonomy_hash,
        preprocessing=version,
        input_sha256=sha256("\n".join(source_json).encode()).hexdigest(),
        recordings=len(sources),
        observed_cells=len(training),
        cell_count=len(fitted.cells),
        supported=sum(c.supported for c in fitted.cells),
        diagnostics=fitted.diagnostics,
        artifact_id=aid,
        artifact_sha256=digest,
    )
    publish(path, data)
    try:
        with transaction(settings) as db:
            if inputs(db, request) != (model, sources, version):
                raise InferenceError("INPUTS_CHANGED", 409)
            run = db.exec_driver_sql
            run(
                """INSERT INTO artifacts(id,sha256,size,media_type,relative_path,retention)
                VALUES (?,?,?,'application/octet-stream',?,'reconstruction')""",
                (
                    str(aid),
                    digest,
                    len(data),
                    path.relative_to(settings.root).as_posix(),
                ),
            )
            run(
                "INSERT INTO reconstructions VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (
                    str(manifest.run_id),
                    str(env.id),
                    str(env.graph.id),
                    env.grid_version,
                    cfg.parameters.method.value,
                    cfg.class_id,
                    cfg.start.isoformat(),
                    cfg.end.isoformat(),
                    request.seed,
                    manifest.model_dump_json(),
                    str(aid),
                ),
            )
            if sources:
                run(
                    "INSERT INTO reconstruction_sources VALUES (?,?,?)",
                    [
                        (str(manifest.run_id), str(s.recording_id), line)
                        for s, line in zip(sources, source_json, strict=True)
                    ],
                )
            if finish:
                finish(db, str(manifest.run_id))
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return manifest


def get_manifest(settings: Settings, rid: UUID) -> Manifest:
    with engine_for(settings).connect() as db:
        raw = db.exec_driver_sql(
            "SELECT manifest FROM reconstructions WHERE id=?", (str(rid),)
        ).scalar_one_or_none()
    if raw is None:
        raise InferenceError("RECONSTRUCTION_NOT_FOUND", 404)
    return Manifest.model_validate_json(raw)


def read_field(settings: Settings, manifest: Manifest) -> bytes:
    try:
        path = settings.artifact(str(manifest.artifact_id))
        if not path.is_file() or path.stat().st_size > 16_000_000:
            raise InferenceError("FIELD_UNAVAILABLE", 409)
        with path.open("rb") as stream:
            data = stream.read(16_000_001)
    except (OSError, ValueError) as exc:
        raise InferenceError("FIELD_UNAVAILABLE", 409) from exc
    if sha256(data).hexdigest() != manifest.artifact_sha256:
        raise InferenceError("FIELD_DAMAGED", 409)
    return data


def page(settings: Settings, rid: UUID, offset: int = 0, limit: int = 100) -> Page:
    manifest = get_manifest(settings, rid)
    return Page(
        manifest=manifest,
        offset=offset,
        cells=unpack(read_field(settings, manifest), offset, limit),
    )


def sources_page(
    settings: Settings, rid: UUID, offset: int, limit: int
) -> list[Source]:
    get_manifest(settings, rid)
    with engine_for(settings).connect() as db:
        return [
            Source.model_validate_json(row[0])
            for row in db.exec_driver_sql(
                "SELECT source FROM reconstruction_sources WHERE run_id=? ORDER BY recording_id LIMIT ? OFFSET ?",
                (str(rid), limit, offset),
            )
        ]
