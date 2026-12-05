"""Seekable Ogg Opus recording input."""

from pathlib import Path
from typing import Self

import numpy as np
import soundfile as sf
from numpy.typing import NDArray


class OpusReader:
    def __init__(self, path: Path) -> None:
        self._file = sf.SoundFile(path)
        self.sample_rate = self._file.samplerate
        self.frame_count = self._file.frames

    def read(self, offset: int, frames: int) -> NDArray[np.float32]:
        self._file.seek(offset)
        return self._file.read(frames, dtype="float32", always_2d=False)

    def close(self) -> None:
        self._file.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()
