"""Everything in the menu that's a list: one widget that paints the blocks
in view and nothing else. songs, covers in rows, headings and buttons are
all blocks, so the queue, a search, an artist's page and home are the same
thing with different blocks in it.

It used to be a widget per song. 500 songs took a second to build, on the
thread tide itself draws on. Here a block is a small python object, and
what's out of view costs nothing.
"""
from __future__ import annotations

import time
from bisect import bisect_right

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter

from .look import Look, clock, mix, text
from .parts import Covers, Scroller, blank_cover

ROW_H = 88                  # 36 mm at the medium size
ROW_COVER = 64
END_W = 92                  # the column a row's own button has, all of it catches
TILES = 4                   # covers across
TILE_GAP = 14


class Block:
    """``h`` tall, painted into ``r``. ``zones``: what in it can be pressed,
    the last one containing a spot wins."""

    h = 0.0
    slot = False            # one of the rows you can drag about
    act = None              # act(zone): what a press on it does

    def zones(self, r: QRectF) -> list[tuple[str, QRectF]]:
        return []

    def paint(self, p: QPainter, r: QRectF, look: Look, covers: Covers, over: str, down: str) -> None:
        raise NotImplementedError

    def height(self, _width: float, _look: Look) -> float:
        return self.h


class Note(Block):
    """a line or two where a list would be"""

    h = 260.0

    def __init__(self, words: str) -> None:
        self.words = words

    def paint(self, p, r, look, covers, over, down) -> None:
        font = look.font(26)
        lines = look.wrap(self.words, font, r.width() - 80, 3)
        y = r.center().y() - len(lines) * 19
        for line in lines:
            text(p, QRectF(r.left(), y, r.width(), 38), font, look.dim, line, Qt.AlignCenter)
            y += 38


class Heading(Block):
    """a shelf's name, and a way to all of it"""

    h = 70.0

    def __init__(self, words: str, more: str = "") -> None:
        self.words, self.more = words, more

    def _button(self, r: QRectF) -> QRectF:
        return QRectF(r.right() - 132, r.top() + 8, 128, 54)

    def zones(self, r):
        return [("more", self._button(r).adjusted(-14, -8, 4, 8))] if self.more else []

    def paint(self, p, r, look, covers, over, down) -> None:
        room = r.width() - (150 if self.more else 0)
        font = look.font(26, True, "title")
        words = look.elide(self.words, font, room)
        if look.modern:
            text(p, QRectF(r.left() + 4, r.top() + 6, room, 58), font, look.fg, words)
        else:
            dash = look.ctx.theme.glyph("heading_dash") * 2
            text(p, QRectF(r.left() + 4, r.top() + 6, room, 58), look.font(24), look.dim,
                 f"{dash} {words} {dash}")
        if self.more:
            b = self._button(r)
            ink = look.control(p, b, 18, over=over == "more", down=down == "more", on=False)
            text(p, b, look.font(21, True), ink, self.more, Qt.AlignCenter)


class Pills(Block):
    """a row of buttons: ``(key, icon, label, on)``"""

    h = 88.0

    def __init__(self, pills: list[tuple[str, str, str, bool]]) -> None:
        self.pills = pills

    def _boxes(self, r: QRectF):
        n = len(self.pills)
        w = (r.width() - 12 * (n - 1)) / max(1, n)
        return [QRectF(r.left() + i * (w + 12), r.top() + 6, w, 70) for i in range(n)]

    def zones(self, r):
        return [(k[0], b.adjusted(-6, -6, 6, 8)) for k, b in zip(self.pills, self._boxes(r))]

    def paint(self, p, r, look, covers, over, down) -> None:
        for (key, icon, label, on), b in zip(self.pills, self._boxes(r)):
            pill(p, look, b, icon, label, over=over == key, down=down == key, on=on)


def pill(p: QPainter, look: Look, b: QRectF, icon: str, label: str, *, over: bool, down: bool,
         on: bool) -> None:
    ink = look.control(p, b, 20, over=over, down=down, on=on)
    font = look.font(23, True)
    pix = look.icon(icon, 30, ink) if icon and look.modern else None
    wide = 42 if pix is not None else 0
    label = look.elide(label, font, b.width() - wide - 24)
    x = b.center().x() - (wide + look.metrics(font).horizontalAdvance(label)) / 2
    if pix is not None:
        p.drawPixmap(QPointF(x, b.center().y() - 15), pix)
    text(p, QRectF(x + wide, b.top(), b.right() - x - wide, b.height()), font, ink, label)


class Song(Block):
    """cover, title, who it's by, how long. the row plays it, the button at
    its end opens everything else you can do with it. ``flag``: "now", "next"
    (shuffle's pick) or "past" in the queue. ``edit``: its end is a grip to
    drag it by, and a button to take it out."""

    h = float(ROW_H)

    def __init__(self, track, *, flag: str = "", edit: bool = False, end: bool = True) -> None:
        self.track, self.flag, self.edit, self.end = track, flag, edit, end
        self.slot = edit
        self._cut: tuple | None = None

    def _ends(self, r: QRectF) -> list[tuple[str, QRectF]]:
        if self.edit:
            return [("grip", QRectF(r.right() - END_W, r.top(), END_W, r.height())),
                    ("drop", QRectF(r.right() - 2 * END_W, r.top(), END_W, r.height()))]
        return [("more", QRectF(r.right() - END_W, r.top(), END_W, r.height()))] if self.end else []

    def zones(self, r):
        return [("row", r)] + self._ends(r)

    def _words(self, look: Look, room: float) -> tuple[str, str]:
        key = (round(room), look.n)
        if self._cut is None or self._cut[0] != key:
            t = self.track
            by = ", ".join(x for x in (t.artists, t.album) if x)
            self._cut = (key, look.elide(look.name(t.title), look.font(25, True), room),
                         look.elide(look.name(by), look.font(21), room))
        return self._cut[1], self._cut[2]

    def paint(self, p, r, look, covers, over, down) -> None:
        here = self.flag == "now"
        body = r.adjusted(0, 3, 0, -3)
        if down == "row" and not self.edit:
            look.box(p, body, 18, look.accent if look.modern else look.fg)
        elif over == "row" and not self.edit:
            look.box(p, body, 18, look.hover, look.accent_ink)
        elif here:
            look.box(p, body, 18, look.lit if look.modern else None,
                     None if look.modern else look.accent_ink)
        pressed = down == "row" and not self.edit
        ink = (look.on_accent if look.modern else look.bg) if pressed else (
            look.accent_ink if here else look.fg)
        soft = ink if pressed else look.fg if over == "row" and not self.edit else look.dim
        if self.flag == "past" and not pressed and over != "row":
            p.setOpacity(p.opacity() * 0.55)
        art = QRectF(r.left() + 12, r.center().y() - ROW_COVER / 2, ROW_COVER, ROW_COVER)
        song_cover(p, look, covers, self.track.art_url, art, here)
        ends = self._ends(r)
        x = art.right() + 18
        stop = r.right() - len(ends) * END_W - 4
        length = clock(self.track.duration) if self.track.duration else ""
        tag = look.say("next") if self.flag == "next" else ""
        side = 0.0
        if tag:
            f = look.font(19, True)
            side = look.metrics(f).horizontalAdvance(tag) + 26
            box = QRectF(stop - side, r.center().y() - 17, side, 34)
            look.box(p, box, 17, look.lit if look.modern else None,
                     None if look.modern else look.accent_ink, 2.0)
            text(p, box, f, look.accent_ink, tag, Qt.AlignCenter)
        elif length:
            f = look.font(21, False, "numbers")
            side = look.metrics(f).horizontalAdvance(length)
            text(p, QRectF(stop - side, r.top(), side + 2, r.height()), f, soft, length)
        title, by = self._words(look, stop - side - 16 - x)
        text(p, QRectF(x, r.top() + 11, stop - x, 36), look.font(25, True), ink, title)
        text(p, QRectF(x, r.top() + 46, stop - x, 30), look.font(21), soft, by)
        p.setOpacity(1.0)
        for key, box in ends:
            b = QRectF(box.center().x() - 34, box.center().y() - 34, 68, 68)
            c = look.control(p, b, 34, over=over == key, down=down == key, on=False, quiet=True)
            pix = look.icon({"grip": "grip", "drop": "close"}.get(key, "more"), 32, c)
            if pix is not None:
                p.drawPixmap(QPointF(b.center().x() - 16, b.center().y() - 16), pix)


def song_cover(p: QPainter, look: Look, covers: Covers, url: str, r: QRectF, playing: bool) -> None:
    radius = look.radius(10)
    pix = covers.get(url, round(r.width()), radius)
    if pix is not None:
        p.drawPixmap(r.topLeft(), pix)
    else:
        blank_cover(p, look, r, 10)
    if playing:
        shade = QColor(look.bg)
        shade.setAlpha(150)
        p.setPen(Qt.NoPen)
        p.setBrush(shade)
        p.drawRoundedRect(r, radius, radius)
        p.setBrush(QColor(look.accent_ink))
        for i, tall in enumerate((0.34, 0.56, 0.42)):
            w, h = r.width() * 0.1, r.height() * tall
            p.drawRect(QRectF(r.center().x() + (i - 1) * w * 1.7 - w / 2,
                              r.center().y() + r.height() * 0.28 - h, w, h))


class Line(Block):
    """an icon or a small cover and a line of words: a recent search, one
    of your playlists"""

    h = 80.0

    def __init__(self, words: str, act, *, icon: str = "", art: str | None = None, sub: str = "") -> None:
        self.words, self.icon, self.art, self.sub = words, icon, art, sub
        self.act = lambda _key: act()

    def zones(self, r):
        return [("row", r)]

    def paint(self, p, r, look, covers, over, down) -> None:
        b = r.adjusted(0, 4, 0, -4)
        ink = look.control(p, b, 16, over=bool(over), down=bool(down), on=False)
        x = b.left() + 8
        side = b.height() - 16
        box = QRectF(x, b.top() + 8, side, side)
        if self.art:
            song_cover(p, look, covers, self.art, box, False)
        elif self.art is not None:
            blank_cover(p, look, box, 10, "queue")
        elif self.icon:
            pix = look.icon(self.icon, 30, ink)
            if pix is not None:
                p.drawPixmap(QPointF(box.center().x() - 15, box.center().y() - 15), pix)
        x = box.right() + 16
        f, g = look.font(24, True), look.font(21)
        side = look.metrics(g).horizontalAdvance(self.sub) + 20 if self.sub else 0
        text(p, QRectF(x, b.top(), b.right() - x - side - 16, b.height()), f, ink,
             look.elide(self.words, f, b.right() - x - side - 16))
        if self.sub:
            text(p, QRectF(b.right() - side - 4, b.top(), side, b.height()), g,
                 ink if over or down else look.dim, self.sub)


class Pair(Block):
    """two songs side by side, for home: press one and it plays"""

    h = 84.0

    def __init__(self, tracks: list, first: int) -> None:
        self.tracks, self.first = tracks, first
        self._cut: dict = {}

    def _boxes(self, r: QRectF):
        w = (r.width() - 12) / 2
        return [QRectF(r.left() + i * (w + 12), r.top(), w, r.height()) for i in range(len(self.tracks))]

    def zones(self, r):
        return [(str(self.first + i), b) for i, b in enumerate(self._boxes(r))]

    def paint(self, p, r, look, covers, over, down) -> None:
        for i, (t, b) in enumerate(zip(self.tracks, self._boxes(r))):
            key = str(self.first + i)
            b = b.adjusted(0, 4, 0, -4)
            ink = look.control(p, b, 16, over=over == key, down=down == key, on=False)
            art = QRectF(b.left() + 7, b.top() + 7, b.height() - 14, b.height() - 14)
            song_cover(p, look, covers, t.art_url, art, False)
            x = art.right() + 14
            room = b.right() - x - 12
            cut = self._cut.get(i)
            if cut is None or cut[0] != (round(room), look.n):
                cut = self._cut[i] = ((round(room), look.n),
                                      look.elide(look.name(t.title), look.font(23, True), room),
                                      look.elide(look.name(t.artists), look.font(20), room))
            text(p, QRectF(x, b.top() + 7, room + 4, 32), look.font(23, True), ink, cut[1])
            text(p, QRectF(x, b.top() + 39, room + 4, 28), look.font(20),
                 ink if key in (over, down) else look.dim, cut[2])


class Tiles(Block):
    """up to TILES covers in a row with a name under each"""

    def __init__(self, items: list, first: int) -> None:
        self.items, self.first = items, first
        self._cut: dict = {}

    def height(self, width, _look):
        self.h = (width - TILE_GAP * (TILES - 1)) / TILES + 74
        return self.h

    def _boxes(self, r: QRectF):
        w = (r.width() - TILE_GAP * (TILES - 1)) / TILES
        return [QRectF(round(r.left() + i * (w + TILE_GAP)), r.top(), round(w), r.height() - 8)
                for i in range(len(self.items))]

    def zones(self, r):
        return [(str(self.first + i), b) for i, b in enumerate(self._boxes(r))]

    def paint(self, p, r, look, covers, over, down) -> None:
        for i, (item, b) in enumerate(zip(self.items, self._boxes(r))):
            key = str(self.first + i)
            hot = over == key
            ink = look.control(p, b, 20, over=hot, down=down == key, on=False, quiet=True)
            side = b.width() - 16
            art = QRectF(b.left() + 8, b.top() + 8, side, side)
            person = getattr(item, "kind", "") == "artist" and look.modern
            radius = side / 2 if person else look.radius(14)
            pix = covers.get(item.art_url, round(side), radius)
            if pix is not None:
                p.drawPixmap(art.topLeft(), pix)
            else:
                blank_cover(p, look, art, radius or 14,
                            {"artist": "account", "playlist": "queue"}.get(
                                getattr(item, "kind", ""), "disc"))
            cut = self._cut.get(i)
            if cut is None or cut[0] != (round(side), look.n):
                # a long name gets the second line: "to learn on g" says
                # less than losing "48 songs" does
                lines = look.wrap(look.name(item.title), look.font(21, True), side, 2)
                sub = getattr(item, "subtitle", "") or getattr(item, "artists", "")
                cut = self._cut[i] = ((round(side), look.n), lines,
                                      look.elide(look.name(sub), look.font(19), side))
            align = (Qt.AlignHCenter if person else Qt.AlignLeft) | Qt.AlignVCenter
            y = art.bottom() + 4
            for line in cut[1]:
                text(p, QRectF(art.left(), y, side + 2, 28), look.font(21, True), ink, line, align)
                y += 27
            if len(cut[1]) == 1:
                text(p, QRectF(art.left(), y, side + 2, 25), look.font(19),
                     ink if key in (over, down) else look.dim, cut[2], align)


class Hero(Block):
    """the top of something you opened: its cover, what it is, and the
    buttons for all of it"""

    h = 178.0

    def __init__(self, item, sub: str, pills: list[tuple[str, str, str, bool]]) -> None:
        self.item, self.sub, self.pills = item, sub, pills

    def _boxes(self, r: QRectF):
        x = r.left() + 160 + 22
        n = max(1, len(self.pills))
        w = (r.right() - x - 10 * (n - 1)) / n
        return [QRectF(x + i * (w + 10), r.top() + 90, w, 70) for i in range(len(self.pills))]

    def zones(self, r):
        return [(k[0], b.adjusted(-5, -6, 5, 8)) for k, b in zip(self.pills, self._boxes(r))]

    def paint(self, p, r, look, covers, over, down) -> None:
        art = QRectF(r.left() + 2, r.top(), 160, 160)
        person = self.item.kind == "artist" and look.modern
        radius = 80 if person else look.radius(16)
        pix = covers.get(self.item.art_url, 160, radius)
        if pix is not None:
            p.drawPixmap(art.topLeft(), pix)
        else:
            blank_cover(p, look, art, radius or 16, "account" if self.item.kind == "artist" else "disc")
        x = art.right() + 22
        font = look.font(24)
        lines = look.wrap(self.sub, font, r.right() - x, 2)
        y = r.top() + 42 - len(lines) * 17
        for line in lines:
            text(p, QRectF(x, y, r.right() - x, 34), font, look.dim, line)
            y += 34
        for (key, icon, label, on), b in zip(self.pills, self._boxes(r)):
            pill(p, look, b, icon, label, over=over == key, down=down == key, on=on)


# ---------------------------------------------------------------------------

def tile_rows(items: list, first: int = 0) -> list[Block]:
    return [Tiles(items[i:i + TILES], first + i) for i in range(0, len(items), TILES)]


class Feed(Scroller):
    carried = Signal(int, int)       # a row dragged by its grip: from, to

    PULL_PX = 90                     # a carried row this near an edge scrolls

    def __init__(self, parent, covers: Covers) -> None:
        super().__init__(parent)
        self.covers = covers
        self.blocks: list[Block] = []
        self._tops: list[float] = [0.0]
        self._over = (-1, "")
        self._down = (-1, "")
        self._carry: list | None = None      # [block, where you hold it, y, last tick]
        covers.arrived.connect(self._cover_arrived)

    # ---- content ----

    def set_blocks(self, blocks: list[Block], keep: bool = False) -> None:
        self.blocks = blocks
        self._over = self._down = (-1, "")
        self._carry = None
        self._measure()
        if not keep:
            self._glide = None
        self.offset = min(self.offset, self.limit()) if keep else 0.0
        self.scrolled.emit()
        self.touch()

    def say(self, words: str) -> None:
        self.set_blocks([Note(words)])

    def restyle(self, look: Look) -> None:
        super().restyle(look)
        self._measure()

    def _width(self) -> float:
        return float(self.width() - self.GUTTER)

    def _measure(self) -> None:
        if self.look is None:
            return
        w, y, tops = self._width(), 0.0, [0.0]
        if len(self.blocks) == 1 and isinstance(self.blocks[0], Note):
            self.blocks[0].h = max(80.0, self.height() - 40.0)       # nothing else: the middle
        for b in self.blocks:
            y += b.height(w, self.look)
            tops.append(y)
        self._tops = tops
        self.content = y + 8

    def resizeEvent(self, _e) -> None:
        self._measure()
        self.offset = min(self.offset, self.limit())

    def block_top(self, i: int) -> float:
        return self._tops[i] if 0 <= i < len(self._tops) else 0.0

    def in_view(self, i: int) -> bool:
        """the whole of block ``i`` shows"""
        return (0 <= i < len(self.blocks) and self._tops[i] >= self.offset - 2
                and self._tops[i + 1] <= self.offset + self.height() + 2)

    def visible(self) -> range:
        first = max(0, bisect_right(self._tops, self.offset) - 1)
        last = bisect_right(self._tops, self.offset + self.height())
        return range(first, min(len(self.blocks), last))

    def _rect(self, i: int) -> QRectF:
        return QRectF(0, self._tops[i] - self.offset, self._width(), self._tops[i + 1] - self._tops[i])

    def zone_rect(self, i: int, key: str) -> QRectF:
        return next((r for k, r in self.blocks[i].zones(self._rect(i)) if k == key), QRectF())

    def _cover_arrived(self, _url: str) -> None:
        if self.isVisible():
            self.touch()

    # ---- pointer ----

    def zone_at(self, pos: QPointF) -> tuple[int, str]:
        if not self.rect().contains(pos.toPoint()) or self.in_gutter(pos):
            return -1, ""
        i = bisect_right(self._tops, pos.y() + self.offset) - 1
        if not 0 <= i < len(self.blocks):
            return -1, ""
        hit = ""
        for key, r in self.blocks[i].zones(self._rect(i)):
            if r.contains(pos):
                hit = key
        return (i, hit) if hit else (-1, "")

    def claims(self, pos: QPointF) -> bool:
        return super().claims(pos) or self.zone_at(pos)[1] == "grip"

    def mousePressEvent(self, e) -> None:
        pos = e.position()
        if self.bar_press(pos):
            return
        self._down = self.zone_at(pos)
        if self._down[1] == "grip":
            i = self._down[0]
            self._carry = [i, pos.y() - self._rect(i).top(), pos.y(), time.monotonic()]
        self.touch()

    def mouseMoveEvent(self, e) -> None:
        pos = e.position()
        if self.bar_move(pos):
            return
        if self._carry is not None:
            self._carry[2] = pos.y()
            self.touch()
            return
        over, bar = self.zone_at(pos), self.in_gutter(pos)
        if (over, bar) != (self._over, self._bar_over):
            self._over, self._bar_over = over, bar
            self.touch()

    def mouseReleaseEvent(self, e) -> None:
        if self.bar_release():
            return
        down, self._down = self._down, (-1, "")
        carry = self._carry
        if carry is not None:
            to = self._landing()
            self._carry = None
            self.touch()
            if to != carry[0] and e.position().x() > -5000:
                self.carried.emit(carry[0], to)
            return
        self.touch()
        if down[0] >= 0 and self.zone_at(e.position()) == down:
            self._over = down
            act = self.blocks[down[0]].act
            if act is not None:
                act(down[1])

    def leaveEvent(self, _e) -> None:
        if self._over[0] >= 0 or self._bar_over:
            self._over, self._bar_over = (-1, ""), False
            self.touch()

    def scroll_to(self, v: float, glide: bool = False) -> None:
        super().scroll_to(v, glide)
        self._over = (-1, "")         # it moved from under the laser; the next move finds it again

    # ---- carrying a row ----

    def carrying(self) -> bool:
        return self._carry is not None

    def _landing(self) -> int:
        """which block the carried row would take the place of"""
        i, hold, y, _t = self._carry
        middle = y - hold + self.offset + (self._tops[i + 1] - self._tops[i]) / 2
        slots = [k for k, b in enumerate(self.blocks) if b.slot]
        return max(slots[0], min(slots[-1], bisect_right(self._tops, middle) - 1))

    def tick(self, now: float) -> bool:
        moving = super().tick(now)
        if self._carry is not None:
            dt, self._carry[3] = min(0.05, now - self._carry[3]), now
            y = self._carry[2]
            push = max(0.0, 1 - y / self.PULL_PX) * -1 + max(0.0, 1 - (self.height() - y) / self.PULL_PX)
            pulled = min(self.limit(), max(0.0, self.offset + max(-1.5, min(1.5, push)) * 900 * dt))
            if abs(pulled - self.offset) > 0.01:
                self.offset = pulled
                self.touch()
                return True
        return moving

    # ---- paint ----

    def paintEvent(self, _e) -> None:
        look = self.look
        if look is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        carry = self._carry
        to = self._landing() if carry is not None else -1
        for i in self.visible():
            if carry is not None and i == carry[0]:
                continue
            r = self._rect(i)
            if carry is not None:
                tall = self._tops[carry[0] + 1] - self._tops[carry[0]]
                if carry[0] < i <= to:
                    r.translate(0, -tall)
                elif to <= i < carry[0]:
                    r.translate(0, tall)
            self.blocks[i].paint(p, r, look, self.covers,
                                 self._over[1] if self._over[0] == i else "",
                                 self._down[1] if self._down[0] == i else "")
        if carry is not None:
            r = self._rect(carry[0])
            r.moveTop(carry[2] - carry[1])
            look.box(p, r, 18, mix(look.bg, look.fg, 0.2), look.accent_ink)
            self.blocks[carry[0]].paint(p, r, look, self.covers, "", "grip")
        self.paint_fade(p)
        self.paint_bar(p)
        p.end()
