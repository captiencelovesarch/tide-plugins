"""the pull that brings a world over you (steamvr/under.py): nothing in it
may ever jump."""
import math
import random

import pytest

from steamvr import under
from steamvr.under import Feel, Grip, Hand, Pull

HEAD, DT = 1.65, 1 / 144


def fist(curl=1.0, press=False):
    return Grip(curl, curl, press)


def hands(y, curl=1.0, apart=0.4, press=False):
    return Hand(-apart / 2, y, -0.2, fist(curl, press)), Hand(apart / 2, y, -0.2, fist(curl, press))


def run(p, seconds, y, curl=1.0, dt=DT, press=False):
    """hold still, or follow y(t)."""
    xs, t = [], 0.0
    while t < seconds:
        xs.append(p.update(dt, hands(y(t) if callable(y) else y, curl, press=press), HEAD))
        t += dt
    return xs


def grab(p, y=0.95):
    run(p, 0.3, y, curl=0.0)
    run(p, 0.1, y)
    assert p.held


def rise(p, lift=0.85, start=0.95, seconds=1.0, curl=1.0):
    return run(p, seconds, lambda t: start + lift * under.ease(t / seconds), curl)


def inside():
    p = Pull()
    grab(p)
    rise(p)
    run(p, 2.0, 1.2)
    assert p.inside and p.x > 0.999
    return p


def test_a_whole_pull_goes_in_and_back_out():
    p = inside()
    grab(p, 1.6)
    run(p, 1.0, lambda t: 1.6 - 0.75 * under.ease(t))
    run(p, 3.0, 0.9, curl=0.0)
    assert p.gone


def test_holding_your_controllers_is_not_a_grab():
    """an index controller in a normal grip reads as a fist."""
    p = Pull()
    run(p, 2.0, 0.95)
    rise(p)
    run(p, 1.0, 1.7)
    run(p, 1.0, lambda t: 1.7 - 0.8 * t)
    assert p.gone


def test_once_its_over_you_lowering_your_arms_leaves_it():
    """it was dragged back off by anyone who hadn't opened their hands."""
    p = Pull()
    grab(p)
    rise(p)
    assert p.inside and p.landed
    run(p, 1.0, lambda t: 1.8 - 0.9 * t)
    run(p, 2.0, 0.9)
    assert p.inside and p.x > 0.999
    # and the same the other way: out, still holding, arms up again
    grab(p, 1.6)
    run(p, 1.0, lambda t: 1.6 - 0.75 * under.ease(t))
    assert p.landed
    run(p, 1.0, lambda t: 0.85 + 0.8 * t)
    run(p, 2.0, 1.6)
    assert p.gone


def test_up_and_straight_back_down_is_a_pull():
    """no pause at the top, hands closed all the way."""
    p = Pull()
    grab(p)
    run(p, 0.5, lambda t: 0.95 + 1.5 * t)
    run(p, 0.5, lambda t: 1.70 - 1.5 * t)
    run(p, 2.0, 0.95)
    assert p.inside and p.x > 0.999


def crossing(xs):
    """how long the wave is before your eyes."""
    return len([x for x in xs if 0.48 < under.cover(x) < 0.85]) * DT


def test_however_hard_you_yank_you_see_it_come_over():
    """it crossed your whole view in a fifth of a second, and "i can only
    see just the very bottom of the world"."""
    p = Pull()
    grab(p)
    xs = run(p, 0.12, lambda t: 0.95 + 7.0 * t) + run(p, 3.0, 1.79)
    assert 0.3 < crossing(xs) < 0.5
    assert p.inside and p.x == 1.0


@pytest.mark.parametrize("down", [False, True])
def test_it_goes_as_fast_as_you_pull(down):
    """"i pull my hand up/down fast, and it still eases in and out slowly"."""
    def closed(seconds):
        p = inside() if down else Pull()
        a, b = (1.8, 1.0) if down else (0.95, 1.8)
        if down:
            run(p, 1.0, a, curl=0.0)
            run(p, 0.1, a)
            assert p.held
        else:
            grab(p)
        xs = run(p, seconds, lambda t: a + (b - a) * under.ease(t / seconds)) + run(p, 4.0, b)
        far = [1.0 - x if down else x for x in xs]
        return next(i for i, x in enumerate(far) if x > 0.97) * DT
    fast, easy, slow = closed(0.25), closed(0.8), closed(2.0)
    assert fast < 0.7 and fast < easy < slow
    assert 1.3 < slow < 2.3                                            # and slowly it's as slow as your hands


def test_buttons_can_take_it_again_at_once():
    p = Pull()
    run(p, 0.3, 0.95)
    run(p, 0.1, 0.95, press=True)
    run(p, 0.25, lambda t: 0.95 + 3.4 * t, press=True)
    run(p, 0.35, 1.8)
    assert p.inside
    run(p, 0.1, 1.8, press=True)
    assert p.held                                                      # (fingers have to wait longer: they close by themselves)


def test_a_flick_is_not_a_pull():
    p = Pull()
    grab(p)
    run(p, 0.05, lambda t: 0.95 + 1.6 * t)
    run(p, 1.5, 1.03, curl=0.0)
    assert not p.inside and p.x < 0.05


def test_thrown_out_is_quick_and_the_button_takes_its_time():
    for fast, least, most in ((True, 0.3, 1.5), (False, 1.1, 2.2)):
        p = inside()
        p.go(False, fast=fast)
        n = 0
        while not p.gone:
            p.update(DT, None, HEAD)
            n += 1
        assert least < n * DT < most, (fast, n * DT)


def test_a_peek_comes_back():
    p = Pull()
    grab(p)
    run(p, 0.8, lambda t: 0.95 + 0.5 * under.ease(t / 0.8))
    assert p.held and 0.4 < p.x < 0.8
    run(p, 1.2, lambda t: 1.45 - 0.5 * under.ease(t))
    run(p, 2.0, 0.95, curl=0.0)
    assert p.gone


def test_taking_your_controllers_again_after_letting_go_is_not_a_grab():
    p = Pull()
    grab(p)
    rise(p, 0.5, seconds=0.6)
    run(p, 0.3, 1.5, curl=0.0)
    assert not p.held
    run(p, 0.2, 1.5)
    run(p, 1.0, lambda t: 1.5 - 0.6 * t)
    run(p, 2.0, 0.9)
    assert p.inside and p.x > 0.999


def test_fingers_that_flicker_hold_on():
    p = Pull()
    grab(p)
    for i in range(140):
        y = 0.95 + 0.5 * i / 140
        a, b = hands(y)
        if i % 12 < 6:                            # 40 ms open, both
            a, b = hands(y, 0.2)
        if 60 < i < 100:                          # and one hand for longer
            a = Hand(-0.2, y, -0.2, fist(0.1))
            b = hands(y)[1]
        p.update(DT, (a, b), HEAD)
        assert p.held, i
    assert p.x > 0.4


@pytest.mark.parametrize("start", [0.75, 0.95, 1.2])
def test_over_your_head_is_all_the_way_wherever_you_started(start):
    p = Pull()
    grab(p, start)
    rise(p, HEAD + 0.10 - start, start)
    run(p, 0.3, HEAD + 0.10)
    assert p.landed


def test_the_face_buttons_do_it_too():
    """held in a normal grip all along, as they are."""
    p = Pull()
    run(p, 0.5, 0.95)
    run(p, 0.1, 0.95, press=True)
    assert p.held and p.pressed
    run(p, 0.5, lambda t: 0.95 + t, press=True)
    run(p, 0.2, 1.45)                             # buttons up, fingers still closed
    assert not p.held
    run(p, 2.0, 1.0)
    assert p.inside and p.x > 0.999


def test_a_third_of_the_way_is_meant_and_less_is_not():
    for lift, goes in ((0.08, False), (0.45, True)):
        p = Pull()
        grab(p)
        rise(p, lift, seconds=1.2)
        run(p, 0.3, 0.95 + lift)
        run(p, 3.0, 1.0, curl=0.0)
        assert (p.x > 0.99) == goes, lift
        assert p.gone != goes


def test_a_swing_counts_where_it_was_heading():
    p = Pull()
    grab(p)
    run(p, 0.12, lambda t: 0.95 + 1.8 * t)        # fast, and hardly begun
    assert p.x < 0.3
    run(p, 3.0, 1.2, curl=0.0)
    assert p.x > 0.99


@pytest.mark.parametrize("seed", range(40))
def test_nothing_ever_jumps(seed):
    """grab, shake, let go, get thrown out, lose a hand, stutter: between two
    frames it moves no further than its own speed takes it."""
    r, p = random.Random(seed), Pull()
    y, curl, seen, top, took = 0.95, 0.0, 0.0, 0.0, 0
    for _ in range(6000):
        if r.random() < 0.02:
            curl = r.choice((0.0, 1.0, 1.0))
        if r.random() < 0.003:
            p.go(r.random() < 0.5, fast=r.random() < 0.5)
        y = max(0.6, min(2.1, y + r.uniform(-0.03, 0.0305)))
        dt = DT if r.random() > 0.01 else 0.05
        before, held = p.x, p.held
        x = p.update(dt, None if r.random() < 0.02 else hands(y, curl), HEAD)
        took += p.held and not held
        assert 0.0 <= x <= 1.0
        seen = max(seen, abs(x - before) / dt)
        top = max(top, abs(x - before) if dt == DT else 0.0)
    assert seen <= under.FASTEST_OUT + 1e-6 and top <= under.FASTEST_OUT * DT + 1e-9
    assert took


def test_catching_it_half_way_takes_hold_where_it_is():
    p = Pull()
    run(p, 1.0, 1.3, curl=0.0)
    p.go(True)
    p._freed = -60.0
    while p.x < 0.5:
        p.update(DT, hands(1.3, 0.0), HEAD)
    at = p.x
    xs = run(p, 0.1, 1.3)
    assert p.held
    assert max(abs(b - a) for a, b in zip([at] + xs, xs)) < 0.02


def test_hands_in_the_wrong_place_take_nothing():
    for shut in (hands(1.35),                                          # chest high
                 (Hand(-.2, .85, -.2, fist()), Hand(.2, 1.25, -.2, fist())),    # one up, one down
                 hands(0.95, curl=0.5),                                # only resting
                 hands(0.95, apart=0.03)):                             # both on one gun
        p = Pull()
        for _ in range(40):
            p.update(DT, tuple(Hand(h.x, h.y, h.z, fist(0.0)) for h in shut), HEAD)
        for _ in range(200):
            p.update(DT, shut, HEAD)
        assert p.gone and not p.held


def test_one_hand_at_a_time_is_not_both():
    p = Pull()
    a, b = hands(0.95, 0.0)
    for i in range(400):
        p.update(DT, (hands(0.95)[0] if i > 50 else a, hands(0.95)[1] if i > 200 else b), HEAD)
    assert not p.held and p.gone


def test_a_grab_that_didnt_take_says_why():
    p = Pull()
    run(p, 0.3, 1.35, curl=0.0)
    run(p, 1.2, 1.35)
    assert p.missed and "not level or not low" in p.missed


def test_it_waits_for_the_world_to_be_ready():
    p = Pull()
    for i in range(200):
        p.update(DT, hands(0.95, float(i > 50)), HEAD, ready=False)
    assert not p.held


def test_the_ends_have_nothing_to_switch_off():
    assert under.cover(0.0) == 0.0 and under.cover(1.0) == pytest.approx(1.0)
    assert under.edge(0.0) == under.edge(1.0) == 0.0 and under.edge(0.6) == 1.0
    assert under.dim(0.0) == 0.0 and under.muffle(0.0) == 0.0 and under.muffle(1.0) == 1.0
    xs = [i / 2000 for i in range(2001)]
    for f in (under.cover, under.edge, under.dim, under.muffle):
        ys = [f(x) for x in xs]
        steps = [b - a for a, b in zip(ys, ys[1:])]
        assert max(map(abs, steps)) < 0.013, f.__name__
        if f is under.cover:
            assert min(steps) > 0


class Every:
    """a kick at each of these times."""
    def __init__(self, at):
        self.left = list(at)

    def update(self, now, _pulse):
        if self.left and now >= self.left[0]:
            self.left.pop(0)
            return "full"


def test_the_drums_coming_back_is_the_drop():
    f = Feel(Every([i * 0.5 for i in range(12)] + [10.0 + i * 0.5 for i in range(8)]))
    t, drops, prev, jump = 0.0, {}, None, 0.0
    while t < 14:
        f.update(t, 0.5, True)
        now = (f.energy, f.drop, f.beat)
        if prev:
            jump = max(jump, max(abs(a - b) for a, b in zip(now, prev)))
        prev = now
        drops[round(t, 1)] = f.drop
        t += DT
    assert drops[5.0] < 0.05 and drops[9.9] < 0.05 and drops[10.3] > 0.6 and drops[13.9] < 0.3
    assert jump < 0.5 and math.isfinite(f.energy)


@pytest.mark.parametrize("gap", [0.25, 0.35, 0.5])
def test_a_kick_is_gone_before_its_forgotten(gap):
    """there was room for four. in a busy song the oldest went out in plain
    sight, rings and all, each time there was another."""
    f = Feel(Every([i * gap for i in range(60)]))
    t, was = 0.0, {}
    while t < 8:
        f.update(t, 0.5, True)
        now = {round(a, 4): p for a, p in zip(f.at, f.power) if a >= 0}
        for a, p in was.items():
            assert abs(now.get(a, 0.0) - p) < 0.12, (t, a)
        was = now
        t += DT
    assert sum(p > 0.9 for p in f.power) >= 5
