"""Phase 2.5 regression tests: fixes from review of Phases 1 and 2."""

import os
import sqlite3
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from PyQt6.QtCore import QThread
from PyQt6.QtWidgets import QApplication

import utils
from database import DatabaseManager
from scanner import AudiobookScanner
from updater import UpdateCheckResult, generate_update_script


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication(sys.argv)
    yield app


class TestTestIsolation:
    def test_user_data_isolated_from_real_src_data(self):
        real_src_data = (Path(__file__).parent.parent / "src" / "data").resolve()
        data_dir = utils.get_data_dir(create=False).resolve()
        config_file = utils.get_config_file().resolve()
        assert data_dir != real_src_data
        assert not str(data_dir).startswith(str(real_src_data))
        assert not str(config_file).startswith(str(real_src_data))


class TestDatabaseRelativeUpdateExtension:
    def test_update_file_extension_matches_relative_db_paths_with_absolute_arg(self, tmp_path):
        db_path = tmp_path / "rel_ext.db"
        db = DatabaseManager(db_path)

        root1 = tmp_path / "Lib1"
        root2 = tmp_path / "Lib2"
        (root1 / "Author1" / "BookA").mkdir(parents=True)
        (root2 / "Author2" / "BookB").mkdir(parents=True)

        with sqlite3.connect(db_path) as conn:
            c = conn.cursor()
            c.execute(
                """
                INSERT INTO audiobooks (path, parent_path, name, root_path, is_folder, is_available, codec, container)
                VALUES (?, ?, ?, ?, 0, 1, 'mp3', 'mp3')
                """,
                ("Author1\\BookA", "Author1", "BookA", str(root1)),
            )
            book1_id = c.lastrowid
            c.execute(
                """
                INSERT INTO audiobooks (path, parent_path, name, root_path, is_folder, is_available, codec, container)
                VALUES (?, ?, ?, ?, 0, 1, 'mp3', 'mp3')
                """,
                (os.path.join("Author2", "BookB"), "Author2", "BookB", str(root2)),
            )
            book2_id = c.lastrowid

            c.execute(
                """
                INSERT INTO audiobook_files (audiobook_id, file_path, file_name, track_number, duration)
                VALUES (?, ?, ?, 0, 100.0)
                """,
                (book1_id, os.path.join("Author1", "BookA", "01.mp3"), "01.mp3"),
            )
            c.execute(
                """
                INSERT INTO audiobook_files (audiobook_id, file_path, file_name, track_number, duration)
                VALUES (?, ?, ?, 0, 100.0)
                """,
                (book2_id, os.path.join("Author2", "BookB", "01.mp3"), "01.mp3"),
            )
            c.execute(
                """
                INSERT INTO bookmarks (audiobook_id, file_name, time_position, title)
                VALUES (?, ?, 12.5, 'BM1')
                """,
                (book1_id, "01.mp3"),
            )
            c.execute(
                """
                INSERT INTO bookmarks (audiobook_id, file_name, time_position, title)
                VALUES (?, ?, 45.0, 'BM2')
                """,
                (book2_id, "01.mp3"),
            )
            conn.commit()

        old_abs = str(root1 / "Author1" / "BookA" / "01.mp3")
        new_abs = str(root1 / "Author1" / "BookA" / "01.opus")

        # Production callers omit audiobook_id and pass absolute paths
        db.update_file_extension(old_abs, new_abs, bitrate="64k")

        with sqlite3.connect(db_path) as conn:
            c = conn.cursor()
            c.execute("SELECT file_path, file_name FROM audiobook_files WHERE audiobook_id = ?", (book1_id,))
            assert c.fetchone() == (os.path.join("Author1", "BookA", "01.opus"), "01.opus")

            c.execute("SELECT file_path, file_name FROM audiobook_files WHERE audiobook_id = ?", (book2_id,))
            assert c.fetchone() == (os.path.join("Author2", "BookB", "01.mp3"), "01.mp3")

            c.execute("SELECT file_name FROM bookmarks WHERE audiobook_id = ?", (book1_id,))
            assert c.fetchone() == ("01.opus",)

            c.execute("SELECT file_name FROM bookmarks WHERE audiobook_id = ?", (book2_id,))
            assert c.fetchone() == ("01.mp3",)

            c.execute("SELECT codec, container, bitrate_min FROM audiobooks WHERE id = ?", (book1_id,))
            assert c.fetchone() == ("opus", "ogg", 64)


class TestScannerMissingRootsAndLikeEscape:
    def _make_scanner(self, tmp_path):
        db_path = tmp_path / "scan.db"
        DatabaseManager(db_path)
        covers_dir = tmp_path / "covers"
        covers_dir.mkdir(exist_ok=True)
        cfg = tmp_path / "settings.ini"
        cfg.write_text(
            f"[Paths]\ndatabase={db_path}\ncovers_dir={covers_dir}\n",
            encoding="utf-8",
        )
        return AudiobookScanner(str(cfg)), db_path

    def test_scan_directory_marks_missing_root_unavailable(self, tmp_path):
        scanner, db_path = self._make_scanner(tmp_path)
        missing_root = tmp_path / "DeletedRoot"

        with sqlite3.connect(db_path) as conn:
            c = conn.cursor()
            c.execute(
                """
                INSERT INTO audiobooks (path, parent_path, name, root_path, is_folder, is_available)
                VALUES ('Book1', '', 'Book1', ?, 0, 1)
                """,
                (str(missing_root),),
            )
            conn.commit()

        scanner.scan_directory(str(missing_root), verbose=False)

        with sqlite3.connect(db_path) as conn:
            c = conn.cursor()
            c.execute("SELECT is_available FROM audiobooks WHERE path = 'Book1'")
            assert c.fetchone() == (0,)

    def test_mark_missing_roots_unavailable_for_orphan_roots(self, tmp_path):
        scanner, db_path = self._make_scanner(tmp_path)
        active_root = tmp_path / "Active"
        active_root.mkdir()
        orphan_root = tmp_path / "Orphan"

        with sqlite3.connect(db_path) as conn:
            c = conn.cursor()
            c.execute(
                "INSERT INTO audiobooks (path, parent_path, name, root_path, is_folder, is_available) VALUES ('A', '', 'A', ?, 0, 1)",
                (str(active_root),),
            )
            c.execute(
                "INSERT INTO audiobooks (path, parent_path, name, root_path, is_folder, is_available) VALUES ('B', '', 'B', ?, 0, 1)",
                (str(orphan_root),),
            )
            conn.commit()

        scanner.mark_missing_roots_unavailable([str(active_root)])

        with sqlite3.connect(db_path) as conn:
            c = conn.cursor()
            c.execute("SELECT path, is_available FROM audiobooks ORDER BY path")
            assert c.fetchall() == [("A", 1), ("B", 0)]

    def test_scan_subfolder_escapes_like_wildcards(self, tmp_path, monkeypatch):
        scanner, db_path = self._make_scanner(tmp_path)
        root = tmp_path / "Lib"
        (root / "Book_1").mkdir(parents=True)
        (root / "BookA1").mkdir(parents=True)
        (root / "BookA1" / "01.mp3").write_bytes(b"ID3" + b"\x00" * 32)

        p_sub1 = os.path.join("Book_1", "Sub")
        p_sub2 = os.path.join("BookA1", "Sub")
        with sqlite3.connect(db_path) as conn:
            c = conn.cursor()
            c.execute(
                "INSERT INTO audiobooks (path, parent_path, name, root_path, is_folder, is_available) VALUES (?, 'Book_1', 'Sub', ?, 0, 1)",
                (p_sub1, str(root)),
            )
            c.execute(
                "INSERT INTO audiobooks (path, parent_path, name, root_path, is_folder, is_available) VALUES (?, 'BookA1', 'Sub', ?, 0, 1)",
                (p_sub2, str(root)),
            )
            conn.commit()

        monkeypatch.setattr(scanner, "_analyze_file", lambda *a, **kw: None)
        scanner.scan_directory(str(root), subfolder_path=str(root / "Book_1"), verbose=False)

        with sqlite3.connect(db_path) as conn:
            c = conn.cursor()
            c.execute("SELECT path, is_available FROM audiobooks ORDER BY path")
            rows = dict(c.fetchall())
            assert rows[p_sub1] == 0
            assert rows[p_sub2] == 1


class TestUpdaterAndDialogs:
    def test_generate_update_script_uses_delayed_expansion_for_staging_dir(self, tmp_path):
        staging = tmp_path / "staging!dir"
        staging.mkdir()
        bat_path = generate_update_script(
            tmp_path / "app", tmp_path / "src", "SPAudiobookPlayer.exe", staging_dir=staging
        )
        content = bat_path.read_text(encoding="utf-8")
        assert 'set "PID_FILE=!STAGING_DIR!\\_update_pid.txt"' in content
        assert 'set "LOG_FILE=!STAGING_DIR!\\update.log"' in content
        assert 'set "PID_FILE=%STAGING_DIR%' not in content
        assert 'set "LOG_FILE=%STAGING_DIR%' not in content

    def test_update_dialog_passes_expected_sha256_and_handles_close(self, qapp, tmp_path):
        import update_dialog

        info = UpdateCheckResult()
        info.update_available = True
        info.remote_version = "1.1.0"
        info.expected_sha256 = "deadbeef" * 8
        dlg = update_dialog.UpdateDialog(info)
        zip_path = tmp_path / "upd.zip"
        zip_path.write_bytes(b"PK\x03\x04")

        with patch.object(update_dialog, "apply_update", return_value=True) as mock_apply:
            dlg.on_download_finished(True, str(zip_path))
            assert mock_apply.call_args.kwargs["expected_sha256"] == info.expected_sha256

        from PyQt6.QtCore import pyqtSignal

        class SlowThread(QThread):
            progress = pyqtSignal(float, str)

            def __init__(self):
                super().__init__()
                self.cancelled = False

            def cancel(self):
                self.cancelled = True

            def run(self):
                self.msleep(30)

        t = SlowThread()
        t.start()
        dlg.download_thread = t
        dlg.reject()
        assert t.cancelled is True
        t.wait(1000)

    def test_translation_popup_close_cleans_workers(self, qapp):
        from subtitle_translator import TranslationPopup

        popup = TranslationPopup()
        mock_worker = MagicMock()
        mock_worker.isRunning.return_value = True
        mock_worker.wait.return_value = True
        popup.active_workers.append(mock_worker)

        popup.close()
        mock_worker.requestInterruption.assert_called_once()
        mock_worker.quit.assert_called_once()
        assert popup.active_workers == []


class TestSafeLoadSettings:
    def test_load_settings_handles_corrupted_values(self, qapp, tmp_path):
        import main as main_mod

        ini_path = tmp_path / "settings.ini"
        ini_path.write_text(
            "[Display]\nwindow_x = not_an_int\nalways_on_top = maybe\n"
            "[Appearance]\nicon_thickness = invalid_float\n"
            "[Audio]\nvad_threshold = bad_int\npitch_value = bad_float\n",
            encoding="utf-8",
        )

        from PyQt6.QtWidgets import QMainWindow

        win = main_mod.AudiobookPlayerWindow.__new__(main_mod.AudiobookPlayerWindow)
        QMainWindow.__init__(win)
        win.config_file = ini_path
        win.script_dir = tmp_path
        win.player = MagicMock()

        win.load_settings()

        assert win.window_x == 100
        assert win.always_on_top is False
        assert win.icon_thickness == 2.0
        assert win.vad_threshold == 90
        assert win.pitch_value == 0.0
