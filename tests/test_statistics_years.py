"""Tests for year selector buttons in StatisticsDialog and database year queries."""

from datetime import datetime
from pathlib import Path
import sqlite3
import sys

import pytest
from PyQt6.QtWidgets import QApplication

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from database import DatabaseManager
from statistics_dialog import StatisticsDialog


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


@pytest.fixture
def stats_db(tmp_path):
    """Create a temporary DatabaseManager populated with multi-year listening stats."""
    db_path = tmp_path / "test_stats.db"
    db = DatabaseManager(str(db_path))

    current_year = datetime.now().year
    prev_year = current_year - 1
    older_year = current_year - 2

    with sqlite3.connect(db_path) as conn:
        c = conn.cursor()
        c.execute(
            "INSERT INTO audiobooks (id, path, name, is_folder, title, author) VALUES (?, ?, ?, ?, ?, ?)",
            (1, "book1", "Book One", 0, "Book One", "Author A"),
        )
        c.execute(
            """
            INSERT INTO daily_listening_stats (audiobook_id, listen_date, total_seconds, session_count)
            VALUES
                (1, ?, 1800.0, 1),
                (1, ?, 3600.0, 2),
                (1, ?, 7200.0, 3)
            """,
            (
                f"{older_year}-05-10",
                f"{prev_year}-08-20",
                f"{current_year}-01-15",
            ),
        )
        conn.commit()

    return db


def test_database_available_years_and_year_heatmap(stats_db):
    current_year = datetime.now().year
    prev_year = current_year - 1
    older_year = current_year - 2

    years = stats_db.get_available_listening_years()
    assert years == [current_year, prev_year, older_year]

    prev_data = stats_db.get_heatmap_data(year=prev_year)
    assert f"{prev_year}-01-01" in prev_data
    assert f"{prev_year}-12-31" in prev_data
    assert prev_data[f"{prev_year}-08-20"] == 3600.0
    assert prev_data[f"{prev_year}-01-01"] == 0.0
    assert all(k.startswith(f"{prev_year}-") for k in prev_data)


def test_statistics_dialog_year_buttons_switching(qapp, stats_db):
    current_year = datetime.now().year
    prev_year = current_year - 1
    older_year = current_year - 2

    dialog = StatisticsDialog(None, stats_db)

    assert list(dialog.year_buttons.keys()) == [current_year, prev_year, older_year]
    assert dialog.year_buttons[current_year].isChecked()
    assert not dialog.year_buttons[prev_year].isChecked()
    assert dialog.selected_year == current_year
    assert len(dialog.heatmap_widget.grid_data[0]) == 52

    # Switch to previous year
    dialog.year_buttons[prev_year].click()
    assert dialog.selected_year == prev_year
    assert dialog.year_buttons[prev_year].isChecked()
    assert not dialog.year_buttons[current_year].isChecked()
    assert dialog.heatmap_widget.selected_year == prev_year
    assert dialog.heatmap_widget.max_seconds == 3600.0

    # Verify all non-padding cells in grid belong to prev_year
    valid_dates = [
        cell[0]
        for row in dialog.heatmap_widget.grid_data
        for cell in row
        if cell and cell[1] >= 0
    ]
    assert f"{prev_year}-01-01" in valid_dates
    assert f"{prev_year}-12-31" in valid_dates
    assert all(d.startswith(f"{prev_year}-") for d in valid_dates)

    # Switch back to current year
    dialog.year_buttons[current_year].click()
    assert dialog.selected_year == current_year
    assert dialog.year_buttons[current_year].isChecked()
    assert len(dialog.heatmap_widget.grid_data[0]) == 52
