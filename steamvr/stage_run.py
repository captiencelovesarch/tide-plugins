"""The program that does space.py's work, next to tide: tide's own threads all
wait for each other, and music can't wait for any of them.

It's told things on its input, a line of json each:
  {"go": {...}}        take the song from one pw-cat and give it to another
  {"stop": 1}          and stop that
  {"room": name}       the echo of one of the rooms it was started with
  {"on": 0..1, "out": 0..1, "wet": 0..1, "ways": [[x, y, z] * 9]}     how it is now
When the input closes it goes, so it can't outlive tide.
"""
from __future__ import annotations

import gc
import json
import os

for _v in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[_v] = "1"             # (before numpy) it's little work, often: other threads only get in its way

import subprocess
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.append(str(HERE))

import numpy as np  # noqa: E402

import space  # noqa: E402

BYTES = space.BLOCK * 2 * 4


def first(pid: int = 0, prio: int = 12) -> str:
    """before everything that isn't sound."""
    try:
        os.sched_setscheduler(pid, os.SCHED_RR | os.SCHED_RESET_ON_FORK, os.sched_param(prio))
        return "realtime"
    except (AttributeError, OSError):
        try:
            os.setpriority(os.PRIO_PROCESS, pid, -10)
            return "nice"
        except OSError:
            return "like anyone"


def say(**what) -> None:
    print(json.dumps(what), flush=True)


class Run:
    def __init__(self, rooms: dict) -> None:
        self.ears = space.Ears()
        self.rooms = {k: space.Room(space.Echo(**{**v, "taps": tuple(map(tuple, v.get("taps", ())))}))
                      for k, v in rooms.items()}
        self.silent = space.Room(space.Echo())
        self.room = ""
        self.now = {"on": 0.0, "out": 0.0, "wet": 1.0, "ways": [[0, 0, 1]] * len(space.PARTS)}
        self.going = threading.Event()
        self.over = False
        self.want: dict | None = None
        self.worst = self.mean = 0.0
        self.blocks = self.late = 0

    def cat(self, how: str, go: dict) -> subprocess.Popen:
        props = {"application.name": go["name"], "node.name": f"tide-space-{how}", "media.name": "in the world",
                 "node.group": go["group"], "node.latency": f"{space.BLOCK}/{space.RATE}", "media.role": "Music",
                 **({"node.autoconnect": False} if how == "in" else {}), **go.get(how, {})}
        c = subprocess.Popen(["pw-cat", "--record" if how == "in" else "--playback", "--raw", "--rate", str(space.RATE),
                              "--channels", "2", "--format", "f32", "--latency", str(space.BLOCK),
                              *(["--target", "0"] if how == "in" else []), "--properties", json.dumps(props), "-"],
                             stdin=subprocess.PIPE if how == "out" else subprocess.DEVNULL,
                             stdout=subprocess.PIPE if how == "in" else subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        first(c.pid, 13)                         # (it reads and writes our pipe like any program would)
        try:
            import fcntl
            fcntl.fcntl((c.stdin or c.stdout).fileno(), fcntl.F_SETPIPE_SZ, 8192 if how == "out" else 16384)
        except (ImportError, AttributeError, OSError):
            pass
        return c

    def play(self, go: dict) -> None:
        s, out = space.Space(self.ears), 0.0
        s.room = self.rooms.get(self.room, self.silent)
        src, dst = self.cat("in", go), self.cat("out", go)
        up = np.linspace(0, 1, space.BLOCK + 1, dtype=np.float32)[1:]
        ways = np.array(self.now["ways"], float)
        ones = np.ones(len(space.PARTS))
        self.worst = self.mean = 0.0
        self.blocks = self.late = 0
        try:
            dst.stdin.write(bytes(2 * BYTES))    # two blocks in hand
            dst.stdin.flush()
            while self.going.is_set() and not self.over:
                raw = src.stdout.read(BYTES)
                if len(raw) < BYTES:
                    break
                t0 = time.perf_counter()
                n = self.now
                ways = np.array(n["ways"], float)
                wanted = self.rooms.get(self.room, self.silent)
                wet = float(n["wet"])
                if wanted is not s.room:
                    # out of the old one first, or its tail is cut off
                    wet = 0.0
                    if s.wet == 0.0:
                        s.room = wanted
                        s.room.clear()
                        s.settle = 2.0
                x = np.frombuffer(raw, np.float32).reshape(-1, 2).T
                y = s.block(x, space.Now(ways, ones, wet, float(n["on"])))
                to = float(n["out"])
                y = y * (out + (to - out) * up)
                out = to
                took = time.perf_counter() - t0
                self.mean += (took - self.mean) * 0.01
                self.worst = max(self.worst, took)
                self.late += took > space.BLOCK / space.RATE
                self.blocks += 1
                dst.stdin.write(y.T.astype(np.float32).tobytes())
                dst.stdin.flush()
        except (OSError, ValueError) as exc:
            say(error=str(exc))
        finally:
            for c in (src, dst):
                try:
                    if c.stdin:
                        c.stdin.close()
                    c.terminate()
                    c.wait(1.0)
                except (OSError, subprocess.TimeoutExpired):
                    c.kill()
            say(stopped=True, blocks=self.blocks, ms=round(self.mean * 1000, 2), worst=round(self.worst * 1000, 2),
                late=self.late)

    def hear(self) -> None:
        for line in sys.stdin:
            try:
                w = json.loads(line)
            except ValueError:
                continue
            if "ways" in w or "on" in w or "out" in w:
                self.now = {**self.now, **w}
            if "room" in w:
                self.room = str(w["room"])
            if "go" in w:
                self.want = w["go"]
                self.going.set()
            if "stop" in w:
                self.going.clear()
        self.over = True
        self.going.set()

    def run(self) -> None:
        threading.Thread(target=self.hear, daemon=True).start()
        gc.collect()
        gc.freeze()
        gc.disable()
        sys.setswitchinterval(0.0005)
        say(ready=True, first=first(), late=round((space.Space.LATE + space.BLOCK) / space.RATE, 4))
        while not self.over:
            self.going.wait()
            if self.over:
                break
            self.play(self.want or {})
            if not self.over and self.going.is_set():        # it ended by itself
                self.going.clear()


if __name__ == "__main__":
    Run(json.loads(sys.argv[1]) if len(sys.argv) > 1 else {}).run()
