"""
Floating bars over the 3D view: they re-fit when their toolbar grows (no
button may end up in the overflow menu), can be dragged inside the
viewport, keep their relative place on resize, and remember their position.
"""

import pytest
from PySide6.QtCore import QPoint
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QToolBar, QWidget

from pps.ui.widgets.floating_bar import ANCHOR_BOTTOM, ANCHOR_LEFT, ANCHOR_TOP_RIGHT, FloatingBar


def _hidden_actions(toolbar):
    return [
        a.text() for a in toolbar.actions()
        if not a.isSeparator() and not toolbar.widgetForAction(a).isVisible()
    ]


@pytest.fixture
def viewport(qtbot):
    widget = QWidget()
    qtbot.addWidget(widget)
    widget.resize(800, 600)
    widget.show()
    qtbot.waitExposed(widget)
    return widget


def _bar(viewport, anchor, labels=("One", "Two", "Three")):
    toolbar = QToolBar()
    for label in labels:
        toolbar.addAction(QAction(label, toolbar))
    return FloatingBar(viewport, toolbar, anchor)


def test_default_anchored_positions(viewport, qtbot):
    left = _bar(viewport, ANCHOR_LEFT)
    top_right = _bar(viewport, ANCHOR_TOP_RIGHT)
    bottom = _bar(viewport, ANCHOR_BOTTOM)
    qtbot.wait(10)

    assert left.x() == left.margin
    assert top_right.geometry().right() == viewport.width() - top_right.margin - 1
    assert top_right.y() == top_right.margin
    assert bottom.geometry().bottom() == viewport.height() - bottom.margin - 1
    assert abs(bottom.geometry().center().x() - viewport.width() // 2) <= 1


def test_bar_refits_when_an_action_text_grows(viewport, qtbot):
    bar = _bar(viewport, ANCHOR_BOTTOM)
    first = bar.toolbar.actions()[0]
    width_before = bar.width()

    first.setText("A much, much longer label than before")
    qtbot.waitUntil(lambda: bar.width() > width_before)

    assert _hidden_actions(bar.toolbar) == []


def test_drag_keeps_bar_inside_and_relative_on_resize(viewport, qtbot):
    bar = _bar(viewport, ANCHOR_BOTTOM)

    bar.move_to(QPoint(5000, -50))  # way outside -> clamped to top-right
    assert bar.x() == viewport.width() - bar.width()
    assert bar.y() == 0
    assert bar.position_fraction() == (1.0, 0.0)

    bar.set_position_fraction((0.25, 0.75))
    viewport.resize(1000, 700)
    expected = (round(0.25 * (1000 - bar.width())), round(0.75 * (700 - bar.height())))
    qtbot.waitUntil(lambda: (bar.x(), bar.y()) == expected)

    bar.reset_position()
    assert bar.position_fraction() is None
    assert bar.geometry().bottom() == viewport.height() - bar.margin - 1


def test_bar_never_grows_past_a_small_viewport(viewport, qtbot):
    """On a narrow 3D view the bar shrinks to fit; the toolbar's overflow
    menu holds the buttons that don't fit, so none is cut off unreachable."""
    bar = _bar(viewport, ANCHOR_BOTTOM, labels=[f"Action number {i}" for i in range(12)])
    viewport.resize(400, 300)
    qtbot.waitUntil(lambda: bar.width() <= 400 - 2 * bar.margin)

    assert bar.geometry().left() >= 0
    assert bar.geometry().right() < viewport.width()
    assert _hidden_actions(bar.toolbar)  # some moved into the » menu


def test_main_window_action_bar_keeps_extract_buttons_after_extract(qtbot, sample_ply_path):
    from pps.ui.main_window import MainWindow

    window = MainWindow()
    qtbot.addWidget(window)
    window.resize(1400, 900)
    window.show()
    window._load_file(sample_ply_path)

    dock = window.selection_dock
    dock.spin_from.setValue(75)
    dock.spin_to.setValue(125)
    dock._on_filter_clicked()
    dock._on_extract_segment()
    qtbot.wait(50)

    assert window.action_undo.text().startswith("Undo Add segment")
    assert window.action_undo.iconText() == "Undo"
    assert _hidden_actions(window.action_toolbar) == []


def test_main_window_remembers_and_resets_bar_positions(qtbot):
    from pps.ui.main_window import MainWindow

    window = MainWindow()
    qtbot.addWidget(window)
    window.resize(1200, 800)
    window.show()
    qtbot.waitExposed(window)

    window.views_bar.move_to(QPoint(0, 0))
    window.views_bar.moved.emit()
    assert window.settings.value("floating_bars/views") is not None

    reopened = MainWindow()
    qtbot.addWidget(reopened)
    assert reopened.views_bar.position_fraction() == (0.0, 0.0)

    reopened._reset_layout()
    assert reopened.views_bar.position_fraction() is None
    assert reopened.settings.value("floating_bars/views") is None


def test_reset_layout_applies_now_and_survives_closing(qtbot, monkeypatch):
    """Reset used to only delete the saved state — closing the app then
    saved the current (un-reset) layout again, so the reset never applied."""
    from pps.ui.main_window import MainWindow

    window = MainWindow()
    qtbot.addWidget(window)
    window.show()
    qtbot.waitExposed(window)

    window.results_dock.hide()
    window._reset_layout()
    assert window.results_dock.isVisible()

    monkeypatch.setattr(window, "_confirm_discard_unsaved", lambda: True)
    window.close()

    reopened = MainWindow()
    qtbot.addWidget(reopened)
    reopened.show()
    qtbot.waitExposed(reopened)
    assert reopened.results_dock.isVisible()


def test_invalid_saved_bar_position_is_logged_and_dropped(qtbot, monkeypatch):
    from pps.ui import main_window as main_window_module
    from pps.ui.main_window import MainWindow

    # Through the module's QSettings: conftest points it at a per-test INI.
    main_window_module.QSettings("TunnelAnalyzer", "TunnelConcreteThicknessAnalyzer").setValue(
        "floating_bars/tools", "garbage"
    )
    # Spy on the module logger directly: caplog depends on logging state
    # other tests may have changed, which made this order-dependent.
    warnings = []
    monkeypatch.setattr(main_window_module.logger, "warning", lambda msg, *args: warnings.append(msg % args))

    window = MainWindow()
    qtbot.addWidget(window)

    assert window.tools_bar.position_fraction() is None
    assert window.settings.value("floating_bars/tools") is None
    assert any("invalid saved position" in w for w in warnings)


def test_view_and_tool_shortcuts_do_not_clash(qtbot):
    from PySide6.QtGui import QKeySequence

    from pps.ui.main_window import MainWindow

    window = MainWindow()
    qtbot.addWidget(window)

    owners = {}
    for action in window.findChildren(QAction):
        for shortcut in action.shortcuts():
            key = shortcut.toString()
            if key:
                owners.setdefault(key, set()).add(action.text())
    clashes = {k: v for k, v in owners.items() if len(v) > 1}
    assert clashes == {}
    assert "Shift+T" in owners and owners["Shift+T"] == {"Bottom"}


def test_clear_and_extract_need_a_selection(qtbot, sample_ply_path):
    from pps.ui.main_window import MainWindow

    window = MainWindow()
    qtbot.addWidget(window)
    window._load_file(sample_ply_path)
    dock = window.selection_dock
    actions = (dock.action_clear, dock.action_extract_inside, dock.action_extract_outside)

    assert not any(a.isEnabled() for a in actions)
    layers_before = len(window.document.layer_manager.layers)
    dock._on_crop()  # even if triggered anyway: no whole-cloud copy
    assert len(window.document.layer_manager.layers) == layers_before

    dock.spin_from.setValue(75)
    dock.spin_to.setValue(125)
    dock._on_filter_clicked()
    assert all(a.isEnabled() for a in actions)


def test_moving_a_bar_rerenders_the_3d_view_behind_it(qtbot):
    """The 3D view is a native OpenGL window, so Qt never redraws the spot a
    dragged bar leaves: without an explicit re-render the bar left a trail
    of stale copies over the scene and over the other bars."""
    from pps.render.viewport import Viewport

    viewport = Viewport()
    qtbot.addWidget(viewport)
    viewport.resize(800, 600)
    viewport.show()
    qtbot.waitExposed(viewport)

    bar = _bar(viewport.interactor_widget, ANCHOR_BOTTOM)
    other = _bar(viewport.interactor_widget, ANCHOR_LEFT)
    qtbot.wait(50)

    from PySide6.QtCore import QEvent, QObject

    class _PaintCounter(QObject):
        def __init__(self):
            super().__init__()
            self.count = 0

        def eventFilter(self, obj, event):
            if event.type() == QEvent.Type.Paint:
                self.count += 1
            return False

    renders = []
    viewport.plotter.ren_win.AddObserver("StartEvent", lambda *_: renders.append(1))
    other_paints = _PaintCounter()
    other.installEventFilter(other_paints)

    bar.move_to(QPoint(30, 30))
    qtbot.waitUntil(lambda: bool(renders) and other_paints.count > 0, timeout=2000)

    viewport.close()
