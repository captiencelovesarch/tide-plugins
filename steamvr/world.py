"""A world in the headset: a place (places.py) put round you over whatever is
running, pulled over you by under.py.

Everything in it is a real thing in the room, hung once when you go in and
never moved: six walls 200 m out with the sky on them, the ice on your own
floor, your play area's walls where they are, and something to see your
hands by on each controller. Steamvr works out what each eye sees of them,
every frame, so turning your head is smooth however rarely we draw, and your
two eyes can't disagree.

How it got here (all 2026-12-06, in the headset):
* projection overlays (SetOverlayTransformProjection) swung the wrong way
  and were warped, and nothing says what steamvr wants there.
* one quad hung before your eyes anew every frame was right but choppy:
  steamvr can show its new place with its old picture, and a head turning
  100 degrees a second makes that a jerk of a degree.
* walls 5 m out with a picture for each eye were smoother, but you felt
  cross-eyed turning your head. Each picture was right for where that eye
  was going to be, and on a fast turn the floor was out by up to 20 minutes
  of arc between them, up and down, which is what eyes can't do.

Steamvr's compositor draws overlays from 0.1 to 1000 m (read out of its
code) and makes smaller copies of every picture it gets, so a wall can be
that far and a floor can run to the horizon.

**It also keeps track of how far each pixel is.** An overlay doesn't show
where one drawn before it is nearer, however see-through that one is. The
card that darkens the game hung 2 m before your eyes, drawn first, and hid
all of the wave but the bit of floor this side of it (2026-12-06, a
screenshot: a level cut across the view, for two seconds, then the world
snapped in). So what's drawn first has to be furthest off: the darkening,
the walls, the floor from its coarsest round to its finest, and then what's
near you.

Only what you're looking at is drawn, and a bit round it for where your
head may go. The rest keeps the last picture it had, and gets a new one in
turn.

The game keeps running under it.

Called from the vr thread only.
"""
from __future__ import annotations

import logging
import math
import threading
import time
from collections import deque
from dataclasses import replace

import numpy as np

from . import geometry as geo
from . import place as placemod
from . import under
from .muffle import Muffle
from .places import PLACES
from .share import COPIES, Share
from .stage import Stage
from .whoosh import Whoosh

log = logging.getLogger("tide.plugin.steamvr")

# pixels per unit of tangent. steamvr asks for enough that the middle of the
# lens gets one for each pixel of the panel (about 830 on an index); more
# than this can't be seen
MAX_DENSITY = 900.0
FAR_M = 200.0              # how far away each wall is. both eyes see the same of it
LAP = 1.012                # each runs on a little past its corner
# the floor, finest first: metres across, pixels across at MAX_DENSITY, and
# between which distances the next one takes over
ROUNDS = ((4.8, 2304, 1.6, 2.35), (13.8, 2560, 4.6, 6.8), (39.6, 2304, 13.0, 19.5), (116.0, 1792, 57.0, 57.9))
# how high each lies. on one height they flickered through each other, and the
# further off, the more it takes for steamvr to tell them apart
LIFT_M = (0.034, 0.028, 0.018, 0.0)
SPARE_DEG = 2.5            # drawn round what you see...
# ...and round what you will see, if your head keeps turning, by the time the
# next picture is there: the walls, and the floor, which waits longer for its turn
AHEAD_S = (0.066, 0.094)
AHEAD_MAX_DEG = 35.0
OTHERS_EVERY = 3           # drawn walls between looks at one behind you
GLASS_S = 0.9              # once it's closed, the sky sinks into the ice
SHADE_M = 450.0            # the game's darkening hangs here, fixed to your head: behind everything
FENCE_M, CELL_M = 2.3, 0.25
FENCE_ORDER = 60           # after what stands or swims in a world (from 6 on), before the panel (vr.py)
HAND_ORDER = 64            # after the panel: they're nearer, or it hides them
BEAN_M = 0.044             # our hands: light this far round each controller's body
GLIDE_S = 0.28             # the song's parts go to another world's places this fast
HEAR_S = 0.043             # from where your head is to when you hear it: the music is aimed at where it'll be
BEANS_S = 0.10             # how fast our hands go when steamvr shows its own
HALF_RATE_HZ = 110.0       # at this and up, a settled world is drawn a part a frame
WHOLE_S = 1.2              # how long a round of the floor goes without being drawn all over, also behind you
# settled, drawing may take this much of each frame. over it, what moves is drawn half as often, for so many
# seconds, and then it's tried again. (if that fails too, not for twice as long)
TIRED, REST_S = 0.55, 20.0
WARM_EVERY_S = 0.06        # getting ready, a piece at a time, while nobody's looking...
WARM_SOON_S = 0.022        # ...and while somebody's waiting for it
MAKE = 3                   # pieces that get their picture in one tick
# one world to another, while you're under. ticks with the lights all the way
# down: till steamvr has shown every wall of it black, also behind you, till
# there's a black card behind it all and the rest is hidden, and till the next
# one can have the overlays this one had (share.py)
DARK, HIDDEN, EMPTY = 10, 16, 22
VEIL = 10                  # ticks the card stays, once the next one shows
LAMP_S = 0.55              # from one world to another: the lights go down this fast, and up again
COLOR_S = 1.1              # a new cover's colours take this long
FADE_M = 0.5               # your play area's walls show from here, unless steamvr says otherwise
SIDES = ("left", "right")
# a controller, ring to grip, in its own frame (geometry.BODY_*)
BODY = (geo.BODY_HEAD, geo.BODY_BASE)

DEFAULT = ((0.10, 0.62, 0.85), (0.35, 0.95, 0.85), (0.08, 0.20, 0.50))


def light(rgb) -> tuple[float, float, float]:
    """a cover's colour as light: full, and as pure as it was."""
    c = np.clip(np.asarray(rgb, dtype=float), 0.0, 1.0) ** 1.7
    top = float(c.max())
    if top < 0.02:
        return (0.72, 0.78, 0.86)                 # a black cover: moonlight
    return tuple(float(v) for v in c / top * 0.92)


def palette(a, b) -> tuple:
    """the world's three colours from a cover's two."""
    one, two = np.array(light(a)), np.array(light(b))
    three = one[[2, 0, 1]] * 0.25 + one * 0.30 + np.array([0.02, 0.03, 0.16])
    return (tuple(one), tuple(np.clip(two * 0.8 + 0.18, 0, 1)), tuple(three))


def into_world(head: np.ndarray, front: float = 0.0) -> np.ndarray:
    """steamvr's room to the world's: your feet are the middle, and the
    way you face is its ``front``. (the world counts z forward, steamvr back.)"""
    f = -head[:3, 2].copy()
    f[1] = 0.0
    n = float(np.linalg.norm(f))
    f = np.array([0.0, 0.0, -1.0]) if n < 1e-3 else f / n
    yaw = math.atan2(f[0], -f[2])                 # 0 is steamvr's own forward
    a = front - yaw
    c, s = math.cos(a), math.sin(a)
    m = np.eye(4)
    m[:3, :3] = np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]]) @ np.diag([1.0, 1.0, -1.0])
    m[:3, 3] = -m[:3, :3] @ np.array([head[0, 3], 0.0, head[2, 3]])
    return m


def closeness(p: np.ndarray, a: np.ndarray, b: np.ndarray, fade: float = FADE_M) -> float:
    """how near (0..1) a point on the floor is to a wall."""
    s = b - a
    t = float(np.clip(np.dot(p - a, s) / max(float(np.dot(s, s)), 1e-9), 0.0, 1.0))
    d = float(np.linalg.norm(p - (a + s * t)))
    return under.ease((fade - d) / (fade * 0.7))


def _turn(yaw: float = 0.0, pitch: float = 0.0) -> np.ndarray:
    a, b = math.radians(yaw), math.radians(pitch)
    y = np.array([[math.cos(a), 0, math.sin(a)], [0, 1, 0], [-math.sin(a), 0, math.cos(a)]])
    return y @ np.array([[1, 0, 0], [0, math.cos(b), -math.sin(b)], [0, math.sin(b), math.cos(b)]])


# ahead, right, behind, left, up, down. each looks out through its own wall
FACES = np.stack([_turn(0), _turn(-90), _turn(180), _turn(90), _turn(0, 90), _turn(0, -90)])


def middle(head: np.ndarray) -> np.ndarray:
    """where the room hangs: round your head, level, facing the way you do."""
    f = -head[:3, 2]
    m = np.eye(4)
    m[:3, :3] = _turn(math.degrees(math.atan2(-f[0], -f[2])) if math.hypot(f[0], f[2]) > 1e-3 else 0.0)
    m[:3, 3] = head[:3, 3]
    return m


def lying(room: np.ndarray) -> np.ndarray:
    """where the floor lies: its right is the world's x, its up the world's
    z, and it faces up. ``room``: steamvr's room to the world."""
    back = room[:3, :3].T
    m = np.eye(4)
    m[:3, 0], m[:3, 1], m[:3, 2] = back @ [1.0, 0, 0], back @ [0, 0, 1.0], [0.0, 1.0, 0.0]
    m[:3, 3] = back @ -room[:3, 3]
    m[1, 3] = 0.0
    return m


def grid(raw, spare: float, n: int = 17) -> np.ndarray:
    """directions all over what an eye sees and ``spare`` radians round it.
    ``raw``: steamvr's left, right, top and bottom (its y points down)."""
    left, right, lo, hi = raw

    def span(a, b):
        a, b = math.atan(min(a, b)) - spare, math.atan(max(a, b)) + spare
        return np.linspace(math.tan(max(a, -1.35)), math.tan(min(b, 1.35)), n)
    x, y = np.meshgrid(span(left, right), span(lo, hi))
    return np.stack([x.ravel(), y.ravel(), -np.ones(x.size)], axis=1)


def _box(p: np.ndarray, px: int) -> tuple | None:
    """the pixels round some points of a picture, -1 to 1 each way."""
    if len(p) < 2:
        return None
    p = np.clip(p, -1.0, 1.0)
    (x0, y0), (x1, y1) = (np.floor((p.min(axis=0) + 1.0) / 2.0 * px).astype(int),
                          np.ceil((p.max(axis=0) + 1.0) / 2.0 * px).astype(int))
    return (int(x0), int(y0), int(x1), int(y1)) if x1 - x0 > 1 and y1 - y0 > 1 else None


def sees(dirs: np.ndarray, frames: np.ndarray, px: int) -> list:
    """the part of each wall that's in view, in pixels (left, bottom, right,
    top), None where nothing is. ``dirs``: ways you look, in the room.
    ``frames``: each wall's axes there."""
    d = np.einsum("fji,nj->fni", frames, dirs)
    front = d[..., 2] < -0.06
    uv = d[..., :2] / np.where(front, -d[..., 2], 1.0)[..., None] / LAP
    near = front & (np.abs(uv) <= 1.4).all(axis=2)
    return [_box(uv[f][near[f]], px) for f in range(len(frames))]


def treads(dirs: np.ndarray, eye: np.ndarray, size: float, px: int) -> tuple | None:
    """the part of a round of floor that's in view. ``dirs`` and ``eye`` in
    the world."""
    if float(dirs[:, 1].min()) > -0.012:
        return None
    # a look at the horizon or over it: the floor as far as it goes that way
    t = max(float(eye[1]), 0.2) / -np.minimum(dirs[:, 1], -0.012)
    p = np.array([eye[0], eye[2]]) + dirs[:, [0, 2]] * t[:, None]
    return _box(p / (size / 2.0), px)


def _qimage(a: np.ndarray):
    """light in, premultiplied: what qt's own painting would undo."""
    from PySide6.QtGui import QImage
    a = np.ascontiguousarray(np.clip(a * 255.0 + 0.5, 0, 255).astype(np.uint8))
    return QImage(a.data, a.shape[1], a.shape[0], a.shape[1] * 4, QImage.Format_RGBA8888).copy()


def bean(px: int = 96):
    """a controller's body as a soft light, standing up. white: the overlay
    is tinted with the cover's colour."""
    long_ = float(np.linalg.norm(np.subtract(*BODY)))
    h = int(px * (long_ / 2.0 + BEAN_M) / BEAN_M)
    m = BEAN_M / (px / 2.0)
    x, y = np.meshgrid((np.arange(px) + 0.5 - px / 2) * m, (np.arange(h) + 0.5 - h / 2) * m)
    d = np.hypot(x, np.maximum(np.abs(y) - long_ / 2.0, 0.0))
    # a glass rod: see-through, lit along its edge
    body = np.clip((0.0195 - d) / 0.002, 0.0, 1.0)
    rim = np.exp(-(((d - 0.0165) / 0.0022) ** 2)) * 0.62
    glow = np.exp(-np.maximum(d - 0.018, 0.0) * 95.0) * np.clip((BEAN_M - d) / 0.012, 0.0, 1.0) * 0.22
    light_ = body * (0.10 + 0.16 * np.clip(1.0 - d / 0.0195, 0.0, 1.0)) + rim * body + glow * (1.0 - body)
    a = np.maximum(body * (0.42 + 0.5 * rim), np.minimum(glow, 0.06))
    return _qimage(np.stack([light_, light_, light_, a], axis=-1))


def fence_face(length: float, px: int = 40):
    """a play area's wall: a grid of light you can see through."""
    n = max(1, round(length / CELL_M))
    h = int(round(FENCE_M / CELL_M * px))
    x, y = np.meshgrid(np.arange(n * px) + 0.5, np.arange(h) + 0.5)
    d = np.minimum(np.minimum(x % px, px - x % px), np.minimum(y % px, px - y % px))
    k = np.clip((1.7 - d) / 1.2, 0.0, 1.0) * 0.62 + 0.035
    return _qimage(np.stack([k] * 4, axis=-1))


def standing(room: np.ndarray, s: placemod.Slab) -> np.ndarray:
    """where a slab goes. ``room``: steamvr's room to the world."""
    back = room[:3, :3].T
    u, v = np.asarray(s.u, float), np.asarray(s.v, float)
    m = np.eye(4)
    m[:3, 0], m[:3, 1], m[:3, 2] = back @ (u / np.linalg.norm(u)), back @ (v / np.linalg.norm(v)), back @ s.front
    m[:3, 3] = back @ (np.asarray(s.org, float) + (u + v) / 2.0 - room[:3, 3])
    return m


VIEW_COS = math.cos(math.radians(70.0))        # an index shows you about this far to the corners, and a bit


def spots(slabs) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """points all over each slab, a corner of each, and where each faces."""
    a, b = (x.reshape(-1, 1) for x in np.meshgrid(np.linspace(0, 1, 9), np.linspace(0, 1, 7)))
    org, u, v = (np.array([getattr(s, n) for s in slabs], float).reshape(-1, 1, 3) for n in ("org", "u", "v"))
    return org + a * u + b * v, org[:, 0], np.array([s.front for s in slabs])


def faces(known: tuple, eye: np.ndarray, axes: np.ndarray) -> np.ndarray:
    """which of the slabs have some of them in view. ``axes``: ways you look
    straight, in the world."""
    points, org, front = known
    d = points - eye
    d /= np.linalg.norm(d, axis=2, keepdims=True)
    return ((d @ axes.T).max(axis=(1, 2)) > VIEW_COS) & (((eye - org) * front).sum(axis=1) > 0.0)


class World:
    def __init__(self, ov, system, gl, hz: float, kicks, keep_voice: bool = True,
                 muffle: bool = True, key: str = "north", space: bool = False) -> None:
        import openvr
        self.vr, self.ov, self.system, self.gl, self.hz = openvr, ov, system, gl, hz
        self.pull = under.Pull()
        self.feel = under.Feel(kicks)
        self.sound = Muffle(keep_voice)
        self.sound.on = muffle
        self.stage = Stage({k: p.echo for k, p in PLACES.items()})
        self.stage.on = space
        self.parts: np.ndarray | None = None     # ways to the song's parts, in the world
        self._nod: tuple | None = None
        self._beats: deque = deque(maxlen=64)
        self.whoosh = Whoosh()
        self.key = key if key in PLACES else "north"
        self.wants = self.key              # the one you chose last
        self.coming: placemod.Place | None = None       # that one, while it gets ready
        self.come_ready = self.then_in = False
        self.lamp, self.dark, self.veil = 1.0, 0, 0
        self.between_two = False           # one world's pieces are gone and the next one's aren't there yet
        self.full = False                  # steamvr had no overlays for the one you chose. whoever reads it resets it
        self.share = getattr(gl, "share", None) or Share()
        self.place: placemod.Place | None = None
        self.ready = self.broken = False
        self.eyes: list = []
        self.between = np.zeros(3)         # the middle of your eyes, from the headset's
        self.density = MAX_DENSITY
        self.px = 0
        # every picture and the overlay it's on: the walls, then the floor, finest first
        self.far: list = []
        self.floors: list = []
        self.slabs: list = []              # what stands in this world, and in the one that's coming
        self.come_slabs: list = []
        self.shade = None
        self.shaded = False
        self.beans: list = []              # our hands, left and right
        self.fence: list = []              # your play area's walls: (overlay, from, to)
        self.mid = np.eye(4)               # where the walls hang
        self.hung = np.zeros(3)            # and that in the world
        self.fade_m = FADE_M
        self.laid = False                  # everything's in its place, for this visit
        self.fresh = True                  # nothing of this time drawn yet
        self.ours = 0.0                    # how much of our own hands shows
        self.glass = 0.0
        self.kept: list = []
        self._alphas: dict = {}
        self._visible: set = set()
        self._other = self._turns = self._stand = 0
        self._whole = [0.0] * len(ROUNDS)
        self.calm_ms, self.slow = 0.0, 0   # how often that was halved...
        self._rest, self._rests = 0.0, REST_S        # ...till when, and for how long the next time
        self._paces: dict[str, tuple] = {}           # those, for the worlds you were in before
        self._spots: tuple | None = None
        self._was: tuple | None = None
        self._drew: float | None = None
        self.colors = np.array(DEFAULT)
        self.want = np.array(DEFAULT)
        self.room = np.eye(4)
        self.shown = False
        self.t = 160.0
        self._warmed_at = 0.0
        self._last: float | None = None
        self._frame = 0
        self._looked = 0.0
        self._buzzed = 0.0
        self.cost_ms = 0.0
        self._log: dict | None = None
        self.report = ""

    # ---- getting ready ----

    def _overlay(self, key: str, name: str, order: int, width: float):
        h = self.share.take(self.ov, "world", f"tide.vr.under.{key}", f"tide world, {name}")
        self.ov.setOverlayFlag(h, self.vr.VROverlayFlags_IsPremultiplied, True)
        self.ov.setOverlaySortOrder(h, order)
        self.ov.setOverlayWidthInMeters(h, width)
        return h

    def _make(self) -> None:
        from PySide6.QtGui import QImage
        vr = self.vr
        self.gl.ctx.makeCurrent(self.gl.surface)
        self.place = PLACES[self.key](self.gl.ctx)
        self.t = self.place.t0
        w, _h = self.system.getRecommendedRenderTargetSize()
        for eye in (vr.Eye_Left, vr.Eye_Right):
            o = np.eye(4)
            o[:3] = np.ctypeslib.as_array(self.system.getEyeToHeadTransform(eye).m)
            self.eyes.append({"raw": [float(v) for v in self.system.getProjectionRaw(eye)], "offset": o})
        self.between = (self.eyes[0]["offset"][:3, 3] + self.eyes[1]["offset"][:3, 3]) / 2.0
        left, right = self.eyes[0]["raw"][:2]
        self.density = min(MAX_DENSITY, w / max(right - left, 0.1))
        self.px = int(round(2.0 * LAP * self.density)) // 2 * 2
        for i in range(len(FACES)):
            self.far.append({"h": self._overlay(str(i), f"wall {i}", 1, 2.0 * FAR_M * LAP),
                                "px": self.px, "pic": None})
        inner = (-1.0, 0.0)
        for i, (size, px, fades, out) in enumerate(ROUNDS):
            px = int(px * self.density / MAX_DENSITY) // 2 * 2
            self.floors.append({"h": self._overlay(f"floor.{i}", f"floor {i}", 5 - i, size), "px": px,
                                "pic": None, "size": size, "ring": (*inner, fades, out)})
            inner = (fades, out)
        self.slabs = self._slabs(self.place)
        for i, side in enumerate(SIDES):
            h = self._overlay(f"hand.{side}", f"{side} hand", HAND_ORDER, BEAN_M * 2.0)
            self._image(h, bean())
            self.beans.append(h)
        # the game going dark under the wave: one black card before your eyes
        self.shade = self._overlay("shade", "shade", 0, SHADE_M * 7.0)
        self.ov.setOverlayTransformTrackedDeviceRelative(
            self.shade, vr.k_unTrackedDeviceIndex_Hmd, self._m34(geo.translate(0.0, 0.0, -SHADE_M)))
        black = QImage(16, 16, QImage.Format_RGBA8888)
        black.fill(0xFF000000)
        self._image(self.shade, black)

    def _slabs(self, place: placemod.Place) -> list:
        k = self.density / MAX_DENSITY
        self._made = getattr(self, "_made", 0) + 1            # two worlds may have theirs at once
        out = []
        for s in place.slabs:
            wide, high = (float(np.linalg.norm(e)) for e in (s.u, s.v))
            # steamvr goes by the picture for how high it is. a hair over is
            # hidden behind what it meets, a hair under would be a gap
            px = (max(8, int(s.px[0] * k)), 0)
            px = (px[0], math.ceil(px[0] * high / wide))
            s = replace(s, v=tuple(float(x) for x in np.asarray(s.v, float) * (px[1] / px[0] * wide / high)))
            out.append({"h": self._overlay(f"slab.{self._made}.{s.key}", s.key, s.order, wide), "px": px,
                        "pic": None, "slab": s})
        return out

    def _drop(self, slabs: list) -> None:
        for o in slabs:
            self._aside(o["h"], float(o["px"][0] * o["px"][1]))
            o["pic"] = None

    def _aside(self, h, size: float = 0.0) -> None:
        """we're done with an overlay, for now."""
        self._visible.discard(h)
        for k in (h, (h, "rgb")):
            self._alphas.pop(k, None)
        self.share.put(self.ov, "world", h, size)

    def _picture(self, o: dict) -> None:
        """a wall's or a floor's picture, empty, and steamvr told of it: the
        first time it sees one takes it long enough to notice."""
        from PySide6.QtCore import QSize
        from PySide6.QtOpenGL import QOpenGLFramebufferObject, QOpenGLFramebufferObjectFormat
        fmt = QOpenGLFramebufferObjectFormat()
        fmt.setInternalTextureFormat(placemod.GL_RGBA8)
        o["pic"] = QOpenGLFramebufferObject(QSize(*(o["px"] if "slab" in o else (o["px"], o["px"]))), fmt)
        o["pic"].bind()
        f = self.gl.ctx.functions()
        f.glClearColor(0.0, 0.0, 0.0, 0.0)
        f.glClear(0x4000)
        QOpenGLFramebufferObject.bindDefault()
        f.glFlush()
        for _ in range(COPIES):
            self._give(o["h"], int(o["pic"].texture()))

    def _making(self, pieces: list) -> bool:
        """their pictures, a few at a time. True once they all have theirs."""
        empty = [o for o in pieces if o["pic"] is None]
        for o in empty[:MAKE]:
            self._picture(o)
        return not empty

    def _image(self, h, img) -> None:
        self.kept.append(self.gl.upload(img))
        self._give(h, int(self.kept[-1].textureId()))

    def _m34(self, a: np.ndarray):
        m = self.vr.HmdMatrix34_t()
        for i in range(3):
            for j in range(4):
                m.m[i][j] = float(a[i, j])
        return m

    def _warm(self, now: float) -> None:
        if self.ready or self.broken or now - self._warmed_at < WARM_EVERY_S:
            return
        self._warmed_at = now
        try:
            if self.place is None:
                self._make()
                return
            self.gl.ctx.makeCurrent(self.gl.surface)
            if not self.place.warm(self.t):
                return
            if not self._making(self.far + self.floors + self.slabs):
                return
            threading.Thread(target=self.whoosh.warm, daemon=True).start()
            self.stage.warm()
            self.ready = True
        except Exception:
            self.broken = True             # no world, and the rest carries on
            raise

    # ---- every tick ----

    @property
    def active(self) -> bool:
        return self.shown or self.pull.held or not self.pull.gone

    def colours(self, a, b) -> None:
        self.want = np.array(palette(a, b))

    def toggle(self) -> None:
        if not self.ready:
            return
        if self.wants != self.key and not self.laid and self.pull.to < 0.5:
            self.then_in = not self.then_in      # you chose another: into that one, once it's there
            return
        self.pull.go(not (self.pull.to >= 0.5))

    def hear(self, on: bool) -> None:
        """the music in the world, or as it always is."""
        if on == self.stage.on:
            return
        self.stage.rest()
        self.stage.on = on
        if on and self.ready:
            self.stage.warm()
            if self.laid:
                self.stage.arm()

    def choose(self, key: str) -> None:
        """another world. under, the lights go down on this one and up on
        that one; otherwise it's there the next time."""
        if key in PLACES:
            self.wants = key

    def _swap(self, now: float, dt: float, head: np.ndarray) -> None:
        if not self.ready or (self.wants == self.key and self.coming is None and self.lamp >= 1.0):
            return
        self.gl.ctx.makeCurrent(self.gl.surface)
        if self.coming is not None and self.coming.key != self.wants and self.dark < DARK and not self.between_two:
            self.coming.release()                # you changed your mind
            self._drop(self.come_slabs)
            self.coming, self.come_slabs = None, []
        if self.wants != self.key and self.coming is None:
            self.coming, self.come_ready, self.come_slabs = PLACES[self.wants](self.gl.ctx), False, []
        if self.coming is not None and not self.come_ready:
            if now - self._warmed_at >= WARM_SOON_S:
                self._warmed_at = now
                self.come_ready = self.coming.warm(self.coming.t0)
                if self.come_ready and not self.share.stock(self.ov, "world", len(self.coming.slabs) - len(self.slabs),
                                                            "tide.vr.under.more", "tide world, a piece"):
                    self.coming.release()        # steamvr has no overlays left for it: you stay here
                    self.coming, self.come_ready, self.wants, self.full = None, False, self.key, True
                    self.then_in = False
            return
        if self.coming is None:
            self.lamp, self.dark = min(1.0, self.lamp + dt / LAMP_S), 0
            return
        if self.laid:
            if self.dark < DARK and (not self.pull.inside or self.pull.x < 1.0):
                return                           # not while the wave moves
            self.lamp = max(0.0, self.lamp - dt / LAMP_S)
            if self.lamp > 0.0:
                return
            # every wall and all the floor black, also behind you, then
            # nothing but a black card, and behind that this one's overlays
            # become the next one's
            self.dark += 1
            if self.dark == 1:
                self.fresh = True
            elif self.dark == DARK:
                self._shade(1.0)
            elif self.dark == HIDDEN:
                for o in self.far + self.floors + self.slabs:
                    self._see(o["h"], False)
            if self.dark < EMPTY:
                return
        if self.slabs:
            self._drop(self.slabs)
            self.slabs = []
        if self.coming.slabs and not self.come_slabs:
            self.come_slabs = self._slabs(self.coming)
        self.between_two = True
        if not self._making(self.come_slabs):
            return
        self.between_two = False
        self.place.release()
        # a heavy one isn't the next one's fault
        self._paces[self.key] = (self.slow, self._rest, self._rests)
        self.place, self.key, self.t = self.coming, self.coming.key, self.coming.t0
        self.slow, self._rest, self._rests = self._paces.get(self.key, (0, 0.0, REST_S))
        self.calm_ms = 0.0
        self.slabs, self.come_slabs, self.coming, self.dark = self.come_slabs, [], None, 0
        if self.laid:
            self.room = into_world(head, self.place.front)
            self._hang(head)
            self.glass = 1.0
            self.shown = False                   # the next draw shows what this one is made of
            self.veil = VEIL
        if self.then_in:
            self.then_in = False
            self.pull.go(True)

    def tick(self, now: float, head: np.ndarray | None, hands: dict, grips: dict, beat: float,
             playing: bool, buzz) -> None:
        """``hands``: each controller's pose or None. ``grips``: how closed
        each hand is (under.Grip), None when steamvr won't say."""
        dt = 0.0 if self._last is None else max(0.0, now - self._last)
        self._last = now
        self._warm(now)
        self.feel.update(now, self._heard(now, beat), playing)
        self.colors += (self.want - self.colors) * (1.0 - math.exp(-dt / COLOR_S))
        if head is None:
            return                          # tracking lost: it all waits where it is
        self._leave(now)
        self._swap(now, dt, head)
        if self.dark >= DARK or self.between_two:
            return                          # between two worlds: nothing moves till the next one is there
        was_held = self.pull.held
        x = self.pull.update(dt, self._hands(hands, grips), float(head[1, 3]), self.ready)
        self.whoosh.set(x, self.pull.v, self.pull.held)
        if self.pull.held != was_held:
            # you feel it take hold, and feel it land
            if self.pull.held:
                buzz(0.06, 90.0, 0.9)
            elif self.pull.landed:
                buzz(0.10, 60.0, 1.0)
        if self.pull.gone:
            self.laid = False
            self.stage.rest()
            if self.shown:
                self._show(False)
                self.sound.rest()
            return
        if not self.laid:
            # however you came: it went by the pull having just begun, and
            # the menu's button begins one between two ticks. nothing was put
            # anywhere, and the ice stood up before you (2026-12-06).
            # where you stand and face now is the middle of it. nothing of
            # it can be seen yet, so this is the moment to turn it
            self.room = into_world(head, self.place.front)
            self._hang(head)
            self._fenced()
            self.sound.arm()
            self.parts = self._nod = None
            self.laid = True
        self.t += min(dt, 0.1)
        self.sound.set(under.muffle(x))
        self._listen(now, dt, x, head)
        if self.pull.held and now - self._buzzed > 0.035:
            self._buzzed = now
            buzz(0.03, 55.0 + 90.0 * x, min(0.75, 0.06 + 0.55 * abs(self.pull.v)))
        self._frame += 1
        if not self.fresh and x < 1.0 and self.hz >= HALF_RATE_HZ and self._frame % 2:
            # 72 times a second is plenty for a wave, and the game needs the rest
            self._shade(self._behind(self.place.cover(x)))
            return
        t0 = time.perf_counter()
        self._draw(now, x, hands)
        took = (time.perf_counter() - t0) * 1000
        self.cost_ms += (took - self.cost_ms) * 0.02
        if x >= 1.0:
            self.calm_ms += (took - self.calm_ms) * 0.01
            if self.calm_ms * self.hz / 1000 > TIRED and self.slow < 2:
                self.slow, self.calm_ms = self.slow + 1, 0.0
                self._rest, self._rests = now + self._rests, min(600.0, 2.0 * self._rests)
            elif self.slow and now > self._rest:
                self.slow, self.calm_ms = self.slow - 1, 0.0
                self._rest = now + REST_S
        self._count(now, dt, took, x)

    def _count(self, now: float, dt: float, took: float, x: float) -> None:
        """how smoothly it went in here, for the log. whoever reads ``report`` empties it."""
        out = x < 1.0 or not self.pull.inside
        if out or (self._log is not None and self._log["key"] != self.key):
            c, self._log = self._log, None
            if c and c["n"] > 3 * self.hz:
                self.report = (f"{c['key']}: {c['n'] / self.hz:.0f} s, a picture took {c['ms'] / c['n']:.1f} ms and "
                               f"{sorted(c['all'])[int(len(c['all']) * 0.99)]:.1f} at worst, {100 * c['late'] / c['n']:.1f}% of "
                               f"ticks late, {100 * c['tired'] / c['n']:.0f}% at less than the full pace")
        if out:
            return
        c = self._log
        if c is None:
            c = self._log = {"key": self.key, "n": 0, "ms": 0.0, "late": 0, "tired": 0, "all": deque(maxlen=4000)}
        c["n"] += 1
        c["ms"] += took
        c["late"] += dt > 1.5 / self.hz
        c["tired"] += self.slow > 0
        c["all"].append(took)

    def _heard(self, now: float, beat: float) -> float:
        """the beat as you hear it: the music is later when it comes through
        the world."""
        self._beats.append((now, beat))
        late = now - self.stage.behind()
        while len(self._beats) > 1 and self._beats[1][0] <= late:
            self._beats.popleft()
        return self._beats[0][1] if self.stage.behind() else beat

    def _listen(self, now: float, dt: float, x: float, head: np.ndarray) -> None:
        """the music, from where it is in this world to your two ears."""
        self.stage.arm()                    # (its program may only just be there)
        self.stage.set(x)
        if not self.stage.on:
            return
        eye = self.room[:3, :3] @ head[:3, 3] + self.room[:3, 3]
        way = self.place.stage(self.t) - eye
        way /= np.maximum(np.linalg.norm(way, axis=1, keepdims=True), 1e-6)
        if self.parts is None:
            self.parts = way
        self.parts = self.parts + (way - self.parts) * (1.0 - math.exp(-dt / GLIDE_S))
        # you hear this a moment from now, and your head goes on turning
        was, self._nod = self._nod, (now, head[:3, :3].copy())
        look = head[:3, :3]
        if was is not None and 0.0 < now - was[0] < 0.1:
            r = look @ was[1].T
            axis = np.array([r[2, 1] - r[1, 2], r[0, 2] - r[2, 0], r[1, 0] - r[0, 1]]) / 2.0 * (HEAR_S / (now - was[0]))
            a = float(np.linalg.norm(axis))
            if a > 1e-4:
                k, a = axis / a, min(a, 0.35)
                c = np.array([[0, -k[2], k[1]], [k[2], 0, -k[0]], [-k[1], k[0], 0]])
                look = (np.eye(3) + math.sin(a) * c + (1.0 - math.cos(a)) * c @ c) @ look
        ways = self.parts @ self.room[:3, :3] @ look
        self.stage.aim(ways * [1.0, 1.0, -1.0], under.ease(self.lamp), self.key)

    def _hands(self, hands: dict, grips: dict):
        out = []
        for s in SIDES:
            h, g = hands.get(s), grips.get(s)
            if h is None or g is None:
                return None
            out.append(under.Hand(*(float(v) for v in h[:3, 3]), g))
        return tuple(out)

    def reaching(self, hands: dict, head: np.ndarray | None) -> bool:
        """both hands are up, for the sky: the panel isn't what they're after."""
        a, b = (hands.get(s) for s in SIDES)
        if a is None or b is None or head is None:
            return False
        at = tuple(under.Hand(*(float(v) for v in h[:3, 3]), under.Grip(0.0, 0.0)) for h in (a, b))
        return self.pull.could(at, float(head[1, 3])) == "high"

    def _leave(self, now: float) -> None:
        """the dashboard is open or the headset is off your head: you're
        needed elsewhere."""
        if not self.active or now - self._looked < 0.2:
            return
        self._looked = now
        vr = self.vr
        level = self.system.getTrackedDeviceActivityLevel(vr.k_unTrackedDeviceIndex_Hmd)
        off = level in (vr.k_EDeviceActivityLevel_Standby, vr.k_EDeviceActivityLevel_Idle_Timeout)
        if (off or self.ov.isDashboardVisible()) and self.pull.to > 0.0:
            self.pull.go(False, fast=True)

    def _bounds(self) -> float:
        """how near a wall of your play area shows, the way you have it in
        steamvr's own settings. 0: you turned them off there."""
        vr = self.vr

        def ask(read, key):
            got = read(vr.k_pch_CollisionBounds_Section, key)
            return got[0] if isinstance(got, tuple) else got
        try:
            st = vr.VRSettings()
            if int(ask(st.getInt32, vr.k_pch_CollisionBounds_Style_Int32)) == vr.COLLISION_BOUNDS_STYLE_NONE:
                return 0.0
            return max(0.2, min(0.8, float(ask(st.getFloat, vr.k_pch_CollisionBounds_FadeDistance_Float))))
        except Exception:  # noqa: BLE001 - steamvr won't say: the safe side
            return FADE_M

    def _fenced(self) -> None:
        """your play area's walls, where they are. steamvr's own can't be
        counted on to show over us."""
        self.fade_m = self._bounds()
        try:
            if self.fade_m <= 0.0:
                raise LookupError("you have them off")
            got = self.vr.VRChaperone().getPlayAreaRect()
            ok, quad = got if isinstance(got, tuple) else (True, got)
            pts = [np.array([quad.vCorners[i].v[0], quad.vCorners[i].v[2]]) for i in range(4)] if ok else []
        except Exception:  # noqa: BLE001 - no play area set up: steamvr has no walls either
            pts = []
        if len(pts) < 4 or float(np.linalg.norm(pts[0] - pts[2])) < 0.5:
            pts = []
        now = [(pts[i], pts[(i + 1) % 4]) for i in range(len(pts))]
        if len(now) == len(self.fence) and all(
                np.allclose(a, f[1], atol=0.01) and np.allclose(b, f[2], atol=0.01)
                for (a, b), f in zip(now, self.fence)):
            return
        for h, _a, _b in self.fence:
            self._aside(h)
        self.fence = []
        for i, (a, b) in enumerate(now):
            along = b - a
            length = float(np.linalg.norm(along))
            if length < 0.2:
                continue
            h = self._overlay(f"fence.{i}", f"play area {i}", FENCE_ORDER, length)
            self._image(h, fence_face(length))
            x = np.array([along[0], 0.0, along[1]]) / length
            at = (a + b) / 2.0
            z = np.cross(x, [0.0, 1.0, 0.0])
            inward = np.mean(pts, axis=0) - at
            if z[0] * inward[0] + z[2] * inward[1] < 0.0:        # it only has a front
                x, z = -x, -z
            p = np.eye(4)
            p[:3, 0], p[:3, 1], p[:3, 2], p[:3, 3] = x, (0.0, 1.0, 0.0), z, (at[0], FENCE_M / 2.0, at[1])
            self.ov.setOverlayTransformAbsolute(h, self.vr.TrackingUniverseStanding, self._m34(p))
            self.fence.append((h, a, b))

    def _ahead(self) -> float:
        """seconds until what's drawn now is seen."""
        try:
            since = self.system.getTimeSinceLastVsync()
            since = float(since[1] if isinstance(since, (tuple, list)) else since)
            photons = float(self.system.getFloatTrackedDeviceProperty(
                self.vr.k_unTrackedDeviceIndex_Hmd, self.vr.Prop_SecondsFromVsyncToPhotons_Float))
        except Exception:  # noqa: BLE001
            return 2.0 / self.hz
        return max(0.0, min(0.05, 2.0 / self.hz - min(since, 1.0 / self.hz) + photons))

    def _head(self, soon: float) -> np.ndarray | None:
        """where your head will be. steamvr turns the picture the rest of
        the way."""
        vr = self.vr
        poses = (vr.TrackedDevicePose_t * vr.k_unMaxTrackedDeviceCount)()
        self.system.getDeviceToAbsoluteTrackingPose(vr.TrackingUniverseStanding, soon, poses)
        p = poses[vr.k_unTrackedDeviceIndex_Hmd]
        if not p.bPoseIsValid:
            return None
        m = np.eye(4)
        m[:3] = np.ctypeslib.as_array(p.mDeviceToAbsoluteTracking.m)
        return m

    def _hang(self, head: np.ndarray) -> None:
        """everything where it goes, for as long as you're in."""
        self.mid, self.fresh, self._was, self._drew = middle(head), True, None, None
        self.glass = 0.0
        self.hung = (self.room @ np.append(self.mid[:3, 3], 1.0))[:3]
        for o, face in zip(self.far, FACES):
            p = self.mid.copy()
            p[:3, :3] = self.mid[:3, :3] @ face
            self._place(o["h"], p @ geo.translate(0.0, 0.0, -FAR_M))
        floor = lying(self.room)
        for i, o in enumerate(self.floors):
            self._place(o["h"], geo.translate(0.0, LIFT_M[i] + self.place.level, 0.0) @ floor)
        for o in self.slabs:
            self._place(o["h"], standing(self.room, self.place.now_at(o["slab"])))

    def _place(self, h, pose: np.ndarray) -> None:
        self.ov.setOverlayTransformAbsolute(h, self.vr.TrackingUniverseStanding, self._m34(pose))

    def _turning(self, now: float, head: np.ndarray) -> np.ndarray:
        """which way your head turns and how fast, as an axis in the room
        as long as the radians a second."""
        was, self._was = self._was, (now, head[:3, :3].copy())
        if was is None or now <= was[0]:
            return np.zeros(3)
        r = head[:3, :3] @ was[1].T
        axis = np.array([r[2, 1] - r[1, 2], r[0, 2] - r[2, 0], r[1, 0] - r[0, 1]]) / 2.0
        return axis / (now - was[0])                # small turns: the sine is the angle

    def _axes(self, head: np.ndarray, turning: np.ndarray, seconds: float) -> np.ndarray:
        """straight ahead, now and by then."""
        speed = float(np.linalg.norm(turning))
        angle = min(speed * seconds, math.radians(AHEAD_MAX_DEG))
        now = -head[:3, 2]
        if angle < 0.004:
            return now[None, :]
        k = turning / speed
        return np.stack([now * math.cos(a) + np.cross(k, now) * math.sin(a) + k * float(k @ now) * (1 - math.cos(a))
                         for a in (0.0, angle / 2, angle)])

    def _views(self, head: np.ndarray, turning: np.ndarray, seconds: float) -> np.ndarray:
        """every way you look now, and will in so many seconds."""
        spare = math.radians(SPARE_DEG)
        dirs = np.concatenate([grid(e["raw"], spare) @ (head[:3, :3] @ e["offset"][:3, :3]).T for e in self.eyes])
        speed = float(np.linalg.norm(turning))
        angle = min(speed * seconds, math.radians(AHEAD_MAX_DEG))
        if angle < 0.004:
            return dirs
        k = turning / speed
        x = np.array([[0, -k[2], k[1]], [k[2], 0, -k[0]], [-k[1], k[0], 0]])
        out = [dirs]
        for part in (0.5, 1.0):                  # and on the way there: your view sweeps an arc, not a line
            c, s = math.cos(angle * part), math.sin(angle * part)
            out.append(dirs @ (np.eye(3) + s * x + (1.0 - c) * x @ x).T)
        return np.concatenate(out)

    def _near(self, dt: float, x: float, hands: dict, head: np.ndarray) -> None:
        """what the game can't show you any more: your hands, and the walls
        you could walk into."""
        vr = self.vr
        try:
            theirs = bool(self.system.isSteamVRDrawingControllers())
        except Exception:  # noqa: BLE001 - an old steamvr
            theirs = False
        # steamvr draws your controllers over us now and then (while you
        # point at the panel, say). then ours go
        self.ours += ((0.0 if theirs else 1.0) - self.ours) * (1.0 - math.exp(-dt / BEANS_S))
        there = under.ease((x - 0.74) / 0.16)         # once the world has the place where they are
        tint = np.clip(self.colors[0] * 0.35 + 0.65, 0.0, 1.0)
        for h, side in zip(self.beans, SIDES):
            c = hands.get(side)
            if c is not None and there > 0.0:
                role = (vr.TrackedControllerRole_LeftHand if side == "left"
                        else vr.TrackedControllerRole_RightHand)
                a, b = (np.asarray(geo.on_controller(np.eye(4), side, p), dtype=float)[:3] for p in BODY)
                up = (a - b) / np.linalg.norm(a - b)
                # it's flat, so it turns about its own length to face you
                z = c[:3, :3].T @ (head[:3, 3] - c[:3, 3]) - (a + b) / 2.0
                z = z - up * float(z @ up)
                n = float(np.linalg.norm(z))
                if n > 1e-3:
                    p = np.eye(4)
                    p[:3, 1], p[:3, 2], p[:3, 3] = up, z / n, (a + b) / 2.0
                    p[:3, 0] = np.cross(p[:3, 1], p[:3, 2])
                    self.ov.setOverlayTransformTrackedDeviceRelative(
                        h, self.system.getTrackedDeviceIndexForControllerRole(role), self._m34(p))
                    self._tint(h, tint)
            self._fade(h, there * self.ours if c is not None else 0.0)
        at = head[[0, 2], 3]
        for h, a, b in self.fence:
            self._tint(h, np.clip(self.colors[0] * 0.4 + 0.6, 0.0, 1.0))
            self._fade(h, there * closeness(at, a, b, self.fade_m))

    def _tint(self, h, rgb) -> None:
        key = (h, "rgb")
        was = self._alphas.get(key)
        if was is None or float(np.abs(np.asarray(was) - rgb).max()) > 0.01:
            self._alphas[key] = tuple(float(v) for v in rgb)
            self.ov.setOverlayColor(h, *self._alphas[key])

    def _fade(self, h, alpha: float) -> None:
        """how much of an overlay shows. each call is a round trip to the
        compositor, so what's the same isn't said again."""
        on = alpha > 0.002
        if on and abs(self._alphas.get(h, -1.0) - alpha) > 0.002:
            self._alphas[h] = alpha
            self.ov.setOverlayAlpha(h, float(alpha))
        self._see(h, on)

    def _see(self, h, on: bool) -> None:
        if on != (h in self._visible):
            (self._visible.add if on else self._visible.discard)(h)
            if on:
                self.share.shown(h)
            (self.ov.showOverlay if on else self.ov.hideOverlay)(h)

    def _running(self, ages, strengths) -> tuple:
        """the rounds of the floor that something a kick sent out is on."""
        speed, wide, end = self.place.runs
        at = [a * speed for a, p in zip(ages, strengths) if p > 0.03 and a * speed - wide < end]
        return tuple(i for i, o in enumerate(self.floors)
                     if any(r + wide > o["ring"][0] and r - wide < o["ring"][3] for r in at))

    def _turn_is(self, settled: bool, running: tuple = ()) -> tuple[bool, tuple, tuple]:
        """what gets drawn this time: the far walls or not, which rounds of
        the floor, and which of what stands there. settled, a part at a time:
        steamvr turns it with your head by itself, and hardly anything in it
        is fast. What a kick sends out over the floor is (``running``). That
        went in steps of a quarter of a metre near you and half of one further
        off ("choppy ripples", 2026-12-07), so those rounds get 72 pictures a
        second, or one each frame where it's water, and the furthest, where
        it's slow to you, half of that."""
        near, far = (0, 1), (2, 3)
        if self.fresh or not settled:
            # the wave runs across all of it. a floor drawn a frame after the
            # walls had its edge cut off along the horizon
            # what glows and swims comes out of the dark, so it can take turns
            some = (("far",), ("near",))[self._frame // 2 % 2]
            return True, near + far, ("far", "near") if self.fresh or self.place.made != placemod.DRIFT else some
        fast = self.hz >= HALF_RATE_HZ
        k = self._frame % (8 if fast else 4)
        rounds = tuple(i for i in {2: near, 6: near, 3: far}.get(k, ()) if i not in running)
        beat = (2 if fast and not self.place.glints else 1) << self.slow
        for i in running:
            every, turn = ((beat, 0), (beat, 0), (beat, beat // 2), (2 * beat, 2 * beat - 1))[i]
            if self._frame % every == turn:
                rounds += (i,)
        # (without a sky to draw, the walls' turn goes to what stands far off)
        rest = (3, 7) if self.place.cube else (0, 4)
        return (k in (0, 4), rounds, ("far",) if k in rest else ("near",) if k in (1, 5) else ())

    def _draw(self, now: float, x: float, hands: dict) -> None:
        # when you'll see this. the headset's own clock goes by it, ours is a little early or late each time
        soon = self._ahead()
        head = self._head(soon)
        if head is None:
            return
        self.gl.ctx.makeCurrent(self.gl.surface)
        dt = 1.0 / self.hz if self._drew is None else min(0.1, max(0.0, now - self._drew))
        self._drew = now
        n, f, v = self.place, self.feel, self.place.cover(x)
        self._near(dt, x, hands, head)
        settled = self.pull.inside and x > 0.9995
        # shut, the floor turns to glass over the same sky. on the way out it's
        # solid again before the wave opens
        self.glass = min(1.0, self.glass + dt / GLASS_S) if settled else self.glass
        glass = under.ease(self.glass) * under.ease((v - 0.96) / 0.04) if n.glassy else float(n.clear)
        if v < 0.96:
            self.glass = 0.0
        ages = f.ages(now + soon)
        walls, rounds, solid = self._turn_is(settled and self.lamp in (0.0, 1.0), self._running(ages, f.power))
        if walls and (settled or self._frame % 2):
            n.step(self.t)
        n.begin(t=self.t + soon, kicks=ages, strengths=f.power, energy=f.energy, pulse=f.beat, drop=f.drop,
                colors=self.colors, fwd=(math.sin(n.front), math.cos(n.front)), cover=v, edge=under.edge(v),
                glass=glass, lamp=under.ease(self.lamp))
        turning = self._turning(now, head)
        eye = (self.room @ np.append(head[:3, :3] @ self.between + head[:3, 3], 1.0))[:3]
        drawn: list = []
        if walls and (n.cube or v < 1.0 or self.fresh):
            frames = self.mid[:3, :3] @ FACES
            look = [(0, 0, self.px, self.px)] * len(FACES) if self.fresh else sees(
                self._views(head, turning, AHEAD_S[0]), frames, self.px)
            if not self.fresh:
                # and the whole of one in turn, so nothing is ever long out of
                # date, wherever you look next. while the wave moves, often
                self._turns += 1
                if self._turns % (2 if v < 1.0 else OTHERS_EVERY) == 0:
                    self._other = (self._other + 1) % len(FACES)
                    look[self._other] = (0, 0, self.px, self.px)
            for o, frame, part in zip(self.far, frames, look):
                if part is not None:
                    n.wall(o["pic"], o["px"], look=self.room[:3, :3] @ frame, eye=self.hung, lap=LAP, see=part)
                    drawn.append(o)
        ways = self._views(head, turning, AHEAD_S[1]) @ self.room[:3, :3].T if rounds else None
        # a round of floor all over again, now and then. while the wave moves, often
        whole = self._frame // 2 % 8 / 2.0
        if v >= 1.0:
            whole = min(rounds, key=self._whole.__getitem__, default=0)
            if rounds and now - self._whole[whole] > WHOLE_S:
                self._whole[whole] = now
            else:
                whole = -1
        for i in rounds:
            o = self.floors[i]
            part = (0, 0, o["px"], o["px"])
            if not self.fresh and whole != i:
                part = treads(ways, eye - [0.0, n.level, 0.0], o["size"], o["px"])
            if part is not None:
                n.floor(o["pic"], o["px"], size=o["size"], ring=o["ring"], eye=eye,
                        pix=1.0 / self.density, see=part)
                drawn.append(o)
        if solid and self.slabs:
            # the ones you see or are about to, and one more in turn
            axes = self._axes(head, turning, AHEAD_S[1]) @ self.room[:3, :3].T
            self._stand = (self._stand + 1) % len(self.slabs)
            now_at = [n.now_at(o["slab"]) for o in self.slabs]
            if self._spots is None or self._spots[0] is not self.slabs or any(s.moves for s in now_at):
                self._spots = (self.slabs, spots(now_at))
            seen = faces(self._spots[1], eye, axes)
            for i, (o, s) in enumerate(zip(self.slabs, now_at)):
                if self.fresh or i == self._stand or (("far" if s.far else "near") in solid and seen[i]):
                    n.slab(o["pic"], o["px"], s, eye=eye, pix=1.0 / self.density)
                    drawn.append(o)
                    if s.moves:
                        self._place(o["h"], standing(self.room, s))
        n.end()
        self.gl.ctx.functions().glFlush()
        for o in drawn:
            self._give(o["h"], int(o["pic"].texture()))
        self.fresh = False
        if not self.shown:
            self._show(True)               # with everything's first picture in it
        elif not n.cube and (v < 1.0) != (self.far[0]["h"] in self._visible):
            for o in self.far:             # they have the wave's spray. shut, nobody sees them
                self._see(o["h"], v < 1.0)
        self._shade(self._behind(v))

    def _behind(self, v: float) -> float:
        """how dark the game is. closed, a world of solid things has black
        behind it: where a far wall meets the water, a hair of the game came
        through (5 % of it, 2026-12-06). the others are closed by themselves."""
        if self.veil > 0:
            self.veil -= 1                       # there was only the card, and the world comes up before it
            return 1.0
        return self.place.dim(v) if v < 1.0 else float(not self.place.cube)

    def _shade(self, dim: float) -> None:
        self._fade(self.shade, dim)
        self.shaded = self.shade in self._visible

    def _give(self, handle, texture: int) -> None:
        tex = self.vr.Texture_t()
        tex.handle = texture
        tex.eType, tex.eColorSpace = self.vr.TextureType_OpenGL, self.vr.ColorSpace_Gamma
        self.ov.setOverlayTexture(handle, tex)

    def _show(self, on: bool) -> None:
        self.shown = on
        for o in self.far:
            self._see(o["h"], on and (self.place.cube or self.pull.x < 1.0))
        for o in self.floors + self.slabs:
            self._see(o["h"], on)
        if not on:
            for h in [self.shade, *self.beans, *(f[0] for f in self.fence)]:
                self._see(h, False)
            self.shaded = False

    def destroy(self) -> None:
        """steamvr's gone or going; the gl context is still ours."""
        self.sound.close()
        self.stage.close()
        self.whoosh.close()
        try:
            for o in self.far + self.floors + self.slabs + self.come_slabs:
                px = o["px"]
                self._aside(o["h"], float(px[0] * px[1] if isinstance(px, tuple) else px * px))
            for h in self.beans + [f[0] for f in self.fence] + ([self.shade] if self.shade is not None else []):
                self._aside(h)
        except Exception:  # noqa: BLE001 - steamvr may already be gone, and all of them with it
            pass
        for tex in self.kept:
            self.gl.drop(tex)
        if self.place is not None and self.gl.ctx.makeCurrent(self.gl.surface):
            if self.coming is not None:
                self.coming.release()
                self.coming = None
            for o in self.far + self.floors + self.slabs + self.come_slabs:
                o["pic"] = None
            self.place.release()
            self.gl.ctx.doneCurrent()
        self.far, self.floors, self.beans, self.fence, self.kept, self.shade = [], [], [], [], [], None
        self.slabs, self.come_slabs = [], []
