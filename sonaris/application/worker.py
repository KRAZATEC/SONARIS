"""Bounded local worker. Only the lease holder may commit a result."""

import logging
import time
from hashlib import sha256
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
from uuid import UUID, uuid4

from sqlalchemy import Connection, RowMapping
from sqlalchemy.exc import SQLAlchemyError

from sonaris.acoustic.audio import AudioError
from sonaris.acoustic.models import MODEL_ID, Yamnet, verified
from sonaris.application import Analysis, Experiment, Simulation, queue
from sonaris.config import Settings, checked
from sonaris.geospatial import SpatialError
from sonaris.inference import InferenceError, Request
from sonaris.storage import audio, reconstruction, scenarios, transaction


def available(settings: Settings) -> bool:
    try:
        verified(settings.artifact(str(MODEL_ID)))
        return find_spec("tensorflow") is not None
    except (OSError, ValueError, AudioError):
        return False


def execute(settings: Settings, row: RowMapping) -> None:
    jid = UUID(row["id"])
    payload = row["payload"]
    aid = queue.artifact_id(jid, row["attempts"])

    def complete(db: Connection, result: str) -> None:
        queue.finish(db, row, result)

    def checkpoint() -> None:
        job = queue.get(settings, jid)
        if job.status != "running" or job.attempts != row["attempts"]:
            raise InferenceError("LEASE_LOST", 409)

    checkpoint()
    match row["kind"]:
        case "simulation":
            scenarios.run(
                settings, Simulation.model_validate_json(payload).scenario_id, complete
            )
        case "analysis":
            request = Analysis.model_validate_json(payload)
            opts = request.options
            with queue.spool(settings, jid).open("rb") as f:
                raw = f.read(settings.max_bytes + 1)
            if sha256(raw).hexdigest() != request.sha256:
                raise AudioError("INPUT_DAMAGED")
            model = Yamnet(settings, opts.model_id)
            checkpoint()
            audio.analyze(
                settings,
                raw,
                model,
                opts.grouping,
                retain=opts.retain_raw,
                synthetic_input=opts.synthetic_input,
                recording_id=request.recording_id,
                location=opts.location,
                observed_at=opts.observed_at,
                finish=complete,
                artifact_id=aid,
            )
        case "reconstruction":
            reconstruction.reconstruct(
                settings,
                Request.model_validate_json(payload),
                complete,
                aid,
                row["version"],
            )
        case "experiment":
            from benchmark.runner import run

            spec = Experiment.model_validate_json(payload)
            with TemporaryDirectory(
                dir=settings.root, prefix=f".experiment-{aid}-"
            ) as temp:
                root = Path(temp) / "outputs"

                def export(db: Connection, result: str) -> None:
                    content = (root / "curves.parquet").read_bytes()
                    db.exec_driver_sql(
                        "INSERT INTO experiment_files VALUES(?,?,?,?)",
                        (str(aid), result, sha256(content).hexdigest(), content),
                    )
                    complete(db, result)

                run(
                    settings,
                    spec.config,
                    spec.seed,
                    root,
                    checkpoint=checkpoint,
                    finish=export,
                )
        case _:
            raise InferenceError("UNKNOWN_JOB")


def remove_staging(directory: Path) -> None:
    # Only files the benchmark exporter can create in its own attempt directory.
    root = checked(directory / "outputs")
    evaluator = checked(root / "evaluator")
    if evaluator.exists():
        for path in evaluator.glob("layout-??-truth.json"):
            checked(path).unlink()
        evaluator.rmdir()
    if root.exists():
        for pattern in (
            "layout-??.geojson",
            "layout-??-split.json",
            "curves.json",
            "curves.parquet",
            "curves.csv",
            "selections.json",
            "curves.svg",
            "manifest.json",
            "summary.json",
        ):
            for path in root.glob(pattern):
                checked(path).unlink()
        root.rmdir()
    directory.rmdir()


def cleanup(settings: Settings) -> None:
    # Only managed spool files and uncommitted attempt IDs. Never sweep user artifacts.
    with transaction(settings) as db:
        directory = checked(settings.root / "processing")
        for path in directory.glob("*"):
            if path.name.startswith(".stage-"):
                # Submission and recovery both hold BEGIN IMMEDIATE here.
                checked(path).unlink(missing_ok=True)
                continue
            try:
                UUID(path.name)
            except ValueError:
                continue
            if not db.exec_driver_sql(
                "SELECT 1 FROM jobs WHERE id=? AND status IN ('queued','running')",
                (path.name,),
            ).scalar():
                checked(path).unlink(missing_ok=True)
        for jid, n, status in db.exec_driver_sql(
            "SELECT id,attempts,status FROM jobs WHERE kind IN ('analysis','reconstruction','experiment') AND attempts>0"
        ):
            for attempt in range(1, n + 1):
                if attempt == n and status == "running":
                    continue
                aid = queue.artifact_id(UUID(jid), attempt)
                path = settings.artifact(str(aid))
                if attempt != n or status != "succeeded":
                    path.unlink(missing_ok=True)
                for temp in path.parent.glob(f".stage-{aid}-*"):
                    checked(temp).unlink(missing_ok=True)
                for orphan in settings.root.glob(f".experiment-{aid}-*"):
                    remove_staging(checked(orphan))


def step(settings: Settings, owner: UUID) -> bool:
    row = queue.claim(settings, owner)
    if row is None:
        return False
    start = time.monotonic()
    try:
        execute(settings, row)
    except Exception as exc:  # noqa: BLE001 - isolate engine failures from other jobs
        code = (
            exc.code
            if isinstance(exc, (AudioError, SpatialError, InferenceError))
            else "DEPENDENCY_UNAVAILABLE"
            if isinstance(exc, ImportError)
            else "JOB_FAILED"
        )
        try:
            with transaction(settings) as db:
                queue.finish(db, row, None, code)
        except InferenceError:
            pass  # Cancellation or a later attempt owns this row.
    finally:
        cleanup(settings)
        logging.getLogger(__name__).info(
            '{"job_id":"%s","duration_ms":%d}',
            row["id"],
            (time.monotonic() - start) * 1000,
        )
    return True


def serve(
    settings: Settings,
    once: bool = False,
    owner: UUID | None = None,
    *,
    stop: Event | None = None,
) -> None:
    identity = owner or uuid4()
    ml = available(settings)
    if not queue.register(settings, identity, ml):
        raise InferenceError("WORKER_BUSY", 409)
    done = stop if stop is not None else Event()

    def pulse() -> None:
        while not done.wait(queue.LEASE / 3):
            try:
                if not queue.register(settings, identity, ml):
                    done.set()
            except (SQLAlchemyError, OSError, ValueError):
                done.set()

    thread = Thread(target=pulse, daemon=True)
    thread.start()
    try:
        cleanup(settings)
        while not done.is_set():
            worked = step(settings, identity)
            if once:
                break
            if not worked:
                done.wait(0.5)
    finally:
        done.set()
        thread.join()
        cleanup(settings)
        with transaction(settings) as db:
            db.exec_driver_sql("DELETE FROM worker WHERE owner=?", (str(identity),))
