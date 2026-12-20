"""Write an original one-second, two-tone synthetic signal."""

import sys
from pathlib import Path

import numpy as np
import soundfile as sf


def generate(path: Path) -> None:
    t = np.arange(22050) / 22050
    wave = 0.2 * np.sin(2 * np.pi * 440 * t) + 0.1 * np.sin(2 * np.pi * 880 * t)
    with path.open("xb") as out:
        sf.write(out, wave, 22050, format="WAV", subtype="PCM_16")


if __name__ == "__main__":
    generate(Path(sys.argv[1]))
