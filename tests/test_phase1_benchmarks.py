"""Phase 1 performance benchmarks: ZIP extraction and DB bulk operations."""

from contextlib import closing
import sqlite3
import time
import zipfile

import updater
from database import DatabaseManager


class TestPhase1Benchmarks:
    """Baseline and post-fix benchmarks for Phase 1 components."""

    def test_benchmark_extract_update_300_files(self, tmp_path):
        zip_path = tmp_path / "update_300.zip"
        extract_dir = tmp_path / "extracted"
        payload = b"x" * 2048

        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for i in range(300):
                zf.writestr(f"_internal/pkg_{i // 50}/file_{i}.dat", payload)

        start = time.perf_counter()
        ok = updater.extract_update(zip_path, extract_dir)
        elapsed = time.perf_counter() - start

        assert ok is True
        print(f"\n[bench:phase1] extract_update (300 files): {elapsed:.4f}s")
        assert elapsed < 3.0

    def test_benchmark_db_delete_folder_and_update_extension(self, tmp_path):
        temp_db = tmp_path / "bench.db"
        db = DatabaseManager(temp_db)

        # Populate 200 folders, 2,000 books, 20,000 files
        with closing(sqlite3.connect(temp_db)) as conn:
            cur = conn.cursor()
            books = []
            for f_idx in range(200):
                folder_path = f"Lib\\Folder_{f_idx}"
                books.append((folder_path, f"Folder_{f_idx}", 1))
                for b_idx in range(10):
                    books.append((f"{folder_path}\\Book_{b_idx}", f"Book_{b_idx}", 0))
            cur.executemany(
                "INSERT INTO audiobooks (path, name, is_folder) VALUES (?, ?, ?)",
                books,
            )

            book_rows = cur.execute(
                "SELECT id, path FROM audiobooks WHERE is_folder = 0"
            ).fetchall()
            files = []
            for book_id, book_path in book_rows:
                for ch in range(10):
                    fname = f"{ch:02d}.mp3"
                    files.append((book_id, f"{book_path}\\{fname}", fname, 60.0))
            cur.executemany(
                "INSERT INTO audiobook_files (audiobook_id, file_path, file_name, duration) VALUES (?, ?, ?, ?)",
                files,
            )
            conn.commit()

        # Benchmark delete_folder (20 folders = 200 books + 2000 files via CASCADE or direct delete)
        t0 = time.perf_counter()
        for f_idx in range(20):
            db.delete_folder(f"Lib\\Folder_{f_idx}")
        del_elapsed = time.perf_counter() - t0

        # Benchmark update_file_extension (50 unique file paths)
        sample_files = [
            f"Lib\\Folder_{20 + i}\\Book_0\\00.mp3" for i in range(50)
        ]
        t1 = time.perf_counter()
        for p in sample_files:
            db.update_file_extension(p, p[:-4] + ".opus", bitrate="48k")
        upd_elapsed = time.perf_counter() - t1

        print(
            f"\n[bench:phase1] delete_folder (20x): {del_elapsed:.4f}s | "
            f"update_file_extension (50x on 20k files): {upd_elapsed:.4f}s"
        )
        assert del_elapsed < 5.0
        assert upd_elapsed < 5.0
