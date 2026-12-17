from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QProgressBar, QPushButton, QVBoxLayout, QWidget

from music_downloader_app.models import DownloadQueueItem
from music_downloader_app.qt_ui.icons import get_icon
from music_downloader_app.qt_ui.theme import get_palette
from music_downloader_app.qt_ui.thumbnails import ArtworkView


class DownloadRow(QFrame):
    """In-place updatable download queue item row."""

    cancel_requested = Signal(str)
    retry_requested = Signal(str)
    open_path_requested = Signal(str)

    def __init__(self, item: DownloadQueueItem, theme_name: str = "dark", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("DownloadRow")
        self.item_id = item.id
        self._theme_name = theme_name
        self._primary_file: str | None = None
        self._folder_path: str = str(item.destination_folder)

        root = QHBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(14)

        self.artwork = ArtworkView(
            width=52,
            height=52,
            url=item.source.thumbnail_url,
            radius=8,
            placeholder_icon="video" if item.source.result_type == "Video" else "music",
        )
        root.addWidget(self.artwork)

        center = QVBoxLayout()
        center.setSpacing(6)

        top = QHBoxLayout()
        top.setSpacing(8)
        self.title_label = QLabel(item.source.title)
        self.title_label.setObjectName("CardTitle")
        self.format_pill = QLabel("")
        self.format_pill.setObjectName("FormatPill")
        self.status_pill = QLabel("")
        self.status_pill.setObjectName("StatusPill")

        top.addWidget(self.title_label, 1)
        top.addWidget(self.format_pill)
        top.addWidget(self.status_pill)
        center.addLayout(top)

        bar_row = QHBoxLayout()
        bar_row.setSpacing(10)
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setTextVisible(False)
        self.pct_label = QLabel("0%")
        self.pct_label.setObjectName("SmallMuted")
        self.pct_label.setFixedWidth(36)
        self.pct_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        bar_row.addWidget(self.progress_bar, 1)
        bar_row.addWidget(self.pct_label)
        center.addLayout(bar_row)

        self.detail_label = QLabel("")
        self.detail_label.setObjectName("SmallMuted")
        self.detail_label.setWordWrap(True)
        center.addWidget(self.detail_label)

        root.addLayout(center, 1)

        actions = QHBoxLayout()
        actions.setSpacing(6)

        self.open_file_btn = QPushButton("Open")
        self.open_file_btn.setCursor(Qt.PointingHandCursor)
        self.open_file_btn.setVisible(False)
        self.open_file_btn.clicked.connect(self._on_open_file)

        self.open_folder_btn = QPushButton()
        self.open_folder_btn.setObjectName("GhostButton")
        self.open_folder_btn.setFixedSize(34, 34)
        self.open_folder_btn.setToolTip("Open containing folder")
        self.open_folder_btn.setCursor(Qt.PointingHandCursor)
        self.open_folder_btn.setVisible(False)
        self.open_folder_btn.clicked.connect(self._on_open_folder)

        self.retry_btn = QPushButton("Retry")
        self.retry_btn.setCursor(Qt.PointingHandCursor)
        self.retry_btn.setVisible(False)
        self.retry_btn.clicked.connect(lambda: self.retry_requested.emit(self.item_id))

        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setObjectName("DangerButton")
        self.cancel_btn.setCursor(Qt.PointingHandCursor)
        self.cancel_btn.clicked.connect(lambda: self.cancel_requested.emit(self.item_id))

        actions.addWidget(self.open_file_btn)
        actions.addWidget(self.open_folder_btn)
        actions.addWidget(self.retry_btn)
        actions.addWidget(self.cancel_btn)
        root.addLayout(actions)

        self.update_item(item)

    def _on_open_file(self) -> None:
        if self._primary_file:
            self.open_path_requested.emit(self._primary_file)

    def _on_open_folder(self) -> None:
        target = str(Path(self._primary_file).parent) if self._primary_file else self._folder_path
        if target:
            self.open_path_requested.emit(target)

    def update_item(self, item: DownloadQueueItem) -> None:
        palette = get_palette(self._theme_name)
        self.title_label.setText(item.source.title)
        self.artwork.set_url(item.source.thumbnail_url)

        fmt = "MP4" if item.source.result_type == "Video" or item.source.raw_data.get("_media_format") == "mp4" else "MP3"
        self.format_pill.setText(fmt)

        status = item.status
        self.status_pill.setText(status.upper())
        status_colors = {
            "downloading": (palette.accent_secondary, "#FFFFFF"),
            "completed": (palette.success, "#FFFFFF"),
            "failed": (palette.error, "#FFFFFF"),
            "paused": (palette.warning, "#14141A"),
            "queued": (palette.muted_badge_bg, palette.text_secondary),
            "waiting": (palette.muted_badge_bg, palette.text_secondary),
            "canceled": (palette.muted_badge_bg, palette.text_secondary),
        }
        bg, fg = status_colors.get(status, (palette.muted_badge_bg, palette.text_primary))
        self.status_pill.setStyleSheet(f"background-color: {bg}; color: {fg}; border-radius: 8px; padding: 3px 9px; font-size: 8.5pt; font-weight: 700;")

        pct = max(0, min(100, int(item.progress or 0)))
        self.progress_bar.setValue(pct)
        self.pct_label.setText(f"{pct}%")

        detail = item.detail_message or item.error_message or item.status_message or f"Saving to {item.destination_folder}"
        self.detail_label.setText(detail)

        can_cancel = status in {"queued", "waiting", "downloading", "paused"}
        self.cancel_btn.setVisible(can_cancel)
        self.cancel_btn.setEnabled(can_cancel)

        can_retry = status in {"failed", "canceled"}
        self.retry_btn.setVisible(can_retry)
        self.retry_btn.setIcon(get_icon("refresh", color=palette.text_primary, size=14))
        self.retry_btn.setIconSize(QSize(14, 14))

        existing_files = [str(p) for p in (item.output_paths or []) if Path(p).exists()]
        self._primary_file = existing_files[0] if existing_files else None
        self._folder_path = str(item.destination_folder)
        has_folder = Path(self._primary_file).parent.exists() if self._primary_file else Path(self._folder_path).exists()

        self.open_file_btn.setVisible(status == "completed" and self._primary_file is not None)
        self.open_folder_btn.setVisible(status == "completed" and has_folder)
        self.open_folder_btn.setIcon(get_icon("folder", color=palette.text_secondary, size=16))
        self.open_folder_btn.setIconSize(QSize(16, 16))

    def apply_theme(self, theme_name: str, item: DownloadQueueItem) -> None:
        self._theme_name = theme_name
        self.update_item(item)
