"""more sources for tide, next to youtube music: soundcloud, bandcamp and
mixcloud (in tide's core until 3.0), and a subsonic / navidrome server and
spotify (in core until tide 4). each shows in the source panel while the
plugin is on, with its own on switch.

tide 4 carries an old setup over: the server and the spotify knobs land
in this plugin's settings, the spotify sign-in in its data folder and
librespot's pairing in its cache folder (tide's plugin_migrate.py)."""
from __future__ import annotations

from .bandcamp import BandcampSource
from .mixcloud import MixcloudSource
from .soundcloud import SoundCloudSource
from .subsonic import SubsonicConfig, SubsonicSource

_SERVER_KEYS = {"subsonic_url", "subsonic_user", "subsonic_pass", "subsonic_auth_style"}
_SPOTIFY_KEYS = {"spotify_bitrate", "spotify_device", "spotify_connect"}
_ALL = ("soundcloud", "bandcamp", "mixcloud", "subsonic", "spotify")


class ExtraSources:
    def start(self, ctx) -> None:
        self.ctx = ctx
        self.backend = None
        ctx.sources.register(SoundCloudSource())
        ctx.sources.register(BandcampSource())
        # dj mixes and radio shows: a different thing, so it waits for a yes
        ctx.sources.register(MixcloudSource(), on=False)

        # your own server. switching it on asks for the address first
        self.server = SubsonicSource(self._server_config())
        self.server.configure = self._setup_server
        self.server.before_enable = self._server_ready
        ctx.sources.register(self.server, on=False)

        # spotify: search and library through the web api, sound through
        # librespot (silent since spotify's february 2026 change)
        from . import spotify_auth
        from .spotify import SpotifySource
        from .spotify_signin import confirm_spotify_enable
        spotify_auth.use_folder(ctx.paths.data_dir)
        spotify_auth.on_expired = lambda: ctx.sources.auth_expired("spotify")
        tokens = spotify_auth.saved_tokens()
        self.spotify = SpotifySource(
            tokens,
            token_provider=lambda: spotify_auth.current_tokens() or self.spotify._tokens,
            on_token_refresh=spotify_auth.set_cached,
        )
        self.spotify.supports_in_app_auth = True
        self.spotify.begin_auth = self._sign_in_spotify
        self.spotify.before_enable = lambda parent: bool(confirm_spotify_enable(parent))
        ctx.sources.register(self.spotify, on=False)
        self._sync_backend()

        ctx.sources.switched.connect(self._on_switch)
        ctx.settings_changed.connect(self._on_settings)
        self._say()

    def _say(self) -> None:
        on = [s for s in _ALL if self.ctx.sources.is_on(s)]
        self.ctx.set_status(", ".join(on) + " in the source panel" if on
                            else "all off: turn them on in the source panel")

    def _on_switch(self, slug: str, _on: bool) -> None:
        if slug == "spotify":
            self._sync_backend()
        if slug in _ALL:
            self._say()

    # ---- your own server ----

    def _server_config(self) -> SubsonicConfig:
        s = self.ctx.settings
        return SubsonicConfig(url=s["subsonic_url"].strip(), user=s["subsonic_user"].strip(),
                              password=s["subsonic_pass"], auth_style=s["subsonic_auth_style"])

    def _server_ready(self, parent) -> bool:
        return self._server_config().is_complete() or self._setup_server(parent)

    def _setup_server(self, parent) -> bool:
        from .subsonic_signin import SubsonicSignInDialog
        dlg = SubsonicSignInDialog(parent, initial=self._server_config())
        try:
            if not dlg.exec():
                return False
            cfg = dlg.result_config()
        finally:
            dlg.deleteLater()
        if not cfg.is_complete():
            return False
        s = self.ctx.settings
        s.set("subsonic_url", cfg.url, save=False)
        s.set("subsonic_user", cfg.user, save=False)
        s.set("subsonic_pass", cfg.password, save=False)
        s.set("subsonic_auth_style", cfg.auth_style, save=False)
        s.save()
        self.server.set_config(cfg)
        return True

    # ---- spotify ----

    def _sign_in_spotify(self, parent) -> bool:
        from . import spotify_auth
        from .spotify_signin import SpotifySignInDialog
        dlg = SpotifySignInDialog(parent)
        try:
            dlg.exec()
        finally:
            dlg.deleteLater()
        tokens = spotify_auth.saved_tokens()
        if tokens is None or not tokens.refresh_token:
            return False
        spotify_auth.set_cached(tokens)
        self.spotify._tokens = tokens
        self._sync_backend()
        self.ctx.sources.account_changed("spotify")
        return True

    def _sync_backend(self) -> None:
        """librespot plays spotify songs while spotify is on and signed in."""
        want = self.ctx.sources.is_on("spotify") and self.spotify.is_authenticated()
        if want and self.backend is None:
            from . import spotify_auth
            from .librespot import LibrespotBackend
            s = self.ctx.settings
            self.backend = LibrespotBackend(
                token_provider=spotify_auth.current_access_token,
                bitrate=int(s["spotify_bitrate"]),
                audio_device=s["spotify_device"].strip(),
                connect_enabled=bool(s["spotify_connect"]),
                cache_dir=self.ctx.paths.cache_dir / "librespot",
            )
            self.ctx.playback.add_backend(self.backend)
        elif not want and self.backend is not None:
            self.ctx.playback.remove_backend(self.backend)
            self.backend = None

    # ---- settings ----

    def _on_settings(self, keys) -> None:
        if keys & _SERVER_KEYS:
            self.server.set_config(self._server_config())
        if keys & _SPOTIFY_KEYS and self.backend is not None:
            # librespot reads these when it starts: start a new one
            self.ctx.playback.remove_backend(self.backend)
            self.backend = None
            self._sync_backend()

    def on_action(self, key: str) -> None:
        if key == "spotify_sign_out":
            from . import spotify_auth
            spotify_auth.clear_cached()
            self.spotify._tokens = None
            self._sync_backend()
            self.ctx.sources.account_changed("spotify")
            self.ctx.set_status("signed out of spotify")

    def stop(self) -> None:
        from . import spotify_auth
        spotify_auth.on_expired = None
        # ctx takes the sources and the backend away
