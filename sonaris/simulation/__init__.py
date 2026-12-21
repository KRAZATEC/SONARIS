"""Immutable, paired scenario comparisons in one metric frame."""

from hashlib import sha256
from math import dist, fsum, log10
from typing import Literal, Self
from uuid import UUID

from pydantic import Field, model_validator

from sonaris.geospatial import Text
from sonaris.physics import (
    XYZ,
    Frozen,
    Hour,
    Hours,
    Propagation,
    Screen,
    Source,
    Unit,
    energy_sum,
)

MAX_BYTES = 2_000_000
ASSUMPTIONS = (
    "Hypothetical uncorrelated point sources in one flat metric frame. No inferred emissions.",
    "Free field with near-field clamp. Air loss only beyond reference range.",
    "One hypothetical loss per intersected solid or wall including boundary contacts.",
    "No reflections, diffraction, traffic rerouting, causality or regulatory validation.",
    "Single UTC hour. No sensitivity study or measured uncertainty.",
)


class Receiver(Frozen):
    cell_id: UUID
    xyz_m: XYZ | None


class Baseline(Frozen):
    id: UUID
    version: Text
    frame: Text
    attribution: Text
    origin: Literal["synthetic", "user"]
    unit: Unit
    propagation: Propagation
    sources: tuple[Source, ...] = Field(max_length=64)
    receivers: tuple[Receiver, ...] = Field(min_length=1, max_length=1600)
    screens: tuple[Screen, ...] = Field(default=(), max_length=32)


class Edit(Frozen):
    source_id: UUID
    energy_factor: float = Field(default=1, ge=0, le=1, strict=True)
    active_hours_utc: Hours | None = None


class Scenario(Frozen):
    schema_version: Literal[1] = 1
    model_version: Literal["point-v1"] = "point-v1"
    seed: int = Field(strict=True, ge=0, lt=2**63)
    hour_utc: Hour
    baseline: Baseline
    edits: tuple[Edit, ...] = Field(default=(), max_length=64)
    replacement_screens: tuple[Screen, ...] | None = Field(default=None, max_length=32)

    @model_validator(mode="after")
    def consistent(self) -> Self:
        b = self.baseline
        ids = {s.id for s in b.sources}
        if len(ids) != len(b.sources) or len({r.cell_id for r in b.receivers}) != len(
            b.receivers
        ):
            raise ValueError("Duplicate ID")
        changed = {e.source_id for e in self.edits}
        if not changed <= ids or len(changed) != len(self.edits):
            raise ValueError("Unknown or repeated edit")
        for screens in (b.screens, self.replacement_screens or ()):
            if len({item.id for item in screens}) != len(screens):
                raise ValueError("Duplicate screen")
        if any(
            s.unit != b.unit
            or s.reference_distance_m < b.propagation.minimum_distance_m
            for s in b.sources
        ):
            raise ValueError("Incompatible reference")
        if (
            len(b.receivers) * len(b.sources) * (len(b.screens) + len(self.variant))
            > 250_000
        ):
            raise ValueError("Too many ray tests")
        return self

    @property
    def variant(self) -> tuple[Screen, ...]:
        return (
            self.baseline.screens
            if self.replacement_screens is None
            else self.replacement_screens
        )

    @property
    def fingerprint(self) -> str:
        return sha256(self.model_dump_json().encode()).hexdigest()


class Reading(Frozen):
    state: Literal["signal", "silence", "unsupported"]
    level_db: float | None


class Cell(Frozen):
    cell_id: UUID
    baseline: Reading
    scenario: Reading
    delta_db: float | None


class Comparison(Frozen):
    schema_version: Literal[1] = 1
    provenance: Literal["SIMULATED"] = "SIMULATED"
    subtype: Literal["point_scenario"] = "point_scenario"
    assumptions: tuple[str, ...] = ASSUMPTIONS
    sensitivity_db: None = None
    input_fingerprint: str
    spec: Scenario
    cells: tuple[Cell, ...]


def compare(spec: Scenario) -> Comparison:
    b = spec.baseline
    edits = {e.source_id: e for e in spec.edits}

    def predict(point: XYZ | None, modified: bool) -> Reading:
        if point is None:
            return Reading(state="unsupported", level_db=None)
        levels: list[tuple[Unit, float]] = []
        screens = spec.variant if modified else b.screens
        for source in b.sources:
            edit = edits.get(source.id) if modified else None
            factor = edit.energy_factor if edit else 1.0
            hours = (
                edit.active_hours_utc
                if edit and edit.active_hours_utc is not None
                else source.active_hours_utc
            )
            if not factor or spec.hour_utc not in hours:
                continue
            level = b.propagation.level(source, dist(point, source.xyz_m))
            loss = fsum(w.loss_db for w in screens if w.intersects(source.xyz_m, point))
            levels.append((source.unit, level - loss + 10 * log10(factor)))
        total = energy_sum(levels)
        return Reading(state="silence" if total is None else "signal", level_db=total)

    cells = []
    for r in b.receivers:
        before = predict(r.xyz_m, False)
        after = predict(r.xyz_m, True)
        delta = (
            None
            if before.level_db is None or after.level_db is None
            else after.level_db - before.level_db
        )
        cells.append(
            Cell(cell_id=r.cell_id, baseline=before, scenario=after, delta_db=delta)
        )
    return Comparison(spec=spec, input_fingerprint=spec.fingerprint, cells=tuple(cells))
