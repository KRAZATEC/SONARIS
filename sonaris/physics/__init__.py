"""Point propagation for explicitly specified physical levels only."""

from collections.abc import Sequence
from math import fsum, isfinite, log10
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)


type Coordinate = Annotated[float, Field(strict=True, ge=-1e8, le=1e8)]
type Height = Annotated[float, Field(strict=True, ge=0, le=10000)]
type XYZ = tuple[Coordinate, Coordinate, Height]
type XY = tuple[Coordinate, Coordinate]
type Hour = Annotated[int, Field(strict=True, ge=0, le=23)]
type Hours = Annotated[tuple[Hour, ...], Field(max_length=24)]
type Distance = Annotated[float, Field(strict=True, gt=0, le=1e6)]


class Unit(Frozen):
    reference: Literal["dB SPL re 20 uPa"]
    weighting: Literal["A", "C", "Z"]
    band: Literal["broadband", "125 Hz", "500 Hz", "1000 Hz", "2000 Hz"]


class Source(Frozen):
    id: UUID
    kind: Literal["point"] = "point"
    xyz_m: XYZ
    level_db: float = Field(strict=True, ge=-500, le=500)
    unit: Unit
    reference_distance_m: Distance
    active_hours_utc: Hours


class Propagation(Frozen):
    near_field: Literal["clamp"] = "clamp"
    minimum_distance_m: Distance
    atmospheric_db_per_m: float = Field(default=0, strict=True, ge=0, le=1)

    def level(self, source: Source, distance_m: float) -> float:
        if not isfinite(distance_m) or distance_m < 0:
            raise ValueError("Invalid range")
        r = max(distance_m, self.minimum_distance_m)
        ref = source.reference_distance_m
        # Only additional path beyond the measured reference incurs air loss.
        return (
            source.level_db
            - 20 * (log10(r) - log10(ref))
            - self.atmospheric_db_per_m * max(0, r - ref)
        )


def energy_sum(levels: Sequence[tuple[Unit, float]]) -> float | None:
    if not levels:
        return None
    if any(unit != levels[0][0] or not isfinite(db) for unit, db in levels):
        raise ValueError("Incompatible or invalid levels")
    peak = max(db for _, db in levels)
    return peak + 10 * log10(fsum(10 ** ((db - peak) / 10) for _, db in levels))


class Screen(Frozen):
    """Vertical finite wall or axis-aligned solid box on flat ground."""

    id: UUID
    kind: Literal["barrier", "building"]
    a_m: XY
    b_m: XY
    height_m: Distance
    loss_db: float = Field(strict=True, ge=0, le=200)

    @model_validator(mode="after")
    def dimensions(self) -> Self:
        if self.a_m == self.b_m or (
            self.kind == "building"
            and any(a == b for a, b in zip(self.a_m, self.b_m, strict=True))
        ):
            raise ValueError("Degenerate screen")
        return self

    def intersects(self, start: XYZ, end: XYZ) -> bool:
        # Clip the finite ray parameter to each closed slab. For a wall,
        # use along-wall and perpendicular coordinates with zero thickness.
        ax, ay = self.a_m
        bx, by = self.b_m
        dx, dy = bx - ax, by - ay

        def local(p: XYZ) -> tuple[float, float, float]:
            x, y, z = p
            if self.kind == "building":
                return x - ax, y - ay, z
            return (x - ax) * dx + (y - ay) * dy, (x - ax) * dy - (y - ay) * dx, z

        bounds = (
            (dx, dy, self.height_m)
            if self.kind == "building"
            else (dx * dx + dy * dy, 0.0, self.height_m)
        )
        lo, hi = 0.0, 1.0
        for a, b, extent in zip(local(start), local(end), bounds, strict=True):
            lower, upper = sorted((0.0, extent))
            if a == b:
                if not lower <= a <= upper:
                    return False
                continue
            t0, t1 = sorted(((lower - a) / (b - a), (upper - a) / (b - a)))
            lo, hi = max(lo, t0), min(hi, t1)
            if lo > hi:
                return False
        return True
