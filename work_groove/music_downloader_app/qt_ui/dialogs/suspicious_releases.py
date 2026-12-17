from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QListWidget, QPushButton, QVBoxLayout, QWidget


class SuspiciousReleaseDialog(QDialog):
    """Confirmation dialog for possible covers, demos, or unreleased items."""

    def __init__(self, artist_name: str, releases: list[dict], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.choice = "skip"
        self.setWindowTitle("Possible covers or unreleased releases")
        self.resize(700, 420)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)

        title = QLabel(f"Possible covers or unreleased items for {artist_name}")
        title.setObjectName("SectionTitle")
        title.setWordWrap(True)
        subtitle = QLabel(
            "Choose whether to include these releases. Select 'The list is wrong' if these are normal official releases."
        )
        subtitle.setObjectName("Muted")
        subtitle.setWordWrap(True)
        layout.addWidget(title)
        layout.addWidget(subtitle)

        items = QListWidget()
        for release in releases:
            items.addItem(self._release_text(release))
        layout.addWidget(items, 1)

        row = QHBoxLayout()
        row.setSpacing(8)
        include_btn = QPushButton("Download these too")
        include_btn.setObjectName("PrimaryButton")
        include_btn.setCursor(Qt.PointingHandCursor)
        include_btn.clicked.connect(lambda: self._choose("include"))

        skip_btn = QPushButton("Skip these")
        skip_btn.setCursor(Qt.PointingHandCursor)
        skip_btn.clicked.connect(lambda: self._choose("skip"))

        wrong_btn = QPushButton("The list is wrong")
        wrong_btn.setCursor(Qt.PointingHandCursor)
        wrong_btn.clicked.connect(lambda: self._choose("wrong"))

        cancel_btn = QPushButton("Cancel")
        cancel_btn.setObjectName("GhostButton")
        cancel_btn.setCursor(Qt.PointingHandCursor)
        cancel_btn.clicked.connect(self.reject)

        row.addWidget(include_btn)
        row.addWidget(skip_btn)
        row.addWidget(wrong_btn)
        row.addStretch(1)
        row.addWidget(cancel_btn)
        layout.addLayout(row)

    def _choose(self, choice: str) -> None:
        self.choice = choice
        self.accept()

    def _release_text(self, release: dict) -> str:
        title = release.get("title", "Unknown title")
        year = release.get("first-release-date") or "unknown date"
        release_type = release.get("_requested_type") or release.get("primary-type") or "release"
        return f"{title} — {release_type} ({year})"
