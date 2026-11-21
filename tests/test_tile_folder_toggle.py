"""Tests for toggling folder expansion in Grid (Tile) view without moving the cursor."""

import sys
from pathlib import Path
from unittest.mock import MagicMock

from PyQt6.QtCore import QEvent, QPointF, Qt
from PyQt6.QtGui import QMouseEvent
from PyQt6.QtWidgets import QApplication

sys.path.append(str(Path(__file__).parent.parent / "src"))

from library import LibraryWidget
from styles import StyleManager


def _make_mock_book(id_, path, parent_path, name):
    return {
        "id": id_,
        "path": path,
        "parent_path": parent_path,
        "name": name,
        "title": name,
        "author": "Author",
        "narrator": "Narrator",
        "time_added": 100.0,
        "is_folder": False,
        "file_count": 1,
        "duration": 1000,
        "listened_duration": 0,
        "progress_percent": 0.0,
        "codec": "mp3",
        "bitrate_min": 128,
        "bitrate_max": 128,
        "bitrate_mode": "cbr",
        "container": "mp3",
        "description": "",
        "total_size": 1000000,
        "is_started": False,
        "is_completed": False,
        "is_favorite": False,
        "cover_path": "",
        "cached_cover_path": "",
    }


def _make_mock_folder(path, parent_path, name, is_expanded=False):
    return {
        "id": None,
        "path": path,
        "parent_path": parent_path,
        "name": name,
        "title": None,
        "author": None,
        "narrator": None,
        "time_added": None,
        "is_folder": True,
        "file_count": 0,
        "duration": 0,
        "listened_duration": 0,
        "progress_percent": 0.0,
        "codec": None,
        "bitrate_min": 0,
        "bitrate_max": 0,
        "bitrate_mode": None,
        "container": None,
        "description": "",
        "total_size": 0,
        "is_started": False,
        "is_completed": False,
        "is_favorite": False,
        "is_expanded": is_expanded,
    }


def test_tile_folder_toggle_without_cursor_move():
    app = QApplication.instance() or QApplication([])

    db_data = {
        "": [_make_mock_folder("folder_1", "", "Folder 1", is_expanded=False)],
        "folder_1": [_make_mock_book(1, "folder_1/book_a", "folder_1", "Book A")],
    }

    db_manager = MagicMock()
    db_manager.get_all_tags.return_value = []
    db_manager.get_all_audiobook_tags.return_value = {}
    db_manager.get_audiobook_count.return_value = 1
    db_manager.load_audiobooks_from_db.return_value = db_data

    config = {
        "sort_orders": {"all": "asc"},
        "sort_fields": {"all": "name"},
        "audiobook_icon_size": 100,
        "folder_icon_size": 35,
    }

    library = LibraryWidget(db_manager, config)
    library.resize(800, 600)
    library.show_folders = True
    library.load_audiobooks(use_cache=False)
    library.set_tile_view_active(True)
    app.processEvents()

    canvas = library.tile_view.canvas
    folder_blocks = [b for b in canvas.blocks if b["type"] == "folder"]
    assert len(folder_blocks) == 1
    assert folder_blocks[0]["is_expanded"] is False

    click_pos = QPointF(15.0, float(folder_blocks[0]["y"] + folder_blocks[0]["height"] // 2))

    # Hover once, then click twice at the exact same position without any mouseMoveEvent in between
    move_event = QMouseEvent(
        QEvent.Type.MouseMove,
        click_pos,
        Qt.MouseButton.NoButton,
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
    )
    canvas.mouseMoveEvent(move_event)

    press_event = QMouseEvent(
        QEvent.Type.MouseButtonPress,
        click_pos,
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )

    # First click -> expands
    canvas.mousePressEvent(press_event)
    folder_blocks = [b for b in canvas.blocks if b["type"] == "folder"]
    assert folder_blocks[0]["is_expanded"] is True

    # Second click without moving cursor -> collapses
    canvas.mousePressEvent(press_event)
    folder_blocks = [b for b in canvas.blocks if b["type"] == "folder"]
    assert folder_blocks[0]["is_expanded"] is False

    # Fast double-click (press + dblclick) -> expands then collapses
    canvas.mousePressEvent(press_event)
    folder_blocks = [b for b in canvas.blocks if b["type"] == "folder"]
    assert folder_blocks[0]["is_expanded"] is True

    dbl_event = QMouseEvent(
        QEvent.Type.MouseButtonDblClick,
        click_pos,
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    canvas.mouseDoubleClickEvent(dbl_event)
    folder_blocks = [b for b in canvas.blocks if b["type"] == "folder"]
    assert folder_blocks[0]["is_expanded"] is False

    library.close()
    library.deleteLater()
    StyleManager._proxy_widgets.clear()
    app.processEvents()


def test_list_folder_toggle_double_click():
    app = QApplication.instance() or QApplication([])

    db_data = {
        "": [_make_mock_folder("folder_1", "", "Folder 1", is_expanded=False)],
        "folder_1": [_make_mock_book(1, "folder_1/book_a", "folder_1", "Book A")],
    }

    db_manager = MagicMock()
    db_manager.get_all_tags.return_value = []
    db_manager.get_all_audiobook_tags.return_value = {}
    db_manager.get_audiobook_count.return_value = 1
    db_manager.load_audiobooks_from_db.return_value = db_data

    config = {
        "sort_orders": {"all": "asc"},
        "sort_fields": {"all": "name"},
        "audiobook_icon_size": 100,
        "folder_icon_size": 35,
    }

    library = LibraryWidget(db_manager, config)
    library.resize(800, 600)
    library.show_folders = True
    library.load_audiobooks(use_cache=False)
    library.set_tile_view_active(False)
    app.processEvents()

    tree = library.tree
    folder_item = tree.topLevelItem(0)
    assert folder_item is not None
    assert folder_item.isExpanded() is False

    rect = tree.visualItemRect(folder_item)
    click_pos = QPointF(float(rect.left() + 10), float(rect.center().y()))

    press_event = QMouseEvent(
        QEvent.Type.MouseButtonPress,
        click_pos,
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    dbl_event = QMouseEvent(
        QEvent.Type.MouseButtonDblClick,
        click_pos,
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )

    tree.mousePressEvent(press_event)
    assert folder_item.isExpanded() is True

    tree.mouseDoubleClickEvent(dbl_event)
    assert folder_item.isExpanded() is False

    library.close()
    library.deleteLater()
    StyleManager._proxy_widgets.clear()
    app.processEvents()
