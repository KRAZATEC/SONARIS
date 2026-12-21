"""A deterministic, explicitly simulated study for the offline 2D studio."""

from datetime import UTC, datetime
from functools import lru_cache
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from typing import Literal
from uuid import NAMESPACE_URL, UUID, uuid5

import numpy as np
import soundfile as sf

from sonaris.acoustic.audio import RATE, Wave
from sonaris.acoustic.models import MAPPING, Frame, Grouping, ModelInfo
from sonaris.config import Settings
from sonaris.contracts import ProvenanceKind
from sonaris.geospatial import Location, Options
from sonaris.inference import Record
from sonaris.storage import audio, engine_for, spatial

GEOMETRY = Path(__file__).with_name("meridian.geojson")
SITES = (
    (125, 775),
    (475, 775),
    (775, 775),
    (1025, 675),
    (225, 575),
    (525, 525),
    (875, 475),
    (1075, 325),
    (125, 325),
    (375, 275),
    (625, 125),
    (975, 125),
)
TONES = [200, 800, 400, 600, 1200, 2400, 1600]
HOURS = (8, 20)


class Station(Record):
    index: int
    hour: int
    longitude: float
    latitude: float
    scores: dict[str, float]
    recording_id: UUID | None = None


class Demo(Record):
    seed: Literal[41] = 41
    provenance: Literal["SIMULATED"] = "SIMULATED"
    environment_id: UUID | None = None
    model_id: UUID
    stations: list[Station]


class ToneBands:
    """Synthetic codebook. Each sine carrier encodes a simulated channel."""

    info = ModelInfo(
        id=uuid5(NAMESPACE_URL, "sonaris:demo:41:v1"),
        adapter="Synthetic tone bands",
        version="meridian-1",
        sha256=sha256(str((TONES, list(MAPPING))).encode()).hexdigest(),
        license="Original synthetic signal",
        provenance_kind=ProvenanceKind.SIMULATED,
    )

    def predict(self, waveform: Wave, sample_rate: int) -> list[Frame]:
        frames = []
        for i, chunk in enumerate(waveform.reshape(-1, sample_rate // 4)):
            bands = np.abs(np.fft.rfft(chunk))[np.array(TONES) // 4] * 20 / len(chunk)
            frames.append(
                Frame(
                    start_ms=i * 250,
                    end_ms=(i + 1) * 250,
                    scores=dict(
                        zip(MAPPING, np.clip(bands, 0, 1).tolist(), strict=True)
                    ),
                    raw=[],
                )
            )
        return frames


@lru_cache(maxsize=24)
def signal(index: int, hour: int) -> tuple[Station, bytes]:
    from pyproj import Transformer

    x, y = SITES[index]
    lon, lat = Transformer.from_crs(32631, 4326, always_xy=True).transform(
        500000 + x, 1000000 + y
    )
    rng = np.random.default_rng([41, index, hour])
    traffic = max(
        np.exp(-((x - a) ** 2 + (y - b) ** 2) / 90000)
        for a, b in [(370, 275), (880, 490), (490, 680)]
    )
    park = np.exp(-((x - 190) ** 2 + (y - 625) ** 2) / 62000)
    night = hour == 20
    profile = np.array(
        [
            0.13 + 0.86 * traffic * (0.51 if night else 1),
            0.54 * traffic,
            0.44 * traffic * (0.15 if night else 1),
            0.22 + 0.4 * park,
            0.68 if night else 0.18,
            0.07 + 0.87 * park,
            0.08,
        ]
    )
    t = np.arange(4 * RATE) / RATE
    wave = np.zeros_like(t)
    for j, hz in enumerate(TONES):
        envelope = np.interp(t, np.linspace(0, 4, 17), rng.uniform(0.48, 1.25, 17))
        wave += 0.1 * profile[j] * envelope * np.sin(2 * np.pi * hz * t)
    samples = wave.astype(np.float32)
    buf = BytesIO()
    sf.write(buf, samples, RATE, format="WAV", subtype="FLOAT")
    frames = ToneBands().predict(samples, RATE)
    scores = {k: float(np.mean([f.scores[k] for f in frames])) for k in MAPPING}
    return Station(
        index=index, hour=hour, longitude=lon, latitude=lat, scores=scores
    ), buf.getvalue()


def preview() -> Demo:
    return Demo(
        model_id=ToneBands.info.id,
        stations=[signal(i, h)[0] for h in HOURS for i in range(len(SITES))],
    )


def create(settings: Settings, session: UUID) -> Demo:
    # Partition demo workspaces without changing coordinates or synthetic signals.
    # Otherwise two browsers on the same service double every evidence count.
    import json

    source = json.loads(GEOMETRY.read_bytes())
    source["source"] += f" / session {session}"
    env = spatial.import_environment(
        settings,
        json.dumps(source, separators=(",", ":")).encode(),
        Options(
            name="Meridian", attribution="SONARIS synthetic district", cell_size_m=50
        ),
    )
    stations = []
    with engine_for(settings).connect() as db:
        existing = set(
            db.exec_driver_sql(
                "SELECT id FROM recordings WHERE model_id=? AND environment_id=?",
                (str(ToneBands.info.id), str(env.id)),
            ).scalars()
        )
    for station in preview().stations:
        rid = uuid5(session, f"meridian/{station.index}/{station.hour}")
        if str(rid) not in existing:
            audio.analyze(
                settings,
                signal(station.index, station.hour)[1],
                ToneBands(),
                Grouping(),
                recording_id=rid,
                synthetic_input=True,
                location=Location(
                    environment_id=env.id,
                    longitude=station.longitude,
                    latitude=station.latitude,
                ),
                observed_at=datetime(2026, 1, 1, station.hour, tzinfo=UTC),
            )
        stations.append(station.model_copy(update={"recording_id": rid}))
    return Demo(environment_id=env.id, model_id=ToneBands.info.id, stations=stations)
