from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from music_downloader_app.models import HistoryEntry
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


class HistoryPage(QWidget):
    """Persistent download history with Music/Video filters, search, and safe entry removal."""

    open_path_requested = Signal(str)
    remove_entry_requested = Signal(str)

    def __init__(self, theme_name: str = "dark", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Page")
        self._theme_name = theme_name
        self._entries: list[HistoryEntry] = []
        self._filter = "all"
        self._pills: dict[str, QPushButton] = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 14)
        root.setSpacing(14)

        top = QHBoxLayout()
        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        title = QLabel("History")
        title.setObjectName("PageTitle")
        self.subtitle_label = QLabel("Completed downloads saved on this device.")
        self.subtitle_label.setObjectName("Muted")
        title_col.addWidget(title)
        title_col.addWidget(self.subtitle_label)
        top.addLayout(title_col, 1)
        root.addLayout(top)

        controls = QHBoxLayout()
        controls.setSpacing(8)
        for key, text in (("all", "All"), ("mp3", "Music"), ("mp4", "Videos")):
            pill = QPushButton(text)
            pill.setObjectName("FilterPill")
            pill.setCursor(Qt.PointingHandCursor)
            pill.clicked.connect(lambda checked=False, k=key: self._set_filter(k))
            self._pills[key] = pill
            controls.addWidget(pill)

        controls.addSpacing(12)
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Filter history by title or artist...")
        self.search_input.textChanged.connect(self._render)
        controls.addWidget(self.search_input, 1)
        root.addLayout(controls)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.viewport().setAutoFillBackground(False)

        self.container = QWidget()
        self.container.setObjectName("Page")
        self.list_layout = QVBoxLayout(self.container)
        self.list_layout.setContentsMargins(0, 0, 4, 16)
        self.list_layout.setSpacing(8)
        self.scroll.setWidget(self.container)
        root.addWidget(self.scroll, 1)

        self._set_filter("all")

    def set_entries(self, entries: list[HistoryEntry]) -> None:
        self._entries = list(entries)
        self._render()

    def _set_filter(self, filter_key: str) -> None:
        self._filter = filter_key
        for key, pill in self._pills.items():
            pill.setProperty("active", "true" if key == filter_key else "false")
            pill.style().unpolish(pill)
            pill.style().polish(pill)
        self._render()

    def _render(self) -> None:
        _clear_layout(self.list_layout)
        palette = get_palette(self._theme_name)
        query = self.search_input.text().strip().lower()

        filtered = []
        for entry in self._entries:
            if self._filter != "all" and entry.media_format != self._filter:
                continue
            if query:
                haystack = f"{entry.title} {entry.artist_or_channel} {entry.media_format}".lower()
                if query not in haystack:
                    continue
            filtered.append(entry)

        self.subtitle_label.setText(
            f"{len(filtered)} completed download{'s' if len(filtered) != 1 else ''} "
            "(removing entries here never deletes your files)"
        )

        if not filtered:
            empty = QFrame()
            empty.setObjectName("SurfaceCard")
            el = QVBoxLayout(empty)
            el.setContentsMargins(24, 24, 24, 24)
            el.setSpacing(6)
            et = QLabel("No matching history" if self._entries else "No download history yet")
            et.setObjectName("SectionTitle")
            em = QLabel(
                "Try clearing your filter."
                if self._entries
                else "Completed MP3 and MP4 downloads will automatically appear here."
            )
            em.setObjectName("Muted")
            el.addWidget(et)
            el.addWidget(em)
            self.list_layout.addWidget(empty)
            self.list_layout.addStretch(1)
            return

        for entry in filtered:
            row = QFrame()
            row.setObjectName("HistoryRow")
            r = QHBoxLayout(row)
            r.setContentsMargins(12, 10, 12, 10)
            r.setSpacing(12)

            art = ArtworkView(
                width=46,
                height=46,
                url=entry.thumbnail_url,
                radius=8,
                placeholder_icon="video" if entry.media_format == "mp4" else "music",
            )
            r.addWidget(art)

            col = QVBoxLayout()
            col.setSpacing(2)
            t = QLabel(entry.title)
            t.setObjectName("CardTitle")
            meta_parts = [p for p in (entry.artist_or_channel, entry.completed_at) if p]
            sub = QLabel(" • ".join(meta_parts))
            sub.setObjectName("SmallMuted")
            col.addWidget(t)
            col.addWidget(sub)

            existing_files = [p for p in entry.output_paths if Path(p).exists()]
            folder_target = (
                str(Path(existing_files[0]).parent)
                if existing_files
                else (entry.destination_folder if entry.destination_folder and Path(entry.destination_folder).exists() else "")
            )
            if not existing_files and entry.output_paths:
                missing_lbl = QLabel("File moved or not found on disk")
                missing_lbl.setObjectName("SmallMuted")
                col.addWidget(missing_lbl)

            r.addLayout(col, 1)

            fmt = QLabel(entry.media_format.upper())
            fmt.setObjectName("FormatPill")
            r.addWidget(fmt)

            if existing_files:
                open_btn = QPushButton("Open")
                open_btn.setCursor(Qt.PointingHandCursor)
                open_btn.clicked.connect(lambda checked=False, p=existing_files[0]: self.open_path_requested.emit(p))
                r.addWidget(open_btn)

            if folder_target:
                folder_btn = QPushButton()
                folder_btn.setObjectName("GhostButton")
                folder_btn.setFixedSize(34, 34)
                folder_btn.setToolTip("Open containing folder")
                folder_btn.setCursor(Qt.PointingHandCursor)
                folder_btn.setIcon(get_icon("folder", color=palette.text_secondary, size=16))
                folder_btn.setIconSize(QSize(16, 16))
                folder_btn.clicked.connect(lambda checked=False, p=folder_target: self.open_path_requested.emit(p))
                r.addWidget(folder_btn)

            remove_btn = QPushButton()
            remove_btn.setObjectName("GhostButton")
            remove_btn.setFixedSize(34, 34)
            remove_btn.setToolTip("Remove from history (keeps files on disk)")
            remove_btn.setCursor(Qt.PointingHandCursor)
            remove_btn.setIcon(get_icon("trash", color=palette.text_secondary, size=15))
            remove_btn.setIconSize(QSize(15, 15))
            remove_btn.clicked.connect(lambda checked=False, eid=entry.id: self.remove_entry_requested.emit(eid))
            r.addWidget(remove_btn)

            self.list_layout.addWidget(row)

        self.list_layout.addStretch(1)

    def apply_theme(self, theme_name: str) -> None:
        self._theme_name = theme_name
        self._render()
