import os
import sys
from pathlib import Path

import pytest
from PyQt6.QtCore import QPoint, QRect, QSize, Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from player import (
    MicroPlayerWidget,
    clamp_point_to_screens,
    get_screen_available_geometry,
    snap_point_to_rect,
)


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        app = QApplication(sys.argv)
    return app


@pytest.fixture
def micro_widget(qapp):
    widget = MicroPlayerWidget()
    yield widget
    widget.stop()
    widget.force_close()
    widget.deleteLater()


class TestSnapPointToRect:
    BOUNDS = QRect(0, 0, 1920, 1040)
    SIZE = QSize(196, 50)

    def test_snap_top_left_corner(self):
        pos = snap_point_to_rect(QPoint(10, 12), self.SIZE, self.BOUNDS, snap_distance=16)
        assert pos == QPoint(0, 0)

    def test_snap_top_right_corner(self):
        max_x = 1920 - 196
        pos = snap_point_to_rect(QPoint(max_x - 10, 8), self.SIZE, self.BOUNDS, snap_distance=16)
        assert pos == QPoint(max_x, 0)

    def test_snap_bottom_left_corner(self):
        max_y = 1040 - 50
        pos = snap_point_to_rect(QPoint(12, max_y - 14), self.SIZE, self.BOUNDS, snap_distance=16)
        assert pos == QPoint(0, max_y)

    def test_snap_bottom_right_corner(self):
        max_x = 1920 - 196
        max_y = 1040 - 50
        pos = snap_point_to_rect(QPoint(max_x - 5, max_y - 5), self.SIZE, self.BOUNDS, snap_distance=16)
        assert pos == QPoint(max_x, max_y)

    def test_snap_edges_independently(self):
        pos = snap_point_to_rect(QPoint(10, 400), self.SIZE, self.BOUNDS, snap_distance=16)
        assert pos == QPoint(0, 400)

        pos_y = snap_point_to_rect(QPoint(500, 10), self.SIZE, self.BOUNDS, snap_distance=16)
        assert pos_y == QPoint(500, 0)

    def test_preserves_position_outside_snap_zone(self):
        pos = snap_point_to_rect(QPoint(300, 300), self.SIZE, self.BOUNDS, snap_distance=16)
        assert pos == QPoint(300, 300)

    def test_clamps_out_of_bounds_coordinates(self):
        max_x = 1920 - 196
        max_y = 1040 - 50
        assert snap_point_to_rect(QPoint(-50, -30), self.SIZE, self.BOUNDS) == QPoint(0, 0)
        assert snap_point_to_rect(QPoint(2500, 1500), self.SIZE, self.BOUNDS) == QPoint(max_x, max_y)


class TestClampPointToScreens:
    SIZE = QSize(196, 50)
    PRIMARY = QRect(0, 0, 1920, 1040)
    SECONDARY = QRect(1920, 0, 1280, 1024)

    def test_none_position_falls_back_to_primary_bottom_right(self):
        pos = clamp_point_to_screens(None, self.SIZE, [self.PRIMARY, self.SECONDARY], margin=8)
        assert pos == QPoint(1920 - 196 - 8, 1040 - 50 - 8)

    def test_valid_position_on_primary_monitor(self):
        pos = clamp_point_to_screens(QPoint(100, 200), self.SIZE, [self.PRIMARY, self.SECONDARY])
        assert pos == QPoint(100, 200)

    def test_valid_position_on_secondary_monitor(self):
        pos = clamp_point_to_screens(QPoint(2200, 300), self.SIZE, [self.PRIMARY, self.SECONDARY])
        assert pos == QPoint(2200, 300)

    def test_disconnected_secondary_monitor_falls_back_to_primary(self):
        pos = clamp_point_to_screens(QPoint(2200, 300), self.SIZE, [self.PRIMARY], margin=8)
        assert pos == QPoint(1920 - 196 - 8, 1040 - 50 - 8)


class TestMicroPlayerWidget:
    def test_update_book_progress_and_non_clickable_bar(self, micro_widget):
        micro_widget.set_book_title("Test Book")
        micro_widget.update_book_progress(1800.0, 3600.0)

        assert micro_widget.progress_bar.value() == 500
        tooltip = micro_widget.progress_bar.toolTip()
        assert "Test Book" in tooltip
        assert "50%" in tooltip
        assert micro_widget.progress_bar.testAttribute(
            Qt.WidgetAttribute.WA_TransparentForMouseEvents
        )

        # Clicking the progress bar must not alter its value
        QTest.mouseClick(micro_widget.progress_bar, Qt.MouseButton.LeftButton)
        assert micro_widget.progress_bar.value() == 500

    def test_state_sync_methods(self, micro_widget):
        micro_widget.set_book_title("Dune")
        assert micro_widget._book_title == "Dune"

        micro_widget.set_playing(True)
        assert micro_widget._is_playing is True

        micro_widget.set_playing(False)
        assert micro_widget._is_playing is False

        micro_widget.set_opacity_level(0.7)
        assert pytest.approx(micro_widget.windowOpacity(), abs=0.02) == 0.7

    def test_control_signals(self, micro_widget):
        play_hits = []
        rewind_hits = []
        micro_widget.play_clicked.connect(lambda: play_hits.append(True))
        micro_widget.rewind_clicked.connect(lambda sec: rewind_hits.append(sec))

        QTest.mouseClick(micro_widget.play_btn, Qt.MouseButton.LeftButton)
        QTest.mouseClick(micro_widget.btn_rw10, Qt.MouseButton.LeftButton)
        QTest.mouseClick(micro_widget.btn_ff10, Qt.MouseButton.LeftButton)

        assert len(play_hits) == 1
        assert rewind_hits == [-10, 10]

    def test_restore_signals(self, micro_widget):
        restores = []
        micro_widget.restore_requested.connect(lambda: restores.append(True))

        # 1. Restore button click
        QTest.mouseClick(micro_widget.btn_restore, Qt.MouseButton.LeftButton)
        # 2. Double-click on drag handle
        QTest.mouseDClick(micro_widget.drag_handle, Qt.MouseButton.LeftButton)
        # 3. Middle-click on widget
        QTest.mouseClick(micro_widget, Qt.MouseButton.MiddleButton)
        # 4. Esc key
        QTest.keyClick(micro_widget, Qt.Key.Key_Escape)
        # 5. Shift+P key
        QTest.keyClick(micro_widget, Qt.Key.Key_P, Qt.KeyboardModifier.ShiftModifier)

        assert len(restores) == 5

    def test_context_menu_has_speed_and_opacity_sliders_and_no_quit(self, micro_widget):
        from translations import tr

        speed_hits = []
        opacity_hits = []
        micro_widget.speed_changed.connect(lambda val: speed_hits.append(val))
        micro_widget.opacity_changed.connect(lambda val: opacity_hits.append(val))
        micro_widget.set_speed(24)
        micro_widget.set_opacity_level(0.85)

        menu = micro_widget.build_context_menu()
        action_texts = [a.text() for a in menu.actions() if not a.isSeparator()]

        assert tr("micro.quit") not in action_texts
        for act in menu.actions():
            if not act.isSeparator() and not act.isCheckable() and act.text():
                assert not act.icon().isNull()
        assert micro_widget._menu_speed_slider.value() == 24
        assert micro_widget._menu_opacity_slider.value() == 85

        micro_widget._menu_speed_slider.setValue(32)
        assert speed_hits == [32]
        assert micro_widget._speed_pos == 32

        micro_widget._menu_opacity_slider.setValue(60)
        assert len(opacity_hits) == 1
        assert pytest.approx(opacity_hits[0], abs=0.01) == 0.6
        assert pytest.approx(micro_widget.windowOpacity(), abs=0.02) == 0.6

    def test_screen_available_geometry_stays_within_screen_bounds(self, qapp):
        for screen in qapp.screens():
            geo = screen.geometry()
            avail = get_screen_available_geometry(screen)
            assert geo.contains(avail)
            assert avail.x() + avail.width() <= geo.x() + geo.width()
            assert avail.y() + avail.height() <= geo.y() + geo.height()

    def test_window_title_syncs_with_book_title_and_update_texts(self, micro_widget):
        from translations import tr, trf

        assert micro_widget.windowTitle() == tr("window.title")

        micro_widget.set_book_title("Dune")
        assert micro_widget.windowTitle() == trf("window.title_with_book", title="Dune")

        micro_widget.update_texts()
        assert micro_widget.windowTitle() == trf("window.title_with_book", title="Dune")

        micro_widget.set_book_title("")
        assert micro_widget.windowTitle() == tr("window.title")

    def test_external_close_delegates_to_close_requested_and_force_close_closes(self, micro_widget):
        close_hits = []
        micro_widget.close_requested.connect(lambda: close_hits.append(True))

        micro_widget.show()
        assert micro_widget.isVisible()

        # External close (e.g. Alt+F4 or taskbar close) should be intercepted
        assert micro_widget.close() is False
        assert len(close_hits) == 1
        assert micro_widget.isVisible()

        # Parent-initiated force_close() should close without emitting close_requested
        micro_widget.force_close()
        assert len(close_hits) == 1
        assert not micro_widget.isVisible()

    def test_set_minimize_to_tray_toggles_window_and_tool_flags(self, micro_widget):
        micro_widget.move(120, 140)
        micro_widget.show()
        pos_before = micro_widget.pos()

        assert micro_widget.windowType() == Qt.WindowType.Window
        assert bool(micro_widget.windowFlags() & Qt.WindowType.FramelessWindowHint)
        assert bool(micro_widget.windowFlags() & Qt.WindowType.WindowStaysOnTopHint)

        micro_widget.set_minimize_to_tray(True)
        assert micro_widget.windowType() == Qt.WindowType.Tool
        assert bool(micro_widget.windowFlags() & Qt.WindowType.FramelessWindowHint)
        assert bool(micro_widget.windowFlags() & Qt.WindowType.WindowStaysOnTopHint)
        assert micro_widget.isVisible()
        assert micro_widget.pos() == pos_before

        micro_widget.set_always_on_top(False)
        assert micro_widget.windowType() == Qt.WindowType.Tool
        assert not bool(micro_widget.windowFlags() & Qt.WindowType.WindowStaysOnTopHint)

        micro_widget.set_minimize_to_tray(False)
        assert micro_widget.windowType() == Qt.WindowType.Window
        assert bool(micro_widget.windowFlags() & Qt.WindowType.FramelessWindowHint)
        assert not bool(micro_widget.windowFlags() & Qt.WindowType.WindowStaysOnTopHint)
        assert micro_widget.isVisible()
        assert micro_widget.pos() == pos_before

    def test_context_menu_contains_minimize_to_tray_action(self, micro_widget, monkeypatch):
        from PyQt6.QtWidgets import QSystemTrayIcon
        from translations import tr

        monkeypatch.setattr(QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True))
        toggled_hits = []
        micro_widget.minimize_to_tray_toggled.connect(lambda val: toggled_hits.append(val))

        menu = micro_widget.build_context_menu()
        tray_actions = [a for a in menu.actions() if a.text() == tr("micro.minimize_to_tray")]
        assert len(tray_actions) == 1
        tray_action = tray_actions[0]
        assert tray_action.isCheckable()
        assert tray_action.isEnabled()
        assert not tray_action.isChecked()

        tray_action.trigger()
        assert toggled_hits == [True]
        assert micro_widget._minimize_to_tray is True
        assert micro_widget.windowType() == Qt.WindowType.Tool

    def test_tray_unavailable_keeps_window_flag_and_disables_menu_action(self, micro_widget, monkeypatch):
        from PyQt6.QtWidgets import QSystemTrayIcon
        from translations import tr

        monkeypatch.setattr(QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: False))
        micro_widget.show()
        assert micro_widget.windowType() == Qt.WindowType.Window

        menu = micro_widget.build_context_menu()
        tray_actions = [a for a in menu.actions() if a.text() == tr("micro.minimize_to_tray")]
        assert len(tray_actions) == 1
        assert not tray_actions[0].isEnabled()
        assert micro_widget.isVisible()
        assert micro_widget.windowType() == Qt.WindowType.Window


class TestMicroTrayLifecycle:
    def test_micro_tray_lifecycle_and_activations(self, qapp, monkeypatch):
        from unittest.mock import MagicMock
        from PyQt6.QtCore import QObject, pyqtSignal
        from PyQt6.QtWidgets import QMainWindow, QSystemTrayIcon
        import main as main_mod

        class _FakeSignal:
            def __init__(self):
                self._callbacks = []

            def connect(self, cb):
                self._callbacks.append(cb)

            def emit(self, *args):
                for cb in list(self._callbacks):
                    cb(*args)

        class FakeTray:
            ActivationReason = QSystemTrayIcon.ActivationReason

            def __init__(self, icon=None, parent=None):
                self.activated = _FakeSignal()
                self.visible = False
                self.tooltip = ""
                self.menu = None
                self.icon = icon
                self.deleted = False

            @staticmethod
            def isSystemTrayAvailable():
                return True

            def show(self):
                self.visible = True

            def hide(self):
                self.visible = False

            def isVisible(self):
                return self.visible

            def setContextMenu(self, menu):
                self.menu = menu

            def setToolTip(self, tip):
                self.tooltip = tip

            def setIcon(self, icon):
                self.icon = icon

            def deleteLater(self):
                self.deleted = True

        monkeypatch.setattr(main_mod, "QSystemTrayIcon", FakeTray)
        monkeypatch.setattr(QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True))

        win = main_mod.AudiobookPlayerWindow.__new__(main_mod.AudiobookPlayerWindow)
        QMainWindow.__init__(win)
        win.micro_player = None
        win.micro_tray = None
        win.micro_interface = False
        win.minimal_interface = False
        win.micro_minimize_to_tray = True
        win.micro_always_on_top = True
        win.micro_opacity = 1.0
        win.micro_x = None
        win.micro_y = None
        win.show_visualizer = False
        win.auto_rewind = False
        win.normal_geometry = None
        win.minimal_geometry = None
        win.db_file = ":memory:"
        win.taskbar_progress = MagicMock()
        win.taskbar_progress.taskbar = None
        win.drop_overlay = MagicMock()
        win.drop_overlay.isVisible.return_value = False

        win.player = MagicMock()
        win.player.is_playing.return_value = False
        win.player.speed_pos = 20
        win.player.speed = win.player.effective_speed = 1.0
        win.playback_controller = MagicMock()
        win.playback_controller.current_audiobook_path = "Book/Chapter1.mp3"
        win.playback_controller.current_audiobook_id = None
        win.playback_controller.total_duration = 100.0
        win.playback_controller._url_loading = False
        win.playback_controller.get_audiobook_title.return_value = "Test Book"
        win.playback_controller.get_current_position.return_value = 25.0
        win.save_settings = MagicMock()
        win.save_last_session = MagicMock()
        win.toggle_play = MagicMock()
        win.library_widget = MagicMock()
        win.player_widget = MagicMock()

        win.show()
        win.toggle_micro_interface(True)

        assert win.micro_interface is True
        assert not win.isVisible()
        assert win.micro_player is not None
        assert win.micro_player.isVisible()
        assert win.micro_player.windowType() == Qt.WindowType.Tool
        assert win.micro_tray is not None
        assert win.micro_tray.isVisible()
        assert "Test Book" in win.micro_tray.tooltip
        assert qapp.quitOnLastWindowClosed() is False

        # Trigger raises micro player
        win.micro_player.hide()
        win.micro_tray.activated.emit(QSystemTrayIcon.ActivationReason.Trigger)
        assert win.micro_player.isVisible()

        # MiddleClick toggles play
        win.micro_tray.activated.emit(QSystemTrayIcon.ActivationReason.MiddleClick)
        win.toggle_play.assert_called_once()

        # DoubleClick restores main window and hides tray
        win.micro_tray.activated.emit(QSystemTrayIcon.ActivationReason.DoubleClick)
        assert win.micro_interface is False
        assert win.isVisible()
        assert not win.micro_player.isVisible()
        assert not win.micro_tray.isVisible()
        assert qapp.quitOnLastWindowClosed() is True

        # Re-enter micro mode and verify closeEvent cleans up tray
        win.toggle_micro_interface(True)
        tray_ref = win.micro_tray
        assert tray_ref.isVisible()
        win.close()
        assert not tray_ref.isVisible()
        assert tray_ref.deleted is True
        assert win.micro_tray is None
        assert qapp.quitOnLastWindowClosed() is True

    def test_close_from_tray_mode_quits_event_loop(self, qapp, monkeypatch):
        """Regression test: closing from micro tray mode must exit qapp.exec() without hanging."""
        from unittest.mock import MagicMock
        import main as main_mod
        from PyQt6.QtCore import QTimer
        from PyQt6.QtWidgets import QMainWindow, QSystemTrayIcon

        class FakeTray:
            @staticmethod
            def isSystemTrayAvailable():
                return True

            def __init__(self, icon, parent=None):
                self.activated = MagicMock()
                self.activated.connect = MagicMock()
                self.visible = False

            def show(self):
                self.visible = True

            def hide(self):
                self.visible = False

            def isVisible(self):
                return self.visible

            def setContextMenu(self, menu):
                pass

            def setToolTip(self, tip):
                pass

            def setIcon(self, icon):
                pass

            def deleteLater(self):
                pass

        monkeypatch.setattr(main_mod, "QSystemTrayIcon", FakeTray)
        monkeypatch.setattr(QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True))

        win = main_mod.AudiobookPlayerWindow.__new__(main_mod.AudiobookPlayerWindow)
        QMainWindow.__init__(win)
        win.micro_player = None
        win.micro_tray = None
        win.micro_interface = False
        win.minimal_interface = False
        win.micro_minimize_to_tray = True
        win.micro_always_on_top = True
        win.micro_opacity = 1.0
        win.micro_x = None
        win.micro_y = None
        win.show_visualizer = False
        win.auto_rewind = False
        win.normal_geometry = None
        win.minimal_geometry = None
        win.db_file = ":memory:"
        win.taskbar_progress = MagicMock()
        win.taskbar_progress.taskbar = None
        win.drop_overlay = MagicMock()
        win.drop_overlay.isVisible.return_value = False
        win.player = MagicMock()
        win.player.is_playing.return_value = False
        win.player.speed_pos = 20
        win.player.speed = win.player.effective_speed = 1.0
        win.playback_controller = MagicMock()
        win.playback_controller.current_audiobook_path = None
        win.playback_controller.current_audiobook_id = None
        win.playback_controller.total_duration = 0.0
        win.playback_controller._url_loading = False
        win.save_settings = MagicMock()
        win.save_last_session = MagicMock()
        win.library_widget = MagicMock()
        win.player_widget = MagicMock()

        win.show()
        win.toggle_micro_interface(True)
        assert qapp.quitOnLastWindowClosed() is False

        timed_out = False

        def on_timeout():
            nonlocal timed_out
            timed_out = True
            qapp.quit()

        safety_timer = QTimer()
        safety_timer.setSingleShot(True)
        safety_timer.timeout.connect(on_timeout)
        safety_timer.start(1500)

        QTimer.singleShot(20, win.close)
        qapp.exec()
        safety_timer.stop()

        assert timed_out is False
        assert qapp.quitOnLastWindowClosed() is True

    def test_menubar_corner_buttons_stay_visible_after_menu_rebuild(self, qapp, monkeypatch):
        """Corner buttons in menuBar must remain visible and right-aligned on language switch."""
        from unittest.mock import MagicMock
        import main as main_mod
        from PyQt6.QtWidgets import QMainWindow, QToolButton

        win = main_mod.AudiobookPlayerWindow.__new__(main_mod.AudiobookPlayerWindow)
        QMainWindow.__init__(win)
        win.resize(640, 400)
        win.minimal_interface = False
        win.micro_interface = False
        win.always_on_top = False
        win.show_visualizer = True
        win.show_nesting_lines = True
        win.show_status_triangle = True
        win.show_statusbar = True
        win.remember_filter_folders = True
        win.current_language = "en"
        win._initial_reveal_done = True
        win.library_widget = MagicMock()
        win.taskbar_progress = MagicMock()
        win.taskbar_progress.taskbar = None
        win.drop_overlay = MagicMock()
        win.drop_overlay.isVisible.return_value = False
        for name in (
            "show_settings", "rescan_directory", "show_statistics", "open_library_folder",
            "change_language", "reveal_current_audiobook", "toggle_minimal_interface",
            "toggle_micro_interface", "toggle_always_on_top", "toggle_visualizer",
            "toggle_nesting_lines", "toggle_status_triangle", "toggle_statusbar",
            "toggle_remember_filter_folders", "show_appearance_settings",
            "check_for_updates_manual", "show_about",
        ):
            setattr(win, name, MagicMock())

        win.setup_menu()
        win.show()
        qapp.processEvents()
        assert win.mini_corner_btn.isVisible()
        assert win.micro_corner_btn.isVisible()

        corner = win._menu_corner_widget
        menubar = win.menuBar()
        assert corner.x() + corner.width() == menubar.width()

        # Simulate update_all_texts() rebuilding the menu bar with a much longer translation
        orig_tr = main_mod.tr
        monkeypatch.setattr(
            main_mod,
            "tr",
            lambda key, *args, **kw: {
                "menu.mini_player": "Very Long Mini Player Label",
                "menu.micro_interface": "Very Long Micro Player Label",
            }.get(key, orig_tr(key, *args, **kw)),
        )
        menubar.clear()
        win.setup_menu()
        qapp.processEvents()
        assert win.mini_corner_btn.isVisible()
        assert win.micro_corner_btn.isVisible()
        assert corner.x() + corner.width() == menubar.width()

        # Simulate switching to a much shorter translation without resizing the window
        monkeypatch.setattr(
            main_mod,
            "tr",
            lambda key, *args, **kw: {
                "menu.mini_player": "Mi",
                "menu.micro_interface": "Mc",
            }.get(key, orig_tr(key, *args, **kw)),
        )
        menubar.clear()
        win.setup_menu()
        qapp.processEvents()
        assert win.mini_corner_btn.isVisible()
        assert win.micro_corner_btn.isVisible()
        assert corner.x() + corner.width() == menubar.width()
        assert len(menubar.findChildren(QToolButton, "miniCornerBtn")) == 1
        assert len(menubar.findChildren(QToolButton, "microCornerBtn")) == 1
        win.hide()
        win.deleteLater()
