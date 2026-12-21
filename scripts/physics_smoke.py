"""Analytical checks and warm CPU timing on a replicated receiver grid."""

import json
from pathlib import Path
from statistics import median
from time import perf_counter
from uuid import UUID

import psutil

from sonaris.simulation import Receiver, Scenario, compare


def main() -> None:
    data = json.loads(Path("fixtures/scenario.json").read_bytes())
    spec = Scenario.model_validate(data)
    example = compare(spec)
    errors = []
    # Closed-form reference at 1, 2 and 4 m, two equal emitters then one.
    for cell, a, b in zip(
        example.cells[:3],
        (73.01029995664, 66.98970004336, 60.96910013008),
        (70.0, 63.97940008672, 52.95880017344),
        strict=True,
    ):
        assert (
            cell.baseline.level_db is not None
            and cell.scenario.level_db is not None
            and cell.delta_db is not None
        )
        errors.extend(
            [
                abs(cell.baseline.level_db - a),
                abs(cell.scenario.level_db - b),
                abs(cell.delta_db - (b - a)),
            ]
        )
    assert max(errors) < 1e-9
    data["baseline"]["receivers"] = [
        Receiver(cell_id=UUID(int=i + 1), xyz_m=(i % 40, i // 40, 1)).model_dump()
        for i in range(1600)
    ]
    grid = Scenario.model_validate(data)
    compare(grid)
    times = []
    for _ in range(20):
        start = perf_counter()
        compare(grid)
        times.append(perf_counter() - start)
    mem = psutil.Process().memory_info()
    print(
        json.dumps(
            {
                "max_absolute_error_db": max(errors),
                "receivers": 1600,
                "runs": len(times),
                "p50_s": median(times),
                "p95_s": sorted(times)[18],
                "peak_working_set_bytes": getattr(mem, "peak_wset", None),
                "rss_bytes": mem.rss,
            }
        )
    )


if __name__ == "__main__":
    main()
