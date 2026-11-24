"""Phase 1 regression tests: security and data integrity (baseline before fixes)."""

from contextlib import closing
import io
import json
import sqlite3
import ssl
import sys
import threading
import urllib.error
import zipfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

import updater
from database import DatabaseManager
from opus_converter import OpusConversionThread


# ---------------------------------------------------------------------------
# 1. updater.py — SSL, domains, download integrity, Zip-Slip, .bat injection
# ---------------------------------------------------------------------------

class TestUpdaterSecurity:
    @pytest.mark.xfail(reason="Phase 1: _urlopen_with_retry still falls back to verify=False (CERT_NONE)", strict=True)
    def test_urlopen_with_retry_no_unverified_ssl_fallback(self, monkeypatch):
        seen_verify_modes = []

        def fake_urlopen(req, timeout=None, context=None):
            if context is not None:
                seen_verify_modes.append((context.verify_mode, context.check_hostname))
            raise urllib.error.URLError("SSL: CERTIFICATE_VERIFY_FAILED")

        monkeypatch.setattr(updater.urllib.request, "urlopen", fake_urlopen)
        monkeypatch.setattr(updater.time, "sleep", lambda _: None)

        req = updater.urllib.request.Request("https://api.github.com/repos/test/test/releases/latest")
        with pytest.raises(urllib.error.URLError):
            updater._urlopen_with_retry(req)

        assert seen_verify_modes, "urlopen was not called"
        for verify_mode, check_hostname in seen_verify_modes:
            assert verify_mode == ssl.CERT_REQUIRED
            assert check_hostname is True

    @pytest.mark.xfail(reason="Phase 1: _check_via_releases_api accepts arbitrary download_url domain", strict=True)
    def test_releases_api_rejects_untrusted_download_domain(self, monkeypatch):
        payload = json.dumps({
            "tag_name": "v99.0.0",
            "body": "Release",
            "assets": [
                {
                    "name": "update.zip",
                    "browser_download_url": "https://evil.example.com/update.zip",
                    "size": 1024,
                }
            ],
        }).encode("utf-8")

        monkeypatch.setattr(updater, "_urlopen_with_retry", lambda req: payload)
        monkeypatch.setattr(updater, "get_current_version", lambda: "1.0.0")

        res = updater._check_via_releases_api()
        assert res.update_available is False
        assert res.download_url == ""

    @pytest.mark.xfail(reason="Phase 1: MultiThreadDownloader.download ignores incomplete size", strict=True)
    def test_downloader_rejects_truncated_download(self, tmp_path, monkeypatch):
        target = tmp_path / "update.zip"

        class FakeHeaders:
            def __init__(self, data):
                self._data = data

            def get(self, key, default=None):
                return self._data.get(key, default)

        class FakeResponse:
            def __init__(self, status, headers, body=b""):
                self.status = status
                self._headers = FakeHeaders(headers)
                self._stream = io.BytesIO(body)

            def info(self):
                return self._headers

            def read(self, n=-1):
                return self._stream.read(n)

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        def fake_urlopen(req, timeout=None, context=None):
            if req.get_method() == "HEAD":
                return FakeResponse(200, {"Content-Length": "1000", "Accept-Ranges": "none"})
            # Return only 10 bytes instead of 1000
            return FakeResponse(200, {}, b"0123456789")

        monkeypatch.setattr(updater.urllib.request, "urlopen", fake_urlopen)

        dl = updater.MultiThreadDownloader("https://github.com/test/test/releases/download/v1/a.zip", target, num_threads=1)
        ok = dl.download()
        assert ok is False

    @pytest.mark.xfail(reason="Phase 1: extract_update uses zip.extractall without Zip-Slip validation", strict=True)
    def test_extract_update_blocks_zip_slip(self, tmp_path):
        zip_path = tmp_path / "evil.zip"
        extract_dir = tmp_path / "staging" / "extracted"
        escaped_file = tmp_path / "pwned.txt"

        with zipfile.ZipFile(zip_path, "w") as zf:
            zf.writestr("../../pwned.txt", "owned")

        ok = updater.extract_update(zip_path, extract_dir)
        assert ok is False
        assert not escaped_file.exists()

    def test_extract_update_valid_archive(self, tmp_path):
        zip_path = tmp_path / "valid.zip"
        extract_dir = tmp_path / "extracted"

        with zipfile.ZipFile(zip_path, "w") as zf:
            zf.writestr("_internal/app.txt", "hello")

        assert updater.extract_update(zip_path, extract_dir) is True
        assert (extract_dir / "_internal" / "app.txt").read_text(encoding="utf-8") == "hello"

    @pytest.mark.xfail(reason="Phase 1: generate_update_script embeds raw paths into .bat with ENABLEDELAYEDEXPANSION", strict=True)
    def test_generate_update_script_no_raw_special_chars_in_bat(self, tmp_path):
        app_root = tmp_path / "App!100%&^Dir"
        staging = tmp_path / "Staging!Dir"
        update_src = staging / "extracted"

        script_path = updater.generate_update_script(
            app_root=app_root,
            update_source=update_src,
            exe_name="SP Audiobook Player.exe",
            staging_dir=staging,
        )
        content = script_path.read_text(encoding="utf-8")
        assert "App!100%&^Dir" not in content
        assert "Staging!Dir" not in content


# ---------------------------------------------------------------------------
# 2. subtitle_translator.py — SSL verification
# ---------------------------------------------------------------------------

class TestSubtitleTranslatorSecurity:
    @pytest.mark.xfail(reason="Phase 1: TranslationWorker.run uses ssl._create_unverified_context()", strict=True)
    def test_translation_worker_uses_verified_ssl(self, monkeypatch):
        from subtitle_translator import TranslationWorker
        import urllib.request

        captured = []

        def fake_urlopen(req, timeout=None, context=None):
            captured.append(context)
            raise urllib.error.URLError("stop")

        monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

        worker = TranslationWorker("hello", target_lang="ru", provider="google")
        worker.run()

        assert captured, "urlopen was not called"
        ctx = captured[0]
        assert ctx is not None
        assert ctx.verify_mode == ssl.CERT_REQUIRED
        assert ctx.check_hostname is True


# ---------------------------------------------------------------------------
# 3. database.py — SQL column whitelist, audiobook_id isolation, LIKE escape, migration
# ---------------------------------------------------------------------------

class TestDatabaseSecurityAndIntegrity:
    @pytest.mark.xfail(reason="Phase 1: update_multiple_audiobooks_metadata_fields lacks column whitelist", strict=True)
    def test_update_multiple_metadata_fields_rejects_unknown_column(self, tmp_path):
        temp_db = tmp_path / "test.db"
        db = DatabaseManager(temp_db)
        with closing(sqlite3.connect(temp_db)) as conn:
            conn.execute(
                "INSERT INTO audiobooks (id, path, name, author, title, is_folder) VALUES (1, 'b1', 'Book 1', 'Orig', 'T1', 0)"
            )
            conn.commit()

        with pytest.raises(ValueError):
            db.update_multiple_audiobooks_metadata_fields([1], {"author = 'Hacked', title": "X"})

        with closing(sqlite3.connect(temp_db)) as conn:
            author = conn.execute("SELECT author FROM audiobooks WHERE id = 1").fetchone()[0]
        assert author == "Orig"

    def test_update_multiple_metadata_fields_valid_columns(self, tmp_path):
        temp_db = tmp_path / "test.db"
        db = DatabaseManager(temp_db)
        with closing(sqlite3.connect(temp_db)) as conn:
            conn.execute(
                "INSERT INTO audiobooks (id, path, name, author, narrator, is_folder) VALUES (1, 'b1', 'Book 1', 'A', 'N', 0)"
            )
            conn.commit()

        db.update_multiple_audiobooks_metadata_fields([1], {"author": "New Author", "narrator": "New Narrator"})
        with closing(sqlite3.connect(temp_db)) as conn:
            row = conn.execute("SELECT author, narrator FROM audiobooks WHERE id = 1").fetchone()
        assert row == ("New Author", "New Narrator")

    @pytest.mark.xfail(reason="Phase 1: update_file_extension updates all audiobooks with matching file_name", strict=True)
    def test_update_file_extension_does_not_corrupt_other_books(self, tmp_path):
        temp_db = tmp_path / "test.db"
        db = DatabaseManager(temp_db)
        with closing(sqlite3.connect(temp_db)) as conn:
            conn.execute("INSERT INTO audiobooks (id, path, name, is_folder) VALUES (1, 'lib/book1', 'Book 1', 0)")
            conn.execute("INSERT INTO audiobooks (id, path, name, is_folder) VALUES (2, 'lib/book2', 'Book 2', 0)")
            conn.execute("INSERT INTO audiobook_files (audiobook_id, file_path, file_name, duration) VALUES (1, 'lib/book1/01.mp3', '01.mp3', 100)")
            conn.execute("INSERT INTO audiobook_files (audiobook_id, file_path, file_name, duration) VALUES (2, 'lib/book2/01.mp3', '01.mp3', 200)")
            conn.execute("INSERT INTO bookmarks (audiobook_id, file_name, time_position, title, created_at) VALUES (1, '01.mp3', 10.0, 'B1', '2026-01-01')")
            conn.execute("INSERT INTO bookmarks (audiobook_id, file_name, time_position, title, created_at) VALUES (2, '01.mp3', 20.0, 'B2', '2026-01-01')")
            conn.commit()

        db.update_file_extension("lib/book1/01.mp3", "lib/book1/01.opus", bitrate="48k")

        with closing(sqlite3.connect(temp_db)) as conn:
            b1_file = conn.execute("SELECT file_path, file_name FROM audiobook_files WHERE audiobook_id = 1").fetchone()
            b2_file = conn.execute("SELECT file_path, file_name FROM audiobook_files WHERE audiobook_id = 2").fetchone()
            b2_bm = conn.execute("SELECT file_name FROM bookmarks WHERE audiobook_id = 2").fetchone()

        assert b1_file == ("lib/book1/01.opus", "01.opus")
        assert b2_file == ("lib/book2/01.mp3", "01.mp3")
        assert b2_bm == ("01.mp3",)

    @pytest.mark.xfail(reason="Phase 1: delete_folder does not escape LIKE wildcards % and _", strict=True)
    def test_delete_folder_escapes_like_wildcards(self, tmp_path):
        temp_db = tmp_path / "test.db"
        db = DatabaseManager(temp_db)
        with closing(sqlite3.connect(temp_db)) as conn:
            conn.execute("INSERT INTO audiobooks (id, path, name, is_folder) VALUES (1, 'Book_1', 'Book_1', 1)")
            conn.execute("INSERT INTO audiobooks (id, path, name, is_folder) VALUES (2, 'Book_1\\ch1', 'ch1', 0)")
            conn.execute("INSERT INTO audiobooks (id, path, name, is_folder) VALUES (3, 'BookA1', 'BookA1', 1)")
            conn.execute("INSERT INTO audiobooks (id, path, name, is_folder) VALUES (4, 'BookA1\\ch1', 'ch1', 0)")
            conn.execute("INSERT INTO audiobooks (id, path, name, is_folder) VALUES (5, '100%', '100%', 1)")
            conn.execute("INSERT INTO audiobooks (id, path, name, is_folder) VALUES (6, '1000\\ch1', 'ch1', 0)")
            conn.commit()

        db.delete_folder("Book_1")
        db.delete_folder("100%")

        with closing(sqlite3.connect(temp_db)) as conn:
            remaining = {r[0] for r in conn.execute("SELECT path FROM audiobooks").fetchall()}

        assert "Book_1" not in remaining
        assert "Book_1\\ch1" not in remaining
        assert "100%" not in remaining
        assert "BookA1" in remaining
        assert "BookA1\\ch1" in remaining
        assert "1000\\ch1" in remaining

    def test_audiobook_covers_migration_handles_null_cached_cover(self, tmp_path):
        temp_db = tmp_path / "test.db"
        # Pre-create audiobooks table with a row where cover_path is set but cached_cover_path is NULL
        with closing(sqlite3.connect(temp_db)) as conn:
            conn.execute("""
                CREATE TABLE audiobooks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    path TEXT UNIQUE NOT NULL,
                    name TEXT NOT NULL,
                    cover_path TEXT,
                    cached_cover_path TEXT,
                    is_folder BOOLEAN DEFAULT 0
                )
            """)
            conn.execute(
                "INSERT INTO audiobooks (path, name, cover_path, cached_cover_path, is_folder) VALUES ('p1', 'n1', 'cover.jpg', NULL, 0)"
            )
            conn.commit()

        # Verify whether migration raises IntegrityError or succeeds cleanly
        db = DatabaseManager(temp_db)
        assert db is not None


# ---------------------------------------------------------------------------
# 4. opus_converter.py — original file preservation & pipe deadlock
# ---------------------------------------------------------------------------

class TestOpusConverterSafety:
    @pytest.mark.xfail(reason="Phase 1: _convert_file deletes original when new_duration is 0.0 or None", strict=True)
    def test_preserves_original_when_output_duration_is_zero(self, tmp_path, monkeypatch):
        src = tmp_path / "book.mp3"
        src.write_bytes(b"original-audio-data")
        expected_out = tmp_path / "book.opus"

        worker = OpusConversionThread(library_path=str(tmp_path), ffmpeg_path="ffmpeg", ffprobe_path="ffprobe")
        monkeypatch.setattr(worker, "_get_audio_channels", lambda p: 1)
        monkeypatch.setattr(worker, "_get_audio_bitrate", lambda p: 48)

        def fake_duration(p):
            return 120.0 if Path(p) == src else 0.0

        monkeypatch.setattr(worker, "_get_audio_duration", fake_duration)

        class FakeProc:
            returncode = 0
            stderr = io.BytesIO(b"")

            def poll(self):
                expected_out.write_bytes(b"corrupt")
                return 0

        monkeypatch.setattr("opus_converter.subprocess.Popen", lambda *a, **kw: FakeProc())

        res = worker._convert_file(src)
        assert res.success is False
        assert src.exists() is True
        assert not expected_out.exists()

    @pytest.mark.xfail(reason="Phase 1: _convert_file deadlocks when ffmpeg writes >64KB to stderr PIPE", strict=True)
    def test_no_pipe_deadlock_on_large_stderr(self, tmp_path, monkeypatch):
        src = tmp_path / "book.mp3"
        src.write_bytes(b"audio")
        out = tmp_path / "book.opus"

        # Use Python itself as a stand-in for ffmpeg that writes 128KB to stderr and creates the output file
        py_script = (
            "import sys, pathlib; "
            "sys.stderr.write('E' * 131072); sys.stderr.flush(); "
            "pathlib.Path(sys.argv[-1]).write_bytes(b'opus')"
        )

        worker = OpusConversionThread(library_path=str(tmp_path), ffmpeg_path=sys.executable, ffprobe_path="ffprobe")
        monkeypatch.setattr(worker, "_get_audio_channels", lambda p: 1)
        monkeypatch.setattr(worker, "_get_audio_duration", lambda p: 10.0)
        monkeypatch.setattr(worker, "_get_audio_bitrate", lambda p: 48)

        real_popen = __import__("subprocess").Popen
        spawned = []

        def wrapped_popen(cmd, **kwargs):
            # Replace ffmpeg command with python script writing 128KB stderr + touching output file
            new_cmd = [sys.executable, "-c", py_script, str(out)]
            proc = real_popen(new_cmd, **kwargs)
            spawned.append(proc)
            return proc

        monkeypatch.setattr("opus_converter.subprocess.Popen", wrapped_popen)

        result_holder = []

        def run_convert():
            result_holder.append(worker._convert_file(src))

        t = threading.Thread(target=run_convert, daemon=True)
        t.start()
        t.join(timeout=2.5)

        if t.is_alive():
            for p in spawned:
                try:
                    p.kill()
                except Exception:
                    pass
            pytest.fail("Deadlock detected: _convert_file hung on large stderr output")

        assert result_holder and result_holder[0].success is True
