"""The pictures that aren't the menu: the watch, the menu's back, the now
playing toast, and the corner chip with its title. Drawn when they change
and handed to the vr thread as they are.
"""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFontMetrics, QImage, QPainter, QPainterPath, QPen

from . import visual
from .look import Look
from .vr import PANEL_PX, PANEL_RADIUS, TOAST_PX, WATCH_PX


def watch_face(ctx, progress: float) -> QImage:
    """a dark disc, the song's progress as a ring in the accent, "tide"."""
    t = ctx.theme
    px = WATCH_PX
    img = QImage(px, px, QImage.Format_RGBA8888)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    r = QRectF(10, 10, px - 20, px - 20)
    bg = QColor(t.token("bg", "#0b0b0b"))
    bg.setAlpha(235)
    p.setPen(Qt.NoPen)
    p.setBrush(bg)
    p.drawEllipse(r)
    p.setBrush(Qt.NoBrush)
    ring = QColor(t.token("fg", "#e6e6e6"))
    ring.setAlpha(60)
    p.setPen(QPen(ring, 12))
    p.drawEllipse(r.adjusted(8, 8, -8, -8))
    pen = QPen(QColor(t.token("accent", "#d4b95e")), 12)
    pen.setCapStyle(Qt.FlatCap)
    p.setPen(pen)
    p.drawArc(r.adjusted(8, 8, -8, -8), 90 * 16, -int(360 * 16 * max(0.0, min(1.0, progress))))
    p.setFont(Look(ctx).font(54, True, "title"))
    p.setPen(QColor(t.token("fg", "#e6e6e6")))
    p.drawText(r, Qt.AlignCenter, t.case("tide"))
    p.end()
    return img


def back_face(ctx) -> QImage:
    """the back of the panel, for when you walk round it: tide's name in
    the title font and the versions, on the panel's own frame."""
    look = Look(ctx)
    t = ctx.theme
    w, h = PANEL_PX
    img = QImage(w, h, QImage.Format_RGBA8888)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.TextAntialiasing)
    r = look.radius(PANEL_RADIUS)
    p.setPen(QPen(QColor(look.border), 3))
    p.setBrush(QColor(look.bg))
    p.drawRoundedRect(QRectF(1.5, 1.5, w - 3, h - 3), r, r)
    name = QRectF(0, h * 0.24, w, h * 0.36)
    p.setFont(look.font(150, True, "title"))
    p.setPen(QColor(look.fg))
    p.drawText(name, Qt.AlignHCenter | Qt.AlignBottom, t.case("tide"))
    # a short accent stroke under the name
    p.setPen(QPen(QColor(look.accent), 6, Qt.SolidLine, Qt.RoundCap if look.modern else Qt.FlatCap))
    y = name.bottom() + 26
    p.drawLine(int(w / 2 - 46), int(y), int(w / 2 + 46), int(y))
    p.setFont(look.font(26, False, "numbers"))
    p.setPen(QColor(look.dim))
    tide_v = getattr(ctx, "tide_version", "") or ""
    lines = [f"tide {tide_v}".strip(), f"steamvr plugin {ctx.manifest.version}"]
    p.drawText(QRectF(0, y + 30, w, 90), Qt.AlignHCenter | Qt.AlignTop,
               t.case("\n".join(lines)))
    p.end()
    return img


def toast_face(ctx, title: str, artists: str, cover: QImage | None) -> QImage:
    """the now playing toast: the cover, the song, who it's by."""
    look = Look(ctx)
    t = ctx.theme
    w, h = TOAST_PX
    img = QImage(w, h, QImage.Format_RGBA8888)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.TextAntialiasing)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    r = look.radius(28)
    bg = QColor(look.bg)
    bg.setAlpha(238)
    p.setPen(QPen(QColor(look.border), 3) if not look.modern else Qt.NoPen)
    p.setBrush(bg)
    p.drawRoundedRect(QRectF(1.5, 1.5, w - 3, h - 3), r, r)
    pad = 20
    side = h - 2 * pad
    art = QRectF(pad, pad, side, side)
    clip = QPainterPath()
    clip.addRoundedRect(art, look.radius(16), look.radius(16))
    p.save()
    p.setClipPath(clip)
    if cover is not None and not cover.isNull():
        p.drawImage(art, cover.scaled(side, side, Qt.KeepAspectRatioByExpanding,
                                      Qt.SmoothTransformation))
    else:
        p.fillRect(art, QColor(look.fill))
    p.restore()
    x = art.right() + 24
    text_w = w - x - pad - 6
    # a small accent mark: this just started
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(look.accent))
    p.drawEllipse(QRectF(x, pad + 12, 12, 12))
    p.setFont(look.font(20, True))
    p.setPen(QColor(look.dim))
    p.drawText(QRectF(x + 22, pad, text_w - 22, 36), Qt.AlignLeft | Qt.AlignVCenter,
               t.case("now playing"))
    title_font = look.font(40, True, "title")
    p.setFont(title_font)
    p.setPen(QColor(look.fg))
    p.drawText(QRectF(x, pad + 38, text_w, 60), Qt.AlignLeft | Qt.AlignVCenter,
               QFontMetrics(title_font).elidedText(t.case(title), Qt.ElideRight, int(text_w)))
    body = look.font(26)
    p.setFont(body)
    p.setPen(QColor(look.dim))
    p.drawText(QRectF(x, pad + 98, text_w, 44), Qt.AlignLeft | Qt.AlignVCenter,
               QFontMetrics(body).elidedText(t.case(artists), Qt.ElideRight, int(text_w)))
    p.end()
    return img


def chip_face(ctx, cover: QImage | None) -> QImage:
    """the corner chip's cover: rounded on modern, square with tide's
    border on brutalist."""
    look = Look(ctx)
    px = visual.CHIP_PX
    img = QImage(px, px, QImage.Format_RGBA8888)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    r = visual.CHIP_RADIUS if look.modern else 0
    box = QRectF(0, 0, px, px)
    clip = QPainterPath()
    clip.addRoundedRect(box, r, r)
    p.setClipPath(clip)
    if cover is not None and not cover.isNull():
        p.drawImage(box, cover.scaled(px, px, Qt.KeepAspectRatioByExpanding,
                                      Qt.SmoothTransformation))
    else:
        p.fillRect(box, QColor(look.fill))
        p.setFont(look.font(60, True, "title"))
        p.setPen(QColor(look.dim))
        p.drawText(box, Qt.AlignCenter, ctx.theme.case("tide"))
    if not look.modern:
        p.setClipping(False)
        p.setPen(QPen(QColor(look.border), 8))
        p.setBrush(Qt.NoBrush)
        p.drawRect(box.adjusted(4, 4, -4, -4))
    p.end()
    return img


def chip_title(ctx, title: str, artists: str, side: str) -> QImage:
    """the song beside the chip, on a dark backing so it reads over any
    game. lined up against the chip: left-aligned when the chip is on the
    left."""
    look = Look(ctx)
    t = ctx.theme
    w, h = visual.TITLE_PX
    img = QImage(w, h, QImage.Format_RGBA8888)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.TextAntialiasing)
    pad = 22
    title_font = look.font(44, True, "title")
    body = look.font(30)
    text_w = w - 2 * pad
    lines = (QFontMetrics(title_font).elidedText(t.case(title), Qt.ElideRight, text_w),
             QFontMetrics(body).elidedText(t.case(artists), Qt.ElideRight, text_w))
    used = max(QFontMetrics(title_font).horizontalAdvance(lines[0]),
               QFontMetrics(body).horizontalAdvance(lines[1])) + 2 * pad
    bg = QColor(look.bg)
    bg.setAlpha(215)
    back = QRectF(0 if side == "left" else w - used, 0, used, h)
    p.setPen(QPen(QColor(look.border), 3) if not look.modern else Qt.NoPen)
    p.setBrush(bg)
    p.drawRoundedRect(back.adjusted(1.5, 1.5, -1.5, -1.5), look.radius(26), look.radius(26))
    align = (Qt.AlignLeft if side == "left" else Qt.AlignRight) | Qt.AlignVCenter
    p.setFont(title_font)
    p.setPen(QColor(look.fg))
    p.drawText(QRectF(pad, 8, text_w, 66), align, lines[0])
    p.setFont(body)
    p.setPen(QColor(look.dim))
    p.drawText(QRectF(pad, 72, text_w, 48), align, lines[1])
    p.end()
    return img
