import io
from hashlib import sha256
from pathlib import Path
from uuid import UUID

import numpy as np
import pytest
import soundfile as sf
from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError

from backend.app import create_app
from sonaris.acoustic.audio import AudioError, Wave, decode, features
from sonaris.acoustic.evaluation import Label, evaluate, urban_sound
from sonaris.acoustic.models import (
    MAPPING,
    MODEL_ID,
    Frame,
    Grouping,
    ModelInfo,
    Yamnet,
    events,
)
from sonaris.config import Settings
from sonaris.contracts import ProvenanceKind
from sonaris.storage import engine_for, initialize
from sonaris.storage.audio import analyze, delete, observations


def signal(*frequencies: int, rate: int = 22050) -> Wave:
    t = np.arange(rate) / rate
    y = np.zeros(rate, dtype=np.float32)
    for f in frequencies:
        y += 0.2 * np.sin(2 * np.pi * f * t)
    return y


def encode(samples: Wave, fmt: str = "WAV", rate: int = 22050) -> bytes:
    stream = io.BytesIO()
    sf.write(
        stream, samples, rate, format=fmt, subtype="FLOAT" if fmt == "WAV" else "PCM_16"
    )
    return stream.getvalue()


class FixtureModel:
    """Synthetic codebook for tests only. Two tones encode two independent tags."""

    info = ModelInfo(
        id=UUID(int=1),
        adapter="FixtureModel",
        version="tone-v1",
        sha256=sha256(b"440:music,880:horns_alerts;0.2fs").hexdigest(),
        license="test only",
        provenance_kind=ProvenanceKind.SIMULATED,
    )

    def predict(self, waveform: Wave, sample_rate: int) -> list[Frame]:
        assert sample_rate == 16000
        spectrum = np.abs(np.fft.rfft(waveform, n=sample_rate)) / (sample_rate * 0.1)
        scores = dict.fromkeys(MAPPING, 0.0)
        scores.update(
            music=min(1.0, float(spectrum[440])),
            horns_alerts=min(1.0, float(spectrum[880])),
        )
        return [
            Frame(start_ms=0, end_ms=1000, scores=scores, raw=list(scores.values()))
        ]


@pytest.fixture
def settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Settings:
    monkeypatch.setenv("SONARIS_DATA_ROOT", str(tmp_path / "workspace"))
    config = Settings.load()
    initialize(config)
    return config


@pytest.mark.parametrize("fmt", ["WAV", "FLAC"])
def test_features(fmt: str) -> None:
    raw = encode(np.column_stack([signal(440)] * 2), fmt)
    audio = decode(raw, len(raw), 1)
    assert len(audio.waveform) == 16000 and audio.meta.sha256 == sha256(raw).hexdigest()
    assert audio.meta.channels == 2 and audio.meta.sample_rate_hz == 22050
    assert audio.meta.duration_ms == 1000 and audio.meta.format == fmt
    f = features(audio)
    assert f.rms_fs == pytest.approx(0.2 / np.sqrt(2), abs=0.0001)
    assert f.centroid_hz == pytest.approx(440, abs=25)
    assert f.entropy_bits is not None and 0 < f.entropy_bits < 9
    assert (
        len(f.mean_stft_magnitude_fs) == 257
        and len(f.mean_log_mel_ln_power) == 40
        and len(f.mean_mfcc) == 13
    )


def test_quality() -> None:
    silent = decode(encode(signal()), 100000, 1)
    assert "SILENT_MONO" in silent.meta.flags
    f = features(silent)
    assert f.rms_fs == 0 and f.centroid_hz is None and f.entropy_bits is None
    assert "POSSIBLE_CLIPPING" in decode(encode(signal() + 1), 100000, 1).meta.flags


@pytest.mark.parametrize(
    "raw",
    [
        b"",
        b"RIFFxxxxWAVE",
        b"fLaCinvalid",
        encode(signal())[:-1],
        encode(signal()[:0]),
        encode(signal() + np.nan),
        encode(signal(), rate=4000),
        encode(np.column_stack([signal()] * 3)),
    ],
)
def test_bad_audio(raw: bytes) -> None:
    with pytest.raises(AudioError):
        decode(raw, 500000, 120)


def test_limits() -> None:
    raw = encode(signal(440))
    for size, duration in [(1, 120), (100000, 0)]:
        with pytest.raises(AudioError) as exc:
            decode(raw, size, duration)
        assert exc.value.status == 413
    with pytest.raises(ValidationError):
        Settings(root=Path("data"), max_bytes=50000001)


def test_grouping() -> None:
    frames = [
        Frame(
            start_ms=i * 100,
            end_ms=i * 100 + 100,
            raw=[],
            scores=dict.fromkeys(MAPPING, v),
        )
        for i, v in enumerate([0.5, 0.4, 0.2, 0.7])
    ]
    result = events(frames, Grouping(minimum_ms=150))
    assert len(result) == 7 and all((e.start_ms, e.end_ms) == (0, 200) for e in result)
    with pytest.raises(ValidationError):
        Grouping(offset=0.8)
    with pytest.raises(ValidationError):
        Frame(start_ms=0, end_ms=1, raw=[], scores={})


@pytest.mark.parametrize("retain", [False, True])
def test_roundtrip(settings: Settings, retain: bool) -> None:
    raw = encode(signal(440, 880))
    result = analyze(settings, raw, FixtureModel(), Grouping(), retain=retain)
    assert {e.class_id for e in result.events} == {"music", "horns_alerts"}
    assert observations(Settings.load(), result.recording_id) == result
    if retain:
        assert (
            result.artifact_id
            and settings.artifact(str(result.artifact_id)).read_bytes() == raw
        )
    else:
        assert result.artifact_id is None and not (settings.root / "artifacts").exists()
    with pytest.raises(IntegrityError):
        analyze(
            settings,
            raw,
            FixtureModel(),
            Grouping(),
            retain=True,
            recording_id=result.recording_id,
        )
    assert len(list((settings.root / "artifacts").iterdir())) == int(retain)
    delete(settings, result.recording_id)
    assert not list((settings.root / "artifacts").iterdir())
    with engine_for(settings).connect() as db:
        for table in ("recordings", "observations", "artifacts", "segments"):
            assert db.exec_driver_sql(f"SELECT count(*) FROM {table}").scalar() == 0


def test_model_integrity(settings: Settings) -> None:
    path = settings.artifact(str(MODEL_ID))
    path.parent.mkdir()
    path.write_bytes(b"wrong")
    with pytest.raises(AudioError, match="MODEL_UNAVAILABLE"):
        Yamnet(settings)


@pytest.mark.anyio
@pytest.mark.parametrize("anyio_backend", ["asyncio"])
async def test_upload(
    settings: Settings, anyio_backend: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    base = "/api/v1/recordings"
    raw = encode(signal(440))
    files = {"file": ("tone.wav", raw)}
    async with AsyncClient(
        transport=ASGITransport(app=create_app()), base_url="http://localhost"
    ) as client:
        assert (
            await client.post(base, files={"file": ("x.wav", b"bad")})
        ).status_code == 422
        assert (
            await client.post(
                base, files=files, headers={"origin": "https://example.org"}
            )
        ).status_code == 403
        assert (
            await client.post(base, files={"file": ("../../unsafe.wav", raw)})
        ).status_code == 422
        from uuid import uuid4

        from sonaris.application import queue, worker

        owner = uuid4()
        assert queue.register(settings, owner, False)
        rid = (
            (await client.post(base, files=files))
            .raise_for_status()
            .json()["recording_id"]
        )
        assert (await client.post(base, files=files)).status_code == 409
        response = await client.post(f"{base}/{rid}/analyze")
        assert (
            response.status_code == 503
            and response.json()["code"] == "MODEL_UNAVAILABLE"
        )
        assert (await client.delete(f"{base}/{rid}?confirm=true")).status_code == 204
        assert not (settings.root / "artifacts").exists()
        monkeypatch.setattr(worker, "Yamnet", lambda *_: FixtureModel())
        assert queue.register(settings, owner, True)
        rid = (
            (await client.post(base, files=files))
            .raise_for_status()
            .json()["recording_id"]
        )
        route = f"{base}/{rid}"
        response = await client.post(route + "/analyze", json={"retain_raw": True})
        assert response.status_code == 202
        assert worker.step(settings, owner)
        assert (await client.get(route + "/observations")).json()["model"][
            "provenance_kind"
        ] == "SIMULATED"
        assert (await client.delete(route)).status_code == 409
        assert (await client.delete(route + "?confirm=true")).status_code == 204
        assert (await client.get(route + "/observations")).status_code == 404
    monkeypatch.setenv("SONARIS_MAX_BYTES", "100")
    async with AsyncClient(
        transport=ASGITransport(app=create_app()), base_url="http://localhost"
    ) as client:
        assert (await client.post(base, files=files)).status_code == 413


def test_urban(tmp_path: Path) -> None:
    path = tmp_path / "metadata.csv"
    path.write_text(
        "slice_file_name,fsID,fold,classID,class\na.wav,1,1,3,dog_bark\nb.wav,2,10,8,siren\n"
    )
    rows = urban_sound(path)
    assert [r.fold for r in rows] == [1, 10]
    path.write_text(path.read_text().replace("b.wav,2", "b.wav,1"))
    with pytest.raises(ValueError, match="source"):
        urban_sound(path)


def test_evaluate() -> None:
    rows = [Label(clip="train", source="0", fold=1, tags={"music"})]
    predictions = {}
    for i, (tones, tags) in enumerate(
        [
            ((440,), {"music"}),
            ((880,), {"horns_alerts"}),
            ((440, 880), {"music", "horns_alerts"}),
        ],
        1,
    ):
        rows.append(Label(clip=str(i), source=str(i), fold=2, tags=tags))
        waveform = decode(encode(signal(*tones)), 100000, 1).waveform
        predictions[str(i)] = FixtureModel().predict(waveform, 16000)[0].scores
    report = evaluate(rows, predictions, 2)
    print(report.model_dump_json())
    assert report.mean_average_precision == report.macro_f1 == 1
    assert report.per_class["music"].support == 2
    predictions["1"]["music"] = 0
    assert evaluate(rows, predictions, 2).macro_f1 < 1
    with pytest.raises(ValueError):
        evaluate(rows, {}, 2)
