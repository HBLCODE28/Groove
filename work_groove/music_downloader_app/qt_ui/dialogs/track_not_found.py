from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget


class TrackNotFoundDialog(QDialog):
    """Prompt shown when no verified YouTube match is found for a track."""

    def __init__(
        self,
        artist_name: str,
        track_title: str,
        suggested_query: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.action = "skip"
        self.custom_query: str | None = None
        self.setWindowTitle("No verified YouTube match")
        self.resize(560, 250)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)

        title = QLabel(f"Could not find a verified match for \"{track_title}\"")
        title.setObjectName("SectionTitle")
        title.setWordWrap(True)
        subtitle = QLabel(
            f"Artist: {artist_name}\n"
            "You can retry with a broader search (or paste a direct YouTube URL below), or skip just this song."
        )
        subtitle.setObjectName("Muted")
        subtitle.setWordWrap(True)

        self.query_input = QLineEdit(suggested_query)
        self.query_input.setPlaceholderText("Alternative search query or direct YouTube URL...")
        self.query_input.returnPressed.connect(lambda: self._choose("retry"))

        layout.addWidget(title)
        layout.addWidget(subtitle)
        layout.addWidget(self.query_input)

        row = QHBoxLayout()
        row.setSpacing(8)

        retry_btn = QPushButton("Try another search")
        retry_btn.setObjectName("PrimaryButton")
        retry_btn.setCursor(Qt.PointingHandCursor)
        retry_btn.clicked.connect(lambda: self._choose("retry"))

        skip_btn = QPushButton("Skip this song")
        skip_btn.setCursor(Qt.PointingHandCursor)
        skip_btn.clicked.connect(lambda: self._choose("skip"))

        cancel_btn = QPushButton("Cancel download")
        cancel_btn.setObjectName("DangerButton")
        cancel_btn.setCursor(Qt.PointingHandCursor)
        cancel_btn.clicked.connect(lambda: self._choose("cancel"))

        row.addWidget(retry_btn)
        row.addWidget(skip_btn)
        row.addStretch(1)
        row.addWidget(cancel_btn)
        layout.addLayout(row)

    def _choose(self, action: str) -> None:
        self.action = action
        self.custom_query = self.query_input.text().strip() or None
        self.accept()
