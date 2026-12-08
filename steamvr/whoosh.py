"""What going under sounds like: the wave itself, made as you pull it.

It isn't a recording. The synth is told where the wave is and how fast it
moves, and makes the next few milliseconds from that, so a slow pull swells,
a yank whooshes, and holding it half way hums. Two things in it:

* air. Noise in six bands, loud when the wave is fast. It opens up a little
  as it passes over your head, and is dark behind you and once you're under.
* harmonics of one very low note, climbing as the wave comes over: the ones
  that sound are the ones near where it is.

It ends when the wave does. The first one was higher, and closed with a
thump and a chord left ringing; the user wanted neither (2026-12-06).

Everything only ever moves through a ramp, so there's nothing to click.

It's played by pw-cat, a child fed through a pipe. Qt's own sound output
has taken whole programs down on some pipewire setups (tide's ui_sounds.py
has the story). It says it's tide, so muffle.py leaves it alone. Without
pw-cat there's no sound and nothing else changes.
"""
from __future__ import annotations

import logging
import math
import shutil
import subprocess
import sys
import threading

import numpy as np

log = logging.getLogger("tide.plugin.steamvr")

RATE = 48000
BLOCK = 256                      # 5 ms
LEVELS = {"off": 0.0, "soft": 0.24, "full": 0.52}      # full: at its peak, as loud as the music

BANDS_HZ = (75.0, 150.0, 300.0, 600.0, 1200.0, 2400.0)
LOOP_S = 5.3
ROOT_HZ = 41.2                   # a very low e
PARTIALS = 12
AIR, TONE = 1.9, 0.15
TAIL_S = 3.0                     # this long after the last of it, the player goes


def curve(points, x: float) -> float:
    xs, ys = zip(*points)
    return float(np.interp(x, xs, ys))


# where the bright part of the air is, by how far the wave has come (log2 hz)
BRIGHT = ((0.0, 6.6), (0.25, 7.8), (0.5, 9.6), (0.68, 9.3), (0.88, 7.8), (1.0, 6.8))


def noises(seed: int = 7) -> np.ndarray:
    """six bands of noise that loop without a seam, left and right apart:
    (bands, 2, samples), each as loud as the next."""
    n = int(RATE * LOOP_S)
    f = np.fft.rfftfreq(n, 1 / RATE)
    f[0] = 1.0
    rng = np.random.default_rng(seed)
    out = np.empty((len(BANDS_HZ), 2, n), dtype=np.float32)
    for b, hz in enumerate(BANDS_HZ):
        shape = np.exp(-((np.log2(f / hz) / 0.62) ** 2))
        for side in (0, 1):
            x = np.fft.irfft(shape * np.exp(2j * np.pi * rng.random(len(f))), n)
            out[b, side] = x / np.sqrt(np.mean(x * x))
    return out


class Synth:
    def __init__(self) -> None:
        self.noise = noises()
        self.at = 0                                      # how far into the loops
        self.air = np.zeros(len(BANDS_HZ))
        self.tone = np.zeros(PARTIALS)
        self.level = 0.0
        self.n = np.arange(1, PARTIALS + 1)
        rng = np.random.default_rng(3)
        self.phase = rng.random((2, PARTIALS)) * 2 * np.pi
        # each ear's a hair off the other's, so it's round you and not in the middle
        self.off = 1.0 + np.array([[-1.0], [1.0]]) * (0.0011 + 0.0009 * rng.random(PARTIALS))
        self.sway = rng.random(PARTIALS) * 2 * np.pi
        self.t = 0.0

    @property
    def quiet(self) -> bool:
        return float(self.air.max()) < 3e-4 and float(self.tone.max()) < 3e-4

    def block(self, n: int, x: float, v: float, held: bool, level: float) -> np.ndarray:
        """the next ``n`` samples, (n, 2). ``x``: how far over you the wave
        is, ``v``: how much of the way it goes in a second."""
        dt = n / RATE
        x = max(0.0, min(1.0, x))
        self.t += dt
        moving = abs(v)
        fast = 1.0 - math.exp(-((moving / 0.40) ** 1.2))
        open_ = min(1.0, x / 0.04) * min(1.0, max(0.0, (1.0 - x) / 0.015))      # no wave, no sound of one
        # the air
        c = curve(BRIGHT, x) + 0.3 * fast
        focus = np.exp(-(((np.log2(BANDS_HZ) - c) / 1.15) ** 2))
        tilt = np.array([0.85, 1.0, 1.0, 0.85, 0.56, 0.30])
        want = AIR * 0.17 * focus * tilt * fast * max(open_, 0.25 if moving > 0.02 else 0.0)
        air = self._toward(self.air, want, dt, 0.030, 0.18)
        # the harmonics
        here = 1.5 + 6.5 * x ** 1.15
        near = np.exp(-(((self.n - here) / 1.9) ** 2)) + 0.30 * np.exp(-(((self.n - here / 2) / 1.2) ** 2))
        hum = open_ * (0.95 * fast + (0.30 if held else 0.0))
        sway = 1.0 + 0.22 * np.sin(self.t * (0.9 + 0.23 * self.n) + self.sway)
        tone = self._toward(self.tone, TONE * near / self.n ** 0.35 * hum * sway, dt, 0.045, 0.14)
        # ramps from what each was to what it is
        r = (np.arange(1, n + 1) / n).astype(np.float32)
        k = np.arange(self.at, self.at + n) % self.noise.shape[2]
        gains = (self.air[:, None] + (air - self.air)[:, None] * r).astype(np.float32)
        out = np.einsum("bn,bsn->sn", gains, self.noise[:, :, k]).astype(np.float64)
        self.at = int((self.at + n) % self.noise.shape[2])
        self.air = air
        step = 2 * np.pi * ROOT_HZ * self.n * self.off / RATE               # (2, partials)
        ang = self.phase[..., None] + step[..., None] * np.arange(1, n + 1)
        out += np.einsum("pn,spn->sn", self.tone[:, None] + (tone - self.tone)[:, None] * r, np.sin(ang))
        self.phase = ang[..., -1] % (2 * np.pi)
        self.tone = tone
        out *= self.level + (level - self.level) * r
        self.level = level
        return np.tanh(out * 1.15).T.astype(np.float32) / 1.15

    @staticmethod
    def _toward(a: np.ndarray, b: np.ndarray, dt: float, up: float, down: float) -> np.ndarray:
        k = np.where(b > a, 1.0 - math.exp(-dt / up), 1.0 - math.exp(-dt / down))
        return a + (b - a) * k


def loudness(percent: float) -> float:
    """with tide's volume, the way mpv turns it (a cube), but never so far
    down that it's gone."""
    return max(0.10, min(1.0, float(percent) / 100.0) ** 3)


class Whoosh:
    """the synth and its player, while there's anything to hear."""

    def __init__(self, level: str = "full") -> None:
        self.level = level
        self.volume = 100.0                              # tide's
        self.extra: tuple = ()                           # for a test: more for pw-cat
        self._now = (0.0, 0.0, False)
        self._thread: threading.Thread | None = None
        self._over = threading.Event()
        self._synth: Synth | None = None

    @staticmethod
    def available() -> bool:
        return sys.platform.startswith("linux") and shutil.which("pw-cat") is not None

    def warm(self) -> None:
        """the noise takes a moment to make. not while you pull."""
        if self._synth is None and LEVELS.get(self.level) and self.available():
            self._synth = Synth()

    def set(self, x: float, v: float, held: bool) -> None:
        """every tick, from the vr thread. it only leaves word."""
        self._now = (float(x), float(v), bool(held))
        if self._thread is not None and not self._thread.is_alive():
            self._thread = None
        if self._thread is None and 0.0 < LEVELS.get(self.level, 0.0) and (held or abs(v) > 0.02) and self.available():
            self._over.clear()
            self._thread = threading.Thread(target=self._play, name="tide-vr-whoosh", daemon=True)
            self._thread.start()

    def close(self) -> None:
        self._over.set()
        t = self._thread
        if t is not None:
            t.join(1.0)
        self._thread = None

    def _play(self) -> None:
        child = None
        try:
            self.warm()
            s = self._synth
            child = subprocess.Popen(
                ["pw-cat", "--playback", "--raw", "--rate", str(RATE), "--channels", "2", "--format", "f32",
                 "--latency", "512", "--media-role", "Game", "--properties",
                 '{ application.name = "tide" node.name = "tide-whoosh" media.name = "going under" }',
                 *self.extra, "-"], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                import fcntl
                fcntl.fcntl(child.stdin.fileno(), fcntl.F_SETPIPE_SZ, 4096)    # 10 ms, not 170
            except (ImportError, AttributeError, OSError):
                pass
            silent = 0.0
            while not self._over.is_set() and silent < TAIL_S:
                x, v, held = self._now
                a = s.block(BLOCK, x, v, held, LEVELS.get(self.level, 0.0) * loudness(self.volume))
                child.stdin.write(a.tobytes())            # waits until there's room: this is the clock
                child.stdin.flush()
                silent = 0.0 if held or abs(v) > 0.02 or not s.quiet else silent + BLOCK / RATE
        except (OSError, ValueError) as exc:
            log.warning("no sound for going under: %s", exc)
        finally:
            if child is not None:
                try:
                    child.stdin.close()
                    child.wait(1.0)
                except (OSError, subprocess.TimeoutExpired):
                    child.kill()
                    child.wait()
