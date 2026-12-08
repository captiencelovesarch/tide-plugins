"""The menu's pages that are knobs and switches: the sound, every effect,
and the plugin's own settings.
"""
from __future__ import annotations

from PySide6.QtCore import QRectF, Signal
from PySide6.QtGui import QPainter

from .look import Look, clock, text
from .pages import Page
from .parts import Button, Choices, Pane, Slider


# ---------------------------------------------------------------------------
# sound
# ---------------------------------------------------------------------------

class SoundPage(Page):
    """speed, tide's one-press sounds, the sleep timer. the volume is on the
    player, where it's always in reach."""

    name = "sound"
    SPEED = (0.5, 2.0)
    SLEEP = (("off", "off"), (15, "15 min"), (30, "30"), (60, "60"), ("song", "this song"),
             ("queue", "the queue"))

    def __init__(self, owner) -> None:
        super().__init__(owner)
        able = owner.able
        self.pane = Pane(self, self.paint_labels)
        inner = self.pane.inner
        pb = self.ctx.playback
        self._labels: list[tuple[QRectF, str, str]] = []
        self.speed = Slider(inner, blocks=30)
        self.speed.marks = self.speed.snaps = (self._at(1.0),)
        self.speed.moved.connect(lambda v: self._set_speed(v))
        self.speed_btn = Button(inner, px=25)
        self.speed_btn.clicked.connect(lambda: (pb.set_speed(1.0), self.refresh()))
        self.slower = Button(inner, label="−", px=34)
        self.faster = Button(inner, label="+", px=34)
        self.slower.clicked.connect(lambda: self._step(-0.05))
        self.faster.clicked.connect(lambda: self._step(0.05))
        self.fx_on = Button(inner, label="on", px=23)
        self.fx_on.clicked.connect(lambda: self.ctx.fx.set_on(not self.ctx.fx.on()))
        self.fx_more = Button(inner, label="effects", px=23)
        self.fx_more.clicked.connect(lambda: owner.push(EffectsPage(owner)))
        self.sounds: dict[str, Button] = {}
        self.sleep = Choices(inner, self.SLEEP, px=22)
        self.sleep.picked.connect(self._sleep)
        for b in (self.fx_on, self.fx_more):
            b.setVisible(able.fx)
        self.sleep.setVisible(able.sleep)

    def _at(self, rate: float) -> float:
        lo, hi = self.SPEED
        return (rate - lo) / (hi - lo)

    def _set_speed(self, v: float) -> None:
        lo, hi = self.SPEED
        self.ctx.playback.set_speed(lo + v * (hi - lo))
        self._show_speed()

    def _step(self, by: float) -> None:
        pb = self.ctx.playback
        pb.set_speed(round((pb.speed() + by) / 0.05) * 0.05)
        self.refresh()

    def _show_speed(self) -> None:
        rate = self.ctx.playback.speed()
        self.speed_btn.words = (f"{rate:.1f}×" if abs(rate * 10 - round(rate * 10)) < 1e-3
                                else f"{rate:.2f}×")
        self.speed_btn.touch()

    def _sleep(self, value) -> None:
        s = self.ctx.sleep
        if value == "off":
            s.cancel()
        elif isinstance(value, int):
            s.start("minutes", value)
            self._minutes = value
        else:
            s.start(value)
        self.refresh()

    _minutes = 0

    # ---- layout ----

    def resizeEvent(self, _e) -> None:
        self.pane.setGeometry(0, 0, self.width(), self.height())
        self._arrange()

    def _arrange(self) -> None:
        able = self.owner.able
        w = self.pane.width() - self.pane.GUTTER
        self._labels = [(QRectF(4, 0, w, 44), "speed", "")]
        self.slower.setGeometry(0, 48, 72, 68)
        self.speed.setGeometry(78, 48, w - 72 * 2 - 130 - 18, 68)
        self.faster.setGeometry(w - 72 - 136, 48, 72, 68)
        self.speed_btn.setGeometry(w - 126, 48, 126, 68)
        y = 136
        if able.fx:
            self._labels.append((QRectF(4, y, w - 320, 64), "sound", "fx"))
            self.fx_more.setGeometry(w - 160, y, 160, 64)
            self.fx_on.setGeometry(w - 160 - 12 - 128, y, 128, 64)
            y += 76
            names = self.ctx.fx.sounds()
            if list(self.sounds) != names:
                for b in self.sounds.values():
                    b.hide()
                    b.deleteLater()
                self.sounds = {}
                for name in names:
                    b = Button(self.pane.inner, label=name, px=24)
                    b.words = self.look.say(name) if self.look else name
                    b.clicked.connect(lambda n=name: self.ctx.fx.pick(n))
                    b.restyle(self.look)
                    b.show()
                    self.sounds[name] = b
            each = (w - 24) // 3
            for i, b in enumerate(self.sounds.values()):
                b.setGeometry((i % 3) * (each + 12), y + (i // 3) * 80, each, 68)
            y += (len(self.sounds) + 2) // 3 * 80 + 4
        if able.sleep:
            self._labels.append((QRectF(4, y, w, 44), "sleep timer", "sleep"))
            self.sleep.setGeometry(0, y + 48, w, 68)
            y += 48 + 70                     # (with tide's own nine sounds it all fits)
        self.pane.set_height(y)

    def restyle(self, look: Look) -> None:
        super().restyle(look)
        for name, b in self.sounds.items():
            b.words = look.say(name)
        self._arrange()
        self.refresh()

    # ---- state ----

    def opened(self) -> None:
        self._arrange()
        self.refresh()

    def refresh(self) -> None:
        able, pb = self.owner.able, self.ctx.playback
        can = pb.speed_supported()
        for w in (self.speed, self.speed_btn, self.slower, self.faster):
            w.set_enabled(can)
        self.speed.set_value(self._at(pb.speed()))
        self._show_speed()
        if able.fx:
            fx = self.ctx.fx
            if list(self.sounds) != fx.sounds():
                self._arrange()
            on, name = fx.on(), fx.sound()[0]
            self.fx_on.set_face(label="on" if on else "off")
            self.fx_on.set_on(on)
            for n, b in self.sounds.items():
                b.set_on(on and n == name)
        if able.sleep:
            mode, left = self.ctx.sleep.state()
            # (one set on the desktop can be 45 minutes: no button for that)
            mine = mode == "minutes" and left <= self._minutes * 60
            self.sleep.select(self._minutes if mine else mode)
        self.touch()

    def progress(self) -> None:
        if self.owner.able.sleep and self.ctx.sleep.state()[0] == "minutes":
            self.touch()

    def tick(self, now: float) -> bool:
        return self.pane.tick(now)

    def paint_labels(self, p: QPainter) -> None:
        look = self.look
        for r, words, extra in self._labels:
            font = look.font(26, True, "title")
            label = look.say(words)
            text(p, r, font, look.fg, label)
            more = ""
            if extra == "sleep":
                mode, left = self.ctx.sleep.state()
                more = look.say("pauses in {}", clock(left)) if mode == "minutes" else ""
            elif extra == "fx":
                name, edited = self.ctx.fx.sound()
                more = look.say("{}, edited", look.say(name)) if edited and self.ctx.fx.on() else ""
            if more:
                x = look.metrics(font).horizontalAdvance(label) + 18
                text(p, r.adjusted(x, 0, 0, 0), look.font(22), look.dim, more)


class EffectsPage(Page):
    """every effect: the name switches it, the bar is how much"""

    name = "effects"
    H = 88

    def __init__(self, owner) -> None:
        super().__init__(owner)
        self.pane = Pane(self)
        self.rows: dict[str, tuple[Button, Slider | None, str]] = {}
        fx = self.ctx.fx
        for e in fx.effects():
            b = Button(self.pane.inner, label=e.name, px=24, left=True)
            b.sub = e.about
            b.clicked.connect(lambda k=e.key: self._flip(k))
            s = None
            if e.amount is not None:
                s = Slider(self.pane.inner, blocks=20)
                s.moved.connect(lambda v, k=e.key: fx.set_amount(k, v))
            self.rows[e.key] = (b, s, e.name)
        self.restyle(self.look)
        self.refresh()

    def _flip(self, key: str) -> None:
        self.ctx.fx.set_effect(key, not self.rows[key][0].on)
        self.refresh()

    def resizeEvent(self, _e) -> None:
        self.pane.setGeometry(0, 0, self.width(), self.height())
        self._arrange()

    def _arrange(self) -> None:
        """an effect that's on makes room for its bar"""
        w = self.pane.width() - self.pane.GUTTER
        name_w = round(w * 0.5)
        y = 0
        for b, s, _n in self.rows.values():
            bar = s is not None and b.on
            b.setGeometry(0, y + 4, name_w if bar else w, self.H - 10)
            if s is not None:
                s.setGeometry(name_w + 12, y + 4, w - name_w - 12, self.H - 10)
                s.setVisible(bar)
            y += self.H
        self.pane.set_height(y)

    def refresh(self) -> None:
        for e in self.ctx.fx.effects():
            b, s, _n = self.rows[e.key]
            b.set_on(e.on)
            if s is not None:
                s.set_value(e.amount)
        self._arrange()

    def tick(self, now: float) -> bool:
        return self.pane.tick(now)


# ---------------------------------------------------------------------------
# settings
# ---------------------------------------------------------------------------

class SettingsPage(Page):
    """the plugin's own settings as rows of buttons, built from plugin.toml
    so it always matches the desktop dialog. GROUPS only sorts them: a new
    setting shows up at the end without being named here."""

    name = "settings"
    changed = Signal(str, object)     # key, value

    GROUPS = (
        ("the panel", ("watch_hand", "open_by_looking", "touch", "size", "player_side", "opens_on",
                       "linger", "haptics", "lyrics", "toast")),
        ("the music around you", ("visualizer", "ring_strength", "panel_glow")),
        ("go under", ("under", "under_space", "under_sound", "under_muffle", "under_voice")),
        ("voice search", ("voice_model",)),
    )
    ELSEWHERE = ("under_now", "under_world")       # the go under page (atlas.py)
    # shorter labels than the desktop dialog's
    LABELS = {"watch only": "watch", "floor ripples": "floor", "corner chip": "corner",
              "bottom glow": "bottom", "where you left it": "last page",
              "by your free hand": "free hand"}
    H = 88

    def __init__(self, owner) -> None:
        super().__init__(owner)
        self.pane = Pane(self, self.paint_labels)
        self.rows: dict[str, tuple[str, Choices]] = {}
        self._labels: list[tuple[QRectF, str, bool]] = []
        self._order: list[tuple[str, str]] = []           # ("head", words) or ("row", key)
        settings = {d.key: d for d in self.ctx.manifest.settings}
        groups = [(name, [k for k in keys if k in settings]) for name, keys in self.GROUPS]
        known = {k for _n, keys in groups for k in keys} | set(self.ELSEWHERE)
        groups.append(("more", [k for k, d in settings.items()
                                if k not in known and d.kind in ("bool", "choice", "action")]))
        for name, keys in groups:
            if keys:
                self._order.append(("head", name))
                self._order += [("row", k) for k in keys]
        for kind, key in self._order:
            if kind == "row":
                self._row(settings[key])
        if self.look is not None:
            self.restyle(self.look)

    def _row(self, d) -> None:
        if d.kind == "action":
            values, label = [(None, d.label)], ""
        else:
            label = d.label
            values = ([(True, "on"), (False, "off")] if d.kind == "bool" else
                      [(v, self.LABELS.get(lab, lab.replace(" of looking away", "")))
                       for v, lab in d.choices])
        seg = Choices(self.pane.inner, values, px=22)
        seg.picked.connect(lambda v, k=d.key: self.changed.emit(k, v))
        self.rows[d.key] = (label, seg)

    def resizeEvent(self, _e) -> None:
        self.pane.setGeometry(0, 0, self.width(), self.height())
        self._arrange()

    def _arrange(self) -> None:
        if self.look is None:
            return
        w = self.pane.width() - self.pane.GUTTER
        self._labels = []
        y = 0
        for kind, key in self._order:
            if kind == "head":
                y += 6 if not y else 22
                self._labels.append((QRectF(4, y, w, 44), key, True))
                y += 52
                continue
            label, seg = self.rows[key]
            left = 218 if label else 0
            if label:
                self._labels.append((QRectF(4, y, left - 10, self.H - 18), label, False))
            # as wide as its choices need, so on and off sit by their label
            wide = min(w - left, round(max(250, 110 * len(seg.buttons), seg.natural() + 30)))
            seg.setGeometry(left, y, wide, self.H - 18)
            y += self.H - 6
        self.pane.set_height(y)

    def restyle(self, look: Look) -> None:
        super().restyle(look)
        self._arrange()
        for _l, seg in self.rows.values():
            seg.resizeEvent(None)

    def opened(self) -> None:
        self.refresh()

    def refresh(self) -> None:
        for key, (_l, seg) in self.rows.items():
            if self.ctx.settings.desc(key).kind != "action":
                seg.select(self.ctx.settings[key])

    def tick(self, now: float) -> bool:
        return self.pane.tick(now)

    def paint_labels(self, p: QPainter) -> None:
        look = self.look
        for r, words, big in self._labels:
            if big:
                text(p, r, look.font(26, True, "title"), look.accent_ink, look.say(words))
                continue
            font = look.font(23)
            lines = look.wrap(look.say(words), font, r.width(), 2)
            y = r.center().y() - len(lines) * 14
            for line in lines:
                text(p, QRectF(r.left(), y, r.width(), 28), font, look.fg, line)
                y += 28

