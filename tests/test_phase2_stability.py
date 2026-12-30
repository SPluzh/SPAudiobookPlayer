"""Phase 2 regression tests: stability, crashes, QThread lifecycle, and x64 ctypes ABI."""

import ast
import ctypes
import io
import sqlite3
import sys
import threading
import time
import typing
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from PyQt6.QtCore import Qt, QThread
from PyQt6.QtWidgets import QApplication, QTreeWidgetItem

import bass_player
import hotkeys
import library
import library_list
import single_instance
import taskbar_progress
from database import DatabaseManager
from opus_converter import OpusConversionThread
from opus_dialog import OpusConversionDialog
from scanner import AudiobookScanner


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication(sys.argv)
    yield app


# ---------------------------------------------------------------------------
# 1. scanner.py — rescanning existing standalone file (7-column row)
# ---------------------------------------------------------------------------


class TestScannerStability:
    def test_rescan_existing_standalone_file_no_value_error(self, tmp_path, monkeypatch):
        root = tmp_path / "lib"
        root.mkdir()
        audio_file = root / "Author - Book.mp3"
        audio_file.write_bytes(b"ID3" + b"\x00" * 128)

        db_path = tmp_path / "test.db"
        DatabaseManager(db_path)

        config_path = tmp_path / "settings.ini"
        covers_dir = tmp_path / "covers"
        covers_dir.mkdir()
        config_path.write_text(
            f"[Paths]\nlibrary={root}\ndatabase={db_path}\ncovers_dir={covers_dir}\n",
            encoding="utf-8",
        )
        scanner = AudiobookScanner(str(config_path))

        monkeypatch.setattr(
            scanner,
            "_analyze_file",
            lambda fp, verbose=False: {
                "duration": 120.0,
                "codec": "MP3",
                "bitrate": 128000,
                "is_vbr": False,
            },
        )
        monkeypatch.setattr(
            scanner,
            "_extract_file_tags",
            lambda fp: {
                "author": "",
                "title": "",
                "album": "",
                "narrator": "",
                "year": "",
                "track": None,
                "genre": "",
                "comment": "",
            },
        )
        monkeypatch.setattr(scanner, "_find_cover", lambda *a, **kw: (None, None))
        monkeypatch.setattr(scanner, "_save_to_cache", lambda *a, **kw: None)

        scanner.scan_directory(str(root), verbose=False, force_rescan=False)
        # Force rescan hits line 3422 where existing_row_data (7 cols) is unpacked
        scanner.scan_directory(str(root), verbose=False, force_rescan=True)

        with sqlite3.connect(db_path) as conn:
            row = conn.execute("SELECT title, duration FROM audiobooks WHERE is_folder = 0").fetchone()
            assert row is not None
            assert row[1] == 120.0


# ---------------------------------------------------------------------------
# 2. library.py & library_list.py — Optional, sys.stdout, UserRole, focus, tile_flow
# ---------------------------------------------------------------------------


class TestLibraryStability:
    def test_resolve_item_abs_path_type_hints(self):
        hints = typing.get_type_hints(library.LibraryWidget._resolve_item_abs_path)
        assert "item_data" in hints

    def test_scanner_thread_restores_stdout_on_exception(self, qapp, monkeypatch):
        original_stdout = sys.stdout
        thread = library.ScannerThread(["/nonexistent/path/12345"])

        def boom(*args, **kwargs):
            raise RuntimeError("simulated scanner crash")

        import scanner as scanner_mod

        monkeypatch.setattr(scanner_mod, "AudiobookScanner", boom)
        try:
            thread.run()
            assert sys.stdout is original_stdout
        finally:
            sys.stdout = original_stdout

    def test_filter_tree_items_handles_none_and_short_tuples(self, qapp):
        # Verify safe UserRole unpacking helper exists and handles edge cases
        tree = library_list.LibraryTree()
        parent = QTreeWidgetItem(tree)

        # Item with None UserRole + 2 data
        child_none = QTreeWidgetItem(parent)
        child_none.setData(0, Qt.ItemDataRole.UserRole, "book_none")
        child_none.setData(0, Qt.ItemDataRole.UserRole + 1, "audiobook")
        child_none.setData(0, Qt.ItemDataRole.UserRole + 2, None)
        child_none.setData(0, Qt.ItemDataRole.UserRole + 3, (0, 0.0))

        # Item with short tuple (only 3 elements)
        child_short = QTreeWidgetItem(parent)
        child_short.setData(0, Qt.ItemDataRole.UserRole, "book_short")
        child_short.setData(0, Qt.ItemDataRole.UserRole + 1, "audiobook")
        child_short.setData(0, Qt.ItemDataRole.UserRole + 2, ("Author", "Title", "Narrator"))
        child_short.setData(0, Qt.ItemDataRole.UserRole + 3, ())

        widget = library.LibraryWidget.__new__(library.LibraryWidget)
        widget.tree = tree
        widget.current_filter = "all"
        widget.current_meta_filters = {}
        widget.search_edit = MagicMock()
        widget.search_edit.text.return_value = "Author"
        widget._update_parent_visibility = MagicMock()

        # Should not raise UnboundLocalError or ValueError
        widget.filter_tree_items(parent, "Author")
        assert child_none.isHidden() is True
        assert child_short.isHidden() is False

    def test_library_tree_no_debug_stack_trace_on_focus(self):
        src = Path(library_list.__file__).read_text(encoding="utf-8")
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name in ("focusInEvent", "focusOutEvent"):
                body_src = ast.get_source_segment(src, node) or ""
                assert "print_stack" not in body_src
                assert "changeEvent" not in body_src

    def test_library_uses_tile_view_not_tile_flow(self):
        src = Path(library.__file__).read_text(encoding="utf-8")
        assert "tile_flow" not in src


# ---------------------------------------------------------------------------
# 3. QThread lifecycle
# ---------------------------------------------------------------------------


class TestQThreadLifecycle:
    def test_bass_player_free_does_not_free_bass_while_stream_thread_running(self, qapp, monkeypatch):
        bp = bass_player.BassPlayer.__new__(bass_player.BassPlayer)
        bp.initialized = True
        bp.chan = 0
        bp.plugins = {}
        bp._load_generation = 0
        bp.temp_file = None
        bp._orphaned_threads = []

        release_evt = threading.Event()

        class SlowThread(QThread):
            def run(self):
                release_evt.wait(timeout=2.0)

        t = SlowThread()
        t.start()
        bp._stream_load_thread = t

        bass_free_called = []
        monkeypatch.setattr(bass_player.bass, "BASS_Free", lambda: bass_free_called.append(True) or True)

        try:
            bp.free()
            # While SlowThread is still running, BASS_Free must NOT have been called
            if t.isRunning():
                assert not bass_free_called, "BASS_Free() called while StreamLoadThread is still running"
        finally:
            release_evt.set()
            t.wait(2000)

    def test_opus_dialog_reject_blocked_while_converting(self, qapp):
        dlg = OpusConversionDialog(library_paths=[], ffmpeg_path="ffmpeg", ffprobe_path="ffprobe")
        dlg._is_converting = True

        running_thread = MagicMock()
        running_thread.isRunning.return_value = True
        dlg.thread = running_thread

        # In baseline, OpusConversionDialog does not override reject(), so QDialog.reject is called
        assert "reject" in OpusConversionDialog.__dict__, "OpusConversionDialog must override reject()"
        with patch("PyQt6.QtWidgets.QDialog.reject") as mock_super_reject:
            dlg.reject()
            mock_super_reject.assert_not_called()
        dlg._is_converting = False
        dlg.thread = None
        dlg.deleteLater()

    def test_opus_conversion_thread_cancel_does_not_wait_on_executor_exit(self, tmp_path, monkeypatch):
        f1 = tmp_path / "01.mp3"
        f2 = tmp_path / "02.mp3"
        f1.write_bytes(b"mp3")
        f2.write_bytes(b"mp3")

        worker_release = threading.Event()
        thread = OpusConversionThread(
            library_paths=[str(tmp_path)],
            bitrate="64k",
            stereo_strategy="auto",
            ffmpeg_path="ffmpeg",
            ffprobe_path="ffprobe",
            max_workers=2,
        )

        monkeypatch.setattr(thread, "_check_ffmpeg", lambda: True)
        monkeypatch.setattr(thread, "_find_convertible_files", lambda: [f1, f2])

        def slow_convert(fp):
            if fp == f1:
                thread.cancel()
                return True
            worker_release.wait(timeout=3.0)
            return True

        monkeypatch.setattr(thread, "_convert_file", slow_convert)

        finished_args = []
        thread.conversion_finished.connect(lambda ok, msg: finished_args.append((ok, msg)))

        t0 = time.perf_counter()
        thread.run()
        elapsed = time.perf_counter() - t0
        worker_release.set()

        assert finished_args and finished_args[0][0] is False
        assert elapsed < 1.0, f"Cancelled OpusConversionThread blocked for {elapsed:.2f}s"

    def test_main_and_update_dialog_guard_running_threads(self, qapp, tmp_path):
        import main as main_mod

        win = main_mod.AudiobookPlayerWindow.__new__(main_mod.AudiobookPlayerWindow)
        win.default_path = str(tmp_path)
        win.auto_check_updates = True
        win.drop_overlay = MagicMock()
        win.remove_blur = MagicMock()
        win.statusBar = MagicMock()

        running_copy = MagicMock()
        running_copy.isRunning.return_value = True
        win.copy_thread = running_copy

        fake_event = MagicMock()
        fake_event.mimeData.return_value.urls.return_value = [MagicMock()]
        with patch.object(main_mod, "CopyThread", MagicMock()):
            win.dropEvent(fake_event)
        assert win.copy_thread is running_copy, "dropEvent overwrote a running copy_thread"

        running_upd = MagicMock()
        running_upd.isRunning.return_value = True
        win._update_check_thread = running_upd
        with patch("update_dialog.UpdateCheckThread", MagicMock()):
            win.check_for_updates_auto()
        assert win._update_check_thread is running_upd, "check_for_updates_auto overwrote a running _update_check_thread"


# ---------------------------------------------------------------------------
# 4. ctypes x64 ABI
# ---------------------------------------------------------------------------


class TestCtypesX64ABI:
    def test_bass_stream_create_file_argtypes(self):
        if bass_player.bass is None:
            pytest.skip("bass.dll not loaded")
        assert bass_player.bass.BASS_StreamCreateFile.argtypes == [
            ctypes.c_bool,
            ctypes.c_void_p,
            ctypes.c_uint64,
            ctypes.c_uint64,
            ctypes.c_uint32,
        ]

    def test_win32_ctypes_argtypes_defined(self):
        if sys.platform != "win32":
            pytest.skip("Windows-only")
        from ctypes import wintypes

        # single_instance.py should configure kernel32 with use_last_error=True and explicit argtypes
        si_src = Path(single_instance.__file__).read_text(encoding="utf-8")
        assert "use_last_error=True" in si_src
        assert "CreateMutexW.argtypes" in si_src
        assert "CreateMutexW.restype" in si_src
        assert "CloseHandle.argtypes" in si_src

        # hotkeys.py should define argtypes/restype for RegisterHotKey and UnregisterHotKey
        assert hotkeys.user32.RegisterHotKey.argtypes == [
            wintypes.HWND,
            ctypes.c_int,
            wintypes.UINT,
            wintypes.UINT,
        ]
        assert hotkeys.user32.RegisterHotKey.restype == wintypes.BOOL
        assert hotkeys.user32.UnregisterHotKey.argtypes == [wintypes.HWND, ctypes.c_int]
        assert hotkeys.user32.UnregisterHotKey.restype == wintypes.BOOL

        # taskbar_progress.py should define argtypes for LoadImageW and DestroyIcon
        tp_src = Path(taskbar_progress.__file__).read_text(encoding="utf-8")
        assert "load_image.argtypes" in tp_src
        assert "destroy_icon.argtypes" in tp_src

    def test_bass_url_and_plugin_load_flags_uint32(self):
        if bass_player.bass is None:
            pytest.skip("bass.dll not loaded")
        assert bass_player.bass.BASS_PluginLoad.argtypes == [
            ctypes.c_void_p,
            ctypes.c_uint32,
        ]
        assert bass_player.bass.BASS_StreamCreateURL.argtypes == [
            ctypes.c_void_p,
            ctypes.c_int,
            ctypes.c_uint32,
            ctypes.c_void_p,
            ctypes.c_void_p,
        ]

    def test_taskbar_load_and_destroy_hicon_calls(self, tmp_path):
        if sys.platform != "win32" or not taskbar_progress.COMTYPES_AVAILABLE:
            pytest.skip("Windows/comtypes only")
        from ctypes import wintypes
        icons_dir = tmp_path / "icons"
        icons_dir.mkdir()
        (icons_dir / "play.ico").write_bytes(b"\x00\x00\x01\x00")

        tb = taskbar_progress.TaskbarThumbnailButtons.__new__(
            taskbar_progress.TaskbarThumbnailButtons
        )
        tb.icons_dir = icons_dir

        fake_load = MagicMock(return_value=12345)
        fake_destroy = MagicMock(return_value=1)
        fake_user32 = MagicMock(LoadImageW=fake_load, DestroyIcon=fake_destroy)

        with patch.object(taskbar_progress.ctypes, "windll", MagicMock(user32=fake_user32)):
            hicon = tb._get_hicon("play")
            assert hicon == 12345
            assert fake_load.argtypes == [
                wintypes.HINSTANCE,
                wintypes.LPCWSTR,
                wintypes.UINT,
                ctypes.c_int,
                ctypes.c_int,
                wintypes.UINT,
            ]
            assert fake_load.restype == wintypes.HICON

            tb._destroy_hicon(hicon)
            fake_destroy.assert_called_once()
            assert fake_destroy.argtypes == [wintypes.HICON]
            assert fake_destroy.restype == wintypes.BOOL
