"""Project info printed on the report (Site, Job Name, Segment, Date & Time)
is read from the file name and can be edited in the Properties dock; edits
are undoable, saved in the project, and used by the report."""

import numpy as np

from pps.core.filename_parser import parse_filename
from pps.report.core.html_pdf_generator import HTMLPDFGenerator
from pps.scene.commands import SetReportInfoCommand
from pps.scene.document import Document
from pps.scene.project_io import load_project, save_project
from pps.ui.main_window import _safe_file_name

PLY = "Projects/Tunnel A/J1/J1#20260203_093652#SCAN003.ply"


def _document(ply=PLY):
    doc = Document()
    doc.load_point_cloud(ply, parse_filename(ply), np.zeros((3, 3)), np.zeros(3), "distances", 40, 60)
    return doc


def test_edit_is_used_on_the_report_and_undoable(qtbot):
    doc = _document()
    info = doc.project_info
    assert info.value("site") == "Tunnel A" and info.value("segment") == "3"

    doc.undo_stack.push(SetReportInfoCommand(doc, {"site": "Tunnel B", "segment": " 7 "}))
    assert info.value("site") == "Tunnel B" and info.value("segment") == "7"
    assert info.is_overridden("site") and not info.is_overridden("job_name")
    rows = HTMLPDFGenerator._project_rows(None, info, None, None, None, {})
    assert [r[:2] for r in rows] == [
        ("Site", "Tunnel B"), ("Job Name", "J1"), ("Segment", "7"), ("Date & Time", "03-Feb-2026 09:36:52"),
    ]

    doc.undo_stack.undo()
    assert info.overrides == {} and info.value("site") == "Tunnel A"


def test_blank_or_unchanged_value_follows_the_file_name(qtbot):
    doc = _document()
    doc._set_report_overrides({"site": "  ", "job_name": "J1", "segment": "9"})
    assert doc.project_info.overrides == {"segment": "9"}


def test_edits_are_saved_in_the_project(qtbot, tmp_path):
    ply = tmp_path / "Tunnel A" / "J1" / "J1#20260203_093652#SCAN003.ply"
    ply.parent.mkdir(parents=True)
    ply.write_bytes(b"")
    doc = _document(str(ply))
    doc._set_report_overrides({"date_time": "04-Feb-2026 08:00"})
    path = str(tmp_path / "p.ppsproj")
    save_project(doc, path)

    class _Cloud:
        points = np.zeros((3, 3))
        distances = np.zeros(3)

    reopened = Document()
    load_project(reopened, path, lambda _path, _field: _Cloud())
    assert reopened.project_info.value("date_time") == "04-Feb-2026 08:00"


def test_dock_edit_reset_and_bold(qtbot):
    from pps.ui.docks.properties_dock import PropertiesDock

    doc = _document()
    dock = PropertiesDock(doc)
    qtbot.addWidget(dock)
    site = dock.info_edits["site"]
    assert site.text() == "Tunnel A" and not site.font().bold()
    assert not dock.btn_reset_info.isEnabled()

    site.setText("Tunnel B")
    site.editingFinished.emit()
    assert doc.project_info.value("site") == "Tunnel B"
    assert site.font().bold() and dock.btn_reset_info.isEnabled()
    assert doc.undo_stack.undoText() == "Edit Site"

    dock.btn_reset_info.click()
    assert site.text() == "Tunnel A" and not site.font().bold()


def test_default_pdf_name_is_a_valid_file_name():
    assert _safe_file_name('A:B/C\D|E?.pdf') == "A-B-C-D-E-.pdf"


def test_missing_fields_are_orange_in_the_dock(qtbot):
    from pps.ui.docks.properties_dock import PropertiesDock

    doc = _document("J1#20260203_093652#cloud_07.ply")  # no Site folder, no SCAN number
    info = doc.project_info
    assert info.missing_fields() == ["Site", "Job Name", "Segment"]
    dock = PropertiesDock(doc)
    qtbot.addWidget(dock)
    assert dock.info_edits["segment"].property("missing") is True
    assert "f59e0b" in dock.info_edits["segment"].styleSheet()
    assert dock.info_edits["date_time"].property("missing") is False

    dock.info_edits["segment"].setText("4")
    dock.info_edits["segment"].editingFinished.emit()
    assert dock.info_edits["segment"].styleSheet() == ""
    assert info.missing_fields() == ["Site", "Job Name"]


def test_export_warns_about_missing_info_and_cancel_stops(qtbot, monkeypatch, sample_ply_path):
    from PySide6.QtWidgets import QFileDialog, QMessageBox

    from pps.ui.main_window import MainWindow

    window = MainWindow()
    qtbot.addWidget(window)
    window._load_file(sample_ply_path)
    assert window.document.project_info.missing_fields()  # sample has no SCAN number

    warnings, dialogs = [], []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: warnings.append(a[2]) or QMessageBox.StandardButton.Cancel)
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: dialogs.append("calc") or QMessageBox.StandardButton.Cancel)
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: dialogs.append("save") or ("", ""))

    window._on_export_pdf()
    assert len(warnings) == 1 and "Segment" in warnings[0]
    assert dialogs == []  # stopped before Calculate / the save dialog

    window._on_export_pdf(missing_info_confirmed=True)  # resumed after Calculate
    assert len(warnings) == 1
