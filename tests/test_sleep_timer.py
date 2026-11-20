import time
from types import SimpleNamespace
from unittest.mock import MagicMock

from main import AudiobookPlayerWindow


def _make_dummy_window():
    """Create a minimal mock window with the attributes used by sleep timer & update_ui."""
    win = SimpleNamespace()
    win.sleep_timer_mode = None
    win.sleep_timer_remaining_sec = 0.0
    win.sleep_timer_last_minutes = 30
    win._sleep_timer_last_tick = None
    win.last_pause_time = None
    win.auto_rewind = False
    win.show_subtitles = False
    win._library_update_counter = 0
    win._last_progress_autosave = None
    win.delegate = None

    win.player = MagicMock()
    win.player.chan = 1
    win.player.speed_pos = 10
    win.player.get_position.return_value = 12.0
    win.player.get_duration.return_value = 100.0
    win.player.is_playing.return_value = True
    win.player.is_streaming = False

    win.playback_controller = MagicMock()
    win.playback_controller._url_loading = False
    win.playback_controller.is_finished = False
    win.playback_controller.current_file_index = 0
    win.playback_controller.global_position = 0.0
    win.playback_controller.files_list = [
        {"path": "ch1.mp3", "duration": 100.0, "start_offset": 0.0},
        {"path": "ch2.mp3", "duration": 100.0, "start_offset": 0.0},
    ]
    win.playback_controller.total_duration = 200.0
    win.playback_controller.current_audiobook_path = "book"
    win.playback_controller.get_current_position.return_value = 12.0
    win.playback_controller.get_progress_percent.return_value = 6
    win.playback_controller.check_stream_end.return_value = False

    win.player_widget = MagicMock()
    win.library_widget = MagicMock()
    win.taskbar_progress = MagicMock()
    win.listening_tracker = MagicMock()
    win.thumbnail_buttons = MagicMock()

    status_bar = MagicMock()
    status_bar.currentMessage.return_value = ""
    win.statusBar = MagicMock(return_value=status_bar)

    win.cancel_sleep_timer = lambda: AudiobookPlayerWindow.cancel_sleep_timer(win)
    win.toggle_play = MagicMock()
    win.save_last_session = MagicMock()
    win.refresh_audiobook_in_tree = MagicMock()
    win._position_finished_book = lambda: AudiobookPlayerWindow._position_finished_book(win)
    win._load_subtitles_for_current_file = MagicMock()
    return win


def test_end_of_chapter_loads_next_chapter_paused():
    win = _make_dummy_window()
    win.sleep_timer_mode = "end_of_chapter"
    win.player.is_playing.return_value = True
    win.playback_controller.next_file.return_value = True
    win.playback_controller.current_file_index = 1

    AudiobookPlayerWindow.on_next_clicked(win, auto_transition=True)

    assert win.sleep_timer_mode is None
    win.player.pause.assert_called_once()
    win.playback_controller.next_file.assert_called_once_with(auto_next=False)
    win.player_widget.highlight_current_file.assert_called_once_with(1)
    win._load_subtitles_for_current_file.assert_called_once()
    win.player_widget.set_playing.assert_called_with(False)
    win.thumbnail_buttons.update_play_state.assert_called_with(False)
    win.save_last_session.assert_called_once()
    win.refresh_audiobook_in_tree.assert_called_once()
    win.toggle_play.assert_not_called()


def test_end_of_chapter_last_chapter_positions_at_end():
    win = _make_dummy_window()
    win.sleep_timer_mode = "end_of_chapter"
    win.auto_rewind = False
    win.player.is_playing.return_value = False
    win.playback_controller.current_file_index = 1
    win.playback_controller.global_position = 100.0
    win.playback_controller.next_file.return_value = False

    AudiobookPlayerWindow.on_next_clicked(win, auto_transition=True)

    assert win.sleep_timer_mode is None
    win.playback_controller.next_file.assert_called_once_with(auto_next=False)
    win.player.set_position.assert_called_once_with(100.0)
    win.refresh_audiobook_in_tree.assert_called_once()
    win.save_last_session.assert_called_once()
    win.player_widget.set_playing.assert_called_with(False)


def test_book_completion_without_autorewind_positions_at_end_and_blocks_replay():
    win = _make_dummy_window()
    win.sleep_timer_mode = None
    win.auto_rewind = False
    win.player.is_playing.return_value = False
    win.playback_controller.current_file_index = 1
    win.playback_controller.global_position = 100.0
    win.playback_controller.next_file.return_value = False
    win.playback_controller.is_finished = True

    AudiobookPlayerWindow.on_next_clicked(win, auto_transition=True)

    win.playback_controller.next_file.assert_called_once_with()
    win.player.set_position.assert_called_once_with(100.0)
    win.refresh_audiobook_in_tree.assert_called_once()
    win.save_last_session.assert_called_once()
    win.player_widget.set_playing.assert_called_with(False)
    win.thumbnail_buttons.update_play_state.assert_called_with(False)

    # Pressing play at end of finished book without auto_rewind must not restart file
    AudiobookPlayerWindow.toggle_play(win)
    win.player.play.assert_not_called()


def test_book_completion_with_autorewind_positions_at_end_and_rewinds_on_play():
    win = _make_dummy_window()
    win.sleep_timer_mode = None
    win.auto_rewind = True
    win.player.is_playing.return_value = False
    win.playback_controller.current_file_index = 1
    win.playback_controller.global_position = 100.0
    win.playback_controller.next_file.return_value = False
    win.playback_controller.is_finished = True

    AudiobookPlayerWindow.on_next_clicked(win, auto_transition=True)

    # Immediately after finishing, position is at the end (100%)
    win.player.set_position.assert_called_once_with(100.0)
    assert win.last_pause_time is None

    # Pressing play again triggers auto_rewind (-30s) and resumes playback
    AudiobookPlayerWindow.toggle_play(win)
    win.playback_controller.rewind.assert_called_once_with(-30)
    assert win.playback_controller.is_finished is False
    win.player.play.assert_called_once()


def test_minutes_timer_caps_elapsed_after_sleep_and_saves_when_paused():
    win = _make_dummy_window()
    win.sleep_timer_mode = "minutes"
    win.sleep_timer_remaining_sec = 60.0
    # Simulate 300s jump (e.g. laptop woke up from sleep)
    win._sleep_timer_last_tick = time.monotonic() - 300.0
    win.player.is_playing.return_value = True

    AudiobookPlayerWindow.update_ui(win)

    # Should have subtracted at most 1.0s, not all 300s
    assert 58.9 <= win.sleep_timer_remaining_sec <= 59.1
    assert win.sleep_timer_mode == "minutes"

    # When timer reaches 0 while already paused, progress must still be saved
    win.sleep_timer_remaining_sec = 0.0
    win.player.is_playing.return_value = False
    AudiobookPlayerWindow.update_ui(win)

    assert win.sleep_timer_mode is None
    win.playback_controller.save_current_progress.assert_called_once()
    win.save_last_session.assert_called_once()


def test_periodic_autosave_runs_every_15s_while_playing():
    win = _make_dummy_window()
    win.player.is_playing.return_value = True

    # First tick initializes _last_progress_autosave
    AudiobookPlayerWindow.update_ui(win)
    assert win._last_progress_autosave is not None
    win.playback_controller.save_current_progress.assert_not_called()

    # Simulate 16 seconds passing
    win._last_progress_autosave -= 16.0
    AudiobookPlayerWindow.update_ui(win)

    win.playback_controller.save_current_progress.assert_called_once_with(update_timestamp=False)
    win.save_last_session.assert_called_once()


def test_timer_chapter_button_toggles_mode_and_stays_synced():
    from PyQt6.QtWidgets import QPushButton
    from player import PlayerWidget

    widget = PlayerWidget()
    try:
        assert isinstance(widget.timer_chapter_btn, QPushButton)
        assert widget.timer_chapter_btn.isCheckable()
        assert not widget.timer_chapter_btn.icon().isNull()
        assert widget.timer_mode == "minutes"
        assert not widget.timer_chapter_btn.isChecked()
        assert widget.timer_btn.icon().isNull()

        # Check end_of_chapter (should keep popup open and show next icon on timer_btn)
        widget.show_timer_popup()
        assert widget.timer_popup.isVisible()
        widget.timer_chapter_btn.setChecked(True)
        widget._on_timer_chapter_clicked(True)
        assert widget.timer_mode == "end_of_chapter"
        assert widget.timer_btn.isChecked()
        assert not widget.timer_btn.icon().isNull()
        assert widget.timer_btn.text() == ""
        assert widget.timer_popup.isVisible()

        # Deactivating timer keeps checkbox reflecting selected mode and clears icon
        widget.set_timer_active(False)
        assert widget.timer_chapter_btn.isChecked()
        assert widget.timer_btn.icon().isNull()

        # Re-activating in end_of_chapter mode restores icon
        widget.set_timer_active(True, text="End")
        assert not widget.timer_btn.icon().isNull()
        assert widget.timer_btn.text() == ""

        # Uncheck switches back to minutes and clears icon
        widget.timer_chapter_btn.setChecked(False)
        widget._on_timer_chapter_clicked(False)
        assert widget.timer_mode == "minutes"
        assert widget.timer_btn.icon().isNull()
    finally:
        widget.close()
        widget.deleteLater()


def test_timer_preset_buttons_above_slider_update_timer():
    from player import PlayerWidget

    widget = PlayerWidget()
    try:
        assert list(widget.timer_preset_btns.keys()) == [5, 15, 30, 60]

        popup_layout = widget.timer_popup.layout()
        # Row 0: preset buttons, Row 1: slider + label, Row 2: end of chapter button
        presets_item = popup_layout.itemAt(0).layout()
        slider_item = popup_layout.itemAt(1).layout()
        assert presets_item is not None
        assert slider_item is not None
        assert slider_item.indexOf(widget.timer_slider) != -1
        for idx, mins in enumerate((5, 15, 30, 60)):
            assert presets_item.itemAt(idx).widget() is widget.timer_preset_btns[mins]
            assert widget.timer_preset_btns[mins].text() == str(mins)

        emitted_minutes = []
        widget.timer_minutes_changed_signal.connect(emitted_minutes.append)

        # Switch to end_of_chapter first, then click 15 preset
        widget.timer_chapter_btn.setChecked(True)
        widget._on_timer_chapter_clicked(True)
        assert widget.timer_mode == "end_of_chapter"

        widget.timer_preset_btns[15].click()
        assert widget.timer_minutes == 15
        assert widget.timer_slider.value() == 15
        assert widget.timer_mode == "minutes"
        assert not widget.timer_chapter_btn.isChecked()
        assert widget.timer_btn.isChecked()
        assert emitted_minutes[-1] == 15

        # Clicking 60 also works
        widget.timer_preset_btns[60].click()
        assert widget.timer_minutes == 60
        assert widget.timer_slider.value() == 60
        assert emitted_minutes[-1] == 60
    finally:
        widget.close()
        widget.deleteLater()


def test_timer_button_blinking_corner_icon_syncs_with_active_state():
    from player import PlayerWidget

    widget = PlayerWidget()
    try:
        assert not widget.timer_btn._timer_running
        assert not widget.timer_btn._corner_icon_enabled
        assert not widget.timer_btn._blink_timer.isActive()

        widget.set_timer_active(True, text="15m")
        assert widget.timer_btn._timer_running
        assert not widget.timer_btn._blink_timer.isActive()
        assert not widget.timer_btn._blink_visible

        widget.timer_btn.grab()

        widget.set_timer_active(False)
        assert not widget.timer_btn._timer_running
        assert not widget.timer_btn._blink_timer.isActive()
        assert not widget.timer_btn._blink_visible
    finally:
        widget.close()
        widget.deleteLater()


def test_timer_button_bottom_bar_animation_syncs_with_active_state():
    from player import PlayerWidget

    widget = PlayerWidget()
    widget.show()
    widget.timer_btn.resize(40, 28)
    try:
        assert not widget.timer_btn._anim_timer.isActive()
        assert widget.timer_btn._anim_phase == 0.0

        widget.set_timer_active(True, text="15m")
        assert widget.timer_btn._anim_timer.isActive()
        initial_phase = widget.timer_btn._anim_phase

        widget.timer_btn._on_anim_timeout()
        assert widget.timer_btn._anim_phase > initial_phase

        pixmap = widget.timer_btn.grab()
        assert not pixmap.isNull()

        widget.set_timer_active(False)
        assert not widget.timer_btn._anim_timer.isActive()
        assert widget.timer_btn._anim_phase == 0.0
    finally:
        widget.close()
        widget.deleteLater()

