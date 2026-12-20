import csv
import json
from hashlib import sha256
from pathlib import Path
from uuid import UUID, uuid4

import pyarrow.parquet as pq
import pytest
from hypothesis import given
from hypothesis import strategies as st
from pydantic import ValidationError
from test_inference import chain, label

from benchmark import experiment
from benchmark.experiment import trial
from benchmark.runner import run
from benchmark.synth import Settings as Config
from benchmark.synth import Truth, generate, simulate
from sonaris.config import Settings
from sonaris.inference import Method, Parameters, Prediction
from sonaris.inference.estimators import fit
from sonaris.sampling import Candidate, Choice, Plan, Policy, Pool, select
from sonaris.storage import engine_for, initialize


def candidate(index: int, cost: float = 1) -> Candidate:
    return Candidate(
        cell_id=UUID(int=index), cost=cost, accessible=True, private=False, unsafe=False
    )


@pytest.mark.parametrize("policy", list(Policy))
def test_constraints(policy: Policy) -> None:
    b = chain()
    f = fit(b, [label(0, 0.4)], Parameters(method=Method.GP), 1)
    plan = Plan(policy=policy, seed=23, budget=2)
    pool = Pool(
        candidates=(candidate(1), candidate(2, 2), candidate(3), candidate(4)),
        held_out=frozenset([UUID(int=3)]),
    )
    for denied in [{"unsafe": True}, {"private": True}, {"accessible": False}]:
        restricted = pool.model_copy(
            update={
                "candidates": (
                    *pool.candidates[:3],
                    candidate(4).model_copy(update=denied),
                )
            }
        )
        assert [c.cell_id.int for c in select(b.cells, f.cells, restricted, plan)] == [
            2
        ]
    assert (
        select(b.cells, f.cells, Pool(candidates=(), held_out=frozenset()), plan) == []
    )
    with pytest.raises(ValueError):
        select(
            b.cells,
            f.cells,
            pool.model_copy(update={"held_out": frozenset([UUID(int=1)])}),
            plan,
        )


@given(st.integers(1, 10), st.integers(1, 10), st.integers(1, 10))
def test_budget(a: int, b: int, cap: int) -> None:
    grid = chain()
    fitted = fit(grid, [label(0, 0.6)], Parameters(method=Method.NEAREST), 1)
    candidates = (candidate(2, a), candidate(3, b))
    plan = Plan(policy=Policy.RANDOM, budget=cap, seed=5)

    def choose(items: tuple[Candidate, ...]) -> list[Choice]:
        return select(
            grid.cells, fitted.cells, Pool(candidates=items, held_out=frozenset()), plan
        )

    choices = choose(candidates)
    assert choices == choose(candidates[::-1])
    assert sum(c.cost for c in choices) <= cap
    assert len({c.cell_id for c in choices}) == len(choices)


def test_scores_and_invalid() -> None:
    grid = chain()
    field = fit(grid, [label(0, 0.2)], Parameters(method=Method.GP), 1).cells
    pool = Pool(candidates=(candidate(2), candidate(3, 9)), held_out=frozenset())

    def first(policy: Policy) -> Choice:
        return select(grid.cells, field, pool, Plan(policy=policy, budget=10, seed=41))[
            0
        ]

    assert first(Policy.UNCERTAINTY).cell_id.int == 3
    assert first(Policy.COST).cell_id.int == 2
    assert first(Policy.COVERAGE).score == 50
    assert first(Policy.DIVERSITY).cell_id.int == 3
    plan = Plan(policy=Policy.COST, budget=2, seed=41)
    assert (
        select(
            grid.cells, fit(grid, [], Parameters(method=Method.GP), 1).cells, pool, plan
        )
        == []
    )
    for bad in [0.0, -1.0, float("inf"), float("nan")]:
        with pytest.raises(ValidationError):
            candidate(2, bad)
        with pytest.raises(ValidationError):
            Plan(policy=Policy.COST, budget=bad, seed=1)
    with pytest.raises(ValidationError):
        Candidate.model_validate({"cell_id": uuid4(), "cost": 1})
    for ids in [(candidate(2), candidate(2)), (candidate(10),)]:
        with pytest.raises(ValueError):
            select(grid.cells, field, Pool(candidates=ids, held_out=frozenset()), plan)


def test_reveal_order(monkeypatch: pytest.MonkeyPatch) -> None:
    cfg = Config(side=8, budget=5)
    layout = generate(32, cfg)
    data = simulate(layout, cfg, "engines_traffic", 8)
    permitted = list(layout.initial)
    original = select
    calls: list[UUID] = []

    def spy(
        cells: object,
        field: tuple[Prediction, ...],
        pool: Pool,
        plan: Plan,
        *,
        limit: int,
    ) -> list[Choice]:
        assert not permitted
        assert {p.cell_id for p in field if p.evidence_count} == set(
            layout.initial
        ) | set(calls)
        result = original(layout.grid.cells, field, pool, plan, limit=limit)
        if result:
            key = result[0].cell_id
            assert key not in pool.held_out and key not in calls
            permitted.append(key)
            calls.append(key)
        return result

    class Guard(dict[UUID, float]):
        def __getitem__(self, key: UUID) -> float:
            assert permitted.pop(0) == key
            return super().__getitem__(key)

    monkeypatch.setattr(experiment, "select", spy)
    rows, _ = trial(
        layout,
        cfg,
        Truth(data.activity, Guard(data.measured)),
        "engines_traffic",
        8,
        Policy.COST,
    )
    assert not permitted and calls and rows[-1].acquired == len(calls)


def test_fractional_budget_and_seeded_tie() -> None:
    grid = chain()
    field = fit(grid, [label(0, 0.5)], Parameters(method=Method.GP), 1).cells
    pool = Pool(candidates=(candidate(2, 0.1), candidate(3, 0.2)), held_out=frozenset())
    plan = Plan(policy=Policy.COVERAGE, budget=0.3, seed=1)
    assert select(grid.cells, field, pool, plan)[-1].cumulative_cost == 0.3
    grid.cells[1].centroid_m = grid.cells[2].centroid_m
    assert select(grid.cells, field, pool, plan) == select(
        grid.cells,
        field,
        pool.model_copy(update={"candidates": pool.candidates[::-1]}),
        plan,
    )


def test_replay_and_hidden_truth() -> None:
    cfg = Config(side=8, budget=4)
    layout = generate(13, cfg)
    replay = generate(13, cfg)
    assert layout == replay
    assert layout.geometry != generate(14, cfg).geometry
    data = simulate(layout, cfg, "nature_animals", 20)
    assert data == simulate(replay, cfg, "nature_animals", 20)
    assert data.activity != simulate(layout, cfg, "nature_animals", 8).activity
    assert not set(data.measured) & layout.pool.held_out
    assert not {c.cell_id for c in layout.pool.candidates} & (
        layout.pool.held_out | set(layout.initial)
    )
    altered = Truth(dict.fromkeys(layout.pool.held_out, 1.0), data.measured)
    initial = []
    for policy in Policy:
        rows, trace = trial(layout, cfg, data, "nature_animals", 20, policy)
        second, other = trial(layout, cfg, altered, "nature_animals", 20, policy)
        assert trace == other and rows[-1].mae != second[-1].mae
        assert [r.budget for r in rows] == list(range(5))
        assert all(r.spent <= r.budget for r in rows)
        initial.append(trace["initial"])
    assert all(i == initial[0] for i in initial)


def test_missing_support() -> None:
    cfg = Config(max_distance_m=1, side=8)
    layout = generate(42, cfg)
    data = simulate(layout, cfg, "nature_animals", 8)
    rows, events = trial(layout, cfg, data, "nature_animals", 8, Policy.UNCERTAINTY)
    assert not events["steps"] and rows[-1].exhausted
    assert all(
        r.coverage == 0 and r.mae is None and r.gp_95_coverage is None for r in rows
    )


def test_export(tmp_path: Path) -> None:
    workspace = Settings(root=tmp_path / "db")
    initialize(workspace)
    cfg = Config(layouts=2, side=8, budget=2)
    a, b = tmp_path / "a", tmp_path / "b"
    one = run(workspace, cfg, 12, a)
    two = run(workspace, cfg, 12, b)
    assert one["split_hash"] == two["split_hash"]
    with pytest.raises(FileExistsError):
        run(workspace, cfg, 12, a)
    manifest = json.loads((a / "manifest.json").read_bytes())
    assert len({item["seed"] for item in manifest["layouts"]}) == 2
    for file, checksum in manifest["files"].items():
        assert sha256((a / file).read_bytes()).hexdigest() == checksum
        assert (a / file).read_bytes() == (b / file).read_bytes()
    rows = json.loads((a / "curves.json").read_bytes())
    assert pq.read_table(a / "curves.parquet").to_pylist() == rows
    with (a / "curves.csv").open(encoding="utf8") as src:
        assert len(list(csv.DictReader(src))) == len(rows) == 120
    assert (a / "curves.svg").read_text(encoding="utf8").startswith("<svg")
    with engine_for(workspace).connect() as db:
        assert db.exec_driver_sql("select count(*) from experiment_runs").scalar() == 2
