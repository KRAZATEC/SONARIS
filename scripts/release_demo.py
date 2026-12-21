"""Offline one-square-kilometre study. Only the evaluator reads the test strip."""

import json
import sys
from pathlib import Path
from uuid import UUID

from reconstruction_smoke import synthetic_score

from benchmark.synth import digest
from sonaris.application import world
from sonaris.contracts import ProvenanceKind
from sonaris.geospatial import Options
from sonaris.geospatial.grid import compile_grid
from sonaris.inference import Method, Parameters, Sample
from sonaris.inference.estimators import fit
from sonaris.inference.evaluation import score_predictions
from sonaris.sampling import Candidate, Plan, Policy, Pool, select
from sonaris.sdk import Local
from sonaris.simulation import Receiver


def run(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=False)
    sdk = Local()
    sdk.init()
    raw = Path("fixtures/neighbourhood.geojson").read_bytes()
    opts = Options(
        name="One square kilometre", attribution="SONARIS synthetic district"
    )
    env = sdk.environment(raw, opts)
    grid = compile_grid(raw, opts)
    cells = {c.id: c for c in grid.cells}
    test = sorted(c.id for c in grid.cells if c.column >= 32)
    train = sorted(
        c.id
        for c in grid.cells
        if c.column < 32 and c.column % 4 == 1 and c.row % 5 == 2
    )
    pool = Pool(
        held_out=frozenset(test),
        candidates=tuple(
            Candidate(
                cell_id=c.id, cost=1.0, accessible=True, private=False, unsafe=False
            )
            for c in grid.cells
            if c.column < 32 and c.id not in train and not c.context.building_fraction
        ),
    )

    def observe(key: UUID) -> Sample:
        if key in pool.held_out:
            raise ValueError("Holdout")
        return Sample(
            cell_id=key,
            score=synthetic_score(cells[key]),
            provenance=ProvenanceKind.SIMULATED,
        )

    params = Parameters(method=Method.GP)
    seen = [observe(k) for k in train]
    first = fit(grid, seen, params, 41)
    choices = select(
        grid.cells,
        first.cells,
        pool,
        Plan(policy=Policy.DIVERSITY, budget=5, seed=41),
        limit=5,
    )
    assert len(choices) == 5
    revealed = [observe(c.cell_id) for c in choices]
    final = fit(grid, [*seen, *revealed], params, 41)
    held = {k: synthetic_score(cells[k]) for k in test}
    # The source is an explicit hypothetical input, independent of the score field.
    spec = world.fixture().result.spec
    baseline = spec.baseline.model_copy(
        update={
            "id": env.id,
            "version": env.geometry_version,
            "frame": env.projected_crs,
            "attribution": env.attribution,
            "receivers": tuple(
                Receiver(cell_id=c.id, xyz_m=(*c.centroid_m, 1.5)) for c in grid.cells
            ),
        }
    )
    result = sdk.simulate(spec.model_copy(update={"baseline": baseline}))
    scene = world.build(raw, result)
    (out / "city.json").write_bytes(scene.asset.model_dump_json().encode())
    report = {
        "seed": 41,
        "target": "SIMULATED synthetic-score-v1",
        "geometry": env.geometry_version,
        "split": digest([list(map(str, train)), list(map(str, test))]),
        "training": len(seen),
        "parameters": params.model_dump(mode="json"),
        "selected": [s.model_dump(mode="json") for s in revealed],
        "before": score_predictions(first.predict(test), held).model_dump(),
        "after": score_predictions(final.predict(test), held).model_dump(),
        "scenario": result.input_fingerprint,
        "delta_db": result.cells[0].delta_db,
    }
    (out / "study.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf8"
    )
    print(report["before"], report["after"], report["delta_db"])


if __name__ == "__main__":
    run(Path(sys.argv[1]))
