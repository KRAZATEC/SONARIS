"""Single-slot SQLite lease. Completion participates in the result transaction."""

import json
import time
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from uuid import UUID, uuid4, uuid5

from sqlalchemy import Connection, RowMapping

from sonaris.application import Availability, Ticket
from sonaris.config import Settings, checked
from sonaris.contracts import Job
from sonaris.inference import InferenceError, Record
from sonaris.storage import engine_for, publish, transaction

LEASE = 15
LIMIT = 8


def utc(value: float) -> datetime:
    return datetime.fromtimestamp(value, UTC)


def status(settings: Settings) -> Availability:
    with engine_for(settings).connect() as db:
        ml = db.exec_driver_sql(
            "SELECT ml FROM worker WHERE expires>?", (time.time(),)
        ).scalar()
        counts = {
            name: n
            for name, n in db.exec_driver_sql(
                "SELECT status,count(*) FROM jobs GROUP BY status"
            )
        }
    return Availability(
        worker_available=ml is not None,
        model_available=bool(ml),
        queued=counts.get("queued", 0),
        running=counts.get("running", 0),
    )


def get(settings: Settings, jid: UUID) -> Job:
    with engine_for(settings).connect() as db:
        r = (
            db.exec_driver_sql("SELECT * FROM jobs WHERE id=?", (str(jid),))
            .mappings()
            .first()
        )
    if not r:
        raise InferenceError("JOB_NOT_FOUND", 404)
    return Job(
        id=jid,
        type=r["kind"],
        status=r["status"],
        input_fingerprint=r["fingerprint"],
        attempts=r["attempts"],
        worker_id=r["owner"],
        progress={"running": 0.1, "succeeded": 1.0}.get(r["status"], 0.0),
        error_code=r["error"],
        result_id=r["result"],
        created_at=utc(r["created"]),
        updated_at=utc(r["updated"]),
        lease_until=utc(r["expires"]) if r["expires"] else None,
        heartbeat_at=utc(r["heartbeat"]) if r["heartbeat"] else None,
    )


def spool(settings: Settings, jid: UUID) -> Path:
    return checked(settings.root / "processing" / str(jid))


def artifact_id(jid: UUID, attempt: int) -> UUID:
    return uuid5(jid, str(attempt))


def retry(db: Connection, key: str | None, digest: str, operation: str) -> str:
    if key is None:
        return operation
    db.exec_driver_sql(
        "INSERT INTO retries VALUES(?,?,?) ON CONFLICT(key) DO NOTHING",
        (key, digest, operation),
    )
    old = db.exec_driver_sql(
        "SELECT fingerprint,operation FROM retries WHERE key=?", (key,)
    ).one()
    if old[0] != digest:
        raise InferenceError("IDEMPOTENCY_CONFLICT", 409)
    return str(old[1])


def submit(
    settings: Settings,
    kind: str,
    request: Record,
    key: str | None = None,
    raw: bytes | None = None,
    version: str = "",
) -> Ticket:
    payload = request.model_dump_json()
    digest = sha256((kind + ":" + payload + ":" + version).encode()).hexdigest()
    jid = uuid4()
    try:
        with transaction(settings) as db:
            run = db.exec_driver_sql
            existing = run(
                "SELECT id FROM jobs WHERE fingerprint=? AND status in ('queued','running','succeeded')",
                (digest,),
            ).scalar()
            selected = retry(db, key, digest, existing or str(jid))
            if selected != str(jid):
                if not run("SELECT 1 FROM jobs WHERE id=?", (selected,)).scalar():
                    raise InferenceError("RESULT_REMOVED", 409)
                return Ticket(job_id=UUID(selected))
            now = time.time()
            ml = run("SELECT ml FROM worker WHERE expires>?", (now,)).scalar()
            if ml is None:
                raise InferenceError("WORKER_UNAVAILABLE", 503)
            if kind == "analysis" and not ml:
                raise InferenceError("MODEL_UNAVAILABLE", 503)
            if (
                run(
                    "SELECT count(*) FROM jobs WHERE status IN ('queued','running')"
                ).scalar_one()
                >= LIMIT
            ):
                raise InferenceError("QUEUE_FULL", 503)
            if kind == "analysis":
                rid = json.loads(payload)["recording_id"]
                if run(
                    "SELECT 1 FROM recordings WHERE id=? UNION SELECT 1 FROM jobs WHERE kind='analysis' AND json_extract(payload,'$.recording_id')=?",
                    (rid, rid),
                ).scalar():
                    raise InferenceError("RECORDING_CONFLICT", 409)
                if raw is None:
                    raise InferenceError("UPLOAD_EXPIRED", 404)
                publish(spool(settings, jid), raw)
            run(
                "INSERT INTO jobs(id,kind,version,fingerprint,payload,status,created,updated) VALUES(?,?,?,?,?,'queued',?,?)",
                (str(jid), kind, version, digest, payload, now, now),
            )
    except BaseException:
        if raw is not None:
            spool(settings, jid).unlink(missing_ok=True)
        raise
    return Ticket(job_id=jid)


def cancel(settings: Settings, jid: UUID, key: str | None = None) -> Job:
    with transaction(settings) as db:
        if not db.exec_driver_sql(
            "SELECT 1 FROM jobs WHERE id=?", (str(jid),)
        ).scalar():
            raise InferenceError("JOB_NOT_FOUND", 404)
        retry(db, key, "cancel:" + str(jid), str(jid))
        db.exec_driver_sql(
            "UPDATE jobs SET status='cancelled',expires=NULL,updated=?,payload='{}' WHERE id=? AND status IN ('queued','running')",
            (time.time(), str(jid)),
        )
    job = get(settings, jid)
    if job.status == "cancelled":
        spool(settings, jid).unlink(missing_ok=True)
    return job


def register(settings: Settings, owner: UUID, ml: bool) -> bool:
    with transaction(settings) as db:
        now = time.time()
        changed = db.exec_driver_sql(
            """INSERT INTO worker VALUES(1,?,?,?) ON CONFLICT(id) DO UPDATE SET
            owner=excluded.owner,expires=excluded.expires,ml=excluded.ml WHERE worker.expires<=? OR worker.owner=excluded.owner""",
            (str(owner), now + LEASE, ml, now),
        )
        if not changed.rowcount:
            return False
        expired = db.exec_driver_sql(
            "UPDATE jobs SET status='failed',payload='{}',error='JOB_TIMEOUT',expires=NULL,updated=? WHERE status IN ('queued','running') AND created<? RETURNING id",
            (now, now - 1800),
        ).all()
        for (jid,) in expired:
            spool(settings, UUID(jid)).unlink(missing_ok=True)
        db.exec_driver_sql(
            "UPDATE jobs SET heartbeat=?,updated=?,expires=? WHERE owner=? AND status='running' AND expires>?",
            (now, now, now + LEASE, str(owner), now),
        )
        return True


def claim(settings: Settings, owner: UUID) -> RowMapping | None:
    with transaction(settings) as db:
        run = db.exec_driver_sql
        now = time.time()
        if not run(
            "SELECT 1 FROM worker WHERE owner=? AND expires>?", (str(owner), now)
        ).scalar():
            return None
        exhausted = run(
            """UPDATE jobs SET status=CASE WHEN attempts>=3 THEN 'failed' ELSE 'queued' END,
            payload=CASE WHEN attempts>=3 THEN '{}' ELSE payload END,error=CASE WHEN attempts>=3 THEN 'LEASE_EXHAUSTED' END,owner=NULL,expires=NULL,updated=?
            WHERE status='running' AND expires<=? RETURNING id,status""",
            (now, now),
        ).first()
        if exhausted and exhausted[1] == "failed":
            spool(settings, UUID(exhausted[0])).unlink(missing_ok=True)
        if run("SELECT 1 FROM jobs WHERE status='running'").scalar():
            return None
        return (
            run(
                """UPDATE jobs SET status='running',attempts=attempts+1,owner=?,expires=?,heartbeat=?,updated=?
            WHERE id=(SELECT id FROM jobs WHERE status='queued' ORDER BY created,id LIMIT 1) RETURNING *""",
                (str(owner), now + LEASE, now, now),
            )
            .mappings()
            .first()
        )


def finish(
    db: Connection, row: RowMapping, result: str | None, error: str | None = None
) -> None:
    now = time.time()
    changed = db.exec_driver_sql(
        """UPDATE jobs SET status=?,result=?,error=?,updated=?,expires=NULL,payload='{}'
        WHERE id=? AND owner=? AND attempts=? AND status='running' AND expires>?""",
        (
            "failed" if error else "succeeded",
            result,
            error,
            now,
            row["id"],
            row["owner"],
            row["attempts"],
            now,
        ),
    )
    if not changed.rowcount:
        raise InferenceError("LEASE_LOST", 409)


def lookup_analysis(settings: Settings, rid: UUID) -> str | None:
    with engine_for(settings).connect() as db:
        r = db.exec_driver_sql(
            "SELECT payload FROM jobs WHERE kind='analysis' AND json_extract(payload,'$.recording_id')=?",
            (str(rid),),
        ).scalar()
        if r:
            return str(json.loads(r)["sha256"])
        return db.exec_driver_sql(
            "SELECT sha256 FROM recordings WHERE id=?", (str(rid),)
        ).scalar()
