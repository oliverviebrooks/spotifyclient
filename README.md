# spotify_client

A Python package wrapping the Spotify Web API with OAuth2 PKCE authentication and automatic token refresh.

## Requirements

- Python 3.10+
- [`httpx`](https://www.python-httpx.org/) (`pip install httpx`)

## Setup

### 1. Create a Spotify app

Go to the [Spotify Developer Dashboard](https://developer.spotify.com/dashboard) and create an app. Note the **Client ID** and **Client Secret**.

In the app settings, add this Redirect URI:

```
http://127.0.0.1:8888/callback
```

### 2. Authenticate

Run the auth flow once. It will open your browser, ask you to log in and grant permissions, then save tokens to `~/.spotify_tokens.json`.

```python
from spotify_client import SpotifyAuth

auth = SpotifyAuth(
    client_id="YOUR_CLIENT_ID",
    client_secret="YOUR_CLIENT_SECRET",
)
auth.authenticate()
# → Opens browser → "Spotify authentication successful!"
# → Tokens saved to ~/.spotify_tokens.json
```

After the initial `authenticate()` call, tokens are reloaded and refreshed automatically on subsequent runs — no need to re-authenticate.

### 3. Use the client

```python
from spotify_client import SpotifyAuth, SpotifyClient

auth = SpotifyAuth(client_id="...", client_secret="...")
client = SpotifyClient(auth)

track = client.get_currently_playing()
print(track["item"]["name"])

client.set_volume(60)
client.next_track()
```

`SpotifyClient` supports use as a context manager, which closes the underlying HTTP connection on exit:

```python
with SpotifyClient(auth) as client:
    client.pause()
```

## SpotifyAuth

```python
SpotifyAuth(
    client_id: str,
    client_secret: str,
    redirect_uri: str = "http://127.0.0.1:8888/callback",
    token_path: str | None = None,   # default: ~/.spotify_tokens.json
)
```

| Method | Description |
|--------|-------------|
| `authenticate(scopes=None)` | Full OAuth2 PKCE flow — opens browser, saves tokens |
| `get_access_token()` | Returns a valid access token, refreshing if needed |
| `refresh_token()` | Force-refresh the access token |
| `is_authenticated()` | Returns `True` if a refresh token is saved |

Tokens are stored at `~/.spotify_tokens.json` with `0o600` permissions (owner read/write only).

### Default scopes

```
user-read-playback-state      user-modify-playback-state
user-read-currently-playing   playlist-read-private
playlist-read-collaborative   playlist-modify-public
playlist-modify-private       user-library-read
user-library-modify           user-read-recently-played
user-top-read                 user-read-private
user-read-email               user-follow-read
user-follow-modify
```

Pass a custom list to `authenticate(scopes=[...])` to request a subset.

## SpotifyClient API

All methods return the raw Spotify API response as a `dict`, or `None` for 204 No Content responses. Errors raise `SpotifyAPIError(status_code, message)`.

### Playback

| Method | Description |
|--------|-------------|
| `get_playback_state()` | Full state: device, shuffle, repeat, current track |
| `get_currently_playing()` | Currently playing track or episode |
| `play(context_uri, uris, offset, position_ms, device_id)` | Start/resume playback |
| `pause(device_id)` | Pause playback |
| `next_track(device_id)` | Skip to next track |
| `previous_track(device_id)` | Skip to previous track |
| `seek(position_ms, device_id)` | Seek to position |
| `set_volume(volume_percent, device_id)` | Set volume 0–100 |
| `set_shuffle(state, device_id)` | Enable/disable shuffle |
| `set_repeat(state, device_id)` | `'track'` \| `'context'` \| `'off'` |
| `transfer_playback(device_id, play)` | Move playback to a device |
| `add_to_queue(uri, device_id)` | Add track/episode to queue |
| `get_queue()` | Get playback queue |
| `get_devices()` | List available devices |
| `get_recently_played(limit)` | Recently played tracks |

**`play()` examples:**

```python
# Resume current playback
client.play()

# Play an album from track 3
client.play(context_uri="spotify:album:...", offset={"position": 2})

# Play specific tracks
client.play(uris=["spotify:track:...", "spotify:track:..."])
```

### Search

```python
client.search(query, types=None, limit=10, offset=0, market=None)
```

`types` defaults to `["track", "album", "artist", "playlist"]`. Supported field filters in query: `artist:`, `album:`, `track:`, `year:`, `genre:`, `tag:new`, `tag:hipster`.

```python
results = client.search("artist:Radiohead year:2000-2010", types=["album"])
```

### Tracks

| Method | Description |
|--------|-------------|
| `get_track(track_id)` | Single track |
| `get_tracks(track_ids)` | Up to 50 tracks |
| `get_track_audio_features(track_id)` | Danceability, energy, tempo, valence, etc. |
| `get_recommendations(seed_tracks, seed_artists, seed_genres, limit, **kwargs)` | Up to 5 seeds total; supports tunable attributes like `target_tempo`, `min_energy` |

### Albums

| Method | Description |
|--------|-------------|
| `get_album(album_id)` | Album metadata |
| `get_album_tracks(album_id, limit, offset)` | Paginated track list |

### Artists

| Method | Description |
|--------|-------------|
| `get_artist(artist_id)` | Artist metadata |
| `get_artist_albums(artist_id, include_groups, limit, offset)` | Albums; `include_groups`: `album`, `single`, `appears_on`, `compilation` |
| `get_artist_top_tracks(artist_id, market)` | Top tracks |
| `get_related_artists(artist_id)` | Related artists |

### Playlists

| Method | Description |
|--------|-------------|
| `get_playlist(playlist_id)` | Playlist metadata |
| `get_playlist_tracks(playlist_id, limit, offset)` | Paginated tracks |
| `get_my_playlists(limit, offset)` | Current user's playlists |
| `create_playlist(name, public, collaborative, description)` | Create a playlist |
| `add_tracks_to_playlist(playlist_id, uris, position)` | Add tracks by URI |
| `remove_tracks_from_playlist(playlist_id, uris)` | Remove tracks by URI |
| `reorder_playlist_tracks(playlist_id, range_start, insert_before, range_length)` | Reorder tracks |
| `follow_playlist(playlist_id, public)` | Follow a playlist |
| `unfollow_playlist(playlist_id)` | Unfollow a playlist |

### Library (Liked Songs / Albums)

| Method | Description |
|--------|-------------|
| `get_saved_tracks(limit, offset)` | Liked songs |
| `save_tracks(track_ids)` | Like tracks |
| `remove_saved_tracks(track_ids)` | Unlike tracks |
| `check_saved_tracks(track_ids)` | Returns `list[bool]` |
| `get_saved_albums(limit, offset)` | Saved albums |
| `save_albums(album_ids)` | Save albums |
| `remove_saved_albums(album_ids)` | Remove saved albums |

### User

| Method | Description |
|--------|-------------|
| `get_current_user()` | Profile of the authenticated user |
| `get_top_tracks(time_range, limit)` | Top tracks; `time_range`: `short_term` (4w) \| `medium_term` (6mo) \| `long_term` |
| `get_top_artists(time_range, limit)` | Top artists |
| `get_followed_artists(limit)` | Followed artists |
| `follow_artist(artist_id)` | Follow an artist |
| `unfollow_artist(artist_id)` | Unfollow an artist |
| `follow_user(user_id)` | Follow a user |

### Browse / Catalog

| Method | Description |
|--------|-------------|
| `get_available_genre_seeds()` | Genre list for recommendations |
| `get_featured_playlists(limit, country)` | Featured playlists |
| `get_new_releases(limit, country)` | New album releases |
| `get_categories(limit, country)` | Browse categories |
| `get_category_playlists(category_id, limit, country)` | Playlists in a category |

## Exceptions

```python
from spotify_client import SpotifyAuthError, SpotifyAPIError

try:
    client.play()
except SpotifyAuthError as e:
    # Token missing or auth flow not completed
    print(e)
except SpotifyAPIError as e:
    print(e.status_code, e)  # e.g. 404, 403, 429
```

## Security notes

- Tokens are stored at `~/.spotify_tokens.json` with `0o600` permissions.
- Never commit `.env` files or token files to version control.
- The `client_secret` is used only for token refresh and is never sent to the browser.
