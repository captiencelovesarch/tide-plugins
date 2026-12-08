"""The menu's page for going under: a picture of each world. Press one and
you're on your way there. Under already, the lights go down on this one and
come up on that one.

The pictures are worlds/<key>.jpg, taken in the worlds themselves.
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap

from .look import Look, text
from .pages import Page
from .parts import Button, Pane

HERE = Path(__file__).resolve().parent / "worlds"
ABOUT = {"north": "an aurora over a frozen lake",
         "totality": "a black sea and an eclipsed sun",
         "horizon": "a glass ledge in front of a black hole",
         "concrete": "a hall lit only by the beat",
         "pool": "tiled rooms, knee-deep in water",
         "deep": "jellyfish over a sea floor at night"}


class Tile(Button):
    """a world: its picture, its name, and whether it's the one you have."""

    def __init__(self, parent, key: str, label: str) -> None:
        super().__init__(parent, label=label, radius=24)
        self.key = key
        self.about = ABOUT.get(key, "")
        self._pic: QPixmap | None = None
        self._made = None

    def _face(self, look: Look) -> QPixmap:
        """the picture in its frame, words and all. one press repaints it
        three times, and smooth scaling isn't free."""
        want = (self.size(), self.on, look.modern, look.accent, look.fg)
        if self._made == want and self._pic is not None:
            return self._pic
        self._made = want
        w, h = self.width(), self.height()
        pic = QPixmap(w, h)
        pic.fill(Qt.transparent)
        p = QPainter(pic)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        r = look.radius(self.radius)
        frame = QPainterPath()
        frame.addRoundedRect(QRectF(0, 0, w, h), r, r)
        p.setClipPath(frame)
        shot = QPixmap(str(HERE / f"{self.key}.jpg"))
        if shot.isNull():
            p.fillRect(0, 0, w, h, QColor(look.fill))
        else:
            s = shot.scaled(w, h, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
            p.drawPixmap((w - s.width()) // 2, (h - s.height()) // 2, s)
        # the words are white whatever the theme: they're on the picture
        fall = QLinearGradient(0, h * 0.30, 0, h)
        fall.setColorAt(0.0, QColor(0, 0, 0, 0))
        fall.setColorAt(1.0, QColor(0, 0, 0, 205))
        p.fillRect(0, 0, w, h, fall)
        about, small = look.say(self.about), look.font(20)
        room = QRectF(22, 0, w - 40, h)
        lines = look.metrics(small).boundingRect(room.toRect(), Qt.TextWordWrap, about).height()
        p.setFont(small)
        p.setPen(QColor("#d2d6da"))
        p.drawText(QRectF(22, h - 16 - lines, w - 40, lines + 2), int(Qt.TextWordWrap | Qt.AlignLeft), about)
        text(p, QRectF(22, h - 16 - lines - 44, w - 40, 44), look.font(30, True, "title"), "#ffffff",
             look.say(self.label))
        if self.on:
            p.setClipping(False)
            p.setPen(QPen(QColor(look.accent), 5))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(QRectF(2.5, 2.5, w - 5, h - 5), max(0.0, r - 2), max(0.0, r - 2))
        p.end()
        self._pic = pic
        return pic

    def paintEvent(self, _e) -> None:
        look = self.look
        if look is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.drawPixmap(0, 0, self._face(look))
        if self.over or self.down:
            r = look.radius(self.radius)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 255, 255, 70 if self.down else 26))
            p.drawRoundedRect(QRectF(self.rect()), r, r)
        p.end()


class AtlasPage(Page):
    name = "go under"
    TILE_H, GAP, COLUMNS = 180, 14, 2

    def __init__(self, owner) -> None:
        super().__init__(owner)
        self.pane = Pane(self)
        desc = self.ctx.settings.desc("under_world")
        self.tiles = [Tile(self.pane.inner, key, label) for key, label in desc.choices]
        for t in self.tiles:
            t.clicked.connect(lambda t=t: self._pick(t.key))
        self.up = self.tool("come back up", self._come_up, away=True)
        self.restyle(self.look)
        self.refresh()

    def _pick(self, key: str) -> None:
        self.owner.setting_changed.emit("under_world", key)
        if not self.owner.under:
            self.owner.setting_changed.emit("under_now", None)
        self.refresh()

    def _come_up(self) -> None:
        if self.owner.under:
            self.owner.setting_changed.emit("under_now", None)

    def opened(self) -> None:
        self.refresh()

    def refresh(self) -> None:
        have = self.ctx.settings["under_world"]
        for t in self.tiles:
            t.set_on(t.key == have)
        self.show_tools(up=self.owner.under)

    def resizeEvent(self, _e) -> None:
        self.pane.setGeometry(0, 0, self.width(), self.height())
        c, gap = self.COLUMNS, self.GAP
        rows = -(-len(self.tiles) // c)
        # as many as there's room for fill it. more than that scroll, and only
        # then the bar needs its place
        fits = rows * self.TILE_H + (rows - 1) * gap <= self.height()
        h = (self.height() - (rows - 1) * gap) // rows if fits else self.TILE_H
        w = (self.pane.width() - (0 if fits else self.pane.GUTTER) - (c - 1) * gap) // c
        self.pane.set_height(rows * h + (rows - 1) * gap)
        if fits:
            self.pane.inner.resize(self.pane.width(), self.pane.inner.height())
        for i, t in enumerate(self.tiles):
            t.setGeometry(i % c * (w + gap), i // c * (h + gap), w, h)

    def restyle(self, look: Look) -> None:
        super().restyle(look)
        self.pane.restyle(look)

    def tick(self, now: float) -> bool:
        return self.pane.tick(now)
