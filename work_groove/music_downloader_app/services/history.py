from __future__ import annotations

import json
import logging
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from music_downloader_app.config import APP_DATA_DIR, HISTORY_FILE, RECENT_SEARCHES_FILE
from music_downloader_app.models import DownloadQueueItem, HistoryEntry, RecentSearch

LOGGER = logging.getLogger(__name__)

MAX_HISTORY_ENTRIES = 250
MAX_RECENT_SEARCHES = 12


class HistoryService:
    """Persist completed download history and recent searches locally.

    Removing entries from history only updates the JSON metadata store and
    never deletes downloaded media files on disk.
    """

    def __init__(
        self,
        history_file: Path = HISTORY_FILE,
        recent_searches_file: Path = RECENT_SEARCHES_FILE,
    ) -> None:
        self.history_file = history_file
        self.recent_searches_file = recent_searches_file

    def load_history(self) -> list[HistoryEntry]:
        if not self.history_file.exists():
            return []
        try:
            raw = json.loads(self.history_file.read_text(encoding="utf-8"))
            if not isinstance(raw, list):
                return []
            entries: list[HistoryEntry] = []
            for item in raw:
                if not isinstance(item, dict):
                    continue
                fmt = item.get("media_format", "mp3")
                if fmt not in {"mp3", "mp4"}:
                    fmt = "mp3"
                entries.append(
                    HistoryEntry(
                        id=str(item.get("id") or uuid4().hex),
                        title=str(item.get("title") or "Unknown"),
                        artist_or_channel=str(item.get("artist_or_channel") or ""),
                        media_format=fmt,
                        completed_at=str(item.get("completed_at") or ""),
                        output_paths=[str(p) for p in (item.get("output_paths") or []) if p],
                        destination_folder=str(item.get("destination_folder") or ""),
                        thumbnail_url=item.get("thumbnail_url") if isinstance(item.get("thumbnail_url"), str) else None,
                        result_type=str(item.get("result_type") or "Song"),
                    )
                )
            return entries
        except Exception as exc:
            LOGGER.warning("Failed to load download history: %s", exc)
            return []

    def _save_history(self, entries: list[HistoryEntry]) -> None:
        try:
            APP_DATA_DIR.mkdir(parents=True, exist_ok=True)
            self.history_file.parent.mkdir(parents=True, exist_ok=True)
            payload = [asdict(entry) for entry in entries[:MAX_HISTORY_ENTRIES]]
            self.history_file.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        except Exception as exc:
            LOGGER.warning("Failed to save download history: %s", exc)

    def record_completed_item(self, item: DownloadQueueItem) -> HistoryEntry:
        """Record a completed DownloadQueueItem if not already recorded."""
        entries = self.load_history()
        for existing in entries:
            if existing.id == item.id:
                return existing

        media_format = "mp4" if item.source.result_type == "Video" or item.source.raw_data.get("_media_format") == "mp4" else "mp3"
        entry = HistoryEntry(
            id=item.id,
            title=item.source.title or "Unknown",
            artist_or_channel=item.source.artist_name or item.source.subtitle or "",
            media_format=media_format,
            completed_at=datetime.now().strftime("%Y-%m-%d %H:%M"),
            output_paths=[str(path) for path in (item.output_paths or [])],
            destination_folder=str(item.destination_folder),
            thumbnail_url=item.source.thumbnail_url,
            result_type=item.source.result_type,
        )
        entries.insert(0, entry)
        self._save_history(entries)
        return entry

    def remove_entry(self, entry_id: str) -> list[HistoryEntry]:
        """Remove a history entry from metadata only (never deletes media files)."""
        entries = [entry for entry in self.load_history() if entry.id != entry_id]
        self._save_history(entries)
        return entries

    def clear_history(self) -> None:
        """Clear all stored history metadata without touching downloaded files."""
        self._save_history([])

    def load_recent_searches(self) -> list[RecentSearch]:
        if not self.recent_searches_file.exists():
            return []
        try:
            raw = json.loads(self.recent_searches_file.read_text(encoding="utf-8"))
            if not isinstance(raw, list):
                return []
            items: list[RecentSearch] = []
            for item in raw:
                if not isinstance(item, dict):
                    continue
                mode = str(item.get("mode") or "artist")
                if mode not in {"artist", "album", "song", "video"}:
                    continue
                items.append(
                    RecentSearch(
                        mode=mode,
                        artist=str(item.get("artist") or ""),
                        album=str(item.get("album") or ""),
                        song=str(item.get("song") or ""),
                        query=str(item.get("query") or ""),
                        timestamp=str(item.get("timestamp") or ""),
                        label=str(item.get("label") or ""),
                    )
                )
            return items
        except Exception as exc:
            LOGGER.warning("Failed to load recent searches: %s", exc)
            return []

    def record_search(
        self,
        *,
        mode: str,
        artist: str = "",
        album: str = "",
        song: str = "",
        query: str = "",
    ) -> list[RecentSearch]:
        if mode == "video":
            label = query.strip()
        elif mode == "artist":
            label = artist.strip()
        elif mode == "album":
            label = f"{artist.strip()} — {album.strip()}".strip(" —")
        else:
            label = f"{artist.strip()} — {song.strip()}".strip(" —")

        if not label:
            return self.load_recent_searches()

        items = self.load_recent_searches()
        dedup_key = (mode, artist.strip().lower(), album.strip().lower(), song.strip().lower(), query.strip().lower())
        filtered = [
            it for it in items
            if (it.mode, it.artist.strip().lower(), it.album.strip().lower(), it.song.strip().lower(), it.query.strip().lower()) != dedup_key
        ]
        filtered.insert(
            0,
            RecentSearch(
                mode=mode,
                artist=artist.strip(),
                album=album.strip(),
                song=song.strip(),
                query=query.strip(),
                timestamp=datetime.now().strftime("%Y-%m-%d %H:%M"),
                label=label,
            ),
        )
        filtered = filtered[:MAX_RECENT_SEARCHES]
        try:
            APP_DATA_DIR.mkdir(parents=True, exist_ok=True)
            self.recent_searches_file.parent.mkdir(parents=True, exist_ok=True)
            self.recent_searches_file.write_text(
                json.dumps([asdict(it) for it in filtered], indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
        except Exception as exc:
            LOGGER.warning("Failed to save recent searches: %s", exc)
        return filtered
