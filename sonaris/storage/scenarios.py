from collections.abc import Callable
from datetime import UTC, datetime
from hashlib import sha256
from uuid import UUID, uuid4

from sqlalchemy import Connection

from sonaris.config import Settings
from sonaris.contracts import Job, JobStatus
from sonaris.physics import Frozen
from sonaris.simulation import Comparison, Scenario, compare
from sonaris.storage import transaction


class Saved(Frozen):
    scenario_id: UUID
    input_fingerprint: str


class Completed(Frozen):
    job_id: UUID
    scenario_id: UUID
    job: Job


class MissingScenario(Exception):
    pass


def save(settings: Settings, spec: Scenario, retry_key: str | None = None) -> Saved:
    key = spec.fingerprint
    with transaction(settings) as db:
        db.exec_driver_sql(
            "INSERT INTO scenarios(id,fingerprint,spec) VALUES(?,?,?) ON CONFLICT(fingerprint) DO NOTHING",
            (str(uuid4()), key, spec.model_dump_json()),
        )
        sid = db.exec_driver_sql(
            "SELECT id FROM scenarios WHERE fingerprint=?", (key,)
        ).scalar_one()
        from sonaris.application.queue import retry

        retry(db, retry_key, "scenario:" + key, sid)
    return Saved(scenario_id=UUID(sid), input_fingerprint=key)


def load(settings: Settings, sid: UUID) -> Scenario:
    with transaction(settings) as db:
        row = db.exec_driver_sql(
            "SELECT spec,fingerprint FROM scenarios WHERE id=?", (str(sid),)
        ).first()
    if not row:
        raise MissingScenario
    spec = Scenario.model_validate_json(row.spec)
    if spec.fingerprint != row.fingerprint:
        raise RuntimeError("Scenario checksum mismatch")
    return spec


def run(
    settings: Settings,
    sid: UUID,
    finish: Callable[[Connection, str], None] | None = None,
) -> Completed:
    spec = load(settings, sid)
    started = datetime.now(UTC)
    payload = compare(spec).model_dump_json()
    job = Job(
        id=uuid4(),
        type="simulation",
        status=JobStatus.SUCCEEDED,
        input_fingerprint=spec.fingerprint,
        progress=1,
        attempts=1,
        result_id=uuid4(),
        created_at=started,
        updated_at=datetime.now(UTC),
    )
    with transaction(settings) as db:
        db.exec_driver_sql(
            "INSERT INTO simulation_results(scenario_id,job,comparison,checksum) VALUES(?,?,?,?) ON CONFLICT(scenario_id) DO NOTHING",
            (
                str(sid),
                job.model_dump_json(),
                payload,
                sha256(payload.encode()).hexdigest(),
            ),
        )
        raw = db.exec_driver_sql(
            "SELECT job FROM simulation_results WHERE scenario_id=?", (str(sid),)
        ).scalar_one()
        if finish:
            finish(db, str(sid))
    saved = Job.model_validate_json(raw)
    return Completed(job_id=saved.id, scenario_id=sid, job=saved)


def result(settings: Settings, sid: UUID) -> Comparison:
    spec = load(settings, sid)
    with transaction(settings) as db:
        row = db.exec_driver_sql(
            "SELECT comparison,checksum FROM simulation_results WHERE scenario_id=?",
            (str(sid),),
        ).first()
    if not row:
        raise LookupError
    if sha256(row.comparison.encode()).hexdigest() != row.checksum:
        raise RuntimeError("Result checksum mismatch")
    comparison = Comparison.model_validate_json(row.comparison)
    if comparison.spec != spec or comparison.input_fingerprint != spec.fingerprint:
        raise RuntimeError("Result mismatch")
    return comparison
