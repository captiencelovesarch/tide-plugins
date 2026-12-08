"""The menu's pages: what's beside the player. Each has a name for the
header, maybe a button or two of its own up there, and fills the rest.

``owner`` is the panel: it has the look, the covers, what this tide can do
(able.py), the way to the next page (push) and back, and a line at the
bottom for "added to late drives".
"""
from __future__ import annotations

import json
import time

import shiboken6
from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QPainter

from .feed import Feed, Heading, Hero, Line, Note, Pair, Pills, Song, tile_rows
from .look import Look, clock, text
from .parts import Button, Choices, Part, blank_cover

RECENT_MAX = 8
FRESH_S = 600.0                 # how long home and the library are good for
KINDS = (("songs", "songs"), ("albums", "albums"), ("artists", "artists"), ("playlists", "playlists"))
SECTIONS = (("playlists", "playlists"), ("liked", "liked"), ("albums", "albums"),
            ("artists", "artists"))


class Page(Part):
    """``tools``: its own buttons, shown in the header."""

    name = ""

    def __init__(self, owner) -> None:
        super().__init__(owner)
        self.owner = owner
        self.ctx = owner.ctx
        self.tools: list[Button] = []
        self.look = owner.look

    def say(self, words: str, *args) -> str:
        return self.look.say(words, *args)

    def head(self) -> tuple[str, str]:
        """(title, a quieter bit after it)"""
        return self.say(self.name), ""

    def opened(self) -> None:
        """it came up"""

    def left(self) -> None:
        """it went: another page is up, or the menu closed"""

    def easy(self) -> bool:
        """what moves on it is fine at 60 pictures a second"""
        return False

    def refresh(self) -> None:
        """something in tide changed"""

    def progress(self) -> None:
        """the song moved on"""

    def tick(self, _now: float) -> bool:
        """True while something on it moves"""
        return False

    def tool(self, label: str, act, *, away: bool = False) -> Button:
        b = Button(self, label=label, px=22)
        b.clicked.connect(act)
        b.away = away
        b.hide()
        self.tools.append(b)
        return b

    def show_tools(self, **shown) -> None:
        """which of them there's a use for right now, by attribute name"""
        new = [(getattr(self, name), not on) for name, on in shown.items()]
        if any(b.away != away for b, away in new):
            for b, away in new:
                b.away = away
            self.owner.heading_changed(self)

    def restyle(self, look: Look) -> None:
        super().restyle(look)
        for w in self.findChildren(Part, "", Qt.FindDirectChildrenOnly) + self.tools:
            w.restyle(look)


class FeedPage(Page):
    """a page that's one list"""

    top = 0                      # room above the list

    def __init__(self, owner) -> None:
        super().__init__(owner)
        self.feed = Feed(self, owner.covers)
        if self.look is not None:
            self.feed.restyle(self.look)
        self._gen = 0

    def resizeEvent(self, _e) -> None:
        self.feed.setGeometry(0, self.top, self.width(), self.height() - self.top)

    def tick(self, now: float) -> bool:
        return self.feed.tick(now)

    def ask(self, what, *args, done) -> None:
        """``what(*args, on_done, on_error)`` with "loading" until it answers.
        an answer that comes after you asked for something else is dropped."""
        self._gen += 1
        gen = self._gen
        self.feed.say(self.say("loading"))

        def got(result) -> None:
            if gen == self._gen and shiboken6.isValid(self):
                done(result)
                self.owner.heading_changed(self)
                self.touch()

        def failed(exc) -> None:
            if gen == self._gen and shiboken6.isValid(self):
                self.feed.say(self.say("couldn't load it: {}", str(exc)[:120]))
        what(*args, got, failed)

    def song_rows(self, tracks: list, play) -> list:
        """``play(i)``: what pressing row ``i`` does"""
        out = []
        for i, t in enumerate(tracks):
            row = Song(t)
            row.act = lambda key, i=i, t=t: self.owner.open_song(t) if key == "more" else play(i)
            out.append(row)
        return out

    def tiles(self, items: list) -> list:
        out = tile_rows(items)
        for row in out:
            row.act = lambda key: self.owner.open_thing(items[int(key)])
        return out

    def all_pills(self, tracks: list) -> list[tuple[str, str, str, bool]]:
        return [("play", "play", self.say("play"), False),
                ("shuffle", "shuffle", self.say("shuffle"), False),
                ("radio", "radio", self.say("radio"), False)] if tracks else []

    def play_all(self, key: str, tracks: list) -> None:
        if key == "radio":
            self.ctx.music.radio(tracks[0])
        else:
            self.ctx.music.play(tracks, shuffle=key == "shuffle")


# ---------------------------------------------------------------------------
# the queue
# ---------------------------------------------------------------------------

class QueuePage(FeedPage):
    name = "queue"
    ASK_S = 4.0                  # how long "clear?" waits for the second press

    def __init__(self, owner) -> None:
        super().__init__(owner)
        self.tracks: list = []
        self.here = -1
        self.editing = False
        self._stale = True
        self._read = 0
        self._built = None           # what the rows were last made from
        self._asked = -1e9
        # the way back to the song that's playing, when you've scrolled off
        self.jump = self.tool("now playing", lambda: self.find_current(glide=True), away=True)
        self.clear_btn = self.tool("clear", self._clear, away=True)
        self.save_btn = self.tool("save", self._save, away=True)
        self.edit_btn = self.tool("edit", self._toggle_edit)
        self.feed.scrolled.connect(self._sync_tools)
        self.feed.carried.connect(lambda a, b: self.ctx.queue.move(a, b))

    def head(self):
        n = len(self.tracks)
        where = self.say("{} of {}", self.here + 1, n) if self.here >= 0 else (str(n) if n else "")
        return self.say("queue"), where

    # ---- what's in it ----

    def changed(self) -> None:
        """songs came, went or moved. read when somebody looks."""
        self._stale = True
        if self.isVisible() and self.owner.up:
            self.refresh()

    def opened(self) -> None:
        if self.editing:
            self._toggle_edit()
        self.refresh()
        self.find_current()

    def refresh(self) -> None:
        able = self.owner.able
        if self.feed.carrying():
            return                       # the row in your hand stays there
        here = able.index()
        if self._stale or here != self.here:
            followed = self.here >= 0 and self.feed.in_view(self.here)
            if self._stale:
                self.tracks = able.tracks()
                self._read += 1
                self._stale = False
            moved, self.here = here != self.here, here
            self._build()
            # a new song: go along with it, unless you're looking elsewhere
            if moved and followed and not self.editing:
                self.find_current(glide=True)
        else:
            self._build()
        self._sync_tools()

    def _build(self) -> None:
        if not self.owner.able.queue:
            self._peek()
            return
        q = self.ctx.queue
        shuffled = q.shuffle()
        up = q.up_next() if shuffled else None
        nxt = up.id if up is not None else None
        radio = q.radio() if self.owner.able.queue_radio else None
        # refresh() comes with every little change in tide. new rows would
        # drop the press you're in the middle of, so only when they differ
        want = (self._read, self.here, self.editing, shuffled, nxt, radio, self.look.n)
        if want == self._built:
            return
        self._built = want
        if not self.tracks:
            self.feed.say(self.say("nothing queued. pick something from home, search or your library"
                                   if self.owner.able.home else
                                   "nothing queued. pick something from search or your library"))
            return
        blocks: list = []
        for i, t in enumerate(self.tracks):
            flag = ("now" if i == self.here else "past" if i < self.here and not shuffled
                    else "next" if nxt is not None and t.id == nxt else "")
            row = Song(t, flag=flag, edit=self.editing)
            row.act = lambda key, i=i: self._row(i, key)
            blocks.append(row)
        if radio is not None and not self.editing:
            tail = Pills([("radio", "radio", self.say("radio is on: more songs like these follow")
                           if radio else self.say("radio is off: it ends here"), radio)])
            tail.act = lambda _k: q.set_radio(not q.radio())
            blocks.append(tail)
        self.feed.set_blocks(blocks, keep=True)

    def _peek(self) -> None:
        """tide 3 doesn't hand out its queue, only the song after this one"""
        pb, up = self.ctx.playback, self.ctx.queue.up_next()
        blocks: list = []
        want = (pb.current(), up, self.look.n)
        if want == self._built:
            return
        self._built = want
        if pb.current() is not None:
            row = Song(pb.current(), flag="now")
            row.act = lambda key: self.owner.open_song(pb.current()) if key == "more" else None
            blocks.append(row)
        if up is not None:
            row = Song(up, flag="next")
            row.act = lambda key: self.owner.open_song(up) if key == "more" else pb.next()
            blocks.append(row)
        if blocks:
            self.feed.set_blocks(blocks, keep=True)
        else:
            self.feed.say(self.say("nothing queued"))

    def find_current(self, glide: bool = False) -> None:
        """the song playing at the top, with a hint of what came before it"""
        if self.here >= 0 and self.tracks:
            self.feed.scroll_to(self.feed.block_top(self.here) - 30, glide)
        self._sync_tools()

    def _sync_tools(self) -> None:
        can = self.owner.able.edit and bool(self.tracks)
        self.show_tools(jump=self.here >= 0 and self.owner.able.queue and not self.editing
                        and self.here not in self.feed.visible(),
                        edit_btn=can, clear_btn=can and self.editing,
                        save_btn=can and self.editing and self.owner.able.new_playlist)

    # ---- pressing things ----

    def _row(self, i: int, key: str) -> None:
        q = self.ctx.queue
        if not 0 <= i < len(self.tracks):
            return
        if key == "more":
            self.owner.open_song(self.tracks[i], index=i)
        elif key == "drop":
            self.take_out(i)
        elif key == "row" and not self.editing:
            if i == self.here:
                self.ctx.playback.toggle()
            else:
                q.play_at(i)

    def where(self, track, index: int) -> int | None:
        """where a song is now. it was at ``index`` when its page opened, and
        the queue may have moved on since."""
        tracks = self.owner.able.tracks()
        if 0 <= index < len(tracks) and tracks[index].id == track.id:
            return index
        return next((i for i, t in enumerate(tracks) if t.id == track.id), None)

    def take_out(self, i: int) -> None:
        q, t = self.ctx.queue, self.owner.able.tracks()[i]
        q.remove(i)

        def undo() -> None:
            q.add(t)
            q.move(len(q.tracks()) - 1, i)
        self.owner.note(self.say("took out {}", self.look.name(t.title)),
                        ("undo", undo) if self.owner.able.add else None)

    def _toggle_edit(self) -> None:
        self.editing = not self.editing
        self._ask(False)
        self.edit_btn.set_face(label="done" if self.editing else "edit")
        self.edit_btn.set_on(self.editing)
        self._build()
        self._sync_tools()

    def _save(self) -> None:
        self.owner.name_playlist(list(self.tracks))

    def _ask(self, on: bool) -> None:
        self._asked = time.monotonic() if on else -1e9
        self.clear_btn.set_face(label="sure?" if on else "clear")
        self.clear_btn.set_on(on)

    def _clear(self) -> None:
        """the first press asks, the second does it"""
        if time.monotonic() - self._asked >= self.ASK_S:
            self._ask(True)
            return
        self.ctx.queue.clear()
        if self.editing:
            self._toggle_edit()
        self.owner.note(self.say("queue cleared"))

    def progress(self) -> None:
        if self._asked > 0 and time.monotonic() - self._asked >= self.ASK_S:
            self._ask(False)


# ---------------------------------------------------------------------------
# one song
# ---------------------------------------------------------------------------

class SongPage(Page):
    """everything you can do with a song, as big buttons"""

    name = "song"
    H = 78

    def __init__(self, owner, track, index: int | None = None) -> None:
        super().__init__(owner)
        self.track, self.index = track, index
        self.buttons: list[tuple[str, Button]] = []
        able, q, m = owner.able, self.ctx.queue, self.ctx.music
        cur = self.ctx.playback.current()
        playing = cur is not None and cur.id == track.id and index is None
        queued = index is not None
        add = self._add
        # (shuffle picks the next song itself: "play next" would be a lie)
        shuffled = q.shuffle()
        if queued:
            here = able.index()
            if index != here:
                add("play_now", "play", "play now", lambda: self._queued(q.play_at), leave=True)
                if able.edit and index != here + 1 and not shuffled:
                    add("next", "play_next", "play next", lambda: self._queued(self._up), leave=True,
                        told="plays next")
        elif not playing:
            add("play_now", "play", "play now", lambda: m.play_now(track), leave=True)
            if not (shuffled and able.add):
                add("next", "play_next", "play next", lambda: m.play_next(track), leave=True,
                    told="plays next")
            if able.add:
                add("last", "down_list", "add to queue", lambda: q.add(track), leave=True,
                    told="added to the queue")
        add("radio", "radio", "start radio", lambda: m.radio(track), leave=True, told="radio started")
        if able.playlists and m.can_add(track):
            add("playlist", "playlist_add", "add to playlist",
                lambda: owner.push(PlaylistsPage(owner, track)))
        if able.pages:
            add("artist", "account", "go to artist", lambda: self._go(m.artist_of, "artist"))
            if track.album:
                add("album", "disc", "go to album", lambda: self._go(m.album_of, "album"))
        if queued and able.edit:
            add("remove", "close", "take out of queue",
                lambda: self._queued(owner.queue_page.take_out), leave=True)
        if able.dislike and m.can_dislike(track):
            add("dislike", "nope", "dislike", lambda: m.dislike(track), leave=True, told="dislike sent")
        self.restyle(self.look)

    def head(self):
        return self.say("song"), ""

    def _add(self, key: str, icon: str, label: str, act, *, leave: bool = False,
             told: str = "") -> None:
        b = Button(self, icon=icon, label=label, px=25, icon_px=34, left=True, radius=22)

        def go() -> None:
            act()
            if leave:
                self.owner.back()
            if told:
                self.owner.note(self.say(told))
        b.clicked.connect(go)
        self.buttons.append((key, b))

    def _queued(self, act) -> None:
        """``act(i)`` with where the song is in the queue now"""
        i = self.owner.queue_page.where(self.track, self.index)
        if i is not None:
            act(i)

    def _up(self, i: int) -> None:
        here = self.owner.able.index()
        self.ctx.queue.move(i, here + (1 if i > here else 0))

    def button(self, key: str) -> Button | None:
        return next((b for k, b in self.buttons if k == key), None)

    def _go(self, find, what: str) -> None:
        def got(item) -> None:
            if self.owner.page() is not self:
                return                           # you went somewhere else meanwhile
            if item is None:
                self.owner.note(self.say(f"couldn't find the {what}"))
            else:
                self.owner.push(DetailPage(self.owner, item))
        self.owner.note(self.say("looking it up"))
        find(self.track, got, lambda exc: self.owner.note(self.say("couldn't load it: {}", str(exc)[:90])))

    def resizeEvent(self, _e) -> None:
        w = (self.width() - 14) // 2
        for i, (_k, b) in enumerate(self.buttons):
            b.setGeometry((i % 2) * (w + 14), 154 + (i // 2) * (self.H + 12), w, self.H)

    def paintEvent(self, _e) -> None:
        look, t = self.look, self.track
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        art = QRectF(0, 0, 132, 132)
        pix = self.owner.covers.get(t.art_url, 132, look.radius(16))
        if pix is not None:
            p.drawPixmap(0, 0, pix)
        else:
            blank_cover(p, look, art, 16)
        x, room = 154.0, self.width() - 154
        title = look.font(30, True, "title")
        lines = look.wrap(look.name(t.title), title, room, 2)
        y = 4.0 if len(lines) > 1 else 16.0
        for line in lines:
            text(p, QRectF(x, y, room, 42), title, look.fg, line)
            y += 41
        by = ", ".join(s for s in (t.artists, t.album) if s)
        if t.duration:
            by += f"  {clock(t.duration)}"
        text(p, QRectF(x, y + 4, room, 34), look.font(23), look.dim,
             look.elide(look.name(by), look.font(23), room))
        p.end()


class PlaylistsPage(FeedPage):
    """which playlist a song goes in"""

    name = "add to playlist"

    def __init__(self, owner, track) -> None:
        super().__init__(owner)
        self.track = track
        self.ask(self.ctx.music.playlists_for, track, done=self._show)

    def _show(self, lists: list) -> None:
        rows: list = []
        if self.owner.able.new_playlist:
            rows.append(Line(self.say("new playlist"), self._new, icon="plus"))
        for item in lists:
            rows.append(Line(self.look.name(item.title), lambda i=item: self._put(i), art=item.art_url,
                             sub=self.look.name(item.subtitle)[:24]))
        self.feed.set_blocks(rows)

    def _new(self) -> None:
        self.owner.name_playlist([self.track])

    def _put(self, item) -> None:
        owner = self.owner
        owner.note(self.say("adding to {}", item.title))
        self.ctx.music.add_to_playlist(
            self.track, item, lambda: owner.note(self.say("added to {}", item.title)),
            lambda exc: owner.note(self.say("couldn't add it: {}", str(exc)[:90])))
        owner.back()


# ---------------------------------------------------------------------------
# things you open
# ---------------------------------------------------------------------------

class DetailPage(FeedPage):
    """an album, a playlist or an artist"""

    def __init__(self, owner, item) -> None:
        super().__init__(owner)
        self.item = item
        m = self.ctx.music
        if owner.able.pages:
            self.ask(m.page, item, done=self._show)
        else:
            self.ask(m.open, item, done=lambda tracks: self._show([("songs", tracks)] if tracks else []))

    def head(self):
        return self.look.name(self.item.title), ""

    def _show(self, shelves: list) -> None:
        item, m = self.item, self.ctx.music
        songs = next((s for _t, s in shelves if s and not hasattr(s[0], "kind")), [])
        kind = self.say(item.kind)
        count = self.say("{} songs", len(songs)) if songs and item.kind != "artist" else ""
        sub = ", ".join(x for x in (self.look.name(item.subtitle), count) if x)
        hero = Hero(item, sub or kind, self.all_pills(songs))
        hero.act = lambda key: self.play_all(key, songs)
        blocks: list = [hero]
        for title, items in shelves:
            if len(shelves) > 1 or item.kind == "artist":
                blocks.append(Heading(self.say(title)))
            if hasattr(items[0], "kind"):
                blocks += self.tiles(items)
            else:
                blocks += self.song_rows(items, lambda i, s=items: m.play(s, start=i))
        if not shelves:
            blocks.append(Note(self.say("no songs here")))
        self.feed.set_blocks(blocks)


class ShelfPage(FeedPage):
    """the whole of one of home's shelves"""

    def __init__(self, owner, title: str, items: list) -> None:
        super().__init__(owner)
        self._title = title
        songs = [i for i in items if not hasattr(i, "kind")]
        if len(songs) * 2 >= len(items):
            pills = Pills(self.all_pills(songs))
            pills.act = lambda key: self.play_all(key, songs)
            self._blocks = [pills] + self.song_rows(songs, lambda i: self.ctx.music.play_now(songs[i]))
        else:
            self._blocks = self.tiles(items)

    def head(self):
        return self.look.name(self._title), ""

    def opened(self) -> None:
        if self.feed.blocks is not self._blocks:
            self.feed.set_blocks(self._blocks)


class HomePage(FeedPage):
    name = "home"
    PICKS = 6                    # songs a shelf shows before its "all"

    def __init__(self, owner) -> None:
        super().__init__(owner)
        self._at = -1e9
        self.shelves: list = []
        self.tool("refresh", self.load)

    def opened(self) -> None:
        if time.monotonic() - self._at > FRESH_S:
            self.load()

    def load(self) -> None:
        self.ask(self.ctx.music.home, done=self._show)

    def _show(self, shelves: list) -> None:
        self.shelves = shelves
        self._at = time.monotonic()
        if not shelves:
            self._at = -1e9
            self.feed.say(self.say("nothing on home right now"))
            return
        blocks: list = []
        for title, items in shelves:
            songs = [i for i in items if not hasattr(i, "kind")]
            mostly = len(songs) * 2 >= len(items)
            shown = songs if mostly else items
            fits = self.PICKS if mostly else 4
            head = Heading(self.look.name(title), self.say("see all") if len(shown) > fits else "")
            head.act = lambda _k, t=title, s=items: self.owner.push(ShelfPage(self.owner, t, s))
            blocks.append(head)
            if mostly:
                for i in range(0, min(fits, len(songs)), 2):
                    row = Pair(songs[i:min(i + 2, fits)], i)
                    row.act = lambda key, s=songs: self.ctx.music.play_now(s[int(key)])
                    blocks.append(row)
            else:
                blocks += self.tiles(items[:fits])
        self.feed.set_blocks(blocks)


class LibraryPage(FeedPage):
    name = "library"
    top = 84

    def __init__(self, owner) -> None:
        super().__init__(owner)
        self.section = "playlists"
        self._cache: dict[str, tuple[float, list]] = {}
        self.sections = Choices(self, SECTIONS, px=23)
        self.sections.picked.connect(self.show_section)
        self.tool("refresh", self._again)

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        self.sections.setGeometry(0, 0, self.width(), 68)

    def restyle(self, look: Look) -> None:
        super().restyle(look)
        self.sections.select(self.section)

    def opened(self) -> None:
        self.show_section(self.section)

    def show_section(self, section: str) -> None:
        same = section == self.section and bool(self.feed.blocks)
        self.section = section
        self.sections.select(section)
        at, items = self._cache.get(section, (-1e9, []))
        if time.monotonic() - at < FRESH_S:
            if not same:
                self._gen += 1
                self._show(items)
            return
        self.ask(self.ctx.music.library, section, done=lambda got, s=section: self._got(s, got))

    def _again(self) -> None:
        self._cache.clear()
        self.show_section(self.section)

    def _got(self, section: str, items: list) -> None:
        items = [i for i in items if i is not None]
        self._cache[section] = (time.monotonic(), items)
        self._show(items)

    def _show(self, items: list) -> None:
        if not items:
            self.feed.say(self.say(f"no {'liked songs' if self.section == 'liked' else self.section}"
                                   " in your library yet"))
        elif self.section == "liked":
            pills = Pills(self.all_pills(items))
            pills.act = lambda key: self.play_all(key, items)
            self.feed.set_blocks([pills] + self.song_rows(
                items, lambda i: self.ctx.music.play(items, start=i)))
        else:
            self.feed.set_blocks(self.tiles(items))


class SearchPage(FeedPage):
    """the header's title is a field here: press it for steamvr's keyboard,
    or hold the mic and talk"""

    name = "search"
    top = 84

    mic_down = Signal()
    mic_up = Signal()

    def __init__(self, owner) -> None:
        super().__init__(owner)
        self.query = ""
        self.kind = "songs"
        self.recent: list[str] = self._load_recent()
        self._note = ""
        self.field = Button(self, icon="search", label="", px=26, icon_px=30, left=True, radius=24)
        self.field.clicked.connect(lambda: owner.type_into(self.query, "search", self.typing,
                                                           self.submit))
        self.mic = Button(self, icon="mic", label="hold to talk", icon_px=32, radius=24, px=22)
        self.mic.pressed.connect(self.mic_down)
        self.mic.released.connect(self.mic_up)
        self.kinds = Choices(self, KINDS, px=23)
        self.kinds.select(self.kind)
        self.kinds.picked.connect(self._pick_kind)

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        self.kinds.setGeometry(0, 0, self.width(), 68)

    def restyle(self, look: Look) -> None:
        super().restyle(look)
        self.field.restyle(look)
        self.mic.restyle(look)
        self._show_field()
        if not self.query:
            self._show_recent()

    def _show_field(self) -> None:
        # (what you typed isn't a label of ours: it keeps its case)
        words = self._note or self.query
        self.field.label = ""
        self.field.words = words or self.say("songs, albums, artists")
        self.field.faint = not words
        self.field.touch()

    # ---- recent ----

    def _recent_path(self):
        return self.ctx.paths.data_dir / "recent-searches.json"

    def _load_recent(self) -> list[str]:
        try:
            data = json.loads(self._recent_path().read_text(encoding="utf-8"))
            # "[blank_audio]": silence once got searched for (2026-10-19)
            return [str(q) for q in data if not str(q).startswith("[")][:RECENT_MAX]
        except Exception:  # noqa: BLE001 - none yet
            return []

    def _remember(self, query: str) -> None:
        self.recent = ([query] + [q for q in self.recent if q != query])[:RECENT_MAX]
        try:
            self._recent_path().write_text(json.dumps(self.recent), encoding="utf-8")
        except OSError:
            pass

    def _show_recent(self) -> None:
        if not self.recent:
            self.feed.say(self.say("press the field to type, or hold the mic and say it"))
            return
        self.feed.set_blocks([Heading(self.say("recent"))] + [
            Line(q, lambda q=q: self.submit(q), icon="history") for q in self.recent])

    # ---- searching ----

    def typing(self, words: str) -> None:
        """live text from steamvr's keyboard, before enter."""
        self._note = ""
        self.query = words
        self._show_field()

    def tell(self, words: str, *args) -> None:
        """"listening", in the field, until the next thing"""
        self._note = self.say(words, *args) if words else ""
        self._show_field()

    def _pick_kind(self, kind: str) -> None:
        self.kind = kind
        self.kinds.select(kind)
        if self.query:
            self.submit(self.query)

    def submit(self, query: str) -> None:
        self.query = query = " ".join(query.split())
        self._note = ""
        self._show_field()
        if not query:
            self._gen += 1
            self._show_recent()
            return
        self._remember(query)
        self.ask(self.ctx.music.search, query, self.kind, done=self._got)

    def _got(self, results: list) -> None:
        results = [r for r in results if r is not None]
        if not results:
            self.feed.say(self.say("nothing found for {}", self.query))
        elif self.kind == "songs":
            self.feed.set_blocks(self.song_rows(
                results, lambda i: self.ctx.music.play_now(results[i])))
        else:
            self.feed.set_blocks(self.tiles(results))
