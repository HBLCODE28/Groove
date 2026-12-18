from __future__ import annotations

import hashlib
import threading
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor

import requests
from PySide6.QtCore import QObject, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QLinearGradient, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import QLabel, QWidget

from music_downloader_app.config import THUMBNAIL_CACHE_DIR, USER_AGENT
from music_downloader_app.qt_ui.icons import get_pixmap


class ShimmerClock(QObject):
    """Shared lightweight 30fps phase clock for smooth synchronized card shimmer animations."""

    tick = Signal(float)

    def __init__(self) -> None:
        super().__init__()
        self._phase = 0.0
        self._subscribers = 0
        self._timer = QTimer(self)
        self._timer.setInterval(33)
        self._timer.timeout.connect(self._advance)

    @property
    def phase(self) -> float:
        return self._phase

    def subscribe(self, slot) -> None:
        self.tick.connect(slot)
        self._subscribers += 1
        if not self._timer.isActive():
            self._timer.start()

    def unsubscribe(self, slot) -> None:
        try:
            self.tick.disconnect(slot)
        except (RuntimeError, TypeError):
            pass
        self._subscribers = max(0, self._subscribers - 1)
        if self._subscribers == 0 and self._timer.isActive():
            self._timer.stop()

    def _advance(self) -> None:
        self._phase = (self._phase + 0.028) % 1.0
        self.tick.emit(self._phase)


_SHIMMER_CLOCK: ShimmerClock | None = None


def get_shimmer_clock() -> ShimmerClock:
    global _SHIMMER_CLOCK
    if _SHIMMER_CLOCK is None:
        _SHIMMER_CLOCK = ShimmerClock()
    return _SHIMMER_CLOCK


def paint_shimmer_rect(
    painter: QPainter,
    rect: QRectF,
    phase: float,
    *,
    base_color: QColor,
    highlight_color: QColor,
    radius: float = 8.0,
    circle: bool = False,
) -> None:
    """Paint a smooth diagonal shimmer wave clipped to a rounded rect or circle."""
    path = QPainterPath()
    if circle:
        path.addEllipse(rect)
    else:
        path.addRoundedRect(rect, radius, radius)

    span = rect.width() + rect.height()
    sweep_pos = (phase * 2.2 - 0.6) * span
    band = max(48.0, span * 0.38)
    grad = QLinearGradient(
        rect.left() + sweep_pos - band,
        rect.top(),
        rect.left() + sweep_pos + band,
        rect.bottom(),
    )
    grad.setColorAt(0.0, base_color)
    grad.setColorAt(0.5, highlight_color)
    grad.setColorAt(1.0, base_color)
    painter.fillPath(path, QBrush(grad))


class ThumbnailManager(QObject):
    """Bounded async thumbnail downloader with memory and disk caching."""

    image_loaded = Signal(str, bytes)
    image_failed = Signal(str)

    def __init__(self, max_workers: int = 4, memory_limit: int = 240) -> None:
        super().__init__()
        self._executor = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="groove-thumb")
        self._memory_limit = memory_limit
        self._cache: OrderedDict[str, bytes] = OrderedDict()
        self._inflight: set[str] = set()
        self._lock = threading.Lock()
        self._session = requests.Session()
        self._session.headers.update({"User-Agent": USER_AGENT})
        try:
            THUMBNAIL_CACHE_DIR.mkdir(parents=True, exist_ok=True)
        except Exception:
            pass

    def _disk_path(self, url: str):
        digest = hashlib.sha256(url.encode("utf-8", errors="ignore")).hexdigest()[:32]
        return THUMBNAIL_CACHE_DIR / f"{digest}.img"

    def get_cached(self, url: str) -> bytes | None:
        if not url:
            return None
        with self._lock:
            data = self._cache.get(url)
            if data is not None:
                self._cache.move_to_end(url)
                return data
        disk = self._disk_path(url)
        if disk.exists():
            try:
                data = disk.read_bytes()
                if data:
                    self._store_memory(url, data)
                    return data
            except Exception:
                return None
        return None

    def _store_memory(self, url: str, data: bytes) -> None:
        with self._lock:
            self._cache[url] = data
            self._cache.move_to_end(url)
            while len(self._cache) > self._memory_limit:
                self._cache.popitem(last=False)

    def request(self, url: str) -> bytes | None:
        """Return cached bytes immediately or schedule an async fetch."""
        if not url:
            return None
        cached = self.get_cached(url)
        if cached is not None:
            return cached
        with self._lock:
            if url in self._inflight:
                return None
            self._inflight.add(url)
        self._executor.submit(self._fetch, url)
        return None

    def _fetch(self, url: str) -> None:
        data: bytes | None = None
        try:
            response = self._session.get(url, timeout=12)
            response.raise_for_status()
            if response.content:
                data = response.content
                self._store_memory(url, data)
                try:
                    self._disk_path(url).write_bytes(data)
                except Exception:
                    pass
        except Exception:
            data = None
        finally:
            with self._lock:
                self._inflight.discard(url)
        if data:
            self.image_loaded.emit(url, data)
        else:
            self.image_failed.emit(url)


_MANAGER: ThumbnailManager | None = None


def get_thumbnail_manager() -> ThumbnailManager:
    global _MANAGER
    if _MANAGER is None:
        _MANAGER = ThumbnailManager()
    return _MANAGER


def _render_masked_pixmap(source: QPixmap, width: int, height: int, *, circle: bool, radius: int) -> QPixmap:
    scaled = source.scaled(width, height, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
    x = max(0, (scaled.width() - width) // 2)
    y = max(0, (scaled.height() - height) // 2)
    cropped = scaled.copy(x, y, width, height)

    output = QPixmap(width, height)
    output.fill(Qt.transparent)
    painter = QPainter(output)
    painter.setRenderHint(QPainter.Antialiasing, True)
    painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
    path = QPainterPath()
    if circle:
        path.addEllipse(QRectF(0, 0, width, height))
    else:
        path.addRoundedRect(QRectF(0, 0, width, height), radius, radius)
    painter.setClipPath(path)
    painter.drawPixmap(0, 0, cropped)
    painter.end()
    return output


class ArtworkView(QLabel):
    """Reusable rounded/circular artwork widget with async cached loading."""

    def __init__(
        self,
        *,
        width: int,
        height: int,
        url: str | None = None,
        circle: bool = False,
        radius: int = 10,
        placeholder_icon: str = "disc",
        duration_text: str | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._w = width
        self._h = height
        self._circle = circle
        self._radius = radius
        self._placeholder_icon = placeholder_icon
        self._url: str | None = None
        self._loading = False
        self._shimmer_connected = False
        self._shimmer_clock = get_shimmer_clock()
        self.setFixedSize(width, height)
        self.setAlignment(Qt.AlignCenter)

        self._duration_label: QLabel | None = None
        if duration_text:
            self._duration_label = QLabel(duration_text, self)
            self._duration_label.setObjectName("DurationOverlay")
            self._duration_label.adjustSize()
            self._position_overlay()

        self._manager = get_thumbnail_manager()
        self._manager.image_loaded.connect(self._on_image_loaded)
        self._manager.image_failed.connect(self._on_image_failed)
        self._apply_placeholder()
        if url:
            self.set_url(url)

    def _set_shimmer_active(self, active: bool) -> None:
        if active == self._shimmer_connected:
            return
        self._shimmer_connected = active
        if active:
            self._shimmer_clock.subscribe(self._on_shimmer_tick)
        else:
            self._shimmer_clock.unsubscribe(self._on_shimmer_tick)

    def _on_shimmer_tick(self, _phase: float) -> None:
        if self._loading and self.isVisible():
            self.update()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self._loading:
            self._set_shimmer_active(True)

    def hideEvent(self, event) -> None:
        self._set_shimmer_active(False)
        super().hideEvent(event)

    def closeEvent(self, event) -> None:
        self._set_shimmer_active(False)
        super().closeEvent(event)

    def paintEvent(self, event) -> None:
        if self._loading:
            painter = QPainter(self)
            painter.setRenderHint(QPainter.Antialiasing, True)
            paint_shimmer_rect(
                painter,
                QRectF(0, 0, self._w, self._h),
                self._shimmer_clock.phase,
                base_color=QColor("#272730"),
                highlight_color=QColor("#3C3C4A"),
                radius=float(self._radius),
                circle=self._circle,
            )
            painter.end()
            return
        super().paintEvent(event)

    def _position_overlay(self) -> None:
        if self._duration_label is None:
            return
        self._duration_label.adjustSize()
        margin = 8
        x = max(margin, self._w - self._duration_label.width() - margin)
        y = max(margin, self._h - self._duration_label.height() - margin)
        self._duration_label.move(x, y)

    def set_duration(self, duration_text: str | None) -> None:
        if not duration_text:
            if self._duration_label is not None:
                self._duration_label.setVisible(False)
            return
        if self._duration_label is None:
            self._duration_label = QLabel(duration_text, self)
            self._duration_label.setObjectName("DurationOverlay")
        self._duration_label.setText(duration_text)
        self._duration_label.setVisible(True)
        self._position_overlay()

    def set_url(self, url: str | None) -> None:
        if url == self._url:
            return
        self._url = url
        if not url:
            self._loading = False
            self._set_shimmer_active(False)
            self._apply_placeholder()
            return
        cached = self._manager.request(url)
        if cached:
            self._loading = False
            self._set_shimmer_active(False)
            self._apply_bytes(cached)
        else:
            self._loading = True
            self.setPixmap(QPixmap())
            if self.isVisible():
                self._set_shimmer_active(True)
            self.update()

    def _apply_placeholder(self) -> None:
        pixmap = QPixmap(self._w, self._h)
        pixmap.fill(Qt.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.Antialiasing, True)
        path = QPainterPath()
        if self._circle:
            path.addEllipse(QRectF(0, 0, self._w, self._h))
        else:
            path.addRoundedRect(QRectF(0, 0, self._w, self._h), self._radius, self._radius)
        painter.fillPath(path, QBrush(QColor("#2C2C35")))
        icon_size = max(20, min(self._w, self._h) // 3)
        icon_pm = get_pixmap(self._placeholder_icon, color="#A78BFA", size=icon_size)
        painter.drawPixmap((self._w - icon_size) // 2, (self._h - icon_size) // 2, icon_pm)
        painter.end()
        self.setPixmap(pixmap)

    def _on_image_loaded(self, url: str, data: bytes) -> None:
        if url == self._url:
            self._loading = False
            self._set_shimmer_active(False)
            self._apply_bytes(data)

    def _on_image_failed(self, url: str) -> None:
        if url == self._url:
            self._loading = False
            self._set_shimmer_active(False)
            self._apply_placeholder()

    def _apply_bytes(self, data: bytes) -> None:
        raw = QPixmap()
        if not raw.loadFromData(data):
            return
        self.setPixmap(_render_masked_pixmap(raw, self._w, self._h, circle=self._circle, radius=self._radius))
