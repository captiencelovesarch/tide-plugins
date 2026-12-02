"""extra sources under a real host: soundcloud, bandcamp, mixcloud, a
subsonic / navidrome server and spotify show up as sources (only the first
two start on), an old switch is kept, a server carried over from tide 3
is picked up, spotify brings librespot with it while it's on and signed
in, and everything goes when the plugin stops. No network: nothing is
searched, and the web api calls go to a fake.

Run:  QT_QPA_PLATFORM=offscreen PYTHONPATH=~/tide/src python -m pytest tests/test_extra_sources.py
"""
import importlib
import io
import json
import sys
import tempfile
import time
import unittest
import urllib.error
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from PySide6.QtWidgets import QApplication

from tests._support import PLUGINS_DIR, FakePlayer, FakeQueue
from tide import config
from tide.playback import PlaybackRouter
from tide.plugin_host import PluginHost
from tide.settings import Settings
from tide.sources import registry

_app = QApplication.instance() or QApplication([])
SLUGS = ("soundcloud", "bandcamp", "mixcloud", "subsonic", "spotify")


class Base(unittest.TestCase):
    def host(self, settings, player=None, plugin_settings: str = ""):
        tmp = Path(tempfile.mkdtemp(prefix="tide-extra-"))
        sdir = tmp / "s"
        if plugin_settings:
            sdir.mkdir()
            (sdir / "extra-sources.toml").write_text(plugin_settings)
        h = PluginHost(SimpleNamespace(_settings=settings), player or FakePlayer(), FakeQueue(),
                       roots=[(PLUGINS_DIR, "store")], state_file=tmp / "p.toml",
                       settings_dir=sdir, stamp=tmp / "stamp", data_dir=tmp / "d")
        self.addCleanup(h.shutdown)
        patch = mock.patch("tide.settings.save_fields")
        patch.start()
        self.addCleanup(patch.stop)
        return h

    def start(self, h):
        self.assertTrue(h.set_enabled("extra-sources", True), h.record("extra-sources").status)
        return h.record("extra-sources").instance

    def module(self, h, name):
        pkg = type(h.record("extra-sources").instance).__module__.rpartition(".")[0]
        return importlib.import_module(f"{pkg}.{name}")


class ExtraSourcesTests(Base):
    def test_the_five_sources(self):
        s = Settings()
        h = self.host(s)
        self.start(h)
        reg = registry()
        self.assertEqual([reg.get(x).name for x in SLUGS], list(SLUGS))
        self.assertEqual([reg.is_enabled(x) for x in SLUGS], [True, True, False, False, False])
        self.assertEqual(s.sources_enabled["mixcloud"], False)
        h.set_enabled("extra-sources", False)
        self.assertEqual([reg.get(x) for x in SLUGS], [None] * 5)

    def test_switches_from_before_are_kept(self):
        s = Settings()
        s.sources_enabled = {"ytmusic": True, "soundcloud": False, "bandcamp": False,
                             "mixcloud": False, "subsonic": False, "spotify": False}
        h = self.host(s)
        self.start(h)
        self.assertFalse(any(registry().is_enabled(x) for x in SLUGS))
        self.assertEqual(h.record("extra-sources").detail,
                         "all off: turn them on in the source panel")


class ServerTests(Base):
    CARRIED = ('subsonic_url = "https://music.example.org"\nsubsonic_user = "me"\n'
               'subsonic_pass = "pw"\nsubsonic_auth_style = "plain"\n')

    def test_a_server_from_tide_3_comes_back_on(self):
        # plugin_migrate wrote the plugin's settings; the old switch and the
        # active source were left in tide's settings.toml
        s = Settings()
        s.sources_enabled = {"ytmusic": True, "subsonic": True}
        s.active_source = "subsonic"
        h = self.host(s, plugin_settings=self.CARRIED)
        plugin = self.start(h)
        reg = registry()
        self.assertTrue(reg.is_enabled("subsonic"))
        self.assertEqual(reg.active_slug, "subsonic")
        cfg = plugin.server._cfg
        self.assertEqual((cfg.url, cfg.user, cfg.password, cfg.auth_style),
                         ("https://music.example.org", "me", "pw", "plain"))
        # set up already: switching it on asks nothing
        self.assertTrue(plugin.server.before_enable(None))

    def test_no_server_asks_for_one_before_it_goes_on(self):
        h = self.host(Settings())
        plugin = self.start(h)
        with mock.patch.object(plugin, "_setup_server", return_value=False) as setup:
            self.assertFalse(plugin.server.before_enable("parent"))
        setup.assert_called_once_with("parent")

    def test_the_settings_page_reconfigures_it(self):
        h = self.host(Settings())
        plugin = self.start(h)
        self.assertFalse(plugin.server._cfg.is_complete())
        rec = h.record("extra-sources")
        for k, v in (("subsonic_url", "h"), ("subsonic_user", "u"), ("subsonic_pass", "p")):
            rec.settings.set(k, v)
        h.apply_settings("extra-sources", {"subsonic_url", "subsonic_user", "subsonic_pass"})
        self.assertTrue(plugin.server._cfg.is_complete())


class SpotifyTests(Base):
    def signed_in(self):
        """a sign-in where plugin_migrate copies tide 3's."""
        folder = config.PLUGIN_DATA_DIR / "extra-sources"
        folder.mkdir(parents=True, exist_ok=True)
        self.addCleanup(lambda: (folder / "spotify.json").unlink(missing_ok=True))
        from importlib.util import module_from_spec, spec_from_file_location
        spec = spec_from_file_location("_spotify_auth_for_test",
                                       PLUGINS_DIR / "extra-sources" / "spotify_auth.py")
        auth = module_from_spec(spec)
        sys.modules[spec.name] = auth          # its dataclass looks itself up
        self.addCleanup(sys.modules.pop, spec.name, None)
        spec.loader.exec_module(auth)
        auth.use_folder(folder)
        auth.save_tokens(auth.SpotifyTokens(access_token="a", refresh_token="r",
                                            expires_at=time.time() + 3600))

    def test_librespot_comes_and_goes_with_the_switch(self):
        self.signed_in()
        s = Settings()
        s.sources_enabled = {"ytmusic": True, "spotify": True}
        router = PlaybackRouter()
        h = self.host(s, player=router)
        plugin = self.start(h)
        self.assertTrue(plugin.spotify.is_authenticated())
        backend = router.backend("librespot")
        self.assertIsNotNone(backend)
        self.assertEqual(backend._cache_dir,
                         config.PLUGIN_CACHE_DIR / "extra-sources" / "librespot")
        with mock.patch.object(backend, "pause"):     # no web api call on the way out
            registry().set_enabled("spotify", False)
        self.assertIsNone(router.backend("librespot"))
        registry().set_enabled("spotify", True)
        again = router.backend("librespot")
        self.assertIsNotNone(again)
        with mock.patch.object(again, "pause"):
            h.set_enabled("extra-sources", False)
        self.assertIsNone(router.backend("librespot"))

    def test_signed_out_means_no_librespot(self):
        s = Settings()
        s.sources_enabled = {"ytmusic": True, "spotify": True}
        router = PlaybackRouter()
        h = self.host(s, player=router)
        plugin = self.start(h)
        self.assertFalse(plugin.spotify.is_authenticated())
        self.assertIsNone(router.backend("librespot"))
        self.assertTrue(plugin.spotify.supports_in_app_auth)

    def test_librespot_declares_no_speed(self):
        h = self.host(Settings())
        self.start(h)
        self.assertIs(self.module(h, "librespot").LibrespotBackend.supports_speed, False)

    def test_librespot_arms_suspect_window_before_ended_reaches_listeners(self):
        # moved here from tide's tests/test_pulse_ambient.py with librespot
        h = self.host(Settings())
        self.start(h)
        lb = self.module(h, "librespot")
        backend = lb.LibrespotBackend(token_provider=lambda: "token")
        self.assertEqual(backend.capture_suspect_window(), 0.0)
        backend._loaded_track_id = "old"
        seen = []
        backend.ended.connect(lambda: seen.append(backend.capture_suspect_window()))
        response = {"item": {"id": "new", "uri": "spotify:track:new",
                             "duration_ms": 200_000},
                    "is_playing": True, "progress_ms": 1500}
        with mock.patch.object(lb, "_api", return_value=response):
            backend._sync_state()
        # armed before ended fires: the stop → finish it triggers must see it
        self.assertEqual(seen, [lb.LibrespotBackend.SYNC_INTERVAL_MS / 1000.0])
        backend._external_advance_at -= 2.0
        self.assertEqual(backend.capture_suspect_window(), 0.0)


class _Reply:
    def __init__(self, body: bytes):
        self.body = body

    def read(self, _n=-1):
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class WebApiTests(Base):
    """spotify_web.py, the urllib stand-in for spotipy."""

    def web(self):
        h = self.host(Settings())
        self.start(h)
        return self.module(h, "spotify_web")

    def test_a_search_is_one_get_with_the_token(self):
        web = self.web()
        seen = []

        def fake(req, timeout):
            seen.append((req.get_method(), req.full_url, req.get_header("Authorization")))
            return _Reply(json.dumps({"tracks": {"items": []}}).encode())
        with mock.patch.object(web.urllib.request, "urlopen", fake):
            res = web.Client(auth="tok").search(q="a b", type="track", limit=10)
        self.assertEqual(res, {"tracks": {"items": []}})
        method, url, auth = seen[0]
        self.assertEqual((method, auth), ("GET", "Bearer tok"))
        self.assertTrue(url.startswith("https://api.spotify.com/v1/search?"))
        self.assertIn("q=a+b", url)

    def test_liking_takes_uris_on_me_library(self):
        web = self.web()
        seen = []

        def fake(req, timeout):
            seen.append((req.get_method(), req.full_url))
            return _Reply(b"")
        with mock.patch.object(web.urllib.request, "urlopen", fake):
            self.assertIsNone(web.Client(auth="t").current_user_saved_tracks_add(["abc"]))
        self.assertEqual(seen, [("PUT", "https://api.spotify.com/v1/me/library?"
                                        "uris=spotify%3Atrack%3Aabc")])

    def test_an_error_carries_the_status(self):
        web = self.web()

        def fake(req, timeout):
            raise urllib.error.HTTPError(req.full_url, 403, "no", {}, io.BytesIO(b"premium"))
        with mock.patch.object(web.urllib.request, "urlopen", fake):
            with self.assertRaises(web.SpotifyError) as caught:
                web.Client(auth="t").me()
        self.assertEqual(caught.exception.http_status, 403)


if __name__ == "__main__":
    unittest.main()
