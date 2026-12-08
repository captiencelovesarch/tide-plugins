"""Our overlays. Once steamvr has shown one, it's never given back.

Steamvr has 128 places for overlays, everyone's together, and for each it
remembers the pictures it opened and the smaller copies it made of them. When
an overlay is destroyed it lets go of those, and goes on pointing at them. The
next overlay that gets the same place makes it let go of them again: of memory
that's somebody else's by then. It crashed with that, and all of steamvr with
it, whenever a world came up in the place of one that had been thrown away
(2026-12-06, twice. In both core files the places the last world had were
marked empty and still pointed at freed memory: compositor 2.19.6, +0x188850
and +0x443880. It's the same crash as on 2026-12-05, without any of this, so
any program that destroys an overlay can set it off for the next one).

An overlay that's alive can have another picture, of another size, as often as
you like. So what one world is done with is put aside, and the next world
takes it. And when we connect again while steamvr kept running (the plugin was
updated), the places our last overlays had are left alone: something is
created there, so nobody else gets them, and never shown.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

log = logging.getLogger("tide.plugin.steamvr")

COPIES = 3                     # steamvr shares up to three of one picture. made at once, none is made mid-way
PLACES = 128


def place_of(h: int) -> int:
    """an overlay's handle has its place in it."""
    return int(h) & 0xFFFFFFFF


def running(proc: Path = Path("/proc")) -> str:
    """which steamvr this is: it has new places each time it starts. "" where
    that can't be told."""
    try:
        for p in proc.iterdir():
            if p.name.isdigit() and (p / "comm").read_text().strip() == "vrserver":
                return f"{p.name}:{(p / 'stat').read_text().rsplit(')', 1)[1].split()[19]}"
    except (OSError, IndexError):
        pass
    return ""


class Share:
    def __init__(self) -> None:
        self.file: Path | None = None
        self.server = ""
        self.burnt: set[int] = set()             # places earlier sessions left broken
        self.mine: set[int] = set()              # and the ones this one will, once it's over
        self.blank: list[int] = []
        self.aside: dict[str, list] = {}         # kind -> (how big its picture was, the overlay)
        self.keys: set[str] = set()

    def start(self, file: Path | None, server: str | None = None) -> None:
        """connected. whatever there was is gone."""
        self.file, self.server = file, running() if server is None else server
        self.burnt, self.mine, self.blank, self.aside, self.keys = set(), set(), [], {}, set()
        if file is None or not self.server:
            return
        try:
            was = json.loads(file.read_text(encoding="utf-8"))
            if was.get("steamvr") == self.server:
                self.burnt = {int(p) for p in was["places"]}
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            pass

    def shown(self, h: int) -> None:
        """from now on its place is no good to anyone else."""
        p = place_of(h)
        if p in self.mine or p >= PLACES:
            return
        self.mine.add(p)
        if self.file is None or not self.server:
            return
        try:
            self.file.write_text(json.dumps({"steamvr": self.server, "places": sorted(self.burnt | self.mine)}),
                                 encoding="utf-8")
        except OSError as exc:
            log.warning("couldn't write down our overlays: %s", exc)

    def take(self, ov, kind: str, key: str, name: str) -> int:
        """one that was put aside, or a new one. the same ``kind`` has the
        same flags. raises what openvr raises when there are none left."""
        if self.aside.get(kind):
            return self.aside[kind].pop()[1]
        return self._new(ov, key, name)

    def _new(self, ov, key: str, name: str) -> int:
        while True:
            # (what was put aside still has the key it was made with)
            free = key if key not in self.keys else f"{key}.{len(self.keys)}"
            self.keys.add(free)
            h = ov.createOverlay(free, name)
            if h is None or place_of(h) not in self.burnt:
                return h
            self.blank.append(h)

    def put(self, ov, kind: str, h: int, size: float = 0.0) -> None:
        """done with it, for now. the one with the biggest picture goes
        first, so its memory does."""
        ov.hideOverlay(h)
        ov.setOverlayAlpha(h, 1.0)
        ov.setOverlayColor(h, 1.0, 1.0, 1.0)
        self.aside.setdefault(kind, []).append((size, h))
        self.aside[kind].sort(key=lambda a: a[0])

    def stock(self, ov, kind: str, n: int, key: str, name: str) -> bool:
        """have ``n`` of them aside. False: steamvr has no more."""
        shelf = self.aside.setdefault(kind, [])
        try:
            while len(shelf) < n:
                shelf.insert(0, (0.0, self._new(ov, key, name)))
        except Exception as exc:  # noqa: BLE001 - openvr's own kinds, 128 of them are in use
            log.warning("steamvr has no overlays left: %s", exc)
            return False
        return True
