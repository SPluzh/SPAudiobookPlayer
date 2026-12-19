"""Run the source or packaged application against an isolated real test library."""
import configparser
import math
import os
import shutil
import sqlite3
import struct
import subprocess
import sys
import tempfile
import time
import wave
from contextlib import closing
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from unittest.mock import MagicMock

import win32con
import win32gui
import win32process

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from database import DatabaseManager


def wait_for(condition, timeout=20):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        result = condition()
        if result:
            return result
        time.sleep(0.1)
    raise RuntimeError('Timed out waiting for application state')


def seed_library(data_dir, library):
    data_dir.mkdir(parents=True)
    folder = library / 'Speed Verification'
    folder.mkdir(parents=True)
    with wave.open(str(folder / '01.wav'), 'wb') as wav:
        wav.setparams((1, 2, 44100, 0, 'NONE', 'not compressed'))
        wav.writeframes(b'\0\0' * 44100 * 105)
    db_path = data_dir / 'audiobooks.db'
    DatabaseManager(db_path)
    with closing(sqlite3.connect(db_path)) as conn, conn:
        conn.execute('INSERT INTO audiobooks (id,path,name,title,is_folder,root_path,file_count,duration,playback_speed,current_file_index,current_position,is_started) VALUES (1,?,?,?,?,?,1,105,1.05,0,2,1)',
                     ('Speed Verification', 'Speed Verification', 'Speed Verification', 0, str(library)))
        conn.execute('INSERT INTO audiobook_files (audiobook_id,file_path,file_name,duration,track_number) VALUES (1,?,?,105,1)',
                     ('Speed Verification/01.wav', '01.wav'))
    config_path = data_dir / 'settings.ini'
    config = configparser.ConfigParser()
    config['Paths'] = {'paths': str(library), 'default_path': str(library)}
    config['Player'] = {'auto_check_updates': 'False'}
    config['Display'] = {'language': 'en', 'theme': 'dark'}
    config['Audio'] = {'volume': '0'}
    config['LastSession'] = {'last_audiobook_id': '1', 'last_file_index': '0', 'last_position': '2.0'}
    with config_path.open('w', encoding='utf-8') as stream:
        config.write(stream)
    return db_path


def find_main_window(pid, title='Speed Verification'):
    windows = []
    def collect(hwnd, _):
        if win32process.GetWindowThreadProcessId(hwnd)[1] == pid and win32gui.IsWindowVisible(hwnd):
            if title in win32gui.GetWindowText(hwnd):
                windows.append(hwnd)
        return True
    win32gui.EnumWindows(collect, None)
    return windows[0] if windows else None


def send_key(hwnd, key):
    win32gui.PostMessage(hwnd, win32con.WM_KEYDOWN, key, 1)
    win32gui.PostMessage(hwnd, win32con.WM_KEYUP, key, 0xC0000001)


def check_speed(db_path, expected):
    with closing(sqlite3.connect(db_path)) as conn:
        return abs(conn.execute('SELECT playback_speed FROM audiobooks WHERE id=1').fetchone()[0] - expected) < 0.00001


def run_app(command, cwd, data_dir, db_path):
    env = dict(os.environ)
    env['QT_QPA_PLATFORM'] = 'windows'
    env['PYTHONUNBUFFERED'] = '1'
    env['USERNAME'] = f'sp-speed-test-{os.getpid()}'
    env.pop('QT_SCALE_FACTOR', None)
    log_path = data_dir / 'verification.log'
    with log_path.open('w', encoding='utf-8') as output:
        process = subprocess.Popen(command, cwd=cwd, env=env, stdout=output, stderr=subprocess.STDOUT,
                                   creationflags=subprocess.CREATE_NO_WINDOW)
        hwnd = None
        try:
            hwnd = wait_for(lambda: find_main_window(process.pid), timeout=30)
            assert check_speed(db_path, 1.05)
            send_key(hwnd, win32con.VK_UP)
            wait_for(lambda: check_speed(db_path, 1.10), timeout=5)
            send_key(hwnd, win32con.VK_DOWN)
            wait_for(lambda: check_speed(db_path, 1.05), timeout=5)
            print(f'{Path(command[0]).name}: restored 1.05x, keyboard -> 1.10x -> 1.05x')
        except Exception:
            print(log_path.read_text(encoding='utf-8', errors='replace')[-5000:])
            config = configparser.ConfigParser()
            config.read(data_dir / 'settings.ini', encoding='utf-8')
            print('LastSession:', dict(config['LastSession']) if 'LastSession' in config else None)
            raise
        finally:
            if not hwnd:
                hwnd = find_main_window(process.pid, 'SP Audiobook Player')
            if hwnd and win32gui.IsWindow(hwnd):
                win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.terminate()
                process.wait(timeout=10)
    if process.returncode != 0:
        print(log_path.read_text(encoding='utf-8', errors='replace')[-3000:])
        raise RuntimeError(f'Application exit code: {process.returncode}')
    assert check_speed(db_path, 1.05)
    config = configparser.ConfigParser()
    config.read(data_dir / 'settings.ini', encoding='utf-8')
    assert config.getint('Audio', 'speed') == 10


def main():
    mode = sys.argv[1]
    with tempfile.TemporaryDirectory(prefix='sp-speed-check-') as temp:
        sandbox = Path(temp)
        if mode == 'timing':
            check_playback_timing(sandbox, float(sys.argv[2]))
            return
        if mode == 'streams':
            check_stream_transitions(sandbox)
            return
        if mode == 'source':
            app_dir = sandbox / 'src'
            app_dir.mkdir()
            for module in (ROOT / 'src').glob('*.py'):
                shutil.copy2(module, app_dir)
            shutil.copytree(ROOT / 'src/resources', app_dir / 'resources')
            command = [sys.executable, str(app_dir / 'main.py')]
            data_dir = app_dir / 'data'
        elif mode == 'frozen':
            app_dir = sandbox / 'app'
            shutil.copytree(ROOT / '_build_/dist/SP Audiobook Player', app_dir)
            command = [str(app_dir / 'SP Audiobook Player.exe')]
            data_dir = app_dir / '_internal/data'
        else:
            raise ValueError(mode)
        db_path = seed_library(data_dir, sandbox / 'library')
        run_app(command, app_dir, data_dir, db_path)
        run_app(command, app_dir, data_dir, db_path)


def check_playback_timing(directory, multiplier):
    from bass_player import BassPlayer, multiplier_to_speed

    path = directory / 'control.wav'
    rate = 44100
    signal = b''.join(struct.pack('<h', int(1200 * math.sin(2 * math.pi * 440 * i / rate)))
                      for i in range(rate))
    with wave.open(str(path), 'wb') as wav:
        wav.setparams((1, 2, rate, 0, 'NONE', 'not compressed'))
        wav.writeframes(signal * 105)
    player = BassPlayer()
    try:
        assert player.initialized and player.has_fx
        assert player.set_speed(multiplier_to_speed(multiplier))
        assert player.load(str(path)) and player.effective_speed == multiplier
        player.set_volume(0)
        start = time.monotonic()
        player.play()
        assert player.is_playing()
        expected = 105 / multiplier
        wait_for(lambda: not player.is_playing(), timeout=expected + 5)
        elapsed = time.monotonic() - start
        print(f'{multiplier:.2f}x: {elapsed:.2f}s, expected {expected:.2f}s')
        assert abs(elapsed - expected) < 2
    finally:
        player.free()


def check_stream_transitions(directory):
    from PyQt6.QtCore import QCoreApplication
    from bass_player import BassPlayer
    from player import PlaybackController
    import utils

    # Redirect fallback transcoding and configuration reads into the test directory.
    utils.get_user_data_root = lambda: directory
    utils.get_config_file = lambda: directory / 'settings.ini'

    app = QCoreApplication([])
    wave_path = directory / 'control.wav'
    with wave.open(str(wave_path), 'wb') as wav:
        wav.setparams((1, 2, 44100, 0, 'NONE', 'not compressed'))
        wav.writeframes(b'\0\0' * 44100 * 10)
    m4b = directory / 'control.m4b'
    subprocess.run([str(ROOT / 'src/resources/bin/ffmpeg.exe'), '-v', 'error', '-i', str(wave_path),
                    '-c:a', 'libopus', '-f', 'mp4', str(m4b)], check=True, creationflags=subprocess.CREATE_NO_WINDOW)
    server = ThreadingHTTPServer(('127.0.0.1', 0), partial(SimpleHTTPRequestHandler, directory=str(directory)))
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    player = BassPlayer()
    try:
        assert player.initialized and player.has_fx
        player.set_volume(0)
        controller = PlaybackController(player, MagicMock())
        controller.files_list = [
            {'path': str(m4b), 'name': 'Chapter 1', 'duration': 5.0, 'start_offset': 0.0},
            {'path': str(m4b), 'name': 'Chapter 2', 'duration': 5.0, 'start_offset': 5.0},
        ]
        controller.total_duration = 10.0
        assert player.set_speed(25)
        assert controller.play_file_at_index(0, False) and player.effective_speed == 1.25
        assert controller.play_file_at_index(1, False) and player.effective_speed == 1.25
        assert abs(player.get_position() - 5.0) < 0.1
        player.play()
        player.pause()
        player.play()
        assert player.effective_speed == 1.25
        player.unload()
        assert player.set_speed(21)
        url = f'http://127.0.0.1:{server.server_port}/control.wav'
        for _ in range(2):
            states = []
            player.load_url_async(url, lambda: states.append('ready'), lambda: states.append('error'))

            def connection_finished():
                app.processEvents()
                return states

            wait_for(connection_finished)
            assert states == ['ready'] and player.effective_speed == 1.05
            assert player.load(str(wave_path)) and player.effective_speed == 1.05
        print('M4B chapter switching, pause/resume, and repeated async URL/local stream transitions preserved speed.')
    finally:
        player.free()
        server.shutdown()
        server.server_close()
        thread.join()


if __name__ == '__main__':
    main()
