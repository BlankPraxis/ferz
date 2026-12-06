"""Generate ferz's original sound effects (``src/ferz/gui/assets/sounds/*.wav``).

The piece sounds are a small physical model of wood being struck (modal synthesis): a very
short impact (a shaped impulse plus a breath of noise) excites a bank of decaying resonators
tuned like a wooden piece and board, followed by two faint early reflections for the table
and room. Changing the impact strength, the resonances and their damping gives a soft
placement, a harder piece-on-piece capture clack, and so on. Notifications (check, game start
and end) are soft bell tones.

Everything is computed here from seeded noise and fixed parameters, so the files are
reproducible and original to this project (MIT, like the rest of ferz). No recording or other
application's sound is used. Output: 16-bit mono PCM at 44.1 kHz.

Usage::

    .venv/bin/python tools/generate_sounds.py
"""

from __future__ import annotations

import math
import random
import struct
import wave
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "src" / "ferz" / "gui" / "assets" / "sounds"
RATE = 44_100

Signal = list[float]
# (frequency Hz, relative amplitude, decay time constant in seconds)
Modes = tuple[tuple[float, float, float], ...]

# A boxwood piece set down on a wooden board: the board's low body, the piece's main
# knock modes, and a few quickly damped high modes that give the "click" of contact.
PLACEMENT_MODES: Modes = (
    (160, 0.18, 0.014),
    (430, 0.75, 0.018),
    (720, 0.85, 0.014),
    (1150, 0.90, 0.011),
    (1720, 0.70, 0.008),
    (2600, 0.45, 0.005),
    (3700, 0.25, 0.003),
)
# Two hard pieces knocking together: brighter, harder, shorter.
CLACK_MODES: Modes = (
    (620, 0.55, 0.012),
    (1150, 1.00, 0.010),
    (1870, 0.80, 0.007),
    (2780, 0.55, 0.005),
    (3900, 0.35, 0.003),
    (5200, 0.18, 0.002),
)


def zeros(seconds: float) -> Signal:
    return [0.0] * int(RATE * seconds)


def mix(*layers: tuple[float, float, Signal]) -> Signal:
    """Sum ``(start s, gain, signal)`` layers."""
    length = max(int(start * RATE) + len(sig) for start, _, sig in layers)
    out = [0.0] * length
    for start, gain, sig in layers:
        offset = int(start * RATE)
        for i, value in enumerate(sig):
            out[offset + i] += gain * value
    return out


def impact(seed: int, width_ms: float, noise: float, seconds: float) -> Signal:
    """Excitation: a raised-cosine pulse ``width_ms`` wide plus a short decaying noise."""
    rng = random.Random(seed)
    width = max(int(RATE * width_ms / 1000), 2)
    out = zeros(seconds)
    for i in range(width):
        out[i] = 0.5 - 0.5 * math.cos(2 * math.pi * i / (width - 1))
    for i in range(min(len(out), int(RATE * 0.004))):
        out[i] += noise * math.exp(-i / (RATE * 0.0009)) * rng.uniform(-1, 1)
    return out


def resonate(excitation: Signal, modes: Modes, detune: float = 1.0) -> Signal:
    """Drive two-pole resonators (one per mode) with ``excitation`` and sum them."""
    out = [0.0] * len(excitation)
    for freq, amp, tau in modes:
        w = 2 * math.pi * freq * detune / RATE
        r = math.exp(-1.0 / (tau * RATE))
        a1, a2 = 2 * r * math.cos(w), -r * r
        # The impulse response is gain * r**n * sin((n + 1) w) / sin(w): scaling by sin(w)
        # makes ``amp`` the mode's initial amplitude whatever its frequency.
        gain = amp * math.sin(w)
        y1 = y2 = 0.0
        for i, x in enumerate(excitation):
            y = gain * x + a1 * y1 + a2 * y2
            out[i] += y
            y2, y1 = y1, y
    return out


def room(sig: Signal) -> Signal:
    """Two faint early reflections (table and nearby surfaces)."""
    return mix((0.0, 1.0, sig), (0.0071, 0.16, sig), (0.0133, 0.09, sig))


def knock(
    seed: int, modes: Modes, *, width_ms: float, noise: float, detune: float, seconds: float
) -> Signal:
    return room(resonate(impact(seed, width_ms, noise, seconds), modes, detune))


def placement(seed: int, detune: float = 1.0, firm: float = 1.0) -> Signal:
    """A piece put down on the board. ``firm`` > 1 is a harder, slightly brighter landing."""
    return knock(
        seed,
        PLACEMENT_MODES,
        width_ms=0.32 / firm,
        noise=0.25 * firm,
        detune=detune,
        seconds=0.14,
    )


def clack(seed: int, detune: float = 1.0) -> Signal:
    """Two pieces striking each other."""
    return knock(seed, CLACK_MODES, width_ms=0.25, noise=0.45, detune=detune, seconds=0.09)


def bell(freq: float, amp: float, tau: float, seconds: float) -> Signal:
    """A soft notification tone: fundamental plus a weaker overtone."""
    out = []
    for i in range(int(RATE * seconds)):
        t = i / RATE
        overtone = 0.15 * math.exp(-t / (tau * 0.4)) * math.sin(2 * math.pi * freq * 2.0 * t)
        out.append(amp * math.exp(-t / tau) * (math.sin(2 * math.pi * freq * t) + overtone))
    return out


def finish(sig: Signal, peak: float) -> Signal:
    """Remove DC, fade the tail (no clicks) and normalise to ``peak``."""
    mean = sum(sig) / len(sig)
    out = [v - mean for v in sig]
    fade = int(RATE * 0.012)
    n = len(out)
    for i in range(min(fade, n)):
        out[n - 1 - i] *= i / fade
    top = max(abs(v) for v in out) or 1.0
    return [v * peak / top for v in out]


SOUNDS: dict[str, Signal] = {
    "move": finish(placement(seed=11), 0.72),
    # The capturing piece knocks the captured one, then lands on its square.
    "capture": finish(
        mix((0.0, 1.0, clack(seed=21)), (0.028, 0.75, placement(22, 0.97, firm=1.3))), 0.88
    ),
    # King, then rook.
    "castle": finish(mix((0.0, 1.0, placement(31, 1.0)), (0.115, 0.85, placement(32, 1.06))), 0.75),
    "check": finish(
        mix((0.0, 1.0, placement(seed=41, firm=1.2)), (0.04, 0.55, bell(1175, 1.0, 0.09, 0.32))),
        0.80,
    ),
    "promote": finish(
        mix(
            (0.0, 1.0, placement(seed=51, firm=1.2)),
            (0.05, 0.40, bell(784, 1.0, 0.08, 0.22)),
            (0.12, 0.40, bell(1047, 1.0, 0.08, 0.22)),
            (0.19, 0.40, bell(1568, 1.0, 0.11, 0.32)),
        ),
        0.80,
    ),
    "start": finish(
        mix((0.0, 1.0, bell(659, 1.0, 0.14, 0.40)), (0.11, 1.0, bell(988, 1.0, 0.18, 0.50))), 0.55
    ),
    "end": finish(
        mix(
            (0.0, 1.0, bell(523, 1.0, 0.30, 0.95)),
            (0.07, 0.9, bell(659, 1.0, 0.30, 0.90)),
            (0.14, 0.85, bell(784, 1.0, 0.35, 0.90)),
        ),
        0.60,
    ),
}


def write(name: str, sig: Signal) -> Path:
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"{name}.wav"
    frames = b"".join(struct.pack("<h", round(max(-1.0, min(1.0, v)) * 32767)) for v in sig)
    with wave.open(str(path), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(RATE)
        out.writeframes(frames)
    return path


def main() -> None:
    for name, sig in SOUNDS.items():
        path = write(name, sig)
        print(f"{path.name}: {len(sig) / RATE * 1000:.0f} ms, {path.stat().st_size} bytes")


if __name__ == "__main__":
    main()
