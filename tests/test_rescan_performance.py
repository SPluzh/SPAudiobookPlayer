"""Regression coverage for repeat scans and their cached file attributes."""
import hashlib
from contextlib import closing
import os
import sqlite3
import wave
from pathlib import Path
from unittest.mock import Mock

import pytest
from PyQt6.QtGui import QColor, QImage


def make_audio(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as audio:
        audio.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
        audio.writeframes(bytes([value, 0]) * 8000)


def database_snapshot(db_path):
    with closing(sqlite3.connect(db_path)) as conn, conn:
        return {
            table: conn.execute(f"SELECT * FROM {table} ORDER BY id").fetchall()
            for table in ("audiobooks", "audiobook_files", "bookmarks", "audiobook_covers")
        }


def test_cover_lookups_reuse_listed_images(mock_scanner, temp_dir, monkeypatch):
    from scanner import DirectoryFiles

    folder = temp_dir / "Book"
    folder.mkdir()
    priority = folder / ("COVER.PNG" if os.name == "nt" else "cover.png")
    fallback = folder / "a.png"
    for path in (priority, fallback):
        image = QImage(32, 32, QImage.Format.Format_RGB32)
        image.fill(QColor("red"))
        assert image.save(str(path))

    listing = DirectoryFiles()
    listing.images = [fallback, priority]
    expected = str(folder / "cover.png")
    assert mock_scanner._find_cover_file_only(folder) == expected

    original_is_file = Path.is_file
    original_exists = Path.exists
    checked = []

    def track_is_file(path):
        if path == folder or path.parent == folder:
            checked.append(("is_file", path))
        return original_is_file(path)

    def track_exists(path):
        if path == folder or path.parent == folder:
            checked.append(("exists", path))
        return original_exists(path)

    monkeypatch.setattr(Path, "is_file", track_is_file)
    monkeypatch.setattr(Path, "exists", track_exists)
    assert mock_scanner._find_cover_file_only(folder, listing.images) == expected
    assert checked == []
    original, cached = mock_scanner._find_cover(folder, "Book", listing=listing)
    assert original == expected
    assert cached
    assert checked == [("exists", Path(expected))]

    checked.clear()
    mock_scanner.cover_names = ["missing.jpg"]
    assert mock_scanner._find_cover_file_only(folder, listing.images) == str(fallback)
    assert mock_scanner._find_cover_file_only(folder, []) is None
    assert checked == []
    original, cached = mock_scanner._find_cover(folder, "Fallback", listing=listing)
    assert original == str(fallback)
    assert cached
    assert checked == [("exists", fallback)]


def test_unchanged_playlist_reuses_parent_cover_listing(mock_scanner, temp_dir, monkeypatch):
    root = temp_dir / "Library"
    parent = root / "Series"
    folder = parent / "Book"
    make_audio(folder / "track.wav", 1)
    (folder / "playlist.m3u").write_text("track.wav\n", encoding="utf-8")
    cover = parent / "cover.png"
    image = QImage(32, 32, QImage.Format.Format_RGB32)
    image.fill(QColor("red"))
    assert image.save(str(cover))
    mock_scanner.inherit_parent_cover = True
    mock_scanner.scan_directory(root)
    before = database_snapshot(mock_scanner.db_file)

    checks = []
    original_is_file = Path.is_file
    original_exists = Path.exists

    def track_is_file(path):
        if path.parent == parent and path.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"):
            checks.append(path)
        return original_is_file(path)

    def track_exists(path):
        if path.parent == parent and path.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"):
            checks.append(path)
        return original_exists(path)

    monkeypatch.setattr(Path, "is_file", track_is_file)
    monkeypatch.setattr(Path, "exists", track_exists)
    mock_scanner.scan_directory(root)
    assert mock_scanner._skipped_books == 1
    assert checks == []
    assert database_snapshot(mock_scanner.db_file) == before


def test_unchanged_books_reuse_hashes_and_directory_listing(mock_scanner, temp_dir, monkeypatch):
    root = temp_dir / "library"
    folder = root / "Folder book"
    make_audio(folder / "z.wav", 1)
    make_audio(folder / "A.wav", 2)
    make_audio(root / "standalone.wav", 3)
    playlist_dir = root / "Playlist book"
    make_audio(playlist_dir / "episode.wav", 4)
    (playlist_dir / "playlist.m3u8").write_text("episode.wav\n", encoding="utf-8")
    (root / "collection.m3u").write_text("standalone.wav\n", encoding="utf-8")
    (folder / "description.txt").write_text("Priority description", encoding="utf-8")
    (folder / "about.txt").write_text("Other description", encoding="utf-8")
    for name, color in [("cover.png", "red"), ("alternate.png", "blue")]:
        image = QImage(32, 32, QImage.Format.Format_RGB32)
        image.fill(QColor(color))
        assert image.save(str(folder / name))

    mock_scanner.scan_directory(root)
    mock_scanner.scan_directory(root)
    with closing(sqlite3.connect(mock_scanner.db_file)) as conn, conn:
        book_id = conn.execute("SELECT id FROM audiobooks WHERE path = ?", (folder.name,)).fetchone()[0]
        alt_cover = conn.execute(
            "SELECT original_path, cached_path FROM audiobook_covers WHERE audiobook_id=? AND original_path=?",
            (book_id, str(folder / "alternate.png")),
        ).fetchone()
        conn.execute(
            "UPDATE audiobook_covers SET is_selected=(original_path=?) WHERE audiobook_id=?",
            (alt_cover[0], book_id),
        )
        conn.execute(
            """UPDATE audiobooks SET title='Manual title', current_position=0.5,
            progress_percent=25, listened_duration=0.5, last_updated='2020-01-01',
            cover_path=?, cached_cover_path=? WHERE id=?""",
            (*alt_cover, book_id),
        )
        conn.execute(
            "INSERT INTO bookmarks(audiobook_id,file_name,time_position,title) VALUES (?, ?, ?, ?)",
            (book_id, "A.wav", 0.5, "Bookmark"),
        )
        files = conn.execute(
            "SELECT file_name FROM audiobook_files WHERE audiobook_id=? ORDER BY track_number",
            (book_id,),
        ).fetchall()
        assert files == [("A.wav",), ("z.wav",)]
    before = database_snapshot(mock_scanner.db_file)

    scans = []
    real_scandir = os.scandir
    def scandir(path):
        if isinstance(path, (str, os.PathLike)):
            scans.append(Path(path))
        return real_scandir(path)
    monkeypatch.setattr(os, "scandir", scandir)
    content_hash = Mock(wraps=mock_scanner._get_content_hash)
    monkeypatch.setattr(mock_scanner, "_get_content_hash", content_hash)
    monkeypatch.setattr(mock_scanner, "_extract_metadata", Mock(side_effect=AssertionError("Unexpected metadata extraction")))

    mock_scanner.scan_directory(root, verbose=True)

    assert mock_scanner._skipped_books == 4
    content_hash.assert_not_called()
    assert scans.count(folder) == 1
    assert scans.count(playlist_dir) == 1
    assert scans.count(root) == 1
    assert database_snapshot(mock_scanner.db_file) == before


@pytest.mark.parametrize("kind", ["folder", "standalone", "playlist"])
def test_changed_missing_hash_and_forced_scans(mock_scanner, temp_dir, monkeypatch, kind):
    root = temp_dir / "library"
    if kind == "folder":
        target = root / "Book" / "first.wav"
    else:
        target = root / "first.wav"
    make_audio(target, 1)
    hash_target = target
    if kind == "playlist":
        hash_target = root / "book.m3u"
        hash_target.write_text("first.wav\n", encoding="utf-8")
        book_path = "book.m3u"
    elif kind == "folder":
        book_path = "Book"
    else:
        book_path = "first.wav"
    mock_scanner.scan_directory(root)
    original = mock_scanner._get_content_hash
    content_hash = Mock(wraps=original)
    monkeypatch.setattr(mock_scanner, "_get_content_hash", content_hash)
    with closing(sqlite3.connect(mock_scanner.db_file)) as conn, conn:
        conn.execute("UPDATE audiobooks SET content_hash='' WHERE path=?", (book_path,))
    mock_scanner.scan_directory(root)
    content_hash.assert_called_once_with(hash_target)
    content_hash.reset_mock()
    if kind == "playlist":
        hash_target.write_text("#EXTM3U\nfirst.wav\n", encoding="utf-8")
    else:
        with target.open("ab") as audio:
            audio.write(b"\x00\x00")
    mock_scanner.scan_directory(root)
    content_hash.assert_called_once_with(hash_target)
    content_hash.reset_mock()
    if kind == "folder":
        description = target.parent / "description.txt"
        description.write_text("New description", encoding="utf-8")
        mock_scanner.scan_directory(root)
        content_hash.assert_called_once_with(hash_target)
        content_hash.reset_mock()
        description.write_text("Updated description, longer text", encoding="utf-8")
        mock_scanner.scan_directory(root)
        content_hash.assert_called_once_with(hash_target)
        content_hash.reset_mock()
        with closing(sqlite3.connect(mock_scanner.db_file)) as conn:
            assert conn.execute(
                "SELECT description FROM audiobooks WHERE path=?", (book_path,)
            ).fetchone() == ("Updated description, longer text",)
    mock_scanner.scan_directory(root, force_rescan=True, clear_covers_cache=False)
    assert hash_target in [call.args[0] for call in content_hash.call_args_list]


def test_state_hash_compatible_and_incomplete_attributes_not_valid(mock_scanner, temp_dir):
    audio = temp_dir / "01.wav"
    make_audio(audio, 1)
    cover = temp_dir / "cover.png"
    cover.write_bytes(b"cover")
    description = temp_dir / "description.txt"
    description.write_text("Description", encoding="utf-8")

    def record(kind, path):
        stat = path.stat()
        return f"{kind}|{path.name}|{stat.st_size}|{stat.st_mtime}"

    expected = hashlib.md5("\n".join(sorted([
        record("AUDIO", audio), record("COVER", cover), record("DESC", description), "LANG|en",
    ])).encode("utf-8")).hexdigest()
    audio_stat = audio.stat()
    attributes = {audio: (audio_stat.st_size, audio_stat.st_mtime)}
    assert mock_scanner._calculate_state_hash([audio], [cover], description, "en", attributes) == expected
    assert mock_scanner._calculate_state_hash([audio], attributes={audio: None}) == ""
    cover.unlink()
    assert mock_scanner._calculate_state_hash([audio], [cover], description, "en", attributes) == ""


def test_merged_book_scans_subdirectories_once(mock_scanner, temp_dir, monkeypatch):
    root = temp_dir / "library"
    merged = root / "Merged"
    make_audio(merged / "B" / "chapter.wav", 1)
    make_audio(merged / "a" / "track.wav", 2)
    mock_scanner.scan_directory(root)
    with closing(sqlite3.connect(mock_scanner.db_file)) as conn, conn:
        conn.execute("UPDATE audiobooks SET is_merged=1, is_folder=0 WHERE path=?", (merged.name,))
    mock_scanner.scan_directory(root)
    scans = []
    real_scandir = os.scandir
    def scandir(path):
        if isinstance(path, (str, os.PathLike)):
            scans.append(Path(path))
        return real_scandir(path)
    monkeypatch.setattr(os, "scandir", scandir)
    mock_scanner.scan_directory(root)
    assert scans.count(merged) == 1
    assert scans.count(merged / "B") == 1
    assert scans.count(merged / "a") == 1
    with closing(sqlite3.connect(mock_scanner.db_file)) as conn, conn:
        files = conn.execute(
            """SELECT f.file_name FROM audiobook_files f JOIN audiobooks b ON b.id=f.audiobook_id
            WHERE b.path=? ORDER BY f.track_number""", (merged.name,)
        ).fetchall()
    assert set(files) == {("track.wav",), ("chapter.wav",)}

def test_empty_playlist_state_hash_is_never_skipped(mock_scanner, temp_dir, monkeypatch):
    root = temp_dir / "library"
    make_audio(root / "audio.wav", 1)
    playlist = root / "playlist.m3u"
    playlist.write_text("audio.wav\n", encoding="utf-8")
    mock_scanner.scan_directory(root)
    with closing(sqlite3.connect(mock_scanner.db_file)) as conn, conn:
        conn.execute("UPDATE audiobooks SET state_hash='' WHERE path=?", (playlist.name,))

    real_attributes = mock_scanner._file_attributes
    def unavailable(path, attributes=None):
        if path == playlist:
            raise PermissionError(path)
        return real_attributes(path, attributes)
    monkeypatch.setattr(mock_scanner, "_file_attributes", unavailable)
    content_hash = Mock(wraps=mock_scanner._get_content_hash)
    monkeypatch.setattr(mock_scanner, "_get_content_hash", content_hash)
    mock_scanner.scan_directory(root)
    content_hash.assert_called_once_with(playlist)


def test_cue_subfolder_rename_move_and_root_reconnect(mock_scanner, temp_dir):
    root = temp_dir / "library"
    folder = root / "Book"
    make_audio(folder / "recording.wav", 1)
    (folder / "chapters.cue").write_text(
        'TRACK 01 AUDIO\nTITLE "Opening"\nINDEX 01 00:00:00\n'
        'TRACK 02 AUDIO\nTITLE "Ending"\nINDEX 01 00:00:37\n', encoding="utf-8",
    )
    mock_scanner.scan_directory(root, subfolder_path=folder)
    with closing(sqlite3.connect(mock_scanner.db_file)) as conn, conn:
        book_id = conn.execute("SELECT id FROM audiobooks WHERE path=?", (folder.name,)).fetchone()[0]
        files = conn.execute(
            "SELECT tag_title FROM audiobook_files WHERE audiobook_id=? ORDER BY track_number",
            (book_id,),
        ).fetchall()
        assert files == [("Opening",), ("Ending",)]
        conn.execute("UPDATE audiobooks SET current_position=0.25, progress_percent=25 WHERE id=?", (book_id,))

    destination = root / "Collection" / "Renamed"
    destination.parent.mkdir()
    folder.rename(destination)
    make_audio(root / "New" / "audio.wav", 2)
    mock_scanner.scan_directory(root)

    with closing(sqlite3.connect(mock_scanner.db_file)) as conn, conn:
        row = conn.execute("SELECT path,current_position,progress_percent FROM audiobooks WHERE id=?", (book_id,)).fetchone()
        assert row == (str(destination.relative_to(root)), 0.25, 25)
        assert conn.execute("SELECT count(*) FROM audiobooks WHERE is_folder=0 AND is_available=1").fetchone()[0] == 2

    disconnected = temp_dir / "disconnected"
    root.rename(disconnected)
    mock_scanner.scan_directory(root)
    with closing(sqlite3.connect(mock_scanner.db_file)) as conn, conn:
        assert conn.execute("SELECT count(*) FROM audiobooks WHERE is_available=1").fetchone()[0] == 0
    disconnected.rename(root)
    (root / "New" / "audio.wav").unlink()
    mock_scanner.scan_directory(root)
    with closing(sqlite3.connect(mock_scanner.db_file)) as conn, conn:
        assert conn.execute("SELECT is_available FROM audiobooks WHERE id=?", (book_id,)).fetchone() == (1,)
        assert conn.execute("SELECT is_available FROM audiobooks WHERE path='New'").fetchone() == (0,)


def test_unreadable_subdirectory_does_not_abort_other_books(mock_scanner, temp_dir, monkeypatch):
    root = temp_dir / "library"
    inaccessible = root / "inaccessible"
    make_audio(inaccessible / "audio.wav", 1)
    make_audio(root / "Accessible" / "audio.wav", 2)
    mock_scanner.scan_directory(root)
    real_scandir = os.scandir
    def scandir(path):
        if Path(path) == inaccessible:
            raise PermissionError(path)
        return real_scandir(path)
    with monkeypatch.context() as patch:
        patch.setattr(os, "scandir", scandir)
        mock_scanner.scan_directory(root)
    with closing(sqlite3.connect(mock_scanner.db_file)) as conn, conn:
        books = dict(conn.execute("SELECT path,is_available FROM audiobooks WHERE is_folder=0"))
        assert books == {"Accessible": 1, "inaccessible": 0}


def test_missing_sizes_are_backfilled_without_content_reads(mock_scanner, temp_dir, monkeypatch):
    root = temp_dir / "library"
    folder_audio = root / "Folder" / "first.wav"
    standalone = root / "standalone.wav"
    make_audio(folder_audio, 1)
    make_audio(standalone, 2)
    mock_scanner.scan_directory(root)
    with closing(sqlite3.connect(mock_scanner.db_file)) as conn, conn:
        conn.execute("UPDATE audiobooks SET total_size=0 WHERE is_folder=0")
    content_hash = Mock(side_effect=AssertionError("Content hashing must be skipped"))
    monkeypatch.setattr(mock_scanner, "_get_content_hash", content_hash)
    mock_scanner.scan_directory(root)
    content_hash.assert_not_called()
    with closing(sqlite3.connect(mock_scanner.db_file)) as conn:
        sizes = dict(conn.execute("SELECT path,total_size FROM audiobooks WHERE is_folder=0"))
        assert sizes == {"Folder": folder_audio.stat().st_size, "standalone.wav": standalone.stat().st_size}
