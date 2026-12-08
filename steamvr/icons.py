"""Icons tide's icon sets don't carry, drawn as plain strokes so they sit
next to the set's outlines in either personality. Everything else comes
from ctx.theme.icon, i.e. the user's icon set."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap

# always ours: no set has them
OURS = ("note", "search", "ring", "mic", "speed", "more", "grip", "plus", "radio", "disc", "under",
        "down_list", "play_next", "nope", "undo", "playlist_add")
# in the set from tide 4 on; drawn for an older one
DRAWN = OURS + ("speaker", "speaker_off", "chevron_right")


def drawn(key: str, px: int, color: str, *, square: bool = False) -> QPixmap:
    """``key`` at ``px`` square in ``color``. ``square`` gives brutalist
    flat caps and sharp joins."""
    pix = QPixmap(px, px)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    ink = QColor(color)
    s = px / 24.0                                 # draw on a 24 grid
    pen = QPen(ink, max(2.0, px * 0.085))
    pen.setCapStyle(Qt.SquareCap if square else Qt.RoundCap)
    pen.setJoinStyle(Qt.MiterJoin if square else Qt.RoundJoin)
    p.setPen(pen)

    def line(*pts) -> None:
        path = QPainterPath(QPointF(pts[0][0] * s, pts[0][1] * s))
        for x, y in pts[1:]:
            path.lineTo(x * s, y * s)
        p.drawPath(path)

    def dot(x: float, y: float, r: float) -> None:
        p.save()
        p.setPen(Qt.NoPen)
        p.setBrush(ink)
        if square:
            p.drawRect(QRectF((x - r) * s, (y - r) * s, 2 * r * s, 2 * r * s))
        else:
            p.drawEllipse(QPointF(x * s, y * s), r * s, r * s)
        p.restore()

    def ring(x: float, y: float, r: float) -> None:
        p.drawEllipse(QPointF(x * s, y * s), r * s, r * s)

    def arc(x: float, y: float, r: float, start: float, span: float) -> None:
        p.drawArc(QRectF((x - r) * s, (y - r) * s, 2 * r * s, 2 * r * s),
                  round(start * 16), round(span * 16))

    if key == "note":
        line((9, 18), (9, 5), (19, 3), (19, 16))
        dot(6.8, 18, 2.4)
        dot(16.8, 16, 2.4)
    elif key == "search":
        ring(10, 10, 6)
        line((14.5, 14.5), (20.5, 20.5))
    elif key in ("speaker", "speaker_off"):
        line((4, 9.5), (8, 9.5), (13, 5), (13, 19), (8, 14.5), (4, 14.5), (4, 9.5))
        if key == "speaker":
            arc(12.5, 12, 4.6, -45, 90)
            arc(12.5, 12, 8.2, -45, 90)
        else:
            line((17, 9.5), (22, 14.5))
            line((22, 9.5), (17, 14.5))
    elif key == "mic":
        p.drawRoundedRect(QRectF(9 * s, 3 * s, 6 * s, 11 * s), 3 * s, 3 * s)
        p.drawArc(QRectF(5.5 * s, 6 * s, 13 * s, 11 * s), 180 * 16, 180 * 16)
        line((12, 17), (12, 21))
        line((8.5, 21), (15.5, 21))
    elif key == "speed":
        arc(12, 14, 9, -10, 200)
        line((12, 14), (16.5, 8.5))
        dot(12, 14, 1.6)
    elif key == "ring":
        ring(12, 12, 5.2)
        for x, y in ((12, 2.6), (20.9, 8.7), (17.6, 19.8), (6.4, 19.8), (3.1, 8.7)):
            dot(x, y, 1.25)
    elif key == "more":
        for x in (5, 12, 19):
            dot(x, 12, 1.9)
    elif key == "grip":
        for y in (7, 12, 17):
            line((5, y), (19, y))
    elif key == "plus":
        line((12, 5), (12, 19))
        line((5, 12), (19, 12))
    elif key == "radio":
        dot(12, 12, 2.2)
        for r in (5.2, 9.4):
            arc(12, 12, r, -48, 96)
            arc(12, 12, r, 132, 96)
    elif key == "disc":
        ring(12, 12, 9)
        ring(12, 12, 2.4)
    elif key == "under":
        # a wave closing over an arrow down
        for y in (4.5, 9.5):
            path = QPainterPath(QPointF(3 * s, y * s))
            for x in (3, 9, 15):
                path.cubicTo((x + 2) * s, (y - 3) * s, (x + 4) * s, (y + 3) * s, (x + 6) * s, y * s)
            p.drawPath(path)
        line((12, 13.5), (12, 21))
        line((8.4, 17.6), (12, 21.2), (15.6, 17.6))
    elif key == "down_list":
        line((4, 6), (20, 6))
        line((4, 11), (12, 11))
        line((4, 16), (10, 16))
        line((17, 10.5), (17, 19.5))
        line((13.4, 16), (17, 19.6), (20.6, 16))
    elif key == "play_next":
        line((4, 5), (20, 5))
        line((11, 12), (20, 12))
        line((11, 19), (20, 19))
        line((3.5, 11), (7.2, 15), (3.5, 19))
    elif key == "playlist_add":
        line((4, 6), (18, 6))
        line((4, 11.5), (12, 11.5))
        line((4, 17), (10, 17))
        line((17, 11.5), (17, 20.5))
        line((12.5, 16), (21.5, 16))
    elif key == "nope":
        ring(12, 12, 8.6)
        line((6, 6), (18, 18))
    elif key == "undo":
        arc(12.5, 13.5, 6.6, -110, 250)
        line((4.2, 5.2), (6.4, 10.6), (11.8, 9))
    elif key == "chevron_right":
        line((9.5, 5.5), (16, 12), (9.5, 18.5))
    p.end()
    return pix
