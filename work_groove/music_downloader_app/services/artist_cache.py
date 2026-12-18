from __future__ import annotations

import json
import logging
import re
import threading
import unicodedata
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from music_downloader_app.config import APP_DATA_DIR, ARTIST_CACHE_FILE, DAILY_SEARCH_CACHE_FILE
from music_downloader_app.models import SearchResult

LOGGER = logging.getLogger(__name__)
MAX_CACHED_ARTISTS = 80
MAX_DAILY_SEARCHES = 60


def _norm_key(value: str) -> str:
    text = unicodedata.normalize("NFKD", str(value or ""))
    text = "".join(ch for ch in text if not unicodedata.combining(ch)).casefold()
    text = re.sub(r"[^\w]+", " ", text).replace("_", " ")
    return re.sub(r"\s+", " ", text).strip()


def _serialize_result(result: SearchResult) -> dict:
    return {
        "id": result.id,
        "result_type": result.result_type,
        "title": result.title,
        "subtitle": result.subtitle,
        "description": result.description,
        "metadata_lines": list(result.metadata_lines or []),
        "thumbnail_url": result.thumbnail_url,
        "artist_name": result.artist_name,
        "musicbrainz_id": result.musicbrainz_id,
        "raw_data": dict(result.raw_data or {}),
    }


def _deserialize_result(data: dict) -> SearchResult | None:
    if not isinstance(data, dict):
        return None
    title = str(data.get("title") or "").strip()
    if not title:
        return None
    return SearchResult(
        id=str(data.get("id") or uuid4().hex),
        result_type=str(data.get("result_type") or "Artist"),
        title=title,
        subtitle=str(data.get("subtitle") or ""),
        description=str(data.get("description") or ""),
        metadata_lines=[str(x) for x in (data.get("metadata_lines") or [])],
        thumbnail_url=data.get("thumbnail_url") if isinstance(data.get("thumbnail_url"), str) else None,
        artist_name=data.get("artist_name") if isinstance(data.get("artist_name"), str) else None,
        musicbrainz_id=data.get("musicbrainz_id") if isinstance(data.get("musicbrainz_id"), str) else None,
        raw_data=dict(data.get("raw_data") or {}),
    )


def _release_identity(result: SearchResult) -> str:
    mb_id = str(result.musicbrainz_id or "").strip()
    if mb_id:
        return f"id:{mb_id}"
    return f"title:{_norm_key(result.title)}"


class ArtistCacheService:
    """Persist remembered downloaded artists and cache their albums, singles, and album tracks.

    When reopening a cached artist, Groove displays the cached catalog immediately
    and only checks in the background for newly added releases.
    """

    def __init__(self, cache_file: Path = ARTIST_CACHE_FILE) -> None:
        self.cache_file = cache_file
        self._lock = threading.Lock()
        self._data: dict[str, dict] = self._load()

    def _load(self) -> dict[str, dict]:
        if not self.cache_file.exists():
            return {}
        try:
            raw = json.loads(self.cache_file.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                return {str(k): v for k, v in raw.items() if isinstance(v, dict)}
        except Exception as exc:
            LOGGER.warning("Failed to load artist cache: %s", exc)
        return {}

    def _save_unlocked(self) -> None:
        try:
            APP_DATA_DIR.mkdir(parents=True, exist_ok=True)
            self.cache_file.parent.mkdir(parents=True, exist_ok=True)
            # Prune oldest non-downloaded entries first if cache grows large
            if len(self._data) > MAX_CACHED_ARTISTS:
                ordered = sorted(
                    self._data.items(),
                    key=lambda kv: (
                        1 if kv[1].get("favorite") else 0,
                        1 if kv[1].get("downloaded") else 0,
                        str(kv[1].get("last_downloaded_at") or ""),
                        str(kv[1].get("last_checked_at") or ""),
                    ),
                    reverse=True,
                )
                self._data = dict(ordered[:MAX_CACHED_ARTISTS])
            self.cache_file.write_text(
                json.dumps(self._data, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
        except Exception as exc:
            LOGGER.warning("Failed to save artist cache: %s", exc)

    def _artist_key(self, artist_name: str, musicbrainz_id: str | None = None) -> str:
        norm = _norm_key(artist_name)
        if norm:
            return norm
        return str(musicbrainz_id or "").strip().lower()

    def remember_downloaded_artist(
        self,
        artist_name: str,
        *,
        artist_result: SearchResult | None = None,
        thumbnail_url: str | None = None,
        musicbrainz_id: str | None = None,
    ) -> None:
        """Mark an artist as downloaded so they appear in 'Your Artists' for instant access."""
        clean_name = str(artist_name or "").strip()
        if not clean_name:
            return
        key = self._artist_key(clean_name, musicbrainz_id)
        if not key:
            return

        now = datetime.now().strftime("%Y-%m-%d %H:%M")
        with self._lock:
            entry = self._data.get(key) or {}
            if artist_result is not None and artist_result.result_type == "Artist":
                entry["artist"] = _serialize_result(artist_result)
            elif "artist" not in entry:
                stub = SearchResult(
                    id=uuid4().hex,
                    result_type="Artist",
                    title=clean_name,
                    subtitle="Saved artist",
                    description="",
                    metadata_lines=[],
                    thumbnail_url=thumbnail_url,
                    artist_name=clean_name,
                    musicbrainz_id=musicbrainz_id,
                    raw_data={"id": musicbrainz_id, "name": clean_name, "_media_format": "mp3"} if musicbrainz_id else {"name": clean_name, "_media_format": "mp3"},
                )
                entry["artist"] = _serialize_result(stub)
            else:
                # Enrich existing artist stub if thumbnail or id was missing
                art = entry["artist"]
                if thumbnail_url and not art.get("thumbnail_url"):
                    art["thumbnail_url"] = thumbnail_url
                if musicbrainz_id and not art.get("musicbrainz_id"):
                    art["musicbrainz_id"] = musicbrainz_id
                    art.setdefault("raw_data", {})["id"] = musicbrainz_id

            entry["downloaded"] = True
            entry["downloaded_count"] = int(entry.get("downloaded_count") or 0) + 1
            entry["last_downloaded_at"] = now
            self._data[key] = entry
            self._save_unlocked()

    def is_favorite(self, artist_name: str, musicbrainz_id: str | None = None) -> bool:
        key = self._artist_key(artist_name, musicbrainz_id)
        if not key:
            return False
        with self._lock:
            entry = self._data.get(key)
            return bool(entry and entry.get("favorite"))

    def toggle_favorite(self, artist: SearchResult) -> bool:
        """Toggle favorite status for an artist and return the new favorite state."""
        clean_name = str(artist.artist_name or artist.title or "").strip()
        key = self._artist_key(clean_name, artist.musicbrainz_id)
        if not key:
            return False
        now = datetime.now().strftime("%Y-%m-%d %H:%M")
        with self._lock:
            entry = self._data.get(key) or {}
            new_state = not bool(entry.get("favorite"))
            if "artist" not in entry or artist.musicbrainz_id:
                entry["artist"] = _serialize_result(artist)
            entry["favorite"] = new_state
            if new_state:
                entry["favorited_at"] = now
            self._data[key] = entry
            self._save_unlocked()
            return new_state

    def get_remembered_artists(self, limit: int = 16) -> list[SearchResult]:
        """Return favorited and downloaded artists, favorites first."""
        with self._lock:
            items = [
                entry for entry in self._data.values()
                if (entry.get("favorite") or entry.get("downloaded")) and isinstance(entry.get("artist"), dict)
            ]
        items.sort(
            key=lambda e: (
                1 if e.get("favorite") else 0,
                str(e.get("favorited_at") or ""),
                str(e.get("last_downloaded_at") or ""),
                int(e.get("downloaded_count") or 0),
            ),
            reverse=True,
        )
        results: list[SearchResult] = []
        for entry in items[:limit]:
            art = _deserialize_result(entry["artist"])
            if art is not None:
                art.raw_data["_is_favorite"] = bool(entry.get("favorite"))
                results.append(art)
        return results

    def get_artists_for_update_check(self, limit: int = 24) -> list[SearchResult]:
        """Return all favorited and downloaded artists to check for new releases."""
        return self.get_remembered_artists(limit=limit)

    def get_cached_catalog(self, artist: SearchResult) -> tuple[SearchResult | None, list[SearchResult], list[SearchResult]] | None:
        """Return (cached_artist, albums, singles) if this artist has a cached catalog."""
        key = self._artist_key(artist.artist_name or artist.title, artist.musicbrainz_id)
        if not key:
            return None
        with self._lock:
            entry = self._data.get(key)
            if not entry:
                return None
            raw_albums = entry.get("albums")
            raw_singles = entry.get("singles")
            if not isinstance(raw_albums, list) and not isinstance(raw_singles, list):
                return None
            cached_art = _deserialize_result(entry.get("artist")) if isinstance(entry.get("artist"), dict) else None
            albums = [r for r in (_deserialize_result(x) for x in (raw_albums or [])) if r is not None]
            singles = [r for r in (_deserialize_result(x) for x in (raw_singles or [])) if r is not None]
            if not albums and not singles:
                return None
            return cached_art, albums, singles

    def save_catalog_diff(
        self,
        artist: SearchResult,
        albums: list[SearchResult],
        singles: list[SearchResult],
    ) -> tuple[list[SearchResult], list[SearchResult]]:
        """Save artist catalog to cache and return (new_albums, new_singles) discovered."""
        key = self._artist_key(artist.artist_name or artist.title, artist.musicbrainz_id)
        if not key:
            return [], []
        now = datetime.now().strftime("%Y-%m-%d %H:%M")

        with self._lock:
            entry = self._data.get(key) or {}
            old_albums = [r for r in (_deserialize_result(x) for x in (entry.get("albums") or [])) if r is not None]
            old_singles = [r for r in (_deserialize_result(x) for x in (entry.get("singles") or [])) if r is not None]

            old_album_ids = {_release_identity(r) for r in old_albums}
            old_single_ids = {_release_identity(r) for r in old_singles}

            new_albums = [r for r in albums if _release_identity(r) not in old_album_ids] if old_albums else []
            new_singles = [r for r in singles if _release_identity(r) not in old_single_ids] if old_singles else []

            entry["artist"] = _serialize_result(artist)
            entry["albums"] = [_serialize_result(r) for r in albums]
            entry["singles"] = [_serialize_result(r) for r in singles]
            entry["last_checked_at"] = now
            self._data[key] = entry
            self._save_unlocked()
            return new_albums, new_singles

    def save_catalog(
        self,
        artist: SearchResult,
        albums: list[SearchResult],
        singles: list[SearchResult],
    ) -> tuple[int, int]:
        """Save artist catalog to cache and return (new_albums_count, new_singles_count)."""
        new_albums, new_singles = self.save_catalog_diff(artist, albums, singles)
        return len(new_albums), len(new_singles)

    def get_cached_album_tracks(self, artist_name: str, album_id: str) -> list[SearchResult] | None:
        if not album_id:
            return None
        key = self._artist_key(artist_name)
        if not key:
            return None
        with self._lock:
            entry = self._data.get(key)
            if not entry:
                return None
            tracks_map = entry.get("album_tracks")
            if not isinstance(tracks_map, dict):
                return None
            raw_tracks = tracks_map.get(album_id)
            if not isinstance(raw_tracks, list) or not raw_tracks:
                return None
            tracks = [r for r in (_deserialize_result(x) for x in raw_tracks) if r is not None]
            return tracks or None

    def save_album_tracks(self, artist_name: str, album_id: str, tracks: list[SearchResult]) -> None:
        if not album_id or not tracks:
            return
        key = self._artist_key(artist_name)
        if not key:
            return
        with self._lock:
            entry = self._data.get(key) or {}
            tracks_map = entry.get("album_tracks")
            if not isinstance(tracks_map, dict):
                tracks_map = {}
            tracks_map[album_id] = [_serialize_result(t) for t in tracks]
            entry["album_tracks"] = tracks_map
            self._data[key] = entry
            self._save_unlocked()


class DailySearchCache:
    """Persist music and video search results for the current day only.

    Repeating a search on the same day returns instantly from disk/memory cache.
    Entries from previous days are automatically discarded.
    """

    def __init__(self, cache_file: Path = DAILY_SEARCH_CACHE_FILE) -> None:
        self.cache_file = cache_file
        self._lock = threading.Lock()
        self._date = self._today()
        self._entries: dict[str, list[dict]] = {}
        self._load()

    @staticmethod
    def _today() -> str:
        return datetime.now().strftime("%Y-%m-%d")

    def _ensure_today_unlocked(self) -> None:
        today = self._today()
        if self._date != today:
            self._date = today
            self._entries = {}

    def _load(self) -> None:
        if not self.cache_file.exists():
            return
        try:
            raw = json.loads(self.cache_file.read_text(encoding="utf-8"))
            if isinstance(raw, dict) and raw.get("date") == self._today():
                entries = raw.get("entries")
                if isinstance(entries, dict):
                    self._entries = {str(k): list(v) for k, v in entries.items() if isinstance(v, list)}
        except Exception as exc:
            LOGGER.warning("Failed to load daily search cache: %s", exc)

    def _save_unlocked(self) -> None:
        try:
            APP_DATA_DIR.mkdir(parents=True, exist_ok=True)
            self.cache_file.parent.mkdir(parents=True, exist_ok=True)
            if len(self._entries) > MAX_DAILY_SEARCHES:
                keys = list(self._entries.keys())[-MAX_DAILY_SEARCHES:]
                self._entries = {k: self._entries[k] for k in keys}
            payload = {"date": self._date, "entries": self._entries}
            self.cache_file.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        except Exception as exc:
            LOGGER.warning("Failed to save daily search cache: %s", exc)

    @staticmethod
    def _make_key(namespace: str, *parts: str) -> str:
        norm_parts = [_norm_key(p) if namespace != "video_url" else str(p or "").strip().lower() for p in parts]
        return f"{namespace}|" + "|".join(norm_parts)

    def get(self, namespace: str, *parts: str) -> list[SearchResult] | None:
        key = self._make_key(namespace, *parts)
        with self._lock:
            self._ensure_today_unlocked()
            raw_list = self._entries.get(key)
            if not raw_list:
                return None
            results = [r for r in (_deserialize_result(item) for item in raw_list) if r is not None]
            return results or None

    def put(self, namespace: str, results: list[SearchResult], *parts: str) -> None:
        if not results:
            return
        key = self._make_key(namespace, *parts)
        with self._lock:
            self._ensure_today_unlocked()
            self._entries[key] = [_serialize_result(r) for r in results]
            self._save_unlocked()
