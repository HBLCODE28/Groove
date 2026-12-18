from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from music_downloader_app.models import SearchResult
from music_downloader_app.qt_ui.components.cards import SkeletonCard, VideoCard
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


class VideosPage(QWidget):
    """YouTube-inspired responsive video search grid."""

    result_toggled = Signal(str)
    clear_selection = Signal()
    review_downloads = Signal()
    retry_requested = Signal()

    def __init__(self, theme_name: str = "dark", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Page")
        self._theme_name = theme_name
        self._widgets_by_id: dict[str, VideoCard] = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 14)
        root.setSpacing(12)

        header = QHBoxLayout()
        self.title_label = QLabel("Videos")
        self.title_label.setObjectName("PageTitle")
        self.status_label = QLabel("Search YouTube videos or paste a URL above.")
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

        self.show_empty("Find videos", "Search for YouTube videos or paste a direct URL to download as MP4.")

    def show_loading(self) -> None:
        self._widgets_by_id.clear()
        _clear_layout(self.content_layout)
        self.status_label.setText("Searching YouTube videos...")
        self.loading_bar.setVisible(True)
        grid = ResponsiveGrid(min_card_width=284, spacing=16)
        grid.set_cards([SkeletonCard(width=284, thumb_height=148, theme_name=self._theme_name) for _ in range(6)])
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
        self.content_layout.addStretch(1)

    def set_results(self, results: list[SearchResult], selected_ids: set[str]) -> None:
        self._widgets_by_id.clear()
        _clear_layout(self.content_layout)
        self.loading_bar.setVisible(False)

        if not results:
            self.show_empty("No videos found", "Try a different search query or paste a direct YouTube link.")
            self.selection_bar.update_count(0)
            return

        self.status_label.setText(f"{len(results)} video result{'s' if len(results) != 1 else ''}")

        grid = ResponsiveGrid(min_card_width=284, spacing=16)
        cards: list[QWidget] = []
        for res in results:
            card = VideoCard(res, selected=res.id in selected_ids, theme_name=self._theme_name)
            card.toggled.connect(self.result_toggled.emit)
            self._widgets_by_id[res.id] = card
            cards.append(card)
        grid.set_cards(cards)
        self.content_layout.addWidget(grid)
        self.content_layout.addStretch(1)
        self.selection_bar.update_count(len(selected_ids))

    def update_selection(self, selected_ids: set[str]) -> None:
        for result_id, card in self._widgets_by_id.items():
            card.set_selected(result_id in selected_ids)
        self.selection_bar.update_count(len(selected_ids))

    def apply_theme(self, theme_name: str) -> None:
        self._theme_name = theme_name
        for card in self._widgets_by_id.values():
            card.apply_theme(theme_name)
