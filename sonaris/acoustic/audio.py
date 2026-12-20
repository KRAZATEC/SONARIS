import io
import math
from dataclasses import dataclass
from hashlib import sha256
from typing import Literal

import numpy as np
import soundfile as sf
from numpy.typing import NDArray
from pydantic import BaseModel, ConfigDict
from scipy.fft import dct
from scipy.signal import resample_poly

type Wave = NDArray[np.float32]
RATE = 16000
PREPROCESSING = "mono-mean-poly16k-clip-v1"


class AudioError(Exception):
    def __init__(self, code: str, status: int = 422):
        self.code = code
        self.status = status
        super().__init__(code)


class Features(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    rms_fs: float
    centroid_hz: float | None
    entropy_bits: float | None
    mean_stft_magnitude_fs: list[float]
    mean_log_mel_ln_power: list[float]
    mean_mfcc: list[float]


class Metadata(BaseModel):
    input_origin: Literal["unspecified", "synthetic"] = "unspecified"
    sha256: str
    format: Literal["WAV", "FLAC"]
    sample_rate_hz: int
    channels: int
    frames: int
    duration_ms: int
    flags: list[str]
    preprocessing: str = PREPROCESSING
    spl_calibrated: Literal[False] = False


@dataclass
class Audio:
    meta: Metadata
    waveform: Wave
    rms: float


def decode(raw: bytes, max_bytes: int, max_seconds: int) -> Audio:
    if len(raw) > max_bytes:
        raise AudioError("UPLOAD_LIMIT", 413)
    if raw.startswith(b"RIFF") and raw[8:12] == b"WAVE":
        if int.from_bytes(raw[4:8], "little") + 8 != len(raw):
            raise AudioError("INVALID_WAV_LENGTH")
        # libsndfile tolerates truncated data chunks. Check every declared extent.
        pos = 12
        chunks = 0
        while pos < len(raw):
            chunks += 1
            if chunks > 1024 or pos + 8 > len(raw):
                raise AudioError("INVALID_WAV_HEADER")
            size = int.from_bytes(raw[pos + 4 : pos + 8], "little")
            pos += 8 + size
            if pos > len(raw):
                raise AudioError("INVALID_WAV_LENGTH")
            pos += size % 2
    elif not raw.startswith(b"fLaC"):
        raise AudioError("INVALID_AUDIO")
    try:
        with sf.SoundFile(io.BytesIO(raw)) as stream:
            rate, channels, count = stream.samplerate, stream.channels, stream.frames
            if (
                stream.format not in {"WAV", "WAVEX", "FLAC"}
                or stream.subtype
                not in {
                    "PCM_U8",
                    "PCM_16",
                    "PCM_24",
                    "PCM_32",
                    "FLOAT",
                    "DOUBLE",
                    "PCM_S8",
                }
                or not 8000 <= rate <= 96000
                or channels not in (1, 2)
                or count <= 0
            ):
                raise AudioError("UNSUPPORTED_AUDIO")
            if count > rate * max_seconds or count * channels * 4 > 100_000_000:
                raise AudioError("DECODE_LIMIT", 413)
            mono = np.empty(count, dtype=np.float32)
            total = 0.0
            peak = 0.0
            for start in range(0, count, 65536):
                n = min(count - start, 65536)
                block = stream.read(n, dtype="float32", always_2d=True)
                if len(block) != n or not np.isfinite(block).all():
                    raise AudioError("INVALID_SAMPLES")
                peak = max(peak, float(np.abs(block).max()))
                if peak > 16:
                    raise AudioError("INVALID_SAMPLES")
                total += float(np.square(block, dtype=np.float64).sum())
                mono[start : start + n] = block.mean(axis=1)
            fmt = stream.format
    except (sf.SoundFileError, ValueError, OverflowError) as exc:
        raise AudioError("INVALID_AUDIO") from exc
    flags = []
    if peak >= 0.999:
        flags.append("POSSIBLE_CLIPPING")
    if not mono.any():
        flags.append("SILENT_MONO")
    factor = math.gcd(rate, RATE)
    signal = np.asarray(
        resample_poly(mono, RATE // factor, rate // factor), dtype=np.float32
    )
    meta = Metadata(
        sha256=sha256(raw).hexdigest(),
        format="FLAC" if fmt == "FLAC" else "WAV",
        sample_rate_hz=rate,
        channels=channels,
        frames=count,
        duration_ms=math.ceil(count * 1000 / rate),
        flags=flags,
    )
    return Audio(meta, signal, math.sqrt(total / (count * channels)))


def features(audio: Audio) -> Features:
    # Hann analysis, 25 ms windows, 10 ms hops, final frame padded.
    signal = audio.waveform
    windows = np.lib.stride_tricks.sliding_window_view(np.pad(signal, (0, 399)), 400)[
        ::160
    ]
    hann = np.hanning(400).astype(np.float32)
    hz = np.fft.rfftfreq(512, 1 / RATE)
    edges = 700 * (np.geomspace(1, 1 + 8000 / 700, 42) - 1)
    slopes = np.diff(edges)
    ramps = hz[:, None] - edges[None, :]
    bank = np.maximum(
        0, np.minimum(ramps[:, :-2] / slopes[:-1], -ramps[:, 2:] / slopes[1:])
    )
    spectrum = np.zeros(257)
    mel = np.zeros(40)
    for start in range(0, len(windows), 512):
        mag = (
            np.abs(np.fft.rfft(windows[start : start + 512] * hann, n=512)) / hann.sum()
        )
        spectrum += mag.sum(axis=0)
        mel += np.log(np.maximum(mag**2 @ bank, 1e-12)).sum(axis=0)
    spectrum /= len(windows)
    mel /= len(windows)
    centroid = entropy = None
    if spectrum.sum() > 0:
        centroid = float(spectrum @ hz / spectrum.sum())
        power = spectrum**2
        p = power[power > 0] / power.sum()
        entropy = float(-p @ np.log2(p))
    return Features(
        rms_fs=audio.rms,
        centroid_hz=centroid,
        entropy_bits=entropy,
        mean_stft_magnitude_fs=spectrum.tolist(),
        mean_log_mel_ln_power=mel.tolist(),
        mean_mfcc=dct(mel, norm="ortho")[:13].tolist(),
    )
