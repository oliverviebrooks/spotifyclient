import time
from unittest.mock import MagicMock, patch, call

import pytest

from spotify_client.auth import SpotifyAuth
from spotify_client.client import SpotifyAPIError, SpotifyClient


@pytest.fixture
def mock_auth():
    auth = MagicMock(spec=SpotifyAuth)
    auth.get_access_token.return_value = "fake_access_token"
    return auth


@pytest.fixture
def client(mock_auth):
    return SpotifyClient(mock_auth)


def make_response(status_code=200, json_data=None, content=b"{}"):
    resp = MagicMock()
    resp.status_code = status_code
    resp.is_success = 200 <= status_code < 300
    resp.content = content if json_data is None else b'{"ok": true}'
    resp.json.return_value = json_data if json_data is not None else {}
    resp.text = str(json_data)
    return resp


# ── _request behaviour ────────────────────────────────────────────────────────


def test_request_returns_none_on_204(client):
    resp = make_response(status_code=204, content=b"")
    resp.is_success = True
    with patch.object(client._http, "request", return_value=resp):
        result = client._request("PUT", "/me/player/pause")
    assert result is None


def test_request_raises_spotify_api_error_on_404(client):
    resp = make_response(
        status_code=404,
        json_data={"error": {"message": "Not found"}},
    )
    resp.is_success = False
    with patch.object(client._http, "request", return_value=resp):
        with pytest.raises(SpotifyAPIError) as exc_info:
            client._request("GET", "/tracks/bad_id")
    assert exc_info.value.status_code == 404
    assert "Not found" in str(exc_info.value)


def test_request_raises_spotify_api_error_on_403(client):
    resp = make_response(
        status_code=403,
        json_data={"error": {"message": "Forbidden"}},
    )
    resp.is_success = False
    with patch.object(client._http, "request", return_value=resp):
        with pytest.raises(SpotifyAPIError) as exc_info:
            client._request("PUT", "/me/player/play")
    assert exc_info.value.status_code == 403


def test_request_strips_none_params(client):
    resp = make_response(json_data={"item": "data"})
    with patch.object(client._http, "request", return_value=resp) as mock_req:
        client._request("GET", "/me/player", params={"market": None, "limit": 10})

    _, kwargs = mock_req.call_args
    assert "market" not in kwargs["params"]
    assert kwargs["params"]["limit"] == 10


def test_request_sends_bearer_token(client):
    resp = make_response(json_data={})
    with patch.object(client._http, "request", return_value=resp) as mock_req:
        client._request("GET", "/me")

    _, kwargs = mock_req.call_args
    assert kwargs["headers"]["Authorization"] == "Bearer fake_access_token"


def test_request_returns_none_when_no_content(client):
    resp = make_response(status_code=200, content=b"")
    resp.is_success = True
    with patch.object(client._http, "request", return_value=resp):
        result = client._request("GET", "/me/player")
    assert result is None


# ── Context manager ───────────────────────────────────────────────────────────


def test_context_manager_calls_close(mock_auth):
    with SpotifyClient(mock_auth) as c:
        pass
    # If close() raises, the test would fail — just verify it runs without error


def test_close_closes_http_client(client):
    with patch.object(client._http, "close") as mock_close:
        client.close()
    mock_close.assert_called_once()


# ── Playback ──────────────────────────────────────────────────────────────────


def test_get_currently_playing_hits_correct_endpoint(client):
    resp = make_response(json_data={"is_playing": True, "item": {}})
    with patch.object(client._http, "request", return_value=resp) as mock_req:
        client.get_currently_playing()
    url = mock_req.call_args[0][1]
    assert url.endswith("/me/player/currently-playing")


def test_get_playback_state_hits_correct_endpoint(client):
    resp = make_response(json_data={"is_playing": False})
    with patch.object(client._http, "request", return_value=resp) as mock_req:
        client.get_playback_state()
    url = mock_req.call_args[0][1]
    assert url.endswith("/me/player")


def test_pause_sends_put(client):
    resp = make_response(status_code=204, content=b"")
    resp.is_success = True
    with patch.object(client._http, "request", return_value=resp) as mock_req:
        client.pause()
    method = mock_req.call_args[0][0]
    assert method == "PUT"
    assert mock_req.call_args[0][1].endswith("/me/player/pause")


def test_next_track_sends_post(client):
    resp = make_response(status_code=204, content=b"")
    resp.is_success = True
    with patch.object(client._http, "request", return_value=resp) as mock_req:
        client.next_track()
    assert mock_req.call_args[0][0] == "POST"
    assert mock_req.call_args[0][1].endswith("/me/player/next")


def test_set_volume_sends_correct_param(client):
    resp = make_response(status_code=204, content=b"")
    resp.is_success = True
    with patch.object(client._http, "request", return_value=resp) as mock_req:
        client.set_volume(75)
    params = mock_req.call_args[1]["params"]
    assert params["volume_percent"] == 75


def test_seek_sends_position_ms(client):
    resp = make_response(status_code=204, content=b"")
    resp.is_success = True
    with patch.object(client._http, "request", return_value=resp) as mock_req:
        client.seek(45000)
    params = mock_req.call_args[1]["params"]
    assert params["position_ms"] == 45000


def test_set_shuffle_sends_lowercase_bool(client):
    resp = make_response(status_code=204, content=b"")
    resp.is_success = True
    with patch.object(client._http, "request", return_value=resp) as mock_req:
        client.set_shuffle(True)
    params = mock_req.call_args[1]["params"]
    assert params["state"] == "true"


def test_add_to_queue_sends_uri(client):
    resp = make_response(status_code=204, content=b"")
    resp.is_success = True
    with patch.object(client._http, "request", return_value=resp) as mock_req:
        client.add_to_queue("spotify:track:abc123")
    params = mock_req.call_args[1]["params"]
    assert params["uri"] == "spotify:track:abc123"


# ── Search ────────────────────────────────────────────────────────────────────


def test_search_sends_query_and_types(client):
    resp = make_response(json_data={"tracks": {"items": []}})
    with patch.object(client._http, "request", return_value=resp) as mock_req:
        client.search("Radiohead", types=["track", "album"], limit=5)
    params = mock_req.call_args[1]["params"]
    assert params["q"] == "Radiohead"
    assert "track" in params["type"]
    assert "album" in params["type"]
    assert params["limit"] == 5


def test_search_defaults_to_all_four_types(client):
    resp = make_response(json_data={})
    with patch.object(client._http, "request", return_value=resp) as mock_req:
        client.search("test")
    params = mock_req.call_args[1]["params"]
    for t in ("track", "album", "artist", "playlist"):
        assert t in params["type"]


# ── Tracks ────────────────────────────────────────────────────────────────────


def test_get_track_hits_correct_endpoint(client):
    resp = make_response(json_data={"id": "abc", "name": "Song"})
    with patch.object(client._http, "request", return_value=resp) as mock_req:
        client.get_track("abc")
    assert mock_req.call_args[0][1].endswith("/tracks/abc")


def test_get_track_audio_features_endpoint(client):
    resp = make_response(json_data={"danceability": 0.8})
    with patch.object(client._http, "request", return_value=resp) as mock_req:
        client.get_track_audio_features("abc")
    assert mock_req.call_args[0][1].endswith("/audio-features/abc")


def test_get_recommendations_passes_seeds(client):
    resp = make_response(json_data={"tracks": []})
    with patch.object(client._http, "request", return_value=resp) as mock_req:
        client.get_recommendations(seed_tracks=["id1", "id2"], seed_genres=["rock"])
    params = mock_req.call_args[1]["params"]
    assert params["seed_tracks"] == "id1,id2"
    assert params["seed_genres"] == "rock"


# ── Playlists ─────────────────────────────────────────────────────────────────


def test_get_playlist_tracks_passes_pagination(client):
    resp = make_response(json_data={"items": []})
    with patch.object(client._http, "request", return_value=resp) as mock_req:
        client.get_playlist_tracks("playlist123", limit=25, offset=50)
    params = mock_req.call_args[1]["params"]
    assert params["limit"] == 25
    assert params["offset"] == 50


def test_add_tracks_to_playlist_sends_uris(client):
    resp = make_response(json_data={"snapshot_id": "snap1"})
    with patch.object(client._http, "request", return_value=resp) as mock_req:
        client.add_tracks_to_playlist("pl1", ["spotify:track:a", "spotify:track:b"])
    body = mock_req.call_args[1]["json"]
    assert body["uris"] == ["spotify:track:a", "spotify:track:b"]


def test_remove_tracks_from_playlist_formats_body(client):
    resp = make_response(json_data={"snapshot_id": "snap2"})
    with patch.object(client._http, "request", return_value=resp) as mock_req:
        client.remove_tracks_from_playlist("pl1", ["spotify:track:a"])
    body = mock_req.call_args[1]["json"]
    assert body["tracks"] == [{"uri": "spotify:track:a"}]


# ── Library ───────────────────────────────────────────────────────────────────


def test_save_tracks_sends_ids(client):
    resp = make_response(status_code=204, content=b"")
    resp.is_success = True
    with patch.object(client._http, "request", return_value=resp) as mock_req:
        client.save_tracks(["id1", "id2", "id3"])
    body = mock_req.call_args[1]["json"]
    assert body["ids"] == ["id1", "id2", "id3"]


def test_check_saved_tracks_joins_ids(client):
    resp = make_response(json_data=[True, False])
    with patch.object(client._http, "request", return_value=resp) as mock_req:
        client.check_saved_tracks(["id1", "id2"])
    params = mock_req.call_args[1]["params"]
    assert params["ids"] == "id1,id2"


# ── User ──────────────────────────────────────────────────────────────────────


def test_get_top_tracks_passes_time_range(client):
    resp = make_response(json_data={"items": []})
    with patch.object(client._http, "request", return_value=resp) as mock_req:
        client.get_top_tracks(time_range="short_term", limit=10)
    params = mock_req.call_args[1]["params"]
    assert params["time_range"] == "short_term"
    assert params["limit"] == 10


def test_get_artist_top_tracks_passes_market(client):
    resp = make_response(json_data={"tracks": []})
    with patch.object(client._http, "request", return_value=resp) as mock_req:
        client.get_artist_top_tracks("artist123", market="GB")
    params = mock_req.call_args[1]["params"]
    assert params["market"] == "GB"
