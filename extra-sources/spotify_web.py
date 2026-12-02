"""the few spotify web api calls the spotify source makes.

tide 3 used spotipy for these. spotipy imports redis at load, and redis
isn't in tide's frozen builds, so a store plugin can't carry it without
carrying redis too. these are plain https calls, so urllib does them.
method names and arguments match spotipy's, so spotify.py reads the same.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request

API = "https://api.spotify.com/v1/"
# a misbehaving server can't push more than this at us
MAX_BYTES = 16 * 1024 * 1024


class SpotifyError(Exception):
    def __init__(self, status: int, body: str = "") -> None:
        self.http_status = status
        super().__init__(f"spotify api {status}: {body[:200]}")


def _track_uri(t: str) -> str:
    return t if t.startswith("spotify:") else f"spotify:track:{t}"


class Client:
    def __init__(self, auth: str, requests_timeout: float = 15) -> None:
        self._token = auth
        self._timeout = requests_timeout

    def _call(self, method: str, path: str, **params):
        q = {k: v for k, v in params.items() if v is not None}
        url = API + path + ("?" + urllib.parse.urlencode(q) if q else "")
        req = urllib.request.Request(url, method=method, headers={
            "Authorization": f"Bearer {self._token}",
            "Accept": "application/json",
        })
        try:
            with urllib.request.urlopen(req, timeout=self._timeout) as resp:
                raw = resp.read(MAX_BYTES + 1)
        except urllib.error.HTTPError as exc:
            try:
                body = exc.read(4096).decode("utf-8", "replace")
            except Exception:
                body = ""
            raise SpotifyError(exc.code, body) from None
        if len(raw) > MAX_BYTES:
            raise SpotifyError(0, "reply too big")
        if not raw.strip():
            return None
        return json.loads(raw)

    def _get(self, path: str, **params):
        return self._call("GET", path, **params)

    # ---- the calls spotify.py makes ----

    def me(self):
        return self._get("me")

    def search(self, q: str, type: str = "track", limit: int = 10, offset: int = 0):
        return self._get("search", q=q, type=type, limit=limit, offset=offset)

    def current_user_playlists(self, limit: int = 50, offset: int = 0):
        return self._get("me/playlists", limit=limit, offset=offset)

    def current_user_saved_tracks(self, limit: int = 20, offset: int = 0):
        return self._get("me/tracks", limit=limit, offset=offset)

    def playlist(self, playlist_id: str, fields: str | None = None):
        return self._get(f"playlists/{playlist_id}", fields=fields)

    def playlist_items(self, playlist_id: str, limit: int = 100, offset: int = 0,
                       fields: str | None = None, additional_types=("track",)):
        return self._get(f"playlists/{playlist_id}/items", limit=limit, offset=offset,
                         fields=fields, additional_types=",".join(additional_types))

    def album(self, album_id: str):
        return self._get(f"albums/{album_id}")

    def artist(self, artist_id: str):
        return self._get(f"artists/{artist_id}")

    def artist_top_tracks(self, artist_id: str, country: str = "US"):
        return self._get(f"artists/{artist_id}/top-tracks", country=country)

    def artist_albums(self, artist_id: str, album_type: str | None = None,
                      limit: int = 20, offset: int = 0):
        return self._get(f"artists/{artist_id}/albums", include_groups=album_type,
                         limit=limit, offset=offset)

    def artist_related_artists(self, artist_id: str):
        return self._get(f"artists/{artist_id}/related-artists")

    def track(self, track_id: str):
        return self._get(f"tracks/{track_id}")

    def featured_playlists(self, limit: int = 20):
        return self._get("browse/featured-playlists", limit=limit)

    def new_releases(self, limit: int = 20):
        return self._get("browse/new-releases", limit=limit)

    def categories(self, limit: int = 20):
        return self._get("browse/categories", limit=limit)

    def category_playlists(self, category_id: str, limit: int = 20):
        return self._get(f"browse/categories/{category_id}/playlists", limit=limit)

    # since spotify's february 2026 change the saved-tracks calls take uris
    # on me/library (what spotipy 2.26 does)
    def current_user_saved_tracks_add(self, tracks):
        return self._call("PUT", "me/library", uris=",".join(map(_track_uri, tracks)))

    def current_user_saved_tracks_delete(self, tracks):
        return self._call("DELETE", "me/library", uris=",".join(map(_track_uri, tracks)))

    def current_user_saved_tracks_contains(self, tracks):
        return self._get("me/library/contains", uris=",".join(map(_track_uri, tracks)))
