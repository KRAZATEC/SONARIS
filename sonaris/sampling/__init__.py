"""Acquisition from public context and fitted predictions only."""

from collections.abc import Sequence
from decimal import Decimal
from enum import StrEnum
from hashlib import sha256
from math import dist, exp
from uuid import UUID

from pydantic import Field, StrictBool, StrictFloat

from sonaris.contracts import UncertaintyKind
from sonaris.geospatial import Cell
from sonaris.inference import Prediction, Record, Seed

VERSION = "acquisition-v1"


class Policy(StrEnum):
    RANDOM = "random"
    COVERAGE = "coverage"
    UNCERTAINTY = "uncertainty"
    COST = "cost"
    DIVERSITY = "diversity"


class Candidate(Record):
    cell_id: UUID
    cost: StrictFloat = Field(ge=1e-6, le=1_000_000)
    accessible: StrictBool
    private: StrictBool
    unsafe: StrictBool


class Pool(Record):
    candidates: tuple[Candidate, ...] = Field(max_length=10000)
    held_out: frozenset[UUID] = Field(max_length=10000)


class Plan(Record):
    policy: Policy
    budget: float = Field(gt=0, le=1_000_000)
    seed: Seed
    diversity_m: float = Field(default=100.0, gt=0, le=10000)


class Choice(Record):
    cell_id: UUID
    cost: float = Field(gt=0)
    score: float = Field(ge=0)
    cumulative_cost: float = Field(gt=0)


def priority(seed: int, key: UUID) -> int:
    return int.from_bytes(sha256(f"{seed}/{key}".encode()).digest()[:8], "big")


def select(
    cells: Sequence[Cell],
    field: Sequence[Prediction],
    pool: Pool,
    plan: Plan,
    *,
    limit: int = 100,
) -> list[Choice]:
    """Greedy batch. The sequential evaluator requests one choice per refit."""
    if not 1 <= limit <= 100:
        raise ValueError("Invalid batch limit")
    xy = {c.id: c.centroid_m for c in cells}
    predictions = {p.cell_id: p for p in field}
    allowed = {c.cell_id: c for c in pool.candidates}
    if (
        len(xy) != len(cells)
        or len(allowed) != len(pool.candidates)
        or len(predictions) != len(field)
        or not allowed.keys() <= xy.keys()
        or not pool.held_out <= xy.keys()
        or predictions.keys() != xy.keys()
    ):
        raise ValueError("Duplicate or unknown cell")
    seen = {p.cell_id for p in field if p.evidence_count}
    if seen & pool.held_out:
        raise ValueError("Holdout already observed")
    eligible = {
        key: c
        for key, c in allowed.items()
        if key not in seen
        and key not in pool.held_out
        and c.accessible
        and not c.private
        and not c.unsafe
        and c.cost <= plan.budget
    }
    needs_sd = plan.policy in (Policy.UNCERTAINTY, Policy.COST, Policy.DIVERSITY)
    if needs_sd:
        eligible = {
            key: c
            for key, c in eligible.items()
            if predictions[key].supported
            and predictions[key].uncertainty_kind == UncertaintyKind.GP_POSTERIOR_SD
            and predictions[key].uncertainty is not None
        }
    priorities = {key: priority(plan.seed, key) for key in eligible}
    use_distance = plan.policy in (Policy.COVERAGE, Policy.DIVERSITY)
    distances = (
        {
            key: min((dist(xy[key], xy[k]) for k in seen), default=float("inf"))
            for key in eligible
        }
        if use_distance
        else {}
    )

    def score(key: UUID) -> float:
        if plan.policy == Policy.RANDOM:
            return priorities[key] / 2**64
        if plan.policy == Policy.COVERAGE:
            return distances[key] if seen else 0.0
        variance = (predictions[key].uncertainty or 0.0) ** 2
        if plan.policy == Policy.UNCERTAINTY:
            return variance
        if plan.policy == Policy.COST:
            return variance / eligible[key].cost
        return variance * (1 - exp(-0.5 * (distances[key] / plan.diversity_m) ** 2))

    result = []
    spent = Decimal(0)
    budget = Decimal(str(plan.budget))
    prices = {k: Decimal(str(c.cost)) for k, c in eligible.items()}
    for _ in range(limit):
        affordable = [k for k in eligible if spent + prices[k] <= budget]
        if not affordable:
            break
        best = max(affordable, key=lambda k: (score(k), priorities[k], k))
        spent += prices[best]
        result.append(
            Choice(
                cell_id=best,
                cost=eligible[best].cost,
                score=score(best),
                cumulative_cost=float(spent),
            )
        )
        seen.add(best)
        del eligible[best]
        if use_distance:
            for k in eligible:
                distances[k] = min(distances[k], dist(xy[k], xy[best]))
    return result
