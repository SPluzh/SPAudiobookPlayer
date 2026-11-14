import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication, QTreeWidget

ROOT_DIR = Path(__file__).resolve().parent.parent
SRC_DIR = ROOT_DIR / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from library_tile import TileFlowWidget
from player import PlaybackController


def test_playback_controller_is_finished_lifecycle():
    """Verify is_finished is set at end of collection and reset on navigation/rewind."""
    mock_player = MagicMock()
    mock_player.is_playing.return_value = False
    mock_player.get_position.return_value = 95.0
    mock_player.get_duration.return_value = 100.0
    mock_player.set_position.return_value = True

    mock_db = MagicMock()

    controller = PlaybackController(mock_player, mock_db)
    controller.current_audiobook_id = 1
    controller.total_duration = 100.0
    controller.files_list = [
        {"path": "track1.mp3", "duration": 100.0, "start_offset": 0.0}
    ]
    controller.current_file_index = 0

    assert controller.is_finished is False

    # Reaching end of last file marks controller finished and stops player
    result = controller.next_file()
    assert result is False
    assert controller.is_finished is True
    mock_player.stop.assert_called_once()
    mock_db.mark_audiobook_completed.assert_called_once_with(1, 100.0)

    # Rewinding backwards clears is_finished
    controller.rewind(-10)
    assert controller.is_finished is False

    # Reaching end again
    assert controller.next_file() is False
    assert controller.is_finished is True

    # prev_file clears is_finished
    mock_player.get_position.return_value = 50.0
    controller.prev_file()
    assert controller.is_finished is False


def test_virtual_tile_canvas_populate_resets_hover_and_cursor():
    """Verify VirtualTileCanvas.populate clears stale hover references and cursor."""
    app = QApplication.instance() or QApplication([])

    mock_library = MagicMock()
    mock_library.config = {"audiobook_icon_size": 100}
    mock_library.delegate = None
    mock_library.current_playing_item = None

    tree = QTreeWidget()
    mock_library.tree = tree

    tile_flow = TileFlowWidget(parent_library=mock_library)
    canvas = tile_flow.canvas

    canvas.hovered_block = {"type": "folder"}
    canvas.hovered_book = {"path": "book1"}
    canvas.hovered_field = "play"
    canvas.setCursor(Qt.CursorShape.PointingHandCursor)

    canvas.populate(tree.invisibleRootItem())

    assert canvas.hovered_block is None
    assert canvas.hovered_book is None
    assert canvas.hovered_field is None
    assert canvas.cursor().shape() == Qt.CursorShape.ArrowCursor

    tile_flow.cleanup()
