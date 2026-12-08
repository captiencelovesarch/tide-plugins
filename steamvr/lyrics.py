"""The lyrics page: the whole sheet, the line being sung where you can read
it without looking for it, and a press on a line plays from there.

On modern it's the list from tide's own lyrics tab (``Live``, around
ctx.lyrics.view): words fill as they're sung, held ones swell, lines glide
into place, a break is three dots. That's a picture for the headset 60
times a second while somebody sings (1.5 ms each, measured 2026-12-06), and
none at all while the song's paused or the menu is on another page.

``Sheet`` is for brutalist, which has no glow and no glide, and for a tide
from before 4: lines as plain text, the sung one lit whole, and a picture
only when the line changes.
"""
from __future__ import annotations

import time
from bisect import bisect_right

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter

from .look import Look, text
from .pages import Page
from .parts import Button, Scroller, Veil

LIVE_PX = 42                 # the sung line. the others are a touch smaller
PX = 35
LEAD = 46                    # a wrapped line to the next
GAP = 22                     # a lyric to the next
ANCHOR = 0.34                # how far down the sung line sits
BACK_S = 6.0                 # you scrolled off: it goes back to the song after this
INTRO_S = 4.0                # a longer wait for the first line gets dots
PATIENCE_S = 9.0             # how long "looking for lyrics" is true
# how much of the ink is left, by lines away
COMING = (1.0, 0.8, 0.66, 0.54, 0.46)
PAST = (1.0, 0.52, 0.42, 0.36)


class Sheet(Scroller):
    def __init__(self, page: "LyricsPage") -> None:
        super().__init__(page)
        self.page = page
        self.times: list[float] = []
        self.lines: list[str] = []
        self._rows: list[list[str]] = []
        self._tops: list[float] = [0.0]
        self.at = -1
        self.fill = 0.0                   # how far through a break
        self._over = -1
        self._down = -1
        self._left_at = -1e9              # when you last scrolled it yourself

    def set_sheet(self, sheet) -> None:
        times, lines = (list(sheet[0]), list(sheet[1])) if sheet else ([], [])
        if times and times[0] > INTRO_S:
            times, lines = [0.0] + times, [""] + lines
        self.times, self.lines = times, lines
        self.at = -1
        self._over = self._down = -1
        self._left_at = -1e9
        self._measure()
        self.scroll_to(0)
        self.touch()

    def restyle(self, look: Look) -> None:
        super().restyle(look)
        self._measure()

    def resizeEvent(self, _e) -> None:
        self._measure()

    def _measure(self) -> None:
        if self.look is None:
            return
        font = self.look.font(PX, True)
        room = self.width() - self.GUTTER - 36
        # room above the first line and under the last, so each of them can
        # sit where the sung line does
        y = 20.0
        self._rows, self._tops = [], []
        for line in self.lines:
            rows = self.look.wrap(line.strip(), font, room, 4) if line.strip() else []
            self._rows.append(rows)
            self._tops.append(y)
            y += max(1, len(rows)) * LEAD + GAP
        self._tops.append(y)
        self.content = y + self.height() * (1 - ANCHOR) - LEAD if self.lines else 0.0

    # ---- the song ----

    def follow(self, position: float) -> None:
        if not self.times:
            return
        i = bisect_right(self.times, position) - 1
        fill = 0.0
        if 0 <= i < len(self.times) - 1 and not self._rows[i]:
            fill = (position - self.times[i]) / max(0.5, self.times[i + 1] - self.times[i])
        if abs(fill - self.fill) > 0.04 or i != self.at:
            self.fill = fill
            self.touch()
        new, self.at = i != self.at, i
        if self.following() and self._glide is None and (new or abs(self.offset - self._spot()) > 2):
            self.go()

    def following(self) -> bool:
        return time.monotonic() - self._left_at > BACK_S

    def _spot(self) -> float:
        i = max(0, self.at)
        return min(self.limit(), max(0.0, self._tops[i] - self.height() * ANCHOR))

    def go(self, now: bool = False) -> None:
        """back to the line being sung"""
        self._left_at = -1e9
        if self.lines:
            self.scroll_to(self._spot(), glide=not now)

    def scroll_to(self, v: float, glide: bool = False) -> None:
        super().scroll_to(v, glide)
        self._over = -1

    def by_hand(self, v: float) -> None:
        self._left_at = time.monotonic()
        super().by_hand(v)
        self.page.sync()

    # ---- pointer ----

    def _line_at(self, pos: QPointF) -> int:
        if self.in_gutter(pos) or not self.rect().contains(pos.toPoint()):
            return -1
        i = bisect_right(self._tops, pos.y() + self.offset + GAP / 2) - 1
        return i if 0 <= i < len(self.lines) else -1

    def mousePressEvent(self, e) -> None:
        if self.bar_press(e.position()):
            return
        self._down = self._line_at(e.position())
        self.touch()

    def mouseMoveEvent(self, e) -> None:
        if self.bar_move(e.position()):
            return
        over, bar = self._line_at(e.position()), self.in_gutter(e.position())
        if (over, bar) != (self._over, self._bar_over):
            self._over, self._bar_over = over, bar
            self.touch()

    def mouseReleaseEvent(self, e) -> None:
        if self.bar_release():
            return
        down, self._down = self._down, -1
        self.touch()
        if down >= 0 and self._line_at(e.position()) == down:
            self._left_at = -1e9
            self.page.play_from(self.times[down])

    def leaveEvent(self, _e) -> None:
        if self._over >= 0 or self._bar_over:
            self._over, self._bar_over = -1, False
            self.touch()

    # ---- paint ----

    def paintEvent(self, _e) -> None:
        look = self.look
        if look is None or not self.lines:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        font = look.font(PX, True)
        w = self.width() - self.GUTTER
        first = max(0, bisect_right(self._tops, self.offset) - 1)
        for i in range(first, len(self.lines)):
            y = self._tops[i] - self.offset
            if y > self.height():
                break
            tall = self._tops[i + 1] - self._tops[i]
            r = QRectF(0, y - GAP / 2, w, tall)
            down = i == self._down
            if down or i == self._over:
                look.box(p, r.adjusted(0, 2, 0, -2), 18,
                         (look.accent if look.modern else look.fg) if down else look.hover,
                         None if down or look.modern else look.accent_ink)
            away = i - self.at
            steps = COMING if away >= 0 else PAST
            near = 1.0 if i == self._over or down else steps[min(abs(away), len(steps) - 1)]
            color = look.fg
            if away == 0 and not down:
                color = look.accent_ink
            elif down:
                color = look.on_accent if look.modern else look.bg
            p.setOpacity(near)
            if not self._rows[i]:
                self._dots(p, look, y, self.fill if away == 0 else (1.0 if away < 0 else 0.0), color)
            for k, row in enumerate(self._rows[i]):
                text(p, QRectF(18, y + k * LEAD, w - 20, LEAD), font, color, row)
        p.setOpacity(1.0)
        self.paint_fade(p)
        self.paint_bar(p)
        p.end()

    @staticmethod
    def _dots(p: QPainter, look: Look, y: float, fill: float, color: str) -> None:
        """a break: three dots that light up in turn"""
        p.setPen(Qt.NoPen)
        for k in range(3):
            lit = min(1.0, max(0.0, fill * 3 - k))
            c = QColor(color)
            c.setAlphaF(0.35 + 0.65 * lit)
            p.setBrush(c)
            r = 7 + 3 * lit
            spot = QPointF(30 + k * 34, y + LEAD / 2)
            if look.modern:
                p.drawEllipse(spot, r, r)
            else:
                p.drawRect(QRectF(spot.x() - r, spot.y() - r, 2 * r, 2 * r))


class Live(Scroller):
    """tide's live lyrics, with the menu's bar and its way of pointing. it
    doesn't scroll like a list: tide moves it with the song, until you do."""

    def __init__(self, page: "LyricsPage", view) -> None:
        self.view = view
        super().__init__(page)
        self.page = page
        view.setParent(self)
        view.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        view.show()
        view.changed.connect(self.touch)
        self.veil = Veil(self)                   # the fades and the bar, over the words
        self._down = -1
        self._left_at = -1e9

    # ---- as a list: where it is, and how long ----

    @property
    def offset(self) -> float:
        return self.view.scrolled() - self.view.scroll_range()[0]

    @offset.setter
    def offset(self, v: float) -> None:
        if self.view.lines():
            self.view.scroll_to(v + self.view.scroll_range()[0])

    @property
    def content(self) -> float:
        a, b = self.view.scroll_range()
        return b - a + self.height() if self.view.lines() else 0.0

    @content.setter
    def content(self, _v: float) -> None:
        pass

    @property
    def lines(self) -> int:
        return self.view.lines()

    # ---- the song ----

    def set_sheet(self, _sheet) -> None:
        self._down = -1                          # (it has the new one already)
        self._left_at = -1e9
        self.view.set_following(True)

    def follow(self, _position: float) -> None:
        """it hears where the song is by itself"""

    def following(self) -> bool:
        return self.view.following()

    def go(self, now: bool = False) -> None:
        self.view.set_following(True)

    def tick(self, now: float) -> bool:
        if not self.view.following() and now - self._left_at > BACK_S and self._bar_held is None:
            self.view.set_following(True)
            self.page.sync()
        more = self.view.advance()
        if more:
            self.touch()
        return more

    def restyle(self, look: Look) -> None:
        super().restyle(look)
        self.view.dress(font=look.font(LIVE_PX, True), sung=look.accent_ink, coming=look.fg,
                        past=look.dim, pad=20, edge=70)

    def resizeEvent(self, _e) -> None:
        self.view.setGeometry(0, 0, self.width() - self.GUTTER, self.height())
        self.veil.setGeometry(self.rect())

    # ---- pointer ----

    def by_hand(self, v: float) -> None:
        self._left_at = time.monotonic()
        super().by_hand(v)
        self.page.sync()

    def _line_at(self, pos: QPointF) -> int:
        if self.in_gutter(pos) or not self.rect().contains(pos.toPoint()):
            return self.view.point(None)
        return self.view.point(pos)

    def mousePressEvent(self, e) -> None:
        if not self.bar_press(e.position()):
            self._down = self._line_at(e.position())
            self.touch()

    def mouseMoveEvent(self, e) -> None:
        if self.bar_move(e.position()):
            return
        self._line_at(e.position())
        bar = self.in_gutter(e.position())
        if bar != self._bar_over:
            self._bar_over = bar
            self.touch()

    def mouseReleaseEvent(self, e) -> None:
        if self.bar_release():
            return
        down, self._down = self._down, -1
        self.touch()
        if down >= 0 and self._line_at(e.position()) == down:
            self._left_at = -1e9
            self.view.play(down)

    def leaveEvent(self, _e) -> None:
        self.view.point(None)
        if self._bar_over:
            self._bar_over = False
            self.touch()

    def paintEvent(self, _e) -> None:
        look = self.look
        if look is None or not self.view.lines():
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        i = self.view.pointed()
        if i >= 0:
            # what's under the laser, behind the words
            r = self.view.line_rect(i).adjusted(0, 3, 0, -3)
            look.box(p, r, 18, look.lit if i == self._down else look.hover)
        p.end()


class LyricsPage(Page):
    name = "lyrics"

    def __init__(self, owner) -> None:
        super().__init__(owner)
        self.plain = Sheet(self)
        # (tide 4: its own live lyrics, painted by us)
        view = getattr(self.ctx.lyrics, "view", None)
        self.live = Live(self, view(driven=True)) if view is not None else None
        self.sheet = self.plain
        if self.live is not None:
            self.live.hide()
        self._since = time.monotonic()
        self._track = None
        self.jump = self.tool("back to the song", lambda: (self.sheet.go(), self.sync()), away=True)
        self.turn_on = Button(self, label="turn on", px=25)
        self.turn_on.clicked.connect(lambda: owner.setting_changed.emit("lyrics", True))
        self.turn_on.hide()
        self._words: str | None = ""

    def restyle(self, look: Look) -> None:
        super().restyle(look)
        new = self.live if self.live is not None and look.modern else self.plain
        if new is not self.sheet:
            self.sheet.hide()
            self.sheet = new
            self._words = None                   # put up the one that's on
            self.changed()
        self._wake()

    def _wake(self) -> None:
        """it looks words up, and moves, only while you have it in front of you"""
        if self.live is not None:
            self.live.view.wake(self.sheet is self.live and self.owner.up and self.isVisible()
                                and self.owner.lyrics_on)

    def left(self) -> None:
        if self.live is not None:
            self.live.view.wake(False)

    def easy(self) -> bool:
        return self.sheet is self.live and self.live.view.pace() > 12

    def resizeEvent(self, _e) -> None:
        for s in (self.plain, self.live):
            if s is not None:
                s.setGeometry(0, 0, self.width(), self.height())
        self.turn_on.setGeometry((self.width() - 240) // 2, self.height() // 2 + 30, 240, 76)

    def play_from(self, seconds: float) -> None:
        # a hair past the line's start, like tide's own click on a line, so
        # it's that line and not the one before it
        self.ctx.playback.seek(max(0.0, seconds - self.owner.able.lyric_offset() + 0.02))

    def changed(self) -> None:
        """another song's sheet, or none"""
        self.sheet.set_sheet(self.ctx.lyrics.sheet() if self.owner.lyrics_on else None)
        self.refresh()
        if self.isVisible():
            self.progress()

    def opened(self) -> None:
        self.refresh()
        self.progress()
        self.sheet.go(now=True)

    def refresh(self) -> None:
        cur = self.ctx.playback.current()
        key = cur.id if cur is not None else None
        if key != self._track:
            self._track, self._since = key, time.monotonic()
        on = self.owner.lyrics_on
        self._wake()
        if not on:
            words = "lyrics are off"
        elif self.sheet.lines:
            words = ""
        elif cur is None:
            words = "nothing playing"
        elif time.monotonic() - self._since < PATIENCE_S:
            words = "looking for lyrics"
        else:
            words = "no timed lyrics for this one"
        show = not on
        if words != self._words or show == self.turn_on.isHidden():
            self._words = words
            self.turn_on.setVisible(show)
            self.sheet.setVisible(not words)
            self.touch()
        self.sync()

    def sync(self) -> None:
        self.show_tools(jump=bool(self.sheet.lines) and not self.sheet.following())

    def progress(self) -> None:
        if self._words:
            self.refresh()
        self.sheet.follow(self.ctx.playback.position() + self.owner.able.lyric_offset())
        self.sync()

    def tick(self, now: float) -> bool:
        return self.sheet.tick(now)

    def paintEvent(self, _e) -> None:
        if self._words:
            p = QPainter(self)
            p.setRenderHint(QPainter.Antialiasing)
            text(p, QRectF(0, self.height() / 2 - 60, self.width(), 60), self.look.font(27),
                 self.look.dim, self.say(self._words), Qt.AlignCenter)
            p.end()
