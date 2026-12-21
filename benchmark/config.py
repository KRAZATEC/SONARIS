from typing import Literal

from pydantic import Field

from sonaris.inference import Record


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
