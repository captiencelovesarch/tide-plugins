"""The menu's controls: a button, a slider, a row of choices, the covers
they share, and the base of everything that scrolls.

They're plain QWidgets that paint themselves and never call update(): the
panel is never on a screen, so qt would paint it a second time into a
window nobody sees. ``touch()`` tells the panel something on it looks
different, and the panel draws itself into a frame when it gets to it.
"""
from __future__ import annotations

import time
from collections import OrderedDict

import shiboken6
from PySide6.QtCore import QObject, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPixmap
from PySide6.QtWidgets import QWidget

from .look import Look, ease_out, mix, shaped, text


class Part(QWidget):
    """something on the panel. ``hot``: it can be pressed, so a press that
    just misses it counts (pointer.py)."""

    hot = False

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.look: Look | None = None

    def touch(self) -> None:
        win = self.window()
        if hasattr(win, "touched"):
            win.touched(self)

    def restyle(self, look: Look) -> None:
        self.look = look

    def claims(self, _pos: QPointF) -> bool:
        """a drag that starts here is this widget's, not a scroll"""
        return False


class Button(Part):
    """``icon`` and / or ``label``. ``stack`` puts the icon over the label.
    ``face``: what brutalist shows in the icon's place, one of tide's
    glyphs, so the user's glyph pack is in here too."""

    clicked = Signal()
    pressed = Signal()
    released = Signal()
    hot = True

    def __init__(self, parent=None, *, icon: str = "", label: str = "", face: str = "",
                 stack: bool = False, radius: int = 20, quiet: bool = False, px: int = 24,
                 icon_px: int = 0, disc: bool = False, left: bool = False) -> None:
        super().__init__(parent)
        self.icon, self.label, self.face = icon, label, face
        self.stack, self.radius, self.quiet, self.px = stack, radius, quiet, px
        self.icon_px, self.disc, self.left = icon_px, disc, left
        self.words: str | None = None      # text that isn't a label of ours, as it is
        self.sub = ""                      # a quieter line under the label
        self.faint = False
        self.away = False                  # a page's button the header leaves out for now
        self.on = self.over = self.down = False

    # ---- state ----

    def set_on(self, on: bool) -> None:
        if bool(on) != self.on:
            self.on = bool(on)
            self.touch()

    def set_face(self, icon: str | None = None, face: str | None = None,
                 label: str | None = None) -> None:
        new = (self.icon if icon is None else icon, self.face if face is None else face,
               self.label if label is None else label)
        if new != (self.icon, self.face, self.label):
            self.icon, self.face, self.label = new
            self.touch()

    def set_enabled(self, on: bool) -> None:
        if bool(on) != self.isEnabled():
            self.setEnabled(bool(on))
            self.down = self.over = False
            self.touch()

    def click(self) -> None:
        if self.isEnabled():
            self.clicked.emit()

    # ---- pointer ----

    def enterEvent(self, _e) -> None:
        self.over = True
        self.touch()

    def leaveEvent(self, _e) -> None:
        self.over = False
        self.touch()

    def mousePressEvent(self, _e) -> None:
        self.down = True
        self.pressed.emit()
        self.touch()

    def mouseMoveEvent(self, e) -> None:
        if not e.buttons():
            return
        inside = self.rect().contains(e.position().toPoint())
        if inside != self.down:
            self.down = inside
            self.touch()

    def mouseReleaseEvent(self, e) -> None:
        was, self.down = self.down, False
        self.touch()
        self.released.emit()
        if was and self.rect().contains(e.position().toPoint()):
            self.clicked.emit()

    # ---- paint ----

    def paintEvent(self, _e) -> None:
        look = self.look
        if look is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect())
        if not self.isEnabled():
            p.setOpacity(0.35)
        if self.disc and look.modern:
            ground = look.accent if self.down else (mix(look.fg, look.accent, 0.35) if self.over
                                                    else look.fg)
            look.box(p, r, r.height() / 2, ground)
            ink = look.on_accent if self.down else look.bg
        else:
            ink = look.control(p, r, self.radius, over=self.over and self.isEnabled(),
                               down=self.down, on=self.on, quiet=self.quiet)
        self._content(p, r, ink)
        p.end()

    def _content(self, p: QPainter, r: QRectF, ink: str) -> None:
        look = self.look
        label = self.words if self.words is not None else (look.say(self.label) if self.label else "")
        if self.faint and not self.down:
            ink = look.dim
        glyph = look.ctx.theme.glyph(self.face) if self.face and not look.modern else ""
        side = self.icon_px or round(min(r.width(), r.height()) * (0.4 if self.stack else 0.46))
        pix = None if glyph or not self.icon else look.icon(self.icon, side, ink)
        font = look.font(self.px, True)
        if self.stack:
            if pix is not None:
                line = self.px * 1.3
                gap = max(0.0, min(5.0, (r.height() - side - line) * 0.2))
                top = (r.height() - side - gap - line) / 2
                p.drawPixmap(QPointF(r.center().x() - side / 2 + 0.5, top), pix)
                text(p, QRectF(0, top + side + gap, r.width(), line), font, ink, label, Qt.AlignCenter)
            else:
                text(p, r, font, ink, label, Qt.AlignCenter)
            return
        if glyph and not label:
            # on the ink's own middle: these sit anywhere in their line
            big = look.font(round(min(r.width(), r.height()) * 0.46), True)
            ink_box = look.metrics(big).tightBoundingRect(glyph)
            p.setFont(big)
            p.setPen(QColor(ink))
            p.drawText(r.center() - ink_box.center(), glyph)
            return
        if not label:
            if pix is not None:
                p.drawPixmap(QPointF(r.center().x() - side / 2 + 0.5,
                                     r.center().y() - side / 2 + 0.5), pix)
            return
        gap = 14 if pix is not None else 0
        wide = (side if pix is not None else 0) + gap
        room = r.width() - wide - (36 if self.left else 20)
        label = look.elide(label, font, room)
        total = wide + look.metrics(font).horizontalAdvance(label)
        x = 22.0 if self.left else (r.width() - total) / 2
        if pix is not None:
            p.drawPixmap(QPointF(x, r.center().y() - side / 2 + 0.5), pix)
        box = QRectF(x + wide, 0, r.width() - x - wide, r.height())
        if self.sub:
            small = look.font(self.px - 4)
            text(p, box.adjusted(0, 0, 0, -r.height() * 0.36), font, ink, label)
            soft = ink if self.down else look.fg if self.over or self.on else look.dim
            text(p, box.adjusted(0, r.height() * 0.4, 0, 0), small, soft,
                 look.elide(look.say(self.sub), small, box.width() - 14))
        else:
            text(p, box, font, ink, label)


class Slider(Part):
    """0..1 along a fat bar. pressing anywhere jumps there: the old one
    only moved if you caught its handle."""

    moved = Signal(float)          # while you drag, and on the press
    dropped = Signal(float)        # when you let go
    hot = True

    PAD = 18                       # the handle's room at each end

    def __init__(self, parent=None, *, blocks: int = 30) -> None:
        super().__init__(parent)
        self.value = 0.0
        self.over = self.held = False
        self.blocks = blocks
        self.snaps: tuple[float, ...] = ()      # places it catches on
        self.marks: tuple[float, ...] = ()      # drawn as dots

    def claims(self, _pos) -> bool:
        return self.isEnabled()

    def set_value(self, v: float) -> None:
        v = min(1.0, max(0.0, float(v)))
        if not self.held and abs(v - self.value) > 5e-4:
            self.value = v
            self.touch()

    def set_enabled(self, on: bool) -> None:
        if bool(on) != self.isEnabled():
            self.setEnabled(bool(on))
            self.held = self.over = False
            self.touch()

    def _to(self, x: float) -> None:
        v = min(1.0, max(0.0, (x - self.PAD) / max(1.0, self.width() - 2 * self.PAD)))
        for s in self.snaps:
            if abs(v - s) * self.width() < 12:
                v = s
        if v != self.value:
            self.value = v
            self.touch()
        self.moved.emit(v)

    def enterEvent(self, _e) -> None:
        self.over = True
        self.touch()

    def leaveEvent(self, _e) -> None:
        self.over = False
        self.touch()

    def mousePressEvent(self, e) -> None:
        self.held = True
        self._to(e.position().x())
        self.touch()

    def mouseMoveEvent(self, e) -> None:
        if self.held:
            self._to(e.position().x())

    def mouseReleaseEvent(self, e) -> None:
        if not self.held:
            return
        self.held = False
        self.touch()
        if e.position().x() > -5000:            # not a press that was called off
            self.dropped.emit(self.value)

    def paintEvent(self, _e) -> None:
        look = self.look
        if look is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if not self.isEnabled():
            p.setOpacity(0.35)
        w, h = self.width(), self.height()
        span = w - 2 * self.PAD
        x = self.PAD + span * self.value
        lively = self.over or self.held
        if not look.modern:
            self._blocks(p, look, w, h, lively)
            p.end()
            return
        t = 18 if lively else 14
        bar = QRectF(self.PAD - t / 2, h / 2 - t / 2, span + t, t)
        look.box(p, bar, t / 2, look.hover if lively else look.groove)
        look.box(p, QRectF(bar.left(), bar.top(), x - bar.left() + t / 2, t), t / 2, look.accent)
        p.setPen(Qt.NoPen)
        for m in self.marks:
            p.setBrush(QColor(look.on_accent if m < self.value else look.dim))
            p.drawEllipse(QPointF(self.PAD + span * m, h / 2), 2.6, 2.6)
        r = 18 if self.held else (16 if lively else 13)
        p.setBrush(QColor(look.bg))
        p.drawEllipse(QPointF(x, h / 2), r + 3, r + 3)
        p.setBrush(QColor(look.accent if self.held else look.fg))
        p.drawEllipse(QPointF(x, h / 2), r, r)
        p.end()

    def _blocks(self, p: QPainter, look: Look, w: int, h: int, lively: bool) -> None:
        """tide's [▮▮▮▯▯] bar"""
        n = self.blocks
        left, right = 12.0, w - 12.0
        pitch = (right - left) / n
        tall = 30 if lively else 24
        lit = self.value * n
        pen = QColor(look.fg if lively else look.dim)
        for x, d in ((2.0, 1), (w - 2.0, -1)):
            p.fillRect(QRectF(min(x, x + 2 * d), h / 2 - tall / 2 - 5, 2, tall + 10), pen)
            for y in (h / 2 - tall / 2 - 5, h / 2 + tall / 2 + 3):
                p.fillRect(QRectF(min(x, x + 7 * d), y, 7, 2), pen)
        for i in range(n):
            r = QRectF(round(left + i * pitch) + 1, h / 2 - tall / 2, max(3.0, round(pitch) - 4), tall)
            if i < lit:
                p.fillRect(r, QColor(look.accent if not self.held else look.fg))
            else:
                p.setPen(QColor(look.line))
                p.setBrush(Qt.NoBrush)
                p.drawRect(r.adjusted(0.5, 0.5, -0.5, -0.5))


class Choices(Part):
    """a row of buttons, one of them picked. ``values``: (value, label)."""

    picked = Signal(object)

    def __init__(self, parent, values, *, px: int = 22, gap: int = 10) -> None:
        super().__init__(parent)
        self.gap = gap
        self.buttons: list[tuple[object, Button]] = []
        for value, label in values:
            b = Button(self, label=label, px=px, radius=18)
            b.clicked.connect(lambda v=value: self.picked.emit(v))
            self.buttons.append((value, b))

    def select(self, value) -> None:
        for v, b in self.buttons:
            b.set_on(v == value)

    def restyle(self, look: Look) -> None:
        super().restyle(look)
        for _v, b in self.buttons:
            b.restyle(look)

    def _wants(self) -> list[float]:
        m = self.look.metrics(self.look.font(self.buttons[0][1].px, True))
        return [m.horizontalAdvance(self.look.say(b.label)) + 36 for _v, b in self.buttons]

    def natural(self) -> float:
        """how wide it is with every label whole"""
        return sum(self._wants()) + self.gap * (len(self.buttons) - 1)

    def resizeEvent(self, _e) -> None:
        """the width shared out by how long each label is, so five choices
        fit where equal ones wouldn't"""
        n = len(self.buttons)
        if not n or self.look is None:
            return
        want = self._wants()
        spare = (self.width() - self.gap * (n - 1) - sum(want)) / n
        x = 0.0
        for w, (_v, b) in zip(want, self.buttons):
            b.setGeometry(round(x), 0, round(w + spare), self.height())
            x += w + spare + self.gap


# ---------------------------------------------------------------------------
# covers
# ---------------------------------------------------------------------------

class Covers(QObject):
    """covers at the size they're drawn, rounded, kept. the lists ask for
    the ones in view on every paint; loading happens one at a time between
    frames, newest first, and one that has scrolled away by its turn is
    dropped. a fling through 500 songs loads the dozen you stop at."""

    KEEP = 320
    STEP_MS = 12

    arrived = Signal(str)

    def __init__(self, ctx) -> None:
        super().__init__()
        self.ctx = ctx
        self._pix: OrderedDict = OrderedDict()
        self._want: OrderedDict = OrderedDict()      # key -> when it was last asked for
        self._asked: set = set()
        self._timer = QTimer(self)
        self._timer.setInterval(self.STEP_MS)
        self._timer.timeout.connect(self._step)

    def get(self, url: str, px: int, radius: float) -> QPixmap | None:
        if not url:
            return None
        key = (url, px, round(radius))
        pix = self._pix.get(key)
        if pix is not None:
            self._pix.move_to_end(key)
            return pix
        if key not in self._asked:
            self._want[key] = time.monotonic()
            self._want.move_to_end(key)
            if not self._timer.isActive():
                self._timer.start()
        return None

    def _step(self) -> None:
        now = time.monotonic()
        late = bool(self._want)
        while self._want:
            key, when = self._want.popitem()
            if now - when < 0.4:
                self._asked.add(key)
                self.ctx.track.art(key[0], lambda img, k=key: self._got(k, img))
                return
        self._timer.stop()
        if late:
            # tide was busy for that long, not you scrolling past: another
            # look asks again for what's still in view
            self.arrived.emit("")

    def _got(self, key: tuple, img) -> None:
        # it can come after the panel went: a page of late covers used to
        # switch the plugin off (2026-11-04)
        if not shiboken6.isValid(self):
            return
        if img is None or img.isNull():
            return                                   # it stays asked: a dead link isn't retried
        self._asked.discard(key)
        url, px, radius = key
        pix = QPixmap.fromImage(fitted(img, px))
        self._pix[key] = shaped(pix, radius) if radius else pix
        while len(self._pix) > self.KEEP:
            self._pix.popitem(last=False)
        self.arrived.emit(url)


def fitted(img: QImage, px: int) -> QImage:
    """the middle square of ``img`` at ``px``. two steps from a big one: a
    smooth scale straight from 1200 px took longer than a frame."""
    side = min(img.width(), img.height())
    if img.width() != img.height():
        img = img.copy((img.width() - side) // 2, (img.height() - side) // 2, side, side)
    if side > px * 4:
        img = img.scaled(px * 2, px * 2, Qt.IgnoreAspectRatio, Qt.FastTransformation)
    return img.scaled(px, px, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)


def blank_cover(p: QPainter, look: Look, r: QRectF, radius: float, icon: str = "note") -> None:
    """what stands in for a cover that's missing or still on its way"""
    look.box(p, r, radius, mix(look.bg, look.fg, 0.13), None if look.modern else look.line, 2.0)
    side = round(r.width() * 0.4)
    pix = look.icon(icon, side, look.dim)
    if pix is not None:
        p.drawPixmap(QPointF(r.center().x() - side / 2, r.center().y() - side / 2), pix)


# ---------------------------------------------------------------------------
# scrolling
# ---------------------------------------------------------------------------

class _Bar:
    """what the pointer needs of a scroll bar (a QScrollBar's few calls)"""

    def __init__(self, owner: "Scroller") -> None:
        self._o = owner

    def value(self) -> float:
        return self._o.offset

    def minimum(self) -> float:
        return 0.0

    def maximum(self) -> float:
        return self._o.limit()

    def setValue(self, v: float) -> None:
        self._o.by_hand(v)


class Scroller(Part):
    """content taller than it is. it doesn't scroll itself on a press:
    pointer.py grabs it. the bar at its right edge is a fast way through a
    long list, and wide enough to catch."""

    GUTTER = 44                 # the bar's column, all of it catches
    GLIDE_S = 0.32
    EDGE = 26                   # how much fades out at the top and bottom

    scrolled = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.offset = 0.0
        self.content = 0.0
        self._bar = _Bar(self)
        self._glide: tuple | None = None
        self._bar_held: float | None = None      # where on the thumb you took it
        self._bar_over = False
        self.setMouseTracking(True)              # or qt keeps moves without a button to itself

    def verticalScrollBar(self) -> _Bar:
        return self._bar

    def limit(self) -> float:
        return max(0.0, self.content - self.height())

    def scroll_to(self, v: float, glide: bool = False) -> None:
        v = min(self.limit(), max(0.0, float(v)))
        win = self.window()
        if glide and getattr(win, "animate", False) and abs(v - self.offset) > 1:
            # a long way: start close, it's the arriving you want to see
            far = self.height() * 1.5
            start = self.offset if abs(v - self.offset) < far else v - far * (1 if v > self.offset else -1)
            self._glide = (start, v, time.monotonic())
            self.offset = start
        else:
            self._glide = None
            if abs(v - self.offset) < 0.01:
                return
            self.offset = v
        self.scrolled.emit()
        self.touch()

    def by_hand(self, v: float) -> None:
        """you scrolled it: a drag, the stick or the bar"""
        self.scroll_to(v)

    def tick(self, now: float) -> bool:
        if self._glide is None:
            return False
        a, b, at = self._glide
        t = (now - at) / self.GLIDE_S
        self.offset = b if t >= 1.0 else a + (b - a) * ease_out(t)
        if t >= 1.0:
            self._glide = None
        self.touch()
        return True

    # ---- the bar ----

    def _thumb(self) -> QRectF | None:
        if self.limit() <= 0:
            return None
        h = self.height()
        tall = max(84.0, h * h / self.content)
        y = (h - tall) * self.offset / self.limit()
        return QRectF(self.width() - self.GUTTER, y, self.GUTTER, tall)

    def in_gutter(self, pos: QPointF) -> bool:
        return self.limit() > 0 and pos.x() >= self.width() - self.GUTTER

    def claims(self, pos: QPointF) -> bool:
        return self.in_gutter(pos)

    def bar_press(self, pos: QPointF) -> bool:
        thumb = self._thumb()
        if thumb is None or not self.in_gutter(pos):
            return False
        inside = thumb.top() <= pos.y() <= thumb.bottom()
        self._bar_held = pos.y() - thumb.top() if inside else thumb.height() / 2
        self.bar_move(pos)
        self.touch()
        return True

    def bar_move(self, pos: QPointF) -> bool:
        if self._bar_held is None:
            return False
        room = self.height() - self._thumb().height()
        self.by_hand((pos.y() - self._bar_held) / max(1.0, room) * self.limit())
        return True

    def bar_release(self) -> bool:
        held, self._bar_held = self._bar_held is not None, None
        if held:
            self.touch()
        return held

    def paint_bar(self, p: QPainter) -> None:
        thumb = self._thumb()
        if thumb is None:
            return
        look = self.look
        lively = self._bar_over or self._bar_held is not None
        w = 18 if lively else 10
        r = QRectF(self.width() - w - 4, thumb.top() + 4, w, thumb.height() - 8)
        look.box(p, r, w / 2, look.accent if self._bar_held is not None
                 else (look.fg if lively else look.line))


    def paint_fade(self, p: QPainter) -> None:
        """what's cut off fades out (modern), so you can see there's more"""
        look = self.look
        if not look.modern:
            return
        clear = QColor(look.bg)
        clear.setAlpha(0)
        w, h = self.width() - self.GUTTER, self.height()
        for y, near, show in ((0, 0.0, min(1.0, self.offset / self.EDGE)),
                              (h - self.EDGE, 1.0, min(1.0, (self.limit() - self.offset) / self.EDGE))):
            if show <= 0.01:
                continue
            solid = QColor(look.bg)
            solid.setAlphaF(show)
            g = QLinearGradient(0, y, 0, y + self.EDGE)
            g.setColorAt(near, solid)
            g.setColorAt(1.0 - near, clear)
            p.fillRect(QRectF(0, y, w, self.EDGE), g)


class Veil(Part):
    """a pane's fades and bar, over the widgets in it"""

    def __init__(self, pane: "Pane") -> None:
        super().__init__(pane)
        self.pane = pane
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)

    def paintEvent(self, _e) -> None:
        if self.pane.look is not None:
            p = QPainter(self)
            p.setRenderHint(QPainter.Antialiasing)
            self.pane.paint_fade(p)
            self.pane.paint_bar(p)
            p.end()


class _Sheet(Part):
    draw = None

    def paintEvent(self, _e) -> None:
        if self.draw is not None and self.look is not None:
            p = QPainter(self)
            p.setRenderHint(QPainter.Antialiasing)
            self.draw(p)
            p.end()


class Pane(Scroller):
    """a scroller with widgets in it, for pages that aren't lists. ``draw(p)``
    paints what's between them."""

    def __init__(self, parent=None, draw=None) -> None:
        super().__init__(parent)
        self.inner = _Sheet(self)
        self.inner.draw = draw
        self._veil = Veil(self)

    def resizeEvent(self, _e) -> None:
        self._veil.setGeometry(self.rect())
        self._veil.raise_()
        self.scroll_to(self.offset)

    def restyle(self, look: Look) -> None:
        super().restyle(look)
        for w in [self.inner] + self.inner.findChildren(Part):
            w.restyle(look)

    def set_height(self, h: int) -> None:
        self.content = float(h)
        self.inner.resize(max(0, self.width() - self.GUTTER), int(h))
        self.offset = min(self.offset, self.limit())
        self.inner.move(0, -round(self.offset))

    def scroll_to(self, v: float, glide: bool = False) -> None:
        super().scroll_to(v, glide)
        self.inner.move(0, -round(self.offset))

    def tick(self, now: float) -> bool:
        moving = super().tick(now)
        if moving:
            self.inner.move(0, -round(self.offset))
        return moving

    def mousePressEvent(self, e) -> None:
        self.bar_press(e.position())

    def mouseMoveEvent(self, e) -> None:
        if self.bar_move(e.position()):
            return
        over = self.in_gutter(e.position())
        if over != self._bar_over:
            self._bar_over = over
            self.touch()

    def mouseReleaseEvent(self, _e) -> None:
        self.bar_release()

    def leaveEvent(self, _e) -> None:
        if self._bar_over:
            self._bar_over = False
            self.touch()



