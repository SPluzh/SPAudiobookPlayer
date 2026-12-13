import pytest
from PyQt6.QtWidgets import QApplication

import main
from translations import trf


@pytest.mark.parametrize("volume", [0, 37])
def test_volume_is_restored_after_reopening(tmp_path, monkeypatch, volume):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(main, "get_data_dir", lambda: tmp_path)
    monkeypatch.setattr(main, "get_config_file", lambda: tmp_path / "settings.ini")

    window = main.AudiobookPlayerWindow()
    try:
        assert window.player_widget.volume_slider.value() == 100
        window.player_widget.volume_slider.setValue(volume)
        assert window.player.vol_pos == volume
    finally:
        window.close()

    reopened = main.AudiobookPlayerWindow()
    try:
        assert reopened.player.vol_pos == volume
        assert reopened.player_widget.volume_slider.value() == volume
        assert reopened.player_widget.volume_label.text() == trf(
            "formats.percent", value=volume
        )
    finally:
        reopened.close()
        app.processEvents()
