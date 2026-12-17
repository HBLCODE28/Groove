from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QWidget


class SelectionBar(QFrame):
    """Contextual selection bar shown whenever one or more results are selected."""

    clear_requested = Signal()
    review_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("SelectionBar")
        self.setVisible(False)

        row = QHBoxLayout(self)
        row.setContentsMargins(16, 10, 16, 10)
        row.setSpacing(12)

        self.count_label = QLabel("0 items selected")
        self.count_label.setObjectName("CardTitle")
        row.addWidget(self.count_label)
        row.addStretch(1)

        self.clear_btn = QPushButton("Clear selection")
        self.clear_btn.setObjectName("GhostButton")
        self.clear_btn.setCursor(Qt.PointingHandCursor)
        self.clear_btn.clicked.connect(self.clear_requested.emit)
        row.addWidget(self.clear_btn)

        self.review_btn = QPushButton("Review downloads")
        self.review_btn.setObjectName("PrimaryButton")
        self.review_btn.setCursor(Qt.PointingHandCursor)
        self.review_btn.clicked.connect(self.review_requested.emit)
        row.addWidget(self.review_btn)

    def update_count(self, count: int, *, busy: bool = False) -> None:
        self.setVisible(count > 0)
        suffix = "item" if count == 1 else "items"
        self.count_label.setText(f"{count} {suffix} selected")
        self.clear_btn.setEnabled(not busy)
        self.review_btn.setEnabled(count > 0 and not busy)
        self.review_btn.setText("Preparing list..." if busy else "Review downloads")
