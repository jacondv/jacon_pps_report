"""
Each annotation tool (note, annotation, distance, area) remembers the last
color/font size the user gave one of its objects, across sessions, and new
objects start from it.
"""

import numpy as np
import pytest

from pps.app.settings import AppSettings
from pps.render.overlay import Overlay
from pps.scene.annotations import NoteAnnotation
from pps.scene.document import Document
from pps.scene.measurements import AreaMeasurement, DistanceMeasurement
from pps.scene.styles import (
    DEFAULT_STYLES,
    KIND_ANNOTATION,
    KIND_AREA,
    KIND_DISTANCE,
    KIND_NOTE,
    style_kind,
)
from pps.tools import measure_distance as measure_distance_module
from pps.tools.base import MouseButton, PointerEvent, PointerEventType, ToolContext
from pps.tools.measure_distance import MeasureDistanceTool
from pps.tools.note import NoteTool


class _FakeRenderer:
    def AddActor(self, actor):
        pass

    def RemoveActor(self, actor):
        pass


class _FakeViewport:
    plotter = None


def _ctx(document, styles):
    return ToolContext(
        document=document,
        viewport=_FakeViewport(),
        overlay=Overlay(_FakeRenderer()),
        undo_stack=document.undo_stack,
        set_status=lambda s: None,
        request_render=lambda: None,
        default_style=lambda kind: styles[kind],
    )


def _press(x, y):
    return PointerEvent(kind=PointerEventType.PRESS, x=x, y=y, button=MouseButton.LEFT)


def test_style_kind_per_object():
    assert style_kind(NoteAnnotation(text="a")) == KIND_NOTE
    assert style_kind(NoteAnnotation(text="a", anchor=(0.0, 0.0, 0.0))) == KIND_ANNOTATION
    assert style_kind(DistanceMeasurement(p1=(0, 0, 0), p2=(1, 0, 0))) == KIND_DISTANCE
    assert style_kind(AreaMeasurement(outline=[], sources=[], centroid=(0, 0, 0))) == KIND_AREA


def test_settings_remember_style_per_kind(qtbot):
    settings = AppSettings()
    assert settings.annotation_style(KIND_AREA) == DEFAULT_STYLES[KIND_AREA]

    settings.remember_annotation_style(KIND_AREA, "#ff0000", 22)

    reloaded = AppSettings()
    assert reloaded.annotation_style(KIND_AREA) == ("#ff0000", 22)
    assert reloaded.annotation_style(KIND_DISTANCE) == DEFAULT_STYLES[KIND_DISTANCE]


def test_new_distance_uses_remembered_style(qtbot, monkeypatch):
    document = Document()
    document.load_point_cloud(
        source_path="C:/data/sample.ply", project_info=None,
        points=np.zeros((1, 3)), distances=np.zeros(1), distance_field="distances",
        target_min=0.0, target_max=100.0,
    )
    picks = {(0, 0): (0.0, 0.0, 0.0), (30, 40): (3.0, 4.0, 0.0)}
    monkeypatch.setattr(measure_distance_module, "pick_nearest_point_3d", lambda x, y, plotter: picks[(x, y)])
    monkeypatch.setattr(measure_distance_module, "project_to_screen", lambda pts, plotter: np.zeros((len(pts), 2)))

    styles = dict(DEFAULT_STYLES, **{KIND_DISTANCE: ("#123456", 20)})
    tool = MeasureDistanceTool()
    tool.activate(_ctx(document, styles))
    tool.handle_pointer(_press(0, 0))
    tool.handle_pointer(_press(30, 40))

    m = document.measurements[0]
    assert (m.color, m.font_size) == ("#123456", 20)


def test_new_note_falls_back_to_remembered_style(qtbot):
    document = Document()
    styles = dict(DEFAULT_STYLES, **{KIND_NOTE: ("#abcdef", 18)})
    tool = NoteTool(note_editor=lambda existing, pos: {"text": "hi"})
    tool._viewport_size = lambda: (800, 600)
    tool.activate(_ctx(document, styles))

    tool.handle_pointer(_press(10, 10))

    note = document.annotations[0]
    assert (note.color, note.font_size) == ("#abcdef", 18)


def test_main_window_remembers_style_of_created_and_edited_objects(qtbot):
    from pps.scene.commands import AddMeasurementCommand, UpdateMeasurementCommand
    from pps.ui.main_window import MainWindow

    window = MainWindow()
    qtbot.addWidget(window)
    doc = window.document

    area = AreaMeasurement(outline=[], sources=[], centroid=(0, 0, 0), color="#00ff00", font_size=16)
    doc.undo_stack.push(AddMeasurementCommand(doc, area))
    assert window.settings_store.annotation_style(KIND_AREA) == ("#00ff00", 16)

    doc.undo_stack.push(UpdateMeasurementCommand(doc, area.id, color="#ff8800", font_size=24))
    assert window.settings_store.annotation_style(KIND_AREA) == ("#ff8800", 24)
    # other kinds untouched
    assert window.settings_store.annotation_style(KIND_DISTANCE) == DEFAULT_STYLES[KIND_DISTANCE]
