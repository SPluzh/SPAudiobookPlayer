"""Characterization tests for PlaybackController (Section 3.0 Safety Net)."""

from unittest.mock import MagicMock

import pytest

from player import PlaybackController


def _make_controller():
    player = MagicMock()
    player.get_position.return_value = 30.0
    player.get_duration.return_value = 100.0
    player.load.return_value = True
    player.is_playing.return_value = False
    db = MagicMock()
    ctrl = PlaybackController(player, db)
    return ctrl, player, db


def test_next_and_prev_file_navigation(tmp_path):
    ctrl, player, _ = _make_controller()
    f1 = tmp_path / "01.mp3"
    f2 = tmp_path / "02.mp3"
    f1.write_bytes(b"1")
    f2.write_bytes(b"2")

    ctrl.current_audiobook_id = 1
    ctrl.files_list = [
        {"id": 1, "path": str(f1), "name": "01.mp3", "duration": 100.0, "start_offset": 0.0, "end_offset": 100.0, "is_url": False},
        {"id": 2, "path": str(f2), "name": "02.mp3", "duration": 100.0, "start_offset": 0.0, "end_offset": 100.0, "is_url": False},
    ]
    ctrl.current_file_index = 0

    assert ctrl.next_file(auto_next=False) is True
    assert ctrl.current_file_index == 1
    player.get_position.return_value = 1.0  # < 5s so prev_file jumps to previous track
    assert ctrl.prev_file() is True
    assert ctrl.current_file_index == 0
    assert ctrl.prev_file() is False


def test_cue_chapter_global_position_and_progress(tmp_path):
    ctrl, player, _ = _make_controller()
    audio = tmp_path / "book.mp3"
    audio.write_bytes(b"1")

    ctrl.current_audiobook_id = 1
    ctrl.total_duration = 200.0
    ctrl.files_list = [
        {"id": 1, "path": str(audio), "name": "Ch1", "duration": 100.0, "start_offset": 0.0, "end_offset": 100.0, "is_url": False},
        {"id": 2, "path": str(audio), "name": "Ch2", "duration": 100.0, "start_offset": 100.0, "end_offset": 200.0, "is_url": False},
    ]
    ctrl.current_file_index = 1
    player.get_position.return_value = 125.0  # 25s into Ch2

    ctrl.calculate_global_position()
    assert ctrl.global_position == pytest.approx(100.0)
    assert ctrl.get_current_position() == pytest.approx(125.0)
    assert ctrl.get_progress_percent() == 62


def test_save_current_progress_timestamp_flag():
    ctrl, player, db = _make_controller()
    ctrl.current_audiobook_id = 10
    ctrl.total_duration = 200.0
    ctrl.files_list = [
        {"id": 1, "path": "a.mp3", "name": "a.mp3", "duration": 200.0, "start_offset": 0.0, "end_offset": 200.0, "is_url": False}
    ]
    ctrl.current_file_index = 0
    ctrl.current_speed = 1.25
    player.get_position.return_value = 50.0

    ctrl.save_current_progress(update_timestamp=False)
    assert db.save_progress.call_args.kwargs.get("update_timestamp") is False

    ctrl.save_current_progress(update_timestamp=True)
    assert db.save_progress.call_args.kwargs.get("update_timestamp") is True


def test_bookmarks_add_and_jump(tmp_path):
    ctrl, player, db = _make_controller()
    f1 = tmp_path / "01.mp3"
    f1.write_bytes(b"1")
    ctrl.current_audiobook_id = 5
    ctrl.files_list = [
        {"id": 1, "path": str(f1), "name": "01.mp3", "duration": 120.0, "start_offset": 0.0, "end_offset": 120.0, "is_url": False}
    ]
    ctrl.current_file_index = 0
    player.get_position.return_value = 45.0
    db.add_bookmark.return_value = 77
    db.get_bookmarks.return_value = [
        {"id": 77, "file_name": "01.mp3", "time_position": 45.0, "title": "Mark"}
    ]

    assert ctrl.add_current_as_bookmark("Mark", "Note") is True
    db.add_bookmark.assert_called_once()
    assert ctrl.jump_to_bookmark(77) is True
    player.set_position.assert_called_with(45.0)
