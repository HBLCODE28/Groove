from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QFontMetrics, QPainter
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from music_downloader_app.config import APP_NAME
from music_downloader_app.models import HistoryEntry, QueueSnapshot, RecentSearch, SearchResult
from music_downloader_app.qt_ui.components.cards import AlbumCard, ArtistCard, SongRow
from music_downloader_app.qt_ui.components.flow_grid import ResponsiveGrid
from music_downloader_app.qt_ui.components.spinning_record import SpinningRecordWidget
from music_downloader_app.qt_ui.icons import get_icon
from music_downloader_app.qt_ui.theme import get_palette
from music_downloader_app.qt_ui.thumbnails import ArtworkView


class _ElidedLabel(QLabel):
    """Single-line label that elides overflowing text with '...' without widening its parent."""

    def __init__(self, text: str = "", parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self._full_text = str(text or "")
        self.setToolTip(self._full_text)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)

    def setText(self, text: str) -> None:  # type: ignore[override]
        self._full_text = str(text or "")
        self.setToolTip(self._full_text)
        super().setText(self._full_text)
        self.update()

    def minimumSizeHint(self) -> QSize:
        hint = super().minimumSizeHint()
        return QSize(0, hint.height())

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setFont(self.font())
        painter.setPen(self.palette().color(self.foregroundRole()))
        fm = QFontMetrics(self.font())
        elided = fm.elidedText(self._full_text, Qt.ElideRight, max(0, self.width()))
        painter.drawText(self.rect(), self.alignment() | Qt.AlignVCenter, elided)
        painter.end()


def _clear_layout(layout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        widget = item.widget()
        if widget is not None:
            widget.setParent(None)
            widget.deleteLater()
        elif item.layout() is not None:
            _clear_layout(item.layout())


class HomePage(QWidget):
    """Functional Home dashboard with quick search, shortcuts, recent searches, and recent downloads."""

    quick_search = Signal(str, str)  # (mode, query_text)
    open_music = Signal()
    open_videos = Signal()
    open_downloads = Signal()
    open_history = Signal()
    replay_search = Signal(object)  # RecentSearch
    open_path = Signal(str)
    artist_opened = Signal(object)  # SearchResult
    artist_favorite_toggled = Signal(object)  # SearchResult
    check_new_releases = Signal()
    album_opened = Signal(object)  # SearchResult
    release_download_requested = Signal(object)  # SearchResult

    def __init__(self, theme_name: str = "dark", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Page")
        self._theme_name = theme_name

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.viewport().setAutoFillBackground(False)

        container = QWidget()
        container.setObjectName("Page")
        self.body = QVBoxLayout(container)
        self.body.setContentsMargins(24, 24, 24, 24)
        self.body.setSpacing(24)

        # Hero card
        hero = QFrame()
        hero.setObjectName("HomeHero")
        hero_layout = QHBoxLayout(hero)
        hero_layout.setContentsMargins(24, 22, 24, 22)
        hero_layout.setSpacing(20)

        self.record = SpinningRecordWidget(72)
        hero_layout.addWidget(self.record, 0, Qt.AlignVCenter)

        hero_text = QVBoxLayout()
        hero_text.setSpacing(6)
        title = QLabel(APP_NAME)
        title.setObjectName("HeroTitle")
        slogan = QLabel("Pick what you love.")
        slogan.setObjectName("Muted")
        hero_text.addWidget(title)
        hero_text.addWidget(slogan)

        quick_row = QHBoxLayout()
        quick_row.setSpacing(8)
        self.quick_input = QLineEdit()
        self.quick_input.setPlaceholderText("Start typing an artist name or video topic...")
        self.quick_input.returnPressed.connect(lambda: self._emit_quick("artist"))
        self.quick_music_btn = QPushButton("Search Music")
        self.quick_music_btn.setObjectName("PrimaryButton")
        self.quick_music_btn.setCursor(Qt.PointingHandCursor)
        self.quick_music_btn.clicked.connect(lambda: self._emit_quick("artist"))
        self.quick_video_btn = QPushButton("Search Videos")
        self.quick_video_btn.setCursor(Qt.PointingHandCursor)
        self.quick_video_btn.clicked.connect(lambda: self._emit_quick("video"))
        quick_row.addWidget(self.quick_input, 1)
        quick_row.addWidget(self.quick_music_btn)
        quick_row.addWidget(self.quick_video_btn)
        hero_text.addSpacing(6)
        hero_text.addLayout(quick_row)

        hero_layout.addLayout(hero_text, 1)
        self.body.addWidget(hero)

        # Shortcuts row
        shortcuts = QHBoxLayout()
        shortcuts.setSpacing(16)
        self.music_shortcut = self._build_shortcut_card(
            "Music",
            "Find artists, albums, and songs to save as tagged MP3 files.",
            "music",
            self.open_music.emit,
        )
        self.video_shortcut = self._build_shortcut_card(
            "Videos",
            "Search YouTube videos or paste URLs to save as MP4 files.",
            "video",
            self.open_videos.emit,
        )
        shortcuts.addWidget(self.music_shortcut, 1)
        shortcuts.addWidget(self.video_shortcut, 1)
        self.body.addLayout(shortcuts)

        # Current activity (hidden when idle)
        self.activity_card = QFrame()
        self.activity_card.setObjectName("SurfaceCard")
        self.activity_card.setVisible(False)
        act_layout = QVBoxLayout(self.activity_card)
        act_layout.setContentsMargins(18, 14, 18, 14)
        act_layout.setSpacing(8)
        act_top = QHBoxLayout()
        act_title = QLabel("Current download activity")
        act_title.setObjectName("SectionTitle")
        self.activity_open_btn = QPushButton("Open queue")
        self.activity_open_btn.setObjectName("GhostButton")
        self.activity_open_btn.setCursor(Qt.PointingHandCursor)
        self.activity_open_btn.clicked.connect(self.open_downloads.emit)
        act_top.addWidget(act_title, 1)
        act_top.addWidget(self.activity_open_btn)
        self.activity_summary = QLabel("")
        self.activity_summary.setObjectName("Muted")
        self.activity_progress = QProgressBar()
        self.activity_progress.setRange(0, 100)
        self.activity_progress.setTextVisible(False)
        act_layout.addLayout(act_top)
        act_layout.addWidget(self.activity_summary)
        act_layout.addWidget(self.activity_progress)
        self.body.addWidget(self.activity_card)

        # Your Artists (remembered downloaded artists with cached catalogs)
        self.saved_artists_section = QWidget()
        self.saved_artists_section.setObjectName("TransparentWidget")
        sa_layout = QVBoxLayout(self.saved_artists_section)
        sa_layout.setContentsMargins(0, 0, 0, 0)
        sa_layout.setSpacing(10)
        sa_header = QHBoxLayout()
        sa_title = QLabel("Your artists")
        sa_title.setObjectName("SectionTitle")
        sa_hint = QLabel("Favorites & downloaded artists")
        sa_hint.setObjectName("SmallMuted")
        self.check_releases_btn = QPushButton("Check for new releases")
        self.check_releases_btn.setCursor(Qt.PointingHandCursor)
        self.check_releases_btn.clicked.connect(self.check_new_releases.emit)
        sa_header.addWidget(sa_title)
        sa_header.addSpacing(8)
        sa_header.addWidget(sa_hint, 1)
        sa_header.addWidget(self.check_releases_btn)
        sa_layout.addLayout(sa_header)

        self.releases_loading_bar = QProgressBar()
        self.releases_loading_bar.setObjectName("LoadingProgressBar")
        self.releases_loading_bar.setRange(0, 0)
        self.releases_loading_bar.setTextVisible(False)
        self.releases_loading_bar.setFixedHeight(4)
        self.releases_loading_bar.setVisible(False)
        sa_layout.addWidget(self.releases_loading_bar)

        self.saved_artists_grid_wrap = QVBoxLayout()
        self.saved_artists_grid_wrap.setContentsMargins(0, 0, 0, 0)
        sa_layout.addLayout(self.saved_artists_grid_wrap)
        self.saved_artists_section.setVisible(False)
        self.body.addWidget(self.saved_artists_section)

        # New Releases feed (populated when "Check for new releases" finds fresh albums/singles)
        self.new_releases_section = QWidget()
        self.new_releases_section.setObjectName("TransparentWidget")
        nr_layout = QVBoxLayout(self.new_releases_section)
        nr_layout.setContentsMargins(0, 0, 0, 0)
        nr_layout.setSpacing(10)
        nr_header = QHBoxLayout()
        nr_title = QLabel("New releases")
        nr_title.setObjectName("SectionTitle")
        self.nr_dismiss_btn = QPushButton("Clear")
        self.nr_dismiss_btn.setObjectName("GhostButton")
        self.nr_dismiss_btn.setCursor(Qt.PointingHandCursor)
        self.nr_dismiss_btn.clicked.connect(lambda: self.update_new_releases([], []))
        nr_header.addWidget(nr_title, 1)
        nr_header.addWidget(self.nr_dismiss_btn)
        nr_layout.addLayout(nr_header)
        self.new_releases_body = QVBoxLayout()
        self.new_releases_body.setSpacing(12)
        nr_layout.addLayout(self.new_releases_body)
        self.new_releases_section.setVisible(False)
        self.body.addWidget(self.new_releases_section)

        # Recent searches section
        self.recent_searches_section = QWidget()
        self.recent_searches_section.setObjectName("TransparentWidget")
        rs_layout = QVBoxLayout(self.recent_searches_section)
        rs_layout.setContentsMargins(0, 0, 0, 0)
        rs_layout.setSpacing(10)
        rs_title = QLabel("Recent searches")
        rs_title.setObjectName("SectionTitle")
        rs_layout.addWidget(rs_title)
        self.recent_searches_grid_wrap = QVBoxLayout()
        self.recent_searches_grid_wrap.setContentsMargins(0, 0, 0, 0)
        rs_layout.addLayout(self.recent_searches_grid_wrap)
        self.recent_searches_section.setVisible(False)
        self.body.addWidget(self.recent_searches_section)

        # Recent downloads section
        self.recent_downloads_section = QWidget()
        self.recent_downloads_section.setObjectName("TransparentWidget")
        rd_layout = QVBoxLayout(self.recent_downloads_section)
        rd_layout.setContentsMargins(0, 0, 0, 0)
        rd_layout.setSpacing(10)
        rd_header = QHBoxLayout()
        rd_title = QLabel("Recent downloads")
        rd_title.setObjectName("SectionTitle")
        view_all_btn = QPushButton("View history")
        view_all_btn.setObjectName("GhostButton")
        view_all_btn.setCursor(Qt.PointingHandCursor)
        view_all_btn.clicked.connect(self.open_history.emit)
        rd_header.addWidget(rd_title, 1)
        rd_header.addWidget(view_all_btn)
        rd_layout.addLayout(rd_header)
        self.recent_downloads_list = QVBoxLayout()
        self.recent_downloads_list.setSpacing(8)
        rd_layout.addLayout(self.recent_downloads_list)
        self.recent_downloads_section.setVisible(False)
        self.body.addWidget(self.recent_downloads_section)

        # Clean first-launch empty state
        self.empty_card = QFrame()
        self.empty_card.setObjectName("SurfaceCard")
        empty_layout = QVBoxLayout(self.empty_card)
        empty_layout.setContentsMargins(20, 18, 20, 18)
        empty_layout.setSpacing(6)
        empty_title = QLabel("Ready when you are")
        empty_title.setObjectName("CardTitle")
        empty_desc = QLabel(
            "Use the search bar above to find artists, albums, songs, or YouTube videos. "
            "Your recent searches and completed downloads will appear here."
        )
        empty_desc.setObjectName("Muted")
        empty_desc.setWordWrap(True)
        empty_layout.addWidget(empty_title)
        empty_layout.addWidget(empty_desc)
        self.body.addWidget(self.empty_card)

        self.body.addStretch(1)
        scroll.setWidget(container)
        outer.addWidget(scroll)

        self.apply_theme(theme_name)

    def _build_shortcut_card(self, title: str, description: str, icon_name: str, callback) -> QFrame:
        card = QFrame()
        card.setObjectName("SurfaceCard")
        layout = QHBoxLayout(card)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(14)

        icon_btn = QPushButton()
        icon_btn.setObjectName("GhostButton")
        icon_btn.setFixedSize(40, 40)
        icon_btn.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        icon_btn.setProperty("_icon_name", icon_name)

        text_col = QVBoxLayout()
        text_col.setSpacing(4)
        t_lbl = QLabel(title)
        t_lbl.setObjectName("CardTitle")
        d_lbl = QLabel(description)
        d_lbl.setObjectName("SmallMuted")
        d_lbl.setWordWrap(True)
        text_col.addWidget(t_lbl)
        text_col.addWidget(d_lbl)

        open_btn = QPushButton("Go →")
        open_btn.setCursor(Qt.PointingHandCursor)
        open_btn.clicked.connect(callback)

        layout.addWidget(icon_btn)
        layout.addLayout(text_col, 1)
        layout.addWidget(open_btn)
        card._icon_btn = icon_btn  # type: ignore[attr-defined]
        return card

    def _emit_quick(self, mode: str) -> None:
        text = self.quick_input.text().strip()
        if text:
            self.quick_search.emit(mode, text)
        elif mode == "video":
            self.open_videos.emit()
        else:
            self.open_music.emit()

    def set_visible_active(self, visible: bool) -> None:
        if visible:
            self.record.start()
        else:
            self.record.stop()

    def set_checking_releases(self, checking: bool) -> None:
        self.releases_loading_bar.setVisible(checking)
        self.check_releases_btn.setEnabled(not checking)
        self.check_releases_btn.setText("Checking..." if checking else "Check for new releases")

    def update_new_releases(self, albums: list[SearchResult], singles: list[SearchResult]) -> None:
        _clear_layout(self.new_releases_body)
        has_any = bool(albums or singles)
        self.new_releases_section.setVisible(has_any)
        if albums:
            grid = ResponsiveGrid(min_card_width=188, spacing=14)
            cards: list[QWidget] = []
            for alb in albums[:12]:
                card = AlbumCard(alb, selected=False, theme_name=self._theme_name)
                card.opened.connect(self.album_opened.emit)
                card.toggled.connect(lambda _id, r=alb: self.release_download_requested.emit(r))
                cards.append(card)
            grid.set_cards(cards)
            self.new_releases_body.addWidget(grid)
        if singles:
            for idx, sng in enumerate(singles[:8], start=1):
                row = SongRow(idx, sng, selected=False, theme_name=self._theme_name)
                row.toggled.connect(lambda _id, r=sng: self.release_download_requested.emit(r))
                self.new_releases_body.addWidget(row)
        self._update_empty_visibility()

    def update_saved_artists(self, artists: list[SearchResult]) -> None:
        _clear_layout(self.saved_artists_grid_wrap)
        visible = bool(artists)
        self.saved_artists_section.setVisible(visible)
        if artists:
            grid = ResponsiveGrid(min_card_width=196, spacing=14)
            cards: list[QWidget] = []
            for art in artists[:8]:
                card = ArtistCard(
                    art,
                    selected=False,
                    theme_name=self._theme_name,
                    is_favorite=bool(art.raw_data.get("_is_favorite")),
                )
                card.select_btn.setVisible(False)
                card.opened.connect(self.artist_opened.emit)
                card.favorite_toggled.connect(self.artist_favorite_toggled.emit)
                cards.append(card)
            grid.set_cards(cards)
            self.saved_artists_grid_wrap.addWidget(grid)
        self._update_empty_visibility()

    def update_recent_searches(self, searches: list[RecentSearch]) -> None:
        _clear_layout(self.recent_searches_grid_wrap)
        visible = bool(searches)
        self.recent_searches_section.setVisible(visible)
        if searches:
            grid = ResponsiveGrid(min_card_width=190, spacing=8)
            pills: list[QWidget] = []
            for item in searches[:6]:
                label = item.label
                if len(label) > 26:
                    label = label[:23].rstrip() + "..."
                pill = QPushButton(f"{label} ({item.mode.title()})")
                pill.setObjectName("FilterPill")
                pill.setToolTip(f"{item.label} ({item.mode.title()})")
                pill.setCursor(Qt.PointingHandCursor)
                pill.clicked.connect(lambda checked=False, s=item: self.replay_search.emit(s))
                pills.append(pill)
            grid.set_cards(pills)
            self.recent_searches_grid_wrap.addWidget(grid)
        self._update_empty_visibility()

    def update_recent_downloads(self, entries: list[HistoryEntry]) -> None:
        _clear_layout(self.recent_downloads_list)
        visible = bool(entries)
        self.recent_downloads_section.setVisible(visible)
        for entry in entries[:3]:
            row_card = QFrame()
            row_card.setObjectName("HistoryRow")
            r = QHBoxLayout(row_card)
            r.setContentsMargins(12, 10, 12, 10)
            r.setSpacing(12)

            art = ArtworkView(
                width=42,
                height=42,
                url=entry.thumbnail_url,
                radius=6,
                placeholder_icon="video" if entry.media_format == "mp4" else "music",
            )
            r.addWidget(art)

            col = QVBoxLayout()
            col.setSpacing(2)
            t = _ElidedLabel(entry.title)
            t.setObjectName("CardTitle")
            sub = _ElidedLabel(f"{entry.artist_or_channel} • {entry.completed_at}".strip(" •"))
            sub.setObjectName("SmallMuted")
            col.addWidget(t)
            col.addWidget(sub)
            r.addLayout(col, 1)

            fmt = QLabel(entry.media_format.upper())
            fmt.setObjectName("FormatPill")
            r.addWidget(fmt)

            existing = [p for p in entry.output_paths if Path(p).exists()]
            if existing:
                open_btn = QPushButton("Open")
                open_btn.setCursor(Qt.PointingHandCursor)
                open_btn.clicked.connect(lambda checked=False, p=existing[0]: self.open_path.emit(p))
                r.addWidget(open_btn)
            elif entry.destination_folder and Path(entry.destination_folder).exists():
                folder_btn = QPushButton("Folder")
                folder_btn.setCursor(Qt.PointingHandCursor)
                folder_btn.clicked.connect(lambda checked=False, p=entry.destination_folder: self.open_path.emit(p))
                r.addWidget(folder_btn)

            self.recent_downloads_list.addWidget(row_card)
        self._update_empty_visibility()

    def update_activity(self, snapshot: QueueSnapshot) -> None:
        active = [it for it in snapshot.items if it.status in {"downloading", "paused", "queued", "waiting"}]
        self.activity_card.setVisible(bool(active))
        if active:
            current = active[0]
            self.activity_summary.setText(
                f"{current.source.title} — {current.detail_message or current.status_message} ({len(active)} in queue)"
            )
            self.activity_progress.setValue(max(0, min(100, int(current.progress or 0))))

    def _update_empty_visibility(self) -> None:
        has_content = (
            self.saved_artists_section.isVisible()
            or self.recent_searches_section.isVisible()
            or self.recent_downloads_section.isVisible()
        )
        self.empty_card.setVisible(not has_content)

    def apply_theme(self, theme_name: str) -> None:
        self._theme_name = theme_name
        palette = get_palette(theme_name)
        self.check_releases_btn.setIcon(get_icon("refresh", color=palette.text_primary, size=14))
        self.check_releases_btn.setIconSize(QSize(14, 14))
        for card in (self.music_shortcut, self.video_shortcut):
            icon_btn = getattr(card, "_icon_btn", None)
            if icon_btn is not None:
                icon_btn.setIcon(get_icon(icon_btn.property("_icon_name"), color=palette.accent, size=22))
                icon_btn.setIconSize(QSize(22, 22))
