"""SONARIS-SYNTH v1. Only the evaluator owns Truth and noisy measurements."""

import json
from dataclasses import dataclass
from hashlib import sha256
from math import cos, dist, exp, sin
from random import Random
from typing import Literal
from uuid import UUID

from pydantic import Field
from pyproj import Transformer

from sonaris.geospatial import Bundle, Options
from sonaris.geospatial.grid import compile_grid
from sonaris.inference import Record
from sonaris.sampling import Candidate, Pool

VERSION = "SONARIS-SYNTH-v1"
CLASSES = ("engines_traffic", "nature_animals")
HOURS = (8, 20)


class Settings(Record):
    schema_version: Literal[1] = 1
    layouts: int = Field(default=10, ge=1, le=20)
    side: int = Field(default=10, ge=8, le=20)
    initial: int = Field(default=5, ge=1, le=30)
    budget: int = Field(default=8, ge=1, le=30)
    noise_sd: float = Field(default=0.04, ge=0, le=0.5)
    sensor_sd: float = Field(default=0.02, ge=0, le=0.5)
    missing_rate: float = Field(default=0.12, ge=0, le=0.8)
    length_m: float = Field(default=65.0, ge=5, le=500)
    max_distance_m: float | None = Field(default=None, gt=0, le=2000)
    diversity_m: float = Field(default=75.0, ge=5, le=500)


def digest(obj: object) -> str:
    return sha256(
        json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    ).hexdigest()


def seed_for(seed: int, *parts: object) -> int:
    return int(digest([seed, *parts])[:8], 16)


@dataclass(frozen=True)
class Layout:
    grid: Bundle
    geometry: bytes
    initial: tuple[UUID, ...]
    pool: Pool
    split_hash: str
    seed: int


@dataclass(frozen=True)
class Truth:
    activity: dict[UUID, float]
    measured: dict[UUID, float]


def geometry(seed: int, side: int) -> bytes:
    rng = Random(seed)
    size = side * 25
    project = Transformer.from_crs(32631, 4326, always_xy=True)
    x0, y0 = 500000 + rng.randrange(10000), 1000000 + rng.randrange(10000)
    features = []

    def add(kind: str, points: list[tuple[int, int]], **props: object) -> None:
        coords = [project.transform(x0 + x, y0 + y) for x, y in points]
        road = kind == "road"
        features.append(
            {
                "type": "Feature",
                "properties": {"kind": kind, **props},
                "geometry": {
                    "type": "LineString" if road else "Polygon",
                    "coordinates": coords if road else [coords],
                },
            }
        )

    def box(kind: str, x: int, y: int, w: int, h: int, **props: object) -> None:
        add(kind, [(x, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y)], **props)

    box("boundary", 0, 0, size, size)
    divide = rng.randrange(3, side - 2) * 25
    box("land_use", 0, 0, divide, size, category="mixed")
    box("land_use", divide, 0, size - divide, size, category="residential")
    for delta in [0, size // 2]:
        x = delta + rng.randrange(15, size // 2 - 10)
        y = delta + rng.randrange(15, size // 2 - 10)
        add("road", [(x, 0), (x + rng.randrange(-10, 11), size)])
        add("road", [(0, y), (size, y + rng.randrange(-10, 11))])
    px, py = rng.randrange(side - 3), rng.randrange(side - 3)
    box("vegetation", px * 25, py * 25, 75, 75)
    for i in range(side):
        for j in range(side):
            if (px <= i < px + 3 and py <= j < py + 3) or rng.random() > 0.28:
                continue
            box(
                "building",
                i * 25 + 2,
                j * 25 + 2,
                rng.randrange(10, 22),
                rng.randrange(10, 22),
                height_m=rng.choice([6, 9, 12, None]),
            )
    return json.dumps(
        {
            "type": "FeatureCollection",
            "crs": "EPSG:4326",
            "source": VERSION,
            "license": "Original synthetic fixture, project license pending",
            "synthetic": True,
            "features": features,
        },
        separators=(",", ":"),
    ).encode()


def generate(seed: int, cfg: Settings) -> Layout:
    raw = geometry(seed, cfg.side)
    grid = compile_grid(raw, Options(name=f"Synthetic {seed}", attribution=VERSION))
    rng = Random(seed_for(seed, "split"))
    east = rng.choice([True, False])
    width = max(2, cfg.side // 5)
    test = set()
    pool = []
    for cell in grid.cells:
        if cell.column >= cfg.side - width if east else cell.column < width:
            test.add(cell.id)
            continue
        if (
            (cell.context.building_fraction or 0) > 0.15
            or (cell.context.road_distance_m or 0) < 3
            or rng.random() < cfg.missing_rate
        ):
            continue
        pool.append(
            Candidate(
                cell_id=cell.id,
                cost=rng.choice([1, 1, 2, 3]),
                accessible=True,
                private=False,
                unsafe=False,
            )
        )
    if len(pool) <= cfg.initial:
        raise ValueError("Insufficient accessible observations")
    rng.shuffle(pool)
    initial = tuple(c.cell_id for c in pool[: cfg.initial])
    candidates = Pool(candidates=tuple(pool[cfg.initial :]), held_out=frozenset(test))
    split = digest(
        {
            "initial": list(map(str, initial)),
            "held_out": sorted(map(str, test)),
            "candidates": [c.model_dump(mode="json") for c in candidates.candidates],
        }
    )
    return Layout(grid, raw, initial, candidates, split, seed)


def simulate(layout: Layout, cfg: Settings, category: str, hour: int) -> Truth:
    if category not in CLASSES or hour not in HOURS:
        raise ValueError("Unknown synthetic profile")
    phase = Random(seed_for(layout.seed, "phase", category)).uniform(0, 6.28)
    noise = Random(seed_for(layout.seed, "noise", category, hour))
    sensors = Random(seed_for(layout.seed, "sensor"))
    park = [
        c.centroid_m
        for c in layout.grid.cells
        if (c.context.vegetation_fraction or 0) > 0.5
    ]
    truth = {}
    observed = {}
    sites = set(layout.initial) | {c.cell_id for c in layout.pool.candidates}
    for c in layout.grid.cells:
        road = c.context.road_distance_m
        assert road is not None
        if category == "engines_traffic":
            base = (
                0.13
                + (0.66 if hour == 8 else 0.34) * exp(-road / 23)
                + 0.08 * (c.context.land_use == "mixed")
            )
        else:
            park_m = min(dist(c.centroid_m, p) for p in park)
            base = (
                0.1
                + (0.48 if hour == 8 else 0.63) * exp(-park_m / 43)
                + 0.13 * (1 - exp(-road / 25))
            )
        activity = (
            base + 0.06 * sin(c.row / 2 + phase) + 0.05 * cos(c.column / 2 - phase)
        )
        truth[c.id] = max(0.0, min(1.0, activity))
        if c.id in sites:
            observed[c.id] = max(
                0.0,
                min(
                    1.0,
                    truth[c.id]
                    + sensors.gauss(0, cfg.sensor_sd)
                    + noise.gauss(0, cfg.noise_sd),
                ),
            )
    return Truth(truth, observed)
