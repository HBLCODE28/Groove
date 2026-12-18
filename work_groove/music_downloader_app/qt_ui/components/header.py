from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QLineEdit, QProgressBar, QPushButton, QVBoxLayout, QWidget

from music_downloader_app.qt_ui.icons import get_icon, get_pixmap
from music_downloader_app.qt_ui.theme import get_palette


class TopHeader(QFrame):
    """Persistent top search header with pill content filters and dynamic inputs."""

    mode_changed = Signal(str)  # "artist" | "album" | "song" | "video"
    search_requested = Signal()
    settings_requested = Signal()

    def __init__(self, theme_name: str = "dark", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("TopHeader")
        self._theme_name = theme_name
        self._mode = "artist"
        self._pills: dict[str, QPushButton] = {}

        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 12, 20, 12)
        outer.setSpacing(10)

        # Row 1: Search bar + Search button + Settings shortcut
        top_row = QHBoxLayout()
        top_row.setSpacing(10)

        self.search_wrap = QFrame()
        self.search_wrap.setObjectName("SearchFieldWrap")
        wrap_layout = QHBoxLayout(self.search_wrap)
        wrap_layout.setContentsMargins(12, 4, 8, 4)
        wrap_layout.setSpacing(8)

        self.search_icon_label = QLabel()
        self.search_icon_label.setFixedSize(18, 18)
        wrap_layout.addWidget(self.search_icon_label)

        self.artist_input = QLineEdit()
        self.artist_input.setObjectName("HeaderInput")
        self.artist_input.setPlaceholderText("Search artists...")
        self.artist_input.returnPressed.connect(self.search_requested.emit)
        self.artist_input.textChanged.connect(self._update_clear_visibility)

        self.album_input = QLineEdit()
        self.album_input.setObjectName("HeaderInput")
        self.album_input.setPlaceholderText("Album title")
        self.album_input.returnPressed.connect(self.search_requested.emit)
        self.album_input.textChanged.connect(self._update_clear_visibility)

        self.song_input = QLineEdit()
        self.song_input.setObjectName("HeaderInput")
        self.song_input.setPlaceholderText("Song title")
        self.song_input.returnPressed.connect(self.search_requested.emit)
        self.song_input.textChanged.connect(self._update_clear_visibility)

        self.video_input = QLineEdit()
        self.video_input.setObjectName("HeaderInput")
        self.video_input.setPlaceholderText("Search YouTube videos or paste a YouTube URL...")
        self.video_input.returnPressed.connect(self.search_requested.emit)
        self.video_input.textChanged.connect(self._update_clear_visibility)

        self.sep_1 = QLabel("|")
        self.sep_1.setObjectName("Muted")
        self.sep_2 = QLabel("|")
        self.sep_2.setObjectName("Muted")

        wrap_layout.addWidget(self.artist_input, 2)
        wrap_layout.addWidget(self.sep_1)
        wrap_layout.addWidget(self.album_input, 2)
        wrap_layout.addWidget(self.sep_2)
        wrap_layout.addWidget(self.song_input, 2)
        wrap_layout.addWidget(self.video_input, 4)

        self.clear_btn = QPushButton()
        self.clear_btn.setObjectName("GhostButton")
        self.clear_btn.setFixedSize(26, 26)
        self.clear_btn.setToolTip("Clear search")
        self.clear_btn.setVisible(False)
        self.clear_btn.clicked.connect(self.clear_active_inputs)
        wrap_layout.addWidget(self.clear_btn)

        top_row.addWidget(self.search_wrap, 1)

        self.search_btn = QPushButton("Search")
        self.search_btn.setObjectName("PrimaryButton")
        self.search_btn.setCursor(Qt.PointingHandCursor)
        self.search_btn.clicked.connect(self.search_requested.emit)
        top_row.addWidget(self.search_btn)

        self.settings_btn = QPushButton()
        self.settings_btn.setObjectName("GhostButton")
        self.settings_btn.setFixedSize(36, 36)
        self.settings_btn.setToolTip("Settings")
        self.settings_btn.setCursor(Qt.PointingHandCursor)
        self.settings_btn.clicked.connect(self.settings_requested.emit)
        top_row.addWidget(self.settings_btn)

        outer.addLayout(top_row)

        # Row 2: Pill-shaped content type filters + context hint
        pill_row = QHBoxLayout()
        pill_row.setSpacing(8)
        for mode_key, label_text in (
            ("artist", "Artists"),
            ("album", "Albums"),
            ("song", "Songs"),
            ("video", "Videos"),
        ):
            pill = QPushButton(label_text)
            pill.setObjectName("FilterPill")
            pill.setCursor(Qt.PointingHandCursor)
            pill.clicked.connect(lambda checked=False, m=mode_key: self.set_mode(m, emit_signal=True))
            self._pills[mode_key] = pill
            pill_row.addWidget(pill)

        pill_row.addSpacing(8)
        self.context_hint = QLabel("")
        self.context_hint.setObjectName("SmallMuted")
        pill_row.addWidget(self.context_hint, 1)

        outer.addLayout(pill_row)

        # Sleek global loading progress bar (visible whenever any background load is active)
        self.loading_bar = QProgressBar()
        self.loading_bar.setObjectName("LoadingProgressBar")
        self.loading_bar.setRange(0, 0)
        self.loading_bar.setTextVisible(False)
        self.loading_bar.setFixedHeight(4)
        self.loading_bar.setVisible(False)
        outer.addWidget(self.loading_bar)

        self.apply_theme(theme_name)
        self.set_mode("artist", emit_signal=False)

    @property
    def mode(self) -> str:
        return self._mode

    def set_mode(self, mode: str, *, emit_signal: bool = True) -> None:
        if mode not in {"artist", "album", "song", "video"}:
            return
        self._mode = mode
        for key, pill in self._pills.items():
            pill.setProperty("active", "true" if key == mode else "false")
            pill.style().unpolish(pill)
            pill.style().polish(pill)

        is_video = mode == "video"
        self.video_input.setVisible(is_video)
        self.artist_input.setVisible(not is_video)
        self.album_input.setVisible(mode in {"album", "song"})
        self.song_input.setVisible(mode == "song")
        self.sep_1.setVisible(mode in {"album", "song"})
        self.sep_2.setVisible(mode == "song")

        if mode == "artist":
            self.artist_input.setPlaceholderText("Search artists (MusicBrainz, Deezer, iTunes, YouTube)...")
            self.context_hint.setText("MP3 downloads")
        elif mode == "album":
            self.artist_input.setPlaceholderText("Artist name")
            self.album_input.setPlaceholderText("Album title")
            self.context_hint.setText("Enter artist and album — MP3 downloads")
        elif mode == "song":
            self.artist_input.setPlaceholderText("Artist name")
            self.album_input.setPlaceholderText("Album (optional)")
            self.song_input.setPlaceholderText("Song title")
            self.context_hint.setText("Enter artist and song — MP3 downloads")
        else:
            self.context_hint.setText("Search YouTube videos or paste a URL — MP4 downloads")

        self._update_clear_visibility()
        if emit_signal:
            self.mode_changed.emit(mode)

    def focus_primary_input(self) -> None:
        if self._mode == "video":
            self.video_input.setFocus()
        else:
            self.artist_input.setFocus()

    def set_searching(self, busy: bool) -> None:
        self.search_btn.setEnabled(not busy)
        self.search_btn.setText("Searching..." if busy else "Search")
        self.loading_bar.setVisible(busy)

    def set_loading(self, active: bool) -> None:
        """Show or hide the header indeterminate progress bar for any loading activity."""
        self.loading_bar.setVisible(active)

    def clear_active_inputs(self) -> None:
        if self._mode == "video":
            self.video_input.clear()
        else:
            self.artist_input.clear()
            if self._mode in {"album", "song"}:
                self.album_input.clear()
            if self._mode == "song":
                self.song_input.clear()
        self._update_clear_visibility()

    def _update_clear_visibility(self) -> None:
        if self._mode == "video":
            has_text = bool(self.video_input.text().strip())
        elif self._mode == "artist":
            has_text = bool(self.artist_input.text().strip())
        elif self._mode == "album":
            has_text = bool(self.artist_input.text().strip() or self.album_input.text().strip())
        else:
            has_text = bool(
                self.artist_input.text().strip()
                or self.album_input.text().strip()
                or self.song_input.text().strip()
            )
        self.clear_btn.setVisible(has_text)

    def apply_theme(self, theme_name: str) -> None:
        self._theme_name = theme_name
        palette = get_palette(theme_name)
        self.search_icon_label.setPixmap(get_pixmap("search", color=palette.text_secondary, size=16))
        self.clear_btn.setIcon(get_icon("close", color=palette.text_secondary, size=14))
        self.settings_btn.setIcon(get_icon("settings", color=palette.text_secondary, size=18))
        self.settings_btn.setIconSize(QSize(18, 18))
