from .auth import SpotifyAuth, SpotifyAuthError, DEFAULT_SCOPES
from .client import SpotifyClient, SpotifyAPIError

__all__ = [
    "SpotifyAuth",
    "SpotifyAuthError",
    "SpotifyClient",
    "SpotifyAPIError",
    "DEFAULT_SCOPES",
]
