from datetime import UTC, datetime
from enum import StrEnum
from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator


class ProvenanceKind(StrEnum):
    OBSERVED_CLASSIFICATION = "OBSERVED_CLASSIFICATION"
    OBSERVED_LABEL = "OBSERVED_LABEL"
    INFERRED = "INFERRED"
    SIMULATED = "SIMULATED"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"


class ScoreKind(StrEnum):
    RAW_SCORE = "RAW_SCORE"
    CALIBRATED_PROBABILITY = "CALIBRATED_PROBABILITY"
    RELATIVE_ACTIVITY_INDEX = "RELATIVE_ACTIVITY_INDEX"


class UncertaintyKind(StrEnum):
    ENSEMBLE_SPREAD = "ENSEMBLE_SPREAD"
    GP_POSTERIOR_SD = "GP_POSTERIOR_SD"
    CALIBRATED_INTERVAL = "CALIBRATED_INTERVAL"
    NONE = "NONE"


class JobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


class Job(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    schema_version: Literal[1] = 1
    id: UUID
    type: str = Field(min_length=1)
    status: JobStatus
    input_fingerprint: str = Field(pattern="^[0-9a-f]{64}$")
    progress: float = Field(ge=0, le=1)
    attempts: int = Field(ge=0)
    worker_id: UUID | None = None
    lease_until: AwareDatetime | None = None
    heartbeat_at: AwareDatetime | None = None
    error_code: str | None = None
    result_id: UUID | None = None
    created_at: AwareDatetime
    updated_at: AwareDatetime

    @field_validator("created_at", "updated_at", "lease_until", "heartbeat_at")
    @classmethod
    def utc(cls, value: datetime | None) -> datetime | None:
        return value.astimezone(UTC) if value else None
