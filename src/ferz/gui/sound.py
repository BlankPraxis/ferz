"""Sound effects without extra dependencies (pure Python; no Qt).

Qt's multimedia module is not part of PySide6-Essentials and, on Linux, needs system audio
libraries, so ferz plays its WAV files with what the platform already has (decision D25):

* Windows: the standard library's ``winsound`` (asynchronous, from a file);
* macOS: ``afplay``, which every macOS installation has;
* Linux and others: the first of ``paplay`` (PulseAudio / PipeWire), ``pw-play`` (PipeWire)
  or ``aplay`` (ALSA) found on ``PATH``.

When none is available, :attr:`SoundPlayer.available` is False, playing does nothing and the
settings dialog says what to install. Volume is applied by scaling the samples into cached
temporary files, so every backend plays at the chosen level. Players are started without
waiting for them; finished processes are reaped on the next call.
"""

from __future__ import annotations

import array
import enum
import io
import logging
import shutil
import subprocess
import sys
import tempfile
import wave
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Final

from ferz.gui.assets import read_asset

log = logging.getLogger(__name__)


class Sound(enum.StrEnum):
    MOVE = "move"
    CAPTURE = "capture"
    CASTLE = "castle"
    CHECK = "check"
    PROMOTE = "promote"
    START = "start"
    END = "end"


def sound_for_san(san: str) -> Sound:
    """The sound of a move from its SAN: check, then promotion, castling, capture, move."""
    if san.endswith(("+", "#")):
        return Sound.CHECK
    if "=" in san:
        return Sound.PROMOTE
    if san.startswith("O-O"):
        return Sound.CASTLE
    if "x" in san:
        return Sound.CAPTURE
    return Sound.MOVE


LINUX_PLAYERS: Final = ("paplay", "pw-play", "aplay")
LINUX_HINT: Final = (
    "No audio player was found. To hear sounds, install one, for example on Debian or "
    "Ubuntu (including WSL): sudo apt install pulseaudio-utils"
)

Spawn = Callable[[Sequence[str]], object]


def _spawn(args: Sequence[str]) -> subprocess.Popen[bytes]:
    return subprocess.Popen(
        list(args),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


class SoundPlayer:
    """Plays :class:`Sound` effects at a volume of 0-100 through the platform's player."""

    def __init__(
        self,
        platform: str = sys.platform,
        which: Callable[[str], str | None] = shutil.which,
        spawn: Spawn = _spawn,
    ) -> None:
        self._spawn = spawn
        self._processes: list[object] = []
        self._tempdir: tempfile.TemporaryDirectory[str] | None = None
        self._files: dict[tuple[Sound, int], Path] = {}
        self._command: list[str] | None = None
        self.backend: str | None = None
        self.hint = ""
        if platform == "win32":
            self.backend = "winsound"
        elif platform == "darwin" and which("afplay"):
            self.backend, self._command = "afplay", ["afplay"]
        else:
            for name in LINUX_PLAYERS:
                path = which(name)
                if path:
                    self.backend = name
                    self._command = [path, "-q"] if name == "aplay" else [path]
                    break
            else:
                self.hint = LINUX_HINT

    @property
    def available(self) -> bool:
        return self.backend is not None

    def play(self, sound: Sound, volume: int) -> bool:
        """Start playing ``sound``; returns False if nothing could be played."""
        if self.backend is None or volume <= 0:
            return False
        self._reap()
        try:
            path = self._file(sound, max(0, min(100, volume)))
            if self.backend == "winsound":
                _play_with_winsound(path)
                return True
            assert self._command is not None
            self._processes.append(self._spawn([*self._command, str(path)]))
            return True
        except Exception:  # sound must never break the game
            log.exception("could not play %s with %s", sound, self.backend)
            return False

    def close(self) -> None:
        if self._tempdir is not None:
            self._tempdir.cleanup()
            self._tempdir = None
            self._files.clear()

    def _reap(self) -> None:
        self._processes = [p for p in self._processes if getattr(p, "poll", lambda: 0)() is None]

    def _file(self, sound: Sound, volume: int) -> Path:
        key = (sound, volume)
        path = self._files.get(key)
        if path is None:
            if self._tempdir is None:
                self._tempdir = tempfile.TemporaryDirectory(prefix="ferz-sounds-")
            path = Path(self._tempdir.name) / f"{sound.value}-{volume}.wav"
            path.write_bytes(scaled_wav(read_asset("sounds", f"{sound.value}.wav"), volume))
            self._files[key] = path
        return path


def _play_with_winsound(path: Path) -> None:
    if sys.platform == "win32":
        import winsound  # noqa: PLC0415  (Windows-only standard module)

        flags = winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT
        winsound.PlaySound(str(path), flags)
    else:
        raise RuntimeError("winsound is only available on Windows")


def scaled_wav(data: bytes, volume: int) -> bytes:
    """``data`` (16-bit PCM WAV) with its samples scaled to ``volume`` percent."""
    with wave.open(io.BytesIO(data)) as source:
        params = source.getparams()
        frames = source.readframes(source.getnframes())
    if params.sampwidth != 2:
        raise ValueError("expected 16-bit samples")
    samples = array.array("h", frames)
    if sys.byteorder == "big":
        samples.byteswap()
    # A perceptual (roughly logarithmic) curve: 50 % sounds about half as loud as 100 %.
    gain = (volume / 100) ** 2
    scaled = array.array("h", (int(s * gain) for s in samples))
    if sys.byteorder == "big":
        scaled.byteswap()
    out = io.BytesIO()
    with wave.open(out, "wb") as target:
        target.setparams(params)
        target.writeframes(scaled.tobytes())
    return out.getvalue()
