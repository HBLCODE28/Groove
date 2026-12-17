from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from music_downloader_app.models import SearchResult
from music_downloader_app.qt_ui.icons import get_icon
from music_downloader_app.qt_ui.theme import get_palette
from music_downloader_app.qt_ui.thumbnails import ArtworkView


def _repolish(widget: QWidget) -> None:
    widget.style().unpolish(widget)
    widget.style().polish(widget)


def _format_views(view_count: object) -> str:
    try:
        count = int(view_count or 0)
    except Exception:
        return ""
    if count <= 0:
        return ""
    if count >= 1_000_000_000:
        return f"{count / 1_000_000_000:.1f}B views"
    if count >= 1_000_000:
        return f"{count / 1_000_000:.1f}M views"
    if count >= 1_000:
        return f"{count / 1_000:.1f}K views"
    return f"{count} views"


def _elide(label: QLabel, text: str, max_width: int) -> str:
    fm = QFontMetrics(label.font())
    return fm.elidedText(text, Qt.ElideRight, max_width)


class _SelectableCardBase(QFrame):
    toggled = Signal(str)

    def __init__(self, result: SearchResult, selected: bool, theme_name: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.result = result
        self._selected = selected
        self._theme_name = theme_name
        self.setCursor(Qt.PointingHandCursor)

    def _init_select_button(self) -> QPushButton:
        btn = QPushButton()
        btn.setObjectName("SelectCircle")
        btn.setCursor(Qt.PointingHandCursor)
        btn.setIconSize(QSize(14, 14))
        btn.clicked.connect(lambda: self.toggled.emit(self.result.id))
        return btn

    def set_selected(self, selected: bool) -> None:
        self._selected = selected
        self.setProperty("selected", "true" if selected else "false")
        _repolish(self)
        if hasattr(self, "select_btn"):
            palette = get_palette(self._theme_name)
            self.select_btn.setProperty("selected", "true" if selected else "false")
            icon_name = "check" if selected else "plus"
            icon_color = "#FFFFFF" if selected else palette.text_primary
            self.select_btn.setIcon(get_icon(icon_name, color=icon_color, size=14))
            self.select_btn.setToolTip("Selected" if selected else "Select")
            _repolish(self.select_btn)

    def apply_theme(self, theme_name: str) -> None:
        self._theme_name = theme_name
        self.set_selected(self._selected)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self.toggled.emit(self.result.id)
        super().mousePressEvent(event)


class ArtistCard(_SelectableCardBase):
    """Spotify-inspired artist card with circular portrait. Clicking opens artist albums."""

    opened = Signal(object)

    def __init__(self, result: SearchResult, selected: bool = False, theme_name: str = "dark", parent: QWidget | None = None) -> None:
        super().__init__(result, selected, theme_name, parent)
        self.setObjectName("MediaCard")
        self.setFixedWidth(196)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.addStretch(1)
        self.select_btn = self._init_select_button()
        top.addWidget(self.select_btn)
        layout.addLayout(top)

        self.artwork = ArtworkView(
            width=128,
            height=128,
            url=result.thumbnail_url,
            circle=True,
            placeholder_icon="user",
        )
        layout.addWidget(self.artwork, 0, Qt.AlignHCenter)

        name_lbl = QLabel()
        name_lbl.setObjectName("CardTitle")
        name_lbl.setAlignment(Qt.AlignCenter)
        name_lbl.setText(_elide(name_lbl, result.title, 164))
        name_lbl.setToolTip(result.title)
        layout.addWidget(name_lbl)

        sub_lbl = QLabel()
        sub_lbl.setObjectName("SmallMuted")
        sub_lbl.setAlignment(Qt.AlignCenter)
        sub_lbl.setText(_elide(sub_lbl, result.subtitle or "Artist", 164))
        layout.addWidget(sub_lbl)

        if result.description and result.description != "No description available.":
            self.setToolTip(f"{result.title}\n{result.subtitle}\n\n{result.description}")
        else:
            self.setToolTip(f"{result.title}\n{result.subtitle}")

        self.set_selected(selected)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self.opened.emit(self.result)
            event.accept()
            return
        super().mousePressEvent(event)


class AlbumCard(_SelectableCardBase):
    """Spotify-style square album artwork card."""

    def __init__(self, result: SearchResult, selected: bool = False, theme_name: str = "dark", parent: QWidget | None = None) -> None:
        super().__init__(result, selected, theme_name, parent)
        self.setObjectName("MediaCard")
        self.setFixedWidth(188)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)

        self.artwork = ArtworkView(
            width=164,
            height=164,
            url=result.thumbnail_url,
            circle=False,
            radius=10,
            placeholder_icon="disc",
        )
        layout.addWidget(self.artwork, 0, Qt.AlignHCenter)

        header = QHBoxLayout()
        header.setSpacing(6)
        title_lbl = QLabel()
        title_lbl.setObjectName("CardTitle")
        title_lbl.setText(_elide(title_lbl, result.title, 126))
        title_lbl.setToolTip(result.title)
        header.addWidget(title_lbl, 1)
        self.select_btn = self._init_select_button()
        header.addWidget(self.select_btn)
        layout.addLayout(header)

        year = str(result.raw_data.get("first-release-date") or "")[:4]
        artist_text = result.artist_name or ""
        meta_parts = [part for part in (artist_text, year) if part]
        meta_text = " • ".join(meta_parts) if meta_parts else (result.subtitle or "Album")

        sub_lbl = QLabel()
        sub_lbl.setObjectName("SmallMuted")
        sub_lbl.setText(_elide(sub_lbl, meta_text, 160))
        sub_lbl.setToolTip(meta_text)
        layout.addWidget(sub_lbl)

        if result.description:
            desc_lbl = QLabel()
            desc_lbl.setObjectName("SmallMuted")
            desc_lbl.setText(_elide(desc_lbl, result.description, 160))
            layout.addWidget(desc_lbl)

        self.set_selected(selected)


class SongRow(_SelectableCardBase):
    """Compact Spotify-inspired track list row."""

    def __init__(
        self,
        index: int,
        result: SearchResult,
        selected: bool = False,
        theme_name: str = "dark",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(result, selected, theme_name, parent)
        self.setObjectName("SongRow")
        self.setFixedHeight(60)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        row = QHBoxLayout(self)
        row.setContentsMargins(12, 8, 12, 8)
        row.setSpacing(12)

        idx_lbl = QLabel(str(index))
        idx_lbl.setObjectName("Muted")
        idx_lbl.setFixedWidth(26)
        idx_lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        row.addWidget(idx_lbl)

        self.artwork = ArtworkView(
            width=42,
            height=42,
            url=result.thumbnail_url,
            circle=False,
            radius=6,
            placeholder_icon="music",
        )
        row.addWidget(self.artwork)

        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        title_lbl = QLabel(result.title)
        title_lbl.setObjectName("CardTitle")
        title_lbl.setToolTip(result.title)
        artist_lbl = QLabel(result.artist_name or "")
        artist_lbl.setObjectName("SmallMuted")
        title_col.addWidget(title_lbl)
        title_col.addWidget(artist_lbl)
        row.addLayout(title_col, 3)

        releases = result.raw_data.get("releases") or []
        album_title = ""
        if releases and isinstance(releases[0], dict):
            album_title = str(releases[0].get("title") or "")
        album_lbl = QLabel(album_title or "Single")
        album_lbl.setObjectName("SmallMuted")
        album_lbl.setToolTip(album_title or "Single")
        row.addWidget(album_lbl, 2)

        duration = ""
        if " - " in (result.subtitle or ""):
            duration = result.subtitle.rsplit(" - ", 1)[-1].strip()
        if duration.lower() in {"unknown", "unknown length"}:
            duration = ""
        dur_lbl = QLabel(duration or "--:--")
        dur_lbl.setObjectName("SmallMuted")
        dur_lbl.setFixedWidth(54)
        dur_lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        row.addWidget(dur_lbl)

        self.select_btn = self._init_select_button()
        row.addWidget(self.select_btn)

        self.set_selected(selected)


class VideoCard(_SelectableCardBase):
    """YouTube-inspired 16:9 video card with duration overlay and clean metadata."""

    def __init__(self, result: SearchResult, selected: bool = False, theme_name: str = "dark", parent: QWidget | None = None) -> None:
        super().__init__(result, selected, theme_name, parent)
        self.setObjectName("MediaCard")
        self.setFixedWidth(284)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 12)
        layout.setSpacing(8)

        duration = str(result.raw_data.get("duration") or "")
        if duration.lower() in {"unknown", "unknown length"}:
            duration = ""

        self.artwork = ArtworkView(
            width=264,
            height=148,
            url=result.thumbnail_url,
            circle=False,
            radius=10,
            placeholder_icon="video",
            duration_text=duration or None,
        )
        layout.addWidget(self.artwork, 0, Qt.AlignHCenter)

        title_row = QHBoxLayout()
        title_row.setSpacing(8)
        title_lbl = QLabel(result.title)
        title_lbl.setObjectName("CardTitle")
        title_lbl.setWordWrap(True)
        title_lbl.setMaximumHeight(40)
        title_lbl.setToolTip(result.title)
        title_row.addWidget(title_lbl, 1)

        self.select_btn = self._init_select_button()
        title_row.addWidget(self.select_btn, 0, Qt.AlignTop)
        layout.addLayout(title_row)

        channel = str(result.raw_data.get("channel") or result.artist_name or "")
        views = _format_views(result.raw_data.get("view_count"))
        meta = " • ".join(part for part in (channel, views) if part) or "YouTube"
        meta_lbl = QLabel()
        meta_lbl.setObjectName("SmallMuted")
        meta_lbl.setText(_elide(meta_lbl, meta, 256))
        layout.addWidget(meta_lbl)

        url = str(result.raw_data.get("url") or "")
        tooltip_lines = [result.title, meta]
        if url:
            tooltip_lines.append(f"Source: {url}")
        self.setToolTip("\n".join(tooltip_lines))

        self.set_selected(selected)


class SkeletonCard(QFrame):
    """Lightweight loading placeholder card for grid views."""

    def __init__(self, *, width: int = 196, thumb_height: int = 140, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("SkeletonCard")
        self.setFixedWidth(width)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        thumb = QFrame()
        thumb.setObjectName("SkeletonBlock")
        thumb.setFixedHeight(thumb_height)
        layout.addWidget(thumb)

        line1 = QFrame()
        line1.setObjectName("SkeletonBlock")
        line1.setFixedHeight(14)
        layout.addWidget(line1)

        line2 = QFrame()
        line2.setObjectName("SkeletonBlock")
        line2.setFixedHeight(11)
        line2.setMaximumWidth(int(width * 0.65))
        layout.addWidget(line2)


class SkeletonRow(QFrame):
    """Lightweight loading placeholder row for list views."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("SkeletonCard")
        self.setFixedHeight(58)
        row = QHBoxLayout(self)
        row.setContentsMargins(12, 8, 12, 8)
        row.setSpacing(12)

        thumb = QFrame()
        thumb.setObjectName("SkeletonBlock")
        thumb.setFixedSize(40, 40)
        row.addWidget(thumb)

        col = QVBoxLayout()
        col.setSpacing(6)
        l1 = QFrame()
        l1.setObjectName("SkeletonBlock")
        l1.setFixedHeight(13)
        l1.setMaximumWidth(280)
        l2 = QFrame()
        l2.setObjectName("SkeletonBlock")
        l2.setFixedHeight(10)
        l2.setMaximumWidth(180)
        col.addWidget(l1)
        col.addWidget(l2)
        row.addLayout(col, 1)
