"""Camera view preset toolbar: Iso / Top / Front, the other views under a
"More" menu, then Reset."""

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import QMenu, QToolBar, QToolButton

from pps.render import camera
from pps.ui.icons import load_icon

# (label, view function, shortcut, icon name)
_PRIMARY_VIEWS = [
    ("Iso", camera.view_iso, "I", "view_iso"),
    ("Top", camera.view_top, "T", "view_top"),
    ("Front", camera.view_front, "F", "view_front"),
]
_MORE_VIEWS = [
    # Shift+T: the opposite of Top (plain G belongs to the Annotation tool).
    ("Bottom", camera.view_bottom, "Shift+T", "view_bottom"),
    ("Back", camera.view_back, "B", "view_back"),
    ("Right", camera.view_right, "R", "view_right"),
    ("Left", camera.view_left, "L", "view_left"),
]
_RESET_VIEW = ("Reset", camera.reset_view, "Home", "view_reset")


class ViewToolbar(QToolBar):
    def __init__(self, viewport, parent=None):
        super().__init__("View", parent)
        self.setObjectName("toolbar_view")
        self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.setIconSize(QSize(18, 18))

        self._actions = []
        self._icon_names = []
        self._icon_color = "#dfe3ea"

        for spec in _PRIMARY_VIEWS:
            self.addAction(self._make_action(viewport, *spec))

        self.more_menu = QMenu("More", self)
        for spec in _MORE_VIEWS:
            self.more_menu.addAction(self._make_action(viewport, *spec))
        more_button = QToolButton(self)
        more_button.setText("More")
        more_button.setMenu(self.more_menu)
        more_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        more_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.addWidget(more_button)

        self.addSeparator()
        self.addAction(self._make_action(viewport, *_RESET_VIEW))

    def _make_action(self, viewport, label, view_fn, shortcut, icon_name) -> QAction:
        action = QAction(label, self)
        action.setIcon(load_icon(icon_name, self._icon_color))
        action.setShortcut(QKeySequence(shortcut))
        action.triggered.connect(self._make_handler(viewport, view_fn))
        self._actions.append(action)
        self._icon_names.append(icon_name)
        return action

    @staticmethod
    def _make_handler(viewport, view_fn):
        def handler(_checked=False):
            view_fn(viewport.plotter)
            viewport.render()

        return handler

    def set_icon_color(self, color: str) -> None:
        self._icon_color = color
        for action, icon_name in zip(self._actions, self._icon_names):
            action.setIcon(load_icon(icon_name, color))
