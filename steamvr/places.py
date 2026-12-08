"""The places you can go under to. Each is a shader (worlds/<key>.glsl) and
the pictures it's made from."""
from __future__ import annotations

import math

from dataclasses import replace

import numpy as np

from .place import DRIFT, GL_RGBA8, Place, Slab
from .space import Echo
from .under import curve


class North(Place):
    """a frozen lake, mountains, and an aurora that is the music.

    The aurora is drawn a slice a frame, over the whole sky. Three skies take
    turns: two are on show, fading from one to the next, while the third is
    drawn, so a finished one never pops in. They hold no colours and no beat.
    """

    key, label = "north", "north"
    runs = (11.0, 2.6, 57.0)
    # the music is in the aurora, from over your head down to the mountains
    # all the way round, and sways with it. open air, and now and
    # then a bit of it comes back from the mountains
    echo = Echo(level=0.09, low_s=1.5, mid_s=1.1, high_s=0.4, after_ms=85, grow_ms=40, bright=-1.5,
                taps=((365, 0.55, 0.15, 900), (590, 0.42, 0.9, 700), (935, 0.28, 0.4, 480)))
    sides = ((0.0, 17.0), (-68.0, 8.0), (-112.0, 20.0), (-156.0, 10.0), (-100.0, 62.0),
             (68.0, 8.0), (112.0, 20.0), (156.0, 10.0), (100.0, 62.0))
    front = 2.3
    LAND_PX = (8192, 512)
    ICE_PX = 2048
    ICE_M = {"ice": 32.0, "feet": 7.0}
    SKY_PX = 1280
    SLICES = 16                # drawn frames one new sky takes
    KEEP = 0.80                # how much of the last sky stays in the next
    # the sky is drawn over itself a few times first, so it starts out as fine as it stays
    bakes = ("land", "ice", "feet") + ("sky",) * 8

    def __init__(self, ctx) -> None:
        super().__init__(ctx)
        self.slice = 0
        self.skies = ["sky0", "sky1", "sky2"]    # showing from, showing to, being drawn
        self.seed = 0.0
        self.sky_t = 0.0

    def bake(self, what, t: float) -> None:
        if what == "land":
            self.picture("land", "north_land", *self.LAND_PX, GL_RGBA8, repeat="s")
        elif what in self.ICE_M:
            self.picture(what, "north_ice", self.ICE_PX, self.ICE_PX, reads={"noise": "noise"},
                         SPAN=self.ICE_M[what])
        else:
            first = "sky2" not in self.tex
            for s in self.skies if first else ():
                self._target(s, self.SKY_PX, self.SKY_PX, 0x881A, mips=True, repeat="")
            self.seed = (self.seed + 0.618034) % 1.0
            self._sky(t, 0, 1, 0.0 if first else self.KEEP)
            self.skies = [self.skies[1], self.skies[2], self.skies[0]]

    def _sky(self, t: float, part: int, parts: int, keep: float) -> None:
        self.picture(self.skies[2], "north_sky", self.SKY_PX, self.SKY_PX, part=(part, parts),
                     reads={"noise": "noise", "before": self.skies[1]}, keep=keep, T=t, seed=self.seed)

    def step(self, t: float) -> None:
        if self.slice == 0:
            self.seed = (self.seed + 0.618034) % 1.0
            self.sky_t = t
        self._sky(self.sky_t, self.slice, self.SLICES, self.KEEP)
        self.slice += 1
        if self.slice == self.SLICES:
            # what was faded in is faded from, the new one is faded to
            self.slice = 0
            self.skies = [self.skies[1], self.skies[2], self.skies[0]]
        self._done()

    def shows(self) -> dict:
        return {"land": "land", "ice": "ice", "feet": "feet", "sky0": self.skies[0], "sky1": self.skies[1]}

    def tell(self, p, at) -> None:
        p.setUniformValue1f(at("skymix"), self.slice / self.SLICES)

    def swing(self, t: float) -> tuple:
        v, *rest = self.sides
        return v, *((a + 9.0 * math.sin(t * 0.11 + 0.5 * i), up + 7.0 * math.sin(t * 0.083 + 1.9 * i))
                    for i, (a, up) in enumerate(rest))


class Totality(Place):
    """a black, still sea, and the sun just covered. every kick is a ring
    that starts at your feet and rolls to the horizon."""

    key, label = "totality", "totality"
    runs = (8.5, 1.5, 57.0)
    glints = True
    # the voice is the sun's. the rest lies along the horizon, all the way
    # round, and some of it is among the stars. the sea gives it back as a long
    # breath
    echo = Echo(level=0.12, low_s=3.4, mid_s=2.6, high_s=0.6, after_ms=60, grow_ms=160, bright=-2.0)
    sides = ((0.0, 17.5), (-60.0, 4.0), (-106.0, 4.0), (-154.0, 4.0), (-82.0, 54.0),
             (60.0, 4.0), (106.0, 4.0), (154.0, 4.0), (82.0, 54.0))
    t0 = 12.0
    # the moon comes first, then a breath, then the night
    cover = staticmethod(curve(((0.0, 0.0), (0.26, 0.20), (0.38, 0.28), (0.82, 0.63), (1.0, 1.0))))
    dark = 0.66


class Horizon(Place):
    """a glass ledge in front of a black hole. Each kick rolls out through
    the glowing disc, and then across the glass.

    Light goes round it, and following one ray there takes 190 steps. It ends
    up in the same place every time, so that's done once, for every direction
    near the hole: where the ray crosses the disc, the first time and the
    second, how fast the disc comes at you there, and which bit of sky it
    sees in the end (worlds/horizon_lens.frag).
    """

    key, label = "horizon", "event horizon"
    runs = (6.0, 1.0, 7.5)
    # the voice is the hole's. the rest goes round you, once in 80 seconds, as
    # its disc does, and what's above goes the other way
    echo = Echo(level=0.19, low_s=4.0, mid_s=3.4, high_s=0.9, after_ms=45, grow_ms=90, bright=-1.0)
    sides = ((0.0, 13.0), (-60.0, 10.0), (-105.0, 10.0), (-150.0, 10.0), (-80.0, 56.0),
             (60.0, 10.0), (105.0, 10.0), (150.0, 10.0), (80.0, 56.0))
    t0 = 12.0
    cover = staticmethod(curve(((0.0, 0.0), (0.14, 0.13), (0.80, 0.56), (1.0, 1.0))))
    dark = 0.50
    LENS_PX = 2048
    STRIPS = 6
    bakes = tuple((i, s) for i in range(3) for s in range(6))
    uses = {"lens0": "lens0", "lens1": "lens1", "lens2": "lens2"}

    def bake(self, what, t: float) -> None:
        i, strip = what
        self.picture(f"lens{i}", "horizon_lens", self.LENS_PX, self.LENS_PX, part=(strip, self.STRIPS),
                     reads={}, which=i)

    def swing(self, t: float) -> tuple:
        v, *rest = self.sides
        turn = (t - self.t0) * 360.0 / 80.0
        out = [v]
        for i, (a, up) in enumerate(rest):
            a += -0.6 * turn if i % 4 == 3 else turn
            # the disc is tilted, and so is this
            out.append((a, up + (0.0 if i % 4 == 3 else 14.0 * math.sin(math.radians(a)))))
        return tuple(out)


def _hall() -> tuple:
    """concrete's hall: what it's closed by, and what stands in it. The
    pillars are 21 m apart across and 11 along."""
    px, po, q, hz, top, end, low = 10.7, 24.0, 11.0, 1.55, 24.1, 31.45, -0.45
    # (they go into the floor, and it goes on behind them: smaller copies of
    # two edges that only just meet let the game through)
    tall = (0.0, top - low, 0.0)
    out = []

    def add(key, org, u, v, per_m, **kw) -> None:
        wide, high = (math.sqrt(sum(x * x for x in e)) for e in (u, v))
        out.append(Slab(key, org, u, v, (round(wide * per_m), round(high * per_m)), **kw))
    add("left", (-po, low, -end), (0.0, 0.0, 2 * end), tall, 37.5, kind=0, far=True)
    add("right", (po, low, end), (0.0, 0.0, -2 * end), tall, 37.5, kind=0, far=True)
    add("fore", (-po, low, end), (2 * po, 0.0, 0.0), tall, 28.6, kind=1, far=True, reads="fore")
    add("aft", (po, low, -end), (-2 * po, 0.0, 0.0), tall, 28.6, kind=1, far=True, reads="aft")
    add("over", (-po, top, end), (2 * po, 0.0, 0.0), (0.0, 0.0, -2 * end), 22.0, kind=1, far=True, reads="over")
    deep = po - px
    for k in (2, 1):
        z = k * q - hz
        for s, name in ((1.0, "r"), (-1.0, "l")):
            add(f"bay+{k}{name}", (px if s > 0 else -po, low, z), (deep, 0.0, 0.0), tall, (50.0, 33.0)[k - 1],
                kind=2, order=(7, 6)[k - 1])
            add(f"bay-{k}{name}", (po if s > 0 else -px, low, -z), (-deep, 0.0, 0.0), tall, (50.0, 33.0)[k - 1],
                kind=2, order=(7, 6)[k - 1])
    hair = 0.015
    for k in (-2, 2, -1, 1, 0):
        for s, name in ((1.0, "r"), (-1.0, "l")):
            add(f"pillar{k:+d}{name}", (s * px, low, k * q + s * (hz + hair)), (0.0, 0.0, -s * 2 * (hz + hair)), tall,
                (80.0, 58.0, 37.0)[abs(k)], kind=3, order=(8, 8, 7)[abs(k)])
    return tuple(out)


class Concrete(Place):
    """a hall of board-marked concrete. The only light comes through tall
    slots in its walls, and the beat runs down the hall through them.

    Its pillars and its walls are slabs where they really are, so you can
    lean past one. The light on them is worked out from the slots, spot by
    spot. Only what's beyond the far ends and above the beams is traced, once,
    for where things are there.
    """

    key, label = "concrete", "concrete"
    runs = (14.0, 2.0, 40.0)
    # the voice is at the end of the hall, the rest is in the bays, at the
    # other end and under the ceiling. the walls are 21 m apart, the ceiling is
    # 24 up, the ends are 31 off
    echo = Echo(level=0.30, low_s=3.6, mid_s=3.0, high_s=1.0, after_ms=26, grow_ms=18,
                taps=((31, 0.50, 0.08, 4500), (33, 0.50, 0.92, 4500), (64, 0.30, 0.2, 3200), (66, 0.30, 0.8, 3200),
                      (131, 0.34, 0.5, 2400), (176, 0.36, 0.5, 2000)))
    sides = ((0.0, 4.0), (-58.0, 8.0), (-100.0, 8.0), (-152.0, 6.0), (-64.0, 62.0),
             (58.0, 8.0), (100.0, 8.0), (152.0, 6.0), (64.0, 62.0))
    t0 = 12.0
    cover = staticmethod(curve(((0.0, 0.0), (0.13, 0.36), (0.90, 0.93), (1.0, 1.0))))
    dark = 0.34
    cube = glassy = False
    slabs = _hall()
    bakes = tuple((w, s) for w in ("fore", "aft", "over") for s in range(4))

    def bake(self, what, t: float) -> None:
        name, strip = what
        s = next(s for s in self.slabs if s.key == name)
        fine = 1 if name == "over" else 2
        self.picture(name, "concrete_far", s.px[0] * fine, s.px[1] * fine, mips=False, part=(strip, 4),
                     org=s.org, along=s.u, up=s.v)

    @staticmethod
    def _dice(p: float) -> float:
        p = p * 0.1031 % 1.0
        p *= p + 33.33
        p *= p + p
        return p % 1.0

    def slots(self) -> list[float]:
        """how lit each slot is: a glow that wanders, and the kicks running
        down the hall at 46 m a second."""
        n = self.now
        out = []
        for j in range(-7, 7):
            k = j + 0.5
            for s in (-1.0, 1.0):
                lit = sum(p * math.exp(-(((abs(k) * 11.0 - a * 46.0) / 6.5) ** 2) - a * 0.5)
                          for a, p in zip(n["kicks"], n["strengths"]))
                wander = (0.5 + 0.5 * math.sin(n["t"] * 1.1 + k * 1.7 + s * 2.0)) ** 2
                out.append(0.012 + 0.05 * n["energy"] * wander + 0.42 * n["drop"]
                           + lit * (0.62 + 0.5 * self._dice(k * 3.1 + s * 7.0)))
        return out

    def tell(self, p, at) -> None:
        v = self.slots()
        for i in range(7):
            p.setUniformValue(at(f"S[{i}]"), *v[4 * i:4 * i + 4])


def _rooms() -> tuple:
    """pool rooms: the room you're in, with the thickness of its arches and
    the bottom under its water, and the four next to it. What's further off is
    painted into those rooms' arches."""
    size, inn, back, ce, sky, wl = 8.0, 3.62, 4.38, 5.3, 7.6, 0.35
    over = 0.02                                  # walls run into each other
    out = []

    def add(key, org, u, v, per_m, **kw) -> None:
        wide, high = (math.sqrt(sum(x * x for x in e)) for e in (u, v))
        out.append(Slab(key, org, u, v, (round(wide * per_m), round(high * per_m)), **kw))

    def wall(key, mid, n, half, lo, hi, per_m, **kw) -> None:
        """an upright one: the middle of its foot, the way it faces, half its
        width."""
        u = (-n[1], n[0])                        # along it, to your right as you look at it
        add(key, (mid[0] - u[0] * half, lo, mid[1] - u[1] * half), (2 * half * u[0], 0.0, 2 * half * u[1]),
            (0.0, hi - lo, 0.0), per_m, **kw)

    def lid(key, mid, half, y, per_m, **kw) -> None:
        add(key, (mid[0] - half, y, mid[1] + half), (2 * half, 0.0, 0.0), (0.0, 0.0, -2 * half), per_m, **kw)
    ways = {"+x": (1.0, 0.0), "-x": (-1.0, 0.0), "+z": (0.0, 1.0), "-z": (0.0, -1.0)}
    # under your water: before it, or it hides them
    add("bottom", (-4.6, 0.0, -4.6), (9.2, 0.0, 0.0), (0.0, 0.0, 9.2), 190.0, kind=5, order=1)
    for k, (x, z) in ways.items():
        wall(f"foot{k}", (x * inn, z * inn), (-x, -z), inn + over, -0.04, wl + 0.07, 180.0, kind=6, order=1)
    for k, (x, z) in ways.items():
        mx, mz = x * size, z * size
        wall(f"next{k}", (mx + x * inn, mz + z * inn), (-x, -z), inn + over, 0.0, ce + 0.1, 78.0, kind=2, order=6,
             far=True)
        for j, (sx, sz) in ways.items():
            if (sx, sz) not in ((x, z), (-x, -z)):
                wall(f"next{k}{j}", (mx + sx * inn, mz + sz * inn), (-sx, -sz), inn + over, 0.0, ce + 0.1, 115.0,
                     kind=2, order=6, far=True)
        lid(f"next{k}.top", (mx, mz), inn + 0.12, ce, 78.0, kind=2, order=6, far=True)
    for k, (x, z) in ways.items():
        wall(f"arch{k}", (x * back, z * back), (-x, -z), 3.5, wl - 0.1, ce + 0.1, 185.0, kind=1, order=7)
    lid("skylight", (0.0, 0.0), 3.4, sky, 110.0, kind=4, order=7)
    for k, (x, z) in ways.items():
        wall(f"wall{k}", (x * inn, z * inn), (-x, -z), inn + over, wl - 0.05, ce + 0.02, 225.0, kind=0, order=8)
    lid("ceiling", (0.0, 0.0), inn + over, ce, 160.0, kind=3, order=8)
    return tuple(out)


class Pool(Place):
    """tile, arches, and knee-deep water in rooms that don't end. The lights
    are nearly off, and each kick walks away from you through the skylights.

    You stand in the water: its surface is over your real floor, and the tiled
    bottom is on it. Every room is a box with arches, so where a look ends, or
    what the water mirrors, is worked out by stepping from room to room.
    """

    key, label = "pool", "pool rooms"
    runs = (6.5, 1.2, 30.0)
    glints = True
    # it comes through the arches on every side, from the rooms behind you, and
    # down the skylight. tile gives everything back, the high notes too
    echo = Echo(level=0.27, low_s=1.5, mid_s=2.1, high_s=1.5, after_ms=8, grow_ms=6, bright=0.6,
                taps=((19, 0.42, 0.05, 7000), (22, 0.42, 0.95, 7000), (41, 0.30, 0.9, 6000), (43, 0.30, 0.1, 6000),
                      (64, 0.2, 0.2, 5000), (66, 0.2, 0.8, 5000)))
    sides = ((0.0, 6.0), (-56.0, 5.0), (-96.0, 5.0), (-156.0, 6.0), (-40.0, 70.0),
             (56.0, 5.0), (96.0, 5.0), (156.0, 6.0), (62.0, 68.0))
    t0 = 12.0
    cover = staticmethod(curve(((0.0, 0.0), (0.07, 0.15), (0.85, 0.80), (1.0, 1.0))))
    dark = 0.16
    cube = glassy = False
    clear, level = True, 0.35
    slabs = _rooms()
    bakes = ("net",)
    uses = {"netting": "net"}

    def bake(self, what, t: float) -> None:
        self.picture("net", "pool_net", 1024, 1024, GL_RGBA8, repeat="st")


# the deep's jellyfish: how far round you each swims, how high, how big (half
# its bell, metres), where it starts (radians from ahead, to your right) and
# how fast it goes round. Two that share a distance go round together, so one
# never swims before the other: steamvr can't draw that (place.Slab.order)
JELLIES = ((13.5, 9.3, 4.40, 0.05, 0.0105), (6.5, 4.7, 1.05, -0.62, -0.021), (3.35, 2.45, 0.42, 0.86, 0.034),
           (8.5, 3.9, 0.74, 0.47, 0.026), (21.0, 12.5, 3.00, -0.40, 0.0085), (13.5, 8.2, 3.10, 3.05, 0.0105),
           (6.5, 5.4, 0.85, 1.50, -0.021), (2.4, 1.95, 0.15, -2.2, -0.045), (28.5, 9.5, 2.60, 1.35, -0.0075),
           (38.0, 18.0, 3.90, -2.0, 0.006))
# shafts of light, between those: how far off, where, how wide
SHAFTS = ((25.0, -1.05, 3.4), (25.0, 1.9, 3.0), (17.6, 0.62, 2.2), (17.6, -2.45, 2.4), (9.9, -0.33, 1.1), (9.9, 2.75, 1.2),
          (9.9, 1.45, 1.0))
SUN = (0.2556, 0.9563, -0.1418)
DEEP = 0.62                    # how far before and behind its middle its windows are, in bells (worlds/deep.glsl too)
THREADS = 2.0                  # how far it hangs down, in bells
ROUND_Y = 1.65                 # what's drawn fits a window for eyes about this high


def _window(i: int, x: float, y: float, z: float, lay: float, only: bool) -> tuple:
    """what one of jellyfish ``i``'s windows has to cover, as it is at
    ``x, y, z``: the window's middle and half its size."""
    s = JELLIES[i][2]
    r = math.hypot(x, z)
    at = r + lay * DEEP * s
    lo, hi = (-1.05, 1.05) if only else ((-1.05, 0.1), (-DEEP - 0.1, DEEP + 0.1), (-0.1, 1.05))[round(lay) + 1]
    tall = [ROUND_Y + (y + dy * s - ROUND_Y) * at / (r + dz * s) for dy in (0.98, -0.3, -THREADS) for dz in (lo, hi)]
    return at, (max(tall) + min(tall)) / 2.0, (max(tall) - min(tall)) / 2.0 + 0.16 * s, 1.42 * s * max(
        1.0, at / (r + lo * s * 0.5))


def _deep() -> tuple:
    """what's in the deep's water: the jellyfish, a few shafts of light, and
    specks on two boxes round you."""
    out = []
    windows = []
    for i, (r, h, s, a, _w) in enumerate(JELLIES):
        only = r > 25.0
        for lay in (0,) if only else (-1, 0, 1):
            at, mid, tall, wide = _window(i, math.sin(a) * r, h, math.cos(a) * r, lay, only)
            windows.append((at, i, lay, only, mid, tall, wide))
    far = sorted({round(w[0], 3) for w in windows} | {r for r, _a, _w in SHAFTS}, reverse=True)
    for at, i, lay, only, mid, tall, wide in windows:
        a, fine = JELLIES[i][3], 740.0 / at
        right, ahead = (math.cos(a), -math.sin(a)), (math.sin(a), math.cos(a))
        out.append(Slab(f"jelly{i}.{lay + 1}", (ahead[0] * at - right[0] * wide, mid - tall, ahead[1] * at - right[1] * wide),
                        (2 * wide * right[0], 0.0, 2 * wide * right[1]), (0.0, 2 * tall, 0.0),
                        (round(2 * wide * fine), round(2 * tall * fine)), order=6 + far.index(round(at, 3)),
                        kind=4 * i + (0 if only else lay + 2), far=JELLIES[i][2] > 2.0, moves=True))
    for k, (r, a, wide) in enumerate(SHAFTS):
        # the light slants, so its window is wider than it is
        right, ahead = (math.cos(a), -math.sin(a)), (math.sin(a), math.cos(a))
        high = min(24.0, r * 1.35)
        slant = (SUN[0] * right[0] + SUN[2] * right[1]) / SUN[1] * high
        w = 2.6 * wide + abs(slant)
        mid = slant / 2.0
        out.append(Slab(f"shaft{k}", (ahead[0] * r + right[0] * (mid - w / 2), -0.1, ahead[1] * r + right[1] * (mid - w / 2)),
                        (w * right[0], 0.0, w * right[1]), (0.0, high, 0.0), (round(22 * w), round(14 * high)),
                        order=6 + far.index(r), kind=200 + k, far=True))
    top = 6 + len(far)
    for k, (r, low, high, fine) in enumerate(((5.2, 0.05, 6.5, 140.0), (2.6, 0.1, 4.3, 260.0))):
        for j in range(4):
            c, s = round(math.cos(j * math.pi / 2)), round(math.sin(j * math.pi / 2))
            out.append(Slab(f"specks{k}.{j}", (s * r - c * r, low, c * r + s * r), (2 * r * c, 0.0, -2 * r * s),
                            (0.0, high - low, 0.0), (round(2 * r * fine), round((high - low) * fine)), order=top + k,
                            kind=100 + k))
    return tuple(out)


class Deep(Place):
    """a sea floor at night, and jellyfish that swim round you on the beat.

    Each draws itself together on a kick and that pushes it up, then it opens
    and sinks. They're see-through, so each has three windows at three
    depths, and what's in them goes with them.
    """

    key, label = "deep", "the deep"
    runs = (7.5, 1.2, 40.0)
    # the big jellyfish sings. the rest is round you and drifts, and turns with
    # it as it swims, so nothing ever ends up where the voice is (tied to other
    # jellyfish each, half of the song met in one spot now and then)
    echo = Echo(level=0.17, low_s=2.3, mid_s=1.3, high_s=0.35, after_ms=16, grow_ms=25, bright=-2.5)
    sides = ((0.0, 29.0), (-66.0, 6.0), (-108.0, 2.0), (-152.0, 16.0), (-100.0, 54.0),
             (66.0, 6.0), (108.0, 2.0), (152.0, 16.0), (100.0, 54.0))
    t0 = 40.0
    cover = staticmethod(curve(((0.0, 0.0), (0.09, 0.24), (0.86, 0.82), (1.0, 1.0))))
    dark = 0.30
    glassy = False
    made = DRIFT
    slabs = _deep()
    bakes = ("net",)
    uses = {"netting": "net"}

    def __init__(self, ctx) -> None:
        super().__init__(ctx)
        self.swam = None                         # the time it was at
        self.held = [0.0] * len(JELLIES)         # how far each is drawn together
        self.rise = [[0.0, 0.0, 0.0] for _ in JELLIES]   # how far up that takes it: in a song, and how fast, and on a kick
        self.told: list = [()] * len(JELLIES)
        self._swim(self.t0, (), ())

    def bake(self, what, t: float) -> None:
        self.picture("net", "pool_net", 1024, 1024, GL_RGBA8, repeat="st")

    def begin(self, **now) -> None:
        self._swim(now["t"], now["kicks"], now["strengths"])
        super().begin(**now)

    def _swim(self, t: float, kicks, strengths) -> None:
        dt = 0.0 if self.swam is None else min(0.1, max(0.0, t - self.swam))
        self.swam = self.told_at = t
        for i, (r, h, s, a, w) in enumerate(JELLIES):
            slow = 0.12 * s ** 0.22              # a big one takes longer about it
            late = min(0.2, r * 0.006)
            want = sum(p * ((k - late) / slow) * math.exp(1.0 - (k - late) / slow)
                       for k, p in zip(kicks, strengths) if 0.0 < k - late < 3.0)
            self.held[i] += (min(1.0, want) - self.held[i]) * (1.0 - math.exp(-dt / 0.035))
            y, v, up = self.rise[i]
            v += (1.5 * self.held[i] - 1.9 * v - 1.5 * y) * dt
            up += (self.held[i] - up) * (1.0 - math.exp(-dt / (0.14 * s ** 0.25)))
            self.rise[i] = [y + v * dt, v, up]
            way = a + w * (t - self.t0)
            e = i * 1.9
            x, z = math.sin(way) * r, math.cos(way) * r
            high = h + s ** 0.8 * (0.16 * (y - 0.4) + 0.14 * up + 0.10 * math.sin(t * 0.33 + e))
            ahead = math.copysign(0.10, w)       # it leans the way it swims
            self.told[i] = (x, high, z, s, 0.045 + 0.17 * self.held[i] + 0.022 * math.sin(t * 1.1 + e), self.held[i],
                            ahead * math.cos(way) + 0.07 * math.sin(t * 0.21 + e),
                            -ahead * math.sin(way) + 0.07 * math.cos(t * 0.17 + e * 2.0))

    def swing(self, t: float) -> tuple:
        x, _y, z = self.told[0][:3]
        way = math.degrees(math.atan2(x, z) - self.front)
        return tuple((a + way + (7.0 * math.sin(t * 0.16 + 1.3 * i) if i else 0.0), up + (6.0 * math.sin(t * 0.12 + 2.1 * i) if i else 0.0))
                     for i, (a, up) in enumerate(self.sides))

    def stage(self, t: float) -> np.ndarray:
        at = super().stage(t)
        at[0] = self.told[0][:3]
        return at

    def now_at(self, s: Slab) -> Slab:
        if not s.moves:
            return s
        i, lay = s.kind // 4, s.kind % 4
        x, y, z = self.told[i][:3]
        at, mid, _tall, _wide = _window(i, x, y, z, 0 if lay == 0 else lay - 2, lay == 0)
        r = math.hypot(x, z)
        ahead, right = (x / r, z / r), (z / r, -x / r)
        wide, tall = math.hypot(s.u[0], s.u[2]) / 2.0, s.v[1] / 2.0
        return replace(s, org=(ahead[0] * at - right[0] * wide, mid - tall, ahead[1] * at - right[1] * wide),
                       u=(2 * wide * right[0], 0.0, 2 * wide * right[1]))

    def tell(self, p, at) -> None:
        for i, v in enumerate(self.told):
            p.setUniformValue(at(f"J[{i}]"), *v[:4])
            p.setUniformValue(at(f"JS[{i}]"), *v[4:])
        for i, (r, a, wide) in enumerate(SHAFTS):
            p.setUniformValue(at(f"LS[{i}]"), math.sin(a) * r, math.cos(a) * r, wide,
                              0.62 + 0.38 * math.sin(self.told_at * 0.13 + i * 2.1))


PLACES = {p.key: p for p in (North, Totality, Horizon, Concrete, Pool, Deep)}
