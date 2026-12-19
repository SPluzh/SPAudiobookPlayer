import ctypes
import math
import sqlite3
import struct
import wave
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from PyQt6.QtCore import QPoint, QPointF, Qt
from PyQt6.QtGui import QColor, QWheelEvent
from PyQt6.QtWidgets import QApplication

import bass_player as bp
from database import DatabaseManager
from listening_tracker import ListeningTracker
from player import MicroPlayerWidget, PlaybackController, PlayerWidget
from styles import StyleManager
from translations import get_language, set_language, trf
from utils import format_time


@pytest.mark.parametrize('position', range(bp.SPEED_MIN, bp.SPEED_MAX + 1))
def test_speed_conversion_and_tempo(position, monkeypatch):
    player = bp.BassPlayer.__new__(bp.BassPlayer)
    player.chan = 1
    player.has_fx = player._chan_has_fx = True
    player.speed_pos = bp.SPEED_NORMAL
    setter = MagicMock(return_value=True)
    monkeypatch.setattr(bp.bass, 'BASS_ChannelSetAttribute', setter)
    assert bp.multiplier_to_speed(bp.speed_to_multiplier(position)) == position
    assert player.set_speed(position)
    assert player.speed == player.effective_speed == position / 20
    channel, attribute, tempo = setter.call_args.args
    assert (channel, attribute, tempo.value) == (1, bp.BASS_ATTRIB_TEMPO, (position - 20) * 5)


@pytest.mark.parametrize('value, expected', [(None, 20), ('bad', 20), (float('nan'), 20),
    (float('inf'), 20), (-float('inf'), 20), (0.3, 10), (3.5, 60),
    (1.025, 20), (1.075, 22), ('1.25', 25)])
def test_normalize_saved_speed(value, expected):
    assert bp.multiplier_to_speed(value) == expected


def test_deferred_speed_no_fx_and_rejected_tempo(monkeypatch):
    player = bp.BassPlayer.__new__(bp.BassPlayer)
    player.has_fx = True
    player.chan = 0
    player.speed_pos = bp.SPEED_NORMAL
    setter = MagicMock(return_value=True)
    monkeypatch.setattr(bp.bass, 'BASS_ChannelSetAttribute', setter)
    assert player.set_speed(25)
    setter.assert_not_called()
    player.chan = 1
    player._chan_has_fx = False
    assert not player.speed_available
    assert player.effective_speed == 1.0
    assert player.speed == 1.25
    assert not player.set_speed(26)
    setter.assert_not_called()
    player._chan_has_fx = True
    assert player._apply_tempo(player.speed_pos)
    setter.return_value = False
    assert not player.set_speed(26)
    assert player.speed == player.effective_speed == 1.25


@pytest.fixture(scope='module')
def qapp():
    return QApplication.instance() or QApplication([])


def wheel(slider, delta):
    event = QWheelEvent(QPointF(10, 10), QPointF(10, 10), QPoint(), QPoint(0, delta),
                        Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
                        Qt.ScrollPhase.NoScrollPhase, False)
    QApplication.sendEvent(slider, event)


def test_window_speed_commands_and_time(qapp, monkeypatch):
    from main import AudiobookPlayerWindow
    from hotkeys import HotKeyManager

    player = bp.BassPlayer.__new__(bp.BassPlayer)
    player.chan = 1
    player.has_fx = player._chan_has_fx = True
    player.speed_pos = player._applied_speed_pos = 20
    player.get_position = lambda: 150.0
    player.get_duration = lambda: 600.0
    setter = MagicMock(return_value=True)
    monkeypatch.setattr(bp.bass, 'BASS_ChannelSetAttribute', setter)

    widget = PlayerWidget()
    micro = MicroPlayerWidget()
    controller = SimpleNamespace(current_audiobook_id=1, current_file_index=0,
        files_list=[{'duration': 600.0}], is_finished=False, total_duration=600.0,
        get_current_position=lambda: 150.0)
    window = SimpleNamespace(player=player, player_widget=widget, micro_player=micro,
                             playback_controller=controller, db_manager=MagicMock())
    for name in ('_sync_speed_controls', 'on_speed_changed', '_on_micro_speed_changed', '_update_playback_times'):
        setattr(window, name, getattr(AudiobookPlayerWindow, name).__get__(window))
    widget.speed_changed.connect(lambda value: window.on_speed_changed(value))
    micro.speed_changed.connect(lambda value: window._on_micro_speed_changed(value))
    command = window.db_manager.update_audiobook_speed
    menu = micro.build_context_menu()
    slider = micro._menu_speed_slider
    window._sync_speed_controls()
    command.assert_not_called()
    setter.assert_not_called()

    wheel(widget.speed_slider, 60)
    assert player.speed_pos == 20
    wheel(widget.speed_slider, 60)
    assert player.speed_pos == slider.value() == 21
    command.assert_called_once_with(1, 1.05)
    wheel(slider, -120)
    assert player.speed_pos == widget.speed_slider.value() == 20
    slider.setValue(25)
    assert player.speed == 1.25
    assert widget.time_current.text() == '2:00'
    assert widget.time_duration.text() == '8:00'
    assert widget.time_left_label.text() == trf('player.time_left', time=format_time(360))
    assert widget.total_percent_label.text() == trf('formats.percent', value=25)
    widget._update_seek_tooltip(250)
    assert widget.seek_tooltip.text() == '2:00'
    assert widget.current_speed == 1.25
    assert command.call_count == 3
    setter.return_value = False
    slider.setValue(26)
    assert player.speed_pos == slider.value() == widget.speed_slider.value() == 25
    assert command.call_count == 3
    setter.return_value = True
    window.on_speed_changed(25)
    assert command.call_count == 3
    controller.current_audiobook_id = None
    widget.speed_slider.setValue(21)
    assert command.call_count == 3
    hotkeys = SimpleNamespace(window=window)
    for _ in range(100):
        HotKeyManager.speed_up(hotkeys)
        HotKeyManager.speed_down(hotkeys)
    assert player.speed == 1.05
    widget.speed_slider.setValue(60)
    wheel(widget.speed_slider, 120)
    assert player.speed == 3.0
    widget.speed_slider.setValue(10)
    wheel(widget.speed_slider, -120)
    assert player.speed == 0.5
    player._chan_has_fx = False
    window._sync_speed_controls()
    assert not slider.isEnabled() and not widget.speed_slider.isEnabled()
    assert player.effective_speed == 1.0
    window._update_playback_times()
    assert widget.time_current.text() == '2:30'
    menu.deleteLater()
    menu = micro.build_context_menu()
    assert micro._menu_speed_slider.value() == player.speed_pos
    assert not micro._menu_speed_slider.isEnabled()
    menu.deleteLater()
    micro.force_close()
    widget.close()


def test_translated_speed_label_width(qapp):
    widget = PlayerWidget()
    original = get_language()
    try:
        for path in (Path(__file__).resolve().parents[1] / 'src/resources/translations').glob('*.json'):
            set_language(path.stem)
            widget.set_speed(21)
            assert widget.speed_label.text() == trf('formats.speed', value=1.05)
            width = max(widget.speed_label.fontMetrics().horizontalAdvance(trf('formats.speed', value=p/20))
                        for p in range(10, 61))
            assert widget.speed_label.minimumWidth() >= width
    finally:
        set_language(original)
        widget.close()


@pytest.mark.parametrize("theme", ["dark", "miku"])
def test_speed_labels_fit_in_player_and_menu(qapp, theme):
    original_style = qapp.styleSheet()
    widget = PlayerWidget()
    micro = MicroPlayerWidget()
    try:
        StyleManager.apply_style(qapp, theme=theme)
        widget.set_speed(21)
        micro.set_speed(21)
        widget.resize(widget.minimumSizeHint())
        widget.show()
        menu = micro.build_context_menu()
        menu.ensurePolished()
        qapp.processEvents()
        label = micro._menu_speed_slider.parentWidget().findChild(type(widget.speed_label))
        for speed_label in (widget.speed_label, label):
            assert speed_label.minimumWidth() >= speed_label.fontMetrics().horizontalAdvance(speed_label.text())
        menu.deleteLater()
    finally:
        micro.force_close()
        widget.close()
        qapp.setStyleSheet(original_style)


def test_speed_slider_fills_the_track_to_the_left(qapp):
    original_style = qapp.styleSheet()
    accent, border = "#913cde", "#31404f"
    widget = PlayerWidget()
    try:
        qapp.setStyleSheet(StyleManager.get_style(
            StyleManager.get_theme_path("dark"), {"accent": accent, "border": border}
        ))
        widget.set_speed(35)
        widget.show()
        qapp.processEvents()
        track = widget.speed_slider.grab().toImage()
        assert track.pixelColor(track.width() // 4, track.height() // 2) == QColor(accent)
        assert track.pixelColor(3 * track.width() // 4, track.height() // 2) == QColor(border)
    finally:
        widget.close()
        qapp.setStyleSheet(original_style)


def test_speed_preferences_and_progress_round_trip(temp_db):
    db = DatabaseManager(temp_db)
    speeds = [0.5, 1.0, 1.1, 1.9, 2.0, 2.5, 3.0]
    with closing(sqlite3.connect(temp_db)) as conn, conn:
        for i, speed in enumerate(speeds, 1):
            conn.execute('INSERT INTO audiobooks (id,path,name,is_folder,duration,playback_speed,current_file_index,current_position,last_updated) VALUES (?,?,?,?,?,?,?,?,?)',
                         (i, f'book{i}', f'Book {i}', 0, 600, speed, 0, 150, '2026-12-18 10:00:00'))
            conn.execute('INSERT INTO audiobook_files (audiobook_id,file_path,file_name,duration) VALUES (?,?,?,?)',
                         (i, f'book{i}.wav', f'book{i}.wav', 600))
            conn.execute('INSERT INTO bookmarks (audiobook_id,file_name,time_position,title) VALUES (?,?,?,?)',
                         (i, f'book{i}.wav', 150, 'mark'))
    player = MagicMock()
    player.load.return_value = True
    player.get_position.return_value = 150.0
    player.get_duration.return_value = 600.0
    controller = PlaybackController(player, db)
    def set_speed(position):
        player.speed = bp.speed_to_multiplier(position)
        player.effective_speed = player.speed
    player.set_speed.side_effect = set_speed
    for i, speed in enumerate(speeds, 1):
        assert controller.load_audiobook(f'book{i}')
        assert player.speed == speed
        with closing(sqlite3.connect(temp_db)) as conn, conn:
            conn.execute('UPDATE audiobooks SET last_updated=? WHERE id=?', ('2026-12-18 10:00:00', i))
        controller.save_current_progress(update_timestamp=False)
        with closing(sqlite3.connect(temp_db)) as conn:
            assert conn.execute('SELECT last_updated FROM audiobooks WHERE id=?', (i,)).fetchone() == ('2026-12-18 10:00:00',)
    for i, speed in ((1, 1.05), (2, 1.25)):
        db.update_audiobook_speed(i, speed)
        assert controller.load_audiobook(f'book{i}')
        assert player.speed == speed
        controller.save_current_progress(update_timestamp=False)
    assert controller.load_audiobook('book1')
    assert player.speed == 1.05
    reopened = DatabaseManager(temp_db)
    with closing(sqlite3.connect(temp_db)) as conn, conn:
        rows = conn.execute('SELECT playback_speed,current_position,current_file_index FROM audiobooks ORDER BY id').fetchall()
        assert rows == [(s, 150.0, 0) for s in [1.05, 1.25, *speeds[2:]]]
        assert conn.execute('SELECT time_position, title FROM bookmarks ORDER BY audiobook_id').fetchall() == [(150.0, 'mark')] * 7
    assert reopened.get_audiobook_info('book1')[7] == 1.05


def test_rescan_preserves_intermediate_speeds(mock_scanner, temp_dir):
    library = temp_dir / 'library'
    for name in ('Book A', 'Book B'):
        folder = library / name
        folder.mkdir(parents=True)
        with wave.open(str(folder / '01.wav'), 'wb') as wav:
            wav.setparams((1, 2, 8000, 0, 'NONE', 'not compressed'))
            wav.writeframes(b'\0\0' * 8000 * 10)
    mock_scanner.scan_directory(str(library))
    db = DatabaseManager(mock_scanner.db_file)
    with closing(sqlite3.connect(db.db_file)) as conn, conn:
        books = conn.execute('SELECT id FROM audiobooks WHERE file_count > 0 ORDER BY path').fetchall()
    assert len(books) == 2
    for (book_id,), speed in zip(books, (1.05, 1.25)):
        db.save_progress(book_id, 0, 2.0, speed, 2.0, 20, update_timestamp=False)
        db.add_bookmark(book_id, '01.wav', 2.0, 'mark', '')
    mock_scanner.scan_directory(str(library), force_rescan=True)
    with closing(sqlite3.connect(db.db_file)) as conn, conn:
        rows = conn.execute('SELECT playback_speed,current_position FROM audiobooks WHERE file_count > 0 ORDER BY path').fetchall()
        assert rows == [(1.05, 2.0), (1.25, 2.0)]
        assert conn.execute('SELECT time_position, title FROM bookmarks ORDER BY audiobook_id').fetchall() == [(2.0, 'mark')] * 2


def test_listening_statistics_use_elapsed_time_at_intermediate_speed():
    db = MagicMock()
    db.create_listening_session.return_value = 1
    tracker = ListeningTracker(db)
    tracker.start_session(1, speed=1.25)
    for _ in range(6):
        tracker.last_update_time = datetime.now() - timedelta(seconds=10)
        tracker.update_session(True, 1.25)
    updates = db.update_listening_session.call_args_list
    assert sum(call.kwargs['duration_seconds'] for call in updates) == pytest.approx(60.0, abs=0.1)
    assert all(call.kwargs['speed'] == 1.25 for call in updates)


@pytest.mark.parametrize('position, seconds', [(21, 100), (60, 35)])
def test_real_bass_fx_output_duration(tmp_path, position, seconds):
    if not bp.bass or not bp.bass_fx:
        pytest.skip('BASS FX unavailable')
    path = tmp_path / 'control.wav'
    rate = 44100
    signal = b''.join(struct.pack('<h', int(1200 * math.sin(2 * math.pi * 440 * i / rate))) for i in range(rate))
    with wave.open(str(path), 'wb') as wav:
        wav.setparams((1, 2, rate, 0, 'NONE', 'not compressed'))
        wav.writeframes(signal * 105)
    assert bp.bass.BASS_Init(0, rate, 0, None, None)
    try:
        flags = bp.BASS_STREAM_DECODE | bp.BASS_SAMPLE_FLOAT
        source = bp.bass.BASS_StreamCreateFile(False, str(path).encode('utf-16-le') + b'\0\0', 0, 0, flags | bp.BASS_UNICODE)
        assert source
        chan = bp.bass_fx.BASS_FX_TempoCreate(source, flags | bp.BASS_FX_FREESOURCE)
        assert chan
        player = bp.BassPlayer.__new__(bp.BassPlayer)
        player.chan = chan
        player.has_fx = player._chan_has_fx = True
        player.speed_pos = 20
        assert player.set_speed(position)
        buffer = ctypes.create_string_buffer(65536)
        size = 0
        while True:
            count = bp.bass.BASS_ChannelGetData(chan, buffer, len(buffer))
            if count <= 0:
                break
            size += count
        assert size / (rate * 4) == pytest.approx(seconds, abs=0.7)
    finally:
        bp.bass.BASS_Free()
