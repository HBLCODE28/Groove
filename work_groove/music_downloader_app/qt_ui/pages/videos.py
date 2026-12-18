from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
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
from music_downloader_app.qt_ui.icons import get_icon, get_pixmap
from music_downloader_app.qt_ui.theme import get_palette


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
    """Dedicated Videos screen with independent search by Title, Creator, or Link."""

    search_requested = Signal(str, str)  # (mode: "title" | "creator" | "url", query)
    result_toggled = Signal(str)
    clear_selection = Signal()
    review_downloads = Signal()
    retry_requested = Signal()

    def __init__(self, theme_name: str = "dark", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Page")
        self._theme_name = theme_name
        self._search_mode = "title"
        self._mode_pills: dict[str, QPushButton] = {}
        self._widgets_by_id: dict[str, VideoCard] = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 14)
        root.setSpacing(12)

        # Page title & status row
        header = QHBoxLayout()
        self.title_label = QLabel("Videos")
        self.title_label.setObjectName("PageTitle")
        self.status_label = QLabel("")
        self.status_label.setObjectName("Muted")
        header.addWidget(self.title_label)
        header.addSpacing(12)
        header.addWidget(self.status_label, 1)
        root.addLayout(header)

        # Single loading progress bar directly under Videos title
        self.loading_bar = QProgressBar()
        self.loading_bar.setObjectName("LoadingProgressBar")
        self.loading_bar.setRange(0, 0)
        self.loading_bar.setTextVisible(False)
        self.loading_bar.setFixedHeight(4)
        self.loading_bar.setVisible(False)
        root.addWidget(self.loading_bar)

        # Dedicated video search bar (independent of Music search)
        search_card = QFrame()
        search_card.setObjectName("SurfaceCard")
        sc_layout = QVBoxLayout(search_card)
        sc_layout.setContentsMargins(14, 12, 14, 12)
        sc_layout.setSpacing(10)

        input_row = QHBoxLayout()
        input_row.setSpacing(10)

        search_wrap = QFrame()
        search_wrap.setObjectName("SearchFieldWrap")
        sw_layout = QHBoxLayout(search_wrap)
        sw_layout.setContentsMargins(12, 4, 8, 4)
        sw_layout.setSpacing(8)

        self.search_icon_label = QLabel()
        self.search_icon_label.setFixedSize(18, 18)
        sw_layout.addWidget(self.search_icon_label)

        self.video_input = QLineEdit()
        self.video_input.setObjectName("HeaderInput")
        self.video_input.returnPressed.connect(self._emit_search)
        self.video_input.textChanged.connect(self._update_clear_visibility)
        sw_layout.addWidget(self.video_input, 1)

        self.clear_btn = QPushButton()
        self.clear_btn.setObjectName("GhostButton")
        self.clear_btn.setFixedSize(26, 26)
        self.clear_btn.setToolTip("Clear search")
        self.clear_btn.setVisible(False)
        self.clear_btn.clicked.connect(self.video_input.clear)
        sw_layout.addWidget(self.clear_btn)

        input_row.addWidget(search_wrap, 1)

        self.search_btn = QPushButton("Search")
        self.search_btn.setObjectName("PrimaryButton")
        self.search_btn.setCursor(Qt.PointingHandCursor)
        self.search_btn.clicked.connect(self._emit_search)
        input_row.addWidget(self.search_btn)
        sc_layout.addLayout(input_row)

        # Mode pills: By Title | By Creator | By Link
        pill_row = QHBoxLayout()
        pill_row.setSpacing(8)
        for mode_key, label_text in (
            ("title", "By Title"),
            ("creator", "By Creator"),
            ("url", "By Link"),
        ):
            pill = QPushButton(label_text)
            pill.setObjectName("FilterPill")
            pill.setCursor(Qt.PointingHandCursor)
            pill.clicked.connect(lambda checked=False, m=mode_key: self.set_search_mode(m))
            self._mode_pills[mode_key] = pill
            pill_row.addWidget(pill)

        pill_row.addSpacing(8)
        self.mode_hint = QLabel("")
        self.mode_hint.setObjectName("SmallMuted")
        pill_row.addWidget(self.mode_hint, 1)
        sc_layout.addLayout(pill_row)

        root.addWidget(search_card)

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

        self.apply_theme(theme_name)
        self.set_search_mode("title")
        self.show_empty(
            "Find videos",
            "Search any YouTube video by title, by creator/channel name, or by pasting a direct link.",
        )

    @property
    def search_mode(self) -> str:
        return self._search_mode

    def set_search_mode(self, mode: str) -> None:
        if mode not in {"title", "creator", "url"}:
            return
        self._search_mode = mode
        for key, pill in self._mode_pills.items():
            pill.setProperty("active", "true" if key == mode else "false")
            pill.style().unpolish(pill)
            pill.style().polish(pill)

        if mode == "title":
            self.video_input.setPlaceholderText("Search videos by title...")
            self.mode_hint.setText("MP4 downloads — search any video by name")
        elif mode == "creator":
            self.video_input.setPlaceholderText("Search by creator name or @handle...")
            self.mode_hint.setText("MP4 downloads — find videos from a specific channel or creator")
        else:
            self.video_input.setPlaceholderText("Paste a YouTube video or playlist link...")
            self.mode_hint.setText("MP4 downloads — paste a direct YouTube URL")

    def focus_search_input(self) -> None:
        self.video_input.setFocus()

    def set_query(self, query: str, *, mode: str | None = None) -> None:
        if mode in {"title", "creator", "url"}:
            self.set_search_mode(mode)
        self.video_input.setText(query)

    def set_searching(self, busy: bool) -> None:
        self.search_btn.setEnabled(not busy)
        self.search_btn.setText("Searching..." if busy else "Search")

    def _update_clear_visibility(self) -> None:
        self.clear_btn.setVisible(bool(self.video_input.text().strip()))

    def _emit_search(self) -> None:
        self.search_requested.emit(self._search_mode, self.video_input.text().strip())

    def show_loading(self) -> None:
        self._widgets_by_id.clear()
        _clear_layout(self.content_layout)
        self.status_label.setText("Searching videos...")
        self.loading_bar.setVisible(True)
        grid = ResponsiveGrid(min_card_width=284, spacing=16)
        grid.set_cards([SkeletonCard(width=284, thumb_height=148, theme_name=self._theme_name) for _ in range(6)])
        self.content_layout.addWidget(grid)
        self.content_layout.addStretch(1)

    def show_empty(self, title: str, message: str, *, show_retry: bool = False) -> None:
        self._widgets_by_id.clear()
        _clear_layout(self.content_layout)
        self.loading_bar.setVisible(False)
        self.status_label.setText("")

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
            self.show_empty("No videos found", "Try a different title, creator name, or YouTube link.")
            self.selection_bar.update_count(0)
            return

        self.status_label.setText("")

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
        palette = get_palette(theme_name)
        self.search_icon_label.setPixmap(get_pixmap("search", color=palette.text_secondary, size=16))
        self.clear_btn.setIcon(get_icon("close", color=palette.text_secondary, size=14))
        for card in self._widgets_by_id.values():
            card.apply_theme(theme_name)
