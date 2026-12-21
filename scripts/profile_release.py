"""Separate process peaks and per-iteration wall times for fixed synthetic tasks."""

import json
import sys
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import numpy as np
import soundfile as sf
from reconstruction_smoke import peak_bytes, synthetic_score
from threadpoolctl import threadpool_limits

from sonaris.acoustic.audio import RATE, decode, features
from sonaris.acoustic.models import HASH, MODEL_ID, Yamnet, verified
from sonaris.config import Settings
from sonaris.contracts import ProvenanceKind
from sonaris.geospatial import Options
from sonaris.geospatial.grid import compile_grid
from sonaris.inference import Method, Parameters, Sample
from sonaris.inference.evaluation import evaluate
from sonaris.storage import initialize, publish


def profile(mode: str) -> dict[str, object]:
    result: dict[str, object] = {"task": mode, "numeric_threads": 1}
    times = []
    with TemporaryDirectory() as directory:
        if mode == "grid":
            raw = Path("fixtures/neighbourhood.geojson").read_bytes()
            for _ in range(10):
                t = perf_counter()
                grid = compile_grid(
                    raw, Options(name="Synthetic", attribution="SONARIS")
                )
                train = [
                    Sample(
                        cell_id=c.id,
                        score=synthetic_score(c),
                        provenance=ProvenanceKind.SIMULATED,
                    )
                    for c in grid.cells
                    if c.column < 32 and c.column % 4 == 1 and c.row % 5 == 2
                ]
                held = {c.id: synthetic_score(c) for c in grid.cells if c.column >= 32}
                for method in Method:
                    scores = evaluate(grid, train, held, Parameters(method=method), 31)
                    assert scores.evaluated == 320
                times.append(perf_counter() - t)
                assert len(grid.cells) == 1600 and len(train) == 64
        elif mode == "audio":
            settings = Settings(root=Path(directory))
            initialize(settings)
            publish(settings.artifact(str(MODEL_ID)), verified(Path(sys.argv[3])))
            with BytesIO() as f:
                x = np.arange(30 * 44100) / 44100
                sf.write(
                    f,
                    np.column_stack(
                        [0.1 * np.sin(2 * np.pi * freq * x) for freq in [440, 880]]
                    ),
                    44100,
                    format="WAV",
                    subtype="PCM_16",
                )
                raw = f.getvalue()
            t = perf_counter()
            model = Yamnet(settings)
            result.update(
                model_sha256=HASH,
                load_s=perf_counter() - t,
                seconds=30,
                stereo_hz=44100,
            )
            for _ in range(10):
                t = perf_counter()
                audio = decode(raw, settings.max_bytes, settings.max_seconds)
                features(audio)
                frames = model.predict(audio.waveform, RATE)
                times.append(perf_counter() - t)
                assert frames and all(len(f.raw) == 521 for f in frames)
            result["frames"] = len(frames)
        else:
            raise ValueError("Choose grid or audio")
    result.update(
        seconds_per_run=times,
        p50_s=float(np.percentile(times, 50)),
        p95_s=float(np.percentile(times, 95)),
        peak_bytes=peak_bytes(),
    )
    return result


if __name__ == "__main__":
    with threadpool_limits(limits=1):
        report = profile(sys.argv[1])
    with Path(sys.argv[2]).open("x", encoding="utf8") as out:
        print(json.dumps(report, indent=2), file=out)
    print(report)
