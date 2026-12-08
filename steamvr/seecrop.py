"""seethrough.compose on the part of the panel your controllers cover.

It thins and redraws the whole frame, up to 45 times a second on the vr
thread. at 1000 x 640 that was under 2 ms; at the menu's 1280 x 800 it's
over 4, a good part of a 144 hz tick that also moves everything else. a
hand covers about a quarter of the panel, so only that gets the treatment
and the rest of the frame is copied as it is.
"""
from __future__ import annotations

from . import seethrough


def area(caps: list[tuple], cur: tuple | None, width_m: float,
         px: tuple[int, int]) -> tuple[int, int, int, int]:
    """(x, y, w, h) holding every window with its soft edge and the cursor,
    on seethrough's grid so its mask lands on the same pixels."""
    soft = seethrough.FEATHER_M * px[0] / width_m + seethrough.GRID
    xs, ys = [], []
    for x0, y0, r0, x1, y1, r1 in caps:
        xs += [x0 - r0 - soft, x0 + r0 + soft, x1 - r1 - soft, x1 + r1 + soft]
        ys += [y0 - r0 - soft, y0 + r0 + soft, y1 - r1 - soft, y1 + r1 + soft]
    if cur is not None:
        reach = seethrough.CURSOR_FAR_PX + 8
        xs += [cur[0] - reach, cur[0] + reach]
        ys += [cur[1] - reach, cur[1] + reach]
    g = seethrough.GRID
    x = min(px[0], max(0, int(min(xs) // g) * g))
    y = min(px[1], max(0, int(min(ys) // g) * g))
    right = max(x, min(px[0], -int(-max(xs) // g) * g))
    bottom = max(y, min(px[1], -int(-max(ys) // g) * g))
    return x, y, right - x, bottom - y


def compose(base, caps: list[tuple], cur: tuple | None, width_m: float, color: str):
    """the same picture seethrough.compose makes of all of ``base``"""
    from PySide6.QtGui import QPainter
    px = (base.width(), base.height())
    x, y, w, h = area(caps, cur, width_m, px)
    if w * h > 0.7 * px[0] * px[1]:
        return seethrough.compose(base, caps, cur, width_m, color)
    out = base.copy()
    if w < 1 or h < 1:
        return out
    moved = [(c[0] - x, c[1] - y, c[2], c[3] - x, c[4] - y, c[5]) for c in caps]
    at = None if cur is None else (cur[0] - x, cur[1] - y) + tuple(cur[2:])
    piece = seethrough.compose(base.copy(x, y, w, h), moved, at, width_m * w / px[0], color)
    p = QPainter(out)
    p.setCompositionMode(QPainter.CompositionMode_Source)
    p.drawImage(x, y, piece)
    p.end()
    return out
