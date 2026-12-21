"""Local application requests shared by HTTP, SDK and worker."""

from typing import Any, Literal
from uuid import UUID

from pydantic import AwareDatetime, StrictBool

from benchmark.config import Settings
from sonaris.acoustic.models import Grouping
from sonaris.geospatial import Location
from sonaris.inference import Record, Seed
from sonaris.sampling import Plan, Pool


class Options(Record):
    observed_at: AwareDatetime | None = None
    location: Location | None = None
    retain_raw: StrictBool = False
    synthetic_input: StrictBool = False
    grouping: Grouping = Grouping()
    model_id: UUID | None = None


class Analysis(Record):
    recording_id: UUID
    sha256: str
    options: Options


class Simulation(Record):
    scenario_id: UUID


class Experiment(Record):
    seed: Seed
    config: Settings


class Sampling(Record):
    reconstruction_id: UUID
    plan: Plan
    pool: Pool


class Ticket(Record):
    job_id: UUID


class Availability(Record):
    worker_available: bool
    model_available: bool
    queued: int
    running: int


class Spectrum(Record):
    units: Literal["relative magnitude FS"] = "relative magnitude FS"
    sample_rate_hz: Literal[16000] = 16000
    fft_size: Literal[512] = 512
    waveform_peak: list[float] | None = None
    hop_ms: int
    frames: list[list[float]]


class ExperimentResult(Record):
    experiment_id: UUID
    manifest: dict[str, Any]
    metrics: dict[str, Any]
    parquet_id: UUID | None
