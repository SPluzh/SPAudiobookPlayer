import sys
from pathlib import Path
from unittest.mock import MagicMock

from PyQt6.QtWidgets import QApplication, QMainWindow

sys.path.append(str(Path(__file__).parent.parent / "src"))

from library import LibraryWidget, MultiLineDelegate
from styles import StyleManager
from translations import tr


def test_reveal_button_right_of_search_and_triggers_reveal():
    app = QApplication.instance() or QApplication([])

    mock_db = MagicMock()
    mock_db.get_all_tags.return_value = []
    mock_db.get_all_audiobooks.return_value = []
    mock_db.get_all_languages.return_value = []

    config = {
        "sort_orders": {"all": "asc"},
        "sort_fields": {"all": "name"},
        "audiobook_icon_size": 100,
        "folder_icon_size": 35,
    }

    delegate = MultiLineDelegate()
    window = None
    widget = None
    try:
        window = QMainWindow()
        window.reveal_current_audiobook = MagicMock()

        widget = LibraryWidget(db_manager=mock_db, config=config, delegate=delegate)
        window.setCentralWidget(widget)

        # Verify button exists, has expected objectName and tooltip
        assert hasattr(widget, "btn_reveal")
        assert widget.btn_reveal.objectName() == "revealBtn"
        assert widget.btn_reveal.toolTip() == tr("menu.reveal_current")
        assert not widget.btn_reveal.icon().isNull()

        # Verify btn_reveal is in the search_layout immediately to the right of search_edit
        top_layout = widget.layout()
        search_layout = top_layout.itemAt(0).layout()
        assert search_layout.indexOf(widget.search_edit) == 0
        assert search_layout.indexOf(widget.btn_reveal) == 1

        # Clicking the button delegates to window.reveal_current_audiobook()
        widget.btn_reveal.click()
        window.reveal_current_audiobook.assert_called_once()

        # update_texts keeps tooltip synced
        widget.btn_reveal.setToolTip("stale")
        widget.update_texts()
        assert widget.btn_reveal.toolTip() == tr("menu.reveal_current")
    finally:
        if widget:
            widget.deleteLater()
        if window:
            window.deleteLater()
        StyleManager._proxy_widgets.clear()
        app.processEvents()
        del widget
        del window
        del app
