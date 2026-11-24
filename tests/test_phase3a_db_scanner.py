"""Phase 3A regression tests: DatabaseManager, AudiobookScanner, and Scrapers."""

import inspect
import sqlite3
import threading
import time
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from database import DatabaseManager, init_database
from scanner import AudiobookScanner


class TestPhase3ADatabase:
    """Tests for Phase 3A database reliability, schema, and bug fixes."""

    @pytest.mark.xfail(reason="Phase 3A: _connect() with WAL, foreign_keys=ON, busy_timeout>=30000 not yet implemented")
    def test_database_connect_pragmas(self, tmp_path):
        db_path = tmp_path / "pragmas.db"
        db = DatabaseManager(db_path)

        assert hasattr(db, "_connect"), "DatabaseManager should define _connect()"
        conn = db._connect()
        try:
            journal_mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
            foreign_keys = conn.execute("PRAGMA foreign_keys").fetchone()[0]
            busy_timeout = conn.execute("PRAGMA busy_timeout").fetchone()[0]
            assert str(journal_mode).lower() == "wal"
            assert foreign_keys == 1
            assert busy_timeout >= 30000
        finally:
            conn.close()

    @pytest.mark.xfail(strict=False, reason="Phase 3A #21: flaky database is locked under concurrent scanner write")
    def test_concurrent_scanner_write_and_progress_save_no_locked_error(self, tmp_path, monkeypatch):
        root = tmp_path / "lib"
        root.mkdir()
        for i in range(15):
            book_dir = root / f"Book_{i:02d}"
            book_dir.mkdir()
            (book_dir / "01.mp3").write_bytes(b"ID3" + b"\x00" * 64)

        db_path = tmp_path / "concurrent.db"
        db = DatabaseManager(db_path)
        init_database(db_path)

        config_path = tmp_path / "settings.ini"
        covers_dir = tmp_path / "covers"
        covers_dir.mkdir()
        config_path.write_text(
            f"[Paths]\nlibrary={root}\ndatabase={db_path}\ncovers_dir={covers_dir}\n",
            encoding="utf-8",
        )
        scanner = AudiobookScanner(str(config_path))

        def slow_analyze(fp, verbose=False):
            time.sleep(0.03)
            return {"duration": 100.0, "codec": "MP3", "bitrate": 128000, "is_vbr": False}

        monkeypatch.setattr(scanner, "_analyze_file", slow_analyze)
        monkeypatch.setattr(
            scanner,
            "_extract_file_tags",
            lambda fp: {
                "author": "", "title": "", "album": "", "narrator": "",
                "year": "", "track": None, "genre": "", "comment": "",
            },
        )
        monkeypatch.setattr(scanner, "_find_cover", lambda *a, **kw: (None, None))
        monkeypatch.setattr(scanner, "_save_to_cache", lambda *a, **kw: None)

        errors = []
        stop_event = threading.Event()

        def reader_writer():
            while not stop_event.is_set():
                try:
                    db.get_folder_contents(None)
                    db.save_progress(1, 0, 10.0, 1.0, 10.0, 10.0, update_timestamp=False)
                except sqlite3.OperationalError as e:
                    errors.append(str(e))
                time.sleep(0.005)

        t = threading.Thread(target=reader_writer, daemon=True)
        t.start()
        try:
            scanner.scan_directory(str(root), verbose=False, force_rescan=False)
        finally:
            stop_event.set()
            t.join(timeout=5.0)

        assert not errors, f"Encountered SQLite lock errors: {errors[:3]}"

    @pytest.mark.xfail(reason="Phase 3A: PRAGMA foreign_keys=ON not enabled globally so cascade delete fails")
    def test_foreign_key_cascade_delete(self, tmp_path):
        db_path = tmp_path / "cascade.db"
        db = DatabaseManager(db_path)
        init_database(db_path)

        with sqlite3.connect(db_path) as conn:
            conn.execute(
                "INSERT INTO audiobooks (path, name, is_folder) VALUES (?, ?, 1)",
                ("Author/Book1", "Book1"),
            )
            book_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
            conn.execute(
                "INSERT INTO audiobook_files (audiobook_id, file_path, file_name, track_number, duration) "
                "VALUES (?, ?, ?, 0, 10.0)",
                (book_id, "Author/Book1/01.mp3", "01.mp3"),
            )
            conn.execute(
                "INSERT INTO bookmarks (audiobook_id, file_name, time_position, title, description) "
                "VALUES (?, ?, 5.0, 'B1', '')",
                (book_id, "01.mp3"),
            )
            conn.commit()

        # Delete via DatabaseManager helper or _connect()
        conn = db._connect() if hasattr(db, "_connect") else sqlite3.connect(db_path)
        try:
            conn.execute("DELETE FROM audiobooks WHERE id = ?", (book_id,))
            conn.commit()
            files_left = conn.execute("SELECT COUNT(*) FROM audiobook_files").fetchone()[0]
            bms_left = conn.execute("SELECT COUNT(*) FROM bookmarks").fetchone()[0]
        finally:
            conn.close()

        assert files_left == 0
        assert bms_left == 0

    @pytest.mark.xfail(reason="Phase 3A #23: _propagate_last_updated converts \\ to / while DB stores \\ on Windows")
    def test_propagate_last_updated_with_windows_backslashes(self, tmp_path):
        db_path = tmp_path / "prop.db"
        db = DatabaseManager(db_path)
        init_database(db_path)

        with sqlite3.connect(db_path) as conn:
            conn.execute(
                "INSERT INTO audiobooks (path, name, is_folder, last_updated) VALUES (?, ?, 1, '2020-01-01 00:00:00')",
                ("Author\\Series", "Series"),
            )
            conn.execute(
                "INSERT INTO audiobooks (path, name, is_folder, last_updated) VALUES (?, ?, 1, '2020-01-01 00:00:00')",
                ("Author\\Series\\Book1", "Book1"),
            )
            book_id = conn.execute("SELECT id FROM audiobooks WHERE path = 'Author\\Series\\Book1'").fetchone()[0]
            conn.commit()

            c = conn.cursor()
            db._propagate_last_updated(c, book_id)
            conn.commit()

            updated = conn.execute("SELECT last_updated FROM audiobooks WHERE path = 'Author\\Series'").fetchone()[0]
            assert updated != "2020-01-01 00:00:00"

    @pytest.mark.xfail(reason="Phase 3A #24: duplicate bookmark methods in DatabaseManager overwrite defaults and return None")
    def test_bookmark_methods_no_duplicates_and_return_bool(self, tmp_path):
        src_text = Path("src/database.py").read_text(encoding="utf-8")
        assert src_text.count("def add_bookmark(") == 1
        assert src_text.count("def get_bookmarks(") == 1
        assert src_text.count("def update_bookmark(") == 1
        assert src_text.count("def delete_bookmark(") == 1

        db_path = tmp_path / "bm.db"
        db = DatabaseManager(db_path)
        init_database(db_path)

        with sqlite3.connect(db_path) as conn:
            conn.execute(
                "INSERT INTO audiobooks (path, name, is_folder) VALUES ('B', 'B', 1)"
            )
            book_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
            conn.commit()

        bm_id = db.add_bookmark(book_id, "01.mp3", 12.5)
        assert bm_id is not None
        assert db.update_bookmark(bm_id, "New Title", "Desc") is True
        assert db.delete_bookmark(bm_id) is True

    @pytest.mark.xfail(reason="Phase 3A #52: missing indexes on is_favorite / is_available")
    def test_explain_query_plan_uses_indexes(self, tmp_path):
        db_path = tmp_path / "idx.db"
        init_database(db_path)

        with sqlite3.connect(db_path) as conn:
            plan_fav = " ".join(
                str(r) for r in conn.execute(
                    "EXPLAIN QUERY PLAN SELECT * FROM audiobooks WHERE is_favorite = 1"
                ).fetchall()
            ).upper()
            plan_avail = " ".join(
                str(r) for r in conn.execute(
                    "EXPLAIN QUERY PLAN SELECT * FROM audiobooks WHERE is_available = 1"
                ).fetchall()
            ).upper()
            assert "USING INDEX" in plan_fav or "SEARCH" in plan_fav
            assert "SCAN AUDIOBOOKS" not in plan_fav
            assert "USING INDEX" in plan_avail or "SEARCH" in plan_avail
            assert "SCAN AUDIOBOOKS" not in plan_avail

    @pytest.mark.xfail(reason="Phase 3A #25: UNIQUE(path) collides across multiple root_paths")
    def test_multiple_roots_same_relative_path_no_collision(self, tmp_path, monkeypatch):
        root1 = tmp_path / "root1"
        root2 = tmp_path / "root2"
        (root1 / "Author" / "Book").mkdir(parents=True)
        (root2 / "Author" / "Book").mkdir(parents=True)
        (root1 / "Author" / "Book" / "01.mp3").write_bytes(b"ID3" + b"\x00" * 32)
        (root2 / "Author" / "Book" / "01.mp3").write_bytes(b"ID3" + b"\x00" * 32)

        db_path = tmp_path / "multiroots.db"
        init_database(db_path)
        config_path = tmp_path / "settings.ini"
        covers_dir = tmp_path / "covers"
        covers_dir.mkdir()
        config_path.write_text(
            f"[Paths]\nlibrary={root1}\ndatabase={db_path}\ncovers_dir={covers_dir}\n",
            encoding="utf-8",
        )
        scanner = AudiobookScanner(str(config_path))
        monkeypatch.setattr(
            scanner, "_analyze_file",
            lambda fp, verbose=False: {"duration": 60.0, "codec": "MP3", "bitrate": 128000, "is_vbr": False},
        )
        monkeypatch.setattr(
            scanner, "_extract_file_tags",
            lambda fp: {
                "author": "", "title": "", "album": "", "narrator": "",
                "year": "", "track": None, "genre": "", "comment": "",
            },
        )
        monkeypatch.setattr(scanner, "_find_cover", lambda *a, **kw: (None, None))
        monkeypatch.setattr(scanner, "_save_to_cache", lambda *a, **kw: None)

        scanner.scan_directory(str(root1), verbose=False, force_rescan=False)
        scanner.scan_directory(str(root2), verbose=False, force_rescan=False)

        with sqlite3.connect(db_path) as conn:
            count = conn.execute(
                "SELECT COUNT(*) FROM audiobooks WHERE name = 'Book' AND is_available = 1"
            ).fetchone()[0]
        assert count == 2


class TestPhase3AScannerAndScrapers:
    """Tests for Phase 3A scanner and scraper fixes (#26, #27, #28)."""

    @pytest.mark.xfail(reason="Phase 3A #26: _process_standalone_file stores bitrate in bps instead of kbps")
    def test_standalone_file_bitrate_stored_in_kbps(self, tmp_path, monkeypatch):
        root = tmp_path / "lib"
        root.mkdir()
        (root / "SoloBook.mp3").write_bytes(b"ID3" + b"\x00" * 64)

        db_path = tmp_path / "standalone_br.db"
        init_database(db_path)
        config_path = tmp_path / "settings.ini"
        covers_dir = tmp_path / "covers"
        covers_dir.mkdir()
        config_path.write_text(
            f"[Paths]\nlibrary={root}\ndatabase={db_path}\ncovers_dir={covers_dir}\n",
            encoding="utf-8",
        )
        scanner = AudiobookScanner(str(config_path))
        monkeypatch.setattr(
            scanner, "_analyze_file",
            lambda fp, verbose=False: {"duration": 120.0, "codec": "MP3", "bitrate": 128000, "is_vbr": False},
        )
        monkeypatch.setattr(
            scanner, "_extract_file_tags",
            lambda fp: {
                "author": "", "title": "", "album": "", "narrator": "",
                "year": "", "track": None, "genre": "", "comment": "",
            },
        )
        monkeypatch.setattr(scanner, "_find_cover", lambda *a, **kw: (None, None))
        monkeypatch.setattr(scanner, "_save_to_cache", lambda *a, **kw: None)

        scanner.scan_directory(str(root), verbose=False, force_rescan=False)

        with sqlite3.connect(db_path) as conn:
            row = conn.execute(
                "SELECT bitrate_min, bitrate_max FROM audiobooks WHERE name = 'SoloBook'"
            ).fetchone()
        assert row is not None
        assert row[0] == 128 and row[1] == 128

    @pytest.mark.xfail(reason="Phase 3A #27: portable relative cached_cover_path is not resolved/normalized on rescan")
    def test_selected_cover_preserved_in_portable_mode(self, tmp_path, monkeypatch):
        root = tmp_path / "lib"
        book_dir = root / "Author" / "Book"
        book_dir.mkdir(parents=True)
        (book_dir / "01.mp3").write_bytes(b"ID3" + b"\x00" * 32)
        cover_file = book_dir / "cover.jpg"
        cover_file.write_bytes(b"\xff\xd8\xff\xe0" + b"\x00" * 64)

        covers_dir = tmp_path / "covers"
        covers_dir.mkdir()
        cached_file = covers_dir / "custom_selected.jpg"
        cached_file.write_bytes(b"\xff\xd8\xff\xe0" + b"\x00" * 64)

        db_path = tmp_path / "portable_cover.db"
        init_database(db_path)
        config_path = tmp_path / "settings.ini"
        config_path.write_text(
            f"[Paths]\nlibrary={root}\ndatabase={db_path}\ncovers_dir={covers_dir}\n",
            encoding="utf-8",
        )
        scanner = AudiobookScanner(str(config_path))
        # Simulate portable relative cover path stored in DB
        rel_cover = "covers/custom_selected.jpg"
        monkeypatch.setattr(scanner, "_resolve_cached_cover", lambda p: tmp_path / str(p).replace("\\", "/"))

        with sqlite3.connect(db_path) as conn:
            conn.execute(
                "INSERT INTO audiobooks (path, name, is_folder, cover_path, is_available) "
                "VALUES (?, 'Book', 1, ?, 1)",
                ("Author\\Book", rel_cover),
            )
            book_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
            conn.execute(
                "INSERT INTO audiobook_covers (audiobook_id, source_type, original_path, cached_path, is_selected) "
                "VALUES (?, 'custom', '', ?, 1)",
                (book_id, rel_cover),
            )
            conn.commit()
            c = conn.cursor()
            chosen, _ = scanner._find_cover(
                book_dir, [book_dir / "01.mp3"], "Author_Book",
                audiobook_id=book_id, cursor=c,
            )

        assert chosen is not None
        assert "custom_selected.jpg" in str(chosen)

    @pytest.mark.xfail(reason="Phase 3A #28: scanner HTTP 206 and scrapers read without byte limit; LitresScraper ignores status != 200")
    def test_http_read_limits_and_litres_status_check(self, monkeypatch):
        from audible_scraper import AudibleScraper
        from goodreads_scraper import GoodreadsScraper
        from litres_scraper import LitresScraper
        from storytel_scraper import StorytelScraper

        # Check scrapers pass a byte limit to response.read(max_bytes)
        for cls in (AudibleScraper, GoodreadsScraper, LitresScraper, StorytelScraper):
            scraper = cls()
            read_args = []

            class FakeResp:
                status = 200
                def read(self, n=-1):
                    read_args.append(n)
                    return b"<html></html>"
                def __enter__(self):
                    return self
                def __exit__(self, *a):
                    return False

            monkeypatch.setattr("urllib.request.urlopen", lambda req, timeout=15: FakeResp())
            scraper._fetch("https://example.com/test")
            assert read_args and read_args[0] > 0, f"{cls.__name__}._fetch must call read(max_bytes)"

        # Check LitresScraper rejects non-200 status
        class Fake500:
            status = 500
            def read(self, n=-1):
                return b"error"
            def __enter__(self):
                return self
            def __exit__(self, *a):
                return False

        monkeypatch.setattr("urllib.request.urlopen", lambda req, timeout=15: Fake500())
        assert LitresScraper()._fetch("https://www.litres.ru/test") is None

        # Check scanner._get_url_duration_fast limits read() on HTTP 206
        scanner_read_args = []

        class Fake206:
            status = 206
            headers = {"Content-Range": "bytes 0-262143/1000000", "Content-Length": "262144"}
            def read(self, n=-1):
                scanner_read_args.append(n)
                return b""
            def __enter__(self):
                return self
            def __exit__(self, *a):
                return False

        scanner = AudiobookScanner.__new__(AudiobookScanner)
        monkeypatch.setattr("urllib.request.urlopen", lambda req, timeout=10: Fake206())
        scanner._get_url_duration_fast("https://example.com/audio.mp3")
        assert scanner_read_args and scanner_read_args[0] > 0, "HTTP 206 must call read(max_bytes)"

    @pytest.mark.xfail(reason="Phase 3A #52: _analyze_file_fast lacks OggOpus/ASF support and ffprobe lacks errors='replace'")
    def test_analyze_file_fast_supports_opus_and_wma_and_ffprobe_errors_replace(self, tmp_path):
        src_scanner = Path("src/scanner.py").read_text(encoding="utf-8")
        assert "OggOpus" in src_scanner
        assert "ASF" in src_scanner
        idx = src_scanner.find("def _analyze_file_with_ffprobe")
        snippet = src_scanner[idx:idx + 1200]
        assert "errors=" in snippet
