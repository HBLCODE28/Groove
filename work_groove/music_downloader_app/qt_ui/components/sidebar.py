from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from music_downloader_app.config import APP_NAME
from music_downloader_app.qt_ui.components.spinning_record import SpinningRecordWidget
from music_downloader_app.qt_ui.icons import get_icon
from music_downloader_app.qt_ui.theme import get_palette


class Sidebar(QFrame):
    """Persistent left navigation sidebar with active indicators and download badge."""

    navigate = Signal(str)
    open_files = Signal()

    def __init__(self, theme_name: str = "dark", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Sidebar")
        self._theme_name = theme_name
        self._active_page = "home"
        self._collapsed = False
        self._download_count = 0
        self._buttons: dict[str, QPushButton] = {}
        self._button_labels: dict[str, str] = {}
        self._button_icons: dict[str, str] = {}

        self.setFixedWidth(216)

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 16, 12, 16)
        root.setSpacing(6)

        # Brand header
        brand_row = QHBoxLayout()
        brand_row.setContentsMargins(6, 0, 4, 12)
        brand_row.setSpacing(10)
        self.brand_record = SpinningRecordWidget(30)
        self.brand_title = QLabel(APP_NAME)
        self.brand_title.setObjectName("BrandTitle")
        self.collapse_btn = QPushButton()
        self.collapse_btn.setObjectName("GhostButton")
        self.collapse_btn.setFixedSize(28, 28)
        self.collapse_btn.setToolTip("Toggle sidebar")
        self.collapse_btn.clicked.connect(self.toggle_collapsed)
        brand_row.addWidget(self.brand_record)
        brand_row.addWidget(self.brand_title, 1)
        brand_row.addWidget(self.collapse_btn)
        root.addLayout(brand_row)

        # Primary nav
        for key, text, icon_name in (
            ("home", "Home", "home"),
            ("music", "Music", "music"),
            ("videos", "Videos", "video"),
            ("downloads", "Downloads", "download"),
        ):
            btn = self._create_nav_button(key, text, icon_name)
            if key == "downloads":
                row = QHBoxLayout()
                row.setContentsMargins(0, 0, 0, 0)
                row.setSpacing(4)
                row.addWidget(btn, 1)
                self.downloads_badge = QLabel("")
                self.downloads_badge.setObjectName("SidebarBadge")
                self.downloads_badge.setAlignment(Qt.AlignCenter)
                self.downloads_badge.setVisible(False)
                row.addWidget(self.downloads_badge)
                root.addLayout(row)
            else:
                root.addWidget(btn)

        divider = QFrame()
        divider.setObjectName("SidebarDivider")
        root.addSpacing(8)
        root.addWidget(divider)
        root.addSpacing(8)

        # Library / utility nav
        history_btn = self._create_nav_button("history", "History", "history")
        root.addWidget(history_btn)

        self.files_btn = self._create_nav_button("files", "Files", "folder", is_action=True)
        self.files_btn.clicked.connect(self.open_files.emit)
        root.addWidget(self.files_btn)

        root.addStretch(1)

        settings_btn = self._create_nav_button("settings", "Settings", "settings")
        root.addWidget(settings_btn)

        self.apply_theme(theme_name)
        self.set_active("home")

    def _create_nav_button(self, key: str, text: str, icon_name: str, *, is_action: bool = False) -> QPushButton:
        btn = QPushButton(f"  {text}")
        btn.setObjectName("SidebarItem")
        btn.setCursor(Qt.PointingHandCursor)
        btn.setFocusPolicy(Qt.StrongFocus)
        btn.setIconSize(QSize(18, 18))
        btn.setToolTip(text)
        if not is_action:
            btn.clicked.connect(lambda checked=False, k=key: self.navigate.emit(k))
        self._buttons[key] = btn
        self._button_labels[key] = text
        self._button_icons[key] = icon_name
        return btn

    def set_active(self, page_key: str) -> None:
        self._active_page = page_key
        palette = get_palette(self._theme_name)
        active_color = palette.accent if palette.name == "dark" else palette.accent_secondary
        for key, btn in self._buttons.items():
            is_active = key == page_key
            btn.setProperty("active", "true" if is_active else "false")
            icon_color = active_color if is_active else palette.text_secondary
            btn.setIcon(get_icon(self._button_icons[key], color=icon_color, size=18))
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    def set_download_badge(self, count: int) -> None:
        self._download_count = max(0, count)
        if self._download_count > 0 and not self._collapsed:
            self.downloads_badge.setText(str(self._download_count))
            self.downloads_badge.setVisible(True)
        else:
            self.downloads_badge.setVisible(False)

    def set_collapsed(self, collapsed: bool) -> None:
        if self._collapsed == collapsed:
            return
        self._collapsed = collapsed
        self.setFixedWidth(68 if collapsed else 216)
        self.brand_title.setVisible(not collapsed)
        self.brand_record.setVisible(not collapsed)
        for key, btn in self._buttons.items():
            btn.setText("" if collapsed else f"  {self._button_labels[key]}")
        self.set_download_badge(self._download_count)

    def toggle_collapsed(self) -> None:
        self.set_collapsed(not self._collapsed)

    def apply_theme(self, theme_name: str) -> None:
        self._theme_name = theme_name
        palette = get_palette(theme_name)
        self.collapse_btn.setIcon(get_icon("menu", color=palette.text_secondary, size=16))
        self.set_active(self._active_page)
