"""the music in the world: space.py (the sound itself), stage_run.py (the
program it runs in) and stage.py (the cables). no sound server here."""
import json
import math
import os
import subprocess
import sys
import types
from dataclasses import asdict
from pathlib import Path

import numpy as np
import pytest

from steamvr import muffle, places, space, stage, world

B = space.BLOCK
EARS = space.Ears()
N = len(space.PARTS)
AHEAD = [(0.0, 0.1, 1.0)] * N
ROUND = [(0, .2, 1), *((s * x, y, z) for s in (-1, 1) for x, y, z in ((.8, .2, .5), (1, .1, -.2), (.5, .2, -.9), (.5, .9, .1)))]


def noise(blocks, same=False, seed=1):
    x = np.random.default_rng(seed).standard_normal((2, blocks * B)).astype(np.float32) * 0.1
    return np.stack([x[0], x[0]]) if same else x


def run(x, ways=AHEAD, s=None, **now):
    s = s or space.Space(EARS)
    n = x.shape[1] // B
    at = ways if callable(ways) else (lambda _i: ways)
    return np.concatenate([s.block(x[:, i * B:(i + 1) * B], space.Now(np.array(at(i), float), np.ones(N), **now))
                           for i in range(n)], axis=1)


def db(x):
    return 10 * math.log10(float(np.mean(np.square(x))) + 1e-20)


# ---- the split ----

def split(x, s=None):
    """(hops, 9, bins) of its parts."""
    s = s or space.Split()
    return np.array([s.hop(x[:, i:i + space.HOP])[0] for i in range(0, x.shape[1], space.HOP)])


def share(p, skip=20):
    e = (np.square(np.abs(p[skip:])) * space.Split().ear).sum(axis=(0, 2))         # as loud as it is to you
    return e / e.sum()


def test_the_parts_add_up_to_the_song():
    s, x = space.Split(), noise(20)
    for i in range(0, x.shape[1], space.HOP):
        parts, deep = s.hop(x[:, i:i + space.HOP])
        ab = np.fft.rfft(s.past * s.win, axis=1)
    what = s.look(*ab.astype(np.complex64))
    parts = s.put(*ab.astype(np.complex64), what)
    # (what was in the middle was in both, and comes from one place)
    middle = 0.5 * (ab[0] + ab[1]) * what[0] * s.high
    assert np.abs(parts.sum(0) + middle + deep.sum(0) - ab.sum(0)).max() < 1e-4 * np.abs(ab).max()


def test_taken_apart_and_put_together_its_the_same():
    s, j, x = space.Split(), space.Join(2), noise(40)
    got = []
    for i in range(0, x.shape[1], space.HOP):
        s.hop(x[:, i:i + space.HOP])
        got.append(j.hop(np.fft.rfft(s.past * s.win, axis=1)))
    got = np.concatenate(got, axis=1)[:, s.LATE:]
    assert db((got - x[:, :-s.LATE])[:, 3000:]) < db(x) - 100


def test_at_each_frequency_the_places_take_all_of_it():
    who = space.Split().who
    assert np.allclose(who[:, :, :3].sum(axis=1), 1, atol=1e-5)                  # a side's, among its four
    assert np.allclose(who[:, :, 3:].sum(axis=(0, 1)), 1, atol=1e-5)             # the middle's, among all eight


@pytest.mark.parametrize("left, right, places_", [(1, 0, slice(1, 5)), (0, 1, slice(5, 9))])
def test_a_side_stays_a_side(left, right, places_):
    t = np.arange(60 * B) / space.RATE
    x = sum(np.sin(2 * np.pi * f * t + f) for f in (300, 700, 1500, 2600)) * 0.05
    got = share(split(np.stack([x * left, x * right]).astype(np.float32)))
    assert got[places_].sum() > 0.97


def test_a_long_note_in_the_middle_is_sung():
    t = np.arange(40 * B) / space.RATE
    x = np.sin(2 * np.pi * 660 * t).astype(np.float32) * 0.1
    s = space.Split()
    s.MOST = 1.0
    assert share(split(np.stack([x, x]), s), 60)[0] > 0.9


def test_a_drum_in_the_middle_is_round_you():
    x = np.zeros((2, 200 * B), np.float32)
    hit = np.random.default_rng(3).standard_normal(2400) * np.exp(-np.arange(2400) / 500.0) * 0.4
    for i in range(6000, x.shape[1] - 2400, 12000):
        x[:, i:i + 2400] += hit.astype(np.float32)
    got = share(split(x))
    assert got[0] < 0.08 and got[1:].max() < 0.35


def test_a_song_in_mono_isnt_one_spot():
    rng, t = np.random.default_rng(5), np.arange(900 * B) / space.RATE
    x = np.zeros_like(t)
    for f in (220, 330, 440, 554, 660, 880, 1108, 1320, 1760, 2217, 2640, 3520):
        x += np.sin(2 * np.pi * f * t + rng.random() * 6) * 0.03
    x = np.stack([x, x]).astype(np.float32)
    p = split(x)
    ear = space.Split().ear
    e = (np.square(np.abs(p)) * ear).sum(axis=2)
    assert (e[-200:, 0].sum() / e[-200:].sum()) < 0.45
    assert (e[:, 0] / e.sum(axis=1))[40] > 0.5                                   # it finds out as it goes, no jump
    assert np.abs(np.diff(e[60:, 0] / e[60:].sum(axis=1))).max() < 0.08


def test_two_sides_with_nothing_in_common_are_behind_and_above():
    got = share(split(noise(80)))
    assert got[0] < 0.02 and got[[3, 4, 7, 8]].sum() > 0.6


# ---- ears ----

def one(*way):
    return EARS.filters([way])[0]


def test_a_sound_on_the_right_is_sooner_and_louder_there():
    h = np.fft.irfft(one(1.0, 0.0, 0.0), space.FFT)
    first = [int(np.argmax(np.abs(c) > 0.25 * np.abs(c).max())) for c in h]
    assert 0.0005 < (first[0] - first[1]) / space.RATE < 0.0009
    up = [np.abs(one(1.0, 0.0, 0.0))[e, int(6500 / EARS.f[1])] for e in (0, 1)]
    assert 20 * math.log10(up[1] / up[0]) > 8
    mirrored = one(-1.0, 0.0, 0.0)
    assert np.allclose(mirrored[0], one(1.0, 0.0, 0.0)[1], atol=1e-5)


def test_ahead_is_the_same_in_both_and_no_way_is_far_louder():
    a = one(0.0, 0.0, 1.0)
    assert np.allclose(a[0], a[1], atol=1e-5)
    all_ = []
    for az in range(0, 360, 20):
        for el in (-30, 0, 30, 60):
            w = (math.sin(math.radians(az)) * math.cos(math.radians(el)), math.sin(math.radians(el)),
                 math.cos(math.radians(az)) * math.cos(math.radians(el)))
            all_.append(10 * math.log10(float(np.square(np.abs(one(*w)))[:, 8:200].mean())))
    assert max(all_) - min(all_) < 7 and abs(np.mean(all_)) < 2


def test_ways_between_two_measured_ones_are_between_them():
    last = None
    for a in np.arange(0.0, 360.0, 1.0):
        h = np.abs(one(math.sin(math.radians(a)), 0.2, math.cos(math.radians(a))))
        if last is not None:
            assert np.abs(h - last).max() < 0.25
        last = h


# ---- the whole of it ----

def test_not_in_the_world_the_song_is_just_later():
    x = noise(30)
    y = run(x, on=0.0)
    late = space.Space.LATE
    assert np.array_equal(y[:, late:], x[:, :-late])


@pytest.mark.parametrize("turn, ear", [(60, 0), (-60, 1)])
def test_look_away_and_it_stays_where_it_is(turn, ear):
    a = math.radians(turn)
    y = run(noise(50, same=True), [(-math.sin(a), 0.1, math.cos(a))] * N)[:, 8000:]
    assert db(y[ear]) - db(y[1 - ear]) > 5


@pytest.mark.parametrize("hz, speed", [(440.0, 90.0), (440.0, 300.0), (2500.0, 200.0)])
def test_turning_your_head_makes_no_sound_of_its_own(hz, speed):
    n = 150
    t = np.arange(n * B) / space.RATE
    v = (0.2 * np.sin(2 * np.pi * hz * t)).astype(np.float32)

    def ways(i):
        a = math.radians(speed * i * B / space.RATE)
        return [(-math.sin(a), 0.1, math.cos(a))] * N
    y = run(np.stack([v, v]), ways)[:, 12000:12000 + 48000] * np.hanning(48000) ** 2
    p, f = np.square(np.abs(np.fft.rfft(y))), np.fft.rfftfreq(48000, 1 / space.RATE)
    near = np.abs(f - hz) < 120
    assert 10 * math.log10(p[:, near].sum() / p[:, ~near].sum()) > 50


def test_it_comes_out_as_loud_as_it_went_in_and_never_over():
    for same in (True, False):
        x = noise(600, same=same)
        y = run(x, ROUND)
        assert abs(space.Space._heard(y[:, -100000:]) / space.Space._heard(x[:, -100000:]) - 1) < 0.25
    assert np.abs(run(noise(60) * 8, ROUND)).max() <= 1.0


def test_another_room_isnt_suddenly_louder():
    s, x = space.Space(EARS), noise(400, same=True)
    run(x, ROUND, s)
    s.room, s.settle = space.Room(places.Concrete.echo), 2.0
    y = run(x, ROUND, s)
    sec = [space.Space._heard(y[:, i:i + 24000]) / space.Space._heard(x) for i in range(0, 4 * 24000, 24000)]
    assert all(10 * abs(math.log10(v)) < 2.5 for v in sec) and 10 * abs(math.log10(sec[-1])) < 1.2


# ---- rooms ----

def test_the_room_in_pieces_is_the_room_in_one():
    e = space.Echo(level=0.5, low_s=1.4, mid_s=1.0, high_s=0.4, taps=((40, 0.5, 0.2, 3000),))
    r, h, x = space.Room(e), space.answer(e), noise(120)
    y = np.concatenate([r.block(x[:, i * B:(i + 1) * B]) for i in range(120)], axis=1)
    n = 2 ** 18
    z = np.fft.irfft(np.einsum("sf,stf->tf", np.fft.rfft(x, n), np.fft.rfft(h, n)), n)[:, :y.shape[1]]
    assert db(y - z) < db(z) - 90


def test_how_long_a_place_rings():
    h = space.answer(space.Echo(level=1.0, low_s=2.0, mid_s=2.0, high_s=2.0, after_ms=0, grow_ms=0.1))
    e = np.square(h).sum(axis=(0, 1))
    left = np.cumsum(e[::-1])[::-1]
    a, b = (10 * math.log10(left[int(s * space.RATE)] / left[0]) for s in (0.2, 0.8))
    assert (a - b) / 0.6 * 2.0 == pytest.approx(60, abs=6)


# ---- the worlds ----

def made(key):
    cls = places.PLACES[key]
    p = cls.__new__(cls)
    if key == "deep":
        p.swam, p.held, p.rise, p.told = None, [0.0] * 10, [[0.0] * 3 for _ in range(10)], [()] * 10
        p._swim(p.t0, (), ())
    return p


@pytest.mark.parametrize("key", list(places.PLACES))
def test_every_world_has_places_for_the_music(key):
    p = made(key)
    at = p.stage(p.t0) - [0.0, 1.7, 0.0]
    assert at.shape == (N, 3) and np.isfinite(at).all()
    round_ = [math.degrees(math.remainder(math.atan2(v[0], v[2]) - p.front, math.tau)) for v in at]
    assert abs(round_[0]) < 12                                   # you go in facing the voice
    assert all(a < -25 for a in round_[1:5]) and all(a > 25 for a in round_[5:])         # left is left, right is right
    way = at / np.linalg.norm(at, axis=1, keepdims=True)
    apart = np.degrees(np.arccos(np.clip(way @ way.T, -1, 1))) + 180 * np.eye(N)
    assert apart.min() > 25                                      # and no two are in one spot
    assert (way[:, 1] > 0.75).sum() >= 2 and sum(abs(a) > 140 for a in round_) >= 2      # some above, some behind
    assert 0.05 < p.echo.level < 0.4
    for t in range(0, 200, 7):                                   # and nothing in it ever jumps
        a, b = (made_at(p, p.t0 + t + d) for d in (0.0, 0.02))
        cos = (a * b).sum(axis=1) / np.linalg.norm(a, axis=1) / np.linalg.norm(b, axis=1)
        assert np.degrees(np.arccos(np.clip(cos, -1, 1))).max() < 1.0


def made_at(p, t):
    if hasattr(p, "told"):
        p._swim(t, (), ())
    return p.stage(t) - [0.0, 1.7, 0.0]


def listening(front=0.0):
    w = world.World.__new__(world.World)
    out = []
    w.stage = types.SimpleNamespace(on=True, arm=lambda: None, set=lambda _x: None, behind=lambda: 0.05,
                                    aim=lambda ways, wet, room: out.append((np.array(ways), wet, room)))
    w.place = types.SimpleNamespace(front=front, stage=lambda _t: 500.0 * np.array(
        [(math.sin(front), 0, math.cos(front))] * N) + [0, 1.68, 0])
    w.parts = w._nod = None
    w.t, w.lamp, w.key = 0.0, 1.0, "x"
    from collections import deque
    w._beats = deque(maxlen=64)
    return w, out


def pose(yaw):
    a = math.radians(yaw)
    m = np.eye(4)
    m[:3, :3] = [[math.cos(a), 0, math.sin(a)], [0, 1, 0], [-math.sin(a), 0, math.cos(a)]]
    m[1, 3] = 1.68
    return m


@pytest.mark.parametrize("front", [0.0, 2.3])
def test_from_your_head_to_the_music(front):
    w, out = listening(front)
    w.room = world.into_world(pose(70), front)
    for turn in (0, 45, -120):                                   # degrees to the left, as steamvr counts
        w._nod = None
        w._listen(1.0, 0.01, 1.0, pose(70 + turn))
        way = out[-1][0][0]
        assert math.degrees(math.atan2(way[0], way[2])) == pytest.approx(turn, abs=0.5)
    # it's aimed at where your head will be
    w._nod, t = None, 2.0
    for i in range(4):
        w._listen(t, 0.007, 1.0, pose(70 + i * 1.4))
        t += 0.007
    way = out[-1][0][0]
    assert math.degrees(math.atan2(way[0], way[2])) == pytest.approx(4.2 + 200 * world.HEAR_S, abs=0.5)


def test_another_worlds_places_are_gone_to_not_jumped_to():
    w, out = listening()
    w.room = world.into_world(pose(0), 0.0)
    w._listen(0.0, 0.007, 1.0, pose(0))
    w.place = types.SimpleNamespace(front=0.0, stage=lambda _t: np.array([(500.0, 1.68, 0.0)] * N))
    angles = []
    for i in range(300):
        w._listen(0.007 * (i + 1), 0.007, 1.0, pose(0))
        way = out[-1][0][0]
        angles.append(math.degrees(math.atan2(way[0], way[2])))
    steps = np.diff([0.0] + angles)
    assert 0 <= steps.min() and steps.max() < 3 and angles[-1] > 88


def test_the_kicks_come_when_you_hear_them():
    w, _out = listening()
    got = [w._heard(i / 100, float(i == 20)) for i in range(60)]
    assert got.index(1.0) == 25
    w.stage.behind = lambda: 0.0
    assert w._heard(1.0, 0.7) == 0.7


# ---- the program ----

def test_the_program_says_its_ready_and_goes_when_we_do():
    rooms = {"a": asdict(space.Echo(level=0.2, low_s=0.5, mid_s=0.4, high_s=0.2, taps=((30, 0.5, 0.2, 3000),)))}
    k = subprocess.Popen([sys.executable, "-I", str(Path(stage.__file__).with_name("stage_run.py")), json.dumps(rooms)],
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        assert json.loads(k.stdout.readline())["ready"] is True
        k.stdin.write("this is not json\n" + json.dumps({"on": 1.0, "ways": [[0, 0, 1]] * N}) + "\n")
        k.stdin.close()
        assert k.wait(5) == 0
    finally:
        if k.poll() is None:
            k.kill()


def test_it_never_holds_up_the_headset():
    s = stage.Stage({})
    r, w = os.pipe()
    os.set_blocking(w, False)
    s.kid = types.SimpleNamespace(stdin=types.SimpleNamespace(fileno=lambda: w))
    sent = [s._tell(ways=[[0.123, 0.456, 0.789]] * N) for _ in range(3000)]      # nobody reads
    assert sent[0] and not sent[-1]
    os.close(r)
    assert s._tell(on=1.0) is False                                              # nobody's there
    os.close(w)


# ---- the cables ----

def graph(streams, links, ours=True):
    """a pw-dump. ``streams``: {name: node id}; every node n has ports n1
    (left) and n2 (right)."""
    d = []

    def node(i, name, cls, way):
        d.append({"id": i, "type": "PipeWire:Interface:Node", "info": {"props": {"node.name": name, "media.class": cls}}})
        for k, ch in ((1, "FL"), (2, "FR")):
            d.append({"id": i * 10 + k, "type": "PipeWire:Interface:Port", "info": {
                "direction": way, "props": {"node.id": i, "audio.channel": ch}}})
    node(50, "speakers", "Audio/Sink", "input")
    for name, i in streams.items():
        node(i, name, "Stream/Output/Audio", "output")
    if ours:
        node(60, stage.SINK, "Audio/Sink", "input")
        node(61, stage.IN, "Stream/Input/Audio", "input")
        node(62, stage.OUT, "Stream/Output/Audio", "output")
    for i, (a, b) in enumerate(links):
        d.append({"id": 900 + i, "type": "PipeWire:Interface:Link", "info": {"output-port-id": a, "input-port-id": b}})
    return d


def test_tide_is_plugged_into_both_and_pulled_from_the_rest():
    d = graph({"tide": 70, "game": 71, "tide-whoosh": 72}, [(701, 501), (702, 502), (711, 501), (721, 501)])
    ours, plug, pull = stage.plan(d, "tide")
    assert ours == {stage.SINK: 60, stage.IN: 61, stage.OUT: 62}
    assert set(plug) == {(701, 601), (702, 602), (701, 611), (702, 612)}
    assert set(pull) == {(701, 501), (702, 502)}
    # done, there's nothing left to do, and nothing of ours is ever pulled
    d = graph({"tide": 70}, [(701, 601), (702, 602), (701, 611), (702, 612)])
    assert stage.plan(d, "tide")[1:] == ([], [])


def test_whoever_listens_in_stays_plugged_in():
    """a recorder, or tide's own visualizer."""
    d = graph({"tide": 70}, [(701, 501), (702, 502), (701, 801), (702, 802)])
    d += [{"id": 80, "type": "PipeWire:Interface:Node", "info": {"props": {"node.name": "tide-visualizer", "media.class": "Stream/Input/Audio"}}}]
    d += [{"id": 800 + k, "type": "PipeWire:Interface:Port", "info": {"direction": "input", "props": {"node.id": 80, "audio.channel": ch}}}
          for k, ch in ((1, "FL"), (2, "FR"))]
    _ours, plug, pull = stage.plan(d, "tide")
    assert set(pull) == {(701, 501), (702, 502)} and len(plug) == 4


def test_another_songs_ports_arent_the_last_ones():
    """one song ended while you were under, the next one's ports had its
    numbers the other way round, and afterwards you heard it in one ear."""
    def dump(**serial):
        return [{"id": int(i[1:]), "type": "PipeWire:Interface:Port", "info": {"props": {"object.serial": s}}} for i, s in serial.items()]
    c = muffle.Cables()
    assert c.note(dump(p1=10, p2=11, p5=50, p6=51, p8=80, p9=81), [(1, 8), (2, 9)], [(1, 5), (2, 6)])
    assert c.home == [(1, 5), (2, 6)] and c.ours == [(1, 8), (2, 9)]
    assert not c.note(dump(p1=10, p2=11, p5=50, p6=51, p8=80, p9=81))
    # the next song: left is 2 now, and right is 1
    assert c.note(dump(p1=20, p2=21, p5=50, p6=51, p8=80, p9=81), [(2, 8), (1, 9)], [(2, 5), (1, 6)])
    assert set(c.home) == {(2, 5), (1, 6)} and set(c.ours) == {(2, 8), (1, 9)}
    assert "pw-link 1 5" not in c.undo() and "pw-link 2 5" in c.undo()
    # no answer is no reason to forget how it was
    assert not c.note([]) and len(c.home) == 2
    # it ended, and there's nothing to put back
    assert c.note(dump(p5=50, p6=51, p8=80, p9=81)) and not c.home and not c.ours


def test_before_our_side_is_there_nothing_is_touched():
    d = graph({"tide": 70}, [(701, 501), (702, 502)], ours=False)
    assert stage.plan(d, "tide") == ({}, [], [])
    d = graph({"tide": 70}, [])                                                  # paused, plugged in nowhere
    assert stage.plan(d, "tide")[1:] == ([], [])


class Guard:
    def __init__(self):
        self.lines, self.closed = [], False
        self.stdin = types.SimpleNamespace(write=self.lines.append, flush=lambda: None,
                                           close=lambda: setattr(self, "closed", True))

    def wait(self, _s):
        assert self.closed


def test_over_to_the_world_and_back(monkeypatch):
    s = stage.Stage({})
    s.kid = object()
    s.ready.set()
    g, told, cabled = Guard(), [], []
    tide = [(701, 501), (702, 502)]

    def start():
        s.guard, s.node, s._vol = g, 60, 1.0
    monkeypatch.setattr(s, "_start", start)
    monkeypatch.setattr(s, "_tell", lambda **w: told.append(w) or True)
    monkeypatch.setattr(s, "_dump", lambda: graph({"tide": 70}, tide))
    monkeypatch.setattr(s, "_cables", lambda: "same")

    def cable(a, b, pull=False):
        cabled.append((a, b, pull))
        (tide.remove if pull else tide.append)((a, b))
    monkeypatch.setattr(s, "_cable", cable)
    monkeypatch.setattr(stage, "STEP_S", 0.0)

    def until(what):
        import time
        end = time.monotonic() + 5
        while not what():
            assert time.monotonic() < end
            time.sleep(0.005)
    s.arm()
    until(lambda: len(cabled) == 6)
    assert [c for c in cabled if not c[2]] == cabled[:4]                         # the new ones go in first
    undo = next(i for i, line in enumerate(g.lines) if line.startswith("@ "))
    assert "pw-link 701 501" in g.lines[undo] and "pw-link 702 502" in g.lines[undo]
    # ours come out, and a moment goes by, before our sink does: a sink that goes pauses whoever is plugged into it
    assert g.lines[undo].index("pw-link 702 502") < g.lines[undo].index("pw-link -d 701 601") < g.lines[undo].index("sleep")
    s.set(0.1)
    assert s.behind() == 0.0 and s._vol == 1.0
    s.set(0.5)
    until(lambda: s._vol == 0.0)
    assert s.behind() == stage.LATE_S
    vols = [float(line.split("Mult\" ")[1].split()[0]) for line in g.lines if "Mult" in line]
    assert max(abs(b - a) for a, b in zip([1.0] + vols, vols)) <= stage.STEP + 1e-6
    s.aim([[0, 0, 1]] * N, 1.0, "pool")
    assert told[-1]["out"] == 1.0 and told[-1]["room"] == "pool" and 0 < told[-1]["on"] < 1
    s.set(0.18)
    assert s.over                                                                # not to and fro at one spot
    s.set(0.05)
    until(lambda: s._vol == 1.0)
    s.rest()
    until(lambda: s.guard is None)
    assert g.closed and told[-1] == {"stop": 1}
    # its program dies while you're in there: you hear tide
    g.closed = False
    s.arm()
    until(lambda: s.guard is not None)
    s.set(0.9)
    until(lambda: s._vol == 0.0)
    s.ready.clear()
    s._poke()
    until(lambda: s.guard is None)
    assert s._vol == 1.0 and not s.on and s.behind() == 0.0
    s.kid = None
    s.close()


def test_the_credit_is_there():
    assert "KEMAR" in (Path(space.__file__).parent / "sound" / "README.md").read_text()
