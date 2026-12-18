from __future__ import annotations

import json
import logging
import re
from uuid import uuid4

import requests
from yt_dlp import YoutubeDL

from music_downloader_app.config import USER_AGENT
from music_downloader_app.models import SearchResult
from music_downloader_app.services.youtube import CancelAwareLogger, format_length, seconds_to_time

LOGGER = logging.getLogger(__name__)


class PlaylistImportService:
    """Import public Spotify and YouTube playlists into Groove's tracklist view."""

    def __init__(self) -> None:
        self._session = requests.Session()
        self._session.headers.update(
            {
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
                )
            }
        )

    @staticmethod
    def is_spotify_playlist_url(url: str) -> bool:
        return bool(re.search(r"open\.spotify\.com/(?:intl-[a-z-]+/)?playlist/[A-Za-z0-9]+", str(url or ""), re.IGNORECASE))

    @staticmethod
    def is_youtube_playlist_url(url: str) -> bool:
        value = str(url or "").strip().lower()
        return ("youtube.com/" in value or "youtu.be/" in value) and ("list=" in value or "/playlist" in value)

    @classmethod
    def is_playlist_url(cls, url: str) -> bool:
        return cls.is_spotify_playlist_url(url) or cls.is_youtube_playlist_url(url)

    def import_playlist(self, url: str, *, limit: int = 100) -> tuple[SearchResult, list[SearchResult]]:
        raw = str(url or "").strip()
        if self.is_spotify_playlist_url(raw):
            return self._import_spotify_playlist(raw, limit=limit)
        if self.is_youtube_playlist_url(raw):
            return self._import_youtube_playlist(raw, limit=limit)
        raise ValueError("Please paste a valid public Spotify or YouTube playlist link.")

    def _import_spotify_playlist(self, url: str, *, limit: int = 100) -> tuple[SearchResult, list[SearchResult]]:
        match = re.search(r"playlist/([A-Za-z0-9]+)", url)
        if not match:
            raise ValueError("Could not read Spotify playlist ID from that link.")
        playlist_id = match.group(1)
        embed_url = f"https://open.spotify.com/embed/playlist/{playlist_id}"

        resp = self._session.get(embed_url, timeout=12)
        resp.raise_for_status()
        html_text = resp.text

        m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html_text, re.DOTALL)
        if not m:
            raise RuntimeError("Could not read tracklist from this Spotify playlist (make sure it is public).")

        data = json.loads(m.group(1))
        entity = (
            data.get("props", {})
            .get("pageProps", {})
            .get("state", {})
            .get("data", {})
            .get("entity", {})
        )
        if not isinstance(entity, dict) or not entity.get("trackList"):
            raise RuntimeError("No tracks found in this Spotify playlist (make sure it is public).")

        playlist_title = str(entity.get("name") or entity.get("title") or "Spotify Playlist").strip()
        owner_name = str(entity.get("subtitle") or "Spotify Playlist").strip()
        cover_url = None
        visual = entity.get("coverArt") or {}
        sources = visual.get("sources") if isinstance(visual, dict) else None
        if isinstance(sources, list) and sources:
            cover_url = sources[0].get("url")

        raw_tracks = list(entity.get("trackList") or [])[:limit]
        total = len(raw_tracks)
        tracks: list[SearchResult] = []
        for idx, tr in enumerate(raw_tracks, start=1):
            if not isinstance(tr, dict):
                continue
            title = str(tr.get("title") or f"Track {idx}").strip()
            artist = str(tr.get("subtitle") or owner_name).replace("\xa0", " ").strip()
            duration_ms = tr.get("duration")
            dur_text = format_length(duration_ms)
            rec_id = str(tr.get("uri") or f"spotify:{playlist_id}:{idx}")
            tracks.append(
                SearchResult(
                    id=uuid4().hex,
                    result_type="Song",
                    title=title,
                    subtitle=f"{artist} - {dur_text}",
                    description=f"Track {idx} of {total}",
                    metadata_lines=[],
                    thumbnail_url=cover_url,
                    artist_name=artist,
                    musicbrainz_id=rec_id,
                    raw_data={
                        "id": rec_id,
                        "title": title,
                        "_clean_title": title,
                        "_media_format": "mp3",
                        "_cover_url": cover_url,
                        "_album_folder": playlist_title,
                        "_track_number": idx,
                        "_total_tracks": total,
                        "_length_ms": int(duration_ms) if isinstance(duration_ms, (int, float)) else 0,
                        "releases": [{"id": f"spotify:{playlist_id}", "title": playlist_title, "date": ""}],
                    },
                )
            )

        header = SearchResult(
            id=uuid4().hex,
            result_type="Playlist",
            title=playlist_title,
            subtitle=owner_name,
            description="PLAYLIST",
            metadata_lines=[],
            thumbnail_url=cover_url,
            artist_name=owner_name,
            musicbrainz_id=f"spotify:{playlist_id}",
            raw_data={"_requested_type": "playlist", "_source": "spotify", "_media_format": "mp3"},
        )
        return header, tracks

    def _import_youtube_playlist(self, url: str, *, limit: int = 100) -> tuple[SearchResult, list[SearchResult]]:
        normalized_url = url if re.match(r"^https?://", url, re.IGNORECASE) else f"https://{url}"
        options = {
            "quiet": True,
            "skip_download": True,
            "extract_flat": "in_playlist",
            "playlist_items": f"1:{limit}",
            "logger": CancelAwareLogger(),
        }
        with YoutubeDL(options) as ydl:
            info = ydl.extract_info(normalized_url, download=False)

        if not isinstance(info, dict):
            raise RuntimeError("Could not read this YouTube playlist.")

        entries = [e for e in (info.get("entries") or []) if isinstance(e, dict)]
        if not entries:
            raise RuntimeError("No tracks found in this YouTube playlist.")

        playlist_title = str(info.get("title") or "YouTube Playlist").strip()
        channel = str(info.get("uploader") or info.get("channel") or "YouTube Playlist").strip()
        playlist_id = str(info.get("id") or uuid4().hex)

        cover_url = None
        thumbs = info.get("thumbnails") or []
        if thumbs and isinstance(thumbs[-1], dict):
            cover_url = thumbs[-1].get("url")
        if not cover_url and entries[0].get("id"):
            cover_url = f"https://i.ytimg.com/vi/{entries[0]['id']}/hqdefault.jpg"

        total = len(entries)
        tracks: list[SearchResult] = []
        for idx, entry in enumerate(entries, start=1):
            vid = entry.get("id")
            title = str(entry.get("title") or f"Track {idx}").strip()
            artist = str(entry.get("channel") or entry.get("uploader") or channel).strip()
            dur_sec = entry.get("duration")
            dur_ms = int(dur_sec) * 1000 if isinstance(dur_sec, (int, float)) and dur_sec > 0 else 0
            dur_text = seconds_to_time(dur_sec)
            video_url = entry.get("webpage_url") or (f"https://www.youtube.com/watch?v={vid}" if vid else None)
            thumb = f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg" if vid else cover_url
            rec_id = f"youtube:{vid or idx}"
            tracks.append(
                SearchResult(
                    id=uuid4().hex,
                    result_type="Song",
                    title=title,
                    subtitle=f"{artist} - {dur_text}",
                    description=f"Track {idx} of {total}",
                    metadata_lines=[],
                    thumbnail_url=thumb,
                    artist_name=artist,
                    musicbrainz_id=rec_id,
                    raw_data={
                        "id": rec_id,
                        "title": title,
                        "_clean_title": title,
                        "_media_format": "mp3",
                        "_source": "youtube",
                        "_youtube_url": video_url,
                        "_cover_url": thumb,
                        "_album_folder": playlist_title,
                        "_track_number": idx,
                        "_total_tracks": total,
                        "_length_ms": dur_ms,
                        "releases": [{"id": f"youtube:{playlist_id}", "title": playlist_title, "date": ""}],
                    },
                )
            )

        header = SearchResult(
            id=uuid4().hex,
            result_type="Playlist",
            title=playlist_title,
            subtitle=channel,
            description="PLAYLIST",
            metadata_lines=[],
            thumbnail_url=cover_url,
            artist_name=channel,
            musicbrainz_id=f"youtube:{playlist_id}",
            raw_data={"_requested_type": "playlist", "_source": "youtube", "_media_format": "mp3"},
        )
        return header, tracks
