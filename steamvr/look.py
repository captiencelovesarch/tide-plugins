"""The theme as the vr menu draws it: tide's colours, fonts and letter
case, in both personalities, light and dark.

Everything in the menu is painted by hand from here (no stylesheets:
tide's own app-wide one kept reaching in and changing paddings). Two
things differ from the desktop on purpose. The dim ink is lifted until it
has READABLE times the contrast of the background, because an index shows
about 14 pixels a degree and a grey that's fine on a monitor is gone in
there. And sizes are in panel pixels that have a real size: MM_PER_PX.
"""
from __future__ import annotations

import itertools

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPainterPath, QPen, QPixmap

from . import icons
from .vr import PANEL_PX, PANEL_WIDTH_M

MM_PER_PX = 1000.0 * PANEL_WIDTH_M["medium"] / PANEL_PX[0]
READABLE = 5.6                 # contrast the quiet text keeps against a button


def ease_out(t: float) -> float:
    t = min(1.0, max(0.0, t))
    return 1.0 - (1.0 - t) ** 3


def clock(seconds: float) -> str:
    s = max(0, int(seconds))
    if s >= 3600:
        return f"{s // 3600}:{s // 60 % 60:02d}:{s % 60:02d}"
    return f"{s // 60}:{s % 60:02d}"


def mix(a: str, b: str, share: float) -> str:
    """``a`` with ``share`` of ``b`` in it."""
    x, y = QColor(a), QColor(b)
    return QColor(*(round(p + (q - p) * share) for p, q in
                    zip((x.red(), x.green(), x.blue()), (y.red(), y.green(), y.blue())))).name()


def _light(c: str) -> float:
    q = QColor(c)
    out = 0.0
    for v, weight in ((q.redF(), 0.2126), (q.greenF(), 0.7152), (q.blueF(), 0.0722)):
        out += weight * (v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4)
    return out


def contrast(a: str, b: str) -> float:
    x, y = _light(a), _light(b)
    return (max(x, y) + 0.05) / (min(x, y) + 0.05)


def readable(ink: str, ground: str, toward: str, want: float) -> str:
    """``ink`` moved toward ``toward`` until it stands out from ``ground``."""
    for i in range(21):
        out = mix(ink, toward, i / 20)
        if contrast(out, ground) >= want:
            return out
    return toward


_looks = itertools.count()


class Look:
    """the theme, read once per restyle."""

    def __init__(self, ctx) -> None:
        t = ctx.theme
        self.ctx = ctx
        self.n = next(_looks)          # which one: text cut for another is cut again
        self.modern = t.aesthetic() == "modern"
        self.bg = t.token("bg", "#0b0b0b")
        self.fg = t.token("fg", "#e6e6e6")
        self.accent = t.token("accent", "#d4b95e")
        self.border = t.token("border_col", self.fg)
        # the accent as ink, and what reads on top of the accent
        self.accent_ink = readable(self.accent, self.bg, self.fg, 4.0)
        self.on_accent = self.bg if contrast(self.bg, self.accent) >= contrast(
            self.fg, self.accent) else self.fg
        # surfaces, each a step up from the panel
        self.card = mix(self.bg, self.fg, 0.055) if self.modern else self.bg
        self.fill = mix(self.bg, self.fg, 0.12) if self.modern else self.bg
        self.dim = readable(t.token("dim", "#6f6f6f"), self.fill, self.fg, READABLE)
        self.hover = mix(self.bg, self.fg, 0.26)
        self.groove = mix(self.bg, self.fg, 0.2)
        self.lit = mix(self.bg, self.accent, 0.24)       # something that's on
        self.line = mix(self.bg, self.fg, 0.3)           # brutalist's quiet outlines
        self.family, self.mono = t.font()
        # the user's type roles: body, titles, numbers (2026-10-19: a
        # title font and a body font set in tide didn't come across)
        fonts = t.fonts() if hasattr(t, "fonts") else {}
        self.roles = {name: fonts.get(name) or {"family": self.family, "weight": 0,
                                                "size": 100, "spacing": 0}
                      for name in ("ui", "title", "numbers")}
        self._fonts: dict = {}
        self._metrics: dict = {}
        self._icons: dict = {}

    # ---- words ----

    def say(self, text: str, *args) -> str:
        """a label of the menu's, in tide's letter case. names and titles go
        in as arguments and keep theirs."""
        t = self.ctx.theme
        if hasattr(t, "phrase"):
            return t.phrase(text, *args)
        return t.case(text.format(*args) if args else text)        # tide 3

    def name(self, text: str) -> str:
        """a title, an artist: whatever the theme does to those."""
        return self.ctx.theme.case(text)

    # ---- type ----

    def font(self, px: int, bold: bool = False, role: str = "ui") -> QFont:
        key = (px, bold, role)
        f = self._fonts.get(key)
        if f is not None:
            return f
        r = self.roles.get(role) or self.roles["ui"]
        size = int(r.get("size") or 100) if role != "ui" else 100
        weight = int(r.get("weight") or 0)
        if not weight or (role == "ui" and bold):
            weight = max(weight, 700 if bold else 400)
        family = str(r.get("family") or self.family or "")
        f = QFont(family) if family else QFont()
        f.setPixelSize(max(1, round(px * size / 100)))
        f.setWeight(QFont.Weight(weight))
        if r.get("spacing"):
            f.setLetterSpacing(QFont.PercentageSpacing, 100.0 + int(r["spacing"]))
        # grid-fitted letters swim when the panel moves against your eyes
        f.setHintingPreference(QFont.PreferNoHinting)
        self._fonts[key] = f
        return f

    def metrics(self, font: QFont) -> QFontMetricsF:
        key = id(font)                           # the fonts above live as long as this does
        m = self._metrics.get(key)
        if m is None:
            m = self._metrics[key] = QFontMetricsF(font)
        return m

    def elide(self, text: str, font: QFont, width: float) -> str:
        return self.metrics(font).elidedText(text, Qt.ElideRight, max(0.0, width))

    def wrap(self, text: str, font: QFont, width: float, most: int) -> list[str]:
        """``text`` over at most ``most`` lines, the last one elided. breaks at
        spaces, or anywhere in a script that has none."""
        m = self.metrics(font)
        if m.horizontalAdvance(text) <= width:
            return [text]
        out, rest = [], text
        while rest and len(out) < most - 1:
            cut = 0
            for i, ch in enumerate(rest + " "):
                if ch == " " or ord(ch) > 0x2E7F:
                    if m.horizontalAdvance(rest[:i + 1].rstrip()) > width:
                        break
                    cut = i + 1
            if not cut:                          # one word wider than the line
                break
            out.append(rest[:cut].rstrip())
            rest = rest[cut:].lstrip()
        if rest:
            out.append(m.elidedText(rest, Qt.ElideRight, width))
        return out

    # ---- shapes ----

    def icon(self, key: str, px: int, color: str) -> QPixmap | None:
        k = (key, px, color)
        if k not in self._icons:
            pix = None
            if key not in icons.OURS:
                pix = self.ctx.theme.icon(key, px, color)
            if pix is None and key in icons.DRAWN:
                pix = icons.drawn(key, px, color, square=not self.modern)
            self._icons[k] = pix
        return self._icons[k]

    def radius(self, px: float) -> float:
        return px if self.modern else 0.0

    def box(self, p: QPainter, r: QRectF, radius: float, fill: str | None,
            edge: str | None = None, width: float = 3.0) -> None:
        p.setPen(QPen(QColor(edge), width) if edge else Qt.NoPen)
        p.setBrush(QColor(fill) if fill else Qt.NoBrush)
        if edge:
            r = r.adjusted(width / 2, width / 2, -width / 2, -width / 2)
        radius = self.radius(radius)
        if radius:
            p.drawRoundedRect(r, radius, radius)
        else:
            p.drawRect(r)

    def control(self, p: QPainter, r: QRectF, radius: float, *, over: bool, down: bool,
                on: bool, quiet: bool = False) -> str:
        """the body of anything you can press, and the ink to draw on it with.
        what's under the laser has to be plain from the corner of your eye:
        a fill a big step brighter and an outline."""
        if down:
            self.box(p, r, radius, self.accent if self.modern else self.fg)
            return self.on_accent if self.modern else self.bg
        ink = self.accent_ink if on else self.fg
        if self.modern:
            fill = self.lit if on else (None if quiet else self.fill)
            if over:
                fill = mix(self.lit, self.accent, 0.2) if on else self.hover
            if fill:
                self.box(p, r, radius, fill, self.accent_ink if over else None)
        else:
            edge = self.accent_ink if (on or over) else (self.line if quiet else self.border)
            self.box(p, r, radius, self.hover if over else (None if quiet else self.bg),
                     None if quiet and not (over or on) else edge, 4.0 if over else 2.0)
        return ink


def text(p: QPainter, r: QRectF, font: QFont, color: str, words: str,
         align=Qt.AlignLeft | Qt.AlignVCenter) -> None:
    p.setFont(font)
    p.setPen(QColor(color))
    p.drawText(r, int(align | Qt.TextSingleLine), words)


def shaped(pix: QPixmap, radius: float) -> QPixmap:
    """``pix`` with round corners (radius of half its size: a disc)."""
    out = QPixmap(pix.size())
    out.fill(Qt.transparent)
    p = QPainter(out)
    p.setRenderHint(QPainter.Antialiasing)
    path = QPainterPath()
    path.addRoundedRect(QRectF(out.rect()), radius, radius)
    p.setClipPath(path)
    p.drawPixmap(0, 0, pix)
    p.end()
    return out
