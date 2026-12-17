from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QWidget

from music_downloader_app.qt_ui.theme import get_palette


class ToastNotification(QFrame):
    """Non-blocking toast overlay anchored to the bottom-right of the main window."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("ToastFrame")
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setVisible(False)
        self._theme_name = "dark"

        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(8)

        self.dot = QFrame()
        self.dot.setFixedSize(8, 8)
        self.message_label = QLabel("")
        self.message_label.setWordWrap(False)
        layout.addWidget(self.dot)
        layout.addWidget(self.message_label)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)

    def show_message(self, message: str, *, kind: str = "info", duration_ms: int = 3200) -> None:
        palette = get_palette(self._theme_name)
        color_map = {
            "success": palette.success,
            "error": palette.error,
            "warning": palette.warning,
            "info": palette.accent,
        }
        dot_color = color_map.get(kind, palette.accent)
        self.dot.setStyleSheet(f"background-color: {dot_color}; border-radius: 4px; border: none;")
        self.message_label.setText(message)
        self.adjustSize()
        self.reposition()
        self.show()
        self.raise_()
        self._timer.start(duration_ms)

    def reposition(self) -> None:
        parent = self.parentWidget()
        if parent is None:
            return
        margin_right = 24
        margin_bottom = 92
        x = max(16, parent.width() - self.width() - margin_right)
        y = max(16, parent.height() - self.height() - margin_bottom)
        self.move(x, y)

    def apply_theme(self, theme_name: str) -> None:
        self._theme_name = theme_name
