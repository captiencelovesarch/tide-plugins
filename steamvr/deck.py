"""The player: one column of the menu that's there on every page and never
moves. The cover, the song, where you are in it, back / play / next, the
volume, and the handful of things people press without looking.

It sits on the side of the hand you poke with (the one without the watch),
so reaching for pause doesn't put your arm over the queue.
"""
from __future__ import annotations

import time

import shiboken6
from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QPainter, QPixmap
from PySide6.QtWidgets import QWidget

from .look import Look, clock, ease_out, text
from .parts import Button, Part, Slider, blank_cover, fitted, shaped

W, PAD = 416, 22
COVER = 234
PLAY = 112
SIDE = 106


class Cover(Part):
    """the song's cover, big. a new one fades over the old (modern)."""

    FADE_S = 0.42
    WAIT_S = 1.5                  # how long the last song's cover may stand in
    animate = False

    def __init__(self, parent: QWidget, ctx) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self._url = None
        self._img = None
        self.pix: QPixmap | None = None
        self._old: QPixmap | None = None
        self._asked = 0.0
        self._at: float | None = None

    def load(self, url: str) -> None:
        if url == self._url:
            return
        self._url = url
        self._old = self.pix if self.animate and url else None
        self._at = None
        self._asked = time.monotonic()
        self.pix = self._img = None
        if url:
            self.ctx.track.art(url, lambda img, u=url: self._got(u, img))
        self.touch()

    def _got(self, url: str, img) -> None:
        if not shiboken6.isValid(self) or url != self._url:
            return
        if img is None or img.isNull():
            self._old = None                 # there won't be one
            self.touch()
            return
        self._img = img
        self._shape()
        self._at = time.monotonic()
        self.touch()

    def _shape(self) -> None:
        if self._img is not None and self.look is not None:
            pix = QPixmap.fromImage(fitted(self._img, self.width()))
            self.pix = shaped(pix, 20) if self.look.modern else pix

    def restyle(self, look: Look) -> None:
        super().restyle(look)
        self._shape()

    def tick(self, now: float) -> bool:
        if self._old is None:
            return False
        if self._at is None:              # still on its way: nothing moves yet
            if now - self._asked < self.WAIT_S:
                return False
            self._old = None
        elif now - self._at >= self.FADE_S:
            self._old = None
        self.touch()
        return self._old is not None

    def paintEvent(self, _e) -> None:
        look = self.look
        if look is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect())
        if self.pix is not None:
            p.drawPixmap(0, 0, self.pix)
        elif self._old is None:
            blank_cover(p, look, r, 20)
        if self._old is not None:
            t = 0.0 if self._at is None else (time.monotonic() - self._at) / self.FADE_S
            p.setOpacity(1.0 - ease_out(t))
            p.drawPixmap(0, 0, self._old)
            p.setOpacity(1.0)
        if not look.modern:
            look.box(p, r, 0, None, look.border, 2.0)
        p.end()


class Deck(Part):
    more = Signal()                # everything else you can do with the song

    def __init__(self, parent: QWidget, ctx) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self._title: list[str] = []
        self._by = self._album = ""
        self._words = None
        self._times = ("0:00", "0:00")
        self._mute = 0             # what the volume was when you muted it
        pb, q = ctx.playback, ctx.queue

        self.cover = Cover(self, ctx)
        self.like = Button(self, icon="like_off", face="like_off", icon_px=36)
        self.ring = Button(self, icon="ring", label="visuals", stack=True, icon_px=30, px=19)
        self.under = Button(self, icon="under", label="go under", stack=True, icon_px=30, px=19)
        self.seek = Slider(self)
        self.prev = Button(self, icon="prev", face="prev", radius=SIDE // 2)
        self.play = Button(self, icon="play", face="play", disc=True)
        self.next = Button(self, icon="next", face="next", radius=SIDE // 2)
        self.shuffle = Button(self, icon="shuffle", face="shuffle", icon_px=36)
        self.repeat = Button(self, icon="repeat", face="repeat", icon_px=36)
        self.dots = Button(self, icon="more", icon_px=38)
        self.mute = Button(self, icon="speaker", icon_px=34, quiet=True, radius=32)
        self.volume = Slider(self, blocks=24)
        self.parts = (self.cover, self.like, self.ring, self.under, self.seek, self.prev, self.play,
                      self.next, self.shuffle, self.repeat, self.dots, self.mute, self.volume)

        self.like.clicked.connect(lambda: pb.like(not pb.liked()))
        self.prev.clicked.connect(pb.previous)
        self.play.clicked.connect(pb.toggle)
        self.next.clicked.connect(pb.next)
        self.shuffle.clicked.connect(lambda: q.set_shuffle(not q.shuffle()))
        self.repeat.clicked.connect(q.cycle_repeat)
        self.dots.clicked.connect(self.more)
        self.seek.moved.connect(lambda _v: self._show_time())
        self.seek.dropped.connect(self._seek)
        self.volume.moved.connect(self._volume)
        self.mute.clicked.connect(self._toggle_mute)
        self.show_under(False)

    # ---- where things go ----

    def show_under(self, on: bool) -> None:
        self.under.setVisible(on)
        self._arrange()

    def _arrange(self) -> None:
        inner = W - 2 * PAD
        y = PAD
        self.cover.setGeometry(PAD, y, COVER, COVER)
        beside = [self.like, self.ring] + ([self.under] if not self.under.isHidden() else [])
        x, w = PAD + COVER + 14, inner - COVER - 14
        tall = (COVER - 12 * (len(beside) - 1)) / len(beside)
        for i, b in enumerate(beside):
            b.setGeometry(x, round(y + i * (tall + 12)), w, round(tall))
        y += COVER + 10
        self._words = QRectF(PAD, y, inner, 120)
        y += 120
        self.seek.setGeometry(PAD - 12, y, inner + 24, 56)
        self._clock = QRectF(PAD, y + 48, inner, 28)
        y += 84
        gap = (inner - PLAY - 2 * SIDE) // 2
        self.prev.setGeometry(PAD, y + (PLAY - SIDE) // 2, SIDE, SIDE)
        self.play.setGeometry(PAD + SIDE + gap, y, PLAY, PLAY)
        self.next.setGeometry(PAD + inner - SIDE, y + (PLAY - SIDE) // 2, SIDE, SIDE)
        y += PLAY + 14
        w = (inner - 24) / 3
        for i, b in enumerate((self.shuffle, self.repeat, self.dots)):
            b.setGeometry(round(PAD + i * (w + 12)), y, round(w), 70)
        y += 70 + 8
        self.mute.setGeometry(PAD - 6, y, 64, 64)
        self.volume.setGeometry(PAD + 60, y, inner - 60 + 12, 64)
        self.touch()

    # ---- doing ----

    def _seek(self, v: float) -> None:
        dur = self.ctx.playback.duration()
        if dur > 0:
            self.ctx.playback.seek(v * dur)

    def _volume(self, v: float) -> None:
        self.ctx.playback.set_volume(round(v * 100))
        self._show_mute()

    def _toggle_mute(self) -> None:
        pb = self.ctx.playback
        was = pb.volume()
        if was > 0:
            self._mute = was
            pb.set_volume(0)
        else:
            pb.set_volume(self._mute or 50)
        self.levels()

    # ---- showing ----

    def restyle(self, look: Look) -> None:
        super().restyle(look)
        for w in self.parts:
            w.restyle(look)
        self._title = []

    def refresh(self, ring_on: bool) -> None:
        look, pb, q = self.look, self.ctx.playback, self.ctx.queue
        track = pb.current()
        self.cover.load(track.art_url if track is not None else "")
        name = look.name(track.title) if track is not None else look.say("nothing playing")
        by = look.name(track.artists) if track is not None else ""
        album = look.name(track.album) if track is not None else ""
        room = W - 2 * PAD
        new = (look.wrap(name, look.font(31, True, "title"), room, 2),
               look.elide(by, look.font(24), room), look.elide(album, look.font(21), room))
        if new != (self._title, self._by, self._album):
            self._title, self._by, self._album = new
            self.touch()
        playing = pb.state() in ("playing", "loading")
        self.play.set_face("pause" if playing else "play", "pause" if playing else "play")
        self.shuffle.set_on(q.shuffle())
        mode = q.repeat()
        key = "repeat_one" if mode == "one" else "repeat"
        self.repeat.set_face(key, key)
        self.repeat.set_on(mode != "off")
        liked = track is not None and pb.liked()
        self.like.set_face(*(("like_on",) * 2 if liked else ("like_off",) * 2))
        self.like.set_on(liked)
        for b in (self.like, self.dots):
            b.set_enabled(track is not None)
        self.ring.set_on(ring_on)
        self.levels()
        self.progress(pb.position(), pb.duration())

    def levels(self) -> None:
        self.volume.set_value(self.ctx.playback.volume() / 100)
        self._show_mute()

    def _show_mute(self) -> None:
        off = self.volume.value <= 0.0
        self.mute.set_face("speaker_off" if off else "speaker")
        self.mute.set_on(off)

    def progress(self, position: float, duration: float) -> None:
        self.seek.set_enabled(duration > 0)
        self.seek.set_value(position / duration if duration > 0 else 0.0)
        self._show_time()

    def _show_time(self) -> None:
        pb = self.ctx.playback
        dur = pb.duration()
        at = self.seek.value * dur if self.seek.held else pb.position()
        new = (clock(at), clock(dur))
        if new != self._times:
            self._times = new
            self.touch()

    def tick(self, now: float) -> bool:
        return self.cover.tick(now)

    def paintEvent(self, _e) -> None:
        look = self.look
        if look is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        look.box(p, QRectF(self.rect()), 30, look.card, None if look.modern else look.border, 2.0)
        r = self._words
        y = r.top()
        # two lines of title leave no room for the album, and that's the
        # one to go
        for line in self._title:
            text(p, QRectF(r.left(), y, r.width(), 44), look.font(31, True, "title"), look.fg, line)
            y += 42
        text(p, QRectF(r.left(), y, r.width(), 34), look.font(24), look.fg, self._by)
        if len(self._title) < 2:
            text(p, QRectF(r.left(), y + 34, r.width(), 30), look.font(21), look.dim, self._album)
        held = self.seek.held
        # what you'd land on reads bigger while you drag
        font = look.font(26 if held else 21, held, "numbers")
        text(p, self._clock, font, look.accent_ink if held else look.dim, self._times[0])
        text(p, self._clock, look.font(21, False, "numbers"), look.dim, self._times[1],
             Qt.AlignRight | Qt.AlignVCenter)
        p.end()


