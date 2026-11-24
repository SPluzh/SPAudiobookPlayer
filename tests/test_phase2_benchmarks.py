"""Phase 2 performance benchmarks: rescanning 100 files + 100 folders and UserRole unpacking."""

import sqlite3
import time
from pathlib import Path

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QTreeWidgetItem

from database import DatabaseManager
from scanner import AudiobookScanner


class TestPhase2Benchmarks:
    """Baseline and post-fix benchmarks for Phase 2 components."""

    def test_benchmark_rescan_100_files_and_100_folders(self, tmp_path, monkeypatch):
        root = tmp_path / "lib"
        root.mkdir()
        db_path = tmp_path / "bench_p2.db"
        DatabaseManager(db_path)

        # Create 100 standalone files and 100 folders (1 file each)
        for i in range(100):
            (root / f"Standalone_{i:03d}.mp3").write_bytes(b"ID3" + b"\x00" * 64)
            folder = root / f"Folder_{i:03d}"
            folder.mkdir()
            (folder / "01.mp3").write_bytes(b"ID3" + b"\x00" * 64)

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
                "duration": 60.0,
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

        # Initial scan
        scanner.scan_directory(str(root), verbose=False, force_rescan=False)

        # Benchmark rescan
        t0 = time.perf_counter()
        scanner.scan_directory(str(root), verbose=False, force_rescan=False)
        elapsed = time.perf_counter() - t0

        print(f"\n[bench:phase2] rescan (100 standalone + 100 folders): {elapsed:.4f}s")
        assert elapsed < 10.0

    def test_benchmark_user_role_unpacking_50k(self):
        # Benchmark 50,000 unpacks of UserRole+2 metadata tuples
        samples = [
            ("Author", "Title", "Narrator", 5, 3600.0, 1200.0, 33.3, "MP3", 128, 128, "CBR", "mp3", "Desc", 1024, "en", "2020", "2021"),
            ("Author", "Title", "Narrator", 1, 60.0, 0.0, 0.0, "OPUS", 64, 64, "VBR", "opus"),
            ("OnlyAuthor",),
            None,
        ]

        # Use helper if available, else inline baseline
        try:
            from library_list import unpack_book_metadata
            fn = unpack_book_metadata
        except ImportError:
            def fn(data):
                if not data or not isinstance(data, (tuple, list)):
                    return ("", "", "", 0, 0, 0, 0, "", None, None, "", "", "", 0, None, None, None)
                n = len(data)
                return (
                    data[0] if n > 0 else "",
                    data[1] if n > 1 else "",
                    data[2] if n > 2 else "",
                    data[3] if n > 3 else 0,
                    data[4] if n > 4 else 0,
                    data[5] if n > 5 else 0,
                    data[6] if n > 6 else 0,
                    data[7] if n > 7 else "",
                    data[8] if n > 8 else None,
                    data[9] if n > 9 else None,
                    data[10] if n > 10 else "",
                    data[11] if n > 11 else "",
                    data[12] if n > 12 else "",
                    data[13] if n > 13 else 0,
                    data[14] if n > 14 else None,
                    data[15] if n > 15 else None,
                    data[16] if n > 16 else None,
                )

        t0 = time.perf_counter()
        for i in range(12500):
            for s in samples:
                fn(s)
        elapsed = time.perf_counter() - t0

        print(f"\n[bench:phase2] 50,000 UserRole unpacks: {elapsed:.4f}s")
        assert elapsed < 1.0
