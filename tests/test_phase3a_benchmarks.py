"""Phase 3A performance benchmarks: DB query latency (p50/p95) and scanner write-lock hold time."""

import sqlite3
import statistics
import threading
import time
from pathlib import Path

from database import DatabaseManager, init_database
from scanner import AudiobookScanner


class TestPhase3ABenchmarks:
    """Baseline and post-fix benchmarks for Phase 3A."""

    def test_benchmark_db_queries_3k_books_30k_files(self, tmp_path):
        db_path = tmp_path / "bench_3k.db"
        db = DatabaseManager(db_path)
        init_database(db_path)

        with sqlite3.connect(db_path) as conn:
            books = [
                (f"Author_{i // 10}/Book_{i}", f"Author_{i // 10}", f"Book_{i}", 1, 1 if i % 5 == 0 else 0, 1)
                for i in range(3000)
            ]
            conn.executemany(
                "INSERT INTO audiobooks (path, parent_path, name, is_folder, is_favorite, is_available) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                books,
            )
            files = []
            for book_id in range(1, 3001):
                for f_idx in range(10):
                    files.append((book_id, f"Author/Book_{book_id}/{f_idx:02d}.mp3", f"{f_idx:02d}.mp3", f_idx, 60.0))
            conn.executemany(
                "INSERT INTO audiobook_files (audiobook_id, file_path, file_name, track_number, duration) "
                "VALUES (?, ?, ?, ?, ?)",
                files,
            )
            conn.commit()

        latencies_ms = []
        for i in range(60):
            t0 = time.perf_counter()
            db.get_folder_contents(f"Author_{(i % 300)}")
            db.get_audiobook_files((i % 3000) + 1)
            latencies_ms.append((time.perf_counter() - t0) * 1000.0)

        latencies_ms.sort()
        p50 = statistics.median(latencies_ms)
        p95 = latencies_ms[int(len(latencies_ms) * 0.95)]
        print(f"\n[bench:phase3a] db queries (3k books / 30k files): p50={p50:.2f}ms, p95={p95:.2f}ms")
        assert p95 < 5000.0

    def test_benchmark_scanner_write_lock_hold_time(self, tmp_path, monkeypatch):
        root = tmp_path / "lib"
        root.mkdir()
        for i in range(10):
            book_dir = root / f"Book_{i:02d}"
            book_dir.mkdir()
            (book_dir / "01.mp3").write_bytes(b"ID3" + b"\x00" * 32)

        db_path = tmp_path / "bench_lock.db"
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
            time.sleep(0.02)
            return {"duration": 60.0, "codec": "MP3", "bitrate": 128000, "is_vbr": False}

        monkeypatch.setattr(scanner, "_analyze_file", slow_analyze)
        monkeypatch.setattr(
            scanner, "_extract_file_tags",
            lambda fp: {
                "author": "", "title": "", "album": "", "narrator": "",
                "year": "", "track": None, "genre": "", "comment": "",
            },
        )
        monkeypatch.setattr(scanner, "_find_cover", lambda *a, **kw: (None, None))
        monkeypatch.setattr(scanner, "_save_to_cache", lambda *a, **kw: None)

        max_block_s = 0.0
        stop_event = threading.Event()

        def probe_writer():
            nonlocal max_block_s
            while not stop_event.is_set():
                t_start = time.perf_counter()
                try:
                    conn = sqlite3.connect(db_path, timeout=2.0)
                    try:
                        conn.execute("BEGIN IMMEDIATE")
                        conn.rollback()
                    finally:
                        conn.close()
                except sqlite3.OperationalError:
                    pass
                dt = time.perf_counter() - t_start
                if dt > max_block_s:
                    max_block_s = dt
                time.sleep(0.01)

        t = threading.Thread(target=probe_writer, daemon=True)
        t.start()
        t0 = time.perf_counter()
        try:
            scanner.scan_directory(str(root), verbose=False, force_rescan=False)
        finally:
            total_s = time.perf_counter() - t0
            stop_event.set()
            t.join(timeout=3.0)

        print(f"\n[bench:phase3a] scanner scan_time={total_s:.4f}s, max_write_lock_block={max_block_s:.4f}s")
        assert total_s < 15.0
