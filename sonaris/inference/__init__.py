"""Versioned contracts for reconstruction of raw classifier score proxies."""

from datetime import UTC, datetime
from enum import StrEnum
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

from sonaris.contracts import ProvenanceKind, ScoreKind, UncertaintyKind

type Unit = Annotated[float, Field(ge=0, le=1)]
type Seed = Annotated[int, Field(ge=0, le=4294967295)]
type Origin = Literal[
    ProvenanceKind.OBSERVED_CLASSIFICATION,
    ProvenanceKind.SIMULATED,
    ProvenanceKind.OBSERVED_LABEL,
]


class InferenceError(ValueError):
    def __init__(self, code: str, status: int = 422):
        self.code = code
        self.status = status
        super().__init__(code)


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, frozen=True)


class Method(StrEnum):
    NEAREST = "nearest"
    IDW = "idw"
    CONTEXT = "context"
    GRAPH = "graph"
    GP = "gp"


class Parameters(Record):
    method: Method
    neighbors: int = Field(default=8, ge=1, le=64)
    power: float = Field(default=2.0, ge=0.25, le=8)
    regularization: float = Field(default=1.0, ge=1e-6, le=10000)
    gp_cap: int = Field(default=256, ge=1, le=256)
    length_m: float = Field(default=150.0, ge=1, le=10000)
    noise_sd: float = Field(default=0.05, ge=0.0001, le=1)
    max_distance_m: float | None = Field(default=None, gt=0, le=20000)


class Config(Record):
    class_id: str = Field(pattern="^[a-z_]{1,64}$")
    model_id: UUID
    input_origin: Literal["synthetic", "unspecified"]
    clock: Literal["observed_at_utc", "created_at"] = "observed_at_utc"
    start: AwareDatetime
    end: AwareDatetime
    parameters: Parameters

    @field_validator("start", "end")
    @classmethod
    def utc(cls, value: datetime) -> datetime:
        return value.astimezone(UTC)

    @model_validator(mode="after")
    def interval(self) -> Self:
        if self.end <= self.start:
            raise ValueError("Expected nonempty UTC bin")
        return self


class Request(Record):
    environment_id: UUID
    config: Config
    seed: Seed


class Sample(Record):
    cell_id: UUID
    score: Unit
    count: int = Field(default=1, ge=1, le=100000)
    provenance: Origin


class Prediction(Record):
    cell_id: UUID
    estimate: Unit | None
    score_kind: Literal[ScoreKind.RAW_SCORE] = ScoreKind.RAW_SCORE
    provenance_kind: ProvenanceKind
    observed_score: Unit | None = None
    observed_provenance: Origin | None = None
    evidence_count: int = Field(default=0, ge=0)
    support_count: int = Field(ge=0)
    nearest_m: float | None = Field(ge=0)
    supported: bool
    reason: Literal["NO_COMPONENT_EVIDENCE", "DISTANCE_LIMIT"] | None = None
    uncertainty_kind: UncertaintyKind = UncertaintyKind.NONE
    uncertainty: float | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def consistent(self) -> Self:
        if (
            self.supported != (self.estimate is not None)
            or self.supported == (self.reason is not None)
            or self.supported
            == (self.provenance_kind == ProvenanceKind.INSUFFICIENT_EVIDENCE)
        ):
            raise ValueError("Inconsistent support")
        if (self.uncertainty is None) != (
            self.uncertainty_kind == UncertaintyKind.NONE
        ) or (not self.supported and self.uncertainty is not None):
            raise ValueError("Inconsistent uncertainty")
        if (self.observed_score is None) != (self.evidence_count == 0) or (
            self.observed_score is None
        ) != (self.observed_provenance is None):
            raise ValueError("Inconsistent evidence")
        return self


class Diagnostics(Record):
    components: int
    unsupported_components: int
    solved_components: int
    max_relative_residual: float | None
    clipped: int


class Source(Record):
    recording_id: UUID
    sha256: str
    cell_id: UUID
    timestamp: AwareDatetime
    frame_count: int
    score: Unit
    provenance: Origin


class Manifest(Record):
    schema_version: Literal[1] = 1
    algorithm_version: Literal["score-field-v1"] = "score-field-v1"
    run_id: UUID
    request: Request
    created_at: AwareDatetime
    geometry_version: str
    grid_version: str
    graph_version: str
    graph_id: UUID
    projected_crs: str
    model_version: str
    model_sha256: str
    taxonomy_hash: str
    preprocessing: str | None
    input_sha256: str
    recordings: int
    observed_cells: int
    cell_count: int
    supported: int
    diagnostics: Diagnostics
    artifact_id: UUID
    artifact_sha256: str
    target: Literal[ScoreKind.RAW_SCORE] = ScoreKind.RAW_SCORE
    calibrated: Literal[False] = False


class Page(Record):
    manifest: Manifest
    offset: int
    cells: list[Prediction]
