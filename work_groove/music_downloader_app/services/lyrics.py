from __future__ import annotations

import logging
import re
import threading
from pathlib import Path

import requests

from music_downloader_app.config import USER_AGENT

LOGGER = logging.getLogger(__name__)


class LyricsService:
    """Fetch plain or synced lyrics from LRCLIB (free, no API key required)."""

    def __init__(self) -> None:
        self._thread_local = threading.local()
        self._lock = threading.Lock()
        self._cache: dict[tuple[str, str, str], tuple[str | None, str | None]] = {}

    def _get_session(self) -> requests.Session:
        sess = getattr(self._thread_local, "session", None)
        if sess is None:
            sess = requests.Session()
            sess.headers.update({"User-Agent": USER_AGENT})
            self._thread_local.session = sess
        return sess

    def fetch_lyrics_bundle(
        self,
        *,
        artist_name: str,
        track_title: str,
        album_title: str | None = None,
        duration_seconds: int | None = None,
    ) -> tuple[str | None, str | None]:
        """Return (plain_or_fallback_lyrics, synced_lrc_lyrics) from LRCLIB."""
        artist = str(artist_name or "").strip()
        title = str(track_title or "").strip()
        album = str(album_title or "").strip()
        if not artist or not title:
            return None, None

        key = (artist.casefold(), title.casefold(), album.casefold())
        with self._lock:
            if key in self._cache:
                return self._cache[key]

        plain: str | None = None
        synced: str | None = None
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
                    plain = (data.get("plainLyrics") or "").strip() or None
                    synced = (data.get("syncedLyrics") or "").strip() or None
        except Exception as exc:
            LOGGER.debug("LRCLIB exact lookup failed for %s - %s: %s", artist, title, exc)

        # Fallback: /api/search if exact lookup missed
        if not plain and not synced:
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
                            cand_plain = (item.get("plainLyrics") or "").strip() or None
                            cand_synced = (item.get("syncedLyrics") or "").strip() or None
                            if cand_synced or cand_plain:
                                plain = cand_plain
                                synced = cand_synced
                                break
            except Exception as exc:
                LOGGER.debug("LRCLIB search fallback failed for %s - %s: %s", artist, title, exc)

        result = (plain or synced, synced)
        with self._lock:
            self._cache[key] = result
        return result

    def fetch_lyrics(
        self,
        *,
        artist_name: str,
        track_title: str,
        album_title: str | None = None,
        duration_seconds: int | None = None,
    ) -> str | None:
        """Return lyrics text (preferring plain lyrics, falling back to synced) or None."""
        plain, _synced = self.fetch_lyrics_bundle(
            artist_name=artist_name,
            track_title=track_title,
            album_title=album_title,
            duration_seconds=duration_seconds,
        )
        return plain

    _LRC_TIMESTAMP_RE = re.compile(r"\[(\d{1,3}):(\d{2})(?:[.:](\d{1,3}))?\]")

    @classmethod
    def lrc_to_srt(cls, synced_lyrics: str, default_last_duration_ms: int = 5000) -> str | None:
        """Convert LRC-formatted synced lyrics into SubRip (.srt) text for VLC."""
        raw = str(synced_lyrics or "").strip()
        if not raw:
            return None

        events: list[tuple[int, str]] = []
        for line in raw.splitlines():
            matches = list(cls._LRC_TIMESTAMP_RE.finditer(line))
            if not matches:
                continue
            lyric_text = cls._LRC_TIMESTAMP_RE.sub("", line).strip()
            for match in matches:
                minutes = int(match.group(1))
                seconds = int(match.group(2))
                frac = match.group(3) or "0"
                if len(frac) == 1:
                    millis = int(frac) * 100
                elif len(frac) == 2:
                    millis = int(frac) * 10
                else:
                    millis = int(frac[:3])
                start_ms = (minutes * 60 + seconds) * 1000 + millis
                events.append((start_ms, lyric_text))

        if not events:
            return None

        events.sort(key=lambda item: item[0])

        def _fmt_srt_time(ms: int) -> str:
            ms = max(0, int(ms))
            hours, rem = divmod(ms, 3_600_000)
            minutes, rem = divmod(rem, 60_000)
            seconds, millis = divmod(rem, 1000)
            return f"{hours:02d}:{minutes:02d}:{seconds:02d},{millis:03d}"

        blocks: list[str] = []
        cue_index = 1
        for i, (start_ms, text) in enumerate(events):
            if not text:
                continue
            end_ms: int | None = None
            for next_start, _next_text in events[i + 1 :]:
                if next_start > start_ms:
                    end_ms = next_start
                    break
            if end_ms is None:
                end_ms = start_ms + max(1000, default_last_duration_ms)
            else:
                end_ms = max(start_ms + 400, min(end_ms, start_ms + 12_000))
            blocks.append(f"{cue_index}\n{_fmt_srt_time(start_ms)} --> {_fmt_srt_time(end_ms)}\n{text}")
            cue_index += 1

        if not blocks:
            return None
        return "\n\n".join(blocks) + "\n"

    @classmethod
    def save_srt_for_mp3(cls, mp3_path: Path, synced_lyrics: str, subfolder: str = "Subtitles") -> Path | None:
        """Convert synced LRC lyrics to .srt and save in <mp3_dir>/Subtitles/<mp3_stem>.srt.

        VLC natively supports .srt and automatically scans '.\\Subtitles' on Windows.
        """
        srt_text = cls.lrc_to_srt(synced_lyrics)
        if not srt_text:
            return None
        try:
            target_dir = mp3_path.parent / subfolder if subfolder else mp3_path.parent
            target_dir.mkdir(parents=True, exist_ok=True)
            srt_path = target_dir / f"{mp3_path.stem}.srt"
            srt_path.write_text(srt_text, encoding="utf-8-sig")
            return srt_path
        except Exception as exc:
            LOGGER.debug("Failed to save .srt for %s: %s", mp3_path, exc)
            return None

    @staticmethod
    def save_lrc_for_mp3(mp3_path: Path, synced_lyrics: str, subfolder: str = "Subtitles") -> Path | None:
        """Save synced .lrc lyrics inside <mp3_dir>/Subtitles/<mp3_stem>.lrc."""
        text = str(synced_lyrics or "").strip()
        if not text:
            return None
        try:
            target_dir = mp3_path.parent / subfolder if subfolder else mp3_path.parent
            target_dir.mkdir(parents=True, exist_ok=True)
            lrc_path = target_dir / f"{mp3_path.stem}.lrc"
            lrc_path.write_text(text + "\n", encoding="utf-8")
            return lrc_path
        except Exception as exc:
            LOGGER.debug("Failed to save .lrc for %s: %s", mp3_path, exc)
            return None
