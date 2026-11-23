"""Performance benchmarks for portable path resolution, cover lookup, and DB root relocation."""

import os
import sqlite3
import time
from pathlib import Path

import pytest

import utils
from database import DatabaseManager


@pytest.fixture(autouse=True)
def reset_portable_cache():
    utils.reset_storage_mode_cache()
    yield
    utils.reset_storage_mode_cache()


class TestPortableAndStorageBenchmarks:
    """Lightweight regression benchmarks for hot portable/storage code paths."""

    def test_benchmark_to_portable_path(self, tmp_path):
        app_root = tmp_path / "Suite" / "SP Audiobook Player"
        sibling = tmp_path / "Suite" / "Audiobooks" / "SciFi" / "Dune"
        inside = app_root / "data" / "extracted_covers" / "abc123.jpg"
        distant = tmp_path / "Other" / "Deep" / "Folder" / "Book"
        paths = [str(sibling), str(inside), str(distant)]

        iterations = 3000
        start = time.perf_counter()
        for _ in range(iterations):
            for p in paths:
                utils.to_portable_path(p, base_dir=app_root)
        elapsed = time.perf_counter() - start

        total_ops = iterations * len(paths)
        print(f"\n[bench] to_portable_path: {total_ops} ops in {elapsed:.4f}s ({total_ops / elapsed:,.0f} ops/s)")
        assert elapsed < 3.0

    def test_benchmark_resolve_portable_path(self, tmp_path):
        app_root = tmp_path / "Suite" / "SP Audiobook Player"
        samples = ["Audiobooks", "../Books", "data/extracted_covers/a.jpg", str(tmp_path / "Abs")]

        iterations = 3000
        start = time.perf_counter()
        for _ in range(iterations):
            for p in samples:
                utils.resolve_portable_path(p, base_dir=app_root)
        elapsed = time.perf_counter() - start

        total_ops = iterations * len(samples)
        print(f"\n[bench] resolve_portable_path: {total_ops} ops in {elapsed:.4f}s ({total_ops / elapsed:,.0f} ops/s)")
        assert elapsed < 3.0

    def test_benchmark_resolve_cover_path(self, tmp_path, monkeypatch):
        app_root = tmp_path / "App"
        base_dir = app_root / "_internal"
        cover_file = base_dir / "data" / "extracted_covers" / "bench_cover.jpg"
        cover_file.parent.mkdir(parents=True)
        cover_file.write_bytes(b"jpg")

        monkeypatch.setattr(utils, "get_app_root", lambda: app_root)
        monkeypatch.setattr(utils, "get_base_path", lambda: base_dir)
        monkeypatch.setattr(utils, "is_dir_writable", lambda p: True)

        # Warm cache
        utils.is_portable_mode()

        iterations = 2000
        start = time.perf_counter()
        for _ in range(iterations):
            res = utils.resolve_cover_path("data/extracted_covers/bench_cover.jpg", book_root="Audiobooks")
            assert res is not None
        elapsed = time.perf_counter() - start

        print(f"\n[bench] resolve_cover_path: {iterations} ops in {elapsed:.4f}s ({iterations / elapsed:,.0f} ops/s)")
        assert elapsed < 3.0

    def test_benchmark_is_portable_mode_cached(self, tmp_path, monkeypatch):
        base_dir = tmp_path / "App" / "_internal"
        base_dir.mkdir(parents=True)
        monkeypatch.setattr(utils, "get_base_path", lambda: base_dir)
        monkeypatch.setattr(utils, "is_dir_writable", lambda p: True)

        assert utils.is_portable_mode() is True

        iterations = 50000
        start = time.perf_counter()
        for _ in range(iterations):
            utils.is_portable_mode()
        elapsed = time.perf_counter() - start

        print(f"\n[bench] is_portable_mode (cached): {iterations} ops in {elapsed:.4f}s ({iterations / elapsed:,.0f} ops/s)")
        assert elapsed < 1.0

    def test_benchmark_relocate_root_5000_books(self, tmp_path, monkeypatch):
        app_root = tmp_path / "App"
        old_root = tmp_path / "OldDrive" / "Books"
        new_root = app_root / "Books"
        app_root.mkdir(parents=True)

        monkeypatch.setattr(utils, "get_app_root", lambda: app_root)

        db_file = tmp_path / "bench_relocate.db"
        db = DatabaseManager(db_file)

        old_root_str = os.path.normpath(str(old_root))
        rows = [
            (f"Author_{i // 10}/Book_{i}", f"Book_{i}", 0, 1, old_root_str)
            for i in range(5000)
        ]
        with sqlite3.connect(db_file) as conn:
            conn.executemany(
                """
                INSERT INTO audiobooks (path, name, is_folder, is_available, root_path)
                VALUES (?, ?, ?, ?, ?)
                """,
                rows,
            )
            conn.commit()

        start = time.perf_counter()
        updated = db.relocate_root(old_root_str, str(new_root))
        elapsed = time.perf_counter() - start

        assert updated == 5000
        print(f"\n[bench] relocate_root (5,000 rows): {elapsed:.4f}s")
        assert elapsed < 2.0
