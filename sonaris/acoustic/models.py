import io
import json
import zipfile
from hashlib import sha256
from importlib import import_module
from pathlib import Path
from typing import Annotated, Literal, Protocol, Self
from uuid import NAMESPACE_URL, UUID, uuid5

import numpy as np
from pydantic import BaseModel, Field, model_validator

from sonaris.config import Settings, checked
from sonaris.contracts import ProvenanceKind, ScoreKind
from sonaris.storage import publish

from .audio import RATE, AudioError, Wave

HASH = "4d8b4a53282dc83ef04e3e7dbc4fbc98082e34e44ed798e16c3a0cdd4c584faf"
VERSION = "fcd63e19bd0a7a0d3d8c9c070af1898f7dd29675"
MODEL_ID = uuid5(NAMESPACE_URL, "yamnet:" + HASH)
MAPPING: dict[str, list[int]] = json.loads(
    Path(__file__).with_name("taxonomy.json").read_bytes()
)
if sorted(i for group in MAPPING.values() for i in group) != list(
    range(521)
) or not all(MAPPING.values()):
    raise RuntimeError("Invalid taxonomy")
TAX_HASH = sha256(json.dumps(MAPPING, sort_keys=True).encode()).hexdigest()
type Score = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]


class ModelInfo(BaseModel):
    id: UUID
    adapter: str
    version: str
    sha256: str = Field(pattern="^[a-f0-9]{64}$")
    taxonomy_hash: str = TAX_HASH
    taxonomy_version: Literal[1] = 1
    license: str
    calibrated: Literal[False] = False
    provenance_kind: Literal[
        ProvenanceKind.OBSERVED_CLASSIFICATION, ProvenanceKind.SIMULATED
    ]


class Frame(BaseModel):
    start_ms: int = Field(ge=0)
    end_ms: int = Field(gt=0)
    scores: dict[str, Score]
    raw: list[Score] = Field(max_length=521)
    score_kind: Literal[ScoreKind.RAW_SCORE] = ScoreKind.RAW_SCORE

    @model_validator(mode="after")
    def validate_frame(self) -> Self:
        if self.start_ms >= self.end_ms or self.scores.keys() != MAPPING.keys():
            raise ValueError("Invalid frame boundaries or missing classes")
        return self


class AcousticModel(Protocol):
    info: ModelInfo

    def predict(self, waveform: Wave, sample_rate: int) -> list[Frame]: ...


class Grouping(BaseModel):
    onset: Score = 0.5
    offset: Score = 0.3
    minimum_ms: int = Field(default=100, ge=1, le=120000)

    @model_validator(mode="after")
    def thresholds(self) -> Self:
        if self.offset > self.onset:
            raise ValueError("Invalid hysteresis")
        return self


class Event(BaseModel):
    class_id: str
    start_ms: int
    end_ms: int


def events(frames: list[Frame], config: Grouping) -> list[Event]:
    result = []
    for name in MAPPING:
        start = None
        end = 0
        for frame in frames:
            if start is not None and (
                frame.start_ms > end or frame.scores[name] < config.offset
            ):
                if end - start >= config.minimum_ms:
                    result.append(Event(class_id=name, start_ms=start, end_ms=end))
                start = None
            if start is None and frame.scores[name] >= config.onset:
                start = frame.start_ms
            if start is not None:
                end = frame.end_ms
        if start is not None and end - start >= config.minimum_ms:
            result.append(Event(class_id=name, start_ms=start, end_ms=end))
    return result


def verified(path: Path) -> bytes:
    with checked(path.absolute()).open("rb") as source:
        data = source.read(4126811)
    if sha256(data).hexdigest() != HASH:
        raise AudioError("MODEL_INTEGRITY")
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        labels = archive.read("yamnet_label_list.txt").decode().splitlines()
        if len(labels) != 521 or not all(labels):
            raise AudioError("MODEL_TAXONOMY")
    return data


def install(
    settings: Settings, source: Path, digest: str, version: str, taxonomy: Path
) -> UUID:
    for path in (source, taxonomy):
        if (
            str(path).startswith(("//", chr(92)))
            or ".." in path.parts
            or not checked(path.absolute()).is_file()
        ):
            raise AudioError("INVALID_MODEL_PATH")
    if (
        digest.lower() != HASH
        or version != VERSION
        or taxonomy.stat().st_size > 65536
        or json.loads(taxonomy.read_bytes()) != MAPPING
    ):
        raise AudioError("MODEL_INTEGRITY")
    publish(settings.artifact(str(MODEL_ID)), verified(source))
    return MODEL_ID


class Yamnet:
    info = ModelInfo(
        id=MODEL_ID,
        adapter="YAMNet-TFLite",
        version=VERSION,
        sha256=HASH,
        license="Apache-2.0",
        provenance_kind=ProvenanceKind.OBSERVED_CLASSIFICATION,
    )

    def __init__(self, settings: Settings, model_id: UUID | None = None):
        if model_id not in (None, MODEL_ID):
            raise AudioError("MODEL_UNAVAILABLE", 503)
        try:
            weights = verified(settings.artifact(str(MODEL_ID)))
            tf = import_module("tensorflow")
            self.runtime = tf.lite.Interpreter(model_content=weights, num_threads=1)
            self.runtime.allocate_tensors()
            self.input = self.runtime.get_input_details()[0]["index"]
            self.output = self.runtime.get_output_details()[0]["index"]
        except (OSError, ImportError, RuntimeError, ValueError, AudioError) as exc:
            raise AudioError("MODEL_UNAVAILABLE", 503) from exc

    def predict(self, waveform: Wave, sample_rate: int) -> list[Frame]:
        if sample_rate != RATE or not len(waveform):
            raise AudioError("INVALID_SAMPLES")
        frames = []
        for start in range(0, len(waveform), 7680):
            end = min(start + 15600, len(waveform))
            patch = np.pad(waveform[start:end], (0, 15600 - (end - start)))
            self.runtime.set_tensor(self.input, patch)
            self.runtime.invoke()
            raw = self.runtime.get_tensor(self.output)[0].tolist()
            if len(raw) != 521:
                raise AudioError("MODEL_OUTPUT", 503)
            scores = {
                key: max(raw[i] for i in indices) for key, indices in MAPPING.items()
            }
            frames.append(
                Frame(
                    start_ms=start // 16,
                    end_ms=(end + 15) // 16,
                    scores=scores,
                    raw=raw,
                )
            )
            if end == len(waveform):
                break
        return frames
