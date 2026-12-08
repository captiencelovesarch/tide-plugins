"""What the tide it's running in can do. the plugin goes back to tide 3.0,
and half of what the menu wants arrived in 4: every feature asks here
first, and one that isn't there has no button.
"""
from __future__ import annotations


class Able:
    def __init__(self, ctx) -> None:
        self.ctx = ctx
        q, m = ctx.queue, ctx.music
        self.edit = all(hasattr(q, n) for n in ("remove", "move", "clear"))
        self.add = hasattr(q, "add")
        self.queue_radio = hasattr(q, "set_radio")
        self.home = hasattr(m, "home")
        self.pages = all(hasattr(m, n) for n in ("page", "artist_of", "album_of"))
        self.playlists = all(hasattr(m, n) for n in ("can_add", "playlists_for", "add_to_playlist"))
        self.new_playlist = self.playlists and hasattr(m, "create_playlist")
        self.dislike = hasattr(m, "dislike")
        fx, sleep = getattr(ctx, "fx", None), getattr(ctx, "sleep", None)
        self.fx = fx is not None and fx.available()
        self.sleep = sleep is not None and sleep.available()
        # before tide 4 this call raised, whatever was in the queue: the
        # list can't be read at all there, only the next song can
        self.queue = self._queue() is not None

    def _queue(self) -> list | None:
        try:
            return self.ctx.queue.tracks()
        except TypeError:
            return None

    def tracks(self) -> list:
        return (self._queue() or []) if self.queue else []

    def index(self) -> int:
        return self.ctx.queue.current_index() if self.queue else -1

    def lyric_offset(self) -> float:
        f = getattr(self.ctx.lyrics, "offset", None)
        return f() if f is not None else 0.0
