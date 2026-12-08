"""Everything but the music, heard from under water: while you're in a
world, other programs go through a low-pass and come down in volume.

Linux, on PipeWire. A child process holds the filter as a sink of its own
(``tide-under``), and the other programs' cables are plugged into it
instead of where they went. Cables, because moving the streams the usual
way (``pactl move-sink-input``) loses to EasyEffects, which pulls every
stream back at once (2026-12-06). It leaves cables alone, and the filter's
output goes through it like anything else.

They're plugged in while the filter is still wide open, the new cable
before the old one comes out, so the change itself makes no sound. Then
the filter closes as the wave comes over you. Going back is the same in
reverse.

If tide crashes, a program left plugged into a filter that's gone would be
silent. So the child is a shell that reads what we send it, always has the
commands that plug everything back, and runs them when its input closes,
which is what happens when tide goes for any reason.

Other systems have no filter per program: ``available()`` says no and the
world comes without this.
"""
from __future__ import annotations

import json
import logging
import os
import queue
import shutil
import subprocess
import sys
import threading

log = logging.getLogger("tide.plugin.steamvr")

SINK = "tide-under"
HALF_HZ, UNDER_HZ = 2400.0, 430.0
UNDER_GAIN = 0.34
STEP_S = 0.008              # how often the volumes move on, and by no more than...
STEP_MAX = 0.02             # ...this, whatever the wave does
BLOCK = "256/48000"         # pipewire takes a change once a block. in its usual
#                             40 ms blocks each one was a small click
LOOK_S = 1.5                # how often to look for sounds that started since
TOOLS = ("sh", "pw-cli", "pw-link", "pw-dump")
VOICE = ("discord", "vesktop", "webcord", "equibop", "mumble", "teamspeak", "teams", "zoom", "signal",
         "element", "telegram", "steam voice", "webrtc")

# lines go on to pw-cli. one that starts with "@ " is what to run at the end
GUARD = ('r=; { while IFS= read -r l; do case "$l" in "@ "*) r="${l#@ }";; *) printf "%s\\n" "$l";; '
         'esac; done; eval "$r"; echo quit; } | pw-cli >/dev/null 2>&1')


def undo(home: list, ours: list) -> str:
    """what to run at the end, for that shell: the cables as they were, then
    ours out, and only a moment later may our sink go. WirePlumber presses
    pause on every player that's plugged into a sink when that goes, and it
    paused tide each time you came up (2026-12-07)."""
    def all_at_once(how: str, cables: list) -> str:
        return " ".join(f"pw-link {how}{a} {b} 2>/dev/null &" for a, b in cables) + " wait; "
    return all_at_once("", home) + all_at_once("-d ", ours) + "sleep 0.3"



class Cables:
    """what was plugged in where before us, and what's ours, as (from port, to
    port). Once a port is gone PipeWire gives its number to another one: a song
    ended while you were under, the next one's ports had the old one's numbers
    the other way round, and its left side came back into your right ear
    (2026-12-07). So a cable only counts while both its ends are the ones they
    were. Those have a serial, and that's never used again."""

    def __init__(self) -> None:
        self.home: list[tuple[int, int]] = []
        self.ours: list[tuple[int, int]] = []
        self._ends: dict[int, object] = {}

    def note(self, dump: list[dict], plug=(), pull=()) -> bool:
        """as of this dump, and what's about to change. True if how to undo it
        is another now."""
        now = {o["id"]: (o.get("info") or {}).get("props", {}).get("object.serial", o["id"])
               for o in dump if str(o.get("type", "")).endswith(":Port")}
        if not now:
            return False                         # it didn't answer. that's no reason to forget anything
        was = (self.home, self.ours)
        home, ours = ([c for c in cables if all(p in now and now[p] == self._ends[p] for p in c)] for cables in was)
        self.home = home + [c for c in pull if c not in home]
        self.ours = ours + [c for c in plug if c not in ours]
        self._ends = {p: now.get(p) for c in self.home + self.ours for p in c}
        return (self.home, self.ours) != was

    def undo(self) -> str:
        return "@ " + undo(self.home, self.ours)

    def give_back(self, shell: subprocess.Popen, ask) -> None:
        """``shell`` (GUARD) plugs it all back and goes. ``ask``: for a dump."""
        try:
            if self.note(ask()):                 # something may have ended since
                shell.stdin.write(self.undo() + "\n")
        except (OSError, ValueError, subprocess.SubprocessError):
            pass                                 # it knows how it was a moment ago
        shell.stdin.close()
        shell.wait(3.0)


def _module() -> str:
    """three copies of the sound, clear, half under and under, each with a
    volume. turning one filter's cutoff instead came out as clicks: its
    insides jump with every change (2026-12-06). a volume that moves a
    hair at a time doesn't."""
    nodes, links = ["{ type = builtin name = in label = copy }"], []
    for name, hz in (("half", HALF_HZ), ("under", UNDER_HZ)):
        nodes += [f'{{ type = builtin name = {name}1 label = bq_lowpass control = {{ "Freq" = {hz} "Q" = 0.54 }} }}',
                  f'{{ type = builtin name = {name}2 label = bq_lowpass control = {{ "Freq" = {hz} "Q" = 1.31 }} }}']
        links += [("in:Out", f"{name}1:In"), (f"{name}1:Out", f"{name}2:In")]
    for i, (name, src) in enumerate((("clear", "in:Out"), ("half", "half2:Out"), ("under", "under2:Out"))):
        on = 1.0 if name == "clear" else 0.0
        nodes.append(f'{{ type = builtin name = {name}-vol label = linear control = {{ "Mult" = {on} "Add" = 0.0 }} }}')
        links += [(src, f"{name}-vol:In"), (f"{name}-vol:Out", f"sum:In {i + 1}")]
    nodes.append("{ type = builtin name = sum label = mixer }")
    wires = " ".join(f'{{ output = "{x}" input = "{y}" }}' for x, y in links)
    return ('load-module libpipewire-module-filter-chain { node.description = "tide, under" '
            f'media.name = "tide, under" filter.graph = {{ nodes = [ {" ".join(nodes)} ] links = [ {wires} ] '
            'inputs = [ "in:In" ] outputs = [ "sum:Out" ] } audio.channels = 2 audio.position = [ FL FR ] '
            f'capture.props = {{ node.name = "{SINK}" media.class = Audio/Sink node.latency = {BLOCK} }} '
            f'playback.props = {{ node.name = "{SINK}-out" node.passive = true node.latency = {BLOCK} }} }}')


def available() -> bool:
    return sys.platform.startswith("linux") and all(shutil.which(p) for p in TOOLS)


def levels(level: float) -> dict[str, float]:
    """how loud each of the three is, for how far under you are."""
    level = max(0.0, min(1.0, level))
    a, b = (max(0.0, min(1.0, v)) for v in (level * 2.0, level * 2.0 - 1.0))
    a, b = a * a * (3 - 2 * a), b * b * (3 - 2 * b)
    gain = 1.0 - (1.0 - UNDER_GAIN) * level
    return {"clear": (1.0 - a) * gain, "half": (a - b) * gain, "under": b * gain}


def _ours(p: dict, pid: int, keep_voice: bool) -> bool:
    """a stream that stays as it is: tide's own, the filter's, voice chat."""
    if str(p.get("application.process.id", "")) == str(pid) or p.get("application.name") == "tide":
        return True
    if str(p.get("node.name", "")).startswith(SINK):
        return True
    who = " ".join(str(p.get(k, "")) for k in ("application.name", "application.process.binary",
                                               "media.name", "node.name")).lower()
    return keep_voice and (str(p.get("media.role", "")).lower() in ("phone", "communication")
                           or any(v in who for v in VOICE))


def plan(dump: list[dict], pid: int, keep_voice: bool) -> tuple[int | None, list, list]:
    """pw-dump's picture of the sound: (the filter's node, cables to plug
    in, cables to pull), a cable as (from port, to port)."""
    nodes, ports, cables = {}, {}, []
    for o in dump:
        info = o.get("info") or {}
        p = info.get("props") or {}
        kind = str(o.get("type", "")).rsplit(":", 1)[-1]
        if kind == "Node":
            nodes[o["id"]] = p
        elif kind == "Port":
            ports[o["id"]] = (p.get("node.id"), p.get("port.direction"), str(p.get("audio.channel", "")))
        elif kind == "Link":
            cables.append((info.get("output-port-id"), info.get("input-port-id")))
    sink = next((i for i, p in nodes.items() if p.get("node.name") == SINK), None)
    if sink is None:
        return None, [], []
    side = {ch: i for i, (n, d, ch) in ports.items() if n == sink and d == "in"}
    if "FL" not in side or "FR" not in side:
        return None, [], []
    plug, pull = [], []
    for a, b in cables:
        node, _d, ch = ports.get(a, (None, "", ""))
        p = nodes.get(node) or {}
        if p.get("media.class") != "Stream/Output/Audio" or _ours(p, pid, keep_voice):
            continue
        to = ports.get(b, (None,))[0]
        if to == sink or (nodes.get(to) or {}).get("media.class") == "Stream/Input/Audio":
            continue                             # ours already, or somebody listening in: a recorder, a visualizer
        pull.append((a, b))
        # left to left, right to right, and what's in the middle to both
        into = ["FL"] if ch.endswith("L") else ["FR"] if ch.endswith("R") else ["FL", "FR"]
        plug += [(a, side[s]) for s in into if (a, side[s]) not in plug and (a, side[s]) not in cables]
    return sink, plug, pull


class Muffle:
    """``set(level)`` from any thread, as often as you like. The work is on
    a thread of its own: these are round trips to the sound server, and
    the vr thread has 7 ms a frame."""

    def __init__(self, keep_voice: bool = True) -> None:
        self.keep_voice = keep_voice
        self.on = True
        self.child: subprocess.Popen | None = None
        self.node: int | None = None
        self.cables = Cables()
        self._want = 0.0
        self._armed = self._stop = False
        self._wake: queue.Queue = queue.Queue(maxsize=1)
        self._thread: threading.Thread | None = None

    # ---- from the vr thread ----

    def arm(self) -> None:
        """a pull has started: have the filter there, wide open, before it
        has to do anything."""
        if self._armed or self._stop or not self.on or not available():
            return
        self._armed = True
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, name="tide-under-sound", daemon=True)
            self._thread.start()
        self._poke()

    def set(self, level: float) -> None:
        if level != self._want and (abs(level - self._want) > 0.002 or level in (0.0, 1.0)):
            self._want = level
            self._poke()

    def rest(self) -> None:
        """you're all the way out."""
        if self._armed or self._want:
            self._want, self._armed = 0.0, False
            self._poke()

    def close(self) -> None:
        self._stop = True
        self._poke()
        if self._thread is not None:
            self._thread.join(3.0)

    def _poke(self) -> None:
        try:
            self._wake.put_nowait(None)
        except queue.Full:
            pass

    # ---- its own thread ----

    def _dump(self) -> list[dict]:
        r = subprocess.run(["pw-dump"], capture_output=True, text=True, timeout=3)
        try:
            return json.loads(r.stdout or "[]")
        except ValueError:
            return []

    def _say(self, line: str) -> None:
        self.child.stdin.write(line + "\n")
        self.child.stdin.flush()

    def _start(self) -> bool:
        # a session of its own: ctrl+c in a terminal must reach tide only,
        # or the guard would be gone before it had plugged anything back
        self.child = subprocess.Popen(["sh", "-c", GUARD], stdin=subprocess.PIPE, text=True,
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                      start_new_session=True)
        self._say(_module())
        for _ in range(40):
            threading.Event().wait(0.03)
            self.node = plan(self._dump(), os.getpid(), self.keep_voice)[0]
            if self.node is not None:
                return True
        return False

    def _tune(self, level: float) -> None:
        self._say(f"set-param {self.node} Props {{ params = [ "
                  + " ".join(f'"{n}-vol:Mult" {v:.5f}' for n, v in levels(level).items()) + " ] }")

    @staticmethod
    def _cable(a: int, b: int, pull: bool = False) -> None:
        subprocess.run(["pw-link", *(["-d"] if pull else []), str(a), str(b)], timeout=3,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def _replug(self) -> None:
        """whatever plays now, and whatever has started since."""
        dump = self._dump()
        _sink, plug, pull = plan(dump, os.getpid(), self.keep_voice)
        if self.cables.note(dump, plug, pull):
            self._say(self.cables.undo())        # before anything changes: how to undo it
        for a, b in plug:
            self._cable(a, b)
        for a, b in pull:
            self._cable(a, b, pull=True)

    def _end(self) -> None:
        """closing its input is enough: it plugs everything back, then the
        filter goes."""
        c, self.child, self.node = self.child, None, None
        cables, self.cables = self.cables, Cables()
        if c is None:
            return
        try:
            cables.give_back(c, self._dump)
        except (OSError, subprocess.SubprocessError):
            log.warning("the sound filter's helper didn't end by itself")

    def _run(self) -> None:
        told, pace = 0.0, threading.Event()
        while not self._stop:
            try:
                self._wake.get(timeout=LOOK_S if self.child is not None else None)
            except queue.Empty:
                pass
            if self._stop:
                break
            try:
                if self._armed and self.child is None:
                    if not self._start():
                        raise OSError("pipewire didn't make the filter")
                    told = 0.0
                    self._replug()
                if self.child is None:
                    continue
                if self._want != told:
                    told += max(-STEP_MAX, min(STEP_MAX, self._want - told))
                    self._tune(told)
                    pace.wait(STEP_S)
                    if self._want != told:
                        self._poke()
                elif self._armed:
                    self._replug()
                if not self._armed and told == 0.0:
                    pace.wait(0.15)            # wide open a moment before it goes
                    self._end()
            except (OSError, ValueError, subprocess.SubprocessError) as exc:
                log.warning("the other sound stays as it is: %s", exc)
                self._end()
                self._armed = False
        self._end()
