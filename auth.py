"""
Spotify OAuth2 Authorization Code + PKCE flow with automatic token refresh.

Usage:
    auth = SpotifyAuth(client_id="...", client_secret="...")
    auth.authenticate()          # opens browser, saves tokens to ~/.spotify_tokens.json
    token = auth.get_access_token()  # auto-refreshes when needed
"""

import base64
import hashlib
import json
import secrets
import time
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from threading import Thread
from typing import Optional

import httpx

SPOTIFY_AUTH_URL = "https://accounts.spotify.com/authorize"
SPOTIFY_TOKEN_URL = "https://accounts.spotify.com/api/token"

DEFAULT_SCOPES = [
    "user-read-playback-state",
    "user-modify-playback-state",
    "user-read-currently-playing",
    "playlist-read-private",
    "playlist-read-collaborative",
    "playlist-modify-public",
    "playlist-modify-private",
    "user-library-read",
    "user-library-modify",
    "user-read-recently-played",
    "user-top-read",
    "user-read-private",
    "user-read-email",
    "user-follow-read",
    "user-follow-modify",
]


class SpotifyAuthError(Exception):
    pass


class SpotifyAuth:
    def __init__(
        self,
        client_id: str,
        client_secret: str,
        redirect_uri: str = "http://127.0.0.1:8888/callback",
        token_path: Optional[str] = None,
    ):
        self.client_id = client_id
        self.client_secret = client_secret
        self.redirect_uri = redirect_uri
        self.token_path = Path(token_path or Path.home() / ".spotify_tokens.json")
        self._tokens: Optional[dict] = None
        self._code_verifier: Optional[str] = None
        self._state: Optional[str] = None

    def _load_tokens(self) -> None:
        if self.token_path.exists():
            with open(self.token_path) as f:
                self._tokens = json.load(f)

    def _save_tokens(self, tokens: dict) -> None:
        self._tokens = tokens
        self.token_path.write_text(json.dumps(tokens, indent=2))
        self.token_path.chmod(0o600)

    def _generate_pkce(self) -> tuple[str, str]:
        code_verifier = (
            base64.urlsafe_b64encode(secrets.token_bytes(32)).rstrip(b"=").decode()
        )
        code_challenge = (
            base64.urlsafe_b64encode(
                hashlib.sha256(code_verifier.encode()).digest()
            )
            .rstrip(b"=")
            .decode()
        )
        return code_verifier, code_challenge

    def get_auth_url(self, scopes: Optional[list[str]] = None) -> str:
        scopes = scopes or DEFAULT_SCOPES
        self._code_verifier, code_challenge = self._generate_pkce()
        self._state = secrets.token_urlsafe(16)

        params = {
            "response_type": "code",
            "client_id": self.client_id,
            "scope": " ".join(scopes),
            "redirect_uri": self.redirect_uri,
            "state": self._state,
            "code_challenge_method": "S256",
            "code_challenge": code_challenge,
        }
        return f"{SPOTIFY_AUTH_URL}?{urllib.parse.urlencode(params)}"

    def exchange_code(self, code: str) -> dict:
        response = httpx.post(
            SPOTIFY_TOKEN_URL,
            data={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": self.redirect_uri,
                "client_id": self.client_id,
                "code_verifier": self._code_verifier,
            },
        )
        response.raise_for_status()
        tokens = response.json()
        tokens["expires_at"] = time.time() + tokens["expires_in"]
        self._save_tokens(tokens)
        return tokens

    def refresh_token(self) -> dict:
        if not self._tokens or "refresh_token" not in self._tokens:
            raise SpotifyAuthError("No refresh token. Run authenticate() first.")

        response = httpx.post(
            SPOTIFY_TOKEN_URL,
            data={
                "grant_type": "refresh_token",
                "refresh_token": self._tokens["refresh_token"],
                "client_id": self.client_id,
            },
        )
        response.raise_for_status()
        new_tokens = response.json()
        new_tokens["expires_at"] = time.time() + new_tokens["expires_in"]
        # Spotify doesn't always return a new refresh_token; keep the old one
        if "refresh_token" not in new_tokens:
            new_tokens["refresh_token"] = self._tokens["refresh_token"]
        self._save_tokens(new_tokens)
        return new_tokens

    def get_access_token(self) -> str:
        if not self._tokens:
            self._load_tokens()

        if not self._tokens:
            raise SpotifyAuthError(
                "Not authenticated. Run `spotify-auth` or call authenticate() first."
            )

        # Refresh 60 seconds before expiry
        if time.time() >= self._tokens.get("expires_at", 0) - 60:
            self.refresh_token()

        return self._tokens["access_token"]

    def authenticate(self, scopes: Optional[list[str]] = None) -> None:
        """
        Full OAuth2 PKCE flow. Starts a temporary local HTTP server to receive
        the callback, opens the browser, and saves tokens to disk.
        """
        auth_url = self.get_auth_url(scopes)
        code_holder: dict = {}
        expected_state = self._state

        class CallbackHandler(BaseHTTPRequestHandler):
            def do_GET(self):
                parsed = urllib.parse.urlparse(self.path)
                params = urllib.parse.parse_qs(parsed.query)

                if params.get("state", [None])[0] != expected_state:
                    self.send_response(400)
                    self.end_headers()
                    self.wfile.write(b"State mismatch - possible CSRF. Try again.")
                    return

                if "error" in params:
                    code_holder["error"] = params["error"][0]
                elif "code" in params:
                    code_holder["code"] = params["code"][0]

                self.send_response(200)
                self.end_headers()
                self.wfile.write(
                    b"<h2>Spotify authentication successful!</h2>"
                    b"<p>You can close this tab.</p>"
                )

            def log_message(self, format, *args):
                pass  # suppress access logs

        port = int(self.redirect_uri.rsplit(":", 1)[-1].split("/")[0])
        server = HTTPServer(("127.0.0.1", port), CallbackHandler)
        thread = Thread(target=server.handle_request, daemon=True)
        thread.start()

        print(f"Opening Spotify login in your browser...")
        print(f"URL: {auth_url}\n")
        webbrowser.open(auth_url)

        thread.join(timeout=120)
        server.server_close()

        if "error" in code_holder:
            raise SpotifyAuthError(f"Spotify auth error: {code_holder['error']}")
        if "code" not in code_holder:
            raise SpotifyAuthError("Authentication timed out (120s).")

        self.exchange_code(code_holder["code"])
        print(f"Tokens saved to {self.token_path}")

    def is_authenticated(self) -> bool:
        if not self._tokens:
            self._load_tokens()
        return bool(self._tokens and "refresh_token" in self._tokens)
