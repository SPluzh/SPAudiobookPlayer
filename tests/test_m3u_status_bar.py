import sqlite3
import pytest
from pathlib import Path
from unittest.mock import MagicMock, patch

from database import DatabaseManager, init_database
from player import PlaybackController
from main import AudiobookPlayerWindow

def setup_test_db(tmp_path):
    db_file = tmp_path / "test.db"
    db = DatabaseManager(str(db_file))
    init_database(db_file, log_func=None)
    
    conn = sqlite3.connect(db_file)
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO audiobooks (path, name, is_folder, is_playlist, duration, playback_speed)
        VALUES ('playlist.m3u', 'Test Book', 0, 1, 100, 1.0)
    """)
    book_id = cursor.lastrowid
    
    cursor.execute("""
        INSERT INTO audiobook_files (audiobook_id, file_path, file_name, track_number, duration, is_url)
        VALUES (?, 'https://example.com/track1.mp3', 'track1.mp3', 1, 100, 1)
    """, (book_id,))
    conn.commit()
    conn.close()
    return db, book_id

def test_playback_controller_status_emissions(tmp_path):
    db, book_id = setup_test_db(tmp_path)
    
    player_mock = MagicMock()
    player_mock.initialized = True
    player_mock.get_position.return_value = 0.0
    player_mock.speed_pos = 10
    
    controller = PlaybackController(player_mock, db)
    
    emitted_statuses = []
    controller.on_status_update = lambda msg: emitted_statuses.append(msg)
    
    # 1. Loading the playlist
    controller.load_audiobook('playlist.m3u')
    assert len(emitted_statuses) > 0
    assert "playlist" in emitted_statuses[0].lower() or "загрузка" in emitted_statuses[0].lower()
    
    # Reset emitted statuses for stream ready phase
    emitted_statuses.clear()
    
    # Set saved position to trigger seeking status
    controller._url_load_context['saved_position'] = 50.0
    controller._on_url_stream_ready()
    
    # 2. Restoring position
    assert len(emitted_statuses) > 0
    assert any("restoring" in s.lower() or "восстановление" in s.lower() for s in emitted_statuses)
    
    # 3. Seeking retry attempts
    emitted_statuses.clear()
    player_mock.set_position.return_value = False
    controller._retry_seek_url(50.0, attempt=2)
    assert len(emitted_statuses) > 0
    assert any("seeking" in s.lower() or "попытка 2" in s.lower() or "attempt" in s.lower() for s in emitted_statuses)

def test_main_window_status_routing():
    # Test checking that _on_playback_status emits status_requested
    main_window_mock = MagicMock()
    main_window_mock.status_requested = MagicMock()
    
    # Call the method statically passing the mock
    AudiobookPlayerWindow._on_playback_status(main_window_mock, "Test status message")
    
    # Verify that the signal was emitted
    main_window_mock.status_requested.emit.assert_called_once_with("Test status message")

def test_network_connection_retries(tmp_path):
    db, book_id = setup_test_db(tmp_path)
    
    player_mock = MagicMock()
    player_mock.initialized = True
    
    controller = PlaybackController(player_mock, db)
    controller.load_audiobook('playlist.m3u')
    
    # Reset loading state for unit testing error path
    controller._url_loading = True
    
    emitted_statuses = []
    controller.on_status_update = lambda msg: emitted_statuses.append(msg)
    
    load_errors = []
    controller.on_load_error = lambda url: load_errors.append(url)
    
    # Mock QTimer.singleShot to execute immediately so we don't have to wait or block
    with patch('PyQt6.QtCore.QTimer.singleShot') as mock_timer:
        # Trigger stream connection error
        controller._on_url_stream_error()
        
        # Verify a retry timer was scheduled
        mock_timer.assert_called_once()
        
        # Verify the connecting retry status message was emitted
        assert len(emitted_statuses) > 0
        assert "attempt 1" in emitted_statuses[0].lower() or "попытка 1" in emitted_statuses[0].lower()
        
        # Verify context now has connect_attempt = 2
        assert controller._url_load_context.get('connect_attempt') == 2
        
        # Run the timer callback
        do_retry_cb = mock_timer.call_args[0][1]
        do_retry_cb()
        
        # Verify it started a new load attempt
        player_mock.load_url_async.assert_called()

    # Now test reaching max attempts
    controller._url_load_context['connect_attempt'] = 5
    controller._on_url_stream_error()
    
    # Verify we did not schedule another retry, but failed completely
    assert controller._url_loading is False
    assert len(load_errors) == 1

def test_play_button_loading_bar():
    """VisualizerButton displays and animates the bottom loading bar while connecting"""
    from PyQt6.QtWidgets import QApplication
    from visualizer import VisualizerButton

    app = QApplication.instance() or QApplication([])
    btn = VisualizerButton()
    btn.resize(80, 44)
    btn.show()
    try:
        assert btn._loading is False

        btn.set_loading(True)
        assert btn._loading is True
        initial_phase = btn._loading_phase

        btn.update_visualization()
        assert btn._loading_phase > initial_phase

        pixmap = btn.grab()
        assert not pixmap.isNull()

        # Also test painting while player is already playing AND loading bar is active
        mock_player = MagicMock()
        mock_player.is_playing.return_value = True
        mock_player.get_spectrum.return_value = [0.5] * 100
        btn.set_player(mock_player)
        pixmap_both = btn.grab()
        assert not pixmap_both.isNull()

        btn.set_loading(False)
        assert btn._loading is False
        assert btn._loading_phase == 0.0
    finally:
        btn.stop()
        btn.close()

def test_url_loading_flag_set_before_on_load_start(tmp_path):
    """_url_loading and load_token are already set when on_load_start fires"""
    db, _ = setup_test_db(tmp_path)
    player_mock = MagicMock()
    player_mock.initialized = True
    player_mock.is_playing.return_value = False

    controller = PlaybackController(player_mock, db)
    observed = []
    controller.on_load_start = lambda url: observed.append((controller._url_loading, controller._load_token))

    controller.load_audiobook('playlist.m3u')
    assert observed == [(True, 1)]

    controller.play_file_at_index(0)
    assert observed[-1] == (True, 2)

def test_stale_load_token_ignored_on_local_switch(tmp_path):
    """Switching to a local track invalidates pending URL retries and clears _url_loading"""
    db, _ = setup_test_db(tmp_path)
    player_mock = MagicMock()
    player_mock.initialized = True
    player_mock.is_playing.return_value = False
    player_mock.load.return_value = True

    controller = PlaybackController(player_mock, db)
    controller.load_audiobook('playlist.m3u')
    assert controller._url_loading is True
    stale_token = controller._load_token

    # Switch to a local file
    local_file = tmp_path / "local.mp3"
    local_file.write_bytes(b"\x00" * 10)
    controller.files_list.append({
        'path': str(local_file),
        'name': 'local.mp3',
        'duration': 10.0,
        'track_num': 2,
        'tag_title': '',
        'start_offset': 0.0,
        'is_url': False,
        'srt_path': ''
    })
    controller.play_file_at_index(1)

    assert controller._url_loading is False
    assert controller._load_token > stale_token

    # Stale error callback from previous URL load must be ignored
    load_errors = []
    controller.on_load_error = lambda url: load_errors.append(url)
    controller._url_load_context = {'file_info': {'path': 'http://x/1.mp3'}, 'load_token': stale_token, 'connect_attempt': 5}
    controller._on_url_stream_error()
    assert load_errors == []

def test_bass_player_orphaned_thread_and_stale_generation():
    """BassPlayer parks running StreamLoadThread in _orphaned_threads and frees stale chan0"""
    import bass_player

    bp = bass_player.BassPlayer.__new__(bass_player.BassPlayer)
    bp.initialized = True
    bp.chan = 0
    bp.chan0 = 0
    bp.has_fx = False
    bp.is_streaming = False
    bp._stream_load_thread = None
    bp._orphaned_threads = []
    bp._load_generation = 0
    bp._pending_url = ''
    bp._on_url_ready_cb = None
    bp._on_url_error_cb = None

    running_thread = MagicMock()
    running_thread.isRunning.return_value = True
    bp._stream_load_thread = running_thread

    bp._invalidate_pending_url_load()
    assert bp._load_generation == 1
    assert running_thread in bp._orphaned_threads
    running_thread.finished.connect.assert_called_once()

    # Simulate finished cleanup
    bp._cleanup_orphaned_thread(running_thread)
    assert running_thread not in bp._orphaned_threads

    # Stale _finish_url_load must free chan0 and not assign bp.chan0
    with patch.object(bass_player, 'bass') as mock_bass:
        bp._finish_url_load(chan0=999, generation=0)
        mock_bass.BASS_StreamFree.assert_called_once_with(999)
        assert bp.chan0 == 0

