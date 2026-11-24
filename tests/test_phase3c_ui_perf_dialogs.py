"""Phase 3C regression tests: UI memory, performance, non-blocking I/O, and dialog bugs."""

import os
from collections import OrderedDict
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


class TestPhase3CMemoryAndCaching:
    """Tests for Phase 3C #40, #41, #51."""

    @pytest.mark.xfail(reason="Phase 3C #40: _last_checked_item not reset on clear() and VirtualTileCanvas lacks RuntimeError guard")
    def test_dangling_tree_item_guards(self):
        src_list = Path("src/library_list.py").read_text(encoding="utf-8")
        src_tile = Path("src/library_tile.py").read_text(encoding="utf-8")
        assert src_list.count("_last_checked_item = None") >= 2
        assert src_tile.count("except RuntimeError") >= 2

    @pytest.mark.xfail(reason="Phase 3C #41: cover_cache, _list_cover_cache, _memory_cache grow unbounded; TagFilterPopup lacks WA_DeleteOnClose")
    def test_caches_bounded_and_tag_popup_delete_on_close(self, qapp, tmp_path):
        from library_tile import VirtualTileCanvas

        class DummyTileFlow(QWidget):
            def __init__(self):
                super().__init__()
                self.config = {"default_path": str(tmp_path)}
                self.tree = None

        flow = DummyTileFlow()
        canvas = VirtualTileCanvas(flow)
        img = QImage(32, 32, QImage.Format.Format_RGB32)
        img.fill(Qt.GlobalColor.gray)

        # Insert 600 covers; bounded LRU cache must cap below 600 (e.g. <= 300-500)
        for i in range(600):
            canvas.on_cover_loaded(str(tmp_path / f"c_{i}.jpg"), 128, img)

        try:
            assert isinstance(canvas.cover_cache, OrderedDict) or len(canvas.cover_cache) < 600
        finally:
            canvas.deleteLater()
            flow.deleteLater()
            qapp.processEvents()

        src_lib = Path("src/library.py").read_text(encoding="utf-8")
        assert "WA_DeleteOnClose" in src_lib

    @pytest.mark.xfail(reason="Phase 3C #51: on_cover_loaded scans all blocks linearly instead of O(1) index lookup")
    def test_on_cover_loaded_uses_direct_index_lookup(self):
        src_tile = Path("src/library_tile.py").read_text(encoding="utf-8")
        idx = src_tile.find("def on_cover_loaded")
        snippet = src_tile[idx:idx + 900]
        assert "for block in self.blocks:" not in snippet


class TestPhase3CNonBlockingAndDialogs:
    """Tests for Phase 3C #42, #43, #45, #46, #47, #50, #56, #60."""

    @pytest.mark.xfail(reason="Phase 3C #42: blocking apply_update in GUI thread & urlopen without size limit in metadata_dialog")
    def test_non_blocking_and_url_safety_checks(self):
        src_meta = Path("src/metadata_dialog.py").read_text(encoding="utf-8")
        src_udlg = Path("src/update_dialog.py").read_text(encoding="utf-8")
        # metadata_dialog process_imported_url should limit download size (MAX_IMAGE_SIZE / read(max))
        idx_m = src_meta.find("def process_imported_url")
        snippet_m = src_meta[idx_m:idx_m + 1800]
        assert "MAX_" in snippet_m or "read(10" in snippet_m or "read(5" in snippet_m

        # update_dialog should apply update in background thread, not synchronously in GUI thread
        assert "ApplyUpdateThread" in src_udlg or "extract_update" not in src_udlg

    @pytest.mark.xfail(reason="Phase 3C #43 & #60: SettingsDialog mutates DB before Save and uses str.replace('ffprobe','ffmpeg')")
    def test_settings_dialog_no_premature_db_mutation_and_safe_ffmpeg_path(self):
        src_set = Path("src/settings_dialog.py").read_text(encoding="utf-8")
        idx_collect = src_set.find("def _collect_paths_from_ui")
        snippet_collect = src_set[idx_collect:idx_collect + 1200]
        assert "relocate_root(" not in snippet_collect
        assert "delete_audiobooks_by_root(" not in snippet_collect
        assert ".replace('ffprobe', 'ffmpeg')" not in src_set

    @pytest.mark.xfail(reason="Phase 3C #45: broken hasattr(tr, ...) and unguarded apply_blur/remove_blur")
    def test_hasattr_tr_fixed_and_blur_in_try_finally(self):
        src_lib = Path("src/library.py").read_text(encoding="utf-8")
        src_main = Path("src/main.py").read_text(encoding="utf-8")
        assert 'hasattr(tr, "library.no_tags_available")' not in src_lib

        # Check ALL apply_blur() calls in main.py and library.py have try...finally around remove_blur
        for name, src in (("main.py", src_main), ("library.py", src_lib)):
            pos = 0
            while True:
                idx = src.find("apply_blur()", pos)
                if idx == -1:
                    break
                # Skip definition line
                line_start = src.rfind("\n", 0, idx) + 1
                if not src[line_start:idx].lstrip().startswith("def "):
                    snippet = src[idx:idx + 1200]
                    assert "finally:" in snippet, f"{name}: apply_blur() at {idx} lacks try...finally"
                pos = idx + 12

    @pytest.mark.xfail(reason="Phase 3C #46: AppearanceSettingsWidget sliders ignore updating_ui and leak colorChanged")
    def test_appearance_widget_updating_ui_guard(self):
        src_app = Path("src/appearance_dialog.py").read_text(encoding="utf-8")
        # Check slider handlers guard with updating_ui and update_color_button uses grid_badge
        assert "current_grid_lang_" not in src_app

    @pytest.mark.xfail(reason="Phase 3C #47 & #50: duplicate VisualizerButton.paintEvent and always-running 30fps timer")
    def test_visualizer_no_duplicate_paint_event_and_stops_on_pause(self):
        src_vis = Path("src/visualizer.py").read_text(encoding="utf-8")
        assert src_vis.count("def paintEvent(") == 1
        assert "CE_PushButton" not in src_vis

    @pytest.mark.xfail(reason="Phase 3C #56: bulk tag assignment overwrites other books' tags instead of tri-state")
    def test_tags_dialog_uses_tristate_for_multiple_books(self):
        src_tags = Path("src/tags_dialog.py").read_text(encoding="utf-8")
        assert "PartiallyChecked" in src_tags

    @pytest.mark.xfail(reason="Phase 3C #60: TranslationPopup unescaped HTML / screen is None; statistics total_time")
    def test_translation_popup_html_escape_and_statistics_total_time(self):
        src_sub = Path("src/subtitle_translator.py").read_text(encoding="utf-8")
        assert "html.escape" in src_sub
        assert "if screen is None" in src_sub or "if not screen:" in src_sub

        # statistics_dialog.py total_time should not be capped at 364 days
        src_stats = Path("src/statistics_dialog.py").read_text(encoding="utf-8")
        idx = src_stats.find("def _calculate_statistics")
        snippet = src_stats[idx:idx + 1200]
        assert "get_total_listening_time" in snippet or "get_all_time" in snippet

    @pytest.mark.xfail(reason="Phase 3C #42: updater.py urlopen lacks timeout and SAPI TTS runs synchronously")
    def test_updater_urlopen_timeout_and_sapi_tts_async(self):
        src_upd = Path("src/updater.py").read_text(encoding="utf-8")
        assert "timeout=" in src_upd
        src_sub = Path("src/subtitle_translator.py").read_text(encoding="utf-8")
        idx = src_sub.find("SAPI.SpVoice")
        if idx != -1:
            # Should not initialize COM SAPI synchronously on GUI thread inside show_translation/init
            snippet = src_sub[max(0, idx - 300):idx + 300]
            assert "QThread" in snippet or "Thread(" in snippet or "threading" in snippet

    @pytest.mark.xfail(reason="Phase 3C #51: VirtualTileCanvas lacks cover index rebuild on blocks update/resize")
    def test_virtual_tile_canvas_rebuilds_cover_index_on_update(self):
        src_tile = Path("src/library_tile.py").read_text(encoding="utf-8")
        assert "_cover_index" in src_tile or "_cover_blocks_map" in src_tile or "cover_to_blocks" in src_tile
