"""Phase 3C performance benchmarks: on_cover_loaded O(N^2) vs O(1) and tracemalloc cache growth."""

import os
import time
import tracemalloc
from pathlib import Path

import pytest
from PyQt6.QtCore import QRect, Qt
from PyQt6.QtGui import QImage
from PyQt6.QtWidgets import QApplication, QWidget


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        app = QApplication([])
    return app


class TestPhase3CBenchmarks:
    """Baseline and post-fix benchmarks for Phase 3C (#41, #51)."""

    def test_benchmark_on_cover_loaded_1000_covers_2000_books(self, qapp, tmp_path):
        from library_tile import VirtualTileCanvas

        class DummyTileFlow(QWidget):
            def __init__(self):
                super().__init__()
                self.config = {"default_path": str(tmp_path)}
                self.tree = None

        flow = DummyTileFlow()
        canvas = VirtualTileCanvas(flow)
        # Populate 2,000 book entries across 200 folder blocks
        blocks = []
        for b_idx in range(200):
            books = []
            for k in range(10):
                idx = b_idx * 10 + k
                books.append({
                    "cover_path": str(tmp_path / f"cover_{idx}.jpg"),
                    "rect": QRect(k * 100, b_idx * 150, 90, 120),
                })
            blocks.append({"type": "books", "books": books})
        canvas.blocks = blocks

        img = QImage(32, 32, QImage.Format.Format_RGB32)
        img.fill(Qt.GlobalColor.darkGray)

        t0 = time.perf_counter()
        for i in range(1000):
            canvas.on_cover_loaded(str(tmp_path / f"cover_{i}.jpg"), 128, img)
        elapsed = time.perf_counter() - t0

        print(f"\n[bench:phase3c] on_cover_loaded (1k covers / 2k books): {elapsed:.4f}s")
        canvas.deleteLater()
        flow.deleteLater()
        qapp.processEvents()
        assert elapsed < 60.0

    def test_benchmark_cache_memory_growth_1000_entries(self, qapp, tmp_path):
        from library_tile import VirtualTileCanvas

        class DummyTileFlow(QWidget):
            def __init__(self):
                super().__init__()
                self.config = {"default_path": str(tmp_path)}
                self.tree = None

        flow = DummyTileFlow()
        canvas = VirtualTileCanvas(flow)
        img = QImage(64, 64, QImage.Format.Format_RGB32)
        img.fill(Qt.GlobalColor.blue)

        tracemalloc.start()
        for i in range(1000):
            canvas.on_cover_loaded(str(tmp_path / f"mem_{i}.jpg"), 128, img)
        current, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()

        cache_len = len(canvas.cover_cache)
        print(
            f"\n[bench:phase3c] 1000 covers cache_len={cache_len}, "
            f"tracemalloc current={current / 1024:.1f}KB, peak={peak / 1024:.1f}KB"
        )
        canvas.deleteLater()
        flow.deleteLater()
        qapp.processEvents()
        assert cache_len > 0
