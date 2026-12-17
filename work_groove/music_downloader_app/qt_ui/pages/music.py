from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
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
    clear_selection = Signal()
    review_downloads = Signal()
    retry_requested = Signal()

    def __init__(self, theme_name: str = "dark", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Page")
        self._theme_name = theme_name
        self._widgets_by_id: dict[str, QWidget] = {}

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

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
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

    def show_loading(self, mode: str) -> None:
        self._widgets_by_id.clear()
        _clear_layout(self.content_layout)
        self.status_label.setText("Searching music catalogs...")
        if mode == "song":
            for _ in range(6):
                self.content_layout.addWidget(SkeletonRow())
        else:
            grid = ResponsiveGrid(min_card_width=192, spacing=16)
            grid.set_cards([SkeletonCard(width=188, thumb_height=148) for _ in range(8)])
            self.content_layout.addWidget(grid)
        self.content_layout.addStretch(1)

    def show_empty(self, title: str, message: str, *, show_retry: bool = False) -> None:
        self._widgets_by_id.clear()
        _clear_layout(self.content_layout)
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
        self.content_layout.addStretch(1)

    def set_results(self, results: list[SearchResult], selected_ids: set[str], mode: str) -> None:
        self._widgets_by_id.clear()
        _clear_layout(self.content_layout)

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
                card = ArtistCard(res, selected=res.id in selected_ids, theme_name=self._theme_name)
                card.toggled.connect(self.result_toggled.emit)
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
                self._widgets_by_id[res.id] = row
                list_wrap.addWidget(row)
            self.content_layout.addLayout(list_wrap)

        self.content_layout.addStretch(1)
        self.selection_bar.update_count(len(selected_ids))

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
