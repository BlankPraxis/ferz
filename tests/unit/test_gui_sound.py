"""Sound effects: assets, move-to-sound mapping, volume and player selection (no Qt, silent)."""

from __future__ import annotations

import array
import importlib.util
import io
import wave
from collections.abc import Callable, Sequence
from pathlib import Path

import pytest

from ferz.gui.assets import read_asset
from ferz.gui.sound import LINUX_HINT, Sound, SoundPlayer, scaled_wav, sound_for_san

ROOT = Path(__file__).resolve().parents[2]


def samples(data: bytes) -> tuple[wave._wave_params, array.array[int]]:
    with wave.open(io.BytesIO(data)) as w:
        return w.getparams(), array.array("h", w.readframes(w.getnframes()))


@pytest.mark.parametrize(
    ("san", "sound"),
    [
        ("e4", Sound.MOVE),
        ("Nf3", Sound.MOVE),
        ("exd5", Sound.CAPTURE),
        ("Bxf7+", Sound.CHECK),
        ("Qh7#", Sound.CHECK),
        ("O-O", Sound.CASTLE),
        ("O-O-O", Sound.CASTLE),
        ("e8=Q", Sound.PROMOTE),
        ("dxe8=N", Sound.PROMOTE),
        ("e8=Q+", Sound.CHECK),
    ],
)
def test_sound_for_san(san: str, sound: Sound) -> None:
    assert sound_for_san(san) is sound


@pytest.mark.parametrize("sound", list(Sound))
def test_assets_are_short_clean_pcm(sound: Sound) -> None:
    params, pcm = samples(read_asset("sounds", f"{sound.value}.wav"))
    assert (params.nchannels, params.sampwidth, params.framerate) == (1, 2, 44_100)
    seconds = len(pcm) / params.framerate
    assert 0.05 < seconds < 1.2
    peak = max(abs(s) for s in pcm)
    assert 0.4 * 32767 < peak < 0.95 * 32767  # audible, never clipped
    assert abs(pcm[-1]) < 0.01 * 32767  # faded out: no click at the end
    if sound not in (Sound.START, Sound.END):  # a piece touches the board at once
        first_loud = next(i for i, s in enumerate(pcm) if abs(s) > peak / 2)
        assert first_loud < 0.003 * params.framerate


def test_assets_match_the_generator(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    spec = importlib.util.spec_from_file_location(
        "generate_sounds", ROOT / "tools/generate_sounds.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "OUT", tmp_path)
    module.main()
    assert {p.stem for p in tmp_path.glob("*.wav")} == {s.value for s in Sound}
    for sound in Sound:
        assert (tmp_path / f"{sound.value}.wav").read_bytes() == read_asset(
            "sounds", f"{sound.value}.wav"
        ), sound


def test_volume_scaling() -> None:
    original = read_asset("sounds", "move.wav")
    _, full = samples(original)
    assert scaled_wav(original, 100) == original
    params, half = samples(scaled_wav(original, 50))
    assert params.nframes == len(full)
    peak = max(abs(s) for s in full)
    assert max(abs(s) for s in half) == pytest.approx(peak * 0.25, abs=1)
    _, mute = samples(scaled_wav(original, 0))
    assert not any(mute)


class Spawned:
    def __init__(self) -> None:
        self.commands: list[list[str]] = []

    def __call__(self, args: Sequence[str]) -> object:
        self.commands.append(list(args))
        return self


def finder(*present: str) -> Callable[[str], str | None]:
    def which(name: str) -> str | None:
        return f"/usr/bin/{name}" if name in present else None

    return which


def test_player_selection() -> None:
    assert SoundPlayer(platform="win32", which=finder()).backend == "winsound"
    assert SoundPlayer(platform="darwin", which=finder("afplay")).backend == "afplay"
    assert SoundPlayer(platform="linux", which=finder("aplay", "paplay")).backend == "paplay"
    assert SoundPlayer(platform="linux", which=finder("aplay", "pw-play")).backend == "pw-play"
    none = SoundPlayer(platform="linux", which=finder())
    assert not none.available and none.hint == LINUX_HINT and "pulseaudio-utils" in none.hint
    assert not none.play(Sound.MOVE, 80)


def test_play_starts_the_player_with_a_scaled_copy() -> None:
    spawned = Spawned()
    player = SoundPlayer(platform="linux", which=finder("aplay"), spawn=spawned)
    assert player.play(Sound.CAPTURE, 50) and player.play(Sound.CAPTURE, 50)
    first, second = spawned.commands
    assert first == second  # the scaled file is made once and reused
    assert first[:2] == ["/usr/bin/aplay", "-q"]
    path = Path(first[-1])
    assert path.name == "capture-50.wav" and path.read_bytes() == scaled_wav(
        read_asset("sounds", "capture.wav"), 50
    )
    assert not player.play(Sound.MOVE, 0)  # muted: nothing is started
    assert len(spawned.commands) == 2
    player.close()
    assert not path.exists()


def test_a_failing_player_never_raises() -> None:
    def broken(args: Sequence[str]) -> object:
        raise OSError("player vanished")

    player = SoundPlayer(platform="linux", which=finder("paplay"), spawn=broken)
    assert player.play(Sound.MOVE, 70) is False
    player.close()
