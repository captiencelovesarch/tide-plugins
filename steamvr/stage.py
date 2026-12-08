"""Gets tide's music through space.py and back out, while you're in a world.

Linux, on PipeWire, with cables like muffle.py (why cables: it says there).
From the moment you start to pull, tide is plugged into two things: a volume
of ours that goes on to wherever tide went before, and stage_run.py, which puts
the song into the world, 59 ms later (measured: the two pw-cats, what's kept
in hand, and the split). As the wave comes over you the one goes down and the
other up. That's a tenth of a second in which you hear both, right in the
middle of the whoosh.

Nothing can leave you in silence: the cables as they were are with a shell that
plugs them back when its input closes, so also when tide is gone. If the other
program dies, our volume goes up again.

Where there's no pipewire, or no python to start, ``available()`` says no and
the world comes with the music as it always was.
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
from dataclasses import asdict
from pathlib import Path

import numpy as np

from .muffle import GUARD, TOOLS, Cables

log = logging.getLogger("tide.plugin.steamvr")

HERE = Path(__file__).resolve().parent
SINK, IN, OUT = "tide-direct", "tide-space-in", "tide-space-out"
OVER, BACK = 0.24, 0.13          # how far the wave has come when the music changes over, and back
STEP_S, STEP = 0.006, 0.05       # our volume goes in steps: this often, by this much
BLOCK = "256/48000"
LOOK_S = 0.4                     # how often to see whether tide has another stream
LATE_S = 0.059                   # how much later you hear it


def available() -> bool:
    return (sys.platform.startswith("linux") and all(shutil.which(p) for p in (*TOOLS, "pw-cat"))
            and Path(sys.executable or "").name.startswith("python") and not getattr(sys, "frozen", False))


def _module(extra: str = "") -> str:
    return ('load-module libpipewire-module-filter-chain { node.description = "tide, direct" media.name = "tide" '
            'filter.graph = { nodes = [ { type = builtin name = vol label = linear control = { "Mult" = 1.0 "Add" = 0.0 } } ] '
            'inputs = [ "vol:In" ] outputs = [ "vol:Out" ] } audio.channels = 2 audio.position = [ FL FR ] '
            f'capture.props = {{ node.name = "{SINK}" media.class = Audio/Sink node.latency = {BLOCK} }} '
            f'playback.props = {{ node.name = "{SINK}-out" application.name = "tide" node.passive = true node.latency = {BLOCK} {extra} }} }}')


def plan(dump: list[dict], who: str) -> tuple[dict[str, int], list, list]:
    """pw-dump's picture of the sound: (our nodes, cables to plug in, cables
    to pull), a cable as (from port, to port). ``who``: tide's stream."""
    nodes, ports, cables = {}, {}, []
    for o in dump:
        info = o.get("info") or {}
        p = info.get("props") or {}
        kind = str(o.get("type", "")).rsplit(":", 1)[-1]
        if kind == "Node":
            nodes[o["id"]] = p
        elif kind == "Port":
            ports[o["id"]] = (p.get("node.id"), str(info.get("direction") or p.get("port.direction") or "")[:2],
                              str(p.get("audio.channel", "")))
        elif kind == "Link":
            cables.append((info.get("output-port-id"), info.get("input-port-id")))
    ours = {p.get("node.name"): i for i, p in nodes.items() if p.get("node.name") in (SINK, IN, OUT)}
    into = {n: {ch: i for i, (node, d, ch) in ports.items() if node == ours.get(n) and d == "in"} for n in (SINK, IN)}
    if any(not {"FL", "FR"} <= set(v) for v in into.values()):
        return ours, [], []
    mine = {i for v in into.values() for i in v.values()}
    plug, pull = [], []
    for i, (node, d, ch) in ports.items():
        p = nodes.get(node) or {}
        if d != "ou" or p.get("node.name") != who or p.get("media.class") != "Stream/Output/Audio":
            continue
        # (whoever listens in stays plugged in: a recorder, tide's own visualizer)
        went = [c for c in cables if c[0] == i
                and (c[1] in mine or (nodes.get(ports.get(c[1], (None,))[0]) or {}).get("media.class") != "Stream/Input/Audio")]
        if not went:
            continue                             # it isn't plugged in anywhere: it's not playing
        pull += [c for c in went if c[1] not in mine]
        sides = ["FL"] if ch.endswith("L") else ["FR"] if ch.endswith("R") else ["FL", "FR"]
        plug += [(i, v[s]) for v in into.values() for s in sides if (i, v[s]) not in cables]
    return ours, plug, pull


class Stage:
    """``aim`` and ``set`` from the vr thread, every frame: they only leave
    word. The sound server is asked and told things on a thread of its own."""

    def __init__(self, rooms: dict, who: str = "tide", out: dict | None = None, direct: str = "") -> None:
        self.rooms, self.who = rooms, who
        self.more, self.direct = out or {}, direct           # (for a test: where it should go instead)
        self.on = True
        self.kid: subprocess.Popen | None = None
        self.guard: subprocess.Popen | None = None
        self.node: int | None = None
        self.ready = threading.Event()
        self.told: dict = {}                     # what the kid said last
        self.report = ""                         # how it went, for the log. whoever reads it empties it
        self.cables = Cables()
        self.over = False                        # you hear it through the world
        self.x = 0.0
        self._vol = 1.0
        self._armed = self._stop = False
        self._wake: queue.Queue = queue.Queue(maxsize=1)
        self._thread: threading.Thread | None = None

    # ---- from the vr thread ----

    def warm(self) -> None:
        """have the other program there: it takes a second to start."""
        if self.kid is not None or self._stop or not self.on or not available():
            return
        try:
            self.kid = subprocess.Popen(
                [sys.executable, "-I", str(HERE / "stage_run.py"), json.dumps({k: asdict(e) for k, e in self.rooms.items()})],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, start_new_session=True)
            os.set_blocking(self.kid.stdin.fileno(), False)     # if it hangs, the headset mustn't
            threading.Thread(target=self._listen, args=(self.kid,), daemon=True).start()
        except OSError as exc:
            log.warning("the music stays as it is: %s", exc)
            self.on = False

    def arm(self) -> None:
        """a pull has started."""
        if self._armed or self._stop or not self.on or self.kid is None or not self.ready.is_set():
            return
        self._armed = True
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, name="tide-space", daemon=True)
            self._thread.start()
        self._poke()

    def set(self, x: float) -> None:
        """how far the wave has come."""
        self.x = x
        over = self._armed and (x > BACK if self.over else x > OVER)
        if over != self.over:
            self.over = over
            self._poke()

    def aim(self, ways, wet: float, room: str) -> None:
        """where the song's parts are from where you are and look: x right,
        y up, z ahead."""
        if self._armed:
            t = max(0.0, min(1.0, (self.x - OVER) / 0.5))
            self._tell(on=round(t * t * (3 - 2 * t), 4), out=1.0 if self.over else 0.0, wet=round(float(wet), 3), room=room,
                       ways=np.round(np.asarray(ways, float), 4).tolist())

    def rest(self) -> None:
        """you're all the way out."""
        if self._armed:
            self._armed = self.over = False
            self._poke()

    def close(self) -> None:
        self._stop = True
        self._poke()
        if self._thread is not None:
            self._thread.join(3.0)
        self._quit()

    def behind(self) -> float:
        """how much later than usual you hear it, seconds."""
        return LATE_S if self.over and self.guard is not None else 0.0

    def _poke(self) -> None:
        try:
            self._wake.put_nowait(None)
        except queue.Full:
            pass

    def _tell(self, **what) -> bool:
        k = self.kid
        if k is None:
            return False
        try:
            os.write(k.stdin.fileno(), (json.dumps(what) + "\n").encode())
            return True
        except BlockingIOError:
            return False                         # it's behind. the next one counts
        except (OSError, ValueError):
            return False

    # ---- its own threads ----

    def _listen(self, kid) -> None:
        for line in kid.stdout:
            try:
                self.told = json.loads(line)
            except ValueError:
                continue
            if self.told.get("ready"):
                self.ready.set()
            elif self.told.get("stopped"):
                t = self.told
                self.report = (f"{t.get('blocks', 0) * 512 / 48000:.0f} s, {t.get('ms')} ms a block of 10.7, "
                               f"worst {t.get('worst')}, {t.get('late')} too late")
        self.ready.clear()
        self._poke()

    def _dump(self) -> list[dict]:
        r = subprocess.run(["pw-dump"], capture_output=True, text=True, timeout=3)
        try:
            return json.loads(r.stdout or "[]")
        except ValueError:
            return []

    @staticmethod
    def _cables() -> str:
        """what's plugged in where, in short: a whole dump is a lot to read
        twice a second."""
        return subprocess.run(["pw-link", "-l", "-I"], capture_output=True, text=True, timeout=3).stdout

    def _say(self, line: str) -> None:
        self.guard.stdin.write(line + "\n")
        self.guard.stdin.flush()

    @staticmethod
    def _cable(a: int, b: int, pull: bool = False) -> None:
        subprocess.run(["pw-link", *(["-d"] if pull else []), str(a), str(b)], timeout=3,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def _start(self) -> None:
        self.guard = subprocess.Popen(["sh", "-c", GUARD], stdin=subprocess.PIPE, text=True, start_new_session=True,
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self._say(_module(self.direct))
        self._tell(go={"name": "tide", "group": "tide-space", "out": self.more}, out=0.0, on=0.0)
        self._vol = 1.0
        for _ in range(50):
            threading.Event().wait(0.03)
            ours = plan(self._dump(), self.who)[0]
            if {SINK, IN, OUT} <= set(ours):
                self.node = ours[SINK]
                return
        raise OSError("pipewire didn't make what was asked for")

    def _replug(self) -> None:
        dump = self._dump()
        _ours, plug, pull = plan(dump, self.who)
        if self.cables.note(dump, plug, pull):
            self._say(self.cables.undo())        # before anything changes: how to undo it
        for a, b in plug:
            self._cable(a, b)
        for a, b in pull:
            self._cable(a, b, pull=True)

    def _fade(self, to: float) -> None:
        pace = threading.Event()
        while self._vol != to:
            self._vol = min(to, self._vol + STEP) if to > self._vol else max(to, self._vol - STEP)
            self._say(f'set-param {self.node} Props {{ params = [ "vol:Mult" {self._vol:.3f} ] }}')
            pace.wait(STEP_S)

    def _end(self) -> None:
        g, self.guard, self.node = self.guard, None, None
        cables, self.cables = self.cables, Cables()
        if g is None:
            return
        try:
            cables.give_back(g, self._dump)      # and then our volume goes
        except (OSError, subprocess.SubprocessError):
            log.warning("the sound helper didn't end by itself")
        self._tell(stop=1)

    def _quit(self) -> None:
        k, self.kid = self.kid, None
        if k is None:
            return
        try:
            k.stdin.close()
            k.wait(1.5)
        except (OSError, subprocess.SubprocessError):
            k.kill()
            k.wait()

    def _run(self) -> None:
        seen = ""
        while not self._stop:
            try:
                self._wake.get(timeout=LOOK_S if self.guard is not None else None)
            except queue.Empty:
                pass
            if self._stop:
                break
            try:
                alive = self.ready.is_set()
                if self._armed and self.guard is None and alive:
                    self._start()
                    self._replug()
                    seen = self._cables()
                if self.guard is None:
                    continue
                want = 0.0 if self.over and alive else 1.0
                if self._vol != want:
                    self._fade(want)
                if not alive:
                    log.warning("the program that puts the music into the world is gone")
                    self.on = self._armed = self.over = False
                if self._armed:
                    now = self._cables()
                    if now != seen:
                        self._replug()
                        seen = self._cables()
                else:
                    threading.Event().wait(0.05)
                    self._end()
            except (OSError, ValueError, subprocess.SubprocessError) as exc:
                log.warning("the music stays as it is: %s", exc)
                self._end()
                self._armed = self.over = False
        self._end()
