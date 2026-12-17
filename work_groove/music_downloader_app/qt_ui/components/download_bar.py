from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QProgressBar, QPushButton, QVBoxLayout, QWidget

from music_downloader_app.models import DownloadQueueItem, QueueSnapshot
from music_downloader_app.qt_ui.icons import get_icon
from music_downloader_app.qt_ui.theme import get_palette
from music_downloader_app.qt_ui.thumbnails import ArtworkView


class DownloadActivityBar(QFrame):
    """Persistent Spotify-inspired bottom bar dedicated strictly to download activity."""

    pause_requested = Signal()
    resume_requested = Signal()
    cancel_item_requested = Signal(str)
    open_queue_requested = Signal()

    def __init__(self, theme_name: str = "dark", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("DownloadBar")
        self._theme_name = theme_name
        self._active_item_id: str | None = None
        self._paused = False
        self.setFixedHeight(74)

        root = QHBoxLayout(self)
        root.setContentsMargins(16, 10, 16, 10)
        root.setSpacing(16)

        # Left: Artwork + Title + Status
        left = QHBoxLayout()
        left.setSpacing(12)
        self.artwork = ArtworkView(width=48, height=48, radius=8, placeholder_icon="download")
        left.addWidget(self.artwork)

        info = QVBoxLayout()
        info.setSpacing(2)
        title_row = QHBoxLayout()
        title_row.setSpacing(8)
        self.title_label = QLabel("No active downloads")
        self.title_label.setObjectName("CardTitle")
        self.format_pill = QLabel("")
        self.format_pill.setObjectName("FormatPill")
        self.format_pill.setVisible(False)
        title_row.addWidget(self.title_label)
        title_row.addWidget(self.format_pill)
        title_row.addStretch(1)

        self.status_label = QLabel("Queue is idle")
        self.status_label.setObjectName("SmallMuted")
        info.addLayout(title_row)
        info.addWidget(self.status_label)
        left.addLayout(info, 1)
        root.addLayout(left, 3)

        # Center: Progress bar + percentage
        center = QVBoxLayout()
        center.setSpacing(4)
        self.step_label = QLabel("")
        self.step_label.setObjectName("SmallMuted")
        self.step_label.setAlignment(Qt.AlignCenter)

        bar_row = QHBoxLayout()
        bar_row.setSpacing(10)
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setTextVisible(False)
        self.percent_label = QLabel("0%")
        self.percent_label.setObjectName("SmallMuted")
        self.percent_label.setFixedWidth(36)
        self.percent_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        bar_row.addWidget(self.progress_bar, 1)
        bar_row.addWidget(self.percent_label)

        center.addWidget(self.step_label)
        center.addLayout(bar_row)
        root.addLayout(center, 4)

        # Right: Controls (Pause/Resume, Cancel, Queue)
        right = QHBoxLayout()
        right.setSpacing(8)

        self.pause_resume_btn = QPushButton("Pause")
        self.pause_resume_btn.setCursor(Qt.PointingHandCursor)
        self.pause_resume_btn.setEnabled(False)
        self.pause_resume_btn.clicked.connect(self._on_pause_resume)

        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setObjectName("DangerButton")
        self.cancel_btn.setCursor(Qt.PointingHandCursor)
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.clicked.connect(self._on_cancel)

        self.queue_btn = QPushButton("Queue")
        self.queue_btn.setCursor(Qt.PointingHandCursor)
        self.queue_btn.clicked.connect(self.open_queue_requested.emit)

        right.addWidget(self.pause_resume_btn)
        right.addWidget(self.cancel_btn)
        right.addWidget(self.queue_btn)
        root.addLayout(right, 0)

        self.apply_theme(theme_name)

    def _on_pause_resume(self) -> None:
        if self._paused:
            self.resume_requested.emit()
        else:
            self.pause_requested.emit()

    def _on_cancel(self) -> None:
        if self._active_item_id:
            self.cancel_item_requested.emit(self._active_item_id)

    def _find_display_item(self, snapshot: QueueSnapshot) -> DownloadQueueItem | None:
        if snapshot.active_item_id:
            for item in snapshot.items:
                if item.id == snapshot.active_item_id:
                    return item
        for item in snapshot.items:
            if item.status in {"downloading", "paused", "queued", "waiting"}:
                return item
        return None

    def update_snapshot(self, snapshot: QueueSnapshot) -> None:
        self._paused = snapshot.paused
        pending_count = sum(1 for it in snapshot.items if it.status in {"queued", "waiting", "paused"})
        active_item = self._find_display_item(snapshot)

        self.queue_btn.setText(f"Queue ({pending_count})" if pending_count > 0 else "Queue")

        if active_item is None:
            self._active_item_id = None
            self.artwork.set_url(None)
            self.title_label.setText("No active downloads")
            self.format_pill.setVisible(False)
            self.status_label.setText(snapshot.summary_message or "Queue is idle")
            self.step_label.setText("")
            self.progress_bar.setValue(int(snapshot.overall_progress or 0) if snapshot.items else 0)
            self.percent_label.setText(f"{int(snapshot.overall_progress or 0)}%" if snapshot.items else "")
            self.pause_resume_btn.setEnabled(False)
            self.cancel_btn.setEnabled(False)
            self._update_pause_button_icon()
            return

        self._active_item_id = active_item.id
        self.artwork.set_url(active_item.source.thumbnail_url)
        title = active_item.source.title or "Downloading"
        if len(title) > 42:
            title = title[:39].rstrip() + "..."
        self.title_label.setText(title)

        fmt = "MP4" if active_item.source.result_type == "Video" or active_item.source.raw_data.get("_media_format") == "mp4" else "MP3"
        self.format_pill.setText(fmt)
        self.format_pill.setVisible(True)

        detail = active_item.detail_message or active_item.status_message or "Downloading"
        if len(detail) > 64:
            detail = detail[:61].rstrip() + "..."
        self.status_label.setText(detail)

        if active_item.total_steps > 1:
            self.step_label.setText(
                f"{active_item.status_message} ({min(active_item.completed_steps + 1, active_item.total_steps)} of {active_item.total_steps})"
            )
        else:
            self.step_label.setText(active_item.status_message or "")

        pct = max(0, min(100, int(active_item.progress or 0)))
        self.progress_bar.setValue(pct)
        self.percent_label.setText(f"{pct}%")

        self.pause_resume_btn.setEnabled(True)
        self.cancel_btn.setEnabled(active_item.status in {"queued", "waiting", "downloading", "paused"})
        self._update_pause_button_icon()

    def _update_pause_button_icon(self) -> None:
        palette = get_palette(self._theme_name)
        if self._paused:
            self.pause_resume_btn.setText("Resume")
            self.pause_resume_btn.setIcon(get_icon("play", color=palette.text_primary, size=14))
        else:
            self.pause_resume_btn.setText("Pause")
            self.pause_resume_btn.setIcon(get_icon("pause", color=palette.text_primary, size=14))
        self.pause_resume_btn.setIconSize(QSize(14, 14))

    def apply_theme(self, theme_name: str) -> None:
        self._theme_name = theme_name
        palette = get_palette(theme_name)
        self.queue_btn.setIcon(get_icon("download", color=palette.text_primary, size=14))
        self.queue_btn.setIconSize(QSize(14, 14))
        self._update_pause_button_icon()
