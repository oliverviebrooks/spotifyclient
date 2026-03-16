"""
Spotify Web API client. Wraps all API calls behind typed methods.
All methods return raw Spotify API dicts (or None for 204 responses).

Usage:
    from spotify_client import SpotifyAuth, SpotifyClient

    auth = SpotifyAuth(client_id="...", client_secret="...")
    client = SpotifyClient(auth)

    track = client.get_currently_playing()
    client.pause()
    results = client.search("Radiohead", types=["artist", "album"])
"""

from typing import Any, Optional

import httpx

from .auth import SpotifyAuth

SPOTIFY_API_BASE = "https://api.spotify.com/v1"


class SpotifyAPIError(Exception):
    def __init__(self, status_code: int, message: str):
        self.status_code = status_code
        super().__init__(f"Spotify API error {status_code}: {message}")


class SpotifyClient:
    def __init__(self, auth: SpotifyAuth, timeout: float = 10.0):
        self.auth = auth
        self._http = httpx.Client(timeout=timeout)

    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {self.auth.get_access_token()}"}

    def _request(
        self,
        method: str,
        path: str,
        params: Optional[dict] = None,
        json: Optional[Any] = None,
    ) -> Optional[dict]:
        url = f"{SPOTIFY_API_BASE}{path}"
        # Strip None values from params
        if params:
            params = {k: v for k, v in params.items() if v is not None}

        response = self._http.request(
            method, url, headers=self._headers(), params=params, json=json
        )

        if response.status_code == 204:
            return None
        if response.status_code == 404:
            try:
                err = response.json().get("error", {})
                msg = err.get("message", "Not found")
            except Exception:
                msg = "Not found"
            raise SpotifyAPIError(404, msg)
        if not response.is_success:
            try:
                err = response.json().get("error", {})
                msg = err.get("message", response.text)
            except Exception:
                msg = response.text
            raise SpotifyAPIError(response.status_code, msg)

        return response.json() if response.content else None

    def _get(self, path: str, params: Optional[dict] = None) -> Optional[dict]:
        return self._request("GET", path, params=params)

    def _put(
        self,
        path: str,
        json: Optional[Any] = None,
        params: Optional[dict] = None,
    ) -> Optional[dict]:
        return self._request("PUT", path, params=params, json=json)

    def _post(
        self,
        path: str,
        json: Optional[Any] = None,
        params: Optional[dict] = None,
    ) -> Optional[dict]:
        return self._request("POST", path, params=params, json=json)

    def _delete(
        self,
        path: str,
        json: Optional[Any] = None,
        params: Optional[dict] = None,
    ) -> Optional[dict]:
        return self._request("DELETE", path, params=params, json=json)

    def close(self) -> None:
        self._http.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    # ── Playback ────────────────────────────────────────────────────────────

    def get_playback_state(self) -> Optional[dict]:
        """Full playback state including device, shuffle, repeat, track."""
        return self._get("/me/player")

    def get_currently_playing(self) -> Optional[dict]:
        """Currently playing item (track or episode)."""
        return self._get("/me/player/currently-playing")

    def pause(self, device_id: Optional[str] = None) -> None:
        self._put("/me/player/pause", params={"device_id": device_id})

    def play(
        self,
        context_uri: Optional[str] = None,
        uris: Optional[list[str]] = None,
        offset: Optional[dict] = None,
        position_ms: Optional[int] = None,
        device_id: Optional[str] = None,
    ) -> None:
        """
        Start/resume playback.

        Args:
            context_uri: Spotify URI of album, artist, or playlist to play.
            uris: List of track/episode URIs to play.
            offset: {"position": N} or {"uri": "spotify:track:..."} to start from.
            position_ms: Seek to this position when starting.
            device_id: Target device; defaults to active device.
        """
        body: dict = {}
        if context_uri:
            body["context_uri"] = context_uri
        if uris:
            body["uris"] = uris
        if offset:
            body["offset"] = offset
        if position_ms is not None:
            body["position_ms"] = position_ms
        self._put("/me/player/play", json=body or None, params={"device_id": device_id})

    def next_track(self, device_id: Optional[str] = None) -> None:
        self._post("/me/player/next", params={"device_id": device_id})

    def previous_track(self, device_id: Optional[str] = None) -> None:
        self._post("/me/player/previous", params={"device_id": device_id})

    def seek(self, position_ms: int, device_id: Optional[str] = None) -> None:
        self._put(
            "/me/player/seek",
            params={"position_ms": position_ms, "device_id": device_id},
        )

    def set_volume(self, volume_percent: int, device_id: Optional[str] = None) -> None:
        """volume_percent: 0–100"""
        self._put(
            "/me/player/volume",
            params={"volume_percent": volume_percent, "device_id": device_id},
        )

    def set_shuffle(self, state: bool, device_id: Optional[str] = None) -> None:
        self._put(
            "/me/player/shuffle",
            params={"state": str(state).lower(), "device_id": device_id},
        )

    def set_repeat(self, state: str, device_id: Optional[str] = None) -> None:
        """state: 'track' | 'context' | 'off'"""
        self._put(
            "/me/player/repeat",
            params={"state": state, "device_id": device_id},
        )

    def transfer_playback(self, device_id: str, play: bool = False) -> None:
        self._put("/me/player", json={"device_ids": [device_id], "play": play})

    def add_to_queue(self, uri: str, device_id: Optional[str] = None) -> None:
        self._post("/me/player/queue", params={"uri": uri, "device_id": device_id})

    def get_queue(self) -> Optional[dict]:
        return self._get("/me/player/queue")

    def get_devices(self) -> Optional[dict]:
        return self._get("/me/player/devices")

    def get_recently_played(self, limit: int = 20) -> Optional[dict]:
        return self._get("/me/player/recently-played", params={"limit": limit})

    # ── Search ───────────────────────────────────────────────────────────────

    def search(
        self,
        query: str,
        types: Optional[list[str]] = None,
        limit: int = 10,
        offset: int = 0,
        market: Optional[str] = None,
    ) -> Optional[dict]:
        """
        Search Spotify catalog.

        Args:
            query: Search query string. Supports field filters:
                   artist:, album:, track:, year:, genre:, tag:new, tag:hipster
            types: List of item types to search. Defaults to all:
                   ["track", "album", "artist", "playlist", "show", "episode"]
            limit: Results per type (1–50).
            offset: Pagination offset.
            market: ISO 3166-1 alpha-2 country code for market filtering.
        """
        return self._get(
            "/search",
            params={
                "q": query,
                "type": ",".join(types or ["track", "album", "artist", "playlist"]),
                "limit": limit,
                "offset": offset,
                "market": market,
            },
        )

    # ── Tracks ───────────────────────────────────────────────────────────────

    def get_track(self, track_id: str) -> Optional[dict]:
        return self._get(f"/tracks/{track_id}")

    def get_tracks(self, track_ids: list[str]) -> Optional[dict]:
        return self._get("/tracks", params={"ids": ",".join(track_ids)})

    def get_track_audio_features(self, track_id: str) -> Optional[dict]:
        """Returns danceability, energy, tempo, valence, etc."""
        return self._get(f"/audio-features/{track_id}")

    def get_recommendations(
        self,
        seed_tracks: Optional[list[str]] = None,
        seed_artists: Optional[list[str]] = None,
        seed_genres: Optional[list[str]] = None,
        limit: int = 20,
        **kwargs,
    ) -> Optional[dict]:
        """
        Get track recommendations based on seeds (up to 5 total across all types).
        Additional tunable attributes: min_energy, max_valence, target_tempo, etc.
        """
        params: dict = {"limit": limit}
        if seed_tracks:
            params["seed_tracks"] = ",".join(seed_tracks)
        if seed_artists:
            params["seed_artists"] = ",".join(seed_artists)
        if seed_genres:
            params["seed_genres"] = ",".join(seed_genres)
        params.update(kwargs)
        return self._get("/recommendations", params=params)

    # ── Albums ───────────────────────────────────────────────────────────────

    def get_album(self, album_id: str) -> Optional[dict]:
        return self._get(f"/albums/{album_id}")

    def get_album_tracks(
        self, album_id: str, limit: int = 50, offset: int = 0
    ) -> Optional[dict]:
        return self._get(
            f"/albums/{album_id}/tracks", params={"limit": limit, "offset": offset}
        )

    # ── Artists ──────────────────────────────────────────────────────────────

    def get_artist(self, artist_id: str) -> Optional[dict]:
        return self._get(f"/artists/{artist_id}")

    def get_artist_albums(
        self,
        artist_id: str,
        include_groups: Optional[list[str]] = None,
        limit: int = 20,
        offset: int = 0,
    ) -> Optional[dict]:
        """include_groups: ['album', 'single', 'appears_on', 'compilation']"""
        return self._get(
            f"/artists/{artist_id}/albums",
            params={
                "include_groups": ",".join(include_groups) if include_groups else None,
                "limit": limit,
                "offset": offset,
            },
        )

    def get_artist_top_tracks(
        self, artist_id: str, market: str = "US"
    ) -> Optional[dict]:
        return self._get(
            f"/artists/{artist_id}/top-tracks", params={"market": market}
        )

    def get_related_artists(self, artist_id: str) -> Optional[dict]:
        return self._get(f"/artists/{artist_id}/related-artists")

    # ── Playlists ────────────────────────────────────────────────────────────

    def get_playlist(self, playlist_id: str) -> Optional[dict]:
        return self._get(f"/playlists/{playlist_id}")

    def get_playlist_tracks(
        self, playlist_id: str, limit: int = 50, offset: int = 0
    ) -> Optional[dict]:
        return self._get(
            f"/playlists/{playlist_id}/tracks",
            params={"limit": limit, "offset": offset},
        )

    def get_my_playlists(self, limit: int = 50, offset: int = 0) -> Optional[dict]:
        return self._get("/me/playlists", params={"limit": limit, "offset": offset})

    def create_playlist(
        self,
        name: str,
        public: bool = True,
        collaborative: bool = False,
        description: str = "",
    ) -> Optional[dict]:
        user = self.get_current_user()
        return self._post(
            f"/users/{user['id']}/playlists",
            json={
                "name": name,
                "public": public,
                "collaborative": collaborative,
                "description": description,
            },
        )

    def add_tracks_to_playlist(
        self,
        playlist_id: str,
        uris: list[str],
        position: Optional[int] = None,
    ) -> Optional[dict]:
        body: dict = {"uris": uris}
        if position is not None:
            body["position"] = position
        return self._post(f"/playlists/{playlist_id}/tracks", json=body)

    def remove_tracks_from_playlist(
        self, playlist_id: str, uris: list[str]
    ) -> Optional[dict]:
        return self._delete(
            f"/playlists/{playlist_id}/tracks",
            json={"tracks": [{"uri": u} for u in uris]},
        )

    def reorder_playlist_tracks(
        self,
        playlist_id: str,
        range_start: int,
        insert_before: int,
        range_length: int = 1,
    ) -> Optional[dict]:
        return self._put(
            f"/playlists/{playlist_id}/tracks",
            json={
                "range_start": range_start,
                "insert_before": insert_before,
                "range_length": range_length,
            },
        )

    def follow_playlist(self, playlist_id: str, public: bool = True) -> None:
        self._put(f"/playlists/{playlist_id}/followers", json={"public": public})

    def unfollow_playlist(self, playlist_id: str) -> None:
        self._delete(f"/playlists/{playlist_id}/followers")

    # ── Library (Liked songs/albums) ─────────────────────────────────────────

    def get_saved_tracks(self, limit: int = 50, offset: int = 0) -> Optional[dict]:
        return self._get("/me/tracks", params={"limit": limit, "offset": offset})

    def save_tracks(self, track_ids: list[str]) -> None:
        self._put("/me/tracks", json={"ids": track_ids})

    def remove_saved_tracks(self, track_ids: list[str]) -> None:
        self._delete("/me/tracks", json={"ids": track_ids})

    def check_saved_tracks(self, track_ids: list[str]) -> Optional[list[bool]]:
        return self._get("/me/tracks/contains", params={"ids": ",".join(track_ids)})

    def get_saved_albums(self, limit: int = 50, offset: int = 0) -> Optional[dict]:
        return self._get("/me/albums", params={"limit": limit, "offset": offset})

    def save_albums(self, album_ids: list[str]) -> None:
        self._put("/me/albums", json={"ids": album_ids})

    def remove_saved_albums(self, album_ids: list[str]) -> None:
        self._delete("/me/albums", json={"ids": album_ids})

    # ── User ─────────────────────────────────────────────────────────────────

    def get_current_user(self) -> Optional[dict]:
        return self._get("/me")

    def get_top_tracks(
        self, time_range: str = "medium_term", limit: int = 20
    ) -> Optional[dict]:
        """time_range: 'short_term' (4w) | 'medium_term' (6mo) | 'long_term' (years)"""
        return self._get(
            "/me/top/tracks", params={"time_range": time_range, "limit": limit}
        )

    def get_top_artists(
        self, time_range: str = "medium_term", limit: int = 20
    ) -> Optional[dict]:
        """time_range: 'short_term' | 'medium_term' | 'long_term'"""
        return self._get(
            "/me/top/artists", params={"time_range": time_range, "limit": limit}
        )

    def get_followed_artists(self, limit: int = 50) -> Optional[dict]:
        return self._get("/me/following", params={"type": "artist", "limit": limit})

    def follow_artist(self, artist_id: str) -> None:
        self._put("/me/following", params={"type": "artist", "ids": artist_id})

    def unfollow_artist(self, artist_id: str) -> None:
        self._delete("/me/following", params={"type": "artist", "ids": artist_id})

    def follow_user(self, user_id: str) -> None:
        self._put("/me/following", params={"type": "user", "ids": user_id})

    # ── Browse / Catalog ─────────────────────────────────────────────────────

    def get_available_genre_seeds(self) -> Optional[dict]:
        return self._get("/recommendations/available-genre-seeds")

    def get_featured_playlists(
        self, limit: int = 20, country: Optional[str] = None
    ) -> Optional[dict]:
        return self._get(
            "/browse/featured-playlists",
            params={"limit": limit, "country": country},
        )

    def get_new_releases(
        self, limit: int = 20, country: Optional[str] = None
    ) -> Optional[dict]:
        return self._get(
            "/browse/new-releases",
            params={"limit": limit, "country": country},
        )

    def get_categories(
        self, limit: int = 20, country: Optional[str] = None
    ) -> Optional[dict]:
        return self._get(
            "/browse/categories",
            params={"limit": limit, "country": country},
        )

    def get_category_playlists(
        self, category_id: str, limit: int = 20, country: Optional[str] = None
    ) -> Optional[dict]:
        return self._get(
            f"/browse/categories/{category_id}/playlists",
            params={"limit": limit, "country": country},
        )
