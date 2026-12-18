from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QTextLayout
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from music_downloader_app.models import SearchResult
from music_downloader_app.qt_ui.icons import get_icon
from music_downloader_app.qt_ui.theme import get_palette
from music_downloader_app.qt_ui.thumbnails import ArtworkView, get_shimmer_clock, paint_shimmer_rect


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


def _elide_two_lines(font: QFont, text: str, max_width: int) -> str:
    """Wrap text to at most 2 lines and elide overflow on the 2nd line with '...'."""
    clean = " ".join(str(text or "").split())
    if not clean:
        return ""
    fm = QFontMetrics(font)
    if fm.horizontalAdvance(clean) <= max_width:
        return clean

    layout = QTextLayout(clean, font)
    layout.beginLayout()
    line1 = layout.createLine()
    if not line1.isValid():
        layout.endLayout()
        return fm.elidedText(clean, Qt.ElideRight, max_width)
    line1.setLineWidth(float(max_width))
    first_len = line1.textLength()
    layout.endLayout()

    first_part = clean[:first_len].rstrip()
    rest = clean[first_len:].lstrip()
    if not rest:
        return first_part
    second_part = fm.elidedText(rest, Qt.ElideRight, max_width)
    return f"{first_part}\n{second_part}"


class MarqueeLabel(QWidget):
    """Smooth ping-pong horizontal marquee label for long album titles.

    If text fits within the widget width, it renders statically.
    If text overflows, it scrolls smoothly to the end, pauses briefly,
    and smoothly returns to the start at a comfortable reading pace.
    """

    def __init__(
        self,
        text: str = "",
        *,
        theme_name: str = "dark",
        point_size: float = 10.5,
        bold: bool = True,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._text = str(text or "")
        self._theme_name = theme_name
        self._offset = 0.0
        self._direction = 1  # 1 = scrolling toward end, -1 = returning to start
        self._pause_ticks = 40  # ~1.0s initial pause at start (40 * 25ms)
        self._speed_px_per_tick = 0.72  # ~29 px/sec at 40fps: smooth, not too slow, not too fast
        self._overflow = 0

        font = QFont(self.font())
        font.setPointSizeF(point_size)
        font.setBold(bold)
        self.setFont(font)

        fm = QFontMetrics(font)
        self.setFixedHeight(fm.height() + 4)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setToolTip(self._text)

        self._timer = QTimer(self)
        self._timer.setInterval(25)
        self._timer.timeout.connect(self._tick)

    def set_text(self, text: str) -> None:
        self._text = str(text or "")
        self._offset = 0.0
        self._direction = 1
        self._pause_ticks = 40
        self.setToolTip(self._text)
        self._recalculate_overflow()
        self.update()

    def apply_theme(self, theme_name: str) -> None:
        self._theme_name = theme_name
        self.update()

    def _recalculate_overflow(self) -> None:
        fm = QFontMetrics(self.font())
        text_width = fm.horizontalAdvance(self._text)
        avail = max(0, self.width() - 2)
        self._overflow = max(0, text_width - avail + 6) if text_width > avail else 0
        if self._overflow <= 0:
            self._offset = 0.0
            self._direction = 1
            if self._timer.isActive():
                self._timer.stop()
        elif self.isVisible() and not self._timer.isActive():
            self._pause_ticks = 40
            self._timer.start()

    def _tick(self) -> None:
        if self._overflow <= 0:
            self._timer.stop()
            return
        if self._pause_ticks > 0:
            self._pause_ticks -= 1
            return

        self._offset += self._direction * self._speed_px_per_tick
        if self._offset >= self._overflow:
            self._offset = float(self._overflow)
            self._direction = -1
            self._pause_ticks = 44  # ~1.1s pause at end
        elif self._offset <= 0.0:
            self._offset = 0.0
            self._direction = 1
            self._pause_ticks = 44  # ~1.1s pause at start
        self.update()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._recalculate_overflow()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._recalculate_overflow()

    def hideEvent(self, event) -> None:
        if self._timer.isActive():
            self._timer.stop()
        super().hideEvent(event)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.TextAntialiasing, True)
        painter.setClipRect(self.rect())
        palette = get_palette(self._theme_name)
        painter.setPen(QColor(palette.text_primary))
        painter.setFont(self.font())
        fm = QFontMetrics(self.font())
        text_width = fm.horizontalAdvance(self._text)
        draw_rect = QRectF(-self._offset, 0.0, float(max(text_width + 12, self.width())), float(self.height()))
        painter.drawText(draw_rect, Qt.AlignVCenter | Qt.AlignLeft, self._text)
        painter.end()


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
    """Spotify-inspired artist card with circular portrait, star favorite button, and select circle."""

    opened = Signal(object)
    favorite_toggled = Signal(object)

    def __init__(
        self,
        result: SearchResult,
        selected: bool = False,
        theme_name: str = "dark",
        is_favorite: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(result, selected, theme_name, parent)
        self._favorite = is_favorite or bool(result.raw_data.get("_is_favorite"))
        self.setObjectName("MediaCard")
        self.setFixedWidth(196)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        self.fav_btn = QPushButton()
        self.fav_btn.setObjectName("GhostButton")
        self.fav_btn.setFixedSize(28, 28)
        self.fav_btn.setCursor(Qt.PointingHandCursor)
        self.fav_btn.setIconSize(QSize(16, 16))
        self.fav_btn.clicked.connect(self._on_fav_clicked)
        top.addWidget(self.fav_btn)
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

        self._update_fav_icon()
        self.set_selected(selected)

    def _on_fav_clicked(self) -> None:
        self.set_favorite(not self._favorite)
        self.favorite_toggled.emit(self.result)

    def set_favorite(self, favorite: bool) -> None:
        self._favorite = favorite
        self.result.raw_data["_is_favorite"] = favorite
        self._update_fav_icon()

    def _update_fav_icon(self) -> None:
        palette = get_palette(self._theme_name)
        if self._favorite:
            self.fav_btn.setIcon(get_icon("star_filled", color="#F59E0B", size=16))
            self.fav_btn.setToolTip("Remove from favorites")
        else:
            self.fav_btn.setIcon(get_icon("star", color=palette.text_secondary, size=16))
            self.fav_btn.setToolTip("Add to favorites")

    def apply_theme(self, theme_name: str) -> None:
        super().apply_theme(theme_name)
        self._update_fav_icon()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self.opened.emit(self.result)
            event.accept()
            return
        super().mousePressEvent(event)


class AlbumCard(_SelectableCardBase):
    """Spotify-style square album artwork card. Clicking opens album tracks; '+' selects whole album."""

    opened = Signal(object)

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
        self.title_lbl = MarqueeLabel(result.title, theme_name=theme_name, point_size=10.5, bold=True)
        header.addWidget(self.title_lbl, 1)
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

        if result.raw_data.get("_owned"):
            owned_count = int(result.raw_data.get("_owned_count") or 0)
            total_tracks = int(result.raw_data.get("_total_tracks") or 0)
            missing_count = result.raw_data.get("_missing_count")
            if total_tracks > 0 and isinstance(missing_count, int):
                if missing_count == 0:
                    owned_pill = QLabel("Full album in library")
                    owned_pill.setObjectName("OwnedPill")
                else:
                    owned_pill = QLabel(f"{missing_count} missing")
                    owned_pill.setObjectName("MissingPill")
            else:
                badge_text = f"In library ({owned_count})" if owned_count > 0 else "In library"
                owned_pill = QLabel(badge_text)
                owned_pill.setObjectName("OwnedPill")
            owned_pill.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
            layout.addWidget(owned_pill, 0, Qt.AlignLeft)

        self.setToolTip(f"{result.title}\nClick to view tracks • Click '+' to select full album")
        self.set_selected(selected)

    def apply_theme(self, theme_name: str) -> None:
        super().apply_theme(theme_name)
        self.title_lbl.apply_theme(theme_name)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self.opened.emit(self.result)
            event.accept()
            return
        super().mousePressEvent(event)


class SongRow(_SelectableCardBase):
    """Compact Spotify-inspired track list row."""

    subtitles_requested = Signal(object)  # SearchResult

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

        if result.raw_data.get("_owned"):
            owned_pill = QLabel("Downloaded")
            owned_pill.setObjectName("OwnedPill")
            owned_pill.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
            row.addWidget(owned_pill)

            if result.raw_data.get("_missing_subtitles"):
                sub_btn = QPushButton("Subtitles")
                sub_btn.setObjectName("SubtitlesButton")
                sub_btn.setCursor(Qt.PointingHandCursor)
                sub_btn.setIcon(get_icon("subtitles", color="#60A5FA", size=13))
                sub_btn.setIconSize(QSize(13, 13))
                sub_btn.setToolTip("Download subtitles (.srt) only")
                sub_btn.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)

                def _on_sub_click(_checked: bool = False, btn: QPushButton = sub_btn) -> None:
                    btn.setEnabled(False)
                    btn.setText("Fetching...")
                    self.subtitles_requested.emit(self.result)

                sub_btn.clicked.connect(_on_sub_click)
                row.addWidget(sub_btn)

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
        title_lbl = QLabel()
        title_lbl.setObjectName("CardTitle")
        title_font = QFont(title_lbl.font())
        title_font.setPointSizeF(10.5)
        title_font.setBold(True)
        title_lbl.setFont(title_font)
        title_lbl.setText(_elide_two_lines(title_font, result.title, 224))
        title_lbl.setWordWrap(False)
        title_lbl.setFixedHeight(42)
        title_lbl.setAlignment(Qt.AlignTop | Qt.AlignLeft)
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
    """Smooth animated shimmer loading placeholder card for grid views."""

    def __init__(
        self,
        *,
        width: int = 196,
        thumb_height: int = 140,
        theme_name: str = "dark",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("SkeletonCard")
        self._width = width
        self._thumb_height = thumb_height
        self._theme_name = theme_name
        self._clock = get_shimmer_clock()
        self._subscribed = False
        self.setFixedSize(width, 12 + thumb_height + 10 + 14 + 10 + 11 + 14)

    def _set_subscribed(self, active: bool) -> None:
        if active == self._subscribed:
            return
        self._subscribed = active
        if active:
            self._clock.subscribe(self._on_tick)
        else:
            self._clock.unsubscribe(self._on_tick)

    def _on_tick(self, _phase: float) -> None:
        if self.isVisible():
            self.update()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._set_subscribed(True)

    def hideEvent(self, event) -> None:
        self._set_subscribed(False)
        super().hideEvent(event)

    def closeEvent(self, event) -> None:
        self._set_subscribed(False)
        super().closeEvent(event)

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        p = get_palette(self._theme_name)
        base = QColor(p.skeleton_hi)
        highlight = QColor("#3E3E4C") if p.name == "dark" else QColor("#FFFFFF")
        phase = self._clock.phase

        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        inner_w = float(self.width() - 24)
        paint_shimmer_rect(
            painter,
            QRectF(12.0, 12.0, inner_w, float(self._thumb_height)),
            phase,
            base_color=base,
            highlight_color=highlight,
            radius=10.0,
        )
        y1 = float(12 + self._thumb_height + 10)
        paint_shimmer_rect(
            painter,
            QRectF(12.0, y1, inner_w * 0.85, 14.0),
            phase,
            base_color=base,
            highlight_color=highlight,
            radius=6.0,
        )
        y2 = y1 + 22.0
        paint_shimmer_rect(
            painter,
            QRectF(12.0, y2, inner_w * 0.58, 11.0),
            phase,
            base_color=base,
            highlight_color=highlight,
            radius=5.0,
        )
        painter.end()


class SkeletonRow(QFrame):
    """Smooth animated shimmer loading placeholder row for list views."""

    def __init__(self, *, theme_name: str = "dark", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("SkeletonCard")
        self._theme_name = theme_name
        self._clock = get_shimmer_clock()
        self._subscribed = False
        self.setFixedHeight(58)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def _set_subscribed(self, active: bool) -> None:
        if active == self._subscribed:
            return
        self._subscribed = active
        if active:
            self._clock.subscribe(self._on_tick)
        else:
            self._clock.unsubscribe(self._on_tick)

    def _on_tick(self, _phase: float) -> None:
        if self.isVisible():
            self.update()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._set_subscribed(True)

    def hideEvent(self, event) -> None:
        self._set_subscribed(False)
        super().hideEvent(event)

    def closeEvent(self, event) -> None:
        self._set_subscribed(False)
        super().closeEvent(event)

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        p = get_palette(self._theme_name)
        base = QColor(p.skeleton_hi)
        highlight = QColor("#3E3E4C") if p.name == "dark" else QColor("#FFFFFF")
        phase = self._clock.phase

        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        paint_shimmer_rect(
            painter,
            QRectF(12.0, 9.0, 40.0, 40.0),
            phase,
            base_color=base,
            highlight_color=highlight,
            radius=6.0,
        )
        paint_shimmer_rect(
            painter,
            QRectF(64.0, 13.0, min(280.0, max(120.0, self.width() * 0.38)), 13.0),
            phase,
            base_color=base,
            highlight_color=highlight,
            radius=6.0,
        )
        paint_shimmer_rect(
            painter,
            QRectF(64.0, 33.0, min(180.0, max(80.0, self.width() * 0.24)), 10.0),
            phase,
            base_color=base,
            highlight_color=highlight,
            radius=5.0,
        )
        painter.end()
