"""A place you can go under to: what all of them do (places.py has the
places, worlds/ their shaders).

It has to run on top of a game, so almost nothing is worked out while you
look at it:

* once, before it's ever shown, a place draws what never changes into
  pictures of its own (its ``bakes``).
* what changes slowly, a slice a frame (``step``).
* as you look: the far walls and the floor (world.py says which part of
  which, and when), from those pictures, with the cover's colours, the kick
  and the wave's edge put in there. Both eyes share all of it: the walls are
  too far off to differ, and the floor lies where a floor lies.

Everything runs on the vr thread, in its context. Qt's own gl wrappers do
the work, so the plugin needs nothing besides tide.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np

from . import under
from .space import Echo

HERE = Path(__file__).resolve().parent / "worlds"
VERT = ("out vec2 uv;\nvoid main(){vec2 p=vec2((gl_VertexID<<1)&2,gl_VertexID&2);"
        "uv=p;gl_Position=vec4(p*2.-1.,0,1);}")
NOISE_PX = 512

GL_TRIANGLES, GL_TEXTURE_2D, GL_TEXTURE0 = 0x0004, 0x0DE1, 0x84C0
GL_RGBA8, GL_RGBA16F = 0x8058, 0x881A
GL_SCISSOR_TEST, GL_BLEND, GL_DEPTH_TEST = 0x0C11, 0x0BE2, 0x0B71
GL_LINEAR, GL_LINEAR_MIPMAP_LINEAR, GL_REPEAT, GL_CLAMP_TO_EDGE = 0x2601, 0x2703, 0x2901, 0x812F
GL_MIN, GL_MAG, GL_WRAP_S, GL_WRAP_T, GL_ANISO = 0x2801, 0x2800, 0x2802, 0x2803, 0x84FE
WALL, FLOOR, SLAB, DRIFT = "wall", "floor", "slab", "drift"


@dataclass(frozen=True)
class Slab:
    """a solid piece of a place, flat, where it really is: a corner, and from
    there its whole width and its whole height, in metres in the world. Its
    front is the side you see when ``u`` goes to your right and ``v`` up."""

    key: str
    org: tuple
    u: tuple
    v: tuple
    px: tuple                  # pixels across and up, for world.MAX_DENSITY
    order: int = 1             # steamvr draws by this, so: further off, earlier
    kind: int = 0              # what the place's shader makes of it
    far: bool = False          # one of the hall's outer walls, not something in it
    reads: str = ""            # a picture only it needs
    moves: bool = False        # it isn't where this says for long: Place.now_at

    @property
    def front(self) -> np.ndarray:
        n = -np.cross(self.u, self.v)                 # the world counts z forward
        return n / np.linalg.norm(n)


class Place:
    """``warm()`` until it says True, then each frame ``step()``, ``begin()``,
    any ``wall()`` and ``floor()``, and ``end()``. The caller has the context
    current."""

    key = ""                   # its shader is worlds/<key>.glsl
    label = ""
    front = 0.0                # the way it faces you: radians from its z
    t0 = 160.0                 # the moment it starts at
    bakes: tuple = ()          # what ``bake`` is asked for, one a call
    uses: dict = {}            # its shader's pictures: uniform -> name
    cube = True                # its sky is on the six far walls. if not, they only have the wave's spray
    glassy = True              # its floor lets what's mirrored in it through, once the wave has closed
    clear = False              # or whatever lies under it, always: water
    level = 0.0                # how high that floor is
    slabs: tuple = ()          # and what stands in it
    made = SLAB                # solid, or see-through and glowing (DRIFT)
    # how it comes over you is in its shader. here: how far that is by how far
    # you've pulled (so its best part is before your eyes), and how dark the
    # game gets behind it
    cover = staticmethod(under.cover)
    dark = 0.42
    # what a kick sends out over its floor: metres a second, how far before and
    # behind that there's anything of it, and how far it gets
    runs = (8.0, 1.5, 57.0)
    glints = False             # it's on water, and what that mirrors is as thin as a pixel: every frame counts
    # what it sounds like (space.py): how it answers, and where the song's
    # parts are: the voice, then those round you on the left (near it, beside
    # you, behind you, above), then on the right. degrees to the right of where
    # it faces you, and up
    echo = Echo()
    sides = ((0.0, 8.0), (-58.0, 14.0), (-103.0, 8.0), (-152.0, 14.0), (-75.0, 56.0),
             (58.0, 14.0), (103.0, 8.0), (152.0, 14.0), (75.0, 56.0))

    @classmethod
    def dim(cls, v: float) -> float:
        return cls.dark * under.ease(v / 0.75)

    def __init__(self, ctx) -> None:
        from PySide6.QtOpenGL import QOpenGLVertexArrayObject
        self.gl = ctx.extraFunctions()
        self.vao = QOpenGLVertexArrayObject()
        self.vao.create()
        self.tex: dict[str, object] = {}         # name -> QOpenGLFramebufferObject
        self.progs: dict[str, object] = {}
        self.todo = self._list()
        self.spots: dict[str, dict[str, int]] = {}
        self.now: dict = {}
        self.known: dict = {}                    # slabs, their numbers
        self.using: str | None = None

    def _list(self) -> list:
        return ["noise", *self.bakes, FLOOR, WALL, *([self.made] if self.slabs else [])]

    # ---- what a place may have of its own ----

    def bake(self, what, t: float) -> None:
        """draw one of ``bakes``."""

    def step(self, t: float) -> None:
        """a little more of whatever changes slowly."""

    def shows(self) -> dict:
        """its pictures, as they are now: uniform -> name."""
        return self.uses

    def tell(self, p, at) -> None:
        """uniforms only it has."""

    def stage(self, t: float) -> np.ndarray:
        """where the song's parts are in the world, (9, 3). far off, unless a
        place knows better."""
        a = np.radians(np.array(self.swing(t), float))
        way = a[:, 0] + self.front
        return 500.0 * np.stack([np.sin(way) * np.cos(a[:, 1]), np.sin(a[:, 1]), np.cos(way) * np.cos(a[:, 1])], axis=1)

    def swing(self, t: float) -> tuple:
        """``sides``, as they are now."""
        return self.sides

    def now_at(self, s: Slab) -> Slab:
        """where one that moves is, as of the last ``begin``."""
        return s

    # ---- pieces ----

    def _prog(self, name: str):
        p = self.progs.get(name)
        if p is None:
            from PySide6.QtOpenGL import QOpenGLShader, QOpenGLShaderProgram
            head = (HERE / "common.glsl").read_text(encoding="utf-8")
            if name in (WALL, FLOOR, SLAB, DRIFT):
                head += "".join((HERE / f).read_text(encoding="utf-8") for f in ("kit.glsl", f"{self.key}.glsl"))
            version, rest = head.split("\n", 1)
            p = QOpenGLShaderProgram()
            ok = (p.addShaderFromSourceCode(QOpenGLShader.Vertex, f"{version}\n{VERT}")
                  and p.addShaderFromSourceCode(
                      QOpenGLShader.Fragment,
                      f"{version}\n{rest}\n{(HERE / (name + '.frag')).read_text(encoding='utf-8')}")
                  and p.link())
            if not ok:
                raise RuntimeError(f"{name} shader: {p.log()[:400]}")
            self.progs[name] = p
        return p

    def _target(self, name: str, w: int, h: int, fmt: int, *, mips: bool, repeat: str):
        t = self.tex.get(name)
        if t is None:
            from PySide6.QtCore import QSize
            from PySide6.QtOpenGL import QOpenGLFramebufferObject, QOpenGLFramebufferObjectFormat
            f = QOpenGLFramebufferObjectFormat()
            f.setInternalTextureFormat(fmt)
            f.setMipmap(mips)
            t = QOpenGLFramebufferObject(QSize(w, h), f)
            if not t.isValid():
                raise RuntimeError(f"no {w}x{h} render target")
            gl = self.gl
            gl.glBindTexture(GL_TEXTURE_2D, t.texture())
            gl.glTexParameteri(GL_TEXTURE_2D, GL_MIN, GL_LINEAR_MIPMAP_LINEAR if mips else GL_LINEAR)
            gl.glTexParameteri(GL_TEXTURE_2D, GL_MAG, GL_LINEAR)
            gl.glTexParameteri(GL_TEXTURE_2D, GL_WRAP_S, GL_REPEAT if "s" in repeat else GL_CLAMP_TO_EDGE)
            gl.glTexParameteri(GL_TEXTURE_2D, GL_WRAP_T, GL_REPEAT if "t" in repeat else GL_CLAMP_TO_EDGE)
            if mips and name != "noise":
                gl.glTexParameteri(GL_TEXTURE_2D, GL_ANISO, 8)
            self.tex[name] = t
        return t

    def _mips(self, t) -> None:
        self.gl.glBindTexture(GL_TEXTURE_2D, t.texture())
        self.gl.glGenerateMipmap(GL_TEXTURE_2D)

    def _bind(self, p, names: dict) -> None:
        for unit, (uniform, tex) in enumerate(names.items()):
            self.gl.glActiveTexture(GL_TEXTURE0 + unit)
            self.gl.glBindTexture(GL_TEXTURE_2D, self.tex[tex].texture())
            p.setUniformValue1i(p.uniformLocation(uniform), unit)
        self.gl.glActiveTexture(GL_TEXTURE0)

    def _quad(self, target, w: int, h: int) -> None:
        gl = self.gl
        target.bind()
        gl.glViewport(0, 0, w, h)
        gl.glDisable(GL_BLEND)
        gl.glDisable(GL_DEPTH_TEST)
        self.vao.bind()
        gl.glDrawArrays(GL_TRIANGLES, 0, 3)
        self.vao.release()

    def picture(self, name: str, shader: str, w: int, h: int, fmt: int = GL_RGBA16F, *, mips: bool = True,
                repeat: str = "", reads: dict | None = None, part: tuple = (0, 1), **uniforms) -> None:
        """draw a picture once. ``part``: (which, of how many) strips, for one
        that takes long."""
        target = self._target(name, w, h, fmt, mips=mips, repeat=repeat)
        p = self._prog(shader)
        p.bind()
        self._bind(p, reads or {})
        for k, v in uniforms.items():
            if isinstance(v, (tuple, list)):
                p.setUniformValue(p.uniformLocation(k), *(float(x) for x in v))
            else:
                p.setUniformValue1f(p.uniformLocation(k), float(v))
        i, n = part
        self.gl.glEnable(GL_SCISSOR_TEST)
        self.gl.glScissor(0, h * i // n, w, h * (i + 1) // n - h * i // n)
        self._quad(target, w, h)
        self.gl.glDisable(GL_SCISSOR_TEST)
        if mips and i == n - 1:
            self._mips(target)

    def warm(self, t: float) -> bool:
        """one piece of the getting ready a call. True once it can be drawn:
        the pull waits for that, so nothing stutters or fills in late."""
        if not self.todo:
            return True
        what = self.todo.pop(0)
        if what == "noise":
            self.picture("noise", "noise", NOISE_PX, NOISE_PX, repeat="st")
        elif what in (WALL, FLOOR, SLAB, DRIFT):
            self._prog(what)
        else:
            self.bake(what, t)
        self._done()
        return not self.todo

    def _done(self) -> None:
        from PySide6.QtOpenGL import QOpenGLFramebufferObject
        QOpenGLFramebufferObject.bindDefault()

    # ---- what you see ----

    def begin(self, **now) -> None:
        """what's the same for every picture of this frame (``_set``)."""
        self.now = now
        self.using = None
        self.gl.glEnable(GL_SCISSOR_TEST)

    def _use(self, name: str):
        p = self._prog(name)
        if self.using != name:
            self.using = name
            p.bind()
            self._set(p, self._at(name), **self.now)
        return p, self._at(name)

    def _set(self, p, at, *, t: float, kicks, strengths, energy: float, pulse: float, drop: float,
             colors, fwd, cover: float, edge: float, glass: float, lamp: float = 1.0) -> None:
        self._bind(p, {"noise": "noise", **self.shows()})
        ago, hard = (*kicks, *(60.0,) * 8)[:8], (*strengths, *(0.0,) * 8)[:8]
        for name, v in (("K[0]", ago[:4]), ("K[1]", ago[4:]), ("KS[0]", hard[:4]), ("KS[1]", hard[4:]),
                        ("C1", colors[0]), ("C2", colors[1]), ("C3", colors[2]), ("fwd", fwd)):
            p.setUniformValue(at(name), *(float(x) for x in v))
        for name, v in (("T", t), ("E", energy), ("P", pulse), ("D", drop), ("V", cover), ("VG", edge),
                        ("glass", glass), ("lamp", lamp)):
            p.setUniformValue1f(at(name), float(v))
        self.tell(p, at)

    def _at(self, prog: str):
        """uniform places, looked up once."""
        known = self.spots.setdefault(prog, {})

        def at(name: str) -> int:
            if name not in known:
                known[name] = self._prog(prog).uniformLocation(name)
            return known[name]
        return at

    def _part(self, target, px: int, see) -> None:
        x0, y0, x1, y1 = see or (0, 0, px, px)
        self.gl.glScissor(x0, y0, x1 - x0, y1 - y0)
        self._quad(target, px, px)

    def wall(self, target, px: int, *, look: np.ndarray, eye, lap: float, see=None) -> None:
        """a far wall, or the part of it in ``see`` (left, bottom, right,
        top, in pixels). ``look``: its own frame to the world."""
        from PySide6.QtGui import QMatrix3x3
        p, at = self._use(WALL)
        p.setUniformValue(at("look"), QMatrix3x3([float(v) for v in np.asarray(look).reshape(9)]))
        p.setUniformValue(at("eye"), *(float(x) for x in eye))
        p.setUniformValue1f(at("lap"), float(lap))
        p.setUniformValue1f(at("pix"), 2.0 * lap / px)
        self._part(target, px, see)

    def floor(self, target, px: int, *, size: float, ring, eye, pix: float, see=None) -> None:
        """one round of the floor, ``size`` metres across."""
        p, at = self._use(FLOOR)
        p.setUniformValue1f(at("size"), float(size))
        p.setUniformValue(at("ring"), *(float(x) for x in ring))
        p.setUniformValue(at("eye"), *(float(x) for x in eye))
        p.setUniformValue1f(at("pix"), float(pix))
        self._part(target, px, see)

    def slab(self, target, px: tuple, s: Slab, *, eye, pix: float) -> None:
        """a solid piece, all of it: they aren't big."""
        p, at = self._use(self.made)
        k = self.known.get(s.key)
        if k is None or k[0] is not s:
            k = self.known[s.key] = (s, [(n, *(float(x) for x in v)) for n, v in
                                         (("org", s.org), ("along", s.u), ("up", s.v), ("face", s.front))])
        for name, x, y, z in k[1]:
            p.setUniformValue(at(name), x, y, z)
        p.setUniformValue(at("eye"), *(float(x) for x in eye))
        p.setUniformValue1i(at("kind"), s.kind)
        p.setUniformValue1f(at("pix"), float(pix))
        if s.reads:
            self.gl.glActiveTexture(GL_TEXTURE0 + 7)
            self.gl.glBindTexture(GL_TEXTURE_2D, self.tex[s.reads].texture())
            self.gl.glActiveTexture(GL_TEXTURE0)
        p.setUniformValue1i(at("own"), 7)
        self.gl.glScissor(0, 0, *px)
        self._quad(target, *px)

    def end(self) -> None:
        self.gl.glDisable(GL_SCISSOR_TEST)
        self._done()

    def release(self) -> None:
        """the context is current and about to be let go."""
        self.tex.clear()
        self.progs.clear()
        self.spots.clear()
        self.vao.destroy()
        self.todo = self._list()
