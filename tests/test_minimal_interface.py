from unittest.mock import MagicMock

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication, QMainWindow, QWidget

from main import AudiobookPlayerWindow


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def _make_dummy_window() -> QMainWindow:
    win = QMainWindow()
    win.normal_min_width = 700
    win.normal_min_height = 500
    win.minimal_width = 400
    win.minimal_height = 285
    win.show_statusbar = True
    win.show_subtitles = False
    win.minimal_interface = False
    win.normal_geometry = None
    win.minimal_geometry = None
    win.normal_splitter_state = None
    win.library_widget = QWidget(win)
    win.player_widget = QWidget(win)
    win.player_widget.file_list = QWidget(win.player_widget)
    win.save_settings = MagicMock()
    win.get_minimal_height = lambda: AudiobookPlayerWindow.get_minimal_height(win)
    win.setMinimumSize(win.normal_min_width, win.normal_min_height)
    win.resize(900, 600)
    return win


def test_toggle_minimal_interface_exits_maximized(qapp):
    win = _make_dummy_window()
    win.showMaximized()
    qapp.processEvents()
    assert win.isMaximized()

    AudiobookPlayerWindow.toggle_minimal_interface(win, True)
    qapp.processEvents()

    assert not win.isMaximized()
    assert not win.isFullScreen()
    assert not (win.windowFlags() & Qt.WindowType.WindowMaximizeButtonHint)
    assert win.minimumWidth() == win.maximumWidth() == win.minimal_width
    assert win.minimumHeight() == win.maximumHeight() == win.get_minimal_height()
    assert win.width() == win.minimal_width
    assert win.height() == win.get_minimal_height()

    AudiobookPlayerWindow.toggle_minimal_interface(win, False)
    qapp.processEvents()

    assert bool(win.windowFlags() & Qt.WindowType.WindowMaximizeButtonHint)
    assert win.maximumWidth() == 16777215
    assert win.maximumHeight() == 16777215
    assert win.isMaximized()
    import sys
    if sys.platform == "win32":
        import ctypes
        GWL_STYLE = -16
        WS_MAXIMIZEBOX = 0x00010000
        assert bool(ctypes.windll.user32.GetWindowLongW(int(win.winId()), GWL_STYLE) & WS_MAXIMIZEBOX)
    win.close()


def test_toggle_minimal_interface_exits_fullscreen(qapp):
    win = _make_dummy_window()
    win.showFullScreen()
    qapp.processEvents()
    assert win.isFullScreen()

    AudiobookPlayerWindow.toggle_minimal_interface(win, True)
    qapp.processEvents()

    assert not win.isFullScreen()
    assert not win.isMaximized()
    assert win.width() == win.minimal_width
    assert win.height() == win.get_minimal_height()

    AudiobookPlayerWindow.toggle_minimal_interface(win, False)
    qapp.processEvents()

    assert win.isFullScreen()
    win.close()


def test_toggle_minimal_interface_remembers_position(qapp):
    win = _make_dummy_window()
    win.move(100, 100)
    win.show()
    qapp.processEvents()

    # Enter minimal mode and move to a custom position
    AudiobookPlayerWindow.toggle_minimal_interface(win, True)
    qapp.processEvents()
    win.move(420, 310)
    qapp.processEvents()
    expected_pos = win.pos()

    # Exit minimal mode (restores normal position)
    AudiobookPlayerWindow.toggle_minimal_interface(win, False)
    qapp.processEvents()
    assert win.minimal_geometry is not None

    # Maximize normal window, then re-enter minimal mode
    win.showMaximized()
    qapp.processEvents()
    AudiobookPlayerWindow.toggle_minimal_interface(win, True)
    qapp.processEvents()

    assert not win.isMaximized()
    assert win.pos() == expected_pos
    assert win.width() == win.minimal_width
    assert win.height() == win.get_minimal_height()
    win.close()
