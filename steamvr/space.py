"""The music, put into the world: what's sung comes from in front of you, and
the rest is all round, to both sides, behind and over you. Turn your head and
it all stays where it is.

Numbers in, numbers out: no sound server, no threads (stage.py has those).
A block of stereo goes in with where everything is right now, and a block for
two ears comes out.

* ``Split``: a song is two channels. What's the same in both was mixed to the
  middle, what's only in one to a side, and what's in both but has nothing to
  do with each other is room. And what starts at once over a whole stretch of
  the spectrum is a hit, what goes on at one pitch isn't. That's told apart for
  each bit of the spectrum, 190 times a second. Out of the middle only what
  could be sung stays in front. All else goes to eight places round you, each
  with its own stretches of the spectrum, so one drum or guitar comes from more
  than one of them and two of them never give the same. It all adds up to the
  song again: nothing is made up and nothing lost, so where it guesses wrong
  you hear something a little off its place and no more.

  In the first version the whole middle was one spot. For a song in mono that's
  everything there is, and over 20 songs more than half of what you heard came
  from there ("majority of the sound seems to come from one area", 2026-12-07).
  Now it's under a third. What was the voice and what wasn't in those songs was
  worked out with demucs: ~/.cache/tide-space/lab.py and new.py.
* ``Ears``: how a sound from some direction arrives at two ears, as measured
  on a dummy head (mit's kemar, see the readme). What's the same for every
  direction is taken out: that's colour, and music has its own.
* ``Room``: what the place answers with, made up from how long it rings and
  how soon, not recorded.

Deep bass has no direction. It goes past all of that, and stays as it was.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np

RATE = 48000
BLOCK = 512                      # 10.7 ms: how often it looks where your head is
HOP, WIN = 256, 1024             # of the split. four looks at each moment, on top of each other
FFT = WIN                        # of the ears' filters: they're put on while it's split anyway
ROUND = ("near", "beside", "behind", "above")
PARTS = ("voice", *(f"{w} left" for w in ROUND), *(f"{w} right" for w in ROUND))
DEEP_HZ = (95.0, 160.0)          # below the first of these nothing is placed, above the second all of it is
MIDDLE_S = 5e-4                  # sound from straight ahead takes this long through the filter
C64 = np.complex64
F32 = np.float32


def ease(a, b, x):
    t = np.clip((x - a) / (b - a), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def shortest(db: np.ndarray, taps: int = 256) -> np.ndarray:
    """the filter with these levels that's over the soonest, as a spectrum
    for FFT. ``db``: (..., FFT / 2 + 1)."""
    n = 4096
    f, g = np.linspace(0, 1, db.shape[-1]), np.linspace(0, 1, n // 2 + 1)
    flat = db.reshape(-1, db.shape[-1])
    log = np.stack([np.interp(g, f, row) for row in flat]) * (math.log(10) / 20.0)
    cep = np.fft.irfft(log, n)
    cep[:, 1:n // 2] *= 2.0
    cep[:, n // 2 + 1:] = 0.0
    h = np.fft.irfft(np.exp(np.fft.rfft(cep, n)), n)[:, :taps]
    h[:, taps * 3 // 4:] *= np.cos(np.linspace(0, math.pi / 2, taps - taps * 3 // 4)) ** 2
    return np.fft.rfft(h, FFT).astype(C64).reshape(*db.shape[:-1], -1)


def soft(x: np.ndarray, top: float = 0.82) -> np.ndarray:
    """songs go right up to the edge, and their parts don't peak together any
    more. over ``top`` it bends instead of breaking."""
    a = np.abs(x)
    if float(a.max()) <= top:
        return x
    return np.where(a <= top, x, np.sign(x) * (top + (1 - top) * np.tanh((a - top) / (1 - top))))


class Ears:
    COLOUR = 0.8                 # how much of an ear's own shape there is. all of it sounds like somebody else's

    def __init__(self, path: Path | None = None) -> None:
        z = np.load(path or Path(__file__).resolve().parent / "sound" / "ears.npz")
        self.f = np.fft.rfftfreq(FFT, 1 / RATE)
        db = z["db"].astype(float) / 4.0
        db = np.stack([[np.interp(self.f, z["at"], row) for row in ring] for ring in db])
        # the dips a pinna makes are deep and narrow, and everybody's are elsewhere
        db = np.where(db < 0, -14.0 * (1.0 - np.exp(db / 14.0)), db) * self.COLOUR
        # and all in all they swallow some of the treble, and from behind the part that's nearest to you
        db = db + 2.2 * ease(4500, 8500, self.f) + 1.7 * np.exp(-np.square(np.log2(np.maximum(self.f, 20.0) / 3700.0) / 0.65))
        # (a delay that isn't whole samples rings if it goes all the way up)
        self.h = shortest(db) * (1.0 - ease(19000, 23500, self.f)).astype(F32)     # the right ear: (heights, round, bins)
        self.late = z["late_us"].astype(float) * 1e-6     # how much later the right one hears it
        self.low, self.step = float(z["el"][0]), float(z["el"][1] - z["el"][0])
        self.w = (-2j * np.pi * self.f).astype(C64)
        self.ahead = np.exp(self.w * F32(MIDDLE_S))       # sound from straight ahead

    def _at(self, az: np.ndarray, el: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """the right ear's filters, and how much later than the left one it
        hears it: between the four nearest that were measured."""
        n, m = self.late.shape
        y = np.clip((el - self.low) / self.step, 0.0, n - 1.001)
        x = (az / 360.0 * m) % m
        i, j = y.astype(int), x.astype(int) % m
        fy, fx = y - i, x - np.floor(x)
        w = np.stack([(1 - fy) * (1 - fx), (1 - fy) * fx, fy * (1 - fx), fy * fx], axis=1)
        i, j = np.stack([i, i, i + 1, i + 1], axis=1), np.stack([j, j + 1, j, j + 1], axis=1) % m
        return np.matmul(w[:, None].astype(F32), self.h[i, j].view(F32))[:, 0].view(C64), (w * self.late[i, j]).sum(1)

    def filters(self, ways) -> np.ndarray:
        """both ears' filters, (n, 2, bins), for things that way, (n, 3): x to
        your right, y up, z ahead."""
        x, y, z = np.asarray(ways, float).T
        az, el = np.degrees(np.arctan2(x, z)), np.degrees(np.arctan2(y, np.hypot(x, z)))
        right, late = self._at(az, el)
        left, _ = self._at(-az, el)
        turn = np.exp(self.w * (late / 2).astype(F32)[:, None])
        return np.stack([left * turn.conj(), right * turn], axis=1) * self.ahead


def stretches(order: tuple, shift: float, n: int, wide: float = 0.10) -> np.ndarray:
    """who has which third of an octave, (n, bins). at each frequency they add
    up to one."""
    f = np.log2(np.maximum(np.fft.rfftfreq(WIN, 1 / RATE), 20.0))
    ends = np.log2(130.0 * shift) + np.arange(1, 22) / 3.0
    up = np.stack([np.ones(len(f)), *(ease(e - wide, e + wide, f) for e in ends), np.zeros(len(f))])
    out = np.zeros((n, len(f)), F32)
    for i, band in enumerate(up[:-1] - up[1:]):
        out[order[i % len(order)]] += band
    return out


class Split:
    """(2, HOP) of a song in, the spectra of its parts (9, bins) and of its
    deep bass (2, bins) out, for the WIN samples that end there."""

    LATE = WIN - HOP
    MOST = 0.26                  # how much of what you hear the voice's place may have, before others take some of it
    # who takes which thirds of octaves. in ROUND's order, the right ones after
    # the left for what was in the middle
    SIDES = (((0, 1, 0, 2, 0, 1, 3, 0, 2, 1), 1.00), ((1, 0, 2, 0, 1, 0, 2, 3, 0, 1), 1.12))
    SIDES_HIT = (((2, 1, 0, 3, 1, 2, 0, 3), 1.06), ((1, 2, 3, 0, 2, 1, 3, 0), 1.19))
    AIR = (((2, 3, 1, 2, 3), 0.95), ((3, 2, 1, 3, 2), 1.08))
    MIDDLE = ((1, 6, 0, 5, 2, 4, 1, 7, 0, 5, 3, 4, 6, 0, 5, 3, 7), 1.03)
    MIDDLE_HIT = ((5, 2, 4, 1, 6, 0, 5, 2, 7, 1, 3, 4, 7, 3, 5, 2, 7, 3, 4, 7, 3, 0), 0.97)      # (cymbals: mostly above)
    # which thirds of octaves the voice keeps the longest
    KEEPS = (.3, .2, .6, .35, .8, .45, .95, .55, 1., .4, .9, .25, .7, .5, .3, .2, .1, .05, 0., 0., 0., 0.)

    def __init__(self) -> None:
        self.win = np.hanning(WIN + 1)[:WIN].astype(F32)
        self.past = np.zeros((2, WIN), F32)
        f = np.fft.rfftfreq(WIN, 1 / RATE)
        self.high = ease(*DEEP_HZ, f).astype(F32)
        self.ll = self.rr = np.full(len(f), 1e-9, F32)
        self.lr = np.zeros(len(f), C64)
        self.keep, self.keep_long, self.keep_hit, self.keep_sum = (
            F32(math.exp(-HOP / RATE / s)) for s in (0.045, 0.12, 0.012, 0.6))
        # for each side: what's on it, the same for hits, what's air there, and
        # its share of the middle, and of the hits in it. (2, 4 places, 5, bins)
        mid, mid_hit = (stretches(*m, 8).reshape(2, 4, -1) for m in (self.MIDDLE, self.MIDDLE_HIT))
        self.who = np.stack([np.stack([stretches(*self.SIDES[i], 4), stretches(*self.SIDES_HIT[i], 4),
                                       stretches(*self.AIR[i], 4), mid[i], mid_hit[i]], axis=1) for i in (0, 1)])
        self.sung = (ease(150, 300, f) * (1 - 0.75 * ease(4500, 10000, f))).astype(F32)
        self.keeps = sum(k * stretches((1,) * i + (0,) + (1,) * 21, 1.0, 2, 0.08)[0] for i, k in enumerate(self.KEEPS)).astype(F32)
        # how much the ear makes of each frequency (the a curve)
        g = np.square(f + 1e-6)
        self.ear = np.square(1.26 * 12194.0 ** 2 * g * g / ((g + 20.6 ** 2) * (g + 12194.0 ** 2)
                             * np.sqrt((g + 107.7 ** 2) * (g + 737.9 ** 2)))).astype(F32)
        self.lately = np.full(len(f), -6.0, F32)
        self.hit = np.zeros(len(f), F32)
        self.gate, self.over, self.sums = F32(1.0), -0.2, (1e-9, 1e-9)

    @staticmethod
    def _blur(x: np.ndarray) -> np.ndarray:
        y = x.copy()
        y[1:-1] = 0.25 * x[:-2] + 0.5 * x[1:-1] + 0.25 * x[2:]
        return y

    @staticmethod
    def _round(x: np.ndarray, n: int = 7) -> np.ndarray:
        """the mean of each and its n neighbours up and down."""
        c = np.cumsum(np.pad(x, (n + 1, n), mode="edge"), dtype=np.float64)
        return ((c[2 * n + 1:] - c[:-2 * n - 1]) / (2 * n + 1)).astype(F32)

    def look(self, a: np.ndarray, b: np.ndarray) -> tuple:
        """what's what, for each bit of the spectrum, 0 to 1: in the middle,
        air, a hit, sung."""
        k = self.keep
        pa, pb = a.real ** 2 + a.imag ** 2 + F32(1e-9), b.real ** 2 + b.imag ** 2 + F32(1e-9)
        self.ll = k * self.ll + (1 - k) * pa
        self.rr = k * self.rr + (1 - k) * pb
        self.lr = k * self.lr + (1 - k) * (a * b.conj())
        ll, rr, lr = self._blur(self.ll), self._blur(self.rr), self._blur(self.lr)
        # the same in both, and as loud in both: the middle
        mid = ease(0.35, 0.90, np.maximum(lr.real, 0.0) / (0.5 * (ll + rr)))
        # nothing to do with each other: the room
        # (with one of them all but silent that says nothing: then it's on a side)
        mean = np.sqrt(ll * rr)
        tied, even = np.abs(lr) / mean, 2.0 * mean / (ll + rr)
        air = 0.92 * ease(0.15, 0.85, 1.0 - tied) * ease(0.20, 0.70, even)
        # louder than it was lately, and so is everything next to it: a hit.
        # louder than what's next to it, and has been: a note
        now = 0.5 * np.log(pa + pb)
        self.lately = self.keep_long * self.lately + (1 - self.keep_long) * now
        hit = self._blur(1.0 / (1.0 + np.exp(np.clip(2.0 * (self.lately - self._round(now)), -30.0, 30.0))))
        self.hit = hit + (self.hit - hit) * self.keep_hit
        sung = self.sung * self.gate * (1.0 - ease(0.40, 0.85, self.hit))
        # in some songs everything is in the middle and goes on. then the voice's
        # place gives stretches of the spectrum away until it isn't too much
        v = a + b
        mine = float(np.dot(np.square(mid * sung) * self.ear, v.real ** 2 + v.imag ** 2)) * 0.5
        q = self.keep_sum
        self.sums = (q * self.sums[0] + (1 - q) * mine, q * self.sums[1] + (1 - q) * float(np.dot(self.ear, pa + pb)))
        self.over = min(1.1, max(-0.2, self.over + 0.006 * (min(2.0, self.sums[0] / max(self.sums[1], 1e-12) / self.MOST) - 1.0)))
        self.gate = ease(self.over - 0.15, self.over + 0.15, self.keeps).astype(F32)
        return mid.astype(F32), air.astype(F32), self.hit, sung.astype(F32)

    def put(self, a: np.ndarray, b: np.ndarray, what: tuple) -> np.ndarray:
        """two spectra to nine, by what ``look`` found."""
        mid, air, hit, sung = what
        a, b = a * self.high, b * self.high
        v = F32(0.5) * (a + b) * mid
        voice = v * sung
        rest = v - voice
        rest_hit = rest * hit
        out = np.empty((9, len(a)), C64)
        out[0] = voice
        for i, x in enumerate((a - v, b - v)):
            far = x * air
            x = x - far
            x_hit = x * hit
            out[1 + 4 * i:5 + 4 * i] = np.einsum("pkf,kf->pf", self.who[i], np.stack(
                [x - x_hit, x_hit, far, rest - rest_hit, rest_hit]))
        return out

    def hop(self, new: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        self.past = np.concatenate([self.past[:, HOP:], new], axis=1)
        ab = np.fft.rfft(self.past * self.win, axis=1).astype(C64)
        return self.put(*ab, self.look(*ab)), ab * (1 - self.high)


class Join:
    """spectra to sound again: (n, bins) in, (n, HOP) out, LATE later."""

    def __init__(self, n: int) -> None:
        self.win = (np.hanning(WIN + 1)[:WIN] / 1.5).astype(F32)       # (four of them, squared, on top of each other)
        self.sum = np.zeros((n, WIN), F32)

    def hop(self, x: np.ndarray) -> np.ndarray:
        self.sum = np.concatenate([self.sum[:, HOP:], np.zeros((len(self.sum), HOP), F32)], axis=1)
        self.sum += np.fft.irfft(x, WIN, axis=1).astype(F32) * self.win
        return self.sum[:, :HOP].copy()


@dataclass(frozen=True)
class Echo:
    """how a place answers."""

    level: float = 0.0           # next to the music itself
    low_s: float = 2.0           # how long it rings: deep, in the middle, high
    mid_s: float = 1.5
    high_s: float = 0.6
    after_ms: float = 12.0       # it starts this long after the music
    grow_ms: float = 4.0         # and takes this long to be all there
    taps: tuple = ()             # single answers: (ms, how loud, from the left 0 to the right 1, how dull in hz)
    bright: float = 0.0          # db an octave, up or down from 1 khz
    seed: int = 5


def answer(e: Echo) -> np.ndarray:
    """what a click in there sounds like: (from left / right, to left / right
    ear, samples), as loud in all as the click, when ``level`` is 1."""
    n = int(RATE * min(2.9, 0.85 * max(e.low_s, e.mid_s) + e.after_ms / 1000))
    t = np.arange(n) / RATE
    f = np.fft.rfftfreq(n, 1 / RATE)
    rng = np.random.default_rng(e.seed)
    edges = (0, 180, 450, 1100, 2700, 6500, 24000)
    rings = np.interp(np.arange(6), (0, 2.2, 5), (e.low_s, e.mid_s, e.high_s))
    out = np.zeros((2, 2, n))
    for s in (0, 1):
        both, own = (rng.standard_normal((k, n)) for k in (1, 2))
        both, own = np.fft.rfft(both), np.fft.rfft(own)
        # deep down the two ears hear the same of a room, higher up each its own
        tie = np.sinc(2 * f * 0.19 / 343.0) ** 2
        ears = both * np.sqrt(tie) + own * np.sqrt(1 - tie)
        for k in range(6):
            lo, hi = edges[k], edges[k + 1]
            band = ease(math.log2(max(lo, 20) * 0.84), math.log2(max(lo, 20) * 1.19), np.log2(np.maximum(f, 1.0))) if lo else 1.0
            band = band * (1 - ease(math.log2(hi * 0.84), math.log2(hi * 1.19), np.log2(np.maximum(f, 1.0)))) if hi < 24000 else band
            tilt = 10 ** (e.bright * np.log2(math.sqrt(max(lo, 60) * hi) / 1000.0) / 20)
            out[s] += np.fft.irfft(ears * band, n) * np.exp(-6.908 * t / rings[k]) * tilt
    late = e.after_ms / 1000
    out *= np.where(t < late, 0.0, 1.0 - np.exp(-(t - late) * 1000 / max(e.grow_ms, 0.1)))
    out /= np.sqrt((out ** 2).sum(axis=(1, 2)).mean() / 2)
    out *= 1.0 if not e.taps else 0.75
    for ms, loud, side, hz in e.taps:
        i = int(ms * RATE / 1000)
        w = np.exp(-np.arange(400) / RATE * hz * 2 * math.pi)
        w /= np.sqrt((w ** 2).sum())
        for s in (0, 1):
            # what was on the left comes back more from the left
            near = 0.65 + 0.35 * (1 if (side < 0.5) == (s == 0) else -0.5)
            for ear, g in ((0, math.cos(side * math.pi / 2)), (1, math.sin(side * math.pi / 2))):
                j = i + (0 if g > 0.7 else int(0.0004 * RATE))
                out[s, ear, j:j + len(w)] += loud * near * g * w[: max(0, n - j)]
    return out.astype(F32) * e.level


class Room:
    """a long filter, in pieces. The first 85 ms of it block by block. The rest
    in pieces of four blocks, and what those four come to isn't needed until
    the next four are through, so a quarter of it is worked out each block:
    the same little work every time."""

    BIG = 4

    def __init__(self, e: Echo) -> None:
        self.e = e
        h = answer(e) if e.level > 0 else np.zeros((2, 2, 1), F32)
        self.big = BLOCK * self.BIG
        head = 2 * self.big                      # the rest is always at least this far off
        self.near = self._cut(h[..., :head], BLOCK)
        self.far = self._cut(h[..., head:], self.big) if h.shape[-1] > head else None
        self.clear()

    def clear(self) -> None:
        """nobody has made a sound in here."""
        self.x = np.zeros((2, 2 * BLOCK), F32)
        self.near_x = np.zeros((len(self.near), BLOCK + 1, 2), C64)
        self.gather = np.zeros((2, 2 * self.big), F32)
        self.ready = np.zeros((2, self.big), F32)
        self.sum = np.zeros((2, self.big + 1), C64)
        if self.far is not None:
            self.far_x = np.zeros((len(self.far), self.big + 1, 2), C64)
        self.n = self.i = self.j = 0

    @staticmethod
    def _cut(h: np.ndarray, size: int) -> np.ndarray:
        """(pieces, to, bins, from)"""
        k = max(1, math.ceil(h.shape[-1] / size))
        h = np.concatenate([h, np.zeros((2, 2, k * size - h.shape[-1]), F32)], axis=-1)
        return np.fft.rfft(h.reshape(2, 2, k, size), 2 * size).astype(C64).transpose(2, 1, 3, 0).copy()

    @staticmethod
    def _add(to: np.ndarray, x: np.ndarray, h: np.ndarray, now: int, some: range) -> None:
        for p in some:
            q = x[(now - p) % len(x)]
            for ear in (0, 1):
                a = h[p, ear]
                to[ear] += a[:, 0] * q[:, 0] + a[:, 1] * q[:, 1]

    def block(self, x: np.ndarray) -> np.ndarray:
        if self.e.level <= 0:
            return np.zeros((2, BLOCK), F32)
        self.x = np.concatenate([self.x[:, BLOCK:], x], axis=1)
        self.i = (self.i + 1) % len(self.near)
        self.near_x[self.i] = np.fft.rfft(self.x, axis=1).T
        out = np.zeros((2, BLOCK + 1), C64)
        self._add(out, self.near_x, self.near, self.i, range(len(self.near)))
        y = np.fft.irfft(out, 2 * BLOCK, axis=1)[:, BLOCK:].astype(F32)
        if self.far is not None:
            at, big, k = self.n * BLOCK, self.big, len(self.far)
            y += self.ready[:, at:at + BLOCK]
            self.gather[:, big + at:big + at + BLOCK] = x
            # a quarter of what the last four come to
            self._add(self.sum, self.far_x, self.far, self.j, range(k * self.n // self.BIG, k * (self.n + 1) // self.BIG))
            self.n += 1
            if self.n == self.BIG:
                self.n = 0
                self.ready = np.fft.irfft(self.sum, 2 * big, axis=1)[:, big:].astype(F32)
                self.sum[:] = 0
                self.j = (self.j + 1) % k
                self.far_x[self.j] = np.fft.rfft(self.gather, axis=1).T
                self.gather[:, :big] = self.gather[:, big:]
        return y


@dataclass
class Now:
    """where everything is this block. ways: to each of PARTS, as you face,
    x right, y up, z ahead."""

    ways: np.ndarray
    gains: np.ndarray
    wet: float = 1.0             # how much of the room
    on: float = 1.0              # 0: the song as it was, 1: in the world


class Space:
    LATE = Split.LATE + int(MIDDLE_S * RATE)

    def __init__(self, ears: Ears | None = None) -> None:
        self.ears = ears or Ears()
        self.split, self.join = Split(), Join(4)
        self.room = Room(Echo())
        self.was: np.ndarray | None = None
        self.on = self.wet = 0.0
        self.plain = np.zeros((2, self.LATE + BLOCK), F32)
        self.up = np.linspace(0, 1, BLOCK + 1, dtype=F32)[1:]
        self.settle = 1.5                        # another place: for this long, find out quickly how loud it is
        self.even = [1.0, 1e-6, 1e-6]            # what makes it as loud as it was, and both of them lately

    def block(self, x: np.ndarray, now: Now) -> np.ndarray:
        """``x``: (2, BLOCK). the same back, LATE samples later."""
        self.plain = np.concatenate([self.plain[:, BLOCK:], x], axis=1)
        h = self.ears.filters(now.ways) * now.gains.astype(F32)[:, None, None]       # (9, 2, bins)
        was, self.was = h if self.was is None else self.was, h
        done = []
        for i, f in enumerate(((was + h) * F32(0.5), h)):
            parts, deep = self.split.hop(x[:, i * HOP:(i + 1) * HOP])
            # the room hears all of it, what's in front from both sides
            v = F32(0.7) * parts[0]
            done.append(self.join.hop(np.concatenate([np.einsum("pf,pef->ef", parts, f) + deep * self.ears.ahead,
                                                      [v + parts[1:5].sum(0), v + parts[5:].sum(0)]])))
        done = np.concatenate(done, axis=1)
        wet = self.wet + (now.wet - self.wet) * self.up
        self.wet = now.wet
        out = done[:2] + self.room.block(done[2:] * wet)
        out = self._as_loud(out)
        on = self.on + (now.on - self.on) * self.up
        self.on = now.on
        mix = self.plain[:, :BLOCK] * np.cos(on * math.pi / 2) ** 2 + out * np.sin(on * math.pi / 2) ** 2
        return soft(mix).astype(F32) if now.on > 0.0 or self.on > 0.0 else mix.astype(F32)

    @staticmethod
    def _heard(x: np.ndarray) -> float:
        """ears hardly count the bass, and it comes out as it went in."""
        return float(np.square(x[:, 1:] - 0.93 * x[:, :-1]).mean())

    def _as_loud(self, out: np.ndarray) -> np.ndarray:
        """how loud the parts come out together is up to the song. it's
        turned, slowly, until that's what it was."""
        was, a, b = self.even
        k = BLOCK / RATE / (0.22 if self.settle > 0 else 2.5)
        self.settle -= BLOCK / RATE
        a += (self._heard(self.plain[:, :BLOCK]) - a) * k
        b += (self._heard(out) - b) * k
        to = min(1.6, max(0.6, math.sqrt((a + 1e-9) / (b + 1e-9))))
        now = was + (to - was) * k
        self.even = [now, a, b]
        return out * F32(now)
