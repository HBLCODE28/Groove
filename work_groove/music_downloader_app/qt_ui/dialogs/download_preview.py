from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)


class DownloadPreviewDialog(QDialog):
    """Review dialog allowing track-level check/uncheck before adding to queue."""

    def __init__(self, rows: list[dict], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Review download list")
        self.resize(740, 520)
        self.rows = rows

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)

        title = QLabel("Review before download")
        title.setObjectName("PageTitle")
        subtitle = QLabel("Uncheck any tracks or videos you do not want to download. Only checked items are queued.")
        subtitle.setObjectName("Muted")
        subtitle.setWordWrap(True)
        layout.addWidget(title)
        layout.addWidget(subtitle)

        self.list_widget = QListWidget()
        self.list_widget.setSelectionMode(QAbstractItemView.NoSelection)
        for row in rows:
            item = QListWidgetItem(row["display"])
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked)
            self.list_widget.addItem(item)
        self.list_widget.itemChanged.connect(self._update_count)
        layout.addWidget(self.list_widget, 1)

        quick_row = QHBoxLayout()
        quick_row.setSpacing(8)
        all_btn = QPushButton("Select all")
        all_btn.setCursor(Qt.PointingHandCursor)
        all_btn.clicked.connect(lambda: self._set_all(Qt.Checked))
        none_btn = QPushButton("Clear all")
        none_btn.setCursor(Qt.PointingHandCursor)
        none_btn.clicked.connect(lambda: self._set_all(Qt.Unchecked))
        self.count_label = QLabel("")
        self.count_label.setObjectName("SmallMuted")
        quick_row.addWidget(all_btn)
        quick_row.addWidget(none_btn)
        quick_row.addStretch(1)
        quick_row.addWidget(self.count_label)
        layout.addLayout(quick_row)

        footer = QHBoxLayout()
        footer.setSpacing(10)
        footer.addStretch(1)
        cancel_btn = QPushButton("Cancel")
        cancel_btn.setCursor(Qt.PointingHandCursor)
        cancel_btn.clicked.connect(self.reject)
        self.confirm_btn = QPushButton("Add checked to downloads")
        self.confirm_btn.setObjectName("PrimaryButton")
        self.confirm_btn.setCursor(Qt.PointingHandCursor)
        self.confirm_btn.clicked.connect(self.accept)
        footer.addWidget(cancel_btn)
        footer.addWidget(self.confirm_btn)
        layout.addLayout(footer)

        self._update_count()

    def _set_all(self, state: Qt.CheckState) -> None:
        self.list_widget.blockSignals(True)
        for index in range(self.list_widget.count()):
            self.list_widget.item(index).setCheckState(state)
        self.list_widget.blockSignals(False)
        self._update_count()

    def _update_count(self) -> None:
        checked = sum(
            1 for idx in range(self.list_widget.count())
            if self.list_widget.item(idx).checkState() == Qt.Checked
        )
        total = self.list_widget.count()
        self.count_label.setText(f"{checked} of {total} selected")
        self.confirm_btn.setEnabled(checked > 0)

    def checked_rows(self) -> list[dict]:
        checked: list[dict] = []
        for index, row in enumerate(self.rows):
            if self.list_widget.item(index).checkState() == Qt.Checked:
                checked.append(row)
        return checked
