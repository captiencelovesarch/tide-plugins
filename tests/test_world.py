"""the world in the headset (steamvr/world.py) and the sound going under
(steamvr/muffle.py), against made-up hardware: no steamvr, no gpu, no
sound server."""
import math
import types

import numpy as np
import pytest

from steamvr import geometry as geo
from steamvr import muffle, under, world
from steamvr.space import Echo

HZ = 144.0


def pose(x=0.0, y=1.68, z=0.0, yaw=0.0):
    c, s = math.cos(yaw), math.sin(yaw)
    m = np.eye(4)
    m[:3, :3] = [[c, 0, s], [0, 1, 0], [-s, 0, c]]
    m[:3, 3] = (x, y, z)
    return m


# ---- where it is ----

@pytest.mark.parametrize("yaw", [0.0, 0.7, -2.4, math.pi])
def test_the_world_is_round_you_and_its_front_is_yours(yaw):
    head = pose(1.3, 1.7, -0.6, yaw)
    room = world.into_world(head, 2.3)
    assert np.allclose(room @ head[:, 3], [0, 1.7, 0, 1])
    ahead = room[:3, :3] @ -head[:3, 2]
    assert np.allclose(ahead, [math.sin(2.3), 0, math.cos(2.3)], atol=1e-9)
    # a metre stays a metre and up stays up
    assert np.allclose(room[:3, :3] @ room[:3, :3].T, np.eye(3)) and np.allclose(room[:3, 1], [0, 1, 0])


def test_looking_straight_down_still_has_a_front():
    head = pose()
    head[:3, :3] = [[1, 0, 0], [0, 0, 1], [0, -1, 0]]
    assert np.isfinite(world.into_world(head)).all()


def test_walls_come_up_as_you_near_them():
    a, b = np.array([1.0, -1.0]), np.array([1.0, 1.0])
    at = [world.closeness(np.array([x, 0.0]), a, b) for x in (0.0, 0.6, 0.7, 0.9)]
    assert at[0] == 0.0 and at[3] == 1.0 and at == sorted(at)
    assert world.closeness(np.array([1.0, 4.0]), a, b) == 0.0          # past its end


def test_any_cover_gives_colours_you_can_see():
    for a, b in (((0, 0, 0), (0, 0, 0)), ((1, 1, 1), (.5, .5, .5)), ((.3, .02, .02), (.02, .02, .3))):
        p = np.array(world.palette(a, b))
        assert p.shape == (3, 3) and (p >= 0).all() and (p <= 1.01).all() and p[0].max() > 0.7


# ---- what's in view ----

INDEX = (-1.39, 1.05, -1.11, 1.11), (-1.05, 1.39, -1.11, 1.11)


def eye_at(i):
    a = math.radians(5 if i == 0 else -5)
    m = pose(-.032 if i == 0 else .032, 0.0, -.015)
    m[:3, :3] = [[math.cos(a), 0, math.sin(a)], [0, 1, 0], [-math.sin(a), 0, math.cos(a)]]
    return m


def tilted(yaw, pitch, x=0.0, z=0.0, y=1.68):
    m = pose(x, y, z, yaw)
    c, s = math.cos(pitch), math.sin(pitch)
    m[:3, :3] = m[:3, :3] @ np.array([[1, 0, 0], [0, c, -s], [0, s, c]])
    return m


def test_the_floor_lies_on_the_floor_the_right_way_round():
    """a spot of the world's floor is at that spot of the overlay: not
    mirrored, not turned, facing up."""
    for head in (pose(), pose(1.3, 1.7, -0.6, 2.1)):
        room = world.into_world(head)
        at = world.lying(room)
        assert np.linalg.det(at[:3, :3]) == pytest.approx(1.0) and np.allclose(at[:3, 2], [0, 1, 0])
        for x, z in ((0, 0), (1, 0), (0, 1), (-2, 3.5)):
            there = at @ np.array([x, z, 0.0, 1.0])            # right and up on the overlay
            assert there[1] == pytest.approx(0.0)
            assert np.allclose(room @ there, [x, 0, z, 1])


def test_the_walls_close_round_you():
    """whichever way you look there's a wall, and at its edge the next."""
    for d in np.random.default_rng(1).normal(size=(500, 3)):
        hits = 0
        for f in world.FACES:
            q = f.T @ d
            hits += q[2] < 0 and max(abs(q[0]), abs(q[1])) <= -q[2] * world.LAP
        assert hits >= 1
    assert world.FAR_M * world.LAP * math.sqrt(3) < 1000              # steamvr draws no further
    assert math.degrees(0.07 / world.FAR_M) * 60 < 1.5                # and both eyes see it the same


@pytest.mark.parametrize("pitch", [-1.3, -0.5, 0.0, 0.6])
def test_all_you_see_is_drawn_and_little_else(pitch):
    w = types.SimpleNamespace(eyes=[{"raw": INDEX[i], "offset": eye_at(i)} for i in (0, 1)])
    total = []
    for yaw in np.linspace(0, 2 * math.pi, 9):
        head = tilted(yaw, pitch, .2, -.3)
        room = world.into_world(pose())
        dirs = world.World._views(w, head, np.zeros(3), 0.05)
        walls = world.sees(dirs, world.FACES, 1000)
        total.append(sum((p[2] - p[0]) * (p[3] - p[1]) for p in walls if p) / 1e6)
        eye = (room @ head[:, 3])[:3]
        rounds = [world.treads(dirs @ room[:3, :3].T, eye, size, 1000) for size, _px, _fades, _out in world.ROUNDS]
        for i in (0, 1):
            for x in np.linspace(*INDEX[i][:2], 15):
                for y in np.linspace(*INDEX[i][2:], 15):
                    d = head[:3, :3] @ eye_at(i)[:3, :3] @ np.array([x, y, -1.0])
                    for f, part in zip(world.FACES, walls):
                        q = f.T @ d
                        uv = q[:2] / max(-q[2], 1e-9) / world.LAP
                        if q[2] < -0.06 and np.abs(uv).max() < 1:
                            u, v = (uv + 1) * 500
                            assert part and part[0] <= u <= part[2] and part[1] <= v <= part[3]
                    d = room[:3, :3] @ d
                    if d[1] < -0.02 * np.linalg.norm(d):
                        p = eye[[0, 2]] + d[[0, 2]] * eye[1] / -d[1]
                        for (size, _px, _fades, _out), part in zip(world.ROUNDS, rounds):
                            if np.abs(p).max() < size / 2:
                                u, v = (p / size + 0.5) * 1000
                                assert part and part[0] - 1 <= u <= part[2] + 1 and part[1] - 1 <= v <= part[3] + 1
    assert max(total) < 4.6                                            # of six


def test_where_your_head_is_going_is_drawn_too():
    w = types.SimpleNamespace(eyes=[{"raw": INDEX[i], "offset": eye_at(i)} for i in (0, 1)], _was=None)
    speed = math.radians(300)
    world.World._turning(w, 0.0, tilted(0.0, -0.1))
    turning = world.World._turning(w, 0.01, tilted(speed * 0.01, -0.1))
    assert turning[1] == pytest.approx(speed, rel=0.01)
    now = tilted(speed * 0.01, -0.1)
    then = tilted(speed * 0.06, -0.1)
    parts = world.sees(world.World._views(w, now, turning, 0.05), world.FACES, 1000)
    for part, want in zip(parts, world.sees(grid_of(then), world.FACES, 1000)):
        if want:
            assert part and part[0] <= want[0] + 1 and part[2] >= want[2] - 1


def grid_of(head):
    return np.concatenate([world.grid(INDEX[i], 0.0) @ (head[:3, :3] @ eye_at(i)[:3, :3]).T for i in (0, 1)])


def test_nothing_of_the_floor_is_drawn_looking_up():
    dirs = grid_of(tilted(0.0, 1.4))
    assert dirs[:, 1].min() > 0 and world.treads(dirs, np.array([0, 1.7, 0]), 10.0, 100) is None


# ---- a session ----

class North:
    """draws nothing, remembers what it was asked."""
    runs, glints = (8.5, 1.5, 57.0), False
    key, front, t0 = "north", 2.3, 160.0
    cube, glassy, slabs, clear, level = True, True, (), False, 0.0
    cover, dim = staticmethod(under.cover), staticmethod(under.dim)
    made = "slab"
    echo = Echo()

    def __init__(self, *_a):
        self.left, self.seen, self.walls, self.floors, self.let_go = 3, [], [], [], False

    def warm(self, _t):
        self.left -= 1
        return self.left <= 0

    def step(self, _t):
        pass

    def begin(self, **kw):
        self.seen.append(kw)

    def wall(self, _pic, px, **kw):
        self.walls.append((len(self.seen), px, kw))

    def floor(self, _pic, px, **kw):
        self.floors.append((len(self.seen), px, kw))

    def end(self):
        pass

    def release(self):
        self.let_go = True

    def now_at(self, s):
        return s


class Sea(North):
    key, front, t0 = "totality", 0.0, 12.0


class Hole(North):
    key, front, t0 = "horizon", 0.0, 12.0


class Ov:
    def __init__(self):
        self.log, self.dash = [], False

    def isDashboardVisible(self):
        return self.dash

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return lambda *a: self.log.append((name, a))

    def alphas(self, h):
        return [a[1] for n, a in self.log if n == "setOverlayAlpha" and a[0] == h]


@pytest.fixture
def rig(monkeypatch):
    vr = types.SimpleNamespace(
        Eye_Left=0, Eye_Right=1, TextureType_OpenGL=1, ColorSpace_Gamma=1, TrackingUniverseStanding=1,
        TrackedControllerRole_LeftHand=1, TrackedControllerRole_RightHand=2,
        k_unTrackedDeviceIndex_Hmd=0, k_EDeviceActivityLevel_Standby=3, k_EDeviceActivityLevel_Idle_Timeout=2,
        Texture_t=types.SimpleNamespace, HmdMatrix34_t=lambda: types.SimpleNamespace(m=np.zeros((3, 4))))
    monkeypatch.setitem(__import__("sys").modules, "openvr", vr)
    system = types.SimpleNamespace(level=1, theirs=False, getTrackedDeviceActivityLevel=lambda _i: system.level,
                                   isSteamVRDrawingControllers=lambda: system.theirs,
                                   getTrackedDeviceIndexForControllerRole=lambda r: r)
    gl = types.SimpleNamespace(surface=None, ctx=types.SimpleNamespace(
        makeCurrent=lambda _s: True, doneCurrent=lambda: None,
        functions=lambda: types.SimpleNamespace(glFlush=lambda: None)))
    ov = Ov()
    w = world.World(ov, system, gl, HZ, types.SimpleNamespace(update=lambda *_a: None))
    w.sound = types.SimpleNamespace(log=[], arm=lambda: w.sound.log.append("arm"),
                                    set=lambda v: w.sound.log.append(v),
                                    rest=lambda: w.sound.log.append("rest"), close=lambda: None)

    w.whoosh = types.SimpleNamespace(log=[], set=lambda *a: w.whoosh.log.append(a), warm=lambda: None, close=lambda: None)

    def make():
        w.place, w.px = North(), 100
        w.eyes = [{"raw": INDEX[i], "offset": eye_at(i)} for i in (0, 1)]
        w.far = [{"h": 1 + i, "px": 100, "pic": None} for i in range(6)]
        w.floors = [{"h": 11 + i, "px": 100, "pic": None, "size": size,
                     "ring": (*((-1.0, 0.0) if i == 0 else world.ROUNDS[i - 1][2:]), fades, out)}
                    for i, (size, _px, fades, out) in enumerate(world.ROUNDS)]
        w.beans, w.shade = [21, 22], 30
    w._make = make
    w._picture = lambda o: o.update(pic=types.SimpleNamespace(texture=lambda: 70 + o["h"]))
    w._fenced = lambda: None
    w.slabs = []
    monkeypatch.setattr(world, "PLACES", {p.key: p for p in (North, Sea, Hole)})
    r = types.SimpleNamespace(w=w, ov=ov, system=system, head=pose(), t=0.0)
    w._head = lambda _soon: r.head

    def step(seconds, y, curl):
        n = int(seconds * HZ)
        for i in range(n):
            h = y(i / n) if callable(y) else y
            w.tick(r.t, r.head, {"left": pose(-.2, h, -.3), "right": pose(.2, h, -.3)},
                   {"left": under.Grip(curl, curl), "right": under.Grip(curl, curl)}, 0.3, True, lambda *_a: None)
            r.t += 1 / HZ
    r.step = step
    return r


def go_in(r):
    r.step(1.5, 0.95, 0.0)
    r.step(0.3, 0.95, 1.0)
    r.step(1.2, lambda t: 0.95 + 0.85 * t, 1.0)
    r.step(2.0, 1.4, 0.0)


def test_nothing_is_drawn_or_shown_until_you_pull(rig):
    rig.step(3.0, 1.2, 0.0)
    assert rig.w.ready and not rig.w.active and not rig.w.place.seen and not rig.ov.log
    assert rig.w.sound.log == []


def test_it_has_its_picture_before_it_shows(rig):
    go_in(rig)
    names = [n for n, _a in rig.ov.log]
    first = names.index("showOverlay")
    assert names[:first] == ["setOverlayTransformAbsolute"] * 10 + ["setOverlayTexture"] * 10
    assert rig.w.pull.inside and rig.w.place.seen[-1]["cover"] == 1.0


def test_the_menus_button_puts_it_in_place_too(rig):
    """it's the pull that used to. with the button as the first way in, the
    ice stood upright before you and there was no sky."""
    def placed():
        return [a[0] for n, a in rig.ov.log if n == "setOverlayTransformAbsolute"]
    rig.step(2.0, 1.2, 1.0)
    rig.w.toggle()
    rig.step(3.0, 1.2, 1.0)
    everything = [o["h"] for o in rig.w.far + rig.w.floors]
    names = [n for n, _a in rig.ov.log]
    assert rig.w.pull.inside and placed() == everything
    assert names.index("showOverlay") > names.index("setOverlayTexture") > names.index("setOverlayTransformAbsolute")
    assert not np.allclose(rig.w.room, np.eye(4))
    # out, a step aside, and in again: round where you are now
    before = rig.w.room.copy()
    rig.w.toggle()
    rig.step(3.0, 1.2, 1.0)
    assert rig.w.pull.gone
    rig.head = pose(0.7, 1.6, -0.4, 1.9)
    rig.w.toggle()
    rig.step(3.0, 1.2, 1.0)
    assert placed() == everything * 2 and not np.allclose(rig.w.room, before)
    # turning back half way out doesn't move it: it's in view
    rig.w.toggle()
    rig.step(0.5, 1.2, 1.0)
    rig.w.toggle()
    rig.step(2.0, 1.2, 1.0)
    assert rig.w.pull.inside and placed() == everything * 2


def test_what_is_drawn_never_jumps(rig):
    go_in(rig)
    rig.step(0.3, 1.6, 0.0)
    rig.step(0.3, 1.6, 1.0)
    rig.step(1.0, lambda t: 1.6 - 0.8 * t, 1.0)
    rig.step(3.0, 1.0, 0.0)
    left = rig.w.place.seen
    for key, most in (("cover", 0.06), ("edge", 0.4), ("energy", 0.02), ("glass", 0.65)):
        steps = [abs(b[key] - a[key]) for a, b in zip(left, left[1:])]
        assert max(steps) < most, (key, max(steps))
    colors = [np.abs(np.subtract(b["colors"], a["colors"])).max() for a, b in zip(left, left[1:])]
    assert max(colors) < 0.02
    assert rig.w.pull.gone and not rig.w.shown
    assert rig.w.sound.log[0] == "arm" and rig.w.sound.log[-1] == "rest"
    heard = [v for v in rig.w.sound.log if not isinstance(v, str)]
    assert max(abs(b - a) for a, b in zip(heard, heard[1:])) < 0.08 and max(heard) == 1.0


def test_the_ice_is_solid_while_the_wave_is_open(rig):
    """it's glass over the mirrored sky once shut. with the wave open you'd
    see the edge twice, at two depths."""
    go_in(rig)
    rig.step(0.3, 1.6, 0.0)
    rig.step(0.3, 1.6, 1.0)
    rig.step(1.0, lambda t: 1.6 - 0.8 * t, 1.0)
    rig.step(2.0, 1.0, 0.0)
    assert max(k["glass"] for k in rig.w.place.seen) == 1.0
    assert all(k["glass"] == 0.0 for k in rig.w.place.seen if k["cover"] < 0.96)


def test_the_room_never_moves(rig):
    """a wall that moved could be shown with its old picture: turning your
    head was choppy."""
    go_in(rig)
    for i in range(90):
        rig.head = pose(yaw=i * 0.02)
        rig.step(1.01 / HZ, 1.2, 0.0)
    assert [n for n, _a in rig.ov.log].count("setOverlayTransformAbsolute") == 10


def test_one_picture_for_both_eyes(rig):
    """with one each, they disagreed while your head turned and you felt
    cross-eyed. nothing may be drawn for an eye."""
    go_in(rig)
    n = rig.w.place
    # the walls are drawn from where they were hung, whatever your head does since
    assert len({tuple(np.round(k["eye"], 9)) for _i, _px, k in n.walls}) == 1
    # and each frame's floor from one place between your eyes
    by: dict = {}
    for i, _px, k in n.floors:
        by.setdefault(i, set()).add(tuple(np.round(k["eye"], 9)))
    assert all(len(v) == 1 for v in by.values())


def test_everything_gets_its_turn_wherever_you_look(rig):
    go_in(rig)
    n = rig.w.place
    n.walls.clear()
    n.floors.clear()
    rig.step(1.6, 1.2, 0.0)
    whole = (0, 0, 100, 100)
    assert len({tuple(np.round(k["look"], 3).ravel()) for _i, _px, k in n.walls if k["see"] == whole}) == 6
    assert {k["size"] for _i, _px, k in n.floors if k["see"] == whole} == {r[0] for r in world.ROUNDS}


def test_our_hands_go_while_steamvr_shows_its_own(rig):
    go_in(rig)
    assert rig.w.beans[0] in rig.w._visible and rig.ov.alphas(21)[-1] > 0.95
    rig.system.theirs = True
    rig.step(1.0, 1.2, 0.0)
    assert rig.w.beans[0] not in rig.w._visible
    assert max(abs(b - a) for a, b in zip([0.0] + rig.ov.alphas(21), rig.ov.alphas(21))) < 0.1


def test_the_game_darkens_and_comes_back(rig):
    go_in(rig)
    alphas = rig.ov.alphas(30)
    assert max(abs(b - a) for a, b in zip([0.0] + alphas, alphas)) < 0.03 and max(alphas) > 0.3
    assert not rig.w.shaded                         # closed: nothing left to darken


def test_a_settled_world_is_drawn_a_part_at_a_time(rig):
    go_in(rig)
    n = rig.w.place
    n.walls.clear()
    n.floors.clear()
    rig.step(1.0, 1.2, 0.0)
    walls, floors = {i for i, _px, _k in n.walls}, {i for i, _px, _k in n.floors}
    assert len(walls) == pytest.approx(HZ / 4, abs=2) and not walls & floors        # (nothing's running over it)


def kicking(r, every=0.5):
    """kicks that keep coming, and the pictures there are of each round of the
    floor: {round: [(when you see it, the kicks then)]}"""
    last = [-9.0]

    def hit(now, _pulse):
        if now - last[0] >= every - 1e-9:
            last[0] = now
            return "full"
    r.w.feel.kicks = types.SimpleNamespace(update=hit)
    n = r.w.place
    r.step(4.0, 1.2, 0.0)
    n.floors.clear()
    n.seen.clear()
    r.step(2.0, 1.2, 0.0)
    sizes = [size for size, *_ in world.ROUNDS]
    out = {i: [] for i in range(4)}
    for i, _px, k in n.floors:
        out[sizes.index(k["size"])].append(n.seen[i - 1])
    return out


@pytest.mark.parametrize("hz", [144.0, 90.0])
def test_a_ripple_never_goes_in_steps(rig, hz):
    """it rolls out at 8.5 m a second, and its floor had 36 pictures a second
    near you and 18 further off: "choppy ripples" (2026-12-07)."""
    go_in(rig)
    rig.w.hz = hz
    for i, pics in kicking(rig).items():
        t = [p["t"] for p in pics]
        # while one is on it. (the nearest is crossed in a moment, and then it can wait)
        steps = [(b["t"] - a["t"]) * 8.5 for a, b in zip(pics, pics[1:])
                 if i or any(0.0 < k * 8.5 < 2.0 for k in a["kicks"])]
        # a ring is 1.2 m from crest to crest
        assert max(steps) < (0.13 if i < 3 else 0.25), (i, max(steps))
        assert len(t) > 60


def test_with_no_kicks_its_as_little_work_as_ever(rig):
    go_in(rig)
    n = rig.w.place
    rig.step(8.0, 1.2, 0.0)
    n.floors.clear()
    rig.step(1.0, 1.2, 0.0)
    assert len(n.floors) < 1.01 * HZ * 6 / 8 + 4


def test_on_water_every_frame_has_its_own_picture(rig):
    """what it mirrors is as thin as a pixel: at 72 a second you still saw steps."""
    go_in(rig)
    rig.w.place.glints = True
    pics = kicking(rig)
    assert all(len(pics[i]) >= 2.0 * HZ - 2 for i in (1, 2)) and len(pics[3]) >= HZ - 2


def test_a_computer_that_cant_keep_up_gets_fewer_pictures(rig):
    go_in(rig)
    much = {i: len(p) for i, p in kicking(rig).items()}
    rig.w.slow, rig.w._rest = 1, 1e9
    few = {i: len(p) for i, p in kicking(rig).items()}
    assert all(few[i] < 0.55 * much[i] for i in (1, 2)) and all(v > 30 for v in few.values())
    # and it's how long a settled one takes that counts. it's tried again, less and less often
    rig.w.slow, rig.w._rest, waits = 0, 0.0, []
    for _ in range(3):
        rig.w.calm_ms = 1000.0
        rig.step(0.02, 1.2, 0.0)
        assert rig.w.slow == 1
        waits.append(rig.w._rest - rig.t)
        rig.step(waits[-1] + 0.1, 1.2, 0.0)
        assert rig.w.slow == 0
    assert 15 < waits[0] < 0.6 * waits[1] < 0.4 * waits[2]


def test_a_heavy_world_isnt_the_next_ones_fault(rig):
    go_in(rig)
    w = rig.w
    w.slow, w._rest = 2, 1e9
    w.choose("totality")
    rig.step(4.0, 1.2, 0.0)
    assert w.key == "totality" and w.slow == 0
    w.choose("north")
    rig.step(4.0, 1.2, 0.0)
    assert w.key == "north" and w.slow == 2


def test_how_it_went_is_in_the_log(rig):
    go_in(rig)
    rig.step(4.0, 1.2, 0.0)
    assert not rig.w.report
    rig.w.toggle()
    rig.step(2.0, 1.2, 0.0)
    assert rig.w.report.startswith("north: ") and "late" in rig.w.report


def test_while_the_wave_moves_the_floor_goes_with_the_walls(rig):
    """a frame apart, its edge was cut off along the horizon."""
    rig.step(1.5, 0.95, 0.0)
    rig.step(0.3, 0.95, 1.0)
    rig.step(0.8, lambda t: 0.95 + 0.85 * t, 1.0)
    n = rig.w.place
    assert 0.2 < rig.w.pull.x < 0.95
    for i in range(len(n.seen) - 40, len(n.seen)):
        assert any(k == i for k, _px, _k in n.walls)
        assert {kw["size"] for k, _px, kw in n.floors if k == i} >= {world.ROUNDS[1][0], world.ROUNDS[2][0]}


def test_what_is_drawn_first_is_furthest_off():
    """steamvr hides an overlay wherever one drawn before it is nearer. the
    card that darkens the game was, and all anyone saw of the wave was a
    strip of floor, until the world snapped in."""
    corner = world.FAR_M * world.LAP * math.sqrt(3)
    assert corner * 1.2 < world.SHADE_M < 1000                     # behind the walls, and steamvr still draws it
    assert world.ROUNDS[-1][0] / 2 * math.sqrt(2) < world.FAR_M    # the floor before the walls
    # finer rounds are drawn later, so they lie higher: enough to tell apart
    # where they meet, even in 16 bits
    for (_s, _p, _f, out), low, high in zip(world.ROUNDS, world.LIFT_M[1:], world.LIFT_M):
        away = math.hypot(out, 1.7)
        assert high > low and (high - low) * away / 1.7 > away ** 2 / (0.1 * 65536)
    assert max(world.LIFT_M) < 0.05


def test_rounds_of_the_floor_share_the_band_they_meet_in():
    """handing over at a line showed as a circle round you."""
    for (size, _px, fades, out), (_s2, _p2, _f2, _o2) in zip(world.ROUNDS, world.ROUNDS[1:]):
        assert out - fades > 0.25 * out and out * 2 < size
    assert all(a[3] < b[2] for a, b in zip(world.ROUNDS, world.ROUNDS[1:]))        # never three at once


def test_the_play_areas_walls_follow_steamvrs_own_setting(rig):
    vr, style = rig.w.vr, [4]
    vr.k_pch_CollisionBounds_Section = "collisionBounds"
    vr.k_pch_CollisionBounds_Style_Int32, vr.k_pch_CollisionBounds_FadeDistance_Float = "style", "fade"
    vr.COLLISION_BOUNDS_STYLE_NONE = 4
    vr.VRSettings = lambda: types.SimpleNamespace(getInt32=lambda *_a: style[0], getFloat=lambda *_a: 0.4)
    corners = [types.SimpleNamespace(v=(x, 0.0, z)) for x, z in ((-1.5, -1), (1.5, -1), (1.5, 1), (-1.5, 1))]
    vr.VRChaperone = lambda: types.SimpleNamespace(getPlayAreaRect=lambda: (True, types.SimpleNamespace(vCorners=corners)))
    rig.w._overlay = lambda *_a: object()
    rig.w._image = lambda *_a: None
    world.World._fenced(rig.w)
    assert rig.w.fence == []                                   # off there, off here
    style[0] = 0
    world.World._fenced(rig.w)
    assert len(rig.w.fence) == 4 and rig.w.fade_m == 0.4
    # in the middle of a 3 by 2 m room, none of them is near
    assert all(world.closeness(np.zeros(2), a, b, rig.w.fade_m) == 0.0 for _h, a, b in rig.w.fence)


# ---- from one world to another ----

def test_under_the_lights_go_down_on_one_and_up_on_the_other(rig):
    go_in(rig)
    old = rig.w.place
    moved = len([1 for n, _a in rig.ov.log if n == "setOverlayTransformAbsolute"])
    rig.head = pose(0.4, 1.6, -0.3, 1.2)
    rig.w.choose("totality")
    rig.step(3.0, 1.2, 0.0)
    new = rig.w.place
    assert new.key == rig.w.key == "totality" and old.let_go and rig.w.pull.inside and rig.w.shown
    lamps = [k["lamp"] for k in old.seen] + [k["lamp"] for k in new.seen]
    assert max(abs(b - a) for a, b in zip(lamps, lamps[1:])) < 0.06
    assert old.seen[-1]["lamp"] == 0.0 and new.seen[0]["lamp"] < 0.01 and new.seen[-1]["lamp"] == 1.0
    # the last of the old one: everything, black, also what's behind you
    black = [i + 1 for i, k in enumerate(old.seen) if k["lamp"] == 0.0]
    assert len([1 for i, _px, k in old.walls if i in black and k["see"] == (0, 0, 100, 100)]) >= 6
    # and the new one is round you, the way you face now
    after = [a for n, a in rig.ov.log if n == "setOverlayTransformAbsolute"]
    assert len(after) == moved + 10
    ahead = rig.w.room[:3, :3] @ -rig.head[:3, 2]
    assert np.allclose(ahead, [0, 0, 1], atol=1e-9)


def test_changing_your_mind(rig):
    go_in(rig)
    rig.w.choose("horizon")
    rig.step(0.35, 1.2, 0.0)
    assert rig.w.key == "north" and rig.w.lamp < 1.0
    rig.w.choose("north")
    rig.step(1.5, 1.2, 0.0)
    assert rig.w.key == "north" and rig.w.lamp == 1.0 and rig.w.coming is None and not rig.w.place.let_go


def test_a_world_you_chose_and_went_to_at_once(rig):
    """it isn't there yet. you don't go to the old one instead."""
    rig.step(1.5, 1.2, 0.0)
    rig.w.choose("horizon")
    rig.w.toggle()
    old = rig.w.place
    rig.step(3.0, 1.2, 0.0)
    assert rig.w.pull.inside and rig.w.key == "horizon" and not old.seen
    assert all(k["lamp"] == 1.0 for k in rig.w.place.seen)


def test_out_of_sight_it_just_changes(rig):
    rig.step(1.5, 1.2, 0.0)
    rig.w.choose("totality")
    rig.step(1.0, 1.2, 0.0)
    assert rig.w.key == "totality" and not rig.w.active and rig.w.lamp == 1.0
    rig.w.choose("no such place")
    rig.step(1.0, 1.2, 0.0)
    assert rig.w.key == "totality"


def test_every_world_has_what_it_needs():
    """a shader that says all the kit asks for, a picture and a line for the
    menu, and its place in the settings."""
    import tomllib
    from pathlib import Path
    from steamvr import atlas, place, places
    here = Path(place.__file__).parent
    manifest = tomllib.loads((here / "plugin.toml").read_text())
    (setting,) = [s for s in manifest["setting"] if s["key"] == "under_world"]
    assert [k for k, _label in setting["choices"]] == list(places.PLACES) and setting["default"] in places.PLACES
    for key, cls in places.PLACES.items():
        text = (here / "worlds" / f"{key}.glsl").read_text()
        for must in ("HOLD", "GAIN", "LEVEL", "SOLID=" + ("true" if cls.slabs and cls.made == "slab" else "false"), "bool open(", "vec3 above(",
                     "vec3 low(", "vec4 surface(", "vec3 mirrored(", "float gone(",
                     # the way it takes over
                     "const float REACH=", "float soft(", "float wave(", "void lip("):
            assert must in text, (key, must)
        assert not cls.slabs or ("vec4 solid(" if cls.made == "slab" else "vec4 glow(") in text
        assert (here / "worlds" / f"{key}.jpg").stat().st_size > 10_000
        assert key in atlas.ABOUT and dict(setting["choices"])[key] == cls.label


def test_every_world_has_a_way_of_its_own_to_take_over():
    from pathlib import Path
    from steamvr import place, places
    told = {}
    for key, cls in places.PLACES.items():
        text = (Path(place.__file__).parent / "worlds" / f"{key}.glsl").read_text()
        told[key] = text[text.index("float wave("):text.index("void lip(")]
        # it starts at nothing and ends closed, and on the way there's no going back and no jump: you pull it
        assert cls.cover(0.0) == 0.0 and cls.cover(1.0) == 1.0, key
        at = [cls.cover(i / 500) for i in range(501)]
        steps = [b - a for a, b in zip(at, at[1:])]
        assert min(steps) >= 0.0 and max(steps) < 0.012, (key, max(steps))
        dark = [cls.dim(i / 200) for i in range(201)]
        assert dark[0] == 0.0 and max(dark) < 0.7 and max(abs(b - a) for a, b in zip(dark, dark[1:])) < 0.02, key
    assert len(set(told.values())) == len(places.PLACES)


# ---- solid things ----

def hall():
    from steamvr.places import Concrete
    return Concrete.slabs


def test_a_slab_stands_where_it_says_facing_you():
    for head in (pose(), pose(1.3, 1.7, -0.6, 2.1)):
        room = world.into_world(head)
        for s in hall():
            m = world.standing(room, s)
            assert np.linalg.det(m[:3, :3]) == pytest.approx(1.0)                    # not mirrored
            w, h = np.linalg.norm(s.u), np.linalg.norm(s.v)
            for x, y in ((0, 0), (1, 0), (0, 1), (0.3, 0.8)):                        # right and up on the overlay
                there = room @ m @ np.array([(x - 0.5) * w, (y - 0.5) * h, 0.0, 1.0])
                assert np.allclose(there[:3], np.array(s.org) + x * np.array(s.u) + y * np.array(s.v))
            # you stand in the middle of the hall: you see the front of every one
            assert (np.array([0, 1.7, 0]) - np.array(s.org)) @ s.front > 0, s.key
            assert np.allclose((room[:3, :3] @ m[:3, 2]), s.front)


def test_the_hall_is_closed_and_near_things_are_drawn_last():
    eye = np.array([0.0, 1.7, 0.0])

    def hits(d):
        out = []
        for s in hall():
            org, u, v = (np.array(x, float) for x in (s.org, s.u, s.v))
            t = float((org - eye) @ s.front) / float(d @ s.front) if abs(d @ s.front) > 1e-9 else -1
            if t > 0:
                p = eye + d * t - org
                if 0 <= p @ u / (u @ u) <= 1 and 0 <= p @ v / (v @ v) <= 1:
                    out.append((t, s))
        return sorted(out, key=lambda q: -q[0])
    for d in np.random.default_rng(4).normal(size=(1500, 3)):
        d /= np.linalg.norm(d)
        got = hits(d)
        floor = -eye[1] / d[1] if d[1] < 0 else 1e9
        assert got or floor < 60
        if got and got[-1][0] < floor:
            # from far to near the order never goes down: steamvr lets nothing
            # show that comes later and is further off
            orders = [s.order for _t, s in got]
            assert orders == sorted(orders), [(round(t, 1), s.key, s.order) for t, s in got]
    assert max(s.order for s in hall()) < world.FENCE_ORDER and len(hall()) < 40


def test_pool_rooms_stand_round_you_and_the_water_covers_whats_in_it():
    from steamvr.places import Pool
    eye = np.array([0.0, 1.7, 0.0])
    for s in Pool.slabs:
        assert (eye - np.array(s.org)) @ s.front > 0, s.key
        top = s.org[1] + max(0.0, s.u[1]) + max(0.0, s.v[1])
        # the water is drawn with orders 2 to 5 and you see through it: what's in it has to be there by then
        assert (s.order < 2) == (top < Pool.level + 0.1), (s.key, top, s.order)
    assert max(s.order for s in Pool.slabs) < world.FENCE_ORDER and len(Pool.slabs) < 40
    # however you look, something stands there
    for d in np.random.default_rng(5).normal(size=(1500, 3)):
        d /= np.linalg.norm(d)
        for s in Pool.slabs:
            org, u, v = (np.array(x, float) for x in (s.org, s.u, s.v))
            t = float((org - eye) @ s.front) / float(d @ s.front) if abs(d @ s.front) > 1e-9 else -1.0
            q = eye + d * t - org
            if t > 0 and 0 <= q @ u / (u @ u) <= 1 and 0 <= q @ v / (v @ v) <= 1:
                break
        else:
            raise AssertionError(d)


def deep(monkeypatch=None):
    """the deep, without a context"""
    from steamvr.places import Deep
    d = Deep.__new__(Deep)
    d.swam, d.held, d.rise = None, [0.0] * 10, [[0.0, 0.0, 0.0] for _ in range(10)]
    d.told = [()] * 10
    return d


def test_jellyfish_are_drawn_from_far_to_near_wherever_they_swim():
    """steamvr hides what comes later and is further off, however
    see-through what's before it is."""
    from steamvr.places import JELLIES, SHAFTS, SUN, Deep
    d = deep()
    for t in (40.0, 75.0, 161.0, 480.0, 1333.0):
        d.swam = None
        d._swim(t, (), ())
        now = [d.now_at(s) for s in Deep.slabs if s.kind < 100 or s.kind >= 200]
        for eye in ((0.0, 1.7, 0.0), (1.2, 1.5, -0.9), (-1.0, 1.1, 1.1)):
            e = np.array(eye)
            rng = np.random.default_rng(int(t))
            for a in rng.uniform(-math.pi, math.pi, 250):
                y = rng.uniform(-0.05, 0.9)
                way = np.array([math.sin(a), y, math.cos(a)])
                got = []
                for s in now:
                    org, u, v = (np.array(x, float) for x in (s.org, s.u, s.v))
                    k = float((org - e) @ s.front) / float(way @ s.front) if abs(way @ s.front) > 1e-9 else -1.0
                    q = e + way * k - org
                    x, y_ = q @ u / (u @ u), q @ v / (v @ v)
                    if s.kind >= 200:
                        # a shaft slants through its window, from one side to the other
                        r, way_, wide = SHAFTS[s.kind - 200]
                        hit = e + way * k
                        foot = (hit - np.array(SUN) * hit[1] / SUN[1])[[0, 2]] - (math.sin(way_) * r, math.cos(way_) * r)
                        there = abs(foot @ (math.cos(way_), -math.sin(way_))) < 1.1 * wide
                    else:
                        there = math.hypot((x - 0.5) / 0.44, max(0.0, y_ - 0.65) / 0.33) < 1.0
                    if k > 0 and there and 0.04 < y_ < 0.96:
                        got.append((k, s.order, s.key))
                got.sort(key=lambda g: -g[0])
                orders = [o for _k, o, _n in got]
                assert orders == sorted(orders), got
    assert max(s.order for s in Deep.slabs) < world.FENCE_ORDER and len(Deep.slabs) < 60
    # none of them ever comes into the room you stand in, or into the sand
    for (r, h, s, _a, _w) in JELLIES:
        assert r - s > 2.1 and h - 2.0 * s > 0.2, (r, h, s)


def test_a_jellyfish_swims_on_the_kick_and_never_jumps():
    d = deep()
    t, last, held, high = 40.0, None, [], []
    for i in range(int(6 * HZ)):
        since = i / HZ % 0.5
        d._swim(t, tuple(since + k * 0.5 for k in range(4)), (1.0, 0.8, 1.0, 0.8))
        here = np.array(d.told)
        if last is not None:
            step = np.abs(here - last).max(axis=0)
            assert step[:3].max() < 0.02 and step[4] < 0.03 and step[6:].max() < 0.01
        last = here
        held.append(d.told[2][4])
        high.append(d.told[2][1])
        t += 1 / HZ
    beat = int(0.5 * HZ)
    end = np.array(held[-4 * beat:])
    assert end.max() - end.min() > 0.06                                 # drawn together, open again
    assert np.mean(high[-beat:]) > high[0] + 0.02                       # and that takes it up


def test_only_slabs_in_view_count_as_seen():
    slabs = hall()
    known, eye = world.spots(slabs), np.array([0.0, 1.7, 0.0])
    ahead = dict(zip((s.key for s in slabs), world.faces(known, eye, np.array([[0.0, 0.0, 1.0]]))))
    assert ahead["fore"] and ahead["bay+1l"] and ahead["bay+1r"] and not ahead["aft"] and not ahead["bay-2r"]
    # past the pillars, their far sides aren't there to be seen
    out = dict(zip((s.key for s in slabs), world.faces(known, np.array([0.0, 1.7, 12.0]), np.array([[0.0, 0.0, 1.0]]))))
    assert not out["bay+1l"] and out["bay+2l"]


class Hall(North):
    key, front, t0, cube, glassy = "concrete", 0.0, 12.0, False, False

    def __init__(self, *_a):
        super().__init__()
        self.stood = []

    def slab(self, _pic, px, s, **kw):
        self.stood.append((len(self.seen), s.key, kw))


@pytest.fixture
def built(rig, monkeypatch):
    monkeypatch.setattr(Hall, "slabs", hall(), raising=False)
    monkeypatch.setattr(world, "PLACES", {p.key: p for p in (North, Sea, Hall)})
    made = iter(range(1000, 9999))
    rig.w._overlay = lambda *a: next(made)
    return rig


def test_into_the_hall_and_out_again(built):
    go_in(built)
    w = built.w
    w.choose("concrete")
    built.step(3.5, 1.2, 0.0)
    assert w.key == "concrete" and len(w.slabs) == len(hall())
    far, mine = {o["h"] for o in w.far}, {o["h"] for o in w.slabs}
    assert mine <= w._visible and not far & w._visible                  # the sky's walls have nothing to show here
    built.step(0.2, 1.2, 0.0)
    assert w.shade in w._visible and w._alphas[w.shade] == 1.0        # black behind it: no hair of the game
    assert {k for _i, k, _kw in w.place.stood} == {s.key for s in hall()}
    assert all(k["glass"] == 0.0 for k in w.place.seen)
    # every one had its picture before it was shown
    log = built.ov.log
    for h in mine:
        names = [n for n, a in log if a and a[0] == h]
        assert names.index("setOverlayTexture") < names.index("showOverlay")
    w.choose("totality")
    built.step(3.5, 1.2, 0.0)
    assert w.key == "totality" and not w.slabs and not mine & w._visible and far <= w._visible
    assert not [a for n, a in log if n == "destroyOverlay"]              # never (share.py)
    assert mine <= {h for _size, h in w.share.aside["world"]}


# ---- steamvr's bug ----

class Crash(Exception):
    pass


class Steam(Ov):
    """steamvr's overlays, and what's wrong with them: one that was shown and
    then destroyed leaves its place pointing at freed memory, and showing
    another one there frees it again."""

    def __init__(self, places=128, taken=19):
        super().__init__()
        self.places, self.others, self.share = places, taken, None
        self.new_steamvr()

    def new_steamvr(self):
        self.live = {(1 << 32) | i: {"key": f"steam.{i}", "on": False, "tex": None} for i in range(self.others)}
        self.gen, self.dangling, self.most = 1, set(), 0

    def createOverlay(self, key, _name):  # noqa: N802
        assert key not in {o["key"] for o in self.live.values()}, key
        free = sorted(set(range(self.places)) - {h & 0xFFFFFFFF for h in self.live})
        if not free:
            raise RuntimeError("OverlayLimitExceeded")
        self.gen += 1
        h = (self.gen << 32) | free[0]
        self.live[h] = {"key": key, "on": False, "tex": None, "drawn": False}
        self.most = max(self.most, len(self.live))
        return h

    def _draw(self, h):
        o = self.live[h]
        if o["on"] and o["tex"]:
            if h & 0xFFFFFFFF in self.dangling:
                raise Crash(o["key"])
            o["drawn"] = True

    def setOverlayTexture(self, h, tex):  # noqa: N802
        self.live[h]["tex"] = tex
        self._draw(h)

    def showOverlay(self, h):  # noqa: N802
        self.live[h]["on"] = True
        self._draw(h)

    def hideOverlay(self, h):  # noqa: N802
        self.live[h]["on"] = False

    def destroyOverlay(self, h):  # noqa: N802
        if self.live.pop(h).get("drawn"):
            self.dangling.add(h & 0xFFFFFFFF)

    def we_left(self):
        for h in [h for h, o in self.live.items() if "drawn" in o]:
            self.destroyOverlay(h)


class Rooms(Hall):
    key = "pool"


def worlds(rig, monkeypatch, steam):
    """worlds on that steamvr. each call is a new World, on the share there is."""
    from steamvr.places import Pool
    from steamvr.share import Share
    monkeypatch.setattr(Hall, "slabs", hall(), raising=False)
    monkeypatch.setattr(Rooms, "slabs", Pool.slabs, raising=False)
    monkeypatch.setattr(world, "PLACES", {p.key: p for p in (North, Sea, Hall, Rooms)})
    share = steam.share = steam.share or Share()
    old = rig.w
    w = world.World(steam, old.system, old.gl, HZ, types.SimpleNamespace(update=lambda *_a: None))
    w.share, w.sound, w.whoosh, w._head, w._fenced = share, old.sound, old.whoosh, old._head, lambda: None

    def make():
        w.place, w.px, w.density = North(), 100, world.MAX_DENSITY
        w.eyes = [{"raw": INDEX[i], "offset": eye_at(i)} for i in (0, 1)]
        w.far = [{"h": w._overlay(str(i), "wall", 1, 1.0), "px": 100, "pic": None} for i in range(6)]
        w.floors = [{"h": w._overlay(f"floor.{i}", "floor", 2, 1.0), "px": 100, "pic": None, "size": f[0],
                     "ring": (0, 1, 2, 3)} for i, f in enumerate(world.ROUNDS)]
        w.beans = [w._overlay(f"hand.{i}", "hand", 64, 1.0) for i in range(2)]
        w.shade = w._overlay("shade", "shade", 0, 1.0)
    w._make = make

    def picture(o):
        o["pic"] = types.SimpleNamespace(texture=lambda: 1 + (o["h"] & 0xFFFFFFFF))
        for _ in range(3):
            w._give(o["h"], o["pic"].texture())
    w._picture = picture

    def step(seconds, y, curl):
        for _ in range(int(seconds * HZ)):
            w.tick(rig.t, rig.head, {"left": pose(-.2, y, -.3), "right": pose(.2, y, -.3)},
                   {"left": under.Grip(curl, curl), "right": under.Grip(curl, curl)}, 0.3, True, lambda *_a: None)
            rig.t += 1 / HZ
    w.vr.VROverlayFlags_IsPremultiplied = 1
    return w, step


def hop(w, step):
    step(1.5, 1.2, 0.0)
    w.toggle()
    step(4.0, 1.2, 0.0)
    assert w.pull.inside
    for key in ("pool", "concrete", "pool", "totality", "concrete", "north", "pool"):
        w.choose(key)
        step(3.5, 1.2, 0.0)
        assert w.key == key and w.shown and w.lamp == 1.0, key
        assert all(o["h"] in w._visible for o in w.slabs)
    w.toggle()                                       # and out of sight
    step(5.0, 1.2, 0.0)
    for key in ("concrete", "pool", "north"):
        w.choose(key)
        step(1.5, 1.2, 0.0)
        assert w.key == key and not w.active


def test_that_steamvr_crashes_the_way_ours_did():
    s = Steam()
    h = s.createOverlay("a", "")
    s.setOverlayTexture(h, 1)
    s.showOverlay(h)
    s.setOverlayTexture(h, 2)                        # another picture is fine
    s.destroyOverlay(h)
    h = s.createOverlay("b", "")
    s.setOverlayTexture(h, 1)
    with pytest.raises(Crash):
        s.showOverlay(h)


def test_destroying_them_is_what_did_it(rig, monkeypatch):
    """0.9.0 and 0.10.0 threw a world's overlays away. Pool rooms came up,
    and the next one with solid things in it took steamvr down."""
    from steamvr.share import Share
    steam = Steam()
    steam.share = Share()
    steam.share.put = lambda ov, _kind, h, _size=0.0: ov.destroyOverlay(h)
    steam.share.stock = lambda *_a: True
    w, step = worlds(rig, monkeypatch, steam)
    step(1.5, 1.2, 0.0)
    w.toggle()
    step(4.0, 1.2, 0.0)
    w.choose("pool")
    step(3.5, 1.2, 0.0)
    assert w.key == "pool" and w.shown
    w.choose("concrete")
    with pytest.raises(Crash):
        step(3.5, 1.2, 0.0)


def test_worlds_take_over_each_others_overlays(rig, monkeypatch):
    steam = Steam()
    w, step = worlds(rig, monkeypatch, steam)
    hop(w, step)
    assert not steam.dangling and steam.most < 19 + 13 + 31 + 4
    # nothing that was put aside shows, or kept a colour or a fade
    shown = {h for h, o in steam.live.items() if o["on"]}
    assert not shown & {h for _s, h in steam.share.aside["world"]}
    # go under switched off and on again
    w.destroy()
    assert not {h for h, o in steam.live.items() if o["on"]}
    had = len(steam.live)
    w, step = worlds(rig, monkeypatch, steam)
    hop(w, step)
    assert len(steam.live) == had and not steam.dangling


def test_the_plugin_restarting_leaves_the_old_places_alone(rig, monkeypatch, tmp_path):
    steam = Steam()
    from steamvr.share import Share
    steam.share = Share()
    steam.share.start(tmp_path / "overlays.json", "7:1")
    w, step = worlds(rig, monkeypatch, steam)
    step(1.5, 1.2, 0.0)
    w.toggle()
    step(4.0, 1.2, 0.0)
    w.choose("concrete")
    step(3.5, 1.2, 0.0)
    steam.we_left()
    assert len(steam.dangling) > 30
    # connected again, the same steamvr: a new process, so all it knows is the file
    steam.share = Share()
    steam.share.start(tmp_path / "overlays.json", "7:1")
    assert steam.share.burnt >= steam.dangling
    w, step = worlds(rig, monkeypatch, steam)
    step(1.5, 1.2, 0.0)
    w.toggle()
    step(4.0, 1.2, 0.0)
    assert w.shown and len(steam.share.blank) >= 30
    w.choose("concrete")
    step(3.5, 1.2, 0.0)
    assert w.key == "concrete" and w.shown
    # and one that was started anew has nothing wrong with it
    steam.we_left()
    steam.new_steamvr()
    steam.share = Share()
    steam.share.start(tmp_path / "overlays.json", "8:1")
    assert not steam.share.burnt


def test_no_room_for_a_world_and_you_stay_where_you_are(rig, monkeypatch):
    steam = Steam(places=60)
    w, step = worlds(rig, monkeypatch, steam)
    step(1.5, 1.2, 0.0)
    w.toggle()
    step(4.0, 1.2, 0.0)
    w.choose("concrete")
    step(3.5, 1.2, 0.0)
    assert w.key == "concrete" and not w.full
    w.choose("pool")                                 # eight more than there are
    step(3.5, 1.2, 0.0)
    assert w.full and w.key == "concrete" and w.shown and w.lamp == 1.0 and w.wants == "concrete"
    w.choose("north")
    step(3.5, 1.2, 0.0)
    assert w.key == "north" and w.shown


def test_which_steamvr_it_is(tmp_path):
    from steamvr import share
    assert share.running(tmp_path / "nothing") == ""
    (tmp_path / "12").mkdir()
    (tmp_path / "12" / "comm").write_text("bash\n")
    (tmp_path / "90").mkdir()
    (tmp_path / "90" / "comm").write_text("vrserver\n")
    (tmp_path / "90" / "stat").write_text("90 (vrserver) S " + " ".join(str(i) for i in range(4, 40)))
    assert share.running(tmp_path) == "90:22"


def test_once_its_dark_you_get_the_next_world_whatever_you_do(built):
    go_in(built)
    w = built.w
    w.choose("concrete")
    while w.dark < world.HIDDEN + 1:
        built.step(0.008, 1.2, 0.0)
    w.choose("north")                                                   # too late for that
    w.pull.go(False)                                                    # and you want out
    built.step(0.5, 1.2, 0.0)
    assert w.key == "concrete" and w.dark == 0
    built.step(6.0, 1.2, 0.0)
    assert w.pull.gone and w.key == "north" and not w._visible - {w.shade}


def test_the_waves_spray_is_on_the_far_walls_and_goes_with_it(built):
    built.step(1.5, 1.2, 0.0)
    w = built.w
    w.choose("concrete")
    built.step(2.0, 1.2, 0.0)
    w.toggle()
    built.step(0.8, 1.2, 0.0)
    far = {o["h"] for o in w.far}
    assert 0.2 < w.pull.x < 0.9 and far <= w._visible and w.place.walls
    built.step(3.0, 1.2, 0.0)
    assert w.pull.x == 1.0 and not far & w._visible
    n = len(w.place.walls)
    built.step(1.0, 1.2, 0.0)
    assert len(w.place.walls) == n                                      # and nobody draws them


def test_both_hands_up_is_for_the_sky_not_the_panel(rig):
    go_in(rig)
    up = {"left": pose(-.2, 1.6, -.3), "right": pose(.2, 1.6, -.3)}
    assert rig.w.reaching(up, rig.head)
    assert not rig.w.reaching({**up, "left": pose(-.2, 1.1, -.3)}, rig.head)
    assert not rig.w.reaching({**up, "left": None}, rig.head)


@pytest.mark.parametrize("what", ["dashboard", "headset off"])
def test_needed_elsewhere(rig, what):
    go_in(rig)
    if what == "dashboard":
        rig.ov.dash = True
    else:
        rig.system.level = 3
    rig.step(2.5, 1.2, 0.0)
    assert rig.w.pull.gone and not rig.w.shown


def test_losing_tracking_waits(rig):
    go_in(rig)
    x = rig.w.pull.x
    for _ in range(50):
        rig.w.tick(rig.t, None, {}, {}, 0.0, True, lambda *_a: None)
        rig.t += 1 / HZ
    assert rig.w.pull.x == x and rig.w.shown


def test_a_world_that_cant_be_made_is_given_up_once(rig):
    def no():
        raise RuntimeError("no gpu")
    rig.w._make = no
    with pytest.raises(RuntimeError):
        rig.w.tick(0.5, rig.head, {}, {}, 0.0, True, lambda *_a: None)
    go_in(rig)
    assert rig.w.broken and rig.w.pull.gone


# ---- the sound ----

def node(i, name, pid=1, cls="Stream/Output/Audio", **p):
    return {"id": i, "type": "PipeWire:Interface:Node",
            "info": {"props": {"node.name": name, "media.class": cls, "application.process.id": pid, **p}}}


def port(i, n, way, ch):
    return {"id": i, "type": "PipeWire:Interface:Port",
            "info": {"props": {"node.id": n, "port.direction": way, "audio.channel": ch}}}


def link(i, a, b):
    return {"id": i, "type": "PipeWire:Interface:Link", "info": {"output-port-id": a, "input-port-id": b}}


def dump(*more):
    return [node(1, "speakers", cls="Audio/Sink"), port(10, 1, "in", "FL"), port(11, 1, "in", "FR"),
            node(2, muffle.SINK, cls="Audio/Sink"), port(20, 2, "in", "FL"), port(21, 2, "in", "FR"),
            node(3, muffle.SINK + "-out", pid=9), port(30, 3, "out", "FL"), link(90, 30, 10), *more]


def stereo(i, name, **p):
    return [node(i, name, **p), port(i * 10, i, "out", "FL"), port(i * 10 + 1, i, "out", "FR"),
            link(900 + i, i * 10, 10), link(950 + i, i * 10 + 1, 11)]


def test_a_game_is_plugged_into_the_filter_and_tide_is_not():
    d = dump(*stereo(4, "vivecraft", pid=50), *stereo(5, "tide", pid=77), *stereo(6, "other name", pid=77))
    sink, plug, pull = muffle.plan(d, pid=77, keep_voice=True)
    assert sink == 2 and plug == [(40, 20), (41, 21)] and pull == [(40, 10), (41, 11)]


def test_voice_chat_stays_clear_if_you_want():
    d = dump(*stereo(4, "playStream", **{"application.name": "vesktop"}))
    assert muffle.plan(d, 77, keep_voice=True)[2] == []
    assert len(muffle.plan(d, 77, keep_voice=False)[2]) == 2


def test_mono_goes_to_both_sides_and_done_is_done():
    d = dump(node(4, "beep"), port(40, 4, "out", "MONO"), link(91, 40, 10), link(92, 40, 11))
    assert sorted(muffle.plan(d, 77, True)[1]) == [(40, 20), (40, 21)]
    d = dump(node(4, "beep"), port(40, 4, "out", "MONO"), link(91, 40, 20), link(92, 40, 21))
    assert muffle.plan(d, 77, True)[1:] == ([], [])


def test_no_filter_yet():
    assert muffle.plan([], 1, True) == (None, [], [])


def test_the_three_volumes_glide():
    at = [muffle.levels(i / 500) for i in range(501)]
    assert at[0] == {"clear": 1.0, "half": 0.0, "under": 0.0}
    assert at[-1]["clear"] == at[-1]["half"] == 0.0 and at[-1]["under"] == pytest.approx(muffle.UNDER_GAIN)
    for a, b in zip(at, at[1:]):
        assert max(abs(a[k] - b[k]) for k in a) < 0.008
    assert under.muffle(1.0) == 1.0


def test_the_guard_plugs_back_when_its_input_closes(tmp_path):
    """what a crash leaves behind, with files standing in for cables."""
    import shutil
    import subprocess
    if not shutil.which("sh"):
        pytest.skip("no shell")
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    (bin_ / "pw-cli").write_text(f"#!/bin/sh\ncat > {tmp_path}/told\n")
    (bin_ / "pw-cli").chmod(0o755)
    p = subprocess.Popen(["sh", "-c", muffle.GUARD], stdin=subprocess.PIPE, text=True,
                         env={"PATH": f"{bin_}:/usr/bin:/bin"})
    p.stdin.write(f'set-param 5 {{ "a b" 1.0 }}\n@ touch {tmp_path}/old\n@ touch {tmp_path}/back\n')
    p.stdin.close()
    assert p.wait(5) == 0
    assert (tmp_path / "back").exists() and not (tmp_path / "old").exists()
    assert (tmp_path / "told").read_text() == 'set-param 5 { "a b" 1.0 }\nquit\n'


@pytest.mark.parametrize("real, start", [(143.6, 0.5), (144.4, 0.9), (144.0, 0.16)])
def test_ticks_keep_step_with_the_headset(monkeypatch, real, start):
    """its 144 a second and ours aren't quite the same. each time one had
    gone past the other, a picture was shown twice or never."""
    from steamvr import vr as vrmod
    clock = [start / real]
    monkeypatch.setattr(vrmod.time, "perf_counter", lambda: clock[0])
    t = vrmod.VrThread.__new__(vrmod.VrThread)
    t.system = types.SimpleNamespace(getTimeSinceLastVsync=lambda: (True, clock[0] % (1 / real), 1))
    next_t, at = clock[0], []
    for _ in range(1500):
        now = clock[0]
        at.append(now * real % 1.0)
        clock[0] += 0.0019                                       # the tick's own work
        next_t += 1 / 144.0 - t._off_beat(now, 144.0)
        clock[0] = max(clock[0], next_t)
    assert all(abs(p - vrmod.IN_FRAME) < 0.2 for p in at[700:]) and max(at[700:]) - min(at[700:]) < 0.05
    t.system = types.SimpleNamespace(getTimeSinceLastVsync=lambda: (False, 0.0, 0))
    assert t._off_beat(clock[0], 144.0) == 0.0
