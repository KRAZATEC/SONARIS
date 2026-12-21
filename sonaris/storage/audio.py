import json
from collections.abc import Callable
from datetime import UTC, datetime
from itertools import pairwise
from typing import Literal
from uuid import UUID, uuid4

import numpy as np
from pydantic import BaseModel
from sqlalchemy import Connection

from sonaris.acoustic.audio import (
    RATE,
    AudioError,
    Features,
    Metadata,
    decode,
    features,
)
from sonaris.acoustic.models import (
    AcousticModel,
    Event,
    Frame,
    Grouping,
    ModelInfo,
    events,
)
from sonaris.application import Spectrum
from sonaris.config import Settings
from sonaris.geospatial import Assignment, Location
from sonaris.storage import engine_for, publish, transaction
from sonaris.storage.spatial import assign, locate


class Result(BaseModel):
    observed_at_utc: datetime | None = None
    location: Assignment | None = None
    schema_version: Literal[1] = 1
    recording_id: UUID
    created_at: datetime
    metadata: Metadata
    features: Features
    model: ModelInfo
    artifact_id: UUID | None
    frames: list[Frame]
    grouping: Grouping
    events: list[Event]


def analyze(
    settings: Settings,
    raw: bytes,
    model: AcousticModel,
    grouping: Grouping,
    *,
    finish: Callable[[Connection, str], None] | None = None,
    artifact_id: UUID | None = None,
    retain: bool = False,
    synthetic_input: bool = False,
    recording_id: UUID | None = None,
    location: Location | None = None,
    observed_at: datetime | None = None,
) -> Result:
    if observed_at is not None:
        if observed_at.utcoffset() is None:
            raise AudioError("TIMEZONE_REQUIRED")
        observed_at = observed_at.astimezone(UTC)

    assignment = locate(settings, location) if location else None
    audio = decode(raw, settings.max_bytes, settings.max_seconds)
    frames = model.predict(np.clip(audio.waveform, -1, 1), RATE)
    m = model.info
    meta = audio.meta
    if synthetic_input:
        meta.input_origin = "synthetic"
    if (
        not frames
        or any(f.end_ms > meta.duration_ms for f in frames)
        or any(b.start_ms <= a.start_ms for a, b in pairwise(frames))
    ):
        raise AudioError("MODEL_OUTPUT", 503)
    rid = str(recording_id or uuid4())
    aid = (artifact_id or uuid4()) if retain else None
    result = Result(
        observed_at_utc=observed_at,
        location=assignment,
        recording_id=UUID(rid),
        metadata=meta,
        model=m,
        features=features(audio),
        frames=frames,
        created_at=datetime.now(UTC),
        grouping=grouping,
        events=events(frames, grouping),
        artifact_id=aid,
    )
    hop = max(160, ((len(audio.waveform) + 511) // 512 + 159) // 160 * 160)
    windows = np.lib.stride_tricks.sliding_window_view(
        np.pad(audio.waveform, (0, 399)), 400
    )[::hop]
    window = np.hanning(400)
    magnitudes = np.abs(np.fft.rfft(windows * window, n=512)) / window.sum()
    spectrum = Spectrum(
        hop_ms=hop // 16,
        frames=magnitudes.round(7).tolist(),
        waveform_peak=np.max(np.abs(windows), axis=1).tolist(),
    )
    path = settings.artifact(str(aid)) if aid else None
    if path:
        publish(path, raw)
    try:
        with transaction(settings) as db:
            run = db.exec_driver_sql
            run(
                "INSERT INTO models VALUES (?,?,?,?,?,?,?) ON CONFLICT(id) DO NOTHING",
                (
                    str(m.id),
                    m.adapter,
                    m.version,
                    m.sha256,
                    m.taxonomy_hash,
                    m.license,
                    m.model_dump_json(),
                ),
            )
            if (
                run("SELECT metadata FROM models WHERE id=?", (str(m.id),)).scalar_one()
                != m.model_dump_json()
            ):
                raise AudioError("MODEL_CONFLICT", 409)
            if path:
                run(
                    "INSERT INTO artifacts(id,sha256,size,media_type,relative_path,retention) VALUES (?,?,?,?,?,?)",
                    (
                        str(aid),
                        meta.sha256,
                        len(raw),
                        "audio/" + meta.format.lower(),
                        path.relative_to(settings.root).as_posix(),
                        "explicit",
                    ),
                )
            run(
                """INSERT INTO recordings(id,sha256,duration_ms,retention,artifact_id,model_id,metadata,features,grouping_config,created_at,observed_at_utc)
                VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    rid,
                    meta.sha256,
                    meta.duration_ms,
                    "explicit" if aid else "discard",
                    str(aid) if aid else None,
                    str(m.id),
                    meta.model_dump_json(),
                    result.features.model_dump_json(),
                    grouping.model_dump_json(),
                    result.created_at.isoformat(),
                    observed_at.isoformat() if observed_at else None,
                ),
            )
            if assignment:
                assign(db, result.recording_id, assignment)
            for f in frames:
                sid = str(uuid4())
                run(
                    "INSERT INTO segments VALUES (?,?,?,?,?,?)",
                    (
                        sid,
                        rid,
                        f.start_ms,
                        f.end_ms,
                        meta.preprocessing,
                        json.dumps(f.raw),
                    ),
                )
                run(
                    "INSERT INTO observations VALUES (?,?,?,?,?,?,?)",
                    [
                        (
                            sid,
                            key,
                            value,
                            str(m.id),
                            f.score_kind.value,
                            m.provenance_kind.value,
                            json.dumps(meta.flags),
                        )
                        for key, value in f.scores.items()
                    ],
                )
            run("INSERT INTO spectra VALUES(?,?)", (rid, spectrum.model_dump_json()))
            if finish:
                finish(db, rid)
    except BaseException:
        if path:
            path.unlink(missing_ok=True)
        raise
    return result


def observations(settings: Settings, recording_id: UUID) -> Result:
    rid = str(recording_id)
    with engine_for(settings).connect() as db:
        db.exec_driver_sql("BEGIN")
        row = (
            db.exec_driver_sql(
                "SELECT r.*,m.metadata AS model FROM recordings r JOIN models m ON m.id=r.model_id WHERE r.id=?",
                (rid,),
            )
            .mappings()
            .first()
        )
        if row is None:
            raise AudioError("RECORDING_NOT_FOUND", 404)
        frames = []
        # SQLite JSON aggregation rounds some REAL values during string conversion.
        scores: dict[str, dict[str, float]] = {}
        for sid, name, value in db.exec_driver_sql(
            """SELECT s.id,o.class_id,o.score FROM segments s
            JOIN observations o ON o.segment_id=s.id WHERE s.recording_id=?""",
            (rid,),
        ):
            scores.setdefault(sid, {})[name] = value
        for sid, start, end, raw in db.exec_driver_sql(
            "SELECT id,start_ms,end_ms,raw_scores FROM segments WHERE recording_id=? ORDER BY start_ms",
            (rid,),
        ):
            frames.append(
                Frame(
                    start_ms=start,
                    end_ms=end,
                    raw=json.loads(raw),
                    scores=scores[sid],
                )
            )
        config = Grouping.model_validate_json(row["grouping_config"])
        return Result(
            observed_at_utc=row["observed_at_utc"],
            location=Assignment(
                environment_id=row["environment_id"],
                cell_id=row["location_id"],
                longitude=row["longitude"],
                latitude=row["latitude"],
            )
            if row["environment_id"]
            else None,
            recording_id=recording_id,
            created_at=row["created_at"],
            metadata=Metadata.model_validate_json(row["metadata"]),
            features=Features.model_validate_json(row["features"]),
            model=ModelInfo.model_validate_json(row["model"]),
            artifact_id=row["artifact_id"],
            frames=frames,
            grouping=config,
            events=events(frames, config),
        )


def delete(settings: Settings, recording_id: UUID, key: str | None = None) -> None:
    from sonaris.application.queue import retry, spool

    derived = []
    with transaction(settings) as db:
        operation = str(uuid4())
        if retry(db, key, "delete:" + str(recording_id), operation) != operation:
            return
        pending = db.exec_driver_sql(
            "SELECT id FROM jobs WHERE kind='analysis' AND json_extract(payload,'$.recording_id')=?",
            (str(recording_id),),
        ).scalar()
        if pending:
            db.exec_driver_sql(
                "UPDATE jobs SET status='cancelled',expires=NULL,payload='{}',updated=? WHERE id=?",
                (datetime.now(UTC).timestamp(), pending),
            )
            spool(settings, UUID(pending)).unlink(missing_ok=True)
            return
        row = db.exec_driver_sql(
            "SELECT artifact_id FROM recordings WHERE id=?", (str(recording_id),)
        ).first()
        if row is None:
            raise AudioError("RECORDING_NOT_FOUND", 404)
        runs = db.exec_driver_sql(
            """SELECT r.id,r.artifact_id FROM reconstructions r
            JOIN reconstruction_sources s ON s.run_id=r.id WHERE s.recording_id=?""",
            (str(recording_id),),
        ).all()
        for run_id, aid in runs:
            derived.append(settings.artifact(aid))
            db.exec_driver_sql("DELETE FROM reconstructions WHERE id=?", (run_id,))
            db.exec_driver_sql("DELETE FROM artifacts WHERE id=?", (aid,))
            db.exec_driver_sql("DELETE FROM jobs WHERE result=?", (run_id,))
        db.exec_driver_sql("DELETE FROM jobs WHERE result=?", (str(recording_id),))
        db.exec_driver_sql("DELETE FROM recordings WHERE id=?", (str(recording_id),))
        if row[0]:
            db.exec_driver_sql("DELETE FROM artifacts WHERE id=?", (row[0],))
            derived.append(settings.artifact(row[0]))
    for path in derived:
        path.unlink(missing_ok=True)
