"""The menu you get in the headset: a widget that's never on the desktop,
rendered into frames for steamvr.

Two zones. The player (deck.py) is a column that's the same on every page:
the song, back / play / next, volume. Beside it one page at a time, and
under that the six places to go: the queue, lyrics, home, search, your
library, sound. It opens on the queue, so what's playing and what's next
are both in front of you without a press. Anything a song or an album
leads to opens over the page you're on, with back always in the same spot.

How big things are: 1280 px across 52 cm (medium) is 0.41 mm a pixel, and
the headset shows about 0.55 of them. So a control is 64 px or more (26 mm,
still 21 on the small size), a list row 88 (36 mm), and no type is under
19 px.

Everything is painted in the theme's colours and fonts (look.py). No
popups, menus, combo boxes or tooltips anywhere in here: those open real
desktop windows, which don't exist in the headset. Typing goes through
steamvr's own keyboard (the vr thread opens it).
"""
from __future__ import annotations

import time

import shiboken6
from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QRegion
from PySide6.QtWidgets import QWidget

from .able import Able
from .atlas import AtlasPage
from .deck import W as DECK_W
from .deck import Cover, Deck
from .knobs import SettingsPage, SoundPage
from .look import Look, ease_out, text
from .lyrics import LyricsPage
from .pages import DetailPage, HomePage, LibraryPage, Page, QueuePage, SearchPage, SongPage
from .parts import Button, Covers, Part
from .vr import PANEL_PX, PANEL_RADIUS

EDGE = 20                    # round the player
GAP = 24                     # between the player and the page
HEAD_H = 72
TABS_H = 86
TOOL = 64                    # the header's own buttons
NOTE_H = 74
TABS = (("queue", "queue", "queue"), ("lyrics", "lyrics", "lyrics"), ("home", "home", "home"),
        ("search", "search", "search"), ("library", "library", "library"),
        ("sound", "audio_fx", "sound"))
KEEP_S = 60.0                # closed less than this ago: it opens where it was


class Header(Part):
    """back, the page's name, its buttons, then settings and close in the
    corner, always"""

    def __init__(self, panel: "VrPanel") -> None:
        super().__init__(panel)
        self.back = Button(self, icon="back", icon_px=32, radius=22)
        self.gear = Button(self, icon="settings", icon_px=34, radius=22)
        self.close_btn = Button(self, icon="close", icon_px=32, radius=22)
        self.page: Page | None = None
        self._from = 0

    def restyle(self, look: Look) -> None:
        super().restyle(look)
        for b in (self.back, self.gear, self.close_btn):
            b.restyle(look)

    def show_for(self, page: Page, deep: bool) -> None:
        old = self.page
        if old is not None and old is not page and shiboken6.isValid(old):
            for b in self.of(old):
                b.hide()
        self.page = page
        self.back.setVisible(deep)
        self.arrange()

    @staticmethod
    def of(page: Page) -> list:
        return list(page.tools) + [w for w in (getattr(page, "field", None),
                                               getattr(page, "mic", None)) if w is not None]

    def arrange(self) -> None:
        page, w = self.page, self.width()
        if page is None or self.look is None:
            return
        x = w - TOOL
        y = (HEAD_H - TOOL) // 2
        self.close_btn.setGeometry(x, y, TOOL, TOOL)
        x -= TOOL + 10
        self.gear.setGeometry(x, y, TOOL, TOOL)
        x -= 10
        self.back.setGeometry(0, y, 84, TOOL)
        self._from = 0 if self.back.isHidden() else 100
        for b in self.of(page):
            b.setParent(self)
        field, mic = getattr(page, "field", None), getattr(page, "mic", None)
        if field is not None:
            mw = round(self._label(mic)) + 46 + 40
            mic.setGeometry(x - mw, y, mw, TOOL)
            field.setGeometry(self._from, y, x - mw - 10 - self._from, TOOL)
            mic.show()
            field.show()
            self._room = 0
            return
        for b in reversed(page.tools):
            if b.away:
                b.hide()
                continue
            bw = round(max(self._label(b), 46)) + 48
            x -= bw
            b.setGeometry(x, y, bw, TOOL)
            b.show()
            x -= 10
        self._room = x - self._from

    _room = 0

    def _label(self, b: Button) -> float:
        return self.look.metrics(self.look.font(b.px, True)).horizontalAdvance(self.look.say(b.label))

    def paintEvent(self, _e) -> None:
        look, page = self.look, self.page
        if look is None or page is None or self._room <= 0:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        title, extra = page.head()
        font = look.font(32, True, "title")
        small = look.font(23, False, "numbers")
        side = look.metrics(small).horizontalAdvance(extra) + 18 if extra else 0
        title = look.elide(title, font, self._room - side)
        text(p, QRectF(self._from + 4, 0, self._room, HEAD_H), font, look.fg, title)
        if extra:
            x = self._from + 4 + look.metrics(font).horizontalAdvance(title) + 18
            text(p, QRectF(x, 3, side, HEAD_H), small, look.dim, extra)
        p.end()


class NoteBar(Part):
    """"added to late drives", for a few seconds under the page. the page
    gets shorter for it: laid over the page it swallowed presses meant for
    the row it covered."""

    HOLD_MS = 4500

    came_or_went = Signal()

    def __init__(self, panel: "VrPanel") -> None:
        super().__init__(panel)
        self.words = ""
        self.button = Button(self, px=23, radius=18)
        self.button.clicked.connect(self._press)
        self._act = None
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.drop)
        self.hide()

    def restyle(self, look: Look) -> None:
        super().restyle(look)
        self.button.restyle(look)

    def show_note(self, words: str, action: tuple | None = None) -> None:
        self.words = words
        self._act = action[1] if action else None
        self.button.setVisible(action is not None)
        if action is not None:
            self.button.set_face(label=action[0])
            self.button.setGeometry(self.width() - 148, 8, 140, self.height() - 16)
        self.show()
        self._timer.start(self.HOLD_MS)
        self.came_or_went.emit()
        self.touch()

    def _press(self) -> None:
        act = self._act
        self.drop()
        if act is not None:
            act()

    def drop(self) -> None:
        self._timer.stop()
        self.hide()
        self.came_or_went.emit()
        self.touch()

    def paintEvent(self, _e) -> None:
        look = self.look
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        look.box(p, QRectF(self.rect()), 24, look.fg)
        font = look.font(24, True)
        room = self.width() - 48 - (150 if self._act else 0)
        text(p, QRectF(24, 0, room, self.height()), font, look.bg, look.elide(self.words, font, room))
        p.end()


class VrPanel(QWidget):
    close_requested = Signal()
    changed = Signal()                 # something on it looks different now
    setting_changed = Signal(str, object)
    wants_keyboard = Signal(str, str)  # what's in the field, what it's for

    SLIDE_S = 0.26
    RIPPLE_S = 0.42

    def __init__(self, ctx) -> None:
        super().__init__()
        self.ctx = ctx
        self.ring_on = False
        self.lyrics_on = True
        self.animate = False          # modern with motion on: see set_animate
        self.up = False               # it's open in front of you
        self.under = False            # and you're in a world, or on your way
        self.side = "left"            # which side the player is on
        self.able = Able(ctx)
        self.look = Look(ctx)
        self.covers = Covers(ctx)
        self.covers.setParent(self)
        self._ripples: list[tuple[QPointF, float]] = []
        self._slide: tuple[QImage, float, int] | None = None
        self._img: QImage | None = None
        self._dirty = {"deck", "page"}
        self._moving = self._easy = False
        self._typing: tuple | None = None
        self._closed_at = -1e9
        self._went = ""               # the page you were last on
        self.setAttribute(Qt.WA_DontShowOnScreen, True)
        self.setFixedSize(*PANEL_PX)

        self.deck: Deck | None = None
        self.deck = Deck(self, ctx)
        self.header = Header(self)
        self.notebar = NoteBar(self)
        self.queue_page = QueuePage(self)
        self.lyrics_page = LyricsPage(self)
        self.search = SearchPage(self)
        self.library = LibraryPage(self)
        self.sound = SoundPage(self)
        self.pages: dict[str, Page] = {"queue": self.queue_page, "lyrics": self.lyrics_page}
        if self.able.home:
            self.pages["home"] = HomePage(self)
        self.pages.update(search=self.search, library=self.library, sound=self.sound)
        self.settings_page: SettingsPage | None = None      # 60 buttons: made when you open it
        self.tabs: dict[str, Button] = {}
        for key, icon, label in TABS:
            if key in self.pages:
                b = Button(self, icon=icon, label=label, stack=True, px=20, icon_px=34, radius=22)
                b.clicked.connect(lambda k=key: self.show_tab(k))
                self.tabs[key] = b
        for page in self.pages.values():
            page.hide()
        self.tab = "queue"
        self.over: list[Page] = []    # what you opened over the tab's own page

        self.notebar.came_or_went.connect(lambda: self.page().setGeometry(self._room()))
        self.header.back.clicked.connect(self.back)
        self.header.close_btn.clicked.connect(self.close_requested)
        self.header.gear.clicked.connect(self.open_settings)
        self.deck.more.connect(self._current_song)
        self.deck.under.clicked.connect(self.open_atlas)

        self._arrange()
        self.restyle()
        self.show_tab("queue")

    # ---- where things go ----

    def set_side(self, side: str) -> None:
        if side != self.side and side in ("left", "right"):
            self.side = side
            self._arrange()
            self._all_dirty()

    def _arrange(self) -> None:
        w, h = self.width(), self.height()
        left = self.side == "left"
        self.deck.setGeometry(EDGE if left else w - EDGE - DECK_W, EDGE, DECK_W, h - 2 * EDGE)
        pw = w - 2 * EDGE - DECK_W - GAP - 8
        x = EDGE + DECK_W + GAP if left else EDGE + 8
        self.header.setGeometry(x, EDGE, pw, HEAD_H)
        y = EDGE + HEAD_H + 12
        tabs_y = h - EDGE - TABS_H
        self.body = QRect(x, y, pw, tabs_y - 14 - y)
        for page in list(self.pages.values()) + self.over:
            page.setGeometry(self._room())
        self.notebar.setGeometry(x, self.body.bottom() - NOTE_H + 1, pw, NOTE_H)
        tw = (pw - 10 * (len(self.tabs) - 1)) / max(1, len(self.tabs))
        for i, b in enumerate(self.tabs.values()):
            b.setGeometry(round(x + i * (tw + 10)), tabs_y, round(tw), TABS_H)
        self.header.arrange()

    def _room(self) -> QRect:
        """what the page has of the body"""
        return self.body if self.notebar.isHidden() else self.body.adjusted(0, 0, 0, -NOTE_H - 10)

    # ---- look ----

    def restyle(self) -> None:
        self.look = look = Look(self.ctx)
        self.deck.restyle(look)
        self.header.restyle(look)
        self.notebar.restyle(look)
        for b in self.tabs.values():
            b.icon = next(i for k, i, _l in TABS if self.tabs.get(k) is b) if look.modern else ""
            b.px = 20 if look.modern else 23
            b.restyle(look)
        for page in self._all_pages():
            page.restyle(look)
        self.header.arrange()
        self._all_dirty()
        self.refresh()

    def _all_pages(self) -> list[Page]:
        out = list(self.pages.values()) + self.over
        if self.settings_page is not None and self.settings_page not in out:
            out.append(self.settings_page)
        return out

    def set_animate(self, on: bool, durations: dict | None = None) -> None:
        """modern's motion (and only with motion on): pages slide, presses
        ripple, covers fade, lists glide. ``durations`` in seconds from
        tide's motion profile, so vr and the desktop share one timing."""
        self.animate = on
        d = durations or {}
        self.SLIDE_S = d.get("short", 0.26)
        self.RIPPLE_S = d.get("med", 0.42)
        Cover.animate = on
        if not on:
            self._ripples.clear()
            self._slide = None

    def ripple(self, pos: QPointF) -> None:
        if self.animate:
            self._ripples.append((pos, time.monotonic()))
            self.changed.emit()

    # ---- going places ----

    def page(self) -> Page:
        return self.over[-1] if self.over else self.pages[self.tab]

    def current_tab(self) -> str:
        return self.tab

    def _turn(self, old: Page, direction: int) -> None:
        """put page() up in ``old``'s place"""
        new = self.page()
        if new is not old:
            old.left()
            old.hide()
        if self.animate and self.isVisible() and self._img is not None and new is not old:
            self._slide = (self._img.copy(self.body), time.monotonic(), direction)
        new.setGeometry(self._room())
        new.show()
        new.opened()
        self.header.show_for(new, bool(self.over))
        for k, b in self.tabs.items():
            b.set_on(k == self.tab and self.settings_page not in self.over)
        self.header.gear.set_on(self.settings_page is not None and self.settings_page in self.over)
        self._went = self.tab
        self.touched(new)

    def show_tab(self, key: str) -> None:
        """a tab: its own page, whatever was open over it goes"""
        if key not in self.pages:
            return
        old, keys = self.page(), list(self.pages)
        direction = (1 if keys.index(key) > keys.index(self.tab) else -1) if not self.over else -1
        gone, self.over = self.over, []
        self.tab = key
        self._turn(old, direction)
        self._drop(gone)

    def push(self, page: Page) -> None:
        old = self.page()
        self.over.append(page)
        page.setParent(self)
        self._turn(old, 1)

    def back(self) -> None:
        if not self.over:
            return
        old = self.over.pop()
        self._turn(old, -1)
        self._drop([old])

    def _drop(self, pages: list[Page]) -> None:
        for page in pages:
            page.hide()
            if page is not self.settings_page:
                for w in [page] + Header.of(page):
                    w.deleteLater()          # later: a press on it got us here

    def open_atlas(self) -> None:
        if isinstance(self.page(), AtlasPage):
            self.back()
        else:
            self.push(AtlasPage(self))

    def set_under(self, on: bool) -> None:
        self.under = on
        self.deck.under.set_on(on)
        for page in self.over:
            if isinstance(page, AtlasPage):
                page.refresh()

    def open_settings(self) -> None:
        if self.settings_page is None:
            self.settings_page = SettingsPage(self)
            self.settings_page.changed.connect(self.setting_changed)
        if self.settings_page in self.over:
            self.back()
            return
        self.push(self.settings_page)

    def open_song(self, track, index: int | None = None) -> None:
        if track is not None:
            self.push(SongPage(self, track, index))

    def _current_song(self) -> None:
        page = self.page()
        cur = self.ctx.playback.current()
        if isinstance(page, SongPage) and cur is not None and page.track.id == cur.id:
            self.back()                      # the same button puts it away
        else:
            self.open_song(cur)

    def open_thing(self, item) -> None:
        """a cover you pressed: a song plays, the rest opens"""
        if hasattr(item, "kind"):
            self.push(DetailPage(self, item))
        else:
            self.ctx.music.play_now(item)

    def came_up(self, opens_on: str = "queue") -> None:
        """the menu opened in front of you. looked away for a moment and it's
        where you were; after that it starts where you'd expect it."""
        self.up = True
        if time.monotonic() - self._closed_at >= KEEP_S:
            if opens_on == "last":
                self.page().opened()
            else:
                self.show_tab(opens_on if opens_on in self.pages else "queue")
        self.refresh()

    def went_away(self) -> None:
        self.up = False
        self.page().left()
        self._closed_at = time.monotonic()
        self._typing = None
        self.notebar.drop()
        self._all_dirty()

    # ---- saying and typing ----

    def note(self, words: str, action: tuple | None = None) -> None:
        self.notebar.show_note(words, action)

    def type_into(self, now: str, label: str, live, done) -> None:
        """steamvr's keyboard: ``live(text)`` as you type, ``done(text)`` on enter"""
        self._typing = (live, done)
        self.wants_keyboard.emit(now, label)

    def keyboard_text(self, words: str) -> None:
        if self._typing is not None and self._typing[0] is not None:
            self._typing[0](words)

    def keyboard_done(self, words: str) -> None:
        typing, self._typing = self._typing, None
        if typing is not None:
            typing[1](words)

    def keyboard_closed(self) -> None:
        self._typing = None

    def name_playlist(self, tracks: list) -> None:
        def done(name: str) -> None:
            name = " ".join(name.split())
            if not name:
                return
            self.note(self.look.say("making {}", name))
            self.ctx.music.create_playlist(
                name, tracks,
                lambda n: self.note(self.look.say("made {} with {} songs" if n != 1 else
                                                  "made {} with {} song", name, n)),
                lambda exc: self.note(self.look.say("couldn't make it: {}", str(exc)[:90])))
        self.type_into("", "playlist name", None, done)
        self.note(self.look.say("type a name for it"))

    # ---- content ----

    def refresh(self) -> None:
        """something in tide changed"""
        self.deck.refresh(self.ring_on)
        self.page().refresh()
        self.header.touch()

    def queue_changed(self) -> None:
        self.queue_page.changed()
        self.header.touch()

    def lyrics_changed(self) -> None:
        self.lyrics_page.changed()

    def progress(self) -> None:
        """the song moved on: the seek bar, the lyric line"""
        pb = self.ctx.playback
        self.deck.progress(pb.position(), pb.duration())
        self.deck.levels()
        self.page().progress()

    def heading_changed(self, page: Page) -> None:
        if page is self.page():
            self.header.arrange()
            self.header.touch()

    # ---- frames ----

    def touched(self, part: QWidget) -> None:
        if self.deck is None:
            return                           # still being put together
        self._dirty.add("deck" if part is self.deck or self.deck.isAncestorOf(part) else "page")
        self.changed.emit()

    def _all_dirty(self) -> None:
        self._dirty |= {"deck", "page", "all"}
        self.changed.emit()

    def dirty(self) -> bool:
        return bool(self._dirty)

    def animating(self) -> bool:
        """still moving after the last frame(): keep sending them."""
        return self._moving

    def easy(self) -> bool:
        """and 60 of them a second will do"""
        return self._easy

    def frame(self) -> QImage:
        """the panel as an image, see-through outside its corners. only the
        half that changed is painted again: a tick of the clock costs the
        player, a scroll the page."""
        now = time.monotonic()
        moving = self.deck.tick(now)
        fast = moving
        moving |= self.page().tick(now)
        img = self._img
        if img is None:
            img = self._img = QImage(*PANEL_PX, QImage.Format_ARGB32_Premultiplied)
            self._dirty.add("all")
        if "all" in self._dirty:
            self._paint_part(img, self.rect())
        else:
            mid = self.header.x() - GAP // 2 if self.side == "left" else self.deck.x() - GAP // 2
            for key, x, w in (("deck", *((0, mid) if self.side == "left" else (mid, self.width() - mid))),
                              ("page", *((mid, self.width() - mid) if self.side == "left" else (0, mid)))):
                if key in self._dirty:
                    self._paint_part(img, QRect(x, 0, w, self.height()))
        self._dirty.clear()
        self._ripples = [r for r in self._ripples if now - r[1] < self.RIPPLE_S]
        if self._slide is not None and now - self._slide[1] >= self.SLIDE_S:
            self._slide = None
        if self._slide is not None or self._ripples:
            img = img.copy()
            self._paint_motion(img, now)
            moving = fast = True
        self._moving = moving
        self._easy = moving and not fast and self.page().easy()
        return img.convertToFormat(QImage.Format_RGBA8888)

    def _paint_part(self, img: QImage, r: QRect) -> None:
        p = QPainter(img)
        p.setCompositionMode(QPainter.CompositionMode_Source)
        p.fillRect(r, Qt.transparent)
        p.end()
        self.render(img, r.topLeft(), QRegion(r), QWidget.RenderFlag.DrawChildren)

    def paintEvent(self, _e) -> None:
        look = self.look
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        look.box(p, QRectF(self.rect()), PANEL_RADIUS, look.bg, look.border)
        p.end()

    def _paint_motion(self, img: QImage, now: float) -> None:
        p = QPainter(img)
        p.setRenderHint(QPainter.Antialiasing)
        if self._slide is not None:
            old, start, direction = self._slide
            e = ease_out((now - start) / self.SLIDE_S)
            r, shift = self.body, 70
            new = self._img.copy(r)
            p.setClipRect(r)
            p.fillRect(r, QColor(self.look.bg))
            p.setOpacity(1.0 - e)
            p.drawImage(QPoint(r.x() - int(direction * shift * e), r.y()), old)
            p.setOpacity(e)
            p.drawImage(QPoint(r.x() + int(direction * shift * (1.0 - e)), r.y()), new)
            p.setClipping(False)
            p.setOpacity(1.0)
        p.setPen(Qt.NoPen)
        for pos, start in self._ripples:
            t = (now - start) / self.RIPPLE_S
            c = QColor(self.look.accent)
            c.setAlphaF(0.38 * (1.0 - t))
            p.setBrush(c)
            size = 14 + 60 * ease_out(t)
            p.drawEllipse(pos, size, size)
        p.end()
