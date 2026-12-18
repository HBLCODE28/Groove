from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from music_downloader_app.models import SearchResult
from music_downloader_app.qt_ui.components.cards import (
    AlbumCard,
    ArtistCard,
    SkeletonCard,
    SkeletonRow,
    SongRow,
)
from music_downloader_app.qt_ui.components.flow_grid import ResponsiveGrid
from music_downloader_app.qt_ui.components.selection_bar import SelectionBar
from music_downloader_app.qt_ui.icons import get_icon
from music_downloader_app.qt_ui.theme import get_palette
from music_downloader_app.qt_ui.thumbnails import ArtworkView


def _clear_layout(layout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        widget = item.widget()
        if widget is not None:
            widget.setParent(None)
            widget.deleteLater()
        elif item.layout() is not None:
            _clear_layout(item.layout())


class MusicPage(QWidget):
    """Music search results page with content-specific Artist, Album, and Song views."""

    result_toggled = Signal(str)
    artist_opened = Signal(object)       # SearchResult
    artist_favorite_toggled = Signal(object)  # SearchResult
    album_opened = Signal(object)        # SearchResult
    download_all_artist = Signal(object) # SearchResult
    download_all_album = Signal(object)  # SearchResult
    download_subtitles_song = Signal(object)    # SearchResult
    download_subtitles_album = Signal(object)   # SearchResult
    download_subtitles_artist = Signal(object)  # SearchResult
    back_from_artist = Signal()
    back_from_album = Signal()
    clear_selection = Signal()
    review_downloads = Signal()
    retry_requested = Signal()

    def __init__(self, theme_name: str = "dark", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Page")
        self._theme_name = theme_name
        self._widgets_by_id: dict[str, QWidget] = {}
        self._saved_artists: list[SearchResult] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 14)
        root.setSpacing(12)

        # Page title & status row
        header = QHBoxLayout()
        self.title_label = QLabel("Music")
        self.title_label.setObjectName("PageTitle")
        self.status_label = QLabel("Search for an artist, album, or song above.")
        self.status_label.setObjectName("Muted")
        header.addWidget(self.title_label)
        header.addSpacing(12)
        header.addWidget(self.status_label, 1)
        root.addLayout(header)

        self.loading_bar = QProgressBar()
        self.loading_bar.setObjectName("LoadingProgressBar")
        self.loading_bar.setRange(0, 0)
        self.loading_bar.setTextVisible(False)
        self.loading_bar.setFixedHeight(4)
        self.loading_bar.setVisible(False)
        root.addWidget(self.loading_bar)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.viewport().setAutoFillBackground(False)

        self.container = QWidget()
        self.container.setObjectName("Page")
        self.content_layout = QVBoxLayout(self.container)
        self.content_layout.setContentsMargins(0, 4, 4, 16)
        self.content_layout.setSpacing(16)
        self.scroll.setWidget(self.container)
        root.addWidget(self.scroll, 1)

        self.selection_bar = SelectionBar()
        self.selection_bar.clear_requested.connect(self.clear_selection.emit)
        self.selection_bar.review_requested.connect(self.review_downloads.emit)
        root.addWidget(self.selection_bar)

        self.show_empty("Discover music", "Use the search bar above to find artists, albums, or songs.")

    def set_loading(self, active: bool, status_text: str | None = None) -> None:
        self.loading_bar.setVisible(active)
        if status_text is not None:
            self.status_label.setText(status_text)

    def set_saved_artists(self, artists: list[SearchResult]) -> None:
        self._saved_artists = list(artists)

    def show_loading(self, mode: str) -> None:
        self._widgets_by_id.clear()
        _clear_layout(self.content_layout)
        self.loading_bar.setVisible(True)
        self.status_label.setText("Searching music catalogs...")
        if mode == "song":
            for _ in range(6):
                self.content_layout.addWidget(SkeletonRow(theme_name=self._theme_name))
        else:
            grid = ResponsiveGrid(min_card_width=192, spacing=16)
            grid.set_cards([SkeletonCard(width=188, thumb_height=148, theme_name=self._theme_name) for _ in range(8)])
            self.content_layout.addWidget(grid)
        self.content_layout.addStretch(1)

    def show_empty(self, title: str, message: str, *, show_retry: bool = False) -> None:
        self._widgets_by_id.clear()
        _clear_layout(self.content_layout)
        self.loading_bar.setVisible(False)
        self.status_label.setText(message)

        card = QFrame()
        card.setObjectName("SurfaceCard")
        c = QVBoxLayout(card)
        c.setContentsMargins(24, 24, 24, 24)
        c.setSpacing(8)
        t = QLabel(title)
        t.setObjectName("SectionTitle")
        m = QLabel(message)
        m.setObjectName("Muted")
        m.setWordWrap(True)
        c.addWidget(t)
        c.addWidget(m)
        if show_retry:
            retry_btn = QPushButton("Retry search")
            retry_btn.setObjectName("PrimaryButton")
            retry_btn.setCursor(Qt.PointingHandCursor)
            retry_btn.clicked.connect(self.retry_requested.emit)
            c.addSpacing(4)
            c.addWidget(retry_btn, 0, Qt.AlignLeft)
        self.content_layout.addWidget(card)

        if self._saved_artists and not show_retry:
            sec = QLabel("Your artists")
            sec.setObjectName("SectionTitle")
            self.content_layout.addWidget(sec)
            grid = ResponsiveGrid(min_card_width=196, spacing=16)
            cards: list[QWidget] = []
            for art in self._saved_artists[:8]:
                ac = ArtistCard(
                    art,
                    selected=False,
                    theme_name=self._theme_name,
                    is_favorite=bool(art.raw_data.get("_is_favorite")),
                )
                ac.select_btn.setVisible(False)
                ac.opened.connect(self.artist_opened.emit)
                ac.favorite_toggled.connect(self.artist_favorite_toggled.emit)
                cards.append(ac)
            grid.set_cards(cards)
            self.content_layout.addWidget(grid)

        self.content_layout.addStretch(1)

    def set_results(self, results: list[SearchResult], selected_ids: set[str], mode: str) -> None:
        self._widgets_by_id.clear()
        _clear_layout(self.content_layout)
        self.loading_bar.setVisible(False)

        if not results:
            self.show_empty("No results found", "Try a different artist, album, or song spelling.")
            self.selection_bar.update_count(0)
            return

        self.status_label.setText(f"{len(results)} result{'s' if len(results) != 1 else ''}")

        artists = [r for r in results if r.result_type == "Artist"]
        albums = [r for r in results if r.result_type == "Album"]
        songs = [r for r in results if r.result_type == "Song"]

        if artists:
            sec = QLabel("Artists")
            sec.setObjectName("SectionTitle")
            self.content_layout.addWidget(sec)
            grid = ResponsiveGrid(min_card_width=196, spacing=16)
            cards: list[QWidget] = []
            for res in artists:
                card = ArtistCard(
                    res,
                    selected=res.id in selected_ids,
                    theme_name=self._theme_name,
                    is_favorite=bool(res.raw_data.get("_is_favorite")),
                )
                card.toggled.connect(self.result_toggled.emit)
                card.opened.connect(self.artist_opened.emit)
                card.favorite_toggled.connect(self.artist_favorite_toggled.emit)
                self._widgets_by_id[res.id] = card
                cards.append(card)
            grid.set_cards(cards)
            self.content_layout.addWidget(grid)

        if albums:
            sec = QLabel("Albums")
            sec.setObjectName("SectionTitle")
            self.content_layout.addWidget(sec)
            grid = ResponsiveGrid(min_card_width=188, spacing=16)
            cards = []
            for res in albums:
                card = AlbumCard(res, selected=res.id in selected_ids, theme_name=self._theme_name)
                card.toggled.connect(self.result_toggled.emit)
                card.opened.connect(self.album_opened.emit)
                self._widgets_by_id[res.id] = card
                cards.append(card)
            grid.set_cards(cards)
            self.content_layout.addWidget(grid)

        if songs:
            sec = QLabel("Songs")
            sec.setObjectName("SectionTitle")
            self.content_layout.addWidget(sec)

            # Column header for track list
            col_hdr = QHBoxLayout()
            col_hdr.setContentsMargins(12, 0, 12, 4)
            col_hdr.setSpacing(12)
            h_num = QLabel("#")
            h_num.setObjectName("SmallMuted")
            h_num.setFixedWidth(26)
            h_num.setAlignment(Qt.AlignRight)
            h_art = QLabel("")
            h_art.setFixedWidth(42)
            h_title = QLabel("Title")
            h_title.setObjectName("SmallMuted")
            h_album = QLabel("Album")
            h_album.setObjectName("SmallMuted")
            h_dur = QLabel("Duration")
            h_dur.setObjectName("SmallMuted")
            h_dur.setFixedWidth(54)
            h_dur.setAlignment(Qt.AlignRight)
            h_add = QLabel("")
            h_add.setFixedWidth(28)
            col_hdr.addWidget(h_num)
            col_hdr.addWidget(h_art)
            col_hdr.addWidget(h_title, 3)
            col_hdr.addWidget(h_album, 2)
            col_hdr.addWidget(h_dur)
            col_hdr.addWidget(h_add)
            self.content_layout.addLayout(col_hdr)

            list_wrap = QVBoxLayout()
            list_wrap.setSpacing(4)
            for idx, res in enumerate(songs, start=1):
                row = SongRow(idx, res, selected=res.id in selected_ids, theme_name=self._theme_name)
                row.toggled.connect(self.result_toggled.emit)
                row.subtitles_requested.connect(self.download_subtitles_song.emit)
                self._widgets_by_id[res.id] = row
                list_wrap.addWidget(row)
            self.content_layout.addLayout(list_wrap)

        self.content_layout.addStretch(1)
        self.selection_bar.update_count(len(selected_ids))

    def show_artist_loading(self, artist: SearchResult) -> None:
        self._widgets_by_id.clear()
        _clear_layout(self.content_layout)
        self.loading_bar.setVisible(True)
        self.status_label.setText(f"Loading albums and singles for {artist.title}...")
        self._add_artist_header(artist, allow_download_all=False)
        grid = ResponsiveGrid(min_card_width=188, spacing=16)
        grid.set_cards([SkeletonCard(width=188, thumb_height=148, theme_name=self._theme_name) for _ in range(6)])
        self.content_layout.addWidget(grid)
        self.content_layout.addStretch(1)

    def show_artist_detail(
        self,
        artist: SearchResult,
        albums: list[SearchResult],
        singles: list[SearchResult],
        selected_ids: set[str],
        *,
        checking_updates: bool = False,
    ) -> None:
        self._widgets_by_id.clear()
        _clear_layout(self.content_layout)
        self.loading_bar.setVisible(checking_updates)
        self.status_label.setText("Checking for new releases..." if checking_updates else "")
        self._add_artist_header(artist, allow_download_all=True)

        if albums:
            sec = QLabel("Albums & EPs")
            sec.setObjectName("SectionTitle")
            self.content_layout.addWidget(sec)
            grid = ResponsiveGrid(min_card_width=188, spacing=16)
            cards: list[QWidget] = []
            for res in albums:
                card = AlbumCard(res, selected=res.id in selected_ids, theme_name=self._theme_name)
                card.toggled.connect(self.result_toggled.emit)
                card.opened.connect(self.album_opened.emit)
                self._widgets_by_id[res.id] = card
                cards.append(card)
            grid.set_cards(cards)
            self.content_layout.addWidget(grid)

        if singles:
            sec = QLabel("Singles & Tracks")
            sec.setObjectName("SectionTitle")
            self.content_layout.addWidget(sec)
            list_wrap = QVBoxLayout()
            list_wrap.setSpacing(4)
            for idx, res in enumerate(singles, start=1):
                row = SongRow(idx, res, selected=res.id in selected_ids, theme_name=self._theme_name)
                row.toggled.connect(self.result_toggled.emit)
                row.subtitles_requested.connect(self.download_subtitles_song.emit)
                self._widgets_by_id[res.id] = row
                list_wrap.addWidget(row)
            self.content_layout.addLayout(list_wrap)

        if not albums and not singles:
            empty = QFrame()
            empty.setObjectName("SurfaceCard")
            el = QVBoxLayout(empty)
            el.setContentsMargins(20, 18, 20, 18)
            el.addWidget(QLabel("No albums or singles were found for this artist. You can still click 'Download all' to check YouTube covers/tracks."))
            self.content_layout.addWidget(empty)

        self.content_layout.addStretch(1)
        self.selection_bar.update_count(len(selected_ids))

    def _add_artist_header(self, artist: SearchResult, *, allow_download_all: bool) -> None:
        palette = get_palette(self._theme_name)

        back_row = QHBoxLayout()
        back_btn = QPushButton("Back to results")
        back_btn.setObjectName("GhostButton")
        back_btn.setCursor(Qt.PointingHandCursor)
        back_btn.setIcon(get_icon("arrow_left", color=palette.text_secondary, size=16))
        back_btn.setIconSize(QSize(16, 16))
        back_btn.clicked.connect(self.back_from_artist.emit)
        back_row.addWidget(back_btn)
        back_row.addStretch(1)
        self.content_layout.addLayout(back_row)

        hero = QFrame()
        hero.setObjectName("HomeHero")
        hl = QHBoxLayout(hero)
        hl.setContentsMargins(20, 18, 20, 18)
        hl.setSpacing(18)

        art = ArtworkView(width=96, height=96, url=artist.thumbnail_url, circle=True, placeholder_icon="user")
        hl.addWidget(art)

        col = QVBoxLayout()
        col.setSpacing(4)
        name_lbl = QLabel(artist.title)
        name_lbl.setObjectName("PageTitle")
        sub_lbl = QLabel(artist.subtitle or "Artist")
        sub_lbl.setObjectName("Muted")
        col.addWidget(name_lbl)
        col.addWidget(sub_lbl)
        if artist.description and artist.description != "No description available.":
            desc = QLabel(artist.description)
            desc.setObjectName("SmallMuted")
            desc.setWordWrap(True)
            col.addWidget(desc)
        hl.addLayout(col, 1)

        is_fav = bool(artist.raw_data.get("_is_favorite"))
        fav_btn = QPushButton("Favorited" if is_fav else "Favorite")
        fav_btn.setCursor(Qt.PointingHandCursor)
        fav_btn.setIcon(
            get_icon("star_filled" if is_fav else "star", color="#F59E0B" if is_fav else palette.text_secondary, size=16)
        )
        fav_btn.setIconSize(QSize(16, 16))

        def _toggle_header_fav() -> None:
            new_state = not bool(artist.raw_data.get("_is_favorite"))
            artist.raw_data["_is_favorite"] = new_state
            fav_btn.setText("Favorited" if new_state else "Favorite")
            fav_btn.setIcon(
                get_icon(
                    "star_filled" if new_state else "star",
                    color="#F59E0B" if new_state else palette.text_secondary,
                    size=16,
                )
            )
            self.artist_favorite_toggled.emit(artist)

        fav_btn.clicked.connect(_toggle_header_fav)
        hl.addWidget(fav_btn, 0, Qt.AlignVCenter)

        artist_missing_subs = int(artist.raw_data.get("_missing_subs_count") or 0)
        if allow_download_all and artist_missing_subs > 0:
            subs_btn = QPushButton(f"Subtitles only ({artist_missing_subs})")
            subs_btn.setCursor(Qt.PointingHandCursor)
            subs_btn.setIcon(get_icon("subtitles", color=palette.text_secondary, size=16))
            subs_btn.setIconSize(QSize(16, 16))
            subs_btn.setToolTip("Download missing .srt subtitles for already downloaded songs by this artist")

            def _on_artist_subs(_checked: bool = False, btn: QPushButton = subs_btn) -> None:
                btn.setEnabled(False)
                btn.setText("Fetching subtitles...")
                self.download_subtitles_artist.emit(artist)

            subs_btn.clicked.connect(_on_artist_subs)
            hl.addWidget(subs_btn, 0, Qt.AlignVCenter)

        dl_all_btn = QPushButton("Download all")
        dl_all_btn.setObjectName("PrimaryButton")
        dl_all_btn.setCursor(Qt.PointingHandCursor)
        dl_all_btn.setEnabled(allow_download_all)
        dl_all_btn.setIcon(get_icon("download", color="#FFFFFF", size=16))
        dl_all_btn.setIconSize(QSize(16, 16))
        dl_all_btn.clicked.connect(lambda: self.download_all_artist.emit(artist))
        hl.addWidget(dl_all_btn, 0, Qt.AlignVCenter)

        self.content_layout.addWidget(hero)

    def show_album_loading(self, album: SearchResult, *, back_label: str = "Back to results") -> None:
        self._widgets_by_id.clear()
        _clear_layout(self.content_layout)
        self.loading_bar.setVisible(True)
        self.status_label.setText(f"Loading tracklist for {album.title}...")
        self._add_album_header(album, track_count=None, total_duration="", back_label=back_label, allow_actions=False)
        for _ in range(7):
            self.content_layout.addWidget(SkeletonRow(theme_name=self._theme_name))
        self.content_layout.addStretch(1)

    def show_album_detail(
        self,
        album: SearchResult,
        tracks: list[SearchResult],
        selected_ids: set[str],
        *,
        back_label: str = "Back to results",
        total_duration: str = "",
    ) -> None:
        self._widgets_by_id.clear()
        _clear_layout(self.content_layout)
        self.loading_bar.setVisible(False)
        self.status_label.setText("")
        owned_count = sum(1 for t in tracks if t.raw_data.get("_owned"))
        missing_count = max(0, len(tracks) - owned_count)
        missing_subs_count = sum(
            1 for t in tracks if t.raw_data.get("_owned") and t.raw_data.get("_missing_subtitles")
        )
        self._add_album_header(
            album,
            track_count=len(tracks),
            owned_count=owned_count,
            missing_count=missing_count,
            missing_subs_count=missing_subs_count,
            total_duration=total_duration,
            back_label=back_label,
            allow_actions=bool(tracks),
        )

        if tracks:
            col_hdr = QHBoxLayout()
            col_hdr.setContentsMargins(12, 4, 12, 4)
            col_hdr.setSpacing(12)
            h_num = QLabel("#")
            h_num.setObjectName("SmallMuted")
            h_num.setFixedWidth(26)
            h_num.setAlignment(Qt.AlignRight)
            h_art = QLabel("")
            h_art.setFixedWidth(42)
            h_title = QLabel("Title")
            h_title.setObjectName("SmallMuted")
            h_album = QLabel("Album")
            h_album.setObjectName("SmallMuted")
            h_dur = QLabel("Duration")
            h_dur.setObjectName("SmallMuted")
            h_dur.setFixedWidth(54)
            h_dur.setAlignment(Qt.AlignRight)
            h_add = QLabel("")
            h_add.setFixedWidth(28)
            col_hdr.addWidget(h_num)
            col_hdr.addWidget(h_art)
            col_hdr.addWidget(h_title, 3)
            col_hdr.addWidget(h_album, 2)
            col_hdr.addWidget(h_dur)
            col_hdr.addWidget(h_add)
            self.content_layout.addLayout(col_hdr)

            list_wrap = QVBoxLayout()
            list_wrap.setSpacing(4)
            for idx, track in enumerate(tracks, start=1):
                pos = int(track.raw_data.get("_track_number") or idx)
                row = SongRow(pos, track, selected=track.id in selected_ids, theme_name=self._theme_name)
                row.toggled.connect(self.result_toggled.emit)
                row.subtitles_requested.connect(self.download_subtitles_song.emit)
                self._widgets_by_id[track.id] = row
                list_wrap.addWidget(row)
            self.content_layout.addLayout(list_wrap)
        else:
            empty = QFrame()
            empty.setObjectName("SurfaceCard")
            el = QVBoxLayout(empty)
            el.setContentsMargins(20, 18, 20, 18)
            el.addWidget(QLabel("Could not load tracks for this album."))
            self.content_layout.addWidget(empty)

        self.content_layout.addStretch(1)
        self.selection_bar.update_count(len(selected_ids))

    def _add_album_header(
        self,
        album: SearchResult,
        *,
        track_count: int | None,
        owned_count: int = 0,
        missing_count: int = 0,
        missing_subs_count: int = 0,
        total_duration: str,
        back_label: str,
        allow_actions: bool,
    ) -> None:
        palette = get_palette(self._theme_name)

        back_row = QHBoxLayout()
        back_btn = QPushButton(back_label)
        back_btn.setObjectName("GhostButton")
        back_btn.setCursor(Qt.PointingHandCursor)
        back_btn.setIcon(get_icon("arrow_left", color=palette.text_secondary, size=16))
        back_btn.setIconSize(QSize(16, 16))
        back_btn.clicked.connect(self.back_from_album.emit)
        back_row.addWidget(back_btn)
        back_row.addStretch(1)
        self.content_layout.addLayout(back_row)

        hero = QFrame()
        hero.setObjectName("HomeHero")
        hl = QHBoxLayout(hero)
        hl.setContentsMargins(22, 20, 22, 20)
        hl.setSpacing(20)

        art = ArtworkView(
            width=144,
            height=144,
            url=album.thumbnail_url,
            circle=False,
            radius=10,
            placeholder_icon="disc",
        )
        hl.addWidget(art)

        col = QVBoxLayout()
        col.setSpacing(6)
        kind = str(album.raw_data.get("_requested_type") or album.raw_data.get("primary-type") or "ALBUM").upper()
        kind_lbl = QLabel(kind)
        kind_lbl.setObjectName("SmallMuted")
        col.addWidget(kind_lbl)

        title_lbl = QLabel(album.title)
        title_lbl.setObjectName("PageTitle")
        title_lbl.setWordWrap(True)
        col.addWidget(title_lbl)

        year = str(album.raw_data.get("first-release-date") or "")[:4]
        meta_parts = [p for p in (album.artist_name or "", year) if p]
        if track_count is not None:
            meta_parts.append(f"{track_count} song{'s' if track_count != 1 else ''}")
        if total_duration:
            meta_parts.append(total_duration)
        meta_lbl = QLabel(" • ".join(meta_parts) or "Album")
        meta_lbl.setObjectName("Muted")
        col.addWidget(meta_lbl)

        if track_count is not None and track_count > 0:
            if missing_count == 0:
                status_pill = QLabel("Full album in library")
                status_pill.setObjectName("OwnedPill")
            elif owned_count > 0:
                status_pill = QLabel(
                    f"{missing_count} song{'s' if missing_count != 1 else ''} not in library ({owned_count}/{track_count} owned)"
                )
                status_pill.setObjectName("MissingPill")
            else:
                status_pill = QLabel(f"{missing_count} song{'s' if missing_count != 1 else ''} not in library")
                status_pill.setObjectName("MissingPill")
            status_pill.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
            col.addWidget(status_pill)

        col.addSpacing(6)
        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)

        if track_count is not None and track_count > 0 and missing_count == 0:
            dl_label = "Full album in library"
            dl_enabled = False
        elif track_count is not None and owned_count > 0 and missing_count > 0:
            dl_label = f"Download missing ({missing_count})"
            dl_enabled = allow_actions
        else:
            dl_label = "Download all"
            dl_enabled = allow_actions

        dl_all_btn = QPushButton(dl_label)
        dl_all_btn.setObjectName("PrimaryButton")
        dl_all_btn.setCursor(Qt.PointingHandCursor)
        dl_all_btn.setEnabled(dl_enabled)
        dl_all_btn.setIcon(get_icon("download", color="#FFFFFF", size=16))
        dl_all_btn.setIconSize(QSize(16, 16))
        dl_all_btn.clicked.connect(lambda: self.download_all_album.emit(album))
        btn_row.addWidget(dl_all_btn)

        if allow_actions and missing_subs_count > 0:
            subs_btn = QPushButton(f"Download subtitles only ({missing_subs_count})")
            subs_btn.setCursor(Qt.PointingHandCursor)
            subs_btn.setIcon(get_icon("subtitles", color=palette.text_secondary, size=16))
            subs_btn.setIconSize(QSize(16, 16))
            subs_btn.setToolTip("Download missing .srt subtitles for already downloaded songs in this album")

            def _on_album_subs(_checked: bool = False, btn: QPushButton = subs_btn) -> None:
                btn.setEnabled(False)
                btn.setText("Fetching subtitles...")
                self.download_subtitles_album.emit(album)

            subs_btn.clicked.connect(_on_album_subs)
            btn_row.addWidget(subs_btn)

        btn_row.addStretch(1)
        col.addLayout(btn_row)
        hl.addLayout(col, 1)

        self.content_layout.addWidget(hero)

    def update_selection(self, selected_ids: set[str], *, busy: bool = False) -> None:
        """Update selected state in place without rebuilding any cards or rows."""
        for result_id, widget in self._widgets_by_id.items():
            if hasattr(widget, "set_selected"):
                widget.set_selected(result_id in selected_ids)  # type: ignore[attr-defined]
        self.selection_bar.update_count(len(selected_ids), busy=busy)

    def apply_theme(self, theme_name: str) -> None:
        self._theme_name = theme_name
        for widget in self._widgets_by_id.values():
            if hasattr(widget, "apply_theme"):
                widget.apply_theme(theme_name)  # type: ignore[attr-defined]
