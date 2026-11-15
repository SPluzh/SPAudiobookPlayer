from unittest.mock import MagicMock
from PyQt6.QtWidgets import QApplication
from library import LibraryWidget


def test_filter_toolbar_responsive_hiding():
    app = QApplication.instance() or QApplication([])

    mock_db = MagicMock()
    mock_db.get_audiobook_count.return_value = 0
    mock_db.load_audiobooks_from_db.return_value = {}
    mock_db.get_all_audiobook_tags.return_value = {}
    mock_db.get_all_tags.return_value = []

    library = LibraryWidget(
        mock_db,
        {"audiobook_icon_size": 100, "folder_icon_size": 32},
        show_filter_labels=False,
    )
    library.setMinimumWidth(200)
    library.show()
    app.processEvents()

    middle_widgets = [
        library.btn_mass_select,
        library.btn_mass_select_arrow,
        library.btn_meta_filter,
        library.btn_meta_filter_arrow,
        library.btn_favorites,
        library.btn_tags,
        library.btn_tags_arrow,
        library.filter_separator,
    ]
    right_widgets = [
        library.btn_show_folders,
        library.btn_sort,
        library.btn_sort_field,
    ]
    always_visible = [
        library.btn_tile_view,
        library.tile_view_separator,
        library.filter_buttons["all"],
        library.filter_buttons["not_started"],
        library.filter_buttons["in_progress"],
        library.filter_buttons["completed"],
    ]

    # Stage 0: wide enough for all buttons
    library.resize(900, 600)
    app.processEvents()
    for w in middle_widgets + right_widgets + always_visible:
        assert not w.isHidden()

    # Stage 1: too narrow for all buttons, but enough for left + status + right
    library.resize(450, 600)
    app.processEvents()
    for w in middle_widgets:
        assert w.isHidden()
    for w in right_widgets + always_visible:
        assert not w.isHidden()

    # Stage 2: too narrow even for right-side buttons
    library.resize(250, 600)
    app.processEvents()
    for w in middle_widgets + right_widgets:
        assert w.isHidden()
    for w in always_visible:
        assert not w.isHidden()

    # Restore back to wide: all buttons should reappear
    library.resize(900, 600)
    app.processEvents()
    for w in middle_widgets + right_widgets + always_visible:
        assert not w.isHidden()

    library.cleanup()
    library.close()
