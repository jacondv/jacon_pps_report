"""Exporting over a PDF that is still open in a viewer: warn, let the user
close it and retry, or cancel without touching the file."""

import ctypes
import sys

import pytest
from PySide6.QtWidgets import QMessageBox

from pps.ui.main_window import file_is_locked

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows file locking")


class _ExclusiveHandle:
    """Open a file with no sharing, like Acrobat holding an open PDF."""

    def __init__(self, path):
        kernel32 = ctypes.windll.kernel32
        kernel32.CreateFileW.restype = ctypes.c_void_p
        self._handle = kernel32.CreateFileW(str(path), 0x80000000, 0, None, 3, 0x80, None)
        assert self._handle not in (None, ctypes.c_void_p(-1).value)

    def close(self):
        ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(self._handle))


def test_file_is_locked(tmp_path):
    pdf = tmp_path / "report.pdf"
    assert not file_is_locked(str(pdf))  # doesn't exist yet
    pdf.write_bytes(b"%PDF")
    assert not file_is_locked(str(pdf))
    handle = _ExclusiveHandle(pdf)
    try:
        assert file_is_locked(str(pdf))
    finally:
        handle.close()
    assert not file_is_locked(str(pdf))


def _window(qtbot):
    from pps.ui.main_window import MainWindow

    window = MainWindow()
    qtbot.addWidget(window)
    return window


def test_cancel_keeps_the_open_file(qtbot, tmp_path, monkeypatch):
    pdf = tmp_path / "report.pdf"
    pdf.write_bytes(b"%PDF")
    handle = _ExclusiveHandle(pdf)
    asked = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: asked.append(1) or QMessageBox.StandardButton.Cancel)
    try:
        assert _window(qtbot)._wait_until_writable(str(pdf)) is False
    finally:
        handle.close()
    assert asked == [1]
    assert pdf.read_bytes() == b"%PDF"


def test_retry_after_closing_the_file_continues(qtbot, tmp_path, monkeypatch):
    pdf = tmp_path / "report.pdf"
    pdf.write_bytes(b"%PDF")
    handle = _ExclusiveHandle(pdf)

    def user_closes_viewer_then_retries(*_args, **_kwargs):
        handle.close()
        return QMessageBox.StandardButton.Retry

    monkeypatch.setattr(QMessageBox, "warning", user_closes_viewer_then_retries)
    assert _window(qtbot)._wait_until_writable(str(pdf)) is True
