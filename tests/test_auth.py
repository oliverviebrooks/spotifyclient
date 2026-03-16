import base64
import hashlib
import json
import stat
import time
import urllib.parse
from unittest.mock import MagicMock, patch

import pytest

from spotify_client.auth import DEFAULT_SCOPES, SpotifyAuth, SpotifyAuthError


@pytest.fixture
def auth(tmp_path):
    return SpotifyAuth(
        client_id="test_client_id",
        client_secret="test_client_secret",
        token_path=str(tmp_path / "tokens.json"),
    )


@pytest.fixture
def valid_tokens():
    return {
        "access_token": "access_abc123",
        "refresh_token": "refresh_xyz789",
        "expires_at": time.time() + 3600,
        "expires_in": 3600,
        "token_type": "Bearer",
    }


# ── PKCE ─────────────────────────────────────────────────────────────────────


def test_pkce_verifier_is_valid_base64url(auth):
    verifier, _ = auth._generate_pkce()
    # Should decode without error and contain no padding
    assert "=" not in verifier
    base64.urlsafe_b64decode(verifier + "==")  # pad back for decode check


def test_pkce_challenge_is_sha256_of_verifier(auth):
    verifier, challenge = auth._generate_pkce()
    expected = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
        .rstrip(b"=")
        .decode()
    )
    assert challenge == expected


def test_pkce_verifier_and_challenge_differ(auth):
    verifier, challenge = auth._generate_pkce()
    assert verifier != challenge


# ── get_auth_url ──────────────────────────────────────────────────────────────


def test_get_auth_url_contains_required_params(auth):
    url = auth.get_auth_url()
    parsed = urllib.parse.urlparse(url)
    params = urllib.parse.parse_qs(parsed.query)

    assert params["response_type"] == ["code"]
    assert params["client_id"] == ["test_client_id"]
    assert params["code_challenge_method"] == ["S256"]
    assert "code_challenge" in params
    assert "state" in params
    assert "scope" in params


def test_get_auth_url_includes_default_scopes(auth):
    url = auth.get_auth_url()
    params = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
    scopes_in_url = set(params["scope"][0].split())
    assert scopes_in_url == set(DEFAULT_SCOPES)


def test_get_auth_url_custom_scopes(auth):
    url = auth.get_auth_url(scopes=["user-read-private", "playlist-read-private"])
    params = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
    assert set(params["scope"][0].split()) == {"user-read-private", "playlist-read-private"}


def test_get_auth_url_sets_state_on_instance(auth):
    assert auth._state is None
    auth.get_auth_url()
    assert auth._state is not None


# ── Token save / load ─────────────────────────────────────────────────────────


def test_save_tokens_writes_json(auth, valid_tokens):
    auth._save_tokens(valid_tokens)
    data = json.loads(auth.token_path.read_text())
    assert data["access_token"] == "access_abc123"
    assert data["refresh_token"] == "refresh_xyz789"


def test_save_tokens_sets_restrictive_permissions(auth, valid_tokens):
    auth._save_tokens(valid_tokens)
    mode = stat.S_IMODE(auth.token_path.stat().st_mode)
    assert mode == 0o600


def test_load_tokens_reads_saved_file(auth, valid_tokens):
    auth._save_tokens(valid_tokens)
    auth._tokens = None  # reset in-memory copy
    auth._load_tokens()
    assert auth._tokens["access_token"] == "access_abc123"


def test_load_tokens_does_nothing_when_file_missing(auth):
    auth._load_tokens()  # file doesn't exist
    assert auth._tokens is None


# ── get_access_token ──────────────────────────────────────────────────────────


def test_get_access_token_returns_token_when_fresh(auth, valid_tokens):
    auth._save_tokens(valid_tokens)
    token = auth.get_access_token()
    assert token == "access_abc123"


def test_get_access_token_raises_when_not_authenticated(auth):
    with pytest.raises(SpotifyAuthError, match="Not authenticated"):
        auth.get_access_token()


def test_get_access_token_refreshes_when_expired(auth, valid_tokens):
    expired = {**valid_tokens, "expires_at": time.time() - 1}
    auth._save_tokens(expired)

    refreshed = {**valid_tokens, "access_token": "new_access_token"}

    with patch.object(auth, "refresh_token", return_value=refreshed) as mock_refresh:
        auth._tokens = {**auth._tokens, "access_token": "new_access_token"}
        token = auth.get_access_token()

    mock_refresh.assert_called_once()


def test_get_access_token_refreshes_when_within_60s_of_expiry(auth, valid_tokens):
    almost_expired = {**valid_tokens, "expires_at": time.time() + 30}
    auth._save_tokens(almost_expired)

    with patch.object(auth, "refresh_token") as mock_refresh:
        auth._tokens["access_token"] = "refreshed_token"
        auth.get_access_token()

    mock_refresh.assert_called_once()


# ── refresh_token ─────────────────────────────────────────────────────────────


def test_refresh_token_raises_without_refresh_token(auth):
    with pytest.raises(SpotifyAuthError, match="No refresh token"):
        auth.refresh_token()


def test_refresh_token_saves_new_tokens(auth, valid_tokens):
    auth._save_tokens(valid_tokens)

    mock_response = MagicMock()
    mock_response.json.return_value = {
        "access_token": "brand_new_token",
        "refresh_token": "brand_new_refresh",
        "expires_in": 3600,
        "token_type": "Bearer",
    }
    mock_response.raise_for_status = MagicMock()

    with patch("httpx.post", return_value=mock_response):
        auth.refresh_token()

    assert auth._tokens["access_token"] == "brand_new_token"
    assert auth._tokens["refresh_token"] == "brand_new_refresh"
    assert "expires_at" in auth._tokens


def test_refresh_token_preserves_old_refresh_token_when_not_returned(auth, valid_tokens):
    """Spotify doesn't always return a new refresh_token — keep the old one."""
    auth._save_tokens(valid_tokens)

    mock_response = MagicMock()
    mock_response.json.return_value = {
        "access_token": "new_access",
        "expires_in": 3600,
        "token_type": "Bearer",
        # no refresh_token in response
    }
    mock_response.raise_for_status = MagicMock()

    with patch("httpx.post", return_value=mock_response):
        auth.refresh_token()

    assert auth._tokens["refresh_token"] == "refresh_xyz789"


# ── is_authenticated ──────────────────────────────────────────────────────────


def test_is_authenticated_true_when_tokens_present(auth, valid_tokens):
    auth._save_tokens(valid_tokens)
    assert auth.is_authenticated() is True


def test_is_authenticated_false_when_no_file(auth):
    assert auth.is_authenticated() is False


def test_is_authenticated_false_when_no_refresh_token(auth, valid_tokens):
    no_refresh = {k: v for k, v in valid_tokens.items() if k != "refresh_token"}
    auth._save_tokens(no_refresh)
    auth._tokens = None
    assert auth.is_authenticated() is False
