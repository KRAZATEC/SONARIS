"""Offline SONARIS-BENCH CLI runner and versioned result directory."""

import csv
import json
import os
import platform
import time
from collections.abc import Callable
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path
from uuid import uuid4

import pyarrow as pa
import pyarrow.parquet as pq
from sqlalchemy import Connection
from threadpoolctl import threadpool_limits

from sonaris.config import Settings as Workspace
from sonaris.config import checked
from sonaris.sampling import VERSION as POLICY_VERSION
from sonaris.sampling import Policy
from sonaris.storage import transaction

from .experiment import Curve, parameters, trial
from .report import plot, summarize
from .synth import (
    CLASSES,
    HOURS,
    VERSION,
    Settings,
    digest,
    generate,
    seed_for,
    simulate,
)


def save(path: Path, obj: object) -> None:
    path.write_text(
        json.dumps(obj, sort_keys=True, indent=2, allow_nan=False) + "\n",
        encoding="utf8",
    )


def export(
    root: Path, rows: list[Curve], traces: list[dict[str, object]], cfg: Settings
) -> dict[str, object]:
    records = [row.model_dump(mode="json") for row in rows]
    save(root / "curves.json", records)
    save(root / "selections.json", traces)
    with (root / "curves.csv").open("w", newline="", encoding="utf8") as f:
        writer = csv.DictWriter(f, fieldnames=list(records[0]))
        writer.writeheader()
        writer.writerows(records)
    pq.write_table(pa.Table.from_pylist(records), root / "curves.parquet")
    summary = {
        "overall": summarize(rows, cfg.budget),
        "per_class": {
            name: summarize([r for r in rows if r.class_id == name], cfg.budget)
            for name in CLASSES
        },
    }
    save(root / "summary.json", summary)
    (root / "curves.svg").write_text(plot(rows, cfg.budget), encoding="utf8")
    return summary


def run(
    workspace: Workspace,
    cfg: Settings,
    seed: int,
    output: Path,
    *,
    checkpoint: Callable[[], None] | None = None,
    finish: Callable[[Connection, str], None] | None = None,
) -> dict[str, object]:
    if (
        not 0 <= seed < 2**32
        or ".." in output.parts
        or str(output).startswith(("\\\\", "//"))
    ):
        raise ValueError("Invalid seed or directory")
    root = checked(output.absolute())
    root.mkdir(parents=True, exist_ok=False)
    private = root / "evaluator"
    private.mkdir(mode=0o700)
    start = time.perf_counter()
    layouts = []
    rows: list[Curve] = []
    traces: list[dict[str, object]] = []
    with threadpool_limits(limits=1):
        for index in range(cfg.layouts):
            layout = generate(seed_for(seed, "layout", index), cfg)
            name = f"layout-{index:02d}"
            (root / f"{name}.geojson").write_bytes(layout.geometry)
            split = {
                "initial": list(map(str, layout.initial)),
                "candidates": [
                    c.model_dump(mode="json") for c in layout.pool.candidates
                ],
                "held_out": sorted(map(str, layout.pool.held_out)),
            }
            save(root / f"{name}-split.json", split)
            env = layout.grid.environment
            truth_data = []
            for category in CLASSES:
                for hour in HOURS:
                    data = simulate(layout, cfg, category, hour)
                    truth_data.append(
                        {
                            "class_id": category,
                            "utc_hour": hour,
                            "activity": {str(k): v for k, v in data.activity.items()},
                            "measured": {str(k): v for k, v in data.measured.items()},
                        }
                    )
                    for policy in Policy:
                        if checkpoint:
                            checkpoint()
                        curve, trace = trial(layout, cfg, data, category, hour, policy)
                        rows.extend(curve)
                        traces.append(trace)
            save(private / f"{name}-truth.json", truth_data)
            layouts.append(
                {
                    "id": name,
                    "seed": layout.seed,
                    "geometry_sha256": env.geometry_version,
                    "grid_version": env.grid_version,
                    "graph_version": env.graph.version,
                    "environment_id": str(env.id),
                    "split_sha256": layout.split_hash,
                    "truth_sha256": digest(truth_data),
                }
            )
    summary = export(root, rows, traces, cfg)
    run_id = str(uuid4())
    manifest = {
        "schema_version": 1,
        "experiment_id": run_id,
        "dataset": VERSION,
        "evidence": "SIMULATED",
        "target": "synthetic activity in [0,1]",
        "algorithm": POLICY_VERSION,
        "inference": "score-field-v1",
        "mode": "sequential",
        "seed": seed,
        "settings": cfg.model_dump(),
        "parameters": parameters(cfg).model_dump(mode="json"),
        "layouts": layouts,
        "classes": CLASSES,
        "hours_utc": HOURS,
        "policies": [p.value for p in Policy],
        "split_hash": digest([entry["split_sha256"] for entry in layouts]),
        "hardware": {
            "os": platform.platform(),
            "processor": platform.processor(),
            "machine": platform.machine(),
            "logical_cpu": os.cpu_count(),
            "numeric_threads": 1,
        },
        "python": platform.python_version(),
        "packages": {
            k: version(k)
            for k in (
                "numpy",
                "scipy",
                "shapely",
                "pyproj",
                "pyarrow",
                "scikit-learn",
                "threadpoolctl",
            )
        },
        "files": {
            p.relative_to(root).as_posix(): sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob("*"))
            if p.is_file()
        },
        "runtime_s": time.perf_counter() - start,
    }
    with transaction(workspace) as db:
        db.exec_driver_sql(
            "INSERT INTO experiment_runs(id,seed,split_hash,manifest,metrics,runtime_s) VALUES(?,?,?,?,?,?)",
            (
                run_id,
                seed,
                manifest["split_hash"],
                json.dumps(manifest),
                json.dumps(summary),
                manifest["runtime_s"],
            ),
        )
        save(root / "manifest.json", manifest)
        if finish:
            finish(db, run_id)
    return {
        "experiment_id": run_id,
        "dataset": VERSION,
        "layouts": len(layouts),
        "trajectories": len(traces),
        "rows": len(rows),
        "runtime_s": manifest["runtime_s"],
        "split_hash": manifest["split_hash"],
    }
