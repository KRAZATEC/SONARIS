"""Fixed coverage-policy observations for every estimator and paired ablations."""

import csv
import json
import math
import sys
from pathlib import Path
from statistics import fmean

from threadpoolctl import threadpool_limits

from benchmark.experiment import parameters
from benchmark.report import interval
from benchmark.runner import save
from benchmark.synth import Settings, digest, generate, seed_for, simulate
from sonaris.geospatial import Bundle
from sonaris.inference import Method, Sample
from sonaris.inference.evaluation import evaluate


def distance_only(grid: Bundle) -> Bundle:
    coords = {c.id: c.centroid_m for c in grid.cells}
    sigma = grid.environment.graph.sigma_m
    return grid.model_copy(
        update={
            "edges": [
                e.model_copy(
                    update={
                        "weight": math.exp(
                            -0.5
                            * (math.dist(coords[e.source], coords[e.target]) / sigma)
                            ** 2
                        )
                    }
                )
                for e in grid.edges
            ]
        }
    )


def validate(root: Path) -> None:
    def read(name: str) -> object:
        return json.loads((root / name).read_bytes())

    manifest = json.loads((root / "manifest.json").read_bytes())
    traces = json.loads((root / "selections.json").read_bytes())
    cfg = Settings.model_validate(manifest["settings"])
    rows = []
    methods = [m.value for m in Method] + ["graph_distance", "gp_double_length"]
    seeds = []
    for index, entry in enumerate(manifest["layouts"]):
        seed = seed_for(manifest["seed"], "layout", index)
        seeds.append(seed)
        layout = generate(seed, cfg)
        if (
            seed != entry["seed"]
            or layout.split_hash != entry["split_sha256"]
            or digest(read(entry["id"] + "-split.json")) != layout.split_hash
        ):
            raise ValueError("Split mismatch")
        plain = distance_only(layout.grid)
        for category in manifest["classes"]:
            for hour in manifest["hours_utc"]:
                (trace,) = [
                    t
                    for t in traces
                    if t["policy"] == "coverage"
                    and t["layout_seed"] == seed
                    and t["class_id"] == category
                    and t["utc_hour"] == hour
                ]
                truth = simulate(layout, cfg, category, hour)
                train = [
                    Sample.model_validate(s)
                    for s in trace["initial"]
                    + [step["observation"] for step in trace["steps"]]
                ]
                allowed = set(layout.initial) | {
                    c.cell_id for c in layout.pool.candidates
                }
                if len({s.cell_id for s in train}) != len(train) or any(
                    s.cell_id not in allowed or s.score != truth.measured[s.cell_id]
                    for s in train
                ):
                    raise ValueError("Unexpected training data")
                test = {key: truth.activity[key] for key in layout.pool.held_out}
                for name in methods:
                    method = Method(name.split("_")[0])
                    params = parameters(cfg).model_copy(
                        update={
                            "method": method,
                            "length_m": cfg.length_m
                            * (2 if name == "gp_double_length" else 1),
                        }
                    )
                    metrics = evaluate(
                        plain if name == "graph_distance" else layout.grid,
                        train,
                        test,
                        params,
                        trace["seed"],
                    )
                    rows.append(
                        dict(
                            layout_seed=seed,
                            split_sha256=layout.split_hash,
                            class_id=category,
                            utc_hour=hour,
                            method=name,
                            training=len(train),
                            **metrics.model_dump(),
                        )
                    )
    if len(set(seeds)) != cfg.layouts:
        raise ValueError("Repeated layout")
    with (root / "inference.csv").open("x", newline="", encoding="utf8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    summary: dict[str, dict[str, dict[str, float | int | None]]] = {}
    for name in methods:
        summary[name] = {}
        for metric in (
            "mae",
            "rmse",
            "coverage",
            "abstained",
            "gp_95_coverage",
            "gp_mean_width",
        ):
            groups = [
                [
                    r[metric]
                    for r in rows
                    if r["method"] == name
                    and r["layout_seed"] == seed
                    and r[metric] is not None
                ]
                for seed in seeds
            ]
            summary[name][metric] = interval([fmean(g) for g in groups if g])
    save(
        root / "inference.json",
        {
            "training_policy": "coverage",
            "split_hash": manifest["split_hash"],
            "budget": cfg.budget,
            "layout_intervals": summary,
            "rows_sha256": digest(rows),
        },
    )


if __name__ == "__main__":
    with threadpool_limits(limits=1):
        validate(Path(sys.argv[1]))
