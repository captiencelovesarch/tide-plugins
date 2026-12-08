"""The vr menu (steamvr/panel.py and what it's made of), used the way a
hand does: pointer events in, what tide got out. The real plugin host and
tide's own Queue and sound page, a window that writes down what it was
told, and a source that answers from memory.

Run offscreen:  QT_QPA_PLATFORM=offscreen PYTHONPATH=<tide>/src python -m pytest tests/
"""
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from PySide6.QtCore import QObject, QPoint
from PySide6.QtWidgets import QApplication, QWidget

from tests._support import PLUGINS_DIR, FakePlayer

_app = QApplication.instance() or QApplication([])


def song(i, album="an album"):
    from tide.sources.base import Track
    return Track(f"v{i}", f"song {i}", f"artist {i % 7}", album=album, duration_seconds=200,
                 source="menusrc", extras={"artists": [{"id": f"UC{i}", "name": f"artist {i % 7}"}]})


class Window(QObject):
    """what ctx calls on tide's window, over the real queue"""

    def __init__(self, player, queue):
        super().__init__()
        from tide.ui.audio_fx_view import AudioFxView
        self.player, self.queue, self.told = player, queue, []
        self._current = queue.current
        self._liked_current = False
        self.level = 60
        self.rate = 1.0
        self.volume = SimpleNamespace(volume=lambda: self.level,
                                      setVolume=lambda v: setattr(self, "level", v))
        self.speed_btn = SimpleNamespace(speed=lambda: self.rate, backend_supported=lambda: True,
                                         set_speed=lambda v: setattr(self, "rate", v))
        self.audio_fx_view = AudioFxView()
        self._sleep_mode = self._sleep_deadline = None

    def _play_track(self, t):
        self._current = t
        self.told.append(("play", t.video_id))

    def _play_now(self, t, seed=False):
        self.told.append(("now", t.video_id, seed))

    def _start_radio(self, t):
        self.told.append(("radio", t.video_id))

    def _play_all(self, ts):
        self.told.append(("all", [t.video_id for t in ts]))

    def _queue_next(self, t):
        self.queue.add_next(t)

    def _queue_add(self, t):
        self.queue.add(t)

    def _on_radio_toggle(self):
        (self.queue.disable_radio if self.queue.radio_enabled
         else lambda: self.queue.enable_radio(None))()

    def _on_shuffle_clicked(self):
        self.queue.toggle_shuffle()

    def _on_next_clicked(self):
        self.told.append(("next",))

    def _sleep_start(self, mode, minutes):
        self._sleep_mode = mode
        self._sleep_deadline = time.time() + minutes * 60 if minutes else None

    def _sleep_cancel(self, silent=False):
        self._sleep_mode = self._sleep_deadline = None

    def _playlist_edit_source(self, _t):
        from tide.sources import registry
        return registry().get("menusrc")

    def _track_can_dislike(self, _t):
        return True

    def _dislike_track(self, t):
        self.told.append(("dislike", t.video_id))

    def _set_status(self, text):
        self.told.append(("status", text))

    _on_playlist_created = _set_status


def _source(made):
    from tide.sources.base import (AlbumDetail, AlbumEntry, ArtistDetail, ArtistEntry, MusicSource,
                                   PlaylistDetail, PlaylistEntry, Shelf, ShelfItem)

    class Memory(MusicSource):
        slug = "menusrc"

        def search_songs(self, q, limit=20):
            return [song(100 + i) for i in range(12)]

        def resolve_stream(self, t):
            return None

        def search_albums(self, q, limit=20):
            return [AlbumEntry(f"al{i}", f"album {i}", "someone", "2001") for i in range(9)] + [
                AlbumEntry("right", "an album", "artist")]

        def get_library_playlists(self, limit=100):
            return [PlaylistEntry("LM", "liked"), PlaylistEntry("p1", "late drives")]

        def get_playlist(self, pid, limit=500):
            return PlaylistDetail(pid, "liked", tracks=[song(200 + i) for i in range(30)])

        def get_album(self, bid):
            return AlbumDetail(bid, "an album", tracks=[song(300 + i) for i in range(8)])

        def get_artist(self, cid):
            return ArtistDetail(cid, "artist", top_songs=[song(400 + i) for i in range(5)],
                                albums=[AlbumEntry("al1", "album 1")],
                                related=[ArtistEntry("ar2", "someone else")])

        def get_home(self, limit=5):
            return [Shelf("quick picks", [ShelfItem("song", "x", track=song(500 + i))
                                          for i in range(20)]),
                    Shelf("albums", [ShelfItem("album", "x", album=AlbumEntry(f"h{i}", f"home {i}"))
                                     for i in range(8)])]

        def add_to_playlist(self, pid, ids):
            made.append((pid, ids))
            return True

        def create_playlist_remote(self, name, description="", video_ids=None):
            made.append((name, video_ids))
            return "new"
    return Memory()


class Menu(unittest.TestCase):
    """the plugin running, its menu open"""

    SONGS = 60
    HERE = 7

    @classmethod
    def setUpClass(cls):
        try:
            import openvr  # noqa: F401
        except ImportError:
            raise unittest.SkipTest("pyopenvr isn't installed")
        os.environ["TIDE_VR_OFFLINE"] = "1"

    @classmethod
    def tearDownClass(cls):
        os.environ.pop("TIDE_VR_OFFLINE", None)

    def setUp(self):
        from tide import plugin_host
        from tide.queue import Queue
        from tide.sources import registry
        # no test here may open the mic, fetch a model or ask for lyrics
        from tide.lyric_tracker import LyricTracker
        for cls, name in ((plugin_host._Speech, "listen"), (plugin_host._Speech, "download"),
                          (LyricTracker, "_fetch")):
            self.addCleanup(setattr, cls, name, getattr(cls, name))
            setattr(cls, name, lambda *_a, **_k: None)
        self.made = []
        reg = registry()
        before = reg.active_slug
        reg.register(_source(self.made))
        reg.set_active("menusrc")
        self.addCleanup(reg.unregister, "menusrc")
        self.addCleanup(reg.set_active, before)
        self.queue = Queue()
        if self.SONGS:
            self.queue.add_many([song(i) for i in range(self.SONGS)])
            self.queue.set_current(self.HERE)
        self.player = FakePlayer()
        self.player.duration = 200.0
        self.win = Window(self.player, self.queue)
        tmp = Path(tempfile.mkdtemp(prefix="tide-vr-"))
        self.host = plugin_host.PluginHost(
            self.win, self.player, self.queue, roots=[(PLUGINS_DIR, "store")],
            state_file=tmp / "p.toml", settings_dir=tmp / "s", stamp=tmp / "stamp",
            data_dir=tmp / "d")
        self.assertTrue(self.host.set_enabled("steamvr", True), self.host.record("steamvr").status)
        self.addCleanup(self.host.set_enabled, "steamvr", False)
        self.plugin = self.host.record("steamvr").instance
        self.panel, self.fwd = self.plugin.panel, self.plugin.fwd
        self.plugin.panel_open = True
        self.panel.came_up()
        self.pump()

    # ---- a hand ----

    def pump(self, seconds=0.0):
        end = time.monotonic() + seconds
        for _ in range(4):
            _app.processEvents()
        while time.monotonic() < end:
            _app.processEvents()
            time.sleep(0.002)

    def until(self, cond):
        end = time.monotonic() + 5.0
        while time.monotonic() < end:
            _app.processEvents()
            if cond():
                return
            time.sleep(0.002)
        self.fail("timed out")

    def spot(self, w, dx=0.5, dy=0.5):
        p = w.mapTo(self.panel, QPoint(int(w.width() * dx), int(w.height() * dy)))
        return p.x(), p.y()

    def tap(self, x, y, jog=0):
        self.fwd.handle("move", x, y)
        self.fwd.handle("down", x, y)
        self.fwd.handle("move", x, y + jog)
        self.fwd.handle("up", x, y + jog)
        self.pump()

    def press(self, w, dx=0.5, dy=0.5):
        self.assertTrue(w.isVisible())
        self.tap(*self.spot(w, dx, dy))

    def zone(self, i, key):
        feed = self.panel.page().feed
        self.assertTrue(feed.in_view(i), f"row {i} isn't in view")
        p = feed.mapTo(self.panel, feed.zone_rect(i, key).center().toPoint())
        return p.x(), p.y()

    def ids(self):
        return [t.video_id for t in self.queue.tracks]


class QueueTests(Menu):
    def test_opens_on_the_queue_where_the_song_is(self):
        self.assertEqual(self.panel.current_tab(), "queue")
        page = self.panel.queue_page
        self.assertEqual(page.head()[1], "8 of 60")
        self.assertEqual(page.feed.blocks[7].flag, "now")
        self.assertEqual(page.feed.blocks[2].flag, "past")
        for i in range(7, 12):                      # it and what's next, without a press
            self.assertTrue(page.feed.in_view(i), i)

    def test_press_a_row_to_jump(self):
        self.tap(*self.zone(9, "row"))
        self.assertEqual(self.queue.current_index, 9)
        self.assertEqual(self.win.told[-1], ("play", "v9"))

    def test_the_trigger_jogging_the_laser_is_still_a_press(self):
        self.tap(*self.zone(10, "row"), jog=self.fwd.DRAG_PX + 6)
        self.assertEqual(self.queue.current_index, 10)

    def test_dragging_scrolls_and_doesnt_press(self):
        feed = self.panel.queue_page.feed
        x, y = self.zone(10, "row")
        before = feed.offset
        self.fwd.handle("move", x, y)
        self.fwd.handle("down", x, y)
        for k in range(1, 21):
            self.fwd.handle("move", x, y - 10 * k)
        self.fwd.handle("up", x, y - 200)
        self.assertAlmostEqual(feed.offset - before, 200 - self.fwd.DRAG_PX, delta=2)
        self.assertEqual(self.queue.current_index, 7)

    def test_take_out_and_undo(self):
        before = self.ids()
        self.press(self.panel.queue_page.edit_btn)
        self.tap(*self.zone(9, "drop"))
        self.assertNotIn("v9", self.ids())
        self.assertEqual(self.queue.current_index, 7)
        self.press(self.panel.notebar.button)
        self.assertEqual(self.ids(), before)

    def test_editing_a_row_press_does_nothing(self):
        self.press(self.panel.queue_page.edit_btn)
        self.tap(*self.zone(9, "row"))
        self.assertEqual(self.queue.current_index, 7)

    def test_drag_a_row_by_its_grip(self):
        page = self.panel.queue_page
        self.press(page.edit_btn)
        before, offset = self.ids(), page.feed.offset
        x, y = self.zone(8, "grip")
        self.fwd.handle("move", x, y)
        self.fwd.handle("down", x, y)
        for k in range(1, 19):
            self.fwd.handle("move", x, y + k * 10)
        self.panel.frame()
        self.assertTrue(page.feed.carrying())
        self.fwd.handle("up", x, y + 180)
        self.pump()
        after = self.ids()
        self.assertEqual(after[10], "v8")
        self.assertEqual(sorted(after), sorted(before))
        self.assertEqual(page.feed.offset, offset)            # the list stayed put
        self.assertEqual(self.queue.current.video_id, "v7")

    def test_clear_asks_first(self):
        page = self.panel.queue_page
        self.press(page.edit_btn)
        self.press(page.clear_btn)
        self.assertEqual(len(self.ids()), 60)
        self.press(page.clear_btn)
        self.assertEqual(self.ids(), [])
        self.assertFalse(page.editing)
        self.panel.frame()

    def test_a_new_song_is_followed_unless_you_scrolled_off(self):
        page = self.panel.queue_page
        self.queue.set_current(12)
        self.pump()
        self.assertTrue(page.feed.in_view(12))
        page.feed.by_hand(3000)
        self.assertFalse(page.jump.away)                      # and a way back
        self.queue.set_current(13)
        self.pump()
        self.assertEqual(page.feed.offset, 3000)
        self.press(page.jump)
        self.assertTrue(page.feed.in_view(13))
        self.assertTrue(page.jump.away)

    def test_a_change_elsewhere_doesnt_drop_your_press(self):
        x, y = self.zone(9, "row")
        self.fwd.handle("move", x, y)
        self.fwd.handle("down", x, y)
        self.panel.refresh()                                  # playing, liked, speed...
        self.fwd.handle("up", x, y)
        self.assertEqual(self.queue.current_index, 9)

    def test_shuffle_shows_its_pick(self):
        self.press(self.panel.deck.shuffle)
        up = self.queue.peek_next().video_id
        flags = {b.track.id: b.flag for b in self.panel.queue_page.feed.blocks if hasattr(b, "flag")}
        self.assertEqual(flags[up], "next")

    def test_save_as_a_playlist(self):
        asked = []
        self.panel.wants_keyboard.connect(lambda text, label: asked.append(label))
        self.press(self.panel.queue_page.edit_btn)
        self.press(self.panel.queue_page.save_btn)
        self.assertEqual(asked, ["playlist name"])
        self.panel.keyboard_done("  from  vr ")
        self.until(lambda: self.made)
        self.assertEqual(self.made[0][0], "from vr")
        self.assertEqual(len(self.made[0][1]), 60)


class LongQueueTests(Menu):
    SONGS, HERE = 500, 240

    def test_500_songs_are_a_handful_of_rows(self):
        page = self.panel.queue_page
        widgets = len(self.panel.findChildren(QWidget))
        self.panel.show_tab("lyrics")
        self.queue.move(3, 4)                                 # so it has to read it again
        t = time.perf_counter()
        self.panel.show_tab("queue")
        self.panel.frame()
        took = time.perf_counter() - t
        self.assertEqual(len(page.feed.blocks), 501)          # and the radio switch
        self.assertEqual(len(self.panel.findChildren(QWidget)), widgets)
        self.assertLess(len(page.feed.visible()), 9)
        # 8 ms here. it was a second with a widget per song
        self.assertLess(took, 0.2)

    def test_the_bar_is_a_fast_way_through(self):
        feed = self.panel.queue_page.feed
        x = feed.mapTo(self.panel, QPoint(feed.width() - 12, 0)).x()
        top = feed.mapTo(self.panel, QPoint(0, 0)).y()
        self.fwd.handle("move", x, top + 280)
        self.fwd.handle("down", x, top + 280)
        self.fwd.handle("move", x, top + feed.height())
        self.fwd.handle("up", x, top + feed.height())
        self.assertEqual(feed.offset, feed.limit())
        self.assertEqual(self.queue.current_index, 240)


class PlayerTests(Menu):
    def test_its_the_same_on_every_page(self):
        deck = self.panel.deck
        parts = (deck.prev, deck.play, deck.next, deck.seek, deck.volume, deck.like, deck.dots)
        where = [(w.mapTo(self.panel, QPoint(0, 0)), w.size()) for w in parts]
        for tab in self.panel.tabs:
            self.panel.show_tab(tab)
            self.assertEqual([(w.mapTo(self.panel, QPoint(0, 0)), w.size()) for w in parts], where)
            self.assertTrue(all(w.isVisible() for w in parts))
            x, y = self.spot(deck.next)
            self.win.told.clear()
            self.tap(x, y)
            self.assertIn(("next",), self.win.told)

    def test_press_anywhere_on_the_bar_to_go_there(self):
        self.press(self.panel.deck.seek, 0.5)
        self.assertAlmostEqual(self.player.seeks[-1], 100.0, delta=1.0)

    def test_volume_and_mute(self):
        deck = self.panel.deck
        self.press(deck.volume, 0.5)
        self.assertAlmostEqual(self.win.level, 50, delta=1)
        self.press(deck.mute)
        self.assertEqual(self.win.level, 0)
        self.press(deck.mute)
        self.assertAlmostEqual(self.win.level, 50, delta=1)

    def test_letting_go_of_the_panel_mid_drag_changes_nothing(self):
        x, y = self.spot(self.panel.deck.seek, 0.8)
        self.fwd.handle("move", x, y)
        self.fwd.handle("down", x, y)
        self.fwd.handle("leave", 0, 0)
        self.assertEqual(self.player.seeks, [])

    def test_its_by_the_hand_without_the_watch(self):
        middle = self.panel.width() / 2
        self.assertGreater(self.panel.deck.x(), middle)       # watch on the left wrist
        self.plugin._set("watch_hand", "right")
        self.assertLess(self.panel.deck.x(), middle)
        self.assertGreater(self.panel.header.x(), self.panel.deck.geometry().right())
        self.plugin._set("player_side", "right")
        self.assertGreater(self.panel.deck.x(), middle)
        self.panel.frame()

    def test_go_under_only_while_its_on(self):
        self.plugin._set("under", False)
        self.assertFalse(self.panel.deck.under.isVisible())

    def test_the_page_of_worlds(self):
        posted = []
        self.plugin.thread.post = lambda *cmd: posted.append(cmd)
        if self.plugin.ctx.motion.off():
            self.skipTest("no motion, no worlds")
        self.press(self.panel.deck.under)
        page = self.panel.page()
        self.assertEqual(type(page).__name__, "AtlasPage")
        self.assertEqual([t.key for t in page.tiles if t.on], ["north"])
        self.assertTrue(page.up.away)                       # nowhere to come back from
        self.assertGreaterEqual(min(t.height() for t in page.tiles), 160)
        self.press(page.tiles[1])
        # the world first, and then in: the other way round you'd go to the old one
        kinds = [c[0] for c in posted]
        self.assertLess(kinds.index("settings"), kinds.index("under"))
        self.assertEqual(next(c[1]["under_world"] for c in posted if c[0] == "settings"), page.tiles[1].key)
        self.assertEqual([t.on for t in page.tiles], [i == 1 for i in range(len(page.tiles))])
        # under, another one only changes the world
        self.plugin.bridge.under.emit(True)
        posted.clear()
        self.assertFalse(page.up.away)
        self.press(page.tiles[2])
        self.assertNotIn(("under",), posted)
        self.press(page.up)
        self.assertIn(("under",), posted)
        self.plugin.bridge.under.emit(False)
        self.assertTrue(page.up.away)
        self.panel.frame()


class SongTests(Menu):
    """everything else you can do with a song"""

    def open(self, i):
        self.tap(*self.zone(i, "more"))
        page = self.panel.page()
        self.assertEqual(page.track.id, f"v{i}")
        return page

    def test_play_next_from_the_queue(self):
        self.press(self.open(11).button("next"))
        self.assertEqual(self.ids()[8], "v11")
        self.assertIs(self.panel.page(), self.panel.queue_page)

    def test_the_queue_moved_on_while_it_was_open(self):
        page = self.open(11)
        self.queue.remove(0)
        self.press(page.button("remove"))
        self.assertNotIn("v11", self.ids())
        self.assertIn("v12", self.ids())

    def test_no_play_next_under_shuffle(self):
        self.queue.toggle_shuffle()
        self.pump()
        self.panel.open_song(self.panel.queue_page.tracks[20], 20)
        self.assertIsNone(self.panel.page().button("next"))

    def test_radio_and_dislike(self):
        self.press(self.open(9).button("radio"))
        self.assertIn(("radio", "v9"), self.win.told)
        self.press(self.open(9).button("dislike"))
        self.assertIn(("dislike", "v9"), self.win.told)

    def test_add_to_a_playlist(self):
        self.press(self.open(9).button("playlist"))
        page = self.panel.page()
        self.until(lambda: len(page.feed.blocks) == 2)        # new playlist, late drives
        self.tap(*self.zone(1, "row"))
        self.until(lambda: self.made)
        self.assertEqual(self.made, [("p1", ["v9"])])
        self.until(lambda: "added" in self.panel.notebar.words.lower())

    def test_to_the_artist_then_an_album_and_all_the_way_back(self):
        self.press(self.open(9).button("artist"))
        self.until(lambda: hasattr(self.panel.page(), "item"))
        artist = self.panel.page()
        self.assertEqual(artist.item.id, "UC9")
        self.until(lambda: len(artist.feed.blocks) > 3)
        tiles = next(i for i, b in enumerate(artist.feed.blocks) if hasattr(b, "items"))
        artist.feed.by_hand(artist.feed.block_top(tiles) - 40)
        self.pump()
        self.tap(*self.zone(tiles, "0"))
        album = self.panel.page()
        self.assertEqual(album.item.kind, "album")
        self.until(lambda: len(album.feed.blocks) == 9)
        self.tap(*self.zone(2, "row"))
        self.assertEqual(self.win.told[-1][1][0], "v301")
        for want in (artist, None, self.panel.queue_page):
            self.press(self.panel.header.back)
            if want is not None:
                self.assertIs(self.panel.page(), want)
        self.assertFalse(self.panel.header.back.isVisible())

    def test_the_song_playing_from_the_player(self):
        self.panel.show_tab("search")
        self.press(self.panel.deck.dots)
        page = self.panel.page()
        self.assertEqual(page.track.id, "v7")
        self.assertIsNone(page.button("play_now"))
        self.assertIsNotNone(page.button("album"))
        self.press(self.panel.deck.dots)                      # and away again
        self.assertIs(self.panel.page(), self.panel.search)


class PageTests(Menu):
    def test_home(self):
        self.press(self.panel.tabs["home"])
        home = self.panel.page()
        self.until(lambda: home.shelves)
        self.tap(*self.zone(1, "1"))
        self.assertEqual(self.win.told[-1], ("now", "v501", True))
        self.tap(*self.zone(0, "more"))
        self.assertEqual(len(self.panel.page().feed.blocks), 21)

    def test_search_types_and_lists(self):
        asked = []
        self.panel.wants_keyboard.connect(lambda text, label: asked.append((text, label)))
        self.press(self.panel.tabs["search"])
        self.press(self.panel.search.field)
        self.assertEqual(asked, [("", "search")])
        self.panel.keyboard_text("daf")
        self.assertEqual(self.panel.search.field.words, "daf")
        self.panel.keyboard_done("daft punk")
        feed = self.panel.search.feed
        self.until(lambda: len(feed.blocks) == 12)
        self.tap(*self.zone(1, "row"))
        self.assertEqual(self.win.told[-1], ("now", "v101", True))
        self.assertEqual(self.panel.search.recent[0], "daft punk")

    def test_library_liked_songs(self):
        self.press(self.panel.tabs["library"])
        self.panel.library.show_section("liked")
        self.until(lambda: len(self.panel.library.feed.blocks) == 31)
        self.tap(*self.zone(0, "shuffle"))
        self.assertEqual(len(self.win.told[-1][1]), 30)

    def test_sound(self):
        self.press(self.panel.tabs["sound"])
        page, fx = self.panel.sound, self.plugin.ctx.fx
        self.press(page.sounds["bass"])
        self.assertEqual((fx.on(), fx.sound()[0]), (True, "bass"))
        self.assertTrue(page.sounds["bass"].on)
        self.press(page.fx_on)
        self.assertFalse(fx.on())
        self.press(page.faster)
        self.assertAlmostEqual(self.win.rate, 1.05)
        self.press(page.sleep.buttons[2][1])
        self.assertEqual(self.plugin.ctx.sleep.state()[0], "minutes")
        self.press(page.fx_more)
        row = self.panel.page().rows["reverb"]
        self.press(row[0])
        self.press(row[1], 0.9)
        effect = fx.effects()[0]
        self.assertTrue(effect.on)
        self.assertGreater(effect.amount, 0.85)
        self.assertEqual(self.panel.page().pane.offset, 0.0)

    def test_lyrics_follow_and_seek(self):
        self.host._on_lyric_sheet(([10.0, 20.0, 30.0, 40.0], ["one", "two", "", "four"]))
        self.press(self.panel.tabs["lyrics"])
        sheet = self.panel.lyrics_page.sheet
        self.assertEqual(sheet.lines[0], "")                  # dots for the long intro
        self.host.position = 21.0
        self.panel.progress()
        self.assertEqual(sheet.lines[sheet.at], "two")
        y = sheet.mapTo(self.panel, QPoint(0, int(sheet._tops[4] - sheet.offset) + 10)).y()
        self.tap(self.spot(sheet)[0], y)
        self.assertAlmostEqual(self.player.seeks[-1], 40.0, delta=0.1)
        sheet.by_hand(0)
        self.assertFalse(self.panel.lyrics_page.jump.away)

    def live(self):
        """the menu on modern, with a song whose words are timed"""
        from unittest import mock
        from tide.lyric_words import Word, WordLine
        theme = type(self.panel.ctx.theme)
        for m in (mock.patch.object(theme, "aesthetic", lambda _s: "modern"),
                  mock.patch.object(self.host, "play_state", lambda *_a: "playing")):
            m.start()
            self.addCleanup(m.stop)
        lines = [(10.0, 13.0, "one two"), (14.0, 18.0, "three four"), (30.0, 34.0, "five"),
                 (35.0, 39.0, "six")]
        sheet = []
        for a, b, words in lines:
            each = words.split()
            step = (b - a) / len(each)
            sheet.append(WordLine(a, b, words, tuple(
                Word(a + k * step, a + (k + 1) * step, w) for k, w in enumerate(each)), "source"))
        self.host._word_sheet = lambda: (sheet, [b for _a, b, _w in lines])
        self.panel.restyle()
        self.host._on_lyric_sheet(([a for a, _b, _w in lines], [w for _a, _b, w in lines]))
        self.press(self.panel.tabs["lyrics"])
        return self.panel.lyrics_page

    def at(self, seconds):
        self.host.position = seconds
        self.host._emit("position_changed", seconds)

    def test_modern_has_tides_own_live_lyrics(self):
        page = self.live()
        self.assertIs(page.sheet, page.live)
        self.assertTrue(page.live.isVisible())
        self.assertFalse(page.plain.isVisible())
        self.at(15.0)
        self.assertEqual(page.live.view.lit_index(), 1)
        self.panel.frame()
        self.assertTrue(self.panel.animating())                # words are filling
        first = self.panel.frame().copy()
        self.pump(0.12)
        self.assertNotEqual(self.panel.frame(), first)
        self.at(22.0)                                          # a break: nobody's singing
        self.assertEqual(page.live.view.lit_index(), -1)

    def test_live_lyrics_stop_when_nobody_sees_them(self):
        page = self.live()
        view = page.live.view
        self.assertTrue(self.host._word_wants)                 # it looks words up
        self.press(self.panel.tabs["queue"])
        self.assertFalse(self.host._word_wants)
        self.assertFalse(view.advance())
        self.press(self.panel.tabs["lyrics"])
        self.assertTrue(self.host._word_wants)
        self.panel.went_away()
        self.assertFalse(self.host._word_wants)
        self.panel.came_up()
        self.assertTrue(self.host._word_wants)
        self.at(36.0)
        self.assertEqual(view.lit_index(), 3)

    def test_live_lyrics_press_and_scroll(self):
        page = self.live()
        live, view = page.live, page.live.view
        self.at(10.5)
        self.pump(1.0)                                         # (the glide)
        spot = live.mapTo(self.panel, view.line_rect(2).center().toPoint())
        self.tap(spot.x(), spot.y())
        self.assertAlmostEqual(self.player.seeks[-1], 30.0, delta=0.1)
        self.assertTrue(live.following())
        before = live.offset
        self.fwd.handle("move", *self.spot(live))
        self.fwd.scroll(-2)
        self.assertFalse(live.following())
        self.assertNotAlmostEqual(live.offset, before, delta=5)
        self.assertFalse(page.jump.away)                       # [back to the song]
        live._left_at -= 60                                    # left alone, it goes back
        live.tick(time.monotonic())
        self.assertTrue(live.following())

    def test_no_live_lyrics_on_brutalist(self):
        self.host._on_lyric_sheet(([1.0, 2.0], ["a", "b"]))
        self.press(self.panel.tabs["lyrics"])
        page = self.panel.lyrics_page
        self.assertIs(page.sheet, page.plain)
        self.assertFalse(self.host._word_wants)

    def test_settings_are_the_plugins_own(self):
        self.press(self.panel.header.gear)
        page = self.panel.settings_page
        declared = {d.key for d in self.plugin.ctx.manifest.settings}
        self.assertEqual(set(page.rows) | set(page.ELSEWHERE), declared)
        for key, (_label, seg) in page.rows.items():          # every label whole
            self.assertGreaterEqual(seg.width() + 1, seg.natural(), key)
        self.press(page.rows["touch"][1].buttons[1][1])
        self.assertFalse(self.plugin.ctx.settings["touch"])
        self.press(self.panel.header.gear)
        self.assertIs(self.panel.page(), self.panel.queue_page)

    def test_it_comes_back_where_you_were_for_a_minute(self):
        self.panel.show_tab("lyrics")
        self.panel.went_away()
        self.panel.came_up("queue")
        self.assertEqual(self.panel.current_tab(), "lyrics")
        self.panel.went_away()
        self.panel._closed_at -= 120
        self.panel.came_up("queue")
        self.assertEqual(self.panel.current_tab(), "queue")

    def test_only_what_changed_is_painted(self):
        self.panel.frame()
        self.assertFalse(self.panel.dirty())
        self.host.position = 30.0
        self.panel.progress()
        self.assertEqual(self.panel._dirty, {"deck"})
        x, y = self.zone(9, "row")
        self.panel.frame()
        self.fwd.handle("move", x, y)
        self.assertEqual(self.panel._dirty, {"page"})
        self.panel.frame()
        self.fwd.handle("move", x + 3, y + 1)                 # the laser trembling on one row
        self.assertFalse(self.panel.dirty())


class SizeTests(Menu):
    """big enough to hit: 20 mm at the medium size, at least 16 on small"""

    def test_everything_you_can_press(self):
        from tide_plugins.steamvr import feed, look, vr
        mm = look.MM_PER_PX
        small = 1000 * vr.PANEL_WIDTH_M["small"] / vr.PANEL_PX[0]
        self.panel.open_song(self.panel.queue_page.tracks[20], 20)
        pages = [self.panel.page()]
        for tab in self.panel.tabs:
            self.panel.show_tab(tab)
            pages.append(self.panel.page())
        self.panel.open_settings()
        self.panel.settings_page.setGeometry(self.panel.body)
        seen = 0
        for part in self.panel.findChildren(QWidget):
            if not getattr(part, "hot", False) or part.parent() is None or part.width() < 5:
                continue
            if part is self.panel.notebar.button or part.isHidden():
                continue
            seen += 1
            side = min(part.width(), part.height())
            self.assertGreaterEqual(side * mm, 20.0, (part, getattr(part, "label", "")))
            self.assertGreaterEqual(side * small, 16.0, getattr(part, "label", ""))
        self.assertGreater(seen, 60)
        self.assertGreaterEqual(feed.ROW_H * mm, 30.0)
        self.assertGreaterEqual(feed.END_W * mm, 30.0)

    def test_nothing_crammed_at_the_edge(self):
        for tab in self.panel.tabs:
            self.panel.show_tab(tab)
            for part in self.panel.findChildren(QWidget):
                if getattr(part, "hot", False) and part.isVisible():
                    a = part.mapTo(self.panel, QPoint(0, 0))
                    self.assertGreaterEqual(min(a.x(), a.y()), 20)
                    self.assertLessEqual(a.x() + part.width(), self.panel.width() - 20)


class PointerTests(Menu):
    def test_a_press_in_the_gap_counts_for_the_button_beside_it(self):
        tabs = list(self.panel.tabs.values())
        a = tabs[1].geometry()
        self.tap(a.right() + 4, a.center().y())
        self.assertIn(self.panel.current_tab(), ("lyrics", "home"))

    def test_letting_go_just_outside_still_clicks(self):
        b = self.panel.tabs["search"].geometry()
        x, y = b.center().x(), b.top() + 6
        self.fwd.handle("move", x, y)
        self.fwd.handle("down", x, y)
        self.fwd.handle("move", x, y - 18)
        self.fwd.handle("up", x, y - 18)
        self.assertEqual(self.panel.current_tab(), "search")

    def test_far_outside_doesnt(self):
        x, y = self.spot(self.panel.tabs["search"])
        self.fwd.handle("move", x, y)
        self.fwd.handle("down", x, y)
        self.fwd.handle("up", x, y - 200)
        self.assertEqual(self.panel.current_tab(), "queue")

    def test_a_page_deleted_under_the_laser(self):
        self.tap(*self.zone(9, "more"))
        page = self.panel.page()
        self.fwd.handle("move", *self.spot(page.button("radio")))
        self.panel.back()
        self.pump(0.02)
        from PySide6.QtCore import QCoreApplication, QEvent
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        self.fwd.handle("move", 300, 300)
        self.fwd.handle("down", 300, 300)
        self.fwd.handle("up", 300, 300)


class Hiding:
    """an object with some of its attributes gone, like an older tide's"""

    def __init__(self, real, *gone, **instead):
        self.__dict__.update(_real=real, _gone=gone, **instead)

    def __getattr__(self, name):
        if name in self._gone:
            raise AttributeError(name)
        return getattr(self._real, name)


class OldTideTests(Menu):
    """tide 3: no queue to read, no effects, no sleep timer, no home, no
    playlists. what's missing has no button, and nothing raises."""

    def setUp(self):
        super().setUp()

        def broken(*_a):
            raise TypeError("'list' object is not callable")
        ctx = self.plugin.ctx
        old = Hiding(
            ctx, "fx", "sleep",
            queue=Hiding(ctx.queue, "add", "remove", "move", "clear", "radio", "set_radio",
                         tracks=broken, current_index=broken),
            music=Hiding(ctx.music, "home", "page", "artist_of", "album_of", "can_add",
                         "playlists_for", "add_to_playlist", "create_playlist", "can_dislike",
                         "dislike"),
            lyrics=Hiding(ctx.lyrics, "offset", "view"), theme=Hiding(ctx.theme, "phrase"))
        self.new = self.panel
        mod = sys.modules[type(self.panel).__module__]
        self.panel = ctx.adopt(mod.VrPanel(old))
        self.panel.show()
        self.fwd = type(self.fwd)(self.panel)
        self.panel.came_up("home")
        self.pump()

    def test_the_tabs_it_has(self):
        self.assertEqual(list(self.panel.tabs), ["queue", "lyrics", "search", "library", "sound"])
        self.assertEqual(self.panel.current_tab(), "queue")       # no home to open on

    def test_the_queue_is_this_song_and_the_next(self):
        page = self.panel.queue_page
        self.assertEqual([b.track.id for b in page.feed.blocks], ["v7", "v8"])
        self.assertTrue(page.edit_btn.away and page.jump.away)
        self.tap(*self.zone(1, "row"))
        self.assertEqual(self.win.told[-1], ("next",))

    def test_a_songs_page(self):
        self.tap(*self.zone(1, "more"))
        self.assertEqual([k for k, _b in self.panel.page().buttons], ["play_now", "next", "radio"])
        self.press(self.panel.page().button("next"))
        self.assertEqual(self.ids()[8], "v8")

    def test_sound_is_the_speed(self):
        self.press(self.panel.tabs["sound"])
        page = self.panel.sound
        self.assertFalse(page.fx_on.isVisible() or page.sleep.isVisible() or page.sounds)
        self.press(page.slower)
        self.assertAlmostEqual(self.win.rate, 0.95)

    def test_every_page_draws_and_an_album_opens(self):
        for tab in self.panel.tabs:
            self.panel.show_tab(tab)
            self.panel.refresh()
            self.panel.progress()
            self.panel.queue_changed()
            self.panel.lyrics_changed()
            self.assertFalse(self.panel.frame().isNull())
        self.panel.search.kind = "albums"
        self.panel.search.submit("x")
        self.panel.show_tab("search")
        self.until(lambda: len(self.panel.search.feed.blocks) == 3)
        self.tap(*self.zone(0, "1"))
        self.until(lambda: len(self.panel.page().feed.blocks) == 9)
        self.panel.open_settings()
        self.panel.frame()


class SeeThroughCropTests(unittest.TestCase):
    """the windows over your hands, worked out only where they are"""

    def test_its_the_same_picture(self):
        import importlib
        import types
        from PySide6.QtGui import QColor, QImage, QPainter
        pkg = types.ModuleType("tide_plugins_crop_steamvr")
        pkg.__path__ = [str(PLUGINS_DIR / "steamvr")]
        sys.modules["tide_plugins_crop_steamvr"] = pkg
        crop = importlib.import_module("tide_plugins_crop_steamvr.seecrop")
        see = importlib.import_module("tide_plugins_crop_steamvr.seethrough")
        base = QImage(1280, 800, QImage.Format_RGBA8888)
        base.fill(QColor(20, 24, 28, 255))
        p = QPainter(base)
        p.fillRect(300, 200, 700, 300, QColor("#9fdcec"))
        p.end()
        hand = (900.0, 600.0, 180.0, 1000.0, 830.0, 260.0)
        other = (100.0, 700.0, 200.0, -50.0, 1000.0, 300.0)
        dot = (880.0, 480.0, 0.6, False)
        for caps, cur in (([hand], dot), ([hand, other], dot), ([], dot), ([hand], None),
                          ([(60.0, -20.0, 90.0, 40.0, 60.0, 90.0)], None)):
            whole = see.compose(base, caps, cur, 0.52, "#ffd400")
            part = crop.compose(base, caps, cur, 0.52, "#ffd400")
            self.assertEqual(bytes(whole.constBits()), bytes(part.constBits()), (caps, cur))
        x, y, w, h = crop.area([hand], dot, 0.52, (1280, 800))
        self.assertLess(w * h, 0.4 * 1280 * 800)


class GazeTests(unittest.TestCase):
    """looking at the far column of the wide panel isn't looking away"""

    def setUp(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("steamvr_geometry_gaze",
                                                      PLUGINS_DIR / "steamvr" / "geometry.py")
        self.geo = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.geo)

    def look(self, yaw_deg, width):
        geo = self.geo
        head = geo.translate(0.0, 1.7, 0.0)
        panel = geo.spawn_in_front(head)
        a = np.radians(yaw_deg)
        turned = np.eye(4)
        turned[0, 0], turned[0, 2], turned[2, 0], turned[2, 2] = np.cos(a), np.sin(a), -np.sin(a), np.cos(a)
        hmd = head @ turned
        return geo.off_center_deg(hmd, geo.gaze_spot(panel, hmd, width, 0.625))[0]

    def test_the_old_size_is_measured_as_it_was(self):
        geo = self.geo
        head = geo.translate(0.0, 1.7, 0.0)
        panel = geo.spawn_in_front(head)
        self.assertTrue(np.allclose(geo.gaze_spot(panel, head, 0.42, 0.64), panel[:3, 3], atol=1e-3))

    def test_a_wider_one_gives_more_room(self):
        self.assertLess(self.look(24, 0.52), self.look(24, 0.42) - 3)
        self.assertLess(self.look(24, 0.52), 27)
        self.assertGreater(self.look(60, 0.52), 45)               # really away is away

    def test_facing_the_other_way(self):
        self.assertGreater(self.look(180, 0.62), 90)


if __name__ == "__main__":
    unittest.main()
