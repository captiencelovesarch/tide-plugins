"""tide in vr: a watch on your wrist opens a now-playing panel in front of
you, look away and it goes; and the visualizer, tide's beat in the
headset (visual.py). design/steamvr.md is the plan.

The gui half lives here: it keeps the qt panel up to date, renders it
when something changed and posts the frames to the vr thread (vr.py),
which does everything that talks to steamvr.
"""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QOffscreenSurface, QSurfaceFormat

from . import ring as ringmod
from . import visual
from .faces import back_face, chip_face, chip_title, toast_face, watch_face
from .panel import VrPanel
from .pointer import Forwarder
from .vr import PANEL_PX, PANEL_RADIUS, VrBridge, VrThread

TOAST_SETTLE_MS = 1000   # a song has to stay this long to get a toast
FRAME_MS = 16          # at most ~60 redraws a second, and only when something changed
MOVING_MS = 10         # while a list follows your hand or something slides
TICK_MS = 500          # times and the watch ring move this often


class SteamVr:
    def start(self, ctx) -> None:
        self.ctx = ctx
        self.panel_open = False
        self.watch_up = False
        self._volume = None                  # tide's, as the vr thread last heard it
        self._connected = False
        self._last_vis = "floor"          # what the panel's ring button turns back on
        self._eyes = None                 # steamvr's lens outlines, once connected
        self._ring_colors = None          # from the current cover
        self._ring_art = ""
        self._cover = None                # the current cover, for the corner chip
        self._vis_drawn = None            # (mode, watch hand) the textures were drawn for
        self._glow_drawn = False
        # every qt object here is handed to ctx.adopt: tide deletes them
        # right after stop(), while qt is still whole
        self.panel = ctx.adopt(VrPanel(ctx))
        self.panel.show()          # WA_DontShowOnScreen keeps it off the desktop
        self.fwd = Forwarder(self.panel)

        self.bridge = ctx.adopt(VrBridge())
        self.bridge.status.connect(self._status)
        self.bridge.panel_mouse.connect(self._mouse)
        self.bridge.panel_opened.connect(self._opened)
        self.bridge.under.connect(self.panel.set_under)
        self.bridge.say.connect(self.panel.note)
        self.bridge.panel_closed.connect(self._closed)
        self.bridge.watch_visible.connect(self._watch_visible)
        self.bridge.lens.connect(self._lens)
        self.bridge.panel_scroll.connect(self.fwd.scroll)
        self.bridge.keyboard_text.connect(self.panel.keyboard_text)
        self.bridge.keyboard_done.connect(self.panel.keyboard_done)
        self.bridge.keyboard_closed.connect(self.panel.keyboard_closed)

        # qt wants offscreen surfaces made on the gui thread; the vr thread
        # makes its opengl context over this one
        self.surface = ctx.adopt(QOffscreenSurface())
        self.surface.setFormat(QSurfaceFormat.defaultFormat())
        self.surface.create()

        self._redraw = ctx.adopt(QTimer())
        self._redraw.setSingleShot(True)
        self._redraw.setTimerType(Qt.PreciseTimer)
        self._redraw.setInterval(FRAME_MS)
        self._redraw.timeout.connect(self._send_panel)
        self._downloading = False
        self._download_progress = (0, 1)
        self._download_tick = ctx.adopt(QTimer())
        self._download_tick.setInterval(300)
        self._download_tick.timeout.connect(self._show_download)
        self._listen_tick = ctx.adopt(QTimer())
        self._listen_tick.setInterval(250)
        self._listen_tick.timeout.connect(self._listening)
        # the now playing toast waits a moment: skipping through songs
        # shows only the one you land on
        self._toast_track = None
        self._toast_wait = ctx.adopt(QTimer())
        self._toast_wait.setSingleShot(True)
        self._toast_wait.setInterval(TOAST_SETTLE_MS)
        self._toast_wait.timeout.connect(self._toast_ready)
        self._tick = ctx.adopt(QTimer())
        self._tick.setInterval(TICK_MS)
        self._tick.timeout.connect(self._on_tick)
        self._tick.start()

        pb, q = ctx.playback, ctx.queue
        pb.track_changed.connect(self._track_changed)
        pb.state_changed.connect(self._state)
        pb.liked_changed.connect(lambda _l: self._refresh())
        # the speed label and slider only caught up on the next reopen
        # (2026-10-19)
        pb.speed_changed.connect(lambda _r: self._refresh())
        pb.position_changed.connect(self._position)
        q.modes_changed.connect(self._refresh)
        q.changed.connect(self.panel.queue_changed)
        if self.panel.able.fx:
            ctx.fx.changed.connect(self._refresh)
        ctx.lyrics.changed.connect(lambda _s: self.panel.lyrics_changed())
        ctx.beats.pulse.connect(self._pulse)
        ctx.theme.changed.connect(self._restyle)
        ctx.settings_changed.connect(lambda _keys: self._apply_settings())
        self.panel.changed.connect(self._dirty)
        self.panel.close_requested.connect(lambda: self.thread.post("close", "x"))
        self.panel.setting_changed.connect(self._set)
        self.panel.deck.ring.clicked.connect(self._toggle_ring)
        self.panel.wants_keyboard.connect(lambda text, label: self.thread.post("keyboard", text, label))
        self.panel.search.mic_down.connect(self._mic_down)
        self.panel.search.mic_up.connect(self._mic_up)

        self.thread = VrThread(self.bridge, self.surface, self._vr_settings())
        self.thread.start()
        self._apply_settings()
        self._send_back()
        self.thread.post("playing", pb.state() == "playing")
        ctx.set_status("waiting for steamvr")

    def stop(self) -> None:
        self._tick.stop()
        self._redraw.stop()
        self.thread.stop()
        # the vr thread checks for stop every tick, but a dying compositor
        # can hold one call for about a second
        if not self.thread.wait(5000):
            self.ctx.log.warning("vr thread didn't stop in time")
            _STRAGGLERS.append(self.thread)   # destroying a running QThread aborts
        else:
            self.thread.dispose()
            self.ctx.adopt(self.thread)

    # ---- settings ----

    def _springy(self) -> bool:
        """modern's motion: the theme is modern and motion isn't off."""
        m = self.ctx.motion
        return (not m.off() and self.ctx.theme.aesthetic() == "modern"
                and m.profile() == "springy")

    def _durations(self) -> dict:
        m = self.ctx.motion
        return {k: m.dur(k) / 1000.0 for k in ("micro", "short", "med")}

    def _vr_settings(self) -> dict:
        s = self.ctx.settings
        return {
            "springy": self._springy(),
            "log_path": str(self.ctx.paths.data_dir / "sessions.log"),
            "watch_hand": s["watch_hand"],
            "open_by_looking": s["open_by_looking"],
            "size": s["size"],
            "linger": float(s["linger"]),
            "haptics": s["haptics"],
            "visualizer": s["visualizer"],
            "ring_strength": s["ring_strength"],
            "motion_off": self.ctx.motion.off(),
            "cursor": self.ctx.theme.token("accent", "#ffd400"),
            "touch": s["touch"],
            "panel_glow": s["panel_glow"],
            "toast": s["toast"],
            "under": s["under"],
            "under_world": s["under_world"],
            "under_sound": s["under_sound"],
            "under_muffle": s["under_muffle"],
            "under_voice": s["under_voice"],
            "under_space": s["under_space"],
        }

    def _apply_settings(self) -> None:
        s = self.ctx.settings
        self.thread.post("settings", self._vr_settings())
        if s["visualizer"] != "off":
            self._last_vis = s["visualizer"]
        # a new mode needs its own textures; the chip changes sides with
        # the watch
        if (s["visualizer"], s["watch_hand"]) != self._vis_drawn:
            self._vis_drawn = (s["visualizer"], s["watch_hand"])
            self._draw_vis()
        if s["panel_glow"] != "off" and not self._glow_drawn:
            self._glow_drawn = True
            self._draw_glow()
        self._sync_beats()
        if s["lyrics"]:
            self.ctx.lyrics.subscribe()
        else:
            self.ctx.lyrics.unsubscribe()
        self.panel.ring_on = s["visualizer"] != "off"
        self.panel.set_side(self._side())
        self.panel.deck.show_under(bool(s["under"]) and not self.ctx.motion.off())
        self.panel.set_animate(self._springy(), self._durations())
        if self.panel.lyrics_on != s["lyrics"]:
            self.panel.lyrics_on = s["lyrics"]
            self.panel.lyrics_changed()
        self.panel.refresh()

    def _side(self) -> str:
        """which side the player goes: the hand without the watch is the one
        you poke with, and it's by that hand unless you picked a side."""
        side = self.ctx.settings["player_side"]
        if side == "hand":
            return "right" if self.ctx.settings["watch_hand"] == "left" else "left"
        return side

    def _sync_beats(self) -> None:
        """tide's beat analysis (live capture, a beat map per song) runs
        for us only while steamvr is up and the visualizer or the panel
        glow shows it. it used to run whenever the plugin was on."""
        s = self.ctx.settings
        if self._connected and (s["visualizer"] != "off" or s["panel_glow"] != "off" or s["under"]):
            self.ctx.beats.subscribe()
        else:
            self.ctx.beats.unsubscribe()

    def _set(self, key: str, value) -> None:
        """a change made on the panel's own settings page."""
        if self.ctx.settings.desc(key).kind == "action":
            self.on_action(key)
            return
        try:
            self.ctx.settings.set(key, value)
        except (KeyError, ValueError):
            return
        self._apply_settings()

    # ---- the voice model ----

    def on_action(self, key: str) -> None:
        """an action setting's button (desktop plugins tab or the vr
        settings page)."""
        if key == "under_now":
            self.thread.post("under")
            return
        if key != "voice_model" or self._downloading:
            return
        ok, _why = self.ctx.speech.available()
        if ok:
            self.ctx.set_status("the voice model is already here")
            return
        self._downloading = True
        self._download_progress = (0, 1)

        def progress(done: int, total: int) -> None:
            self._download_progress = (done, total)    # read by the timer below

        def finished(_result) -> None:
            self._downloading = False
            self._download_tick.stop()
            self.ctx.set_status("voice model ready")
            self.panel.search.tell("voice is ready: hold the mic and talk")

        def failed(exc) -> None:
            self._downloading = False
            self._download_tick.stop()
            self.ctx.set_status(f"voice model didn't download: {exc}"[:120])

        self._download_tick.start()
        self.ctx.speech.download(progress, finished, failed)

    def _show_download(self) -> None:
        done, total = self._download_progress
        pct = int(100 * done / total) if total else 0
        self.ctx.set_status(f"getting the voice model, {pct}%")
        self.panel.search.tell("getting the voice model, {}%", pct)

    # ---- voice search: hold the mic, talk, let go ----

    def _mic_down(self) -> None:
        ok, why = self.ctx.speech.available()
        if not ok:
            self.panel.note(self.panel.look.say(why), None if "model" not in why else (
                "get it", lambda: self.on_action("voice_model")))
            return
        self.ctx.playback.duck(0.3)
        self.ctx.speech.listen()
        self.panel.search.tell("listening")
        self._listen_tick.start()

    def _mic_up(self) -> None:
        self._listen_tick.stop()
        if not self.ctx.speech.listening():
            return
        self.ctx.playback.unduck()
        self.panel.search.tell("working out what you said")

        def heard(text: str) -> None:
            text = _strip_command(text)
            if text:
                self.panel.search.submit(text)
            else:
                self.panel.search.tell("didn't catch that. hold it while you talk")

        self.ctx.speech.finish(heard, lambda exc: self.panel.search.tell("voice failed: {}",
                                                                         str(exc)[:90]))

    def _listening(self) -> None:
        self.panel.search.tell("listening, {} s", f"{self.ctx.speech.seconds():.1f}")

    def _toggle_ring(self) -> None:
        """the ring button on the now playing page: the visualizer off, or
        back to the last one you had."""
        on = self.ctx.settings["visualizer"] != "off"
        self._set("visualizer", "off" if on else self._last_vis)

    # ---- from the vr thread ----

    def _status(self, text: str) -> None:
        self.ctx.set_status(text)
        connected = text == "connected"
        if connected != self._connected:
            self._connected = connected
            self._sync_beats()

    def _mouse(self, kind: str, x: float, y: float) -> None:
        self.fwd.handle(kind, x, y)

    def _opened(self, how: str) -> None:
        self.panel_open = True
        self.panel.came_up(self.ctx.settings["opens_on"])
        self._send_panel()

    def _closed(self, why: str) -> None:
        self.panel_open = False
        self.panel.went_away()

    def _watch_visible(self, on: bool) -> None:
        self.watch_up = on
        if on:
            self._send_watch()

    def _lens(self, eyes: dict) -> None:
        """steamvr connected and told us each eye's outline: the
        visualizer's textures go (again) to this session."""
        self._eyes = eyes
        self._draw_vis()
        self._send_colors()

    def _send_colors(self) -> None:
        """the cover's colours for the world (world.py)."""
        self.thread.post("under_colors", self._ring_colors or (self._accent(), self._accent(0.75)))

    def _draw_vis(self) -> None:
        """the visualizer's textures for the current mode, drawn off the
        gui thread (the bottom glow is half a second of numpy) and handed
        over. per song: the colours come from the cover."""
        mode = self.ctx.settings["visualizer"]
        if mode == "off":
            return
        eyes = self._eyes
        colors = self._ring_colors or (self._accent(), self._accent(0.75))
        style = self.ctx.theme.aesthetic()
        self.ctx.jobs.run(lambda: visual.textures(mode, eyes, colors, style),
                          on_done=lambda layers: self.thread.post("vis_frames", mode, layers))
        self._draw_chip()

    def _draw_chip(self) -> None:
        """the corner chip's cover and title: here, they need the theme's
        fonts. a new title brings the title up for a few seconds."""
        if self.ctx.settings["visualizer"] != "corner":
            return
        track = self.ctx.playback.current()
        side = visual.chip_side(self.ctx.settings["watch_hand"])
        layers = {"chip": (chip_face(self.ctx, self._cover), visual.CHIP_M)}
        if track is not None:
            layers["chip_title"] = (chip_title(self.ctx, track.title, track.artists, side),
                                    visual.TITLE_M)
        self.thread.post("vis_frames", "corner", layers)

    def _draw_glow(self) -> None:
        """the panel's glow, per song like the visualizer."""
        if self.ctx.settings["panel_glow"] == "off":
            return
        a, b = self._ring_colors or (self._accent(), self._accent(0.75))
        style = self.ctx.theme.aesthetic()
        radius = PANEL_RADIUS if style == "modern" else 0
        self.ctx.jobs.run(lambda: ringmod.panel_glow(PANEL_PX, radius, (a, b), style),
                          on_done=lambda result: self.thread.post("glow_frame", *result))

    def _send_back(self) -> None:
        self.thread.post("back_frame", back_face(self.ctx))

    def _track_changed(self, track) -> None:
        self._refresh()
        if track is not None and self.ctx.settings["toast"] != "off":
            self._toast_track = track
            self._toast_wait.start()
        url = getattr(track, "art_url", "") if track is not None else ""
        if url == self._ring_art:
            self._draw_chip()             # same cover (same album): a new title
            return
        self._ring_art = url
        if not url:
            self._ring_colors = None
            self._cover = None
            self._send_colors()
            self._draw_vis()
            self._draw_glow()
            return
        self.ctx.track.art(url, lambda img, u=url: self._ring_cover(u, img))

    def _ring_cover(self, url: str, img) -> None:
        if url != self._ring_art:
            return
        self._cover = img
        colors = ringmod.cover_colors(img)
        if colors != self._ring_colors:
            self._ring_colors = colors
            self._send_colors()
            self._draw_vis()
            self._draw_glow()
        else:
            self._draw_chip()

    # ---- from tide ----

    def _toast_ready(self) -> None:
        track = self._toast_track
        current = self.ctx.playback.current()
        if (track is None or current is None or current.id != track.id
                or self.panel_open or self.ctx.playback.state() != "playing"):
            return
        url = track.art_url
        if not url:
            self._send_toast(track, None)
            return
        self.ctx.track.art(url, lambda img, t=track: self._send_toast(t, img))

    def _send_toast(self, track, cover) -> None:
        if self._toast_track is not track or self.panel_open:
            return
        self._toast_track = None
        self.thread.post("toast", toast_face(self.ctx, track.title, track.artists, cover))

    def _state(self, state: str) -> None:
        self.thread.post("playing", state == "playing")
        self._refresh()

    def _pulse(self, level: float) -> None:
        self.thread.post("pulse", level)

    def _position(self, _seconds: float) -> None:
        volume = self.ctx.playback.volume()
        if volume != self._volume:                 # the wave is as loud as the music
            self._volume = volume
            self.thread.post("volume", volume)
        # lyric lines turn over on position ticks, not just on the timer
        if self.panel_open:
            self.panel.progress()

    def _accent(self, shade: float = 1.0) -> tuple[float, float, float]:
        c = QColor(self.ctx.theme.token("accent", "#ffd400"))
        if shade != 1.0:
            h, s, v, _a = c.getHsvF()
            c = QColor.fromHsvF(max(0.0, (h + 0.06) % 1.0), s, v * shade)
        return (c.redF(), c.greenF(), c.blueF())

    # ---- frames ----

    def _refresh(self) -> None:
        self.panel.refresh()

    def _restyle(self) -> None:
        self.panel.restyle()
        self.panel.set_animate(self._springy(), self._durations())
        self.thread.post("settings", self._vr_settings())
        self._draw_vis()
        self._draw_glow()
        self._send_back()
        if self.watch_up:
            self._send_watch()

    def _dirty(self) -> None:
        if self.panel_open and not self._redraw.isActive():
            self._redraw.start(MOVING_MS if self.fwd.moving() else FRAME_MS)

    def _send_panel(self) -> None:
        if self.panel_open:
            self.thread.post("panel_frame", self.panel.frame())
            # something still moving (a page sliding, a list gliding, a
            # fade): keep frames coming until it settles
            if self.panel.animating():
                self._redraw.start(FRAME_MS if self.panel.easy() and not self.fwd.moving()
                                   else MOVING_MS)
            elif not self.panel.dirty():
                self._redraw.stop()

    def _send_watch(self) -> None:
        dur = self.ctx.playback.duration()
        progress = self.ctx.playback.position() / dur if dur > 0 else 0.0
        self.thread.post("watch_frame", watch_face(self.ctx, progress))

    def _on_tick(self) -> None:
        if self.panel_open:
            self.panel.progress()
        if self.watch_up:
            self._send_watch()


def _strip_command(text: str) -> str:
    """"play daft punk" and "search for daft punk" both search daft punk."""
    text = " ".join(text.split())
    for lead in ("search for ", "look up ", "find ", "play ", "queue "):
        if text.startswith(lead):
            return text[len(lead):]
    return text


# vr threads that wouldn't stop in time: kept referenced so python never
# destroys a running QThread (a fatal abort); they end with the process
_STRAGGLERS: list = []
