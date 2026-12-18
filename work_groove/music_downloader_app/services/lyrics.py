from __future__ import annotations

import logging
import threading

import requests

from music_downloader_app.config import USER_AGENT

LOGGER = logging.getLogger(__name__)


class LyricsService:
    """Fetch plain or synced lyrics from LRCLIB (free, no API key required)."""

    def __init__(self) -> None:
        self._thread_local = threading.local()
        self._lock = threading.Lock()
        self._cache: dict[tuple[str, str, str], str | None] = {}

    def _get_session(self) -> requests.Session:
        sess = getattr(self._thread_local, "session", None)
        if sess is None:
            sess = requests.Session()
            sess.headers.update({"User-Agent": USER_AGENT})
            self._thread_local.session = sess
        return sess

    def fetch_lyrics(
        self,
        *,
        artist_name: str,
        track_title: str,
        album_title: str | None = None,
        duration_seconds: int | None = None,
    ) -> str | None:
        """Return lyrics text (preferring plain lyrics, falling back to synced) or None."""
        artist = str(artist_name or "").strip()
        title = str(track_title or "").strip()
        album = str(album_title or "").strip()
        if not artist or not title:
            return None

        key = (artist.casefold(), title.casefold(), album.casefold())
        with self._lock:
            if key in self._cache:
                return self._cache[key]

        lyrics: str | None = None
        session = self._get_session()

        # Primary: exact lookup via /api/get
        params: dict[str, object] = {
            "artist_name": artist,
            "track_name": title,
        }
        if album:
            params["album_name"] = album
        if duration_seconds and duration_seconds > 0:
            params["duration"] = int(duration_seconds)

        try:
            resp = session.get("https://lrclib.net/api/get", params=params, timeout=5)
            if resp.status_code == 200:
                data = resp.json()
                if isinstance(data, dict):
                    lyrics = (data.get("plainLyrics") or data.get("syncedLyrics") or "").strip() or None
        except Exception as exc:
            LOGGER.debug("LRCLIB exact lookup failed for %s - %s: %s", artist, title, exc)

        # Fallback: /api/search if exact lookup missed
        if not lyrics:
            try:
                resp = session.get(
                    "https://lrclib.net/api/search",
                    params={"artist_name": artist, "track_name": title},
                    timeout=5,
                )
                if resp.status_code == 200:
                    items = resp.json()
                    if isinstance(items, list):
                        for item in items:
                            if not isinstance(item, dict):
                                continue
                            candidate = (item.get("plainLyrics") or item.get("syncedLyrics") or "").strip()
                            if candidate:
                                lyrics = candidate
                                break
            except Exception as exc:
                LOGGER.debug("LRCLIB search fallback failed for %s - %s: %s", artist, title, exc)

        with self._lock:
            self._cache[key] = lyrics
        return lyrics
