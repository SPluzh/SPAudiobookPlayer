import sqlite3
from contextlib import closing
import pytest
from pathlib import Path
from database import DatabaseManager, init_database

def test_clear_all_data_clears_statistics_and_other_tables(temp_db):
    # Initialize DatabaseManager
    db = DatabaseManager(temp_db)
    
    # Connect directly to insert dummy records
    conn = sqlite3.connect(temp_db)
    try:
        cursor = conn.cursor()
        
        # Insert dummy audiobook (is_folder, path, name are required)
        cursor.execute("""
            INSERT INTO audiobooks (id, path, name, author, title, is_folder, duration)
            VALUES (1, 'path/to/book', 'Test Book', 'Test Author', 'Test Title', 0, 1000.0)
        """)
        
        # Insert dummy audiobook file (audiobook_id, file_path are required)
        cursor.execute("""
            INSERT INTO audiobook_files (audiobook_id, file_path, duration)
            VALUES (1, 'path/to/book/01.mp3', 1000.0)
        """)
        
        # Insert dummy tag (name is required and unique)
        cursor.execute("""
            INSERT INTO tags (id, name, color)
            VALUES (1, 'Favorite', '#FF0000')
        """)
        
        # Insert dummy audiobook-tag link
        cursor.execute("""
            INSERT INTO audiobook_tags (audiobook_id, tag_id)
            VALUES (1, 1)
        """)
        
        # Insert dummy bookmark (audiobook_id, file_name, time_position are required)
        cursor.execute("""
            INSERT INTO bookmarks (audiobook_id, file_name, time_position, title, description, created_at)
            VALUES (1, '01.mp3', 500.0, 'Comment', 'Desc', '2026-06-16 12:00:00')
        """)
        
        # Insert dummy cover (audiobook_id, cached_path, source_type are required)
        cursor.execute("""
            INSERT INTO audiobook_covers (audiobook_id, original_path, cached_path, is_selected, source_type)
            VALUES (1, 'orig.jpg', 'cached.jpg', 1, 'folder')
        """)
        
        # Insert dummy file metadata cache (file_path is required)
        cursor.execute("""
            INSERT INTO file_metadata_cache (file_path, file_size, mtime, duration, bitrate, codec, is_vbr)
            VALUES ('path/to/book/01.mp3', 1000000, 123456789.0, 1000.0, 128, 'mp3', 0)
        """)
        
        # Insert dummy listening session (audiobook_id, session_date, session_start are required)
        cursor.execute("""
            INSERT INTO listening_sessions (id, audiobook_id, session_date, session_start, session_end, duration_seconds, playback_speed, is_active)
            VALUES (1, 1, '2026-06-16', '2026-06-16 12:00:00', '2026-06-16 12:10:00', 600.0, 1.0, 0)
        """)
        
        # Insert dummy daily listening stat (audiobook_id, listen_date are required)
        cursor.execute("""
            INSERT INTO daily_listening_stats (audiobook_id, listen_date, total_seconds, session_count)
            VALUES (1, '2026-06-16', 600.0, 1)
        """)
        
        conn.commit()
        
        # Verify that everything is inserted
        tables = [
            'audiobooks', 'audiobook_files', 'tags', 'audiobook_tags',
            'bookmarks', 'audiobook_covers', 'file_metadata_cache',
            'listening_sessions', 'daily_listening_stats'
        ]
        
        for table in tables:
            cursor.execute(f"SELECT COUNT(*) FROM {table}")
            count = cursor.fetchone()[0]
            assert count > 0, f"Table {table} should have records before clearing"
    finally:
        conn.close()
    
    # Call clear_all_data
    db.clear_all_data()
    
    # Re-verify that all tables are cleared
    conn = sqlite3.connect(temp_db)
    try:
        cursor = conn.cursor()
        for table in tables:
            cursor.execute(f"SELECT COUNT(*) FROM {table}")
            count = cursor.fetchone()[0]
            assert count == 0, f"Table {table} should be empty after clearing"
    finally:
        conn.close()


def _seed_book(db_path, path="Author\\Book1", name="Book1", is_folder=0, root_path="D:\\Lib", duration=600.0):
    with closing(sqlite3.connect(db_path)) as conn:
        cur = conn.cursor()
        cur.execute(
            "INSERT INTO audiobooks (path, name, author, title, is_folder, root_path, duration, is_available) "
            "VALUES (?, ?, 'Author', ?, ?, ?, ?, 1)",
            (path, name, name, is_folder, root_path, duration),
        )
        book_id = cur.lastrowid
        conn.commit()
    return book_id


def test_get_audiobook_info_and_by_path_and_count(tmp_path):
    db_path = tmp_path / "test.db"
    init_database(db_path)
    db = DatabaseManager(db_path)
    book_id = _seed_book(db_path, path="Author\\B1", name="B1", is_folder=0)
    assert db.get_audiobook_count() == 1
    info = db.get_audiobook_info("Author\\B1")
    assert info is not None and info[0] == book_id
    by_path = db.get_audiobook_by_path("Author\\B1")
    assert by_path is not None and by_path["title"] == "B1"


def test_audiobook_files_and_update_duration(tmp_path):
    db_path = tmp_path / "test.db"
    init_database(db_path)
    db = DatabaseManager(db_path)
    book_id = _seed_book(db_path)
    with closing(sqlite3.connect(db_path)) as conn:
        conn.execute(
            "INSERT INTO audiobook_files (audiobook_id, file_path, file_name, track_number, duration) "
            "VALUES (?, ?, ?, 1, 0.0)",
            (book_id, "Author\\Book1\\01.mp3", "01.mp3"),
        )
        conn.commit()

    files = db.get_audiobook_files(book_id)
    assert len(files) == 1
    db.update_file_duration(book_id, "Author\\Book1\\01.mp3", 123.4)
    files_after = db.get_audiobook_files(book_id)
    assert any(123.4 in row for row in files_after)


def test_save_progress_update_timestamp_contract(tmp_path):
    db_path = tmp_path / "test.db"
    init_database(db_path)
    db = DatabaseManager(db_path)
    book_id = _seed_book(db_path)
    with closing(sqlite3.connect(db_path)) as conn:
        conn.execute("UPDATE audiobooks SET last_updated = '2020-01-01 00:00:00' WHERE id = ?", (book_id,))
        conn.commit()

    # Switching books: update_timestamp=False must preserve last_updated
    db.save_progress(book_id, 0, 42.0, 1.2, 42.0, 10, update_timestamp=False)
    with closing(sqlite3.connect(db_path)) as conn:
        row = conn.execute(
            "SELECT current_position, progress_percent, is_started, last_updated FROM audiobooks WHERE id = ?",
            (book_id,),
        ).fetchone()
    assert row[0] == pytest.approx(42.0)
    assert row[1] == 10
    assert row[2] == 1
    assert row[3] == "2020-01-01 00:00:00"

    # Pausing/stopping: update_timestamp=True must update last_updated
    db.save_progress(book_id, 0, 50.0, 1.2, 50.0, 15, update_timestamp=True)
    with closing(sqlite3.connect(db_path)) as conn:
        ts_after = conn.execute("SELECT last_updated FROM audiobooks WHERE id = ?", (book_id,)).fetchone()[0]
    assert ts_after != "2020-01-01 00:00:00"


def test_audiobook_status_transitions(tmp_path):
    db_path = tmp_path / "test.db"
    init_database(db_path)
    db = DatabaseManager(db_path)
    book_id = _seed_book(db_path, duration=300.0)

    db.mark_audiobook_started(book_id)
    with closing(sqlite3.connect(db_path)) as conn:
        s1 = conn.execute("SELECT is_started, is_completed FROM audiobooks WHERE id = ?", (book_id,)).fetchone()
    assert s1 == (1, 0)

    db.mark_audiobook_completed(book_id, 300.0)
    with closing(sqlite3.connect(db_path)) as conn:
        s2 = conn.execute("SELECT is_started, is_completed, progress_percent FROM audiobooks WHERE id = ?", (book_id,)).fetchone()
    assert s2 == (1, 1, 100)

    db.reset_audiobook_status(book_id)
    with closing(sqlite3.connect(db_path)) as conn:
        s3 = conn.execute("SELECT is_started, is_completed, progress_percent, current_position FROM audiobooks WHERE id = ?", (book_id,)).fetchone()
    assert s3 == (0, 0, 0, 0.0)


def test_toggle_favorite(tmp_path):
    db_path = tmp_path / "test.db"
    init_database(db_path)
    db = DatabaseManager(db_path)
    book_id = _seed_book(db_path)
    assert db.toggle_favorite(book_id) is True
    assert db.toggle_favorite(book_id) is False


def test_tags_crud_and_m2m(tmp_path):
    db_path = tmp_path / "test.db"
    init_database(db_path)
    db = DatabaseManager(db_path)
    book_id = _seed_book(db_path)
    tag_id = db.create_tag("Sci-Fi", "#112233")
    assert tag_id is not None

    db.update_tag(tag_id, "Science Fiction", "#445566")
    all_tags = db.get_all_tags()
    assert any(t["name"] == "Science Fiction" and t["color"] == "#445566" for t in all_tags)

    db.add_tag_to_audiobook(book_id, tag_id)
    book_tags = db.get_tags_for_audiobook(book_id)
    assert len(book_tags) == 1 and book_tags[0]["id"] == tag_id
    all_map = db.get_all_audiobook_tags()
    assert book_id in all_map

    db.remove_tag_from_audiobook(book_id, tag_id)
    assert db.get_tags_for_audiobook(book_id) == []

    db.add_tag_to_audiobook(book_id, tag_id)
    db.remove_all_tags_from_audiobook(book_id)
    assert db.get_tags_for_audiobook(book_id) == []

    db.delete_tag(tag_id)
    assert db.get_all_tags() == []


def test_bookmarks_crud(tmp_path):
    db_path = tmp_path / "test.db"
    init_database(db_path)
    db = DatabaseManager(db_path)
    book_id = _seed_book(db_path)
    bm_id = db.add_bookmark(book_id, "01.mp3", 99.5, "Chapter 2", "Interesting")
    assert bm_id is not None
    bms = db.get_bookmarks(book_id)
    assert len(bms) == 1 and bms[0]["title"] == "Chapter 2"

    db.update_bookmark(bm_id, "Chapter 2 Updated", "Edited")
    bms2 = db.get_bookmarks(book_id)
    assert bms2[0]["title"] == "Chapter 2 Updated"

    db.delete_bookmark(bm_id)
    assert db.get_bookmarks(book_id) == []


def test_audiobook_covers_selection(tmp_path):
    db_path = tmp_path / "test.db"
    init_database(db_path)
    db = DatabaseManager(db_path)
    book_id = _seed_book(db_path)
    with closing(sqlite3.connect(db_path)) as conn:
        conn.execute(
            "INSERT INTO audiobook_covers (audiobook_id, original_path, cached_path, is_selected, source_type) "
            "VALUES (?, 'a.jpg', 'c1.jpg', 1, 'folder')",
            (book_id,),
        )
        c1 = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        conn.execute(
            "INSERT INTO audiobook_covers (audiobook_id, original_path, cached_path, is_selected, source_type) "
            "VALUES (?, 'b.jpg', 'c2.jpg', 0, 'custom')",
            (book_id,),
        )
        c2 = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        conn.commit()

    covers = db.get_audiobook_covers(book_id)
    assert len(covers) == 2
    db.set_selected_audiobook_cover(book_id, c2)
    covers_after = {c["id"]: c["is_selected"] for c in db.get_audiobook_covers(book_id)}
    assert covers_after[c1] == 0 and covers_after[c2] == 1


def test_listening_sessions_and_stats(tmp_path):
    from datetime import datetime
    db_path = tmp_path / "test.db"
    init_database(db_path)
    db = DatabaseManager(db_path)
    book_id = _seed_book(db_path)
    start = datetime(2026, 11, 20, 10, 0, 0)
    end = datetime(2026, 11, 20, 10, 10, 0)

    sid = db.create_listening_session(book_id, start, 1.2)
    assert sid is not None
    db.update_listening_session(sid, 120.0, 1.2)
    db.close_listening_session(sid, end)

    daily = db.get_daily_stats(audiobook_id=book_id)
    assert len(daily) >= 1 and daily[0]["total_seconds"] == pytest.approx(120.0)
    years = db.get_available_listening_years()
    assert 2026 in years
    heatmap = db.get_heatmap_data(365, year=2026)
    assert heatmap.get("2026-11-20", 0) >= 120.0


def test_metadata_get_and_update(tmp_path):
    db_path = tmp_path / "test.db"
    init_database(db_path)
    db = DatabaseManager(db_path)
    book_id = _seed_book(db_path)
    db.update_audiobook_metadata(book_id, "New Author", "New Title", "New Narrator", "2024", "Fantasy", "Desc")
    meta = db.get_audiobook_metadata(book_id)
    assert meta is not None
    assert meta["author"] == "New Author"
    assert meta["title"] == "New Title"
    assert meta["narrator"] == "New Narrator"


def test_delete_folder_recursive(tmp_path):
    import os
    db_path = tmp_path / "test.db"
    init_database(db_path)
    db = DatabaseManager(db_path)
    p1 = os.path.join("Author", "Book1")
    p2 = os.path.join("Other", "Book2")
    _seed_book(db_path, path="Author", name="Author", is_folder=1)
    _seed_book(db_path, path=p1, name="Book1", is_folder=0)
    _seed_book(db_path, path=p2, name="Book2", is_folder=0)

    db.delete_folder("Author")
    assert db.get_audiobook_by_path(p1) is None
    assert db.get_audiobook_by_path(p2) is not None


def test_relocate_root_and_delete_by_root(tmp_path):
    import os
    db_path = tmp_path / "test.db"
    init_database(db_path)
    db = DatabaseManager(db_path)
    old_lib = str(tmp_path / "OldLib")
    keep_lib = str(tmp_path / "KeepLib")
    new_lib = str(tmp_path / "NewLib")
    b1 = os.path.join("A", "B1")
    b2 = os.path.join("A", "B2")
    _seed_book(db_path, path=b1, name="B1", is_folder=0, root_path=old_lib)
    _seed_book(db_path, path=b2, name="B2", is_folder=0, root_path=keep_lib)

    moved = db.relocate_root(old_lib, new_lib)
    assert moved == 1
    assert new_lib in db.get_all_roots()

    db.delete_audiobooks_by_root(new_lib)
    assert db.get_audiobook_by_path(b1) is None
    assert db.get_audiobook_by_path(b2) is not None


def test_load_audiobooks_from_db_filters(tmp_path):
    db_path = tmp_path / "test.db"
    init_database(db_path)
    db = DatabaseManager(db_path)
    b1 = _seed_book(db_path, path="A\\New", name="New", is_folder=0)
    b2 = _seed_book(db_path, path="A\\Prog", name="Prog", is_folder=0)
    b3 = _seed_book(db_path, path="A\\Done", name="Done", is_folder=0)
    db.mark_audiobook_started(b2)
    db.mark_audiobook_completed(b3, 600.0)
    db.toggle_favorite(b1)

    assert sum(len(v) for v in db.load_audiobooks_from_db("all").values()) == 3
    assert sum(len(v) for v in db.load_audiobooks_from_db("in_progress").values()) == 1
    assert sum(len(v) for v in db.load_audiobooks_from_db("completed").values()) == 1
    assert sum(len(v) for v in db.load_audiobooks_from_db("favorites").values()) == 1


def test_schema_migration_on_legacy_db(tmp_path):
    legacy_db = tmp_path / "legacy.db"
    with closing(sqlite3.connect(legacy_db)) as conn:
        conn.execute(
            """
            CREATE TABLE audiobooks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                path TEXT UNIQUE NOT NULL,
                name TEXT NOT NULL,
                is_folder BOOLEAN NOT NULL DEFAULT 1,
                parent_path TEXT,
                duration REAL DEFAULT 0,
                current_file_index INTEGER DEFAULT 0,
                current_position REAL DEFAULT 0,
                playback_speed REAL DEFAULT 1.0,
                listened_duration REAL DEFAULT 0,
                progress_percent INTEGER DEFAULT 0,
                is_started BOOLEAN DEFAULT 0,
                is_completed BOOLEAN DEFAULT 0,
                last_updated TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.execute("INSERT INTO audiobooks (path, name) VALUES ('A\\Legacy', 'Legacy')")
        conn.commit()

    init_database(legacy_db)
    with closing(sqlite3.connect(legacy_db)) as conn:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(audiobooks)").fetchall()}
    assert "is_favorite" in cols
    assert "root_path" in cols
    assert "cached_cover_path" in cols


def test_dictionary_and_translation_cache(tmp_path):
    db_path = tmp_path / "test.db"
    init_database(db_path)
    db = DatabaseManager(db_path)
    assert db.add_to_dictionary("hello", "привет") is True
    assert db.is_in_dictionary("hello") is True
    assert db.remove_from_dictionary("hello") is True
    assert db.is_in_dictionary("hello") is False

    db.save_cached_translation("world", "ru", {"translation": "мир"}, provider="google")
    cached = db.get_cached_translation("world", "ru", provider="google")
    assert cached is not None and cached["translation"] == "мир"


def test_recover_crashed_sessions(tmp_path):
    from datetime import datetime
    db_path = tmp_path / "test.db"
    init_database(db_path)
    db = DatabaseManager(db_path)
    book_id = _seed_book(db_path)
    sid = db.create_listening_session(book_id, datetime(2026, 11, 20, 12, 0, 0), 1.0)
    db.update_listening_session(sid, 45.0, 1.0)
    db.recover_crashed_sessions()
    with closing(sqlite3.connect(db_path)) as conn:
        active = conn.execute("SELECT is_active FROM listening_sessions WHERE id = ?", (sid,)).fetchone()[0]
    assert active == 0


def test_speed_and_id3_state_and_folder_flags(tmp_path):
    db_path = tmp_path / "test.db"
    init_database(db_path)
    db = DatabaseManager(db_path)
    book_id = _seed_book(db_path, path="Folder\\Book", name="Book", is_folder=1)
    db.update_audiobook_speed(book_id, 1.75)
    db.update_audiobook_id3_state(book_id, True)
    db.update_folder_expanded_state("Folder\\Book", True)
    db.set_folder_merged("Folder\\Book", True)

    with closing(sqlite3.connect(db_path)) as conn:
        row = conn.execute(
            "SELECT playback_speed, use_id3_tags, is_expanded, is_merged FROM audiobooks WHERE id = ?",
            (book_id,),
        ).fetchone()
    assert row[0] == pytest.approx(1.75)
    assert row[1] == 1
    assert row[2] == 1
    assert row[3] == 1

