import sqlite3
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QIcon, QImage, QPixmap
from PyQt6.QtWidgets import QApplication, QTreeWidgetItem

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from database import DatabaseManager
from library import LibraryWidget
from library_tile import CoverLoader, TileFlowWidget, VirtualTileCanvas
from metadata_dialog import MetadataEditDialog
from utils import load_icon


def _save_solid_image(path: Path, color: str, size: int = 120) -> None:
    img = QImage(size, size, QImage.Format.Format_RGB32)
    img.fill(QColor(color))
    assert img.save(str(path), "JPG")


def test_metadata_dialog_refresh_covers_clears_load_icon_cache(temp_dir):
    """Replacing cover.jpg with a same-named file and clicking Refresh must show the new image."""
    QApplication.instance() or QApplication([])
    load_icon.cache_clear()

    lib_root = temp_dir / "library"
    book_dir = lib_root / "Author" / "Book1"
    book_dir.mkdir(parents=True)
    covers_dir = temp_dir / "covers"
    covers_dir.mkdir(parents=True)

    cover_file = book_dir / "cover.jpg"
    cached_cover = covers_dir / "book1_cached.jpg"
    _save_solid_image(cover_file, "#ff0000")
    _save_solid_image(cached_cover, "#ff0000")

    db_file = temp_dir / "test.db"
    db = DatabaseManager(str(db_file))

    rel_path = "Author/Book1"
    conn = sqlite3.connect(str(db_file))
    try:
        c = conn.cursor()
        c.execute(
            """
            INSERT INTO audiobooks (path, parent_path, name, is_folder, author, title, cover_path, cached_cover_path, root_path)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (rel_path, "Author", "Book1", 0, "Author", "Book1", str(cover_file), str(cached_cover), str(lib_root)),
        )
        book_id = c.lastrowid
        c.execute(
            """
            INSERT INTO audiobook_covers (audiobook_id, original_path, cached_path, is_selected, source_type)
            VALUES (?, ?, ?, 1, 'file')
            """,
            (book_id, str(cover_file), str(cached_cover)),
        )
        conn.commit()
    finally:
        conn.close()

    dialog = MetadataEditDialog(db, book_id)
    try:
        assert dialog.covers_refreshed is False
        # Initial thumbnail should be red
        initial_pixmap = dialog.thumbnail_widgets[0].pixmap()
        assert initial_pixmap is not None and not initial_pixmap.isNull()
        initial_center = initial_pixmap.toImage().pixelColor(50, 50)
        assert initial_center.red() > 200 and initial_center.blue() < 50

        # Replace cover.jpg on disk with a blue image of the exact same filename
        _save_solid_image(cover_file, "#0000ff")

        with patch("scanner.AudiobookScanner.covers_dir", covers_dir, create=True):
            # Ensure scanner uses our temp covers_dir
            orig_init = __import__("scanner").AudiobookScanner.__init__

            def patched_init(self, *args, **kwargs):
                orig_init(self, *args, **kwargs)
                self.covers_dir = covers_dir

            with patch("scanner.AudiobookScanner.__init__", patched_init):
                dialog.on_refresh_covers()

        assert dialog.covers_refreshed is True
        refreshed_pixmap = dialog.thumbnail_widgets[0].pixmap()
        assert refreshed_pixmap is not None and not refreshed_pixmap.isNull()
        refreshed_center = refreshed_pixmap.toImage().pixelColor(50, 50)
        assert refreshed_center.blue() > 200 and refreshed_center.red() < 50
    finally:
        dialog.close()
        dialog.deleteLater()
        QApplication.processEvents()
        if hasattr(db, "close"):
            db.close()
        del db
        load_icon.cache_clear()


def test_library_refresh_library_clears_all_cover_caches(temp_dir):
    """refresh_library() after a hard rescan must clear list, tile, and load_icon caches."""
    QApplication.instance() or QApplication([])
    load_icon.cache_clear()

    cover_path = temp_dir / "cached_cover.jpg"
    _save_solid_image(cover_path, "#ff0000")
    load_icon(cover_path, 100, force_square=True)
    assert load_icon.cache_info().currsize > 0

    widget = LibraryWidget.__new__(LibraryWidget)
    widget._list_cover_cache = {(str(cover_path), 150): QIcon()}
    widget._list_cover_loader = CoverLoader()
    widget._list_cover_loader._requested.add((str(cover_path), 150))

    canvas = VirtualTileCanvas.__new__(VirtualTileCanvas)
    canvas.cover_cache = {(str(cover_path), 150): QPixmap(10, 10)}
    canvas.cover_loader = CoverLoader()
    canvas.cover_loader._requested.add((str(cover_path), 150))

    tile_widget = TileFlowWidget.__new__(TileFlowWidget)
    tile_widget.canvas = canvas
    widget.tile_view = tile_widget

    widget.load_audiobooks = MagicMock()

    widget.refresh_library()

    assert load_icon.cache_info().currsize == 0
    assert widget._list_cover_cache == {}
    assert widget._list_cover_loader._requested == set()
    assert canvas.cover_cache == {}
    assert canvas.cover_loader._requested == set()
    widget.load_audiobooks.assert_called_once_with(use_cache=False)


def test_refresh_audiobook_item_force_cover_refresh_with_same_path(temp_dir):
    """refresh_audiobook_item(..., force_cover_refresh=True) must invalidate caches even when cached_cover_path is unchanged."""
    QApplication.instance() or QApplication([])
    load_icon.cache_clear()

    cover_path = temp_dir / "same_cached_cover.jpg"
    _save_solid_image(cover_path, "#00ff00")
    load_icon(cover_path, 100, force_square=True)

    book_path = "Author/Book1"
    other_cover = str(temp_dir / "other_cover.jpg")

    widget = LibraryWidget.__new__(LibraryWidget)
    widget.current_filter = "in_progress"
    widget._list_cover_cache = {
        (str(cover_path), 150): QIcon(),
        (other_cover, 150): QIcon(),
    }
    widget._list_cover_loader = CoverLoader()
    widget._list_cover_loader._requested = {(str(cover_path), 150), (other_cover, 150)}

    canvas = VirtualTileCanvas.__new__(VirtualTileCanvas)
    canvas.cover_cache = {
        (str(cover_path), 150): QPixmap(10, 10),
        (other_cover, 150): QPixmap(10, 10),
    }
    canvas.cover_loader = CoverLoader()
    canvas.cover_loader._requested = {(str(cover_path), 150), (other_cover, 150)}

    tile_widget = TileFlowWidget.__new__(TileFlowWidget)
    tile_widget.canvas = canvas
    widget.tile_view = tile_widget

    item = QTreeWidgetItem()
    item.setData(0, Qt.ItemDataRole.UserRole, book_path)
    item.setData(0, Qt.ItemDataRole.UserRole + 5, str(cover_path))
    item.setData(0, Qt.ItemDataRole.UserRole + 6, str(cover_path))

    widget.tree = SimpleNamespace(invisibleRootItem=lambda: None)
    widget.find_item_by_path = MagicMock(return_value=item)
    widget.db = SimpleNamespace(
        get_audiobook_by_path=MagicMock(
            return_value={
                "cached_cover_path": str(cover_path),
                "cover_path": str(cover_path),
                "root_path": str(temp_dir),
            }
        )
    )
    widget.load_audiobooks = MagicMock()

    widget.refresh_audiobook_item(book_path, force_cover_refresh=True)

    assert load_icon.cache_info().currsize == 0
    assert (str(cover_path), 150) not in widget._list_cover_cache
    assert (other_cover, 150) in widget._list_cover_cache
    assert (str(cover_path), 150) not in widget._list_cover_loader._requested
    assert (other_cover, 150) in widget._list_cover_loader._requested
    assert (str(cover_path), 150) not in canvas.cover_cache
    assert (other_cover, 150) in canvas.cover_cache
    assert (str(cover_path), 150) not in canvas.cover_loader._requested
    assert (other_cover, 150) in canvas.cover_loader._requested
    widget.load_audiobooks.assert_called_once_with(use_cache=False)
