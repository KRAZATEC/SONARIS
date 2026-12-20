from hashlib import sha256
from pathlib import Path
from uuid import UUID, uuid4

from sonaris.config import Settings, checked
from sonaris.inference import InferenceError, Record
from sonaris.inference.field import unpack
from sonaris.sampling import VERSION, Choice, Plan, Pool, select
from sonaris.storage import transaction
from sonaris.storage.reconstruction import get_manifest, read_field
from sonaris.storage.spatial import load


class Ranking(Record):
    schema_version: int = 1
    version: str = VERSION
    id: UUID
    reconstruction_id: UUID
    candidate_hash: str
    plan: Plan
    choices: list[Choice]
    spent: float
    reason: str | None


def read_local(path: Path, cap: int) -> bytes:
    if (
        str(path).startswith(("\\\\", "//"))
        or ".." in path.parts
        or not checked(path.absolute()).is_file()
    ):
        raise InferenceError("INVALID_LOCAL_FILE")
    with path.open("rb") as src:
        raw = src.read(cap + 1)
    if len(raw) > cap:
        raise InferenceError("INPUT_TOO_LARGE", 413)
    return raw


def recommend(settings: Settings, rid: UUID, plan: Plan, pool: Pool) -> Ranking:
    manifest = get_manifest(settings, rid)
    field = unpack(read_field(settings, manifest), 0, manifest.cell_count)
    grid = load(settings, manifest.request.environment_id)
    choices = select(grid.cells, field, pool, plan)
    fingerprint = sha256(pool.model_dump_json().encode()).hexdigest()
    ranking = Ranking(
        id=uuid4(),
        reconstruction_id=rid,
        candidate_hash=fingerprint,
        plan=plan,
        choices=choices,
        spent=choices[-1].cumulative_cost if choices else 0,
        reason=None if choices else "NO_ELIGIBLE_CANDIDATES",
    )
    with transaction(settings) as db:
        db.exec_driver_sql(
            "INSERT INTO sampling_runs(id,reconstruction_id,candidate_hash,budget,policy,seed,ranking) VALUES (?,?,?,?,?,?,?)",
            (
                str(ranking.id),
                str(rid),
                fingerprint,
                plan.budget,
                plan.policy.value,
                plan.seed,
                ranking.model_dump_json(),
            ),
        )
    return ranking
