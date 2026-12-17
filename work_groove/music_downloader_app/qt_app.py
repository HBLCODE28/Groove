from __future__ import annotations

import logging
import os
import queue
import re
import subprocess
import sys
import threading
import unicodedata
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFrame,
    QHBoxLayout,
    QMainWindow,
    QMessageBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from music_downloader_app.config import APP_DATA_DIR, APP_NAME, LOG_DIR, PROJECT_ROOT
from music_downloader_app.models import QueueSnapshot, RecentSearch, SearchFilters, SearchResult, SettingsData
from music_downloader_app.qt_ui.components.download_bar import DownloadActivityBar
from music_downloader_app.qt_ui.components.header import TopHeader
from music_downloader_app.qt_ui.components.sidebar import Sidebar
from music_downloader_app.qt_ui.components.toast import ToastNotification
from music_downloader_app.qt_ui.dialogs.download_preview import DownloadPreviewDialog
from music_downloader_app.qt_ui.dialogs.suspicious_releases import SuspiciousReleaseDialog
from music_downloader_app.qt_ui.dialogs.track_not_found import TrackNotFoundDialog
from music_downloader_app.qt_ui.pages.downloads import DownloadsPage
from music_downloader_app.qt_ui.pages.history import HistoryPage
from music_downloader_app.qt_ui.pages.home import HomePage
from music_downloader_app.qt_ui.pages.music import MusicPage
from music_downloader_app.qt_ui.pages.settings import SettingsPage
from music_downloader_app.qt_ui.pages.videos import VideosPage
from music_downloader_app.qt_ui.theme import build_stylesheet
from music_downloader_app.services.downloads import DownloadService
from music_downloader_app.services.history import HistoryService
from music_downloader_app.services.musicbrainz import MusicMetadataService
from music_downloader_app.services.settings import SettingsService
from music_downloader_app.services.youtube import YouTubeService, format_length

SUSPICIOUS_RELEASE_WORDS = ("cover", "covers", "unreleased", "demo", "bootleg")
APP_ICON_PATH = PROJECT_ROOT / "assets" / "app_icon.ico"


def configure_logging() -> None:
    APP_DATA_DIR.mkdir(parents=True, exist_ok=True)
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        filename=LOG_DIR / "app.log",
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )


def _normalized(value: str) -> str:
    text = unicodedata.normalize("NFKD", str(value or ""))
    text = "".join(ch for ch in text if not unicodedata.combining(ch)).casefold()
    return re.sub(r"[^\w]+", "", text).replace("_", "")


def clean_track_title(title: str, artist_name: str | None = None) -> str:
    value = str(title or "").strip()
    artist = str(artist_name or "").strip()

    if artist and " - " in value:
        left, right = value.split(" - ", 1)
        left_norm = _normalized(left)
        artist_norm = _normalized(artist.split(",")[0])
        if artist_norm and (left_norm == artist_norm or left_norm in artist_norm or artist_norm in left_norm):
            value = right.strip()

    if artist:
        artist_norm = _normalized(artist.split(",")[0])
        value_norm = _normalized(value)
        if artist_norm and value_norm.startswith(artist_norm):
            value = re.sub(re.escape(artist.split(",")[0]), "", value, count=1, flags=re.IGNORECASE).strip(" -:|/")

    cleanup_patterns = [
        r"\s*\((official|lyrics?|audio|video|visualizer|from .*?|.*?cover.*?)\)\s*$",
        r"\s*\[(official|lyrics?|audio|video|visualizer|from .*?|.*?cover.*?)\]\s*$",
        r"\s+-\s+(official|lyrics?|audio|video|visualizer).*?$",
    ]
    changed = True
    while changed:
        changed = False
        for pattern in cleanup_patterns:
            new_value = re.sub(pattern, "", value, flags=re.IGNORECASE).strip()
            if new_value != value:
                value = new_value
                changed = True

    value = re.sub(r"\s+", " ", value).strip(" -:|/")
    return value or str(title or "Unknown title").strip() or "Unknown title"


class MusicDownloaderQtApp(QMainWindow):
    """Main Groove application window with persistent sidebar, search header, and download bar."""

    def __init__(self) -> None:
        super().__init__()
        configure_logging()
        self.logger = logging.getLogger(__name__)
        self.setWindowTitle(APP_NAME)
        if APP_ICON_PATH.exists():
            self.setWindowIcon(QIcon(str(APP_ICON_PATH)))
        self.resize(1320, 860)
        self.setMinimumSize(1020, 700)

        self.settings_service = SettingsService()
        self.settings = self.settings_service.load()
        self.history_service = HistoryService()
        self.metadata_service = MusicMetadataService()
        self.youtube_service = YouTubeService()
        self.event_queue: queue.Queue[tuple[str, object]] = queue.Queue()
        self.download_service = DownloadService(
            metadata_service=self.metadata_service,
            youtube_service=self.youtube_service,
            settings=self.settings,
            listener=lambda snapshot: self.event_queue.put(("queue", snapshot)),
            track_not_found_handler=self._prompt_track_not_found_from_worker,
        )

        self.current_screen = "home"
        self.last_music_mode = "artist"
        self.search_results: list[SearchResult] = []
        self.artist_detail_artist: SearchResult | None = None
        self.artist_detail_results: list[SearchResult] = []
        self.selected_ids: set[str] = set()
        self.video_results: list[SearchResult] = []
        self.selected_video_ids: set[str] = set()
        self._recorded_completed_ids: set[str] = {entry.id for entry in self.history_service.load_history()}
        self._review_busy = False
        self._pending_track_prompt_event: threading.Event | None = None
        self._pending_track_prompt_result: tuple[str, str | None] = ("skip", None)

        self.root = QWidget()
        self.root.setObjectName("AppRoot")
        self.setCentralWidget(self.root)
        self._build_shell()
        self.apply_theme()

        self.toast = ToastNotification(self)
        self.toast.apply_theme(self.settings.theme)

        self._refresh_history_views()

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll_events)
        self.timer.start(120)
        self._apply_queue_snapshot(self.download_service.get_snapshot())
        self.show_screen("home")

    def _build_shell(self) -> None:
        root_layout = QVBoxLayout(self.root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # Middle row: persistent sidebar + (top header + main stacked content)
        middle = QHBoxLayout()
        middle.setContentsMargins(0, 0, 0, 0)
        middle.setSpacing(0)

        self.sidebar = Sidebar(theme_name=self.settings.theme)
        self.sidebar.navigate.connect(self.show_screen)
        self.sidebar.open_files.connect(self.open_downloads_folder)
        middle.addWidget(self.sidebar)

        right_col = QVBoxLayout()
        right_col.setContentsMargins(0, 0, 0, 0)
        right_col.setSpacing(0)

        self.header = TopHeader(theme_name=self.settings.theme)
        self.header.mode_changed.connect(self._on_header_mode_changed)
        self.header.search_requested.connect(self._on_header_search)
        self.header.settings_requested.connect(lambda: self.show_screen("settings"))
        right_col.addWidget(self.header)

        content_wrap = QWidget()
        content_wrap.setObjectName("ContentShell")
        cw_layout = QVBoxLayout(content_wrap)
        cw_layout.setContentsMargins(10, 10, 10, 10)
        cw_layout.setSpacing(0)

        self.content_surface = QFrame()
        self.content_surface.setObjectName("ContentSurface")
        cs_layout = QVBoxLayout(self.content_surface)
        cs_layout.setContentsMargins(0, 0, 0, 0)
        cs_layout.setSpacing(0)

        self.stack = QStackedWidget()
        self.home_page = HomePage(theme_name=self.settings.theme)
        self.music_page = MusicPage(theme_name=self.settings.theme)
        self.videos_page = VideosPage(theme_name=self.settings.theme)
        self.downloads_page = DownloadsPage(theme_name=self.settings.theme)
        self.history_page = HistoryPage(theme_name=self.settings.theme)
        self.settings_page = SettingsPage(self.settings)

        self.stack.addWidget(self.home_page)       # 0
        self.stack.addWidget(self.music_page)      # 1
        self.stack.addWidget(self.videos_page)     # 2
        self.stack.addWidget(self.downloads_page)  # 3
        self.stack.addWidget(self.history_page)    # 4
        self.stack.addWidget(self.settings_page)   # 5

        cs_layout.addWidget(self.stack)
        cw_layout.addWidget(self.content_surface)
        right_col.addWidget(content_wrap, 1)

        middle.addLayout(right_col, 1)
        root_layout.addLayout(middle, 1)

        # Persistent bottom download activity bar
        self.download_bar = DownloadActivityBar(theme_name=self.settings.theme)
        self.download_bar.pause_requested.connect(self.download_service.pause_queue)
        self.download_bar.resume_requested.connect(self.download_service.resume_queue)
        self.download_bar.cancel_item_requested.connect(self.download_service.cancel_item)
        self.download_bar.open_queue_requested.connect(lambda: self.show_screen("downloads"))
        root_layout.addWidget(self.download_bar)

        # Wire page signals
        self.home_page.quick_search.connect(self._on_home_quick_search)
        self.home_page.open_music.connect(lambda: self._open_search_page("artist"))
        self.home_page.open_videos.connect(lambda: self._open_search_page("video"))
        self.home_page.open_downloads.connect(lambda: self.show_screen("downloads"))
        self.home_page.open_history.connect(lambda: self.show_screen("history"))
        self.home_page.replay_search.connect(self._on_replay_search)
        self.home_page.open_path.connect(self.open_local_path)

        self.music_page.result_toggled.connect(self.toggle_result)
        self.music_page.artist_opened.connect(self.open_artist_detail)
        self.music_page.download_all_artist.connect(self.download_all_for_artist)
        self.music_page.back_from_artist.connect(self.close_artist_detail)
        self.music_page.clear_selection.connect(self.clear_music_selection)
        self.music_page.review_downloads.connect(self.add_selected_results_to_queue)
        self.music_page.retry_requested.connect(self.start_search)

        self.videos_page.result_toggled.connect(self.toggle_video_result)
        self.videos_page.clear_selection.connect(self.clear_video_selection)
        self.videos_page.review_downloads.connect(self.add_selected_video_results_to_queue)
        self.videos_page.retry_requested.connect(self.start_video_search)

        self.downloads_page.pause_requested.connect(self.download_service.pause_queue)
        self.downloads_page.resume_requested.connect(self.download_service.resume_queue)
        self.downloads_page.cancel_all_requested.connect(self._cancel_all_downloads)
        self.downloads_page.cancel_item_requested.connect(self._cancel_single_download)
        self.downloads_page.retry_item_requested.connect(self._retry_single_download)
        self.downloads_page.open_folder_requested.connect(self.open_downloads_folder)
        self.downloads_page.open_path_requested.connect(self.open_local_path)

        self.history_page.open_path_requested.connect(self.open_local_path)
        self.history_page.remove_entry_requested.connect(self._remove_history_entry)

        self.settings_page.save_requested.connect(self.save_settings)
        self.settings_page.open_folder_requested.connect(self.open_downloads_folder)

    def apply_theme(self) -> None:
        theme_name = self.settings.theme
        QApplication.instance().setStyleSheet(build_stylesheet(theme_name))
        self.sidebar.apply_theme(theme_name)
        self.header.apply_theme(theme_name)
        self.download_bar.apply_theme(theme_name)
        self.home_page.apply_theme(theme_name)
        self.music_page.apply_theme(theme_name)
        self.videos_page.apply_theme(theme_name)
        self.downloads_page.apply_theme(theme_name)
        self.history_page.apply_theme(theme_name)
        if hasattr(self, "toast"):
            self.toast.apply_theme(theme_name)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if hasattr(self, "toast") and self.toast.isVisible():
            self.toast.reposition()
        if hasattr(self, "sidebar"):
            self.sidebar.set_collapsed(self.width() < 1040)

    def show_screen(self, name: str) -> None:
        index_by_name = {
            "home": 0,
            "music": 1,
            "videos": 2,
            "downloads": 3,
            "history": 4,
            "settings": 5,
        }
        if name not in index_by_name:
            return
        self.current_screen = name
        self.stack.setCurrentIndex(index_by_name[name])
        self.sidebar.set_active(name)
        self.home_page.set_visible_active(name == "home")

        if name == "videos" and self.header.mode != "video":
            self.header.set_mode("video", emit_signal=False)
        elif name == "music" and self.header.mode == "video":
            self.header.set_mode(self.last_music_mode, emit_signal=False)

    def _open_search_page(self, mode: str) -> None:
        self.header.set_mode(mode, emit_signal=False)
        if mode == "video":
            self.show_screen("videos")
        else:
            self.last_music_mode = mode
            self.show_screen("music")
        self.header.focus_primary_input()

    def _on_header_mode_changed(self, mode: str) -> None:
        if mode == "video":
            self.show_screen("videos")
        else:
            self.last_music_mode = mode
            self.show_screen("music")
        self.header.focus_primary_input()

    def _on_header_search(self) -> None:
        if self.header.mode == "video":
            self.start_video_search()
        else:
            self.start_search()

    def _on_home_quick_search(self, mode: str, text: str) -> None:
        if mode == "video":
            self.header.set_mode("video", emit_signal=False)
            self.header.video_input.setText(text)
            self.start_video_search()
        else:
            self.header.set_mode("artist", emit_signal=False)
            self.header.artist_input.setText(text)
            self.start_search()

    def _on_replay_search(self, recent: RecentSearch) -> None:
        if recent.mode == "video":
            self.header.set_mode("video", emit_signal=False)
            self.header.video_input.setText(recent.query)
            self.start_video_search()
        else:
            self.header.set_mode(recent.mode, emit_signal=False)
            self.header.artist_input.setText(recent.artist)
            self.header.album_input.setText(recent.album)
            self.header.song_input.setText(recent.song)
            self.start_search()

    # ── Music Search ────────────────────────────────────────────────────

    def start_search(self) -> None:
        mode = self.header.mode if self.header.mode in {"artist", "album", "song"} else "artist"
        self.last_music_mode = mode
        filters = SearchFilters(
            mode=mode,  # type: ignore[arg-type]
            artist=self.header.artist_input.text().strip(),
            album=self.header.album_input.text().strip() if mode in {"album", "song"} else "",
            song=self.header.song_input.text().strip() if mode == "song" else "",
        )
        if not filters.artist:
            self.toast.show_message("Enter an artist name to search.", kind="warning")
            self.header.artist_input.setFocus()
            return
        if filters.mode == "album" and not filters.album:
            self.toast.show_message("Enter an album title for Album search.", kind="warning")
            self.header.album_input.setFocus()
            return
        if filters.mode == "song" and not filters.song:
            self.toast.show_message("Enter a song title for Song search.", kind="warning")
            self.header.song_input.setFocus()
            return

        self.show_screen("music")
        self.artist_detail_artist = None
        self.artist_detail_results = []
        self.header.set_searching(True)
        self.selected_ids.clear()
        self.music_page.selection_bar.update_count(0)
        self.music_page.show_loading(filters.mode)

        recent = self.history_service.record_search(
            mode=filters.mode,
            artist=filters.artist,
            album=filters.album,
            song=filters.song,
        )
        self.home_page.update_recent_searches(recent)
        threading.Thread(target=self._run_search, args=(filters,), daemon=True).start()

    def _run_search(self, filters: SearchFilters) -> None:
        try:
            if filters.mode == "artist":
                raw = self.metadata_service.search_artist(filters.artist)
                results = [self._build_artist_result(item) for item in raw]
                if not results:
                    yt_tracks = self.youtube_service.search(f"{filters.artist} music", 8)
                    if yt_tracks:
                        results = [self._build_youtube_artist_result(filters.artist, yt_tracks)]
            elif filters.mode == "album":
                raw = self.metadata_service.search_album(filters.album, filters.artist)
                results = [self._build_album_result(item, filters.artist) for item in raw]
            else:
                raw = self.metadata_service.search_recording(filters.song, filters.artist)
                results = [self._build_song_result(item, filters.artist) for item in raw]
                if not results:
                    yt_songs = self.youtube_service.search(f"{filters.artist} {filters.song}", 5)
                    results = [self._build_youtube_song_result(item, filters.artist) for item in yt_songs]
            self.event_queue.put(("search_results", (filters.mode, results)))
        except Exception as exc:
            self.logger.exception("Search failed: %s", exc)
            self.event_queue.put(("search_error", "Search failed. Check your connection and try again."))

    # ── Video Search ────────────────────────────────────────────────────

    def start_video_search(self) -> None:
        query = self.header.video_input.text().strip()
        if not query:
            self.toast.show_message("Enter a video search query or YouTube URL.", kind="warning")
            self.header.video_input.setFocus()
            return

        self.show_screen("videos")
        self.header.set_searching(True)
        self.selected_video_ids.clear()
        self.videos_page.selection_bar.update_count(0)
        self.videos_page.show_loading()

        recent = self.history_service.record_search(mode="video", query=query)
        self.home_page.update_recent_searches(recent)
        threading.Thread(target=self._run_video_search, args=(query,), daemon=True).start()

    def _run_video_search(self, query: str) -> None:
        try:
            videos = self.youtube_service.search(query, 12, popular=True)
            results = [self._build_video_result(item) for item in videos]
            self.event_queue.put(("video_results", results))
        except Exception as exc:
            self.logger.exception("Video search failed: %s", exc)
            self.event_queue.put(("video_error", "Video search failed. Check your connection and try again."))

    # ── Result Builders ─────────────────────────────────────────────────

    def _artist_fallback_ids(self, artist: dict) -> list[str]:
        return [
            str(value)
            for value in (artist.get("_fallback_deezer_id"), artist.get("_fallback_itunes_id"))
            if value
        ]

    def _build_video_result(self, video: dict) -> SearchResult:
        title = video.get("title") or "Unknown video"
        channel = video.get("channel") or "Unknown channel"
        duration = video.get("duration") or "Unknown length"
        raw_data = dict(video)
        raw_data["_media_format"] = "mp4"
        raw_data["_video_quality"] = str(getattr(self.settings, "video_quality", "best"))
        return SearchResult(
            id=uuid4().hex,
            result_type="Video",
            title=title,
            subtitle=f"{channel} - {duration}",
            description="YouTube video result.",
            metadata_lines=[
                "Format: MP4 video",
                f"Views: {video.get('view_count') or 'Not available'}",
                f"Source: {video.get('url') or 'YouTube search'}",
            ],
            thumbnail_url=video.get("thumbnail_url"),
            artist_name=channel,
            raw_data=raw_data,
        )

    def _build_youtube_artist_result(self, artist_name: str, yt_tracks: list[dict]) -> SearchResult:
        raw_data = {
            "id": f"youtube:{artist_name}",
            "name": artist_name,
            "_source": "youtube",
            "_media_format": "mp3",
            "_youtube_tracks": yt_tracks,
        }
        return SearchResult(
            id=uuid4().hex,
            result_type="Artist",
            title=artist_name,
            subtitle="Independent artist (YouTube)",
            description="Found via YouTube search. Select to review and pick tracks to download as MP3.",
            metadata_lines=[
                f"Tracks found: {', '.join(clean_track_title(item.get('title', ''), artist_name) for item in yt_tracks[:4])}",
                f"Top channel: {yt_tracks[0].get('channel') or 'YouTube'}",
            ],
            thumbnail_url=yt_tracks[0].get("thumbnail_url") if yt_tracks else None,
            artist_name=artist_name,
            musicbrainz_id=raw_data["id"],
            raw_data=raw_data,
        )

    def _build_youtube_song_result(self, video: dict, artist_name: str) -> SearchResult:
        raw_title = str(video.get("title") or "Unknown Song")
        title = clean_track_title(raw_title, artist_name)
        channel = str(video.get("channel") or artist_name)
        duration = video.get("duration") or "Unknown length"
        raw_data = {
            "id": f"youtube:{video.get('id') or uuid4().hex}",
            "title": title,
            "_clean_title": title,
            "_media_format": "mp3",
            "_source": "youtube",
            "_youtube_url": video.get("url"),
            "_cover_url": video.get("thumbnail_url"),
            "releases": [],
        }
        return SearchResult(
            id=uuid4().hex,
            result_type="Song",
            title=title,
            subtitle=f"{artist_name} - {duration}",
            description="Single track found via YouTube.",
            metadata_lines=[f"Channel: {channel}"],
            thumbnail_url=video.get("thumbnail_url"),
            artist_name=artist_name,
            musicbrainz_id=raw_data["id"],
            raw_data=raw_data,
        )

    def _build_artist_result(self, artist: dict) -> SearchResult:
        name = artist.get("name", "Unknown Artist")
        fallback_ids = self._artist_fallback_ids(artist)
        youtube = self.youtube_service.search(f"{name} most popular songs", 2)
        albums = self.metadata_service.get_release_groups_for_artist(
            artist["id"], "album", fallback_ids=fallback_ids
        )[:4]
        singles = self.metadata_service.get_release_groups_for_artist(
            artist["id"], "single", fallback_ids=fallback_ids
        )[:4]
        wiki_image = None if artist.get("_image_url") else self.metadata_service.get_wikipedia_image_url(name)
        album_cover = next((item.get("_cover_url") for item in albums + singles if item.get("_cover_url")), None)
        description = self.metadata_service.get_wikipedia_summary(name)
        if description == "No description available.":
            genre = artist.get("_genre")
            source = str(artist.get("_source") or "").title()
            if genre and source:
                description = f"{genre} artist found via {source}."
            elif source:
                description = f"Artist found via {source}."
        raw_data = dict(artist)
        raw_data["_media_format"] = "mp3"
        return SearchResult(
            id=uuid4().hex,
            result_type="Artist",
            title=name,
            subtitle=self._artist_subtitle(artist),
            description=description,
            metadata_lines=[
                f"Albums: {', '.join(item.get('title', 'Unknown') for item in albums) or 'Not available'}",
                f"Singles: {', '.join(item.get('title', 'Unknown') for item in singles) or 'Not available'}",
            ],
            thumbnail_url=artist.get("_image_url") or wiki_image or album_cover or (youtube[0]["thumbnail_url"] if youtube else None),
            artist_name=name,
            musicbrainz_id=artist.get("id"),
            raw_data=raw_data,
        )

    def _build_album_result(self, album: dict, artist_name: str) -> SearchResult:
        title = album.get("title", "Unknown Album")
        effective_artist = str(album.get("_artist_name") or artist_name).strip() or artist_name
        tracks = self.metadata_service.get_tracks_from_release_group(album["id"])
        cover_image = album.get("_cover_url") or self.metadata_service.get_cover_url(album["id"])
        wiki_image = None if cover_image else self.metadata_service.get_wikipedia_image_url(effective_artist)
        raw_data = dict(album)
        raw_data["_media_format"] = "mp3"
        return SearchResult(
            id=uuid4().hex,
            result_type="Album",
            title=title,
            subtitle=f"{effective_artist} - {album.get('first-release-date') or 'Unknown date'}",
            description=f"{len(tracks)} tracks" if tracks else "Album",
            metadata_lines=[
                f"Tracks: {', '.join(track['title'] for track in tracks[:8]) or 'Not available'}",
            ],
            thumbnail_url=cover_image or wiki_image,
            artist_name=effective_artist,
            musicbrainz_id=album.get("id"),
            raw_data=raw_data,
        )

    def _build_song_result(self, song: dict, fallback_artist: str) -> SearchResult:
        raw_title = song.get("title", "Unknown Song")
        artists = ", ".join(
            credit["artist"]["name"] for credit in song.get("artist-credit", []) if "artist" in credit
        ) or fallback_artist
        title = clean_track_title(raw_title, artists)
        primary_artist = artists.split(",")[0].strip() or artists
        cover_image = song.get("_cover_url")
        wiki_image = None if cover_image else self.metadata_service.get_wikipedia_image_url(primary_artist)
        raw_data = dict(song)
        raw_data["_media_format"] = "mp3"
        raw_data["_clean_title"] = title
        return SearchResult(
            id=uuid4().hex,
            result_type="Song",
            title=title,
            subtitle=f"{artists} - {format_length(song.get('length'))}",
            description="Single track result.",
            metadata_lines=[
                f"Appears on: {', '.join(release.get('title', 'Unknown') for release in song.get('releases', [])[:5]) or 'Not available'}",
            ],
            thumbnail_url=cover_image or wiki_image,
            artist_name=artists,
            musicbrainz_id=song.get("id"),
            raw_data=raw_data,
        )

    def _artist_subtitle(self, artist: dict) -> str:
        country = str(artist.get("country") or "").strip()
        artist_type = str(artist.get("type") or "").strip().lower()
        source = str(artist.get("_source") or "").strip().lower()
        if country:
            return f"{country} artist"
        if artist_type == "group":
            return "Music group"
        if artist_type == "person":
            return "Artist"
        if artist_type and artist_type != "artist":
            return artist_type.title()
        if source in {"deezer", "itunes"}:
            return f"Artist ({source.title()})"
        return "Artist"

    def _track_key(self, title: str) -> str:
        value = unicodedata.normalize("NFKD", str(title or ""))
        value = "".join(ch for ch in value if not unicodedata.combining(ch)).casefold()
        value = re.sub(r"\([^)]*\)", "", value)
        value = re.sub(r"\[[^]]*\]", "", value)
        value = re.sub(r"\b(feat|ft|with)\b.*$", "", value)
        value = re.sub(r"[^\w]+", "", value).replace("_", "")
        return value.strip()

    # ── Artist Detail View ──────────────────────────────────────────────

    def open_artist_detail(self, artist: SearchResult) -> None:
        self.artist_detail_artist = artist
        self.artist_detail_results = []
        self.selected_ids.clear()
        self.music_page.selection_bar.update_count(0)
        self.music_page.show_artist_loading(artist)
        threading.Thread(target=self._load_artist_catalog_worker, args=(artist,), daemon=True).start()

    def _load_artist_catalog_worker(self, artist: SearchResult) -> None:
        try:
            artist_name = artist.title
            fallback_ids = self._artist_fallback_ids(artist.raw_data)
            album_results: list[SearchResult] = []
            single_results: list[SearchResult] = []

            if artist.musicbrainz_id and not str(artist.musicbrainz_id).startswith("youtube:"):
                for release_type in ("album", "ep"):
                    for rel in self.metadata_service.get_release_groups_for_artist(
                        artist.musicbrainz_id, release_type, fallback_ids=fallback_ids
                    ):
                        rel_copy = dict(rel)
                        rel_copy["_requested_type"] = release_type
                        rel_copy["_artist_name"] = artist_name
                        rel_copy["_media_format"] = "mp3"
                        cover = rel_copy.get("_cover_url") or self.metadata_service.get_cover_url(rel_copy.get("id", ""))
                        album_results.append(
                            SearchResult(
                                id=uuid4().hex,
                                result_type="Album",
                                title=str(rel_copy.get("title") or "Unknown Album"),
                                subtitle=f"{artist_name} - {rel_copy.get('first-release-date') or 'Unknown date'}",
                                description=release_type.upper(),
                                metadata_lines=[],
                                thumbnail_url=cover or artist.thumbnail_url,
                                artist_name=artist_name,
                                musicbrainz_id=rel_copy.get("id"),
                                raw_data=rel_copy,
                            )
                        )

                for rel in self.metadata_service.get_release_groups_for_artist(
                    artist.musicbrainz_id, "single", fallback_ids=fallback_ids
                ):
                    rel_copy = dict(rel)
                    rel_copy["_requested_type"] = "single"
                    rel_copy["_media_format"] = "mp3"
                    title = clean_track_title(str(rel_copy.get("title") or "Unknown Single"), artist_name)
                    rel_copy["_clean_title"] = title
                    cover = rel_copy.get("_cover_url") or self.metadata_service.get_cover_url(rel_copy.get("id", ""))
                    single_results.append(
                        SearchResult(
                            id=uuid4().hex,
                            result_type="Song",
                            title=title,
                            subtitle=f"{artist_name} - {rel_copy.get('first-release-date') or ''}".strip(" -"),
                            description="Single",
                            metadata_lines=[],
                            thumbnail_url=cover or artist.thumbnail_url,
                            artist_name=artist_name,
                            musicbrainz_id=rel_copy.get("id"),
                            raw_data={
                                "id": rel_copy.get("id"),
                                "title": title,
                                "_clean_title": title,
                                "_media_format": "mp3",
                                "_cover_url": cover,
                                "releases": [{"id": rel_copy.get("id"), "title": title, "date": rel_copy.get("first-release-date")}],
                            },
                        )
                    )

            for yt_track in list(artist.raw_data.get("_youtube_tracks") or []):
                single_results.append(self._build_youtube_song_result(yt_track, artist_name))

            self.event_queue.put(("artist_catalog_ready", (artist, album_results, single_results)))
        except Exception as exc:
            self.logger.exception("Failed loading artist catalog for %s: %s", artist.title, exc)
            self.event_queue.put(("artist_catalog_error", (artist, str(exc))))

    def close_artist_detail(self) -> None:
        self.artist_detail_artist = None
        self.artist_detail_results = []
        self.selected_ids.clear()
        self.music_page.set_results(self.search_results, self.selected_ids, self.last_music_mode)

    def download_all_for_artist(self, artist: SearchResult) -> None:
        self._start_music_review_preparation([artist], scan_suspicious=True)

    # ── In-place Selection ──────────────────────────────────────────────

    def toggle_result(self, result_id: str) -> None:
        if result_id in self.selected_ids:
            self.selected_ids.remove(result_id)
        else:
            self.selected_ids.add(result_id)
        self.music_page.update_selection(self.selected_ids, busy=self._review_busy)

    def clear_music_selection(self) -> None:
        self.selected_ids.clear()
        self.music_page.update_selection(self.selected_ids, busy=self._review_busy)

    def toggle_video_result(self, result_id: str) -> None:
        if result_id in self.selected_video_ids:
            self.selected_video_ids.remove(result_id)
        else:
            self.selected_video_ids.add(result_id)
        self.videos_page.update_selection(self.selected_video_ids)

    def clear_video_selection(self) -> None:
        self.selected_video_ids.clear()
        self.videos_page.update_selection(self.selected_video_ids)

    # ── Review & Queueing ───────────────────────────────────────────────

    def _is_suspicious_release(self, release: dict) -> bool:
        title = str(release.get("title", "")).lower()
        types = " ".join(str(value).lower() for value in release.get("secondary-types", []))
        requested = str(release.get("_requested_type", "")).lower()
        return any(word in f"{title} {types} {requested}" for word in SUSPICIOUS_RELEASE_WORDS)

    def _collect_suspicious_releases(self, results: list[SearchResult]) -> dict[str, list[dict]]:
        suspicious_by_result: dict[str, list[dict]] = {}
        for result in results:
            suspicious: list[dict] = []
            if result.result_type == "Artist" and result.musicbrainz_id:
                fallback_ids = self._artist_fallback_ids(result.raw_data)
                for release_type in ("album", "ep", "single"):
                    for release in self.metadata_service.get_release_groups_for_artist(
                        result.musicbrainz_id, release_type, fallback_ids=fallback_ids
                    ):
                        release = dict(release)
                        release["_requested_type"] = release_type
                        if self._is_suspicious_release(release):
                            suspicious.append(release)
            elif result.result_type == "Album" and self._is_suspicious_release(result.raw_data):
                suspicious.append(result.raw_data)
            if suspicious:
                suspicious_by_result[result.id] = suspicious
        return suspicious_by_result

    def _copy_result_with_raw(self, result: SearchResult, **updates) -> SearchResult:
        raw_data = dict(result.raw_data)
        raw_data.update(updates)
        return replace(result, raw_data=raw_data)

    def _build_music_preview_rows(self, results: list[SearchResult]) -> list[dict]:
        rows: list[dict] = []
        for result in results:
            if result.result_type == "Song":
                raw_title = result.raw_data.get("_clean_title") or result.raw_data.get("title", result.title)
                title = clean_track_title(raw_title, result.artist_name)
                song_id = result.raw_data.get("id") or result.musicbrainz_id or result.id
                key = f"song:{song_id}:track:{self._track_key(title)}"
                rows.append({"result_id": result.id, "key": key, "display": f"Song — {title}"})
                continue

            if result.result_type == "Album" and result.musicbrainz_id:
                tracks = self.metadata_service.get_tracks_from_release_group(result.musicbrainz_id)
                if not tracks:
                    rows.append({"result_id": result.id, "key": f"result:{result.id}", "display": f"Album — {result.title}"})
                    continue
                for track in tracks:
                    title = clean_track_title(track.get("title", "Unknown title"), result.artist_name)
                    position = str(track.get("position") or "").zfill(2)
                    key = f"release:{result.musicbrainz_id}:track:{self._track_key(title)}"
                    rows.append({"result_id": result.id, "key": key, "display": f"{position}. {title} (Album: {result.title})"})
                continue

            if result.result_type == "Artist" and result.musicbrainz_id:
                include_suspicious = bool(result.raw_data.get("_include_suspicious_releases"))
                fallback_ids = self._artist_fallback_ids(result.raw_data)
                for release_type in ("album", "ep", "single"):
                    for release in self.metadata_service.get_release_groups_for_artist(
                        result.musicbrainz_id, release_type, fallback_ids=fallback_ids
                    ):
                        release = dict(release)
                        release["_requested_type"] = release_type
                        if self.download_service._should_skip_release(release, include_suspicious=include_suspicious):
                            continue
                        release_id = release.get("id", "")
                        release_title = release.get("title", "Unknown release")
                        if release_type in {"album", "ep"}:
                            tracks = self.metadata_service.get_tracks_from_release_group(release_id)
                            for track in tracks:
                                title = clean_track_title(track.get("title", "Unknown title"), result.title)
                                position = str(track.get("position") or "").zfill(2)
                                key = f"release:{release_id}:track:{self._track_key(title)}"
                                rows.append({"result_id": result.id, "key": key, "display": f"{position}. {title} (Album: {release_title})"})
                        else:
                            title = clean_track_title(release_title, result.title)
                            key = f"release:{release_id}:track:{self._track_key(title)}"
                            rows.append({"result_id": result.id, "key": key, "display": f"{title} (Single)"})

                for yt_track in list(result.raw_data.get("_youtube_tracks") or []):
                    video_id = yt_track.get("id") or yt_track.get("url") or yt_track.get("title", "")
                    title = clean_track_title(yt_track.get("title", "Unknown track"), result.title)
                    channel = yt_track.get("channel") or "YouTube"
                    rows.append({
                        "result_id": result.id,
                        "key": f"youtube-track:{video_id}",
                        "display": f"{title} ({channel})",
                    })

                cover_items = self.youtube_service.search_trusted_artist_covers(result.title, 8)
                result.raw_data["_trusted_youtube_covers"] = cover_items
                for cover in cover_items:
                    video_id = cover.get("id") or cover.get("url") or cover.get("title", "")
                    title = clean_track_title(cover.get("title", "Unknown cover"), result.title)
                    channel = cover.get("channel") or "trusted channel"
                    rows.append({
                        "result_id": result.id,
                        "key": f"youtube-cover:{video_id}",
                        "display": f"YouTube cover — {title} ({channel})",
                    })

                if not any(row["result_id"] == result.id for row in rows):
                    rows.append({"result_id": result.id, "key": f"result:{result.id}", "display": f"Artist — {result.title}"})
                continue

            rows.append({"result_id": result.id, "key": f"result:{result.id}", "display": f"{result.result_type} — {result.title}"})
        return rows

    def _apply_preview_selection(
        self,
        results: list[SearchResult],
        rows: list[dict],
        checked_rows: list[dict],
    ) -> list[SearchResult]:
        row_keys_by_result: dict[str, set[str]] = {}
        checked_keys_by_result: dict[str, set[str]] = {}
        for row in rows:
            row_keys_by_result.setdefault(row["result_id"], set()).add(row["key"])
        for row in checked_rows:
            checked_keys_by_result.setdefault(row["result_id"], set()).add(row["key"])

        filtered: list[SearchResult] = []
        for result in results:
            all_keys = row_keys_by_result.get(result.id)
            if all_keys is None:
                filtered.append(result)
                continue
            checked_keys = checked_keys_by_result.get(result.id, set())
            if not checked_keys:
                continue
            filtered.append(self._copy_result_with_raw(result, _allowed_download_keys=sorted(checked_keys)))
        return filtered

    def _set_music_review_busy(self, busy: bool) -> None:
        self._review_busy = busy
        self.header.set_searching(busy)
        self.music_page.update_selection(self.selected_ids, busy=busy)
        if busy:
            QApplication.setOverrideCursor(Qt.WaitCursor)
        else:
            QApplication.restoreOverrideCursor()

    def add_selected_results_to_queue(self) -> None:
        active_pool = self.artist_detail_results if self.artist_detail_artist is not None else self.search_results
        selected = [r for r in active_pool if r.id in self.selected_ids]
        if not selected:
            self.toast.show_message("Select at least one result first.", kind="warning")
            return
        self._start_music_review_preparation(selected, scan_suspicious=True)

    def _start_music_review_preparation(self, selected: list[SearchResult], scan_suspicious: bool = True) -> None:
        self._set_music_review_busy(True)
        threading.Thread(
            target=self._prepare_music_review_worker,
            args=(selected, scan_suspicious),
            daemon=True,
        ).start()

    def _prepare_music_review_worker(self, selected: list[SearchResult], scan_suspicious: bool) -> None:
        try:
            suspicious = self._collect_suspicious_releases(selected) if scan_suspicious else {}
            rows = self._build_music_preview_rows(selected)
            self.event_queue.put((
                "music_review_ready",
                {"results": selected, "rows": rows, "suspicious": suspicious},
            ))
        except Exception as exc:
            self.logger.exception("Preparing music review failed: %s", exc)
            self.event_queue.put(("music_review_error", str(exc)))

    def _handle_music_review_ready(self, payload: object) -> None:
        self._set_music_review_busy(False)
        data = payload if isinstance(payload, dict) else {}
        results = data.get("results") if isinstance(data.get("results"), list) else []
        rows = data.get("rows") if isinstance(data.get("rows"), list) else []
        suspicious = data.get("suspicious") if isinstance(data.get("suspicious"), dict) else {}
        if not results:
            self.toast.show_message("No downloadable tracks were found.", kind="warning")
            return

        confirmed: list[SearchResult] = []
        needs_rebuild = False
        for result in results:
            releases = suspicious.get(result.id, [])
            if releases:
                dialog = SuspiciousReleaseDialog(result.artist_name or result.title, releases, self)
                if dialog.exec() != QDialog.Accepted:
                    return
                include_suspicious = dialog.choice in {"include", "wrong"}
                if include_suspicious:
                    needs_rebuild = True
                confirmed.append(self._copy_result_with_raw(result, _include_suspicious_releases=include_suspicious))
            else:
                confirmed.append(result)

        if needs_rebuild:
            self._start_music_review_preparation(confirmed, scan_suspicious=False)
            return

        if not rows:
            self.toast.show_message("No downloadable tracks were found.", kind="warning")
            return

        dialog = DownloadPreviewDialog(rows, self)
        if dialog.exec() != QDialog.Accepted:
            return
        reviewed = self._apply_preview_selection(confirmed, rows, dialog.checked_rows())
        if not reviewed:
            return
        self.download_service.add_results(reviewed)
        self.selected_ids.clear()
        self.music_page.update_selection(self.selected_ids)
        self.toast.show_message(f"Added {len(reviewed)} item(s) to downloads.", kind="success")
        self.show_screen("downloads")

    def add_selected_video_results_to_queue(self) -> None:
        selected = [r for r in self.video_results if r.id in self.selected_video_ids]
        if not selected:
            self.toast.show_message("Select at least one video first.", kind="warning")
            return
        rows = [
            {"result_id": result.id, "key": f"video:{result.id}", "display": f"Video — {result.title}"}
            for result in selected
        ]
        dialog = DownloadPreviewDialog(rows, self)
        if dialog.exec() != QDialog.Accepted:
            return
        reviewed = self._apply_preview_selection(selected, rows, dialog.checked_rows())
        if not reviewed:
            return
        self.download_service.add_results(reviewed)
        self.selected_video_ids.clear()
        self.videos_page.update_selection(self.selected_video_ids)
        self.toast.show_message(f"Added {len(reviewed)} video(s) to downloads.", kind="success")
        self.show_screen("downloads")

    # ── Queue, History, Settings, Files ─────────────────────────────────

    def _cancel_all_downloads(self) -> None:
        if self._pending_track_prompt_event is not None:
            self._pending_track_prompt_result = ("cancel", None)
            self._pending_track_prompt_event.set()
        self.download_service.cancel_all()
        self.toast.show_message("Canceling downloads...", kind="info")

    def _cancel_single_download(self, item_id: str) -> None:
        if self._pending_track_prompt_event is not None:
            self._pending_track_prompt_result = ("cancel", None)
            self._pending_track_prompt_event.set()
        self.download_service.cancel_item(item_id)

    def _retry_single_download(self, item_id: str) -> None:
        self.download_service.retry_item(item_id)
        self.toast.show_message("Re-queued item for retry.", kind="info")

    def _prompt_track_not_found_from_worker(
        self,
        artist_name: str,
        track_title: str,
        suggested_query: str,
    ) -> tuple[str, str | None]:
        """Block the worker thread safely until the UI thread resolves Retry/Skip/Cancel."""
        wait_event = threading.Event()
        self._pending_track_prompt_event = wait_event
        self._pending_track_prompt_result = ("skip", None)
        self.event_queue.put(("track_not_found", (artist_name, track_title, suggested_query, wait_event)))
        wait_event.wait()
        self._pending_track_prompt_event = None
        return self._pending_track_prompt_result

    def _apply_queue_snapshot(self, snapshot: QueueSnapshot) -> None:
        pending_active = sum(
            1 for item in snapshot.items
            if item.status in {"queued", "waiting", "downloading", "paused"}
        )
        self.sidebar.set_download_badge(pending_active)
        self.download_bar.update_snapshot(snapshot)
        self.downloads_page.update_snapshot(snapshot)
        self.home_page.update_activity(snapshot)

        # Record newly completed items into persistent history
        newly_completed = False
        for item in snapshot.items:
            if item.status == "completed" and item.id not in self._recorded_completed_ids:
                self._recorded_completed_ids.add(item.id)
                self.history_service.record_completed_item(item)
                newly_completed = True
                self.toast.show_message(f"Finished: {item.source.title}", kind="success")
        if newly_completed:
            self._refresh_history_views()

    def _refresh_history_views(self) -> None:
        entries = self.history_service.load_history()
        searches = self.history_service.load_recent_searches()
        self.history_page.set_entries(entries)
        self.home_page.update_recent_downloads(entries)
        self.home_page.update_recent_searches(searches)

    def _remove_history_entry(self, entry_id: str) -> None:
        entries = self.history_service.remove_entry(entry_id)
        self.history_page.set_entries(entries)
        self.home_page.update_recent_downloads(entries)
        self.toast.show_message("Removed from history (files kept on disk).", kind="info")

    def save_settings(self, updated: SettingsData) -> None:
        self.settings = updated
        self.settings_service.save(self.settings)
        self.download_service.update_settings(self.settings)
        self.apply_theme()
        self.toast.show_message("Settings saved.", kind="success")

    def open_downloads_folder(self) -> None:
        path = self.settings.download_folder.expanduser()
        path.mkdir(parents=True, exist_ok=True)
        self.open_local_path(str(path))

    def open_local_path(self, raw_path: str) -> None:
        path = Path(raw_path).expanduser()
        if not path.exists():
            self.toast.show_message("File or folder no longer exists on disk.", kind="warning")
            return
        try:
            if sys.platform.startswith("win"):
                os.startfile(path)  # type: ignore[attr-defined]
            elif sys.platform == "darwin":
                subprocess.Popen(["open", str(path)])
            else:
                subprocess.Popen(["xdg-open", str(path)])
        except Exception as exc:
            self.logger.warning("Could not open path %s: %s", path, exc)
            self.toast.show_message("Could not open the requested path.", kind="error")

    # ── Event Polling ───────────────────────────────────────────────────

    def poll_events(self) -> None:
        while True:
            try:
                event_type, payload = self.event_queue.get_nowait()
            except queue.Empty:
                break

            if event_type == "search_results":
                self.header.set_searching(False)
                mode, results = payload if isinstance(payload, tuple) else ("artist", [])
                self.search_results = results if isinstance(results, list) else []
                self.selected_ids.clear()
                self.music_page.set_results(self.search_results, self.selected_ids, mode)
            elif event_type == "search_error":
                self.header.set_searching(False)
                self.music_page.show_empty("Search failed", str(payload), show_retry=True)
                self.toast.show_message("Music search failed.", kind="error")
            elif event_type == "video_results":
                self.header.set_searching(False)
                self.video_results = payload if isinstance(payload, list) else []
                self.selected_video_ids.clear()
                self.videos_page.set_results(self.video_results, self.selected_video_ids)
            elif event_type == "video_error":
                self.header.set_searching(False)
                self.videos_page.show_empty("Video search failed", str(payload), show_retry=True)
                self.toast.show_message("Video search failed.", kind="error")
            elif event_type == "music_review_ready":
                self._handle_music_review_ready(payload)
            elif event_type == "music_review_error":
                self._set_music_review_busy(False)
                QMessageBox.warning(self, "Could not prepare list", str(payload))
            elif event_type == "artist_catalog_ready":
                artist, albums, singles = payload  # type: ignore[misc]
                if self.artist_detail_artist and self.artist_detail_artist.id == artist.id:
                    self.artist_detail_results = list(albums) + list(singles)
                    self.selected_ids.clear()
                    self.music_page.show_artist_detail(artist, albums, singles, self.selected_ids)
            elif event_type == "artist_catalog_error":
                artist, err_msg = payload  # type: ignore[misc]
                if self.artist_detail_artist and self.artist_detail_artist.id == artist.id:
                    self.toast.show_message(f"Could not load catalog for {artist.title}.", kind="error")
                    self.music_page.show_artist_detail(artist, [], [], self.selected_ids)
            elif event_type == "track_not_found":
                artist_name, track_title, suggested_query, wait_event = payload  # type: ignore[misc]
                dialog = TrackNotFoundDialog(artist_name, track_title, suggested_query, self)
                if dialog.exec() == QDialog.Accepted:
                    self._pending_track_prompt_result = (dialog.action, dialog.custom_query)
                else:
                    self._pending_track_prompt_result = ("skip", None)
                wait_event.set()
            elif event_type == "queue" and isinstance(payload, QueueSnapshot):
                self._apply_queue_snapshot(payload)


def main() -> None:
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    if APP_ICON_PATH.exists():
        app.setWindowIcon(QIcon(str(APP_ICON_PATH)))
    window = MusicDownloaderQtApp()
    window.showMaximized()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
