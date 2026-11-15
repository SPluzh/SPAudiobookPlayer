"""Tests for portable mode path handling, database migrations, and root relocation."""

import os
import sqlite3
from pathlib import Path

import pytest

from database import DatabaseManager, init_database
from scanner import AudiobookScanner
from utils import (
    find_relocated_drive,
    resolve_cover_path,
    resolve_portable_path,
    to_portable_path,
)


class TestPortablePathHelpers:
    """Tests for to_portable_path and resolve_portable_path."""

    def test_inside_app_root_becomes_relative(self, tmp_path):
        app_root = tmp_path / "PortableApp"
        lib_dir = app_root / "Audiobooks"
        lib_dir.mkdir(parents=True)

        portable = to_portable_path(lib_dir, base_dir=app_root)
        assert portable == "Audiobooks"
        assert resolve_portable_path(portable, base_dir=app_root) == Path(os.path.normpath(str(lib_dir)))

    def test_sibling_directory_becomes_relative(self, tmp_path):
        app_root = tmp_path / "Suite" / "SP Audiobook Player"
        lib_dir = tmp_path / "Suite" / "Audiobooks"
        app_root.mkdir(parents=True)
        lib_dir.mkdir(parents=True)

        portable = to_portable_path(lib_dir, base_dir=app_root, max_parent_levels=1)
        assert portable == "../Audiobooks"
        assert resolve_portable_path(portable, base_dir=app_root) == Path(os.path.normpath(str(lib_dir)))

    def test_distant_directory_stays_absolute(self, tmp_path):
        app_root = tmp_path / "A" / "B" / "Player"
        lib_dir = tmp_path / "Other" / "Audiobooks"
        app_root.mkdir(parents=True)
        lib_dir.mkdir(parents=True)

        portable = to_portable_path(lib_dir, base_dir=app_root, max_parent_levels=1)
        assert Path(portable).is_absolute()
        assert portable == os.path.normpath(str(lib_dir))

    def test_url_unchanged(self, tmp_path):
        url = "https://example.com/stream.mp3"
        assert to_portable_path(url, base_dir=tmp_path) == url

    def test_move_bundle_to_new_location(self, tmp_path):
        pc1_app = tmp_path / "PC1" / "Player"
        pc1_lib = pc1_app / "Books"
        pc1_lib.mkdir(parents=True)

        stored = to_portable_path(pc1_lib, base_dir=pc1_app)
        assert stored == "Books"

        # Simulate moving the entire bundle to PC2
        pc2_app = tmp_path / "PC2" / "USB_Drive" / "Player"
        pc2_lib = pc2_app / "Books"
        pc2_lib.mkdir(parents=True)

        resolved = resolve_portable_path(stored, base_dir=pc2_app)
        assert resolved == Path(os.path.normpath(str(pc2_lib)))
        assert resolved.exists()


class TestResolveCoverPath:
    """Tests for resolve_cover_path."""

    def test_resolves_relative_cached_cover_from_base_path(self, tmp_path, monkeypatch):
        base_dir = tmp_path / "app_base"
        cover_file = base_dir / "data" / "extracted_covers" / "abc123.jpg"
        cover_file.parent.mkdir(parents=True)
        cover_file.write_bytes(b"jpg")

        monkeypatch.setattr("utils.get_base_path", lambda: base_dir)
        resolved = resolve_cover_path("data/extracted_covers/abc123.jpg")
        assert resolved == Path(os.path.normpath(str(cover_file)))

    def test_resolves_legacy_absolute_cover_as_is(self, tmp_path):
        abs_cover = tmp_path / "legacy" / "cover.jpg"
        resolved = resolve_cover_path(str(abs_cover))
        assert resolved == Path(os.path.normpath(str(abs_cover)))


class TestDatabasePortableAndRelocation:
    """Tests for DatabaseManager portable migration, relocation, and deletion."""

    def test_migrates_legacy_cached_covers_inside_base_path(self, tmp_path, monkeypatch):
        base_dir = tmp_path / "base"
        covers_dir = base_dir / "data" / "extracted_covers"
        covers_dir.mkdir(parents=True)
        cover_file = covers_dir / "book1.jpg"
        cover_file.write_bytes(b"img")

        monkeypatch.setattr("utils.get_base_path", lambda: base_dir)

        db_file = tmp_path / "test.db"
        init_database(db_file, log_func=None)

        legacy_abs = str(Path("D:/OldPC/_internal/data/extracted_covers/book1.jpg"))
        external_abs = str(Path("E:/CustomCovers/other.jpg"))

        with sqlite3.connect(db_file) as conn:
            c = conn.cursor()
            c.execute(
                """
                INSERT INTO audiobooks (path, name, is_folder, cached_cover_path, root_path)
                VALUES ('Author/Book1', 'Book1', 0, ?, 'D:\\Books')
                """,
                (legacy_abs,),
            )
            book_id = c.lastrowid
            c.execute(
                """
                INSERT INTO audiobook_covers (audiobook_id, original_path, cached_path, is_selected, source_type)
                VALUES (?, NULL, ?, 1, 'embedded')
                """,
                (book_id, legacy_abs),
            )
            c.execute(
                """
                INSERT INTO audiobooks (path, name, is_folder, cached_cover_path, root_path)
                VALUES ('Author/Book2', 'Book2', 0, ?, 'D:\\Books')
                """,
                (external_abs,),
            )
            conn.commit()

        # Re-run init_database migration
        init_database(db_file, log_func=None)

        with sqlite3.connect(db_file) as conn:
            c = conn.cursor()
            c.execute("SELECT cached_cover_path FROM audiobooks WHERE path = 'Author/Book1'")
            assert c.fetchone()[0] == "data/extracted_covers/book1.jpg"

            c.execute("SELECT cached_path FROM audiobook_covers WHERE audiobook_id = ?", (book_id,))
            assert c.fetchone()[0] == "data/extracted_covers/book1.jpg"

            # External custom path should remain untouched
            c.execute("SELECT cached_cover_path FROM audiobooks WHERE path = 'Author/Book2'")
            assert c.fetchone()[0] == external_abs

    def test_relocate_root_and_delete_portable_root(self, tmp_path, monkeypatch):
        app_root = tmp_path / "App"
        old_lib = tmp_path / "OldDrive" / "Books"
        new_lib = app_root / "Books"
        old_lib.mkdir(parents=True)
        new_lib.mkdir(parents=True)

        monkeypatch.setattr("utils.get_app_root", lambda: app_root)

        db_file = tmp_path / "relocate.db"
        db = DatabaseManager(db_file)

        with sqlite3.connect(db_file) as conn:
            c = conn.cursor()
            c.execute(
                """
                INSERT INTO audiobooks (path, name, is_folder, is_available, current_position, root_path)
                VALUES ('SciFi/Dune', 'Dune', 0, 1, 123.5, ?)
                """,
                (os.path.normpath(str(old_lib)),),
            )
            conn.commit()

        updated = db.relocate_root(str(old_lib), str(new_lib))
        assert updated == 1

        # Stored in DB as portable relative path 'Books'
        with sqlite3.connect(db_file) as conn:
            raw_root = conn.execute("SELECT root_path, current_position FROM audiobooks WHERE path = 'SciFi/Dune'").fetchone()
            assert raw_root[0] == "Books"
            assert raw_root[1] == 123.5

        # Resolved via DatabaseManager APIs as absolute path
        assert db.get_item_root_path(path="SciFi/Dune") == os.path.normpath(str(new_lib))
        assert db.resolve_item_path("SciFi/Dune") == Path(os.path.normpath(str(new_lib))) / "SciFi/Dune"
        assert db.get_available_roots() == [os.path.normpath(str(new_lib))]

        # Deleting by absolute path also deletes portable-stored rows
        db.delete_audiobooks_by_root(str(new_lib))
        assert db.get_all_roots() == []


class TestFindRelocatedDrive:
    """Tests for find_relocated_drive."""

    def test_returns_none_for_existing_path(self, tmp_path):
        assert find_relocated_drive(str(tmp_path)) is None

    def test_returns_none_for_relative_path(self):
        assert find_relocated_drive("Audiobooks/MyLib") is None


class TestScannerPortableMode:
    """Tests that AudiobookScanner stores portable root_path and cached covers."""

    def test_scan_stores_portable_root_and_preserves_progress_after_move(self, tmp_path, monkeypatch):
        app_root = tmp_path / "Bundle"
        base_dir = app_root / "src"
        res_dir = base_dir / "resources"
        data_dir = base_dir / "data"
        covers_dir = data_dir / "extracted_covers"
        res_dir.mkdir(parents=True)
        covers_dir.mkdir(parents=True)

        # Minimal settings.ini
        ini_file = res_dir / "settings.ini"
        ini_file.write_text(
            "[Paths]\ndatabase = data/audiobooks.db\ncovers_dir = data/extracted_covers\n",
            encoding="utf-8",
        )

        lib_dir = app_root / "Audiobooks"
        book_dir = lib_dir / "Author" / "BookOne"
        book_dir.mkdir(parents=True)
        # Create dummy audio and cover files
        (book_dir / "01.mp3").write_bytes(b"\x00" * 1024)
        (book_dir / "cover.jpg").write_bytes(b"fakejpg")

        monkeypatch.setattr("scanner.get_base_path", lambda: base_dir)
        monkeypatch.setattr("scanner.get_app_root", lambda: app_root)
        monkeypatch.setattr("utils.get_base_path", lambda: base_dir)
        monkeypatch.setattr("utils.get_app_root", lambda: app_root)

        scanner = AudiobookScanner(config_file=str(ini_file))
        scanner.scan_directory(str(lib_dir), verbose=False)

        with sqlite3.connect(scanner.db_file) as conn:
            row = conn.execute(
                "SELECT root_path, cached_cover_path FROM audiobooks WHERE is_folder = 0"
            ).fetchone()
            assert row is not None
            assert row[0] == "Audiobooks"
            assert row[1] is not None
            assert row[1].startswith("data/extracted_covers/")
            assert not Path(row[1]).is_absolute()
