"""Laser and fingertip events in, the qt events a real mouse would cause out.

Nobody holds a laser still, and pulling the trigger jogs it. So this is
forgiving in four places: a press that lands in the gap beside a button
counts for the button, letting go just outside one still clicks it, the
thing under the laser keeps its hover until you're clearly off it, and a
press in a list has to travel DRAG_PX before it's a scroll (a short quick
one is still a tap).
"""
from __future__ import annotations

import math
import time

import shiboken6
from PySide6.QtCore import QEvent, QPointF, Qt, QTimer
from PySide6.QtGui import QEnterEvent, QMouseEvent
from PySide6.QtWidgets import QAbstractScrollArea, QApplication, QWidget

AWAY = QPointF(-10000, -10000)


class Forwarder:
    """the pressed widget keeps getting moves until release, so a drag on
    the seek bar survives the laser drifting off it. a press inside
    something that scrolls turns into scrolling once it travels (the press
    is cancelled, so it never counts as a click), and it coasts when you
    let go. a widget can keep a drag for itself (``claims``)."""

    DRAG_PX = 22            # 9 mm at the medium size
    TAP_PX = 48             # a press this short in time and travel is a tap
    TAP_S = 0.22
    SNAP_PX = 16            # how far beside a button still counts
    STICKY_PX = 6           # and how far off it before its hover goes
    SLOP_PX = 34            # letting go this far outside still clicks
    STICK_PX = 70           # one stick notch of smooth scroll
    GLIDE_S = 0.33          # a flick's speed falls to a third in this long

    def __init__(self, root: QWidget, on_change=None) -> None:
        self.root = root
        self.on_change = on_change or (lambda: None)
        self.pos = QPointF(-1, -1)
        self.hover: QWidget | None = None
        self.grab: QWidget | None = None
        self._pressed: QWidget | None = None     # what a drag took the press from
        self._area = None
        self._press = QPointF()
        self._down_at = 0.0
        self._from = 0.0                         # the drag's y and scroll at its start
        self._start_value = 0.0
        self._travel = 0.0
        self.dragging = False
        self._trail: list[tuple[float, float]] = []
        self._velocity = 0.0
        self._coast_at = 0.0
        self._coast = QTimer(root)
        self._coast.setTimerType(Qt.PreciseTimer)
        self._coast.setInterval(11)
        self._coast.timeout.connect(self._coast_step)

    def moving(self) -> bool:
        """a list is following the hand or coasting: worth a higher rate"""
        return self.dragging or self._coast.isActive()

    # ---- finding things ----

    @staticmethod
    def _alive(w) -> bool:
        return w is not None and shiboken6.isValid(w)

    def _gap(self, w: QWidget, p: QPointF) -> float:
        """how far ``p`` is outside ``w``, 0 inside"""
        local = w.mapFrom(self.root, p.toPoint())
        dx = max(-local.x(), 0, local.x() - w.width() + 1)
        dy = max(-local.y(), 0, local.y() - w.height() + 1)
        return math.hypot(dx, dy)

    def _at(self, p: QPointF) -> QWidget:
        w = self.root.childAt(p.toPoint()) or self.root
        if getattr(w, "hot", False):
            if (w is not self.hover and self._alive(self.hover) and getattr(self.hover, "hot", False)
                    and self.hover.isVisible() and self._gap(self.hover, p) <= self.STICKY_PX
                    and self.hover.parent() is w.parent()):
                return self.hover
            return w
        # between things: the nearest one beside it
        best, near = None, self.SNAP_PX + 0.5
        for c in w.children():
            if isinstance(c, QWidget) and getattr(c, "hot", False) and c.isVisible() and c.isEnabled():
                gap = self._gap(c, p)
                if gap < near:
                    best, near = c, gap
        return best or w

    def _forget_dead(self) -> None:
        """drop the hovered and pressed widgets if a page replaced them.
        opening an album put "loading" under the laser; its songs then
        deleted it, and every laser move after raised on the old widget
        until tide switched the plugin off (2026-11-04)."""
        if not self._alive(self.hover):
            self.hover = None
        if not self._alive(self.grab):
            self.grab = None
        if not self._alive(self._pressed):
            self._pressed = None
        if not self._alive(self._area):
            self._area = None
            self.dragging = False
            self._coast.stop()

    @staticmethod
    def _scroll_area(w: QWidget | None):
        while w is not None:
            if isinstance(w, QAbstractScrollArea) or hasattr(w, "verticalScrollBar"):
                return w
            w = w.parentWidget()
        return None

    # ---- sending ----

    def _local(self, target: QWidget, hold: float = 0.0) -> QPointF:
        """the pointer in ``target``'s own pixels. within ``hold`` outside it,
        the nearest spot inside."""
        local = QPointF(target.mapFrom(self.root, self.pos.toPoint()))
        if hold and 0.0 < self._gap(target, self.pos) <= hold:
            local = QPointF(min(max(local.x(), 1.0), target.width() - 2.0),
                            min(max(local.y(), 1.0), target.height() - 2.0))
        return local

    def _send(self, kind, target: QWidget, button, buttons, local: QPointF | None = None) -> None:
        if local is None:
            local = self._local(target)
        QApplication.sendEvent(target, QMouseEvent(kind, local, local, self.pos,
                                                   button, buttons, Qt.NoModifier))

    def _rehover(self) -> None:
        target = self._at(self.pos)
        if target is self.hover:
            return
        if self.hover is not None:
            QApplication.sendEvent(self.hover, QEvent(QEvent.Leave))
        self.hover = target
        local = self._local(target)
        QApplication.sendEvent(target, QEnterEvent(local, local, self.pos))

    def _cancel_press(self) -> None:
        """release the pressed widget somewhere far outside it: no click."""
        if self.grab is not None:
            self._send(QEvent.MouseButtonRelease, self.grab, Qt.LeftButton, Qt.NoButton, AWAY)
            if self._alive(self.grab):
                QApplication.sendEvent(self.grab, QEvent(QEvent.Leave))
            if self.hover is self.grab:
                self.hover = None
            self.grab = None

    # ---- events ----

    def handle(self, kind: str, x: float, y: float) -> None:
        self._forget_dead()
        if kind == "leave":
            self._cancel_press()
            self.dragging = False
            if self._alive(self.hover):
                QApplication.sendEvent(self.hover, QEvent(QEvent.Leave))
            self.hover = None
            self.on_change()
            return
        self.pos = QPointF(x, y)
        now = time.monotonic()
        if kind == "move":
            self._move(now, y)
        elif kind == "down":
            self._down(now)
        elif kind == "up":
            self._up(now)
        self.on_change()

    def _move(self, now: float, y: float) -> None:
        if self.dragging:
            self._travel = max(self._travel, abs(y - self._press.y()))
            self._drag_to(now)
        elif self.grab is not None:
            if self._area is not None and abs(y - self._press.y()) > self.DRAG_PX:
                self._pressed = self.grab
                self._cancel_press()
                self.dragging = True
                # from here, so the list doesn't jump by what it took to get going
                self._from = self._press.y() + math.copysign(self.DRAG_PX, y - self._press.y())
                self._travel = abs(y - self._press.y())
                self._trail = [(now, y)]
                self._drag_to(now)
            else:
                self._send(QEvent.MouseMove, self.grab, Qt.NoButton, Qt.LeftButton,
                           self._local(self.grab, self.SLOP_PX))
        else:
            self._rehover()
            self._send(QEvent.MouseMove, self.hover, Qt.NoButton, Qt.NoButton)

    def _down(self, now: float) -> None:
        self._coast.stop()
        self._rehover()
        ripple = getattr(self.root, "ripple", None)
        if ripple is not None:
            ripple(QPointF(self.pos))
        self.grab = self.hover
        self._press = QPointF(self.pos)
        self._down_at = now
        self._area = self._scroll_area(self.grab)
        local = self._local(self.grab, self.SLOP_PX)
        claims = getattr(self.grab, "claims", None)
        if claims is not None and claims(local):
            self._area = None
        if self._area is not None:
            self._start_value = self._area.verticalScrollBar().value()
        self._send(QEvent.MouseButtonPress, self.grab, Qt.LeftButton, Qt.LeftButton, local)

    def _up(self, now: float) -> None:
        if self.dragging:
            self.dragging = False
            if now - self._down_at <= self.TAP_S and self._travel <= self.TAP_PX and self._pressed:
                self._tap()
            else:
                self._start_coast(now)
        else:
            target = self.grab or self._at(self.pos)
            self.grab = None
            self._send(QEvent.MouseButtonRelease, target, Qt.LeftButton, Qt.NoButton,
                       self._local(target, self.SLOP_PX))
        self._forget_dead()
        self._rehover()

    def _tap(self) -> None:
        """the trigger jogged the laser: put the list back and press what
        the press was on."""
        self._area.verticalScrollBar().setValue(self._start_value)
        target, self.pos = self._pressed, QPointF(self._press)
        local = self._local(target, self.SLOP_PX)
        self._send(QEvent.MouseButtonPress, target, Qt.LeftButton, Qt.LeftButton, local)
        if self._alive(target):
            self._send(QEvent.MouseButtonRelease, target, Qt.LeftButton, Qt.NoButton, local)

    # ---- scrolling ----

    def _drag_to(self, now: float) -> None:
        bar = self._area.verticalScrollBar()
        bar.setValue(round(self._start_value - (self.pos.y() - self._from)))
        self._trail = [(t, yy) for t, yy in self._trail if now - t < 0.12] + [(now, self.pos.y())]

    def _start_coast(self, now: float) -> None:
        if len(self._trail) >= 2 and now - self._trail[-1][0] < 0.08:
            (t0, y0), (t1, y1) = self._trail[0], self._trail[-1]
            if t1 - t0 > 1e-3:
                self._velocity = -(y1 - y0) / (t1 - t0)       # px a second, scroll direction
                if abs(self._velocity) > 200:
                    self._coast_at = now
                    self._coast.start()

    def _coast_step(self) -> None:
        self._forget_dead()
        if self._area is None:
            self._coast.stop()
            return
        now = time.monotonic()
        dt, self._coast_at = min(0.05, now - self._coast_at), now
        bar = self._area.verticalScrollBar()
        value = bar.value() + self._velocity * dt
        bar.setValue(round(value) if isinstance(self._area, QAbstractScrollArea) else value)
        self._velocity *= math.exp(-dt / self.GLIDE_S)
        if abs(self._velocity) < 40 or not bar.minimum() < value < bar.maximum():
            self._coast.stop()
            self._rehover()
        self.on_change()

    def scroll(self, notches: float) -> None:
        """the stick, while pointing at the panel."""
        self._forget_dead()
        area = self._scroll_area(self._at(self.pos))
        if area is not None:
            self._coast.stop()
            bar = area.verticalScrollBar()
            bar.setValue(round(bar.value() - notches * self.STICK_PX))
            self.on_change()
