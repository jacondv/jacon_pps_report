"""
FloatingBar: a small panel that floats over the 3D viewport and holds a
toolbar (tools, camera views, selection actions).

It is a child of the VTK interactor widget itself — the same way the inline
note editor is — because the render window is a native window: a sibling
widget positioned over it would be painted underneath.

By default the bar is pinned to one edge of the viewport (its anchor). The
user can drag it by its grip anywhere inside the viewport; the position is
then kept as a fraction of the free space, so it stays in the same relative
place when the window is resized, and can be saved/restored. The bar also
re-fits whenever its toolbar's size changes (e.g. an action's text changes),
and never grows past the viewport: when the viewport is too small for every
button, the toolbar's own overflow menu (») holds the rest.
"""

from typing import Optional, Tuple

from PySide6.QtCore import QEvent, QPoint, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QBoxLayout, QFrame, QToolBar, QWidget

ANCHOR_LEFT = "left"            # left edge, vertically centered
ANCHOR_TOP_RIGHT = "top_right"  # top-right corner
ANCHOR_BOTTOM = "bottom"        # bottom edge, horizontally centered

_ANCHORS = (ANCHOR_LEFT, ANCHOR_TOP_RIGHT, ANCHOR_BOTTOM)

_GRIP_THICKNESS = 10
# While a bar is dragged, re-render the 3D view behind it at most this often
# (~30 fps): rendering a multi-million-point cloud on every mouse move would
# make the drag stutter.
_REPAINT_INTERVAL_MS = 33


class _Grip(QWidget):
    """Dotted handle the bar is dragged by."""

    def __init__(self, bar: "FloatingBar", vertical_bar: bool):
        super().__init__(bar)
        self._bar = bar
        self._vertical_bar = vertical_bar
        self._drag_offset: Optional[QPoint] = None
        self.setCursor(Qt.CursorShape.SizeAllCursor)
        self.setToolTip("Drag to move")
        if vertical_bar:
            self.setFixedHeight(_GRIP_THICKNESS)
        else:
            self.setFixedWidth(_GRIP_THICKNESS)

    def sizeHint(self) -> QSize:
        return QSize(_GRIP_THICKNESS, _GRIP_THICKNESS)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        color = QColor(self.palette().color(self.foregroundRole()))
        color.setAlpha(140)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        cx, cy = self.width() / 2, self.height() / 2
        for i in (-1, 0, 1):
            for j in (-1, 1):
                dx, dy = (i * 5, j * 2) if self._vertical_bar else (j * 2, i * 5)
                painter.drawEllipse(int(cx + dx - 1), int(cy + dy - 1), 2, 2)
        painter.end()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = event.position().toPoint()
            event.accept()

    def mouseMoveEvent(self, event) -> None:
        if self._drag_offset is None:
            return
        parent_pos = self._bar.mapToParent(self.mapTo(self._bar, event.position().toPoint()))
        grip_origin = self.mapTo(self._bar, QPoint(0, 0))
        self._bar.move_to(parent_pos - grip_origin - self._drag_offset)
        event.accept()

    def mouseReleaseEvent(self, event) -> None:
        if self._drag_offset is not None and event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = None
            self._bar.flush_repaint()
            self._bar.moved.emit()
            event.accept()


class FloatingBar(QFrame):
    moved = Signal()  # the user finished dragging the bar

    def __init__(self, viewport_widget: QWidget, toolbar: QToolBar, anchor: str, margin: int = 12):
        if anchor not in _ANCHORS:
            raise ValueError(f"unknown anchor {anchor!r}")
        super().__init__(viewport_widget)
        self.setObjectName(f"floating_bar_{anchor}")
        self.anchor = anchor
        self.margin = margin
        self.toolbar = toolbar
        # None = pinned to the anchor; else (fx, fy) in [0, 1] of free space.
        self._pos_frac: Optional[Tuple[float, float]] = None
        self._repaint_timer = QTimer(self)
        self._repaint_timer.setSingleShot(True)
        self._repaint_timer.setInterval(_REPAINT_INTERVAL_MS)
        self._repaint_timer.timeout.connect(self.flush_repaint)

        # Opaque so it stays readable over any 3D content.
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setAutoFillBackground(True)
        self.setFrameShape(QFrame.Shape.StyledPanel)

        vertical = anchor == ANCHOR_LEFT
        toolbar.setOrientation(Qt.Orientation.Vertical if vertical else Qt.Orientation.Horizontal)
        toolbar.setMovable(False)
        toolbar.setFloatable(False)

        layout = QBoxLayout(
            QBoxLayout.Direction.TopToBottom if vertical else QBoxLayout.Direction.LeftToRight, self
        )
        layout.setContentsMargins(2, 2, 2, 2)
        layout.setSpacing(2)
        self.grip = _Grip(self, vertical)
        layout.addWidget(self.grip, 0, Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(toolbar)

        viewport_widget.installEventFilter(self)
        toolbar.installEventFilter(self)
        self.show()
        self.reposition()

    # ------------------------------------------------------------------ position
    def eventFilter(self, obj, event) -> bool:
        if obj is self.parentWidget() and event.type() in (QEvent.Type.Resize, QEvent.Type.Show):
            self.reposition()
        elif obj is self.toolbar and event.type() == QEvent.Type.LayoutRequest:
            self.reposition()
        return False

    def _fitted_size(self) -> QSize:
        """The bar's natural size, shrunk along its length to fit inside the
        viewport (minus the margins) — the toolbar then moves the buttons
        that don't fit into its overflow menu."""
        parent = self.parentWidget()
        hint = self.sizeHint()
        minimum = self.minimumSizeHint()
        max_w = max(parent.width() - 2 * self.margin, minimum.width())
        max_h = max(parent.height() - 2 * self.margin, minimum.height())
        return QSize(min(hint.width(), max_w), min(hint.height(), max_h))

    def _free_space(self, size: QSize) -> Tuple[int, int]:
        parent = self.parentWidget()
        return max(parent.width() - size.width(), 0), max(parent.height() - size.height(), 0)

    def _anchored_pos(self, size: QSize) -> QPoint:
        parent = self.parentWidget()
        pw, ph = parent.width(), parent.height()
        if self.anchor == ANCHOR_LEFT:
            return QPoint(self.margin, (ph - size.height()) // 2)
        if self.anchor == ANCHOR_TOP_RIGHT:
            return QPoint(pw - size.width() - self.margin, self.margin)
        return QPoint((pw - size.width()) // 2, ph - size.height() - self.margin)

    def reposition(self) -> None:
        """Fit the bar to its toolbar and place it: at the user's dragged
        position if there is one, else pinned to its anchor. Always kept
        inside the viewport and on top."""
        if self.parentWidget() is None:
            return
        size = self._fitted_size()
        self.resize(size)
        if self._pos_frac is None:
            pos = self._anchored_pos(size)
        else:
            free_w, free_h = self._free_space(size)
            pos = QPoint(round(self._pos_frac[0] * free_w), round(self._pos_frac[1] * free_h))
        self._place(pos)

    def _place(self, pos: QPoint) -> None:
        free_w, free_h = self._free_space(self.size())
        old_geometry = self.geometry()
        self.move(min(max(pos.x(), 0), free_w), min(max(pos.y(), 0), free_h))
        self.raise_()
        if self.geometry() != old_geometry and not self._repaint_timer.isActive():
            self._repaint_timer.start()

    def flush_repaint(self) -> None:
        """The viewport is a native OpenGL window: Qt does not redraw the
        area a moved child leaves behind, so without this the bar leaves a
        trail of stale copies. Ask the viewport to re-render (its paintEvent
        renders the scene) and repaint the other bars, which the trail may
        have covered. Moves schedule this at most every
        _REPAINT_INTERVAL_MS; releasing a drag calls it right away."""
        self._repaint_timer.stop()
        parent = self.parentWidget()
        if parent is None:
            return
        parent.update()
        for sibling in parent.findChildren(FloatingBar):
            if sibling is not self:
                sibling.update()

    def move_to(self, pos: QPoint) -> None:
        """Move the bar (user drag) and remember where, relative to the
        viewport's free space."""
        self._place(pos)
        free_w, free_h = self._free_space(self.size())
        self._pos_frac = (
            self.x() / free_w if free_w else 0.0,
            self.y() / free_h if free_h else 0.0,
        )

    # ------------------------------------------------------------------ persistence
    def position_fraction(self) -> Optional[Tuple[float, float]]:
        """The dragged position, or None while pinned to the anchor."""
        return self._pos_frac

    def set_position_fraction(self, frac: Optional[Tuple[float, float]]) -> None:
        if frac is not None:
            frac = (min(max(float(frac[0]), 0.0), 1.0), min(max(float(frac[1]), 0.0), 1.0))
        self._pos_frac = frac
        self.reposition()

    def reset_position(self) -> None:
        """Back to the default anchored position."""
        self.set_position_fraction(None)
