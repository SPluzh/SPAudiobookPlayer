import pytest
import sqlite3
from pathlib import Path
# pyrefly: ignore [missing-import]
from scanner import AudiobookScanner

def _create_test_schema(conn):
    """Create minimal database schema for M3U tests"""
    c = conn.cursor()
    c.executescript("""
        CREATE TABLE audiobooks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            path TEXT UNIQUE,
            parent_path TEXT DEFAULT '',
            name TEXT, author TEXT, title TEXT, narrator TEXT,
            language TEXT,
            year_written TEXT,
            year_recorded TEXT,
            content_hash TEXT,
            root_path TEXT,
            file_count INTEGER DEFAULT 0,
            duration REAL DEFAULT 0,
            is_folder INTEGER DEFAULT 0,
            is_playlist INTEGER DEFAULT 0,
            playlist_path TEXT,
            cover_path TEXT, cached_cover_path TEXT,
            state_hash TEXT,
            listened_duration REAL DEFAULT 0,
            progress_percent REAL DEFAULT 0,
            current_file_index INTEGER DEFAULT 0,
            current_position REAL DEFAULT 0,
            playback_speed REAL DEFAULT 1.0,
            is_started INTEGER DEFAULT 0,
            is_completed INTEGER DEFAULT 0,
            is_available INTEGER DEFAULT 1,
            codec TEXT,
            bitrate_min INTEGER,
            bitrate_max INTEGER,
            bitrate_mode TEXT,
            container TEXT,
            total_size INTEGER DEFAULT 0,
            time_added TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE audiobook_files (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            audiobook_id INTEGER,
            file_path TEXT,
            file_name TEXT,
            track_number INTEGER,
            duration REAL DEFAULT 0,
            start_offset REAL DEFAULT 0,
            tag_title TEXT, tag_artist TEXT, tag_album TEXT,
            tag_genre TEXT, tag_comment TEXT,
            is_url INTEGER DEFAULT 0,
            srt_path TEXT
        );
        CREATE TABLE audiobook_covers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            audiobook_id INTEGER,
            original_path TEXT,
            cached_path TEXT,
            is_selected INTEGER DEFAULT 0,
            source_type TEXT
        );
    """)
    conn.commit()

def test_parse_m3u_local_files(mock_scanner, temp_dir):
    """parse_m3u_file correctly extracts local tracks"""
    # Create mock mp3 file
    mp3 = temp_dir / "01.mp3"
    mp3.write_bytes(b"\xFF\xFB" + b"\x00" * 100)
    
    m3u = temp_dir / "playlist.m3u"
    m3u.write_text(
        "#EXTM3U\n"
        "#EXTINF:99,Track 1\n"
        "01.mp3\n",
        encoding="utf-8"
    )
    
    entries = mock_scanner._parse_m3u_file(m3u)
    
    assert len(entries) == 1
    assert entries[0]['is_url'] is False
    assert entries[0]['title'] == "Track 1"
    assert entries[0]['duration'] == 99
    assert Path(entries[0]['path']).exists()

def test_parse_m3u_url_entries(mock_scanner, temp_dir):
    """parse_m3u_file correctly parses URL entries"""
    m3u = temp_dir / "stream.m3u"
    m3u.write_text(
        "#EXTM3U\n"
        "#EXTINF:3600,Radio Stream\n"
        "https://example.com/stream.mp3\n"
        "#EXTINF:-1,Live\n"
        "http://example.com/live\n",
        encoding="utf-8"
    )
    
    entries = mock_scanner._parse_m3u_file(m3u)
    
    assert len(entries) == 2
    assert all(e['is_url'] for e in entries)
    assert entries[0]['duration'] == 3600
    assert entries[1]['duration'] == 0

def test_parse_m3u_cp1251_encoding(mock_scanner, temp_dir):
    """parse_m3u_file correctly parses CP1251 encoded files"""
    mp3 = temp_dir / "трек.mp3"
    mp3.write_bytes(b"\xFF\xFB" + b"\x00" * 100)
    
    content = "#EXTM3U\n#EXTINF:100,Кириллика\nтрек.mp3\n"
    m3u = temp_dir / "playlist.m3u"
    m3u.write_bytes(content.encode("cp1251"))
    
    entries = mock_scanner._parse_m3u_file(m3u)
    
    assert len(entries) == 1
    assert entries[0]['title'] == "Кириллика"

def test_save_playlist_as_book_single(mock_scanner, temp_dir):
    """Saving a single playlist within a directory configures a playlist audiobook correctly"""
    book_dir = temp_dir / "Author - Book [Narrator]"
    book_dir.mkdir()
    mp3 = book_dir / "01.mp3"
    mp3.write_bytes(b"\xFF\xFB" + b"\x00" * 2000)
    m3u = book_dir / "playlist.m3u"
    m3u.write_text("#EXTM3U\n#EXTINF:10,Track\n01.mp3\n", encoding="utf-8")
    
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    _create_test_schema(conn)
    
    mock_scanner._save_playlist_as_book(
        m3u_path=m3u,
        book_path="Author - Book [Narrator]",
        parent_path="",
        name="Author - Book [Narrator]",
        root=temp_dir,
        conn=conn
    )
    conn.commit()
    
    c = conn.cursor()
    c.execute("SELECT * FROM audiobooks WHERE is_playlist = 1")
    row = c.fetchone()
    
    assert row is not None
    assert row['path'] == "Author - Book [Narrator]"
    assert row['is_playlist'] == 1
    assert row['playlist_path'] == str(Path("Author - Book [Narrator]/playlist.m3u"))
    assert row['file_count'] == 1
    assert row['author'] == "Author"
    assert row['narrator'] == "Narrator"
    
    c.execute("SELECT * FROM audiobook_files WHERE audiobook_id = ?", (row['id'],))
    files = c.fetchall()
    assert len(files) == 1
    assert files[0]['is_url'] == 0
    assert files[0]['track_number'] == 1
    conn.close()

def test_save_playlist_idempotent(mock_scanner, temp_dir):
    """Subsequent scanning runs do not duplicate rows or increment addition dates"""
    book_dir = temp_dir / "Book"
    book_dir.mkdir()
    mp3 = book_dir / "01.mp3"
    mp3.write_bytes(b"\xFF\xFB" + b"\x00" * 2000)
    m3u = book_dir / "book.m3u"
    m3u.write_text("#EXTM3U\n01.mp3\n", encoding="utf-8")
    
    conn = sqlite3.connect(":memory:")
    _create_test_schema(conn)
    
    kwargs = dict(m3u_path=m3u, book_path="Book", parent_path="",
                  name="Book", root=temp_dir, conn=conn)
    
    mock_scanner._save_playlist_as_book(**kwargs)
    conn.commit()
    mock_scanner._save_playlist_as_book(**kwargs)
    conn.commit()
    
    c = conn.cursor()
    c.execute("SELECT COUNT(*) FROM audiobooks WHERE is_playlist = 1")
    assert c.fetchone()[0] == 1
    conn.close()

def test_process_playlist_multiple_m3u(mock_scanner, temp_dir):
    """Multiple M3U files in a single folder result in multiple independent audiobook instances"""
    folder = temp_dir / "Collection"
    folder.mkdir()
    mp3 = folder / "01.mp3"
    mp3.write_bytes(b"\xFF\xFB" + b"\x00" * 2000)
    
    for name in ["Book1", "Book2"]:
        m3u = folder / f"{name}.m3u"
        m3u.write_text("#EXTM3U\n01.mp3\n", encoding="utf-8")
    
    conn = sqlite3.connect(":memory:")
    _create_test_schema(conn)
    
    m3u_files = sorted(folder.glob("*.m3u"))
    mock_scanner._process_playlist_in_folder(
        folder=folder, root=temp_dir,
        m3u_files=m3u_files, conn=conn,
        save_folder_callback=lambda p: None
    )
    conn.commit()
    
    c = conn.cursor()
    c.execute("SELECT path, parent_path FROM audiobooks WHERE is_playlist = 1 ORDER BY path")
    rows = c.fetchall()
    
    assert len(rows) == 2
    for row in rows:
        assert row[0].endswith(".m3u")
        assert "Collection" in row[1]
    conn.close()

def test_process_playlist_single_non_generic_with_subdirs(mock_scanner, temp_dir, monkeypatch):
    """A single non-generic M3U file in a directory with subdirectories is processed under its file path"""
    monkeypatch.setattr(
        mock_scanner,
        "_get_url_duration_fast",
        lambda url: {"duration": 120.0, "size": 1000000, "bitrate": 128000, "codec": "mp3", "container": "mp3", "is_vbr": False},
    )
    folder = temp_dir / "Category"
    folder.mkdir()
    
    # Subdirectory
    sub = folder / "Subfolder"
    sub.mkdir()
    
    m3u = folder / "specific_book.m3u"
    m3u.write_text("#EXTM3U\nhttps://example.com/stream.mp3\n", encoding="utf-8")
    
    conn = sqlite3.connect(":memory:")
    _create_test_schema(conn)
    
    m3u_files = [m3u]
    mock_scanner._process_playlist_in_folder(
        folder=folder, root=temp_dir,
        m3u_files=m3u_files, conn=conn,
        save_folder_callback=lambda p: None
    )
    conn.commit()
    
    c = conn.cursor()
    c.execute("SELECT path, name, is_playlist FROM audiobooks")
    rows = c.fetchall()
    
    assert len(rows) == 1
    assert rows[0][0] == str(Path("Category/specific_book.m3u"))
    assert rows[0][1] == "specific_book"
    assert rows[0][2] == 1
    conn.close()

def test_parse_m3u_url_encoded_filenames(mock_scanner, temp_dir):
    """parse_m3u_file decodes percent-encoded URL filenames and strips query params"""
    m3u = temp_dir / "encoded.m3u"
    m3u.write_text(
        "#EXTM3U\n"
        "https://archive.org/download/004-4_202304/000%20%D0%9F%D1%80%D0%BE%D0%BB%D0%BE%D0%B3.mp3\n"
        "https://example.com/004%20%D0%93%D0%BB%D0%B0%D0%B2%D0%B0%204.mp3?dl=1\n"
        "https://example.com/stream/\n"
        "#EXTINF:-1 tvg-logo=\"https://example.com/cover.jpg\",00001\n"
        "https://archive.org/download/004-4_202304/001%20%D0%93%D0%BB%D0%B0%D0%B2%D0%B0%201.mp3\n",
        encoding="utf-8"
    )

    entries = mock_scanner._parse_m3u_file(m3u)

    assert len(entries) == 4
    assert entries[0]['path'] == "https://archive.org/download/004-4_202304/000%20%D0%9F%D1%80%D0%BE%D0%BB%D0%BE%D0%B3.mp3"
    assert entries[0]['title'] == "000 Пролог.mp3"
    assert entries[1]['title'] == "004 Глава 4.mp3"
    assert entries[2]['title'] == "stream"
    assert entries[3]['title'] == "001 Глава 1.mp3"

def test_save_playlist_url_uses_probed_tag_title(mock_scanner, temp_dir, monkeypatch):
    """Saving a URL playlist stores decoded file_name and probed ID3 tag_title"""
    book_dir = temp_dir / "Author - Book [Narrator]"
    book_dir.mkdir()
    m3u = book_dir / "playlist.m3u"
    m3u.write_text(
        "#EXTM3U\n"
        "https://archive.org/download/book/000%20%D0%9F%D1%80%D0%BE%D0%BB%D0%BE%D0%B3.mp3\n",
        encoding="utf-8"
    )

    monkeypatch.setattr(
        mock_scanner,
        "_get_url_duration_fast",
        lambda url: {
            'duration': 63.0,
            'size': 761651,
            'bitrate': 96000,
            'codec': 'MP3',
            'title': 'Пролог (ID3)'
        }
    )

    conn = sqlite3.connect(":memory:")
    _create_test_schema(conn)

    mock_scanner._save_playlist_as_book(
        m3u_path=m3u,
        book_path=str(book_dir.relative_to(temp_dir)),
        parent_path="",
        name="Author - Book [Narrator]",
        root=temp_dir,
        conn=conn
    )
    conn.commit()

    c = conn.cursor()
    c.execute("SELECT file_path, file_name, tag_title, duration FROM audiobook_files")
    row = c.fetchone()

    assert row[0] == "https://archive.org/download/book/000%20%D0%9F%D1%80%D0%BE%D0%BB%D0%BE%D0%B3.mp3"
    assert row[1] == "000 Пролог.mp3"
    assert row[2] == "Пролог (ID3)"
    assert row[3] == 63.0
    conn.close()


def _make_image_bytes(fmt: str = "JPEG", size=(600, 400), color=(200, 80, 40)) -> bytes:
    """Create valid JPEG or WebP image bytes in memory."""
    import io
    from PIL import Image
    img = Image.new("RGB", size, color)
    buf = io.BytesIO()
    img.save(buf, format=fmt)
    return buf.getvalue()


class _FakeResponse:
    def __init__(self, data: bytes):
        self._data = data

    def read(self, n: int = -1) -> bytes:
        if n is None or n < 0:
            return self._data
        return self._data[:n]

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        return False


def _stub_url_probe(monkeypatch, scanner):
    monkeypatch.setattr(
        scanner,
        "_get_url_duration_fast",
        lambda url: {'duration': 60.0, 'size': 1024, 'bitrate': 128000, 'codec': 'MP3', 'title': ''}
    )


def test_parse_m3u_extimg_and_tvg_logo(mock_scanner, temp_dir):
    """#EXTIMG takes priority over tvg-logo, and #EXTINF attributes preserve track title and duration."""
    mp3 = temp_dir / "01.mp3"
    mp3.write_bytes(b"\xFF\xFB" + b"\x00" * 100)

    m3u_both = temp_dir / "both.m3u"
    m3u_both.write_text(
        "#EXTM3U\n"
        '#EXTIMG:https://example.com/main.jpg?v=1\n'
        '#EXTINF:-1 tvg-logo="https://example.com/track.webp",Chapter 1, Part A\n'
        "01.mp3\n",
        encoding="utf-8"
    )
    entries, covers = mock_scanner._parse_m3u_with_meta(m3u_both)
    assert len(entries) == 1
    assert entries[0]['title'] == "Chapter 1, Part A"
    assert entries[0]['duration'] == 0.0
    assert entries[0]['cover'] == "https://example.com/track.webp"
    assert covers == [
        "https://example.com/main.jpg?v=1",
        "https://example.com/track.webp",
    ]

    m3u_logo_only = temp_dir / "logo_only.m3u"
    m3u_logo_only.write_text(
        "#EXTM3U\n"
        "#EXTINF:123.5 tvg-logo='https://example.com/fallback.jpg',Track Title\n"
        "01.mp3\n",
        encoding="utf-8"
    )
    entries2, covers2 = mock_scanner._parse_m3u_with_meta(m3u_logo_only)
    assert len(entries2) == 1
    assert entries2[0]['title'] == "Track Title"
    assert entries2[0]['duration'] == 123.5
    assert covers2 == ["https://example.com/fallback.jpg"]


@pytest.mark.parametrize("fmt,ext", [("JPEG", "jpg"), ("WEBP", "webp")])
def test_m3u_cover_download_and_cache_jpg_and_webp(mock_scanner, temp_dir, monkeypatch, fmt, ext):
    """M3U cover URLs (JPEG and WebP) are downloaded, resized <=300x300, saved as JPG, and selected."""
    import urllib.request
    from PIL import Image

    _stub_url_probe(monkeypatch, mock_scanner)
    img_bytes = _make_image_bytes(fmt=fmt, size=(600, 400))
    cover_url = f"https://example.com/full/pct:500/0/default.{ext}?v=1"

    def fake_urlopen(req, timeout=10, context=None):
        assert req.full_url == cover_url
        return _FakeResponse(img_bytes)

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    book_dir = temp_dir / "Author - Book"
    book_dir.mkdir()
    m3u = book_dir / "book.m3u"
    m3u.write_text(
        "#EXTM3U\n"
        f"#EXTIMG:{cover_url}\n"
        "#EXTINF:60,Track 1\n"
        "https://example.com/01.mp3\n",
        encoding="utf-8"
    )

    conn = sqlite3.connect(":memory:")
    _create_test_schema(conn)
    mock_scanner._save_playlist_as_book(
        m3u_path=m3u,
        book_path="Author - Book/book.m3u",
        parent_path="Author - Book",
        name="book",
        root=temp_dir,
        conn=conn
    )
    conn.commit()

    c = conn.cursor()
    c.execute("SELECT cover_path, cached_cover_path FROM audiobooks WHERE path = ?", ("Author - Book/book.m3u",))
    row = c.fetchone()
    assert row is not None
    assert row[0] == cover_url
    assert row[1]

    cached_abs = mock_scanner._resolve_cached_cover(row[1])
    assert cached_abs is not None and cached_abs.exists()
    assert cached_abs.suffix.lower() == ".jpg"
    with Image.open(cached_abs) as saved_img:
        assert max(saved_img.size) <= 300

    c.execute("SELECT original_path, cached_path, is_selected, source_type FROM audiobook_covers")
    covers = c.fetchall()
    assert len(covers) == 1
    assert covers[0] == (cover_url, row[1], 1, 'm3u')
    conn.close()


def test_m3u_cover_extimg_fails_fallback_to_tvg_logo(mock_scanner, temp_dir, monkeypatch):
    """If #EXTIMG returns HTTP 404, scanner falls back to tvg-logo and caches it."""
    import urllib.request
    import urllib.error

    _stub_url_probe(monkeypatch, mock_scanner)
    good_bytes = _make_image_bytes(fmt="JPEG", size=(200, 200))
    bad_url = "https://example.com/missing.jpg"
    good_url = "https://example.com/tvg.jpg"

    def fake_urlopen(req, timeout=10, context=None):
        if req.full_url == bad_url:
            raise urllib.error.HTTPError(bad_url, 404, "Not Found", {}, None)
        return _FakeResponse(good_bytes)

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    book_dir = temp_dir / "Book"
    book_dir.mkdir()
    m3u = book_dir / "book.m3u"
    m3u.write_text(
        "#EXTM3U\n"
        f"#EXTIMG:{bad_url}\n"
        f'#EXTINF:60 tvg-logo="{good_url}",Track 1\n'
        "https://example.com/01.mp3\n",
        encoding="utf-8"
    )

    conn = sqlite3.connect(":memory:")
    _create_test_schema(conn)
    mock_scanner._save_playlist_as_book(
        m3u_path=m3u,
        book_path="Book/book.m3u",
        parent_path="Book",
        name="book",
        root=temp_dir,
        conn=conn
    )
    conn.commit()

    c = conn.cursor()
    c.execute("SELECT cover_path, cached_cover_path FROM audiobooks")
    row = c.fetchone()
    assert row[0] == good_url
    assert mock_scanner._resolve_cached_cover(row[1]).exists()
    c.execute("SELECT original_path, source_type, is_selected FROM audiobook_covers")
    assert c.fetchone() == (good_url, 'm3u', 1)
    conn.close()


def test_m3u_cover_network_error_fallback_to_local(mock_scanner, temp_dir, monkeypatch):
    """When M3U cover URL fails, scanner falls back to local cover.jpg without crashing."""
    import urllib.request

    _stub_url_probe(monkeypatch, mock_scanner)

    def fake_urlopen(req, timeout=10, context=None):
        raise TimeoutError("timed out")

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    book_dir = temp_dir / "Book"
    book_dir.mkdir()
    local_cover = book_dir / "cover.jpg"
    local_cover.write_bytes(_make_image_bytes(fmt="JPEG", size=(300, 300)))

    m3u = book_dir / "book.m3u"
    m3u.write_text(
        "#EXTM3U\n"
        "#EXTIMG:https://example.com/unreachable.jpg\n"
        "#EXTINF:60,Track 1\n"
        "https://example.com/01.mp3\n",
        encoding="utf-8"
    )

    conn = sqlite3.connect(":memory:")
    _create_test_schema(conn)
    mock_scanner._save_playlist_as_book(
        m3u_path=m3u,
        book_path="Book/book.m3u",
        parent_path="Book",
        name="book",
        root=temp_dir,
        conn=conn
    )
    conn.commit()

    c = conn.cursor()
    c.execute("SELECT cover_path, cached_cover_path FROM audiobooks")
    row = c.fetchone()
    assert row[0] == str(local_cover)
    assert mock_scanner._resolve_cached_cover(row[1]).exists()
    c.execute("SELECT source_type, is_selected FROM audiobook_covers")
    assert c.fetchone() == ('file', 1)
    conn.close()


def test_m3u_cover_local_path_in_extimg(mock_scanner, temp_dir, monkeypatch):
    """Relative local path in #EXTIMG is resolved relative to M3U directory without HTTP calls."""
    import urllib.request

    _stub_url_probe(monkeypatch, mock_scanner)

    def fail_if_called(*args, **kwargs):
        raise AssertionError("urlopen must not be called for local #EXTIMG path")

    monkeypatch.setattr(urllib.request, "urlopen", fail_if_called)

    book_dir = temp_dir / "Book"
    (book_dir / "sub").mkdir(parents=True)
    art = book_dir / "sub" / "art.png"
    art.write_bytes(_make_image_bytes(fmt="PNG", size=(250, 250)))

    m3u = book_dir / "book.m3u"
    m3u.write_text(
        "#EXTM3U\n"
        "#EXTIMG:sub/art.png\n"
        "#EXTINF:60,Track 1\n"
        "https://example.com/01.mp3\n",
        encoding="utf-8"
    )

    conn = sqlite3.connect(":memory:")
    _create_test_schema(conn)
    mock_scanner._save_playlist_as_book(
        m3u_path=m3u,
        book_path="Book/book.m3u",
        parent_path="Book",
        name="book",
        root=temp_dir,
        conn=conn
    )
    conn.commit()

    c = conn.cursor()
    c.execute("SELECT cover_path, cached_cover_path FROM audiobooks")
    row = c.fetchone()
    assert row[0] == str(art.resolve())
    assert mock_scanner._resolve_cached_cover(row[1]).exists()
    c.execute("SELECT source_type, is_selected FROM audiobook_covers")
    assert c.fetchone() == ('m3u', 1)
    conn.close()


def test_m3u_multiple_playlists_in_same_folder_distinct_covers(mock_scanner, temp_dir, monkeypatch):
    """Multiple .m3u files in one folder with a shared cover.jpg each get their own M3U cover."""
    import urllib.request

    _stub_url_probe(monkeypatch, mock_scanner)
    img1 = _make_image_bytes(fmt="JPEG", size=(100, 100), color=(255, 0, 0))
    img2 = _make_image_bytes(fmt="JPEG", size=(100, 100), color=(0, 0, 255))

    def fake_urlopen(req, timeout=10, context=None):
        if "book1" in req.full_url:
            return _FakeResponse(img1)
        return _FakeResponse(img2)

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    folder = temp_dir / "test_m3u"
    folder.mkdir()
    (folder / "cover.jpg").write_bytes(_make_image_bytes(fmt="JPEG", size=(100, 100), color=(0, 255, 0)))

    m3u1 = folder / "book1.m3u"
    m3u1.write_text("#EXTM3U\n#EXTIMG:https://example.com/book1.jpg\n#EXTINF:60,T1\nhttps://example.com/1.mp3\n", encoding="utf-8")
    m3u2 = folder / "book2.m3u"
    m3u2.write_text("#EXTM3U\n#EXTIMG:https://example.com/book2.jpg\n#EXTINF:60,T2\nhttps://example.com/2.mp3\n", encoding="utf-8")

    conn = sqlite3.connect(":memory:")
    _create_test_schema(conn)
    for m3u, name in [(m3u1, "book1"), (m3u2, "book2")]:
        mock_scanner._save_playlist_as_book(
            m3u_path=m3u,
            book_path=f"test_m3u/{m3u.name}",
            parent_path="test_m3u",
            name=name,
            root=temp_dir,
            conn=conn
        )
    conn.commit()

    c = conn.cursor()
    c.execute("SELECT path, cover_path, cached_cover_path FROM audiobooks ORDER BY path")
    rows = c.fetchall()
    assert len(rows) == 2
    assert rows[0][1] == "https://example.com/book1.jpg"
    assert rows[1][1] == "https://example.com/book2.jpg"
    assert rows[0][2] != rows[1][2]
    conn.close()


def test_m3u_cover_rescan_cache_hit_and_url_change(mock_scanner, temp_dir, monkeypatch):
    """Repeated scan skips HTTP fetch; changing #EXTIMG URL updates state_hash and DB cover."""
    import urllib.request

    _stub_url_probe(monkeypatch, mock_scanner)
    calls = []
    img1 = _make_image_bytes(fmt="JPEG", size=(120, 120), color=(10, 20, 30))
    img2 = _make_image_bytes(fmt="JPEG", size=(120, 120), color=(40, 50, 60))

    def fake_urlopen(req, timeout=10, context=None):
        calls.append(req.full_url)
        return _FakeResponse(img1 if "v1" in req.full_url else img2)

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    book_dir = temp_dir / "Book"
    book_dir.mkdir()
    m3u = book_dir / "book.m3u"
    m3u.write_text("#EXTM3U\n#EXTIMG:https://example.com/v1.jpg\n#EXTINF:60,T1\nhttps://example.com/1.mp3\n", encoding="utf-8")

    conn = sqlite3.connect(":memory:")
    _create_test_schema(conn)

    # First scan
    mock_scanner._save_playlist_as_book(m3u, "Book/book.m3u", "Book", "book", temp_dir, conn)
    conn.commit()
    assert len(calls) == 1

    # Second scan (unchanged) -> no HTTP request
    mock_scanner._save_playlist_as_book(m3u, "Book/book.m3u", "Book", "book", temp_dir, conn)
    conn.commit()
    assert len(calls) == 1

    # Update #EXTIMG URL -> state_hash changes, new cover downloaded
    m3u.write_text("#EXTM3U\n#EXTIMG:https://example.com/v2.jpg\n#EXTINF:60,T1\nhttps://example.com/1.mp3\n", encoding="utf-8")
    mock_scanner._save_playlist_as_book(m3u, "Book/book.m3u", "Book", "book", temp_dir, conn)
    conn.commit()
    assert len(calls) == 2

    c = conn.cursor()
    c.execute("SELECT cover_path FROM audiobooks WHERE path = ?", ("Book/book.m3u",))
    assert c.fetchone()[0] == "https://example.com/v2.jpg"
    conn.close()


def test_m3u_cover_preserves_manual_selection(mock_scanner, temp_dir, monkeypatch):
    """If user manually selected a local cover in audiobook_covers, rescanning preserves that selection."""
    import urllib.request

    _stub_url_probe(monkeypatch, mock_scanner)
    monkeypatch.setattr(
        urllib.request,
        "urlopen",
        lambda req, timeout=10, context=None: _FakeResponse(_make_image_bytes(fmt="JPEG"))
    )

    book_dir = temp_dir / "Book"
    book_dir.mkdir()
    local_cover = book_dir / "cover.jpg"
    local_cover.write_bytes(_make_image_bytes(fmt="JPEG"))
    m3u = book_dir / "book.m3u"
    m3u.write_text("#EXTM3U\n#EXTIMG:https://example.com/m3u.jpg\n#EXTINF:60,T1\nhttps://example.com/1.mp3\n", encoding="utf-8")

    conn = sqlite3.connect(":memory:")
    _create_test_schema(conn)
    mock_scanner._save_playlist_as_book(m3u, "Book/book.m3u", "Book", "book", temp_dir, conn)
    conn.commit()

    c = conn.cursor()
    c.execute("SELECT id FROM audiobooks WHERE path = ?", ("Book/book.m3u",))
    book_id = c.fetchone()[0]

    # Simulate user selecting local cover.jpg in MetadataDialog
    c.execute("UPDATE audiobook_covers SET is_selected = 0 WHERE audiobook_id = ?", (book_id,))
    c.execute(
        "UPDATE audiobook_covers SET is_selected = 1 WHERE audiobook_id = ? AND source_type = 'file'",
        (book_id,)
    )
    c.execute(
        "SELECT original_path, cached_path FROM audiobook_covers WHERE audiobook_id = ? AND is_selected = 1",
        (book_id,)
    )
    sel_orig, sel_cached = c.fetchone()
    c.execute(
        "UPDATE audiobooks SET cover_path = ?, cached_cover_path = ? WHERE id = ?",
        (sel_orig, sel_cached, book_id)
    )
    conn.commit()

    # Force rescan -> user's local cover selection must be preserved
    mock_scanner._save_playlist_as_book(m3u, "Book/book.m3u", "Book", "book", temp_dir, conn, force_rescan=True)
    conn.commit()

    c.execute("SELECT source_type, original_path FROM audiobook_covers WHERE audiobook_id = ? AND is_selected = 1", (book_id,))
    selected_row = c.fetchone()
    assert selected_row == ('file', str(local_cover))
    c.execute("SELECT cover_path FROM audiobooks WHERE id = ?", (book_id,))
    assert c.fetchone()[0] == str(local_cover)
    conn.close()
