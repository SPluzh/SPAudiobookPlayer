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
    widget.close()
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
        micro_widget.set_speed(12)
        micro_widget.set_opacity_level(0.85)

        menu = micro_widget.build_context_menu()
        action_texts = [a.text() for a in menu.actions() if not a.isSeparator()]

        assert tr("micro.quit") not in action_texts
        for act in menu.actions():
            if not act.isSeparator() and not act.isCheckable() and act.text():
                assert not act.icon().isNull()
        assert micro_widget._menu_speed_slider.value() == 12
        assert micro_widget._menu_opacity_slider.value() == 85

        micro_widget._menu_speed_slider.setValue(16)
        assert speed_hits == [16]
        assert micro_widget._speed_pos == 16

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
