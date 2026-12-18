from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from music_downloader_app.models import DownloadQueueItem, QueueSnapshot
from music_downloader_app.qt_ui.components.download_row import DownloadRow


class DownloadsPage(QWidget):
    """Download manager page with in-place row updates and status filters."""

    pause_requested = Signal()
    resume_requested = Signal()
    cancel_all_requested = Signal()
    cancel_item_requested = Signal(str)
    retry_item_requested = Signal(str)
    retry_all_failed_requested = Signal()
    open_folder_requested = Signal()
    open_path_requested = Signal(str)

    def __init__(self, theme_name: str = "dark", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Page")
        self._theme_name = theme_name
        self._filter = "all"
        self._rows_by_id: dict[str, DownloadRow] = {}
        self._items_by_id: dict[str, DownloadQueueItem] = {}
        self._filter_pills: dict[str, QPushButton] = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 14)
        root.setSpacing(14)

        # Header + action buttons
        top = QHBoxLayout()
        top.setSpacing(10)
        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        title = QLabel("Downloads")
        title.setObjectName("PageTitle")
        self.summary_label = QLabel("No downloads yet.")
        self.summary_label.setObjectName("Muted")
        title_col.addWidget(title)
        title_col.addWidget(self.summary_label)
        top.addLayout(title_col, 1)

        self.retry_all_btn = QPushButton("Retry failed")
        self.retry_all_btn.setObjectName("PrimaryButton")
        self.retry_all_btn.setCursor(Qt.PointingHandCursor)
        self.retry_all_btn.setVisible(False)
        self.retry_all_btn.clicked.connect(self.retry_all_failed_requested.emit)

        self.pause_btn = QPushButton("Pause")
        self.pause_btn.setCursor(Qt.PointingHandCursor)
        self.pause_btn.clicked.connect(self.pause_requested.emit)

        self.resume_btn = QPushButton("Resume")
        self.resume_btn.setCursor(Qt.PointingHandCursor)
        self.resume_btn.clicked.connect(self.resume_requested.emit)

        self.cancel_all_btn = QPushButton("Cancel all")
        self.cancel_all_btn.setObjectName("DangerButton")
        self.cancel_all_btn.setCursor(Qt.PointingHandCursor)
        self.cancel_all_btn.clicked.connect(self._confirm_cancel_all)

        self.open_folder_btn = QPushButton("Open folder")
        self.open_folder_btn.setCursor(Qt.PointingHandCursor)
        self.open_folder_btn.clicked.connect(self.open_folder_requested.emit)

        top.addWidget(self.retry_all_btn)
        top.addWidget(self.pause_btn)
        top.addWidget(self.resume_btn)
        top.addWidget(self.cancel_all_btn)
        top.addWidget(self.open_folder_btn)
        root.addLayout(top)

        # Overall progress card
        progress_card = QFrame()
        progress_card.setObjectName("SurfaceCard")
        pc = QVBoxLayout(progress_card)
        pc.setContentsMargins(16, 12, 16, 12)
        pc.setSpacing(8)
        p_row = QHBoxLayout()
        p_lbl = QLabel("Overall queue progress")
        p_lbl.setObjectName("SmallMuted")
        self.overall_pct_label = QLabel("0%")
        self.overall_pct_label.setObjectName("SmallMuted")
        p_row.addWidget(p_lbl, 1)
        p_row.addWidget(self.overall_pct_label)
        self.overall_progress = QProgressBar()
        self.overall_progress.setRange(0, 100)
        self.overall_progress.setTextVisible(False)
        pc.addLayout(p_row)
        pc.addWidget(self.overall_progress)
        root.addWidget(progress_card)

        # Status filter pills
        filter_row = QHBoxLayout()
        filter_row.setSpacing(8)
        for key, text in (
            ("all", "All"),
            ("active", "Active && Queued"),
            ("completed", "Completed"),
            ("failed", "Failed && Canceled"),
        ):
            pill = QPushButton(text)
            pill.setObjectName("FilterPill")
            pill.setCursor(Qt.PointingHandCursor)
            pill.clicked.connect(lambda checked=False, k=key: self._set_filter(k))
            self._filter_pills[key] = pill
            filter_row.addWidget(pill)
        filter_row.addStretch(1)
        root.addLayout(filter_row)

        # Queue rows scroll area
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.viewport().setAutoFillBackground(False)

        self.container = QWidget()
        self.container.setObjectName("Page")
        self.list_layout = QVBoxLayout(self.container)
        self.list_layout.setContentsMargins(0, 0, 4, 16)
        self.list_layout.setSpacing(10)

        self.empty_card = QFrame()
        self.empty_card.setObjectName("SurfaceCard")
        ec = QVBoxLayout(self.empty_card)
        ec.setContentsMargins(24, 24, 24, 24)
        ec.setSpacing(6)
        et = QLabel("Queue is empty")
        et.setObjectName("SectionTitle")
        em = QLabel("Select artists, albums, songs, or videos and click Review downloads to add them here.")
        em.setObjectName("Muted")
        em.setWordWrap(True)
        ec.addWidget(et)
        ec.addWidget(em)
        self.list_layout.addWidget(self.empty_card)
        self.list_layout.addStretch(1)

        self.scroll.setWidget(self.container)
        root.addWidget(self.scroll, 1)

        self._set_filter("all")

    def _confirm_cancel_all(self) -> None:
        active_count = sum(
            1 for item in self._items_by_id.values()
            if item.status in {"queued", "waiting", "downloading", "paused"}
        )
        if active_count <= 0:
            self.cancel_all_requested.emit()
            return
        msg = QMessageBox(self)
        msg.setWindowTitle("Cancel all downloads")
        msg.setText(f"Cancel {active_count} active or queued download{'s' if active_count != 1 else ''}?")
        msg.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
        msg.setDefaultButton(QMessageBox.No)
        if msg.exec() == QMessageBox.Yes:
            self.cancel_all_btn.setEnabled(False)
            self.cancel_all_requested.emit()

    def _set_filter(self, filter_key: str) -> None:
        self._filter = filter_key
        for key, pill in self._filter_pills.items():
            pill.setProperty("active", "true" if key == filter_key else "false")
            pill.style().unpolish(pill)
            pill.style().polish(pill)
        self._apply_row_visibility()

    def _matches_filter(self, status: str) -> bool:
        if self._filter == "all":
            return True
        if self._filter == "active":
            return status in {"downloading", "paused", "queued", "waiting"}
        if self._filter == "completed":
            return status == "completed"
        if self._filter == "failed":
            return status in {"failed", "canceled"}
        return True

    def _apply_row_visibility(self) -> None:
        visible_count = 0
        for item_id, row in self._rows_by_id.items():
            item = self._items_by_id.get(item_id)
            show = item is not None and self._matches_filter(item.status)
            row.setVisible(show)
            if show:
                visible_count += 1
        self.empty_card.setVisible(visible_count == 0)

    def update_snapshot(self, snapshot: QueueSnapshot) -> None:
        self.summary_label.setText(snapshot.summary_message)
        pct = max(0, min(100, int(snapshot.overall_progress or 0)))
        self.overall_progress.setValue(pct)
        self.overall_pct_label.setText(f"{pct}%")

        has_active_or_queued = any(
            it.status in {"queued", "waiting", "downloading", "paused"} for it in snapshot.items
        )
        failed_count = sum(1 for it in snapshot.items if it.status in {"failed", "canceled"})
        self.retry_all_btn.setVisible(failed_count > 0)
        self.retry_all_btn.setText(f"Retry failed ({failed_count})" if failed_count > 0 else "Retry failed")
        self.pause_btn.setEnabled(has_active_or_queued and not snapshot.paused)
        self.resume_btn.setEnabled(snapshot.paused)
        self.cancel_all_btn.setEnabled(has_active_or_queued)

        current_ids = {item.id for item in snapshot.items}
        # Remove rows no longer present (rare, e.g. reset)
        for stale_id in list(self._rows_by_id.keys()):
            if stale_id not in current_ids:
                row = self._rows_by_id.pop(stale_id)
                self._items_by_id.pop(stale_id, None)
                self.list_layout.removeWidget(row)
                row.deleteLater()

        # Update existing rows in place or insert new rows cleanly
        for item in snapshot.items:
            self._items_by_id[item.id] = item
            existing = self._rows_by_id.get(item.id)
            if existing is not None:
                existing.update_item(item)
            else:
                row = DownloadRow(item, theme_name=self._theme_name)
                row.cancel_requested.connect(self.cancel_item_requested.emit)
                row.retry_requested.connect(self.retry_item_requested.emit)
                row.open_path_requested.connect(self.open_path_requested.emit)
                self._rows_by_id[item.id] = row
                # Insert before the stretch item at the end
                insert_index = max(0, self.list_layout.count() - 1)
                self.list_layout.insertWidget(insert_index, row)

        self._apply_row_visibility()

    def apply_theme(self, theme_name: str) -> None:
        self._theme_name = theme_name
        for item_id, row in self._rows_by_id.items():
            item = self._items_by_id.get(item_id)
            if item is not None:
                row.apply_theme(theme_name, item)
