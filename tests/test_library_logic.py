"""Characterization tests for search_utils, library_utils, and library filtering/sorting (Section 3.0 Safety Net)."""

import os
import sqlite3
from contextlib import closing

from PyQt6.QtCore import QRectF
from PyQt6.QtGui import QImage, QPainter
from PyQt6.QtWidgets import QApplication

from database import DatabaseManager, init_database
from library_utils import draw_library_placeholder, get_placeholder_folder_rect
from search_utils import smart_search, transliterate


def test_transliterate_and_smart_search():
    assert transliterate("Привет") == "Ghbdtn"
    assert smart_search("dune", "Frank Herbert - Dune") is True
    assert smart_search("L.yf", "Фрэнк Герберт - Дюна") is True
    assert smart_search("герберт дюна", "Фрэнк Герберт - Дюна") is True
    assert smart_search("tolkien", "Frank Herbert - Dune") is False
    assert smart_search("", "Anything") is True


def test_library_utils_placeholder_drawing():
    app = QApplication.instance()
    if app is None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        app = QApplication([])

    rect = QRectF(0, 0, 128, 128)
    folder_rect = get_placeholder_folder_rect(rect)
    assert folder_rect.width() > 0 and folder_rect.height() > 0

    img = QImage(128, 128, QImage.Format.Format_ARGB32)
    painter = QPainter(img)
    try:
        draw_library_placeholder(painter, rect)
    finally:
        painter.end()
    assert not img.isNull()


def test_database_filtering_and_sorting_contracts(tmp_path):
    db_path = tmp_path / "test.db"
    init_database(db_path)
    db = DatabaseManager(db_path)
    with closing(sqlite3.connect(db_path)) as conn:
        conn.execute(
            "INSERT INTO audiobooks (id, path, name, author, title, is_folder, is_started, is_completed, is_favorite, time_added, last_updated, time_finished, is_available) "
            "VALUES (1, 'A\\NewBook', 'NewBook', 'Author A', 'Title 1', 0, 0, 0, 1, '2026-11-20 10:00:00', '2026-11-20 10:00:00', NULL, 1)"
        )
        conn.execute(
            "INSERT INTO audiobooks (id, path, name, author, title, is_folder, is_started, is_completed, is_favorite, time_added, last_updated, time_finished, is_available) "
            "VALUES (2, 'A\\ProgBook', 'ProgBook', 'Author B', 'Title 2', 0, 1, 0, 0, '2026-11-19 10:00:00', '2026-11-22 10:00:00', NULL, 1)"
        )
        conn.execute(
            "INSERT INTO audiobooks (id, path, name, author, title, is_folder, is_started, is_completed, is_favorite, time_added, last_updated, time_finished, is_available) "
            "VALUES (3, 'A\\DoneBook', 'DoneBook', 'Author C', 'Title 3', 0, 1, 1, 0, '2026-11-18 10:00:00', '2026-11-21 10:00:00', '2026-11-23 10:00:00', 1)"
        )
        conn.commit()

    tag_id = db.create_tag("Fantasy", "#00AAFF")
    db.add_tag_to_audiobook(2, tag_id)

    assert sum(len(v) for v in db.load_audiobooks_from_db("all").values()) == 3
    assert [b["path"] for b in db.load_audiobooks_from_db("in_progress")[None]] == ["A\\ProgBook"]
    assert [b["path"] for b in db.load_audiobooks_from_db("completed")[None]] == ["A\\DoneBook"]
    assert [b["path"] for b in db.load_audiobooks_from_db("favorites")[None]] == ["A\\NewBook"]
    assert db.get_all_audiobook_tags()[2][0]["name"] == "Fantasy"
