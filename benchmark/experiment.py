"""Sequential, matched-cost comparison with evaluator-only scoring."""

from collections.abc import Callable
from dataclasses import dataclass
from uuid import UUID

from sonaris.contracts import ProvenanceKind
from sonaris.inference import Method, Parameters, Prediction, Sample
from sonaris.inference.estimators import fit
from sonaris.inference.evaluation import Metrics, score_predictions
from sonaris.sampling import Choice, Plan, Policy, select

from .synth import Layout, Settings, Truth, seed_for


@dataclass(frozen=True)
class Snapshot:
    spent: int
    held_predictions: list[Prediction]
    choice: Choice | None
    revealed: Sample | None


def parameters(cfg: Settings) -> Parameters:
    return Parameters(
        method=Method.GP,
        length_m=cfg.length_m,
        noise_sd=max(0.0001, (cfg.noise_sd**2 + cfg.sensor_sd**2) ** 0.5),
        max_distance_m=cfg.max_distance_m,
    )


def acquire(
    layout: Layout,
    cfg: Settings,
    initial: list[Sample],
    policy: Policy,
    seed: int,
    reveal: Callable[[UUID], Sample],
) -> list[Snapshot]:
    if tuple(s.cell_id for s in initial) != layout.initial:
        raise ValueError("Unexpected starting observations")
    seen = set(layout.initial)
    allowed = {c.cell_id for c in layout.pool.candidates}
    if seen & allowed or (seen | allowed) & layout.pool.held_out:
        raise ValueError("Leaking split")
    observations = list(initial)
    snapshots = []
    spent = 0
    previous = None
    measurement = None
    while True:
        field = fit(layout.grid, observations, parameters(cfg), seed)
        snapshots.append(
            Snapshot(
                spent,
                field.predict(sorted(layout.pool.held_out)),
                previous,
                measurement,
            )
        )
        if spent == cfg.budget:
            break
        plan = Plan(
            policy=policy,
            budget=cfg.budget - spent,
            seed=seed,
            diversity_m=cfg.diversity_m,
        )
        choices = select(layout.grid.cells, field.cells, layout.pool, plan, limit=1)
        if not choices:
            break
        chosen = choices[0]
        if (
            chosen.cell_id not in allowed - seen
            or not chosen.cost.is_integer()
            or spent + chosen.cost > cfg.budget
        ):
            raise ValueError("Invalid selection")
        spent += int(chosen.cost)
        previous = chosen.model_copy(update={"cumulative_cost": float(spent)})
        measurement = reveal(chosen.cell_id)
        if measurement.cell_id != chosen.cell_id:
            raise ValueError("Observation mismatch")
        seen.add(chosen.cell_id)
        observations.append(measurement)
    return snapshots


class Curve(Metrics):
    layout_seed: int
    policy_seed: int
    class_id: str
    utc_hour: int
    policy: Policy
    budget: int
    spent: int
    acquired: int
    exhausted: bool


def trial(
    layout: Layout,
    cfg: Settings,
    truth: Truth,
    category: str,
    hour: int,
    policy: Policy,
) -> tuple[list[Curve], dict[str, object]]:
    allowed = {c.cell_id for c in layout.pool.candidates}

    def observed(key: UUID) -> Sample:
        return Sample(
            cell_id=key, score=truth.measured[key], provenance=ProvenanceKind.SIMULATED
        )

    def reveal(key: UUID) -> Sample:
        if key not in allowed or key in layout.pool.held_out:
            raise ValueError("Unavailable observation")
        return observed(key)

    seed = seed_for(layout.seed, category, hour, "policy")
    initial = [observed(key) for key in layout.initial]
    history = acquire(layout, cfg, initial, policy, seed, reveal)
    # Scoring is deferred until the entire trajectory is fixed.
    test = {key: truth.activity[key] for key in layout.pool.held_out}
    rows = []
    for i, snapshot in enumerate(history):
        metrics = score_predictions(snapshot.held_predictions, test)
        until = history[i + 1].spent if i + 1 < len(history) else cfg.budget + 1
        for budget in range(snapshot.spent, until):
            rows.append(
                Curve(
                    **metrics.model_dump(),
                    layout_seed=layout.seed,
                    policy_seed=seed,
                    class_id=category,
                    utc_hour=hour,
                    policy=policy,
                    budget=budget,
                    spent=snapshot.spent,
                    acquired=i,
                    exhausted=i == len(history) - 1 and snapshot.spent < cfg.budget,
                )
            )
    trace = {
        "class_id": category,
        "utc_hour": hour,
        "policy": policy.value,
        "seed": seed,
        "layout_seed": layout.seed,
        "split_hash": layout.split_hash,
        "initial": [s.model_dump(mode="json") for s in initial],
        "steps": [
            {
                "selection": s.choice.model_dump(mode="json"),
                "observation": s.revealed.model_dump(mode="json"),
            }
            for s in history
            if s.choice and s.revealed
        ],
    }
    return rows, trace
