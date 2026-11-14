"""Tests for preserving hover highlight when opening a context menu in list and grid views."""

from unittest.mock import MagicMock, patch

from PyQt6.QtCore import QEvent, QPoint, QRect, Qt
from PyQt6.QtWidgets import QTreeWidgetItem

from library import LibraryWidget
from library_list import LibraryTree, MultiLineDelegate
from library_tile import TileFlowWidget


def test_list_view_preserves_hover_during_context_menu():
    tree = LibraryTree()
    delegate = MultiLineDelegate(tree)
    tree.setItemDelegate(delegate)
    tree.resize(400, 300)

    item = QTreeWidgetItem(["Test Book"])
    item.setData(0, Qt.ItemDataRole.UserRole + 1, "audiobook")
    tree.addTopLevelItem(item)
    index = tree.indexFromItem(item)

    delegate.hovered_index = index
    delegate.mouse_pos = QPoint(10, 10)

    # While context menu is open, leaveEvent and viewport HoverLeave must not clear hover
    tree._context_menu_open = True
    tree.leaveEvent(QEvent(QEvent.Type.Leave))
    assert delegate.hovered_index == index

    assert tree.viewportEvent(QEvent(QEvent.Type.HoverLeave)) is True
    assert delegate.hovered_index == index

    # Once context menu closes and cursor is outside viewport, leaveEvent clears hover
    tree._context_menu_open = False
    with patch("library_list.QCursor.pos", return_value=QPoint(-1000, -1000)):
        tree.leaveEvent(QEvent(QEvent.Type.Leave))
    assert delegate.hovered_index is None
    assert delegate.mouse_pos is None


def test_grid_view_preserves_hover_during_context_menu():
    parent_library = MagicMock()
    parent_library.config = {}
    parent_library.tree = MagicMock()
    parent_library.tree.mass_selection_mode = False

    tile_flow = TileFlowWidget(parent_library)
    canvas = tile_flow.canvas
    canvas.resize(400, 300)

    fake_book = {"path": "book1", "rect": QRect(10, 10, 100, 140)}
    canvas.hovered_book = fake_book
    canvas.hovered_field = "play"

    # While context menu is open, leaveEvent must not clear hover
    canvas._context_menu_open = True
    canvas.leaveEvent(QEvent(QEvent.Type.Leave))
    assert canvas.hovered_book == fake_book
    assert canvas.hovered_field == "play"

    # Once context menu closes and cursor is outside canvas, leaveEvent clears hover
    canvas._context_menu_open = False
    with patch("library_tile.QCursor.pos", return_value=QPoint(-1000, -1000)):
        canvas.leaveEvent(QEvent(QEvent.Type.Leave))
    assert canvas.hovered_book is None
    assert canvas.hovered_field is None


def test_sync_hover_after_context_menu_no_crash_on_visible_or_hidden_tree():
    tree = LibraryTree()
    delegate = MultiLineDelegate(tree)
    tree.setItemDelegate(delegate)
    tree.resize(400, 300)

    item = QTreeWidgetItem(["Test Book"])
    item.setData(0, Qt.ItemDataRole.UserRole + 1, "audiobook")
    tree.addTopLevelItem(item)

    parent_library = MagicMock()
    parent_library.config = {}
    parent_library.tree = tree
    tile_flow = TileFlowWidget(parent_library)
    tile_flow.resize(400, 300)

    dummy_lib = MagicMock()
    dummy_lib.tree = tree
    dummy_lib.tile_flow = tile_flow

    # Tree visible, cursor outside -> sends QHoverEvent(HoverLeave) without crashing
    tree.show()
    with patch("library.QApplication.activeModalWidget", return_value=None), patch(
        "library.QCursor.pos", return_value=QPoint(-1000, -1000)
    ), patch("library.QApplication.widgetAt", return_value=None):
        LibraryWidget._sync_hover_after_context_menu(dummy_lib)
    assert delegate.hovered_index is None

    # Tree visible, cursor over viewport -> sends QHoverEvent(HoverMove) without crashing
    vp = tree.viewport()
    center_global = vp.mapToGlobal(vp.rect().center())
    with patch("library.QApplication.activeModalWidget", return_value=None), patch(
        "library.QCursor.pos", return_value=center_global
    ), patch("library.QApplication.widgetAt", return_value=vp):
        LibraryWidget._sync_hover_after_context_menu(dummy_lib)

    # Tree hidden (grid view active) -> does not crash
    tree.hide()
    tile_flow.show()
    with patch("library.QApplication.activeModalWidget", return_value=None), patch(
        "library.QCursor.pos", return_value=QPoint(-1000, -1000)
    ), patch("library.QApplication.widgetAt", return_value=None):
        LibraryWidget._sync_hover_after_context_menu(dummy_lib)

    tree.close()
    tile_flow.close()


def test_tile_click_does_not_start_playback_only_play_button_does():
    tree = LibraryTree()
    parent_library = MagicMock()
    parent_library.config = {}
    parent_library.tree = tree
    item = QTreeWidgetItem(["Test Book"])
    tree.addTopLevelItem(item)
    parent_library.find_item_by_path.return_value = item

    tile_flow = TileFlowWidget(parent_library)
    tile_flow.on_tile_clicked("book/path")

    parent_library.audiobook_selected.emit.assert_not_called()
    assert tree.currentItem() is item

    tile_flow.on_tile_play_clicked("book/path")
    # play_button_clicked is a real pyqtSignal on LibraryTree; verify no exception and signal works
    received = []
    tree.play_button_clicked.connect(received.append)
    tile_flow.on_tile_play_clicked("book/path")
    assert received == ["book/path"]

    tree.close()
    tile_flow.close()

