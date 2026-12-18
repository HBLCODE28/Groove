from __future__ import annotations

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtWidgets import QGridLayout, QSizePolicy, QWidget


class ResponsiveGrid(QWidget):
    """Multi-column card grid that recalculates columns on resize with debouncing."""

    def __init__(
        self,
        *,
        min_card_width: int = 180,
        spacing: int = 16,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("TransparentWidget")
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self._min_card_width = max(120, min_card_width)
        self._spacing = spacing
        self._cards: list[QWidget] = []
        self._current_columns = 0

        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setHorizontalSpacing(spacing)
        self._grid.setVerticalSpacing(spacing)
        self._grid.setAlignment(Qt.AlignTop | Qt.AlignLeft)

        self._resize_timer = QTimer(self)
        self._resize_timer.setSingleShot(True)
        self._resize_timer.setInterval(60)
        self._resize_timer.timeout.connect(self._relayout)

    def set_cards(self, cards: list[QWidget]) -> None:
        self.clear()
        self._cards = list(cards)
        self._current_columns = 0
        self._relayout()

    def clear(self) -> None:
        while self._grid.count():
            item = self._grid.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        self._cards.clear()
        self._current_columns = 0

    def minimumSizeHint(self) -> QSize:
        hint = super().minimumSizeHint()
        return QSize(0, hint.height())

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._resize_timer.start()

    def _compute_columns(self) -> int:
        width = max(self.width(), self._min_card_width)
        cols = max(1, (width + self._spacing) // (self._min_card_width + self._spacing))
        return int(cols)

    def _relayout(self) -> None:
        if not self._cards:
            return
        cols = self._compute_columns()
        if cols == self._current_columns and self._grid.count() == len(self._cards):
            return
        self._current_columns = cols

        while self._grid.count():
            self._grid.takeAt(0)

        for col in range(12):
            self._grid.setColumnStretch(col, 1 if col < cols else 0)

        for idx, card in enumerate(self._cards):
            row = idx // cols
            col = idx % cols
            self._grid.addWidget(card, row, col, Qt.AlignTop)
