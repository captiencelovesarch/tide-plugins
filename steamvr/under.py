"""Going under: the pull that brings a world over you, and back off.

Open both hands down low, grab, and pull up over your head: the wave comes
over you from behind and closes in front. Reach up, grab, and pull down, and
it goes back the way it came. Numbers only, no steamvr: the vr thread feeds
it hands and draws what it says (world.py).

It's the grabbing that counts, not a closed hand: holding an index
controller the normal way reads as a fist (2026-12-06, in the headset). The
first version took hold of you standing there, and dragged the world back
off as you lowered your arms. So a hand has to have been open a moment ago,
and once the wave is all the way over, it's let go of for you.

The one rule here is that nothing jumps. There is a single number, how far
it's pulled (``x``), and it only ever moves through a spring that keeps its
speed: grabbing half way, letting go, changing your mind and being thrown
out all just give the spring somewhere else to go.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

TRAVEL_M = (0.38, 0.75)    # how far a pull is, at the least and the most...
OVER_M, UNDER_M = 0.02, 0.46     # ...to this far over your eyes, and back to this far under
FOLLOW_W = 17.0            # the spring while your hands have it...
SETTLE_W = 6.5             # ...and once you let go...
SNAP_W = 18.0              # ...of a yank
BUTTON_W = 8.0             # the menu's button did it
OUT_W = 11.0               # thrown out: the headset came off, the dashboard opened
# the most of its way it goes in a second: pulled slowly, yanked, and by the
# button. the first was the limit for all of them, because a yank crossed your
# whole view before you'd seen any of it (2026-12-06). then your hands were
# there when it was 15 % of the way, and it took its time ("i pull my hand
# up/down fast, and it still eases in and out slowly", 2026-12-07)
# now it goes as fast as they do, up to where the wave still takes a third of a
# second to cross what you see
FASTEST, YANKED = 0.78, 2.2
BY_BUTTON = 1.15
YANK = (0.9, 2.2)          # your hands, in whole pulls a second: from here it's quicker, and here it's a yank
YANK_S = 0.035             # over how long that's measured. hands jitter
FASTEST_OUT = 2.6          # thrown out: no show, just go
AHEAD_S = 0.35             # letting go mid-swing counts where it was heading
GOES_AT = 0.32             # this much of the way there, and it goes the rest by itself
LANDS_AT = 0.86            # your hands got this far: it's done, and closes by itself

# a grab: both hands, open and then closed, at about the same time
OPEN, SQUEEZE = 0.40, 0.65
WAS_OPEN_S = 0.9           # a hand closes within this of having been open...
TOGETHER_S = 0.7           # ...and the other within this of it
GRAB_S = 0.04
QUIET_S = 0.8              # after letting go, taking your controllers again isn't a grab...
PRESS_QUIET_S = 0.15       # ...but nobody presses both buttons by accident
# letting go: both open, or one for longer. a fast arm makes the fingers flicker
LOOSE_S, ONE_LOOSE_S = 0.10, 0.40
LOW_M = 0.34               # this far under your eyes to start...
HIGH_M = 0.24              # ...and no lower than this to start coming out
LEVEL_M = 0.34
APART_M = (0.06, 1.3)


@dataclass(frozen=True)
class Grip:
    """one hand's fingers, from the middle one and the ring one."""
    least: float           # how closed the looser of the two is, 0 open, 1 a fist
    most: float            # and the tighter
    press: bool = False    # both face buttons down. they only arrive outside games

    @property
    def shut(self) -> bool:
        return self.press or self.least >= SQUEEZE

    @property
    def open(self) -> bool:
        return not self.press and self.most < OPEN


@dataclass(frozen=True)
class Hand:
    x: float
    y: float
    z: float
    grip: Grip


def spring(x: float, v: float, to: float, w: float, dt: float) -> tuple[float, float]:
    """a critically damped step, exact for any dt: no overshoot of its own
    and no way to blow up on a slow frame."""
    d = x - to
    k = (v + w * d) * dt
    e = math.exp(-w * dt)
    return to + (d + k) * e, (v - w * k) * e


def curve(points: tuple) -> callable:
    """a smooth line through points that never turns back (fritsch-carlson)."""
    n = len(points)
    h = [points[i + 1][0] - points[i][0] for i in range(n - 1)]
    s = [(points[i + 1][1] - points[i][1]) / h[i] for i in range(n - 1)]
    m = [s[0]] + [2 * s[i - 1] * s[i] / (s[i - 1] + s[i]) for i in range(1, n - 1)] + [s[-1]]

    def at(x: float) -> float:
        x = max(points[0][0], min(points[-1][0], x))
        i = max(k for k in range(n - 1) if x >= points[k][0])
        t = (x - points[i][0]) / h[i]
        a, b = points[i][1], points[i + 1][1]
        return ((2 * t**3 - 3 * t**2 + 1) * a + (t**3 - 2 * t**2 + t) * h[i] * m[i]
                + (-2 * t**3 + 3 * t**2) * b + (t**3 - t**2) * h[i] * m[i + 1])
    return at


# the wave is behind you and beside you for the first half of its way, so it
# passes there quickly and takes its time in front of your eyes
cover = curve(((0.0, 0.0), (0.16, 0.48), (0.88, 0.85), (1.0, 1.0)))


def ease(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return t * t * (3.0 - 2.0 * t)


def edge(v: float) -> float:
    """the light along the wave's lip: none before it starts, none once it
    has closed, so neither end has anything to switch off."""
    return ease(v / 0.06) * (1.0 - ease((v - 0.90) / 0.09))


def dim(v: float) -> float:
    """how far the game under it has darkened."""
    return 0.42 * ease(v / 0.75)


def muffle(x: float) -> float:
    """how far under your ears are."""
    return ease((x - 0.16) / 0.52)


class Pull:
    def __init__(self) -> None:
        self.x, self.v = 0.0, 0.0
        self.to = 0.0
        self.w = SETTLE_W
        self.top = FASTEST                 # the most of the way it goes in a second
        self.held = False
        self.landed = False                # the last hold ended by getting there
        self.pressed = False               # held by the buttons, not by the fingers
        self.up = True                     # which way this hold is meant to go
        self._swing = self._yank = 0.0     # how fast your hands go, and the most that was: 0 slowly, 1 a yank
        self._base = self._y0 = 0.0
        self._travel = TRAVEL_M[1]
        self._t = 0.0
        self._freed = -60.0                # when it was last let go of
        self._opened = [-60.0, -60.0]      # each hand: last open, last grabbed, loose since
        self._grabbed = [-60.0, -60.0]
        self._was_shut = [True, True]
        self._was_press = [False, False]
        self._shut_for = 0.0
        self._loose = [0.0, 0.0]
        self._at = [0.0, 0.0]
        self._tried: float | None = None
        self.missed: str | None = None     # why a grab didn't take, for the log

    @property
    def inside(self) -> bool:
        return self.to >= 1.0 and not self.held

    @property
    def gone(self) -> bool:
        """nothing of it left to draw."""
        return not self.held and self.to <= 0.0 and self.x < 2e-4 and abs(self.v) < 2e-3

    # ---- taking hold ----

    def _watch(self, hands) -> None:
        for i, h in enumerate(hands):
            g = h.grip
            if g.open:
                self._opened[i] = self._t
            fingers = g.shut and not self._was_shut[i] and self._t - self._opened[i] <= WAS_OPEN_S
            if fingers or (g.press and not self._was_press[i]):
                self._grabbed[i] = self._t
                self._tried = self._t if self._tried is None else self._tried
            # half closed is neither: the hand is still on its way
            if g.shut or g.open:
                self._was_shut[i] = g.shut
            self._was_press[i] = g.press

    def could(self, hands, head_y: float) -> str | None:
        """where both hands are: "low" to pull it up, "high" to pull it down."""
        a, b = hands
        if abs(a.y - b.y) > LEVEL_M or not APART_M[0] <= math.hypot(a.x - b.x, a.z - b.z) <= APART_M[1]:
            return None
        if max(a.y, b.y) < head_y - LOW_M:
            return "low"
        return "high" if min(a.y, b.y) > head_y - HIGH_M else None

    def _quiet(self, hands) -> float:
        return self._freed + (PRESS_QUIET_S if all(h.grip.press for h in hands) else QUIET_S)

    def _takes(self, hands, head_y: float) -> bool:
        grabs = self._grabbed
        if not all(h.grip.shut for h in hands) or max(grabs) - min(grabs) > TOGETHER_S:
            return False
        if self._t - min(grabs) > TOGETHER_S + GRAB_S or min(grabs) < self._quiet(hands):
            return False
        at = self.could(hands, head_y)
        if self.to <= 0.0 and self.x < 0.15:
            return at == "low"
        if self.to >= 1.0 and self.x > 0.85:
            return at == "high"
        return True                # it's half way: catch it wherever it is

    def _why(self, hands, head_y: float) -> None:
        if self._tried is None or self._t - self._tried <= TOGETHER_S + GRAB_S:
            return
        tried, self._tried = self._tried, None
        if max(self._grabbed) - min(self._grabbed) > TOGETHER_S:
            return                         # one hand: you were doing something else
        at = self.could(hands, head_y)
        low = max(h.y for h in hands) - head_y
        self.missed = ("too soon after letting go" if tried < self._quiet(hands) else
                       f"hands {at or 'not level or not low or high enough'}, {low:+.2f} m from your eyes, "
                       f"fingers {hands[0].grip.least:.2f} and {hands[1].grip.least:.2f}")

    def _take(self, y: float, head_y: float) -> None:
        self._tried = None
        self.held, self.landed, self.w, self.top = True, False, FOLLOW_W, FASTEST
        self.up = self.to < 0.5
        self._base, self._y0, self.to = self.x, y, self.x
        # over your head is there, whatever height you started from
        far = (head_y + OVER_M - y) if self.up else (y - (head_y - UNDER_M))
        left = (1.0 - self.x) if self.up else self.x
        self._travel = max(TRAVEL_M[0], min(TRAVEL_M[1], far / max(left, 0.25)))
        self._loose = [0.0, 0.0]
        self._swing = self._yank = 0.0

    # ---- every tick ----

    def update(self, dt: float, hands: tuple[Hand, Hand] | None, head_y: float,
               ready: bool = True) -> float:
        """``hands``: both, or None when one isn't tracked (nothing is let
        go for that: it waits where it is)."""
        dt = min(max(dt, 0.0), 0.1)
        self._t += dt
        if hands is not None:
            self._watch(hands)
            if self.held:
                self._follow(dt, hands)
            elif ready and self._takes(hands, head_y):
                self._shut_for += dt
                if self._shut_for >= GRAB_S:
                    self.pressed = all(h.grip.press for h in hands)
                    self._take((hands[0].y + hands[1].y) * 0.5, head_y)
                    self._at = [h.y for h in hands]
            else:
                self._shut_for = 0.0
                self._why(hands, head_y)
        was = self.x
        self.x, self.v = spring(self.x, self.v, self.to, self.w, dt)
        if abs(self.x - was) > self.top * dt:
            self.x = was + math.copysign(self.top * dt, self.x - was)
        self.v = max(-self.top, min(self.top, self.v))
        if not 0.0 <= self.x <= 1.0:
            self.x = max(0.0, min(1.0, self.x))
            self.v = 0.0
        if not self.held and abs(self.x - self.to) < 1.5e-4 and abs(self.v) < 1e-3:
            self.x, self.v = self.to, 0.0          # there. a spring never quite is
        if self.held and (self.to >= LANDS_AT if self.up else self.to <= 1.0 - LANDS_AT):
            # all the way, by your hands: the wave trails them, and they may
            # be on their way back down before it's there
            self.go(self.up)
            self._finish()
            self.landed = True
        return self.x

    def _follow(self, dt: float, hands) -> None:
        loose = [not h.grip.press if self.pressed else h.grip.open for h in hands]
        self._loose = [t + dt if l else 0.0 for t, l in zip(self._loose, loose)]
        if min(self._loose) >= LOOSE_S or max(self._loose) >= ONE_LOOSE_S:
            self.let_go()
            return
        # each hand counts for how far it has moved, and one that has come
        # loose stays where it was: your arms drop as you let go
        self._at = [a if l else h.y for a, l, h in zip(self._at, loose, hands)]
        y = sum(self._at) * 0.5
        to = self._base + (y - self._y0) / self._travel
        if not 0.0 <= to <= 1.0:
            # past either end the grip slides along, so turning back takes
            # hold at once
            to = max(0.0, min(1.0, to))
            self._y0 = y - (to - self._base) * self._travel
        if dt > 0.0:
            # it goes as fast as you do. slow down, and it does too
            self._swing += (abs(to - self.to) / dt - self._swing) * (1.0 - math.exp(-dt / YANK_S))
            self._yank = max(self._yank * math.exp(-dt / 0.6), ease((self._swing - YANK[0]) / (YANK[1] - YANK[0])))
            self.top = FASTEST + (YANKED - FASTEST) * self._yank
        self.to = to

    def _finish(self) -> None:
        """your hands are done with it, and it goes the rest as fast as they went."""
        self.w = SETTLE_W + (SNAP_W - SETTLE_W) * self._yank
        self.top = FASTEST + (YANKED - FASTEST) * self._yank

    def let_go(self) -> None:
        self.held, self._shut_for, self._freed = False, 0.0, self._t
        self._finish()
        going = self.x + max(-FASTEST, min(FASTEST, self.v)) * AHEAD_S      # (a flick isn't a pull)
        self.to = float(going >= GOES_AT) if self.up else float(going > 1.0 - GOES_AT)

    def go(self, inside: bool, fast: bool = False) -> None:
        """the panel's button, or out because something needs you."""
        self.held, self._shut_for, self._freed = False, 0.0, self._t
        self.landed = False
        self.to, self.w = float(inside), OUT_W if fast else BUTTON_W
        self.top = FASTEST_OUT if fast else BY_BUTTON


class Feel:
    """the music as the world wants it: the last eight kicks, how much is
    going on, and the moment the drums come back (the drop)."""

    QUIET_S = 2.6              # this long without a kick, then one: a drop
    # how much of each still shows, the newest first. the last one has to be
    # gone by the time there's another: it went out in plain sight
    STAY = (1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 0.45, 0.0)
    GO_S = 0.12

    def __init__(self, kicks) -> None:
        self.kicks = kicks                      # tide.plugin_api.Kicks
        self.at = [-60.0] * 8
        self.hard = [0.0] * 8
        self.power = [0.0] * 8                  # as hard as it was, and how much of it is left
        self.energy = self.drop = self.beat = 0.0
        self._drop_to = 0.0
        self._last: float | None = None

    def update(self, now: float, pulse: float, playing: bool) -> None:
        dt = 0.0 if self._last is None else min(0.1, max(0.0, now - self._last))
        self._last = now
        hit = self.kicks.update(now, pulse if playing else 0.0)
        if hit:
            quiet = now - self.at[0]
            self.at = [now] + self.at[:-1]
            self.hard = [1.0 if hit == "full" else 0.4] + self.hard[:-1]
            self.power = self.hard[:1] + self.power[:-1]
            if self.QUIET_S < quiet < 30.0 and self.energy > 0.05:
                self._drop_to = 1.0
        go = 1.0 - math.exp(-dt / self.GO_S)
        self.power = [p + (h * stay - p) * go for p, h, stay in zip(self.power, self.hard, self.STAY)]
        # 0.3 kicks a second is a slow song, two and up is all of it
        recent = sum(p for a, p in zip(self.at[:4], self.hard) if now - a < 2.5) / 4.0
        want = (0.22 + 0.62 * recent + 0.16 * pulse) if playing else 0.10
        self.energy += (want - self.energy) * (1.0 - math.exp(-dt / 1.4))
        self._drop_to *= math.exp(-dt / 2.2)
        self.drop += (self._drop_to - self.drop) * (1.0 - math.exp(-dt / 0.10))
        self.beat += (math.exp(-(now - self.at[0]) * 6.0) * self.power[0] - self.beat) * (
            1.0 - math.exp(-dt / 0.012))

    def ages(self, now: float) -> list[float]:
        return [min(60.0, now - a) for a in self.at]
