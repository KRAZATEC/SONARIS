"""One fixed synthetic spatial block, exclusively for the Phase 3 smoke check."""

import json
import math
import sys
import time
from hashlib import sha256
from pathlib import Path

import psutil

from sonaris.contracts import ProvenanceKind
from sonaris.geospatial import Cell, Options
from sonaris.geospatial.grid import compile_grid
from sonaris.inference import Method, Parameters, Sample
from sonaris.inference.evaluation import evaluate


def synthetic_score(cell: Cell) -> float:
    x, y = cell.centroid_m
    return (
        0.45
        + 0.2 * math.sin((x - 500000) / 140)
        + 0.15 * math.cos((y - 1000000) / 110)
        + 0.12 * (cell.context.vegetation_fraction or 0)
    )


def peak_bytes() -> int:
    if sys.platform == "win32":
        return int(psutil.Process().memory_info().peak_wset)
    import resource

    return int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss) * (
        1 if sys.platform == "darwin" else 1024
    )


def main() -> None:
    started = time.perf_counter()
    bundle = compile_grid(
        Path("fixtures/neighbourhood.geojson").read_bytes(),
        Options(name="Synthetic", attribution="SONARIS"),
    )
    assert len(bundle.cells) == 1600
    training = [
        Sample(
            cell_id=c.id, score=synthetic_score(c), provenance=ProvenanceKind.SIMULATED
        )
        for c in bundle.cells
        if c.column < 32 and c.column % 4 == 1 and c.row % 5 == 2
    ]
    test = {c.id: synthetic_score(c) for c in bundle.cells if c.column >= 32}
    assert len(training) == 64 and len(test) == 320
    split = json.dumps([[str(s.cell_id) for s in training], [str(k) for k in test]])
    results = {}
    before = time.perf_counter()
    for method in Method:
        start = time.perf_counter()
        metrics = evaluate(bundle, training, test, Parameters(method=method), 31)
        assert metrics.evaluated == 320
        results[method.value] = {
            "seconds": time.perf_counter() - start,
            **metrics.model_dump(),
        }
    end = time.perf_counter()
    report = json.dumps(
        {
            "fixture": "synthetic-score-v1",
            "seed": 31,
            "cells": 1600,
            "training": len(training),
            "split_sha256": sha256(split.encode()).hexdigest(),
            "results": results,
            "all_methods_seconds": end - before,
            "including_grid_seconds": end - started,
            "peak_process_bytes": peak_bytes(),
        },
        indent=2,
        allow_nan=False,
    )
    print(report)


if __name__ == "__main__":
    main()
