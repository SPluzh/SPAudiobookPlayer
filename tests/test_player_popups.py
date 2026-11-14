from unittest.mock import MagicMock, patch

from PyQt6.QtCore import QPoint, QRect
from PyQt6.QtWidgets import QPushButton, QWidget

from player import PlayerWidget


def _make_mock_screen(geometry: QRect, available: QRect = None):
    screen = MagicMock()
    screen.geometry.return_value = geometry
    screen.availableGeometry.return_value = available or geometry
    return screen


class TestPlayerPopupsPositioning:
    """Verify player button popups stay within screen bounds."""

    def test_popup_clamped_to_right_and_flipped_above_near_bottom_right(self):
        widget = PlayerWidget()
        screen_geo = QRect(0, 0, 1920, 1040)
        mock_screen = _make_mock_screen(screen_geo)

        popup = QWidget(widget)
        popup.setFixedSize(220, 120)

        button = QPushButton(widget)
        button.setFixedSize(40, 30)
        # Button near bottom-right corner of maximized window
        button.mapToGlobal = lambda pt: QPoint(1870 + pt.x(), 1005 + pt.y())

        with patch("player.QApplication.screenAt", return_value=mock_screen):
            widget._show_popup_for_button(popup, button)

        # Should be clamped horizontally and flipped above button (1005 - 120 = 885)
        assert popup.x() >= screen_geo.left() + 8
        assert popup.x() + popup.width() <= screen_geo.right() - 8 + 1
        assert popup.y() == 1005 - 120
        assert popup.y() >= screen_geo.top() + 8
        assert popup.y() + popup.height() <= screen_geo.bottom() - 8 + 1
        popup.hide()
        widget.close()

    def test_popup_clamped_when_available_geometry_exceeds_screen_geometry(self):
        widget = PlayerWidget()
        screen_geo = QRect(0, 0, 1707, 1010)
        # Simulate Windows fractional-DPI + docked taskbar Qt bug where availableGeometry extends past right edge
        avail_geo = QRect(112, 0, 1632, 1010)
        mock_screen = _make_mock_screen(screen_geo, avail_geo)

        popup = QWidget(widget)
        popup.setFixedSize(296, 86)

        button = QPushButton(widget)
        button.setFixedSize(40, 26)
        button.mapToGlobal = lambda pt: QPoint(1568 + pt.x(), 32 + pt.y())

        with patch("player.QApplication.screenAt", return_value=mock_screen):
            widget._show_popup_for_button(popup, button)

        assert popup.x() + popup.width() <= screen_geo.right() - 8 + 1
        assert popup.x() >= avail_geo.left() + 8
        popup.hide()
        widget.close()

    def test_popup_clamped_on_secondary_monitor_with_offset(self):
        widget = PlayerWidget()
        screen_geo = QRect(1920, 0, 1280, 1000)
        mock_screen = _make_mock_screen(screen_geo)

        popup = QWidget(widget)
        popup.setFixedSize(260, 140)

        button = QPushButton(widget)
        button.setFixedSize(40, 30)
        # Button near left edge of secondary monitor, slightly overhanging left or right
        button.mapToGlobal = lambda pt: QPoint(3170 + pt.x(), 100 + pt.y())

        with patch("player.QApplication.screenAt", return_value=mock_screen):
            widget._show_popup_for_button(popup, button)

        assert popup.x() + popup.width() <= screen_geo.right() - 8 + 1
        assert popup.x() >= screen_geo.left() + 8
        # Fits below button cleanly
        assert popup.y() == 130
        popup.hide()
        widget.close()

    def test_pitch_and_denoiser_popups_stay_inside_screen(self):
        widget = PlayerWidget()
        screen_geo = QRect(0, 0, 1366, 728)
        mock_screen = _make_mock_screen(screen_geo)

        for btn, show_fn, popup in [
            (widget.pitch_btn, widget.show_pitch_popup, widget.pitch_popup),
            (widget.noise_suppression_btn, widget.show_vad_slider_popup, widget.vad_popup),
            (widget.deesser_btn, widget.show_deesser_popup, widget.deesser_popup),
            (widget.compressor_btn, widget.show_compressor_popup, widget.compressor_popup),
            (widget.volume_boost_btn, widget.show_volume_boost_popup, widget.volume_boost_popup),
            (widget.timer_btn, widget.show_timer_popup, widget.timer_popup),
        ]:
            btn.mapToGlobal = lambda pt: QPoint(1320 + pt.x(), 695 + pt.y())
            with patch("player.QApplication.screenAt", return_value=mock_screen):
                show_fn(QPoint(0, 0))

            assert popup.x() >= screen_geo.left() + 8
            assert popup.x() + popup.width() <= screen_geo.right() - 8 + 1
            assert popup.y() >= screen_geo.top() + 8
            assert popup.y() + popup.height() <= screen_geo.bottom() - 8 + 1
            popup.hide()

        widget.close()
