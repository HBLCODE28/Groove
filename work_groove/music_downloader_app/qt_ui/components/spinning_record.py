from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QBrush, QColor, QPainter, QPen, QRadialGradient
from PySide6.QtWidgets import QWidget


class SpinningRecordWidget(QWidget):
    """Lightweight animated vinyl record used as a compact Groove brand element."""

    def __init__(self, size: int = 64, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._angle = 0
        self.setFixedSize(size, size)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self.setAttribute(Qt.WA_TranslucentBackground, True)

    def start(self) -> None:
        if not self._timer.isActive():
            self._timer.start(30)

    def stop(self) -> None:
        self._timer.stop()

    def _tick(self) -> None:
        self._angle = (self._angle + 2) % 360
        self.update()

    def paintEvent(self, event) -> None:
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)

        w, h = self.width(), self.height()
        cx, cy = w / 2.0, h / 2.0
        radius = min(w, h) / 2.0 - 2.0
        rect = QRectF(cx - radius, cy - radius, radius * 2, radius * 2)

        grad = QRadialGradient(cx - radius * 0.25, cy - radius * 0.25, radius * 1.2)
        grad.setColorAt(0.0, QColor("#2D2B38"))
        grad.setColorAt(0.55, QColor("#18181F"))
        grad.setColorAt(1.0, QColor("#0E0E12"))
        painter.setPen(Qt.NoPen)
        painter.setBrush(QBrush(grad))
        painter.drawEllipse(rect)

        painter.save()
        painter.translate(cx, cy)
        painter.rotate(self._angle)
        painter.translate(-cx, -cy)

        for inset_ratio, alpha in ((0.18, 120), (0.34, 85), (0.50, 70)):
            inset = radius * inset_ratio
            pen = QPen(QColor(167, 139, 250, alpha), 1.4)
            painter.setPen(pen)
            painter.setBrush(Qt.NoBrush)
            painter.drawEllipse(rect.adjusted(inset, inset, -inset, -inset))

        arc_pen = QPen(QColor("#A78BFA"), max(2.0, radius * 0.08))
        arc_pen.setCapStyle(Qt.RoundCap)
        painter.setPen(arc_pen)
        inset = radius * 0.24
        painter.drawArc(rect.adjusted(inset, inset, -inset, -inset), 20 * 16, 65 * 16)
        painter.restore()

        painter.setPen(Qt.NoPen)
        painter.setBrush(QBrush(QColor("#8B5CF6")))
        label_r = radius * 0.32
        painter.drawEllipse(QRectF(cx - label_r, cy - label_r, label_r * 2, label_r * 2))

        painter.setBrush(QBrush(QColor("#101014")))
        hole_r = radius * 0.10
        painter.drawEllipse(QRectF(cx - hole_r, cy - hole_r, hole_r * 2, hole_r * 2))
