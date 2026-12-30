import os
from pathlib import Path
from unittest.mock import patch

import pytest

import utils
import updater


@pytest.fixture(autouse=True)
def reset_portable_cache():
    utils.reset_storage_mode_cache()
    yield
    utils.reset_storage_mode_cache()


class TestStorageModesAndMigration:
    def test_is_dir_writable_true_for_temp_dir(self, tmp_path):
        assert utils.is_dir_writable(tmp_path) is True

    def test_is_dir_writable_false_on_permission_error(self, tmp_path):
        with patch("utils.tempfile.mkstemp", side_effect=PermissionError("Access denied")):
            assert utils.is_dir_writable(tmp_path) is False

    def test_portable_mode_uses_base_path_data(self, tmp_path, monkeypatch):
        base_dir = tmp_path / "app" / "_internal"
        base_dir.mkdir(parents=True)
        monkeypatch.setattr(utils, "get_base_path", lambda: base_dir)
        monkeypatch.setattr(utils, "is_dir_writable", lambda p: True)

        assert utils.is_portable_mode() is True
        assert utils.get_user_data_root() == base_dir
        assert utils.get_data_dir() == base_dir / "data"
        assert utils.get_config_file() == base_dir / "data" / "settings.ini"
        assert (base_dir / "data").is_dir()

    def test_readonly_mode_falls_back_to_localappdata(self, tmp_path, monkeypatch):
        base_dir = tmp_path / "Program Files" / "SP Audiobook Player" / "_internal"
        base_dir.mkdir(parents=True)
        local_app_data = tmp_path / "LocalAppData"
        local_app_data.mkdir(parents=True)

        monkeypatch.setattr(utils.sys, "platform", "win32")
        monkeypatch.setattr(utils, "get_base_path", lambda: base_dir)
        monkeypatch.setattr(utils, "is_dir_writable", lambda p: False)
        monkeypatch.setenv("LOCALAPPDATA", str(local_app_data))

        expected_root = local_app_data / utils.APP_NAME
        assert utils.is_portable_mode() is False
        assert utils.get_user_data_root() == expected_root
        assert utils.get_data_dir() == expected_root / "data"
        assert utils.get_config_file() == expected_root / "data" / "settings.ini"
        assert (expected_root / "data").is_dir()

    def test_migrate_legacy_settings_moves_in_portable_mode(self, tmp_path, monkeypatch):
        base_dir = tmp_path / "portable" / "_internal"
        res_dir = base_dir / "resources"
        res_dir.mkdir(parents=True)
        legacy_ini = res_dir / "settings.ini"
        legacy_ini.write_text("[Display]\ntheme=miku\n", encoding="utf-8")

        monkeypatch.setattr(utils, "get_base_path", lambda: base_dir)
        monkeypatch.setattr(utils, "is_dir_writable", lambda p: True)

        migrated = utils.migrate_legacy_settings()
        target_ini = base_dir / "data" / "settings.ini"

        assert migrated == target_ini
        assert target_ini.exists()
        assert "theme=miku" in target_ini.read_text(encoding="utf-8")
        assert not legacy_ini.exists()

    def test_migrate_legacy_settings_copies_in_readonly_mode(self, tmp_path, monkeypatch):
        base_dir = tmp_path / "Program Files" / "_internal"
        res_dir = base_dir / "resources"
        res_dir.mkdir(parents=True)
        legacy_ini = res_dir / "settings.ini"
        legacy_ini.write_text("[Display]\ntheme=dark\n", encoding="utf-8")

        local_app_data = tmp_path / "LocalAppData"
        local_app_data.mkdir(parents=True)

        monkeypatch.setattr(utils.sys, "platform", "win32")
        monkeypatch.setattr(utils.sys, "platform", "win32")
        monkeypatch.setattr(utils, "get_base_path", lambda: base_dir)
        monkeypatch.setattr(utils, "is_dir_writable", lambda p: False)
        monkeypatch.setenv("LOCALAPPDATA", str(local_app_data))

        migrated = utils.migrate_legacy_settings()
        target_ini = local_app_data / utils.APP_NAME / "data" / "settings.ini"

        assert migrated == target_ini
        assert target_ini.exists()
        assert "theme=dark" in target_ini.read_text(encoding="utf-8")
        assert legacy_ini.exists()  # Not removed from read-only folder

    def test_migrate_legacy_settings_does_not_overwrite_existing(self, tmp_path, monkeypatch):
        base_dir = tmp_path / "portable" / "_internal"
        (base_dir / "resources").mkdir(parents=True)
        (base_dir / "data").mkdir(parents=True)
        (base_dir / "resources" / "settings.ini").write_text("[Display]\ntheme=old\n", encoding="utf-8")
        target_ini = base_dir / "data" / "settings.ini"
        target_ini.write_text("[Display]\ntheme=new\n", encoding="utf-8")

        monkeypatch.setattr(utils, "get_base_path", lambda: base_dir)
        monkeypatch.setattr(utils, "is_dir_writable", lambda p: True)

        utils.migrate_legacy_settings()
        assert "theme=new" in target_ini.read_text(encoding="utf-8")

    def test_resolve_cover_path_prefers_user_data_root(self, tmp_path, monkeypatch):
        base_dir = tmp_path / "Program Files" / "_internal"
        base_dir.mkdir(parents=True)
        local_app_data = tmp_path / "LocalAppData"
        cover_file = local_app_data / utils.APP_NAME / "data" / "extracted_covers" / "cover.jpg"
        cover_file.parent.mkdir(parents=True)
        cover_file.write_bytes(b"jpg")

        monkeypatch.setattr(utils.sys, "platform", "win32")
        monkeypatch.setattr(utils.sys, "platform", "win32")
        monkeypatch.setattr(utils, "get_base_path", lambda: base_dir)
        monkeypatch.setattr(utils, "is_dir_writable", lambda p: False)
        monkeypatch.setenv("LOCALAPPDATA", str(local_app_data))

        resolved = utils.resolve_cover_path("data/extracted_covers/cover.jpg")
        assert resolved == Path(os.path.normpath(str(cover_file)))

    def test_storage_mode_is_cached_until_reset(self, tmp_path, monkeypatch):
        base_dir = tmp_path / "app" / "_internal"
        base_dir.mkdir(parents=True)
        calls = {"count": 0}

        def fake_writable(p):
            calls["count"] += 1
            return True

        monkeypatch.setattr(utils, "get_base_path", lambda: base_dir)
        monkeypatch.setattr(utils, "is_dir_writable", fake_writable)

        assert utils.is_portable_mode() is True
        assert utils.is_portable_mode() is True
        assert calls["count"] == 1

        utils.reset_storage_mode_cache()
        assert utils.is_portable_mode() is True
        assert calls["count"] == 2

    def test_resolve_cover_path_falls_back_to_book_root(self, tmp_path, monkeypatch):
        app_root = tmp_path / "App"
        base_dir = app_root / "_internal"
        book_root = app_root / "Audiobooks"
        cover_file = book_root / "Author" / "Book" / "cover.jpg"
        base_dir.mkdir(parents=True)
        cover_file.parent.mkdir(parents=True)
        cover_file.write_bytes(b"jpg")

        monkeypatch.setattr(utils, "get_app_root", lambda: app_root)
        monkeypatch.setattr(utils, "get_base_path", lambda: base_dir)
        monkeypatch.setattr(utils, "is_dir_writable", lambda p: True)

        resolved = utils.resolve_cover_path("Author/Book/cover.jpg", book_root="Audiobooks")
        assert resolved == Path(os.path.normpath(str(cover_file)))


class TestUpdaterReadOnlyAndCleanMirror:
    def test_can_auto_update_reflects_writability(self, tmp_path, monkeypatch):
        monkeypatch.setattr(updater.sys, "platform", "win32")
        with patch("updater.is_dir_writable", return_value=True):
            assert updater.can_auto_update(tmp_path) is True
        with patch("updater.is_dir_writable", return_value=False):
            assert updater.can_auto_update(tmp_path) is False

    def test_apply_update_aborts_when_not_writable(self, tmp_path):
        zip_path = tmp_path / "update.zip"
        zip_path.write_bytes(b"PK")
        with patch("updater.get_app_root", return_value=tmp_path), \
             patch("updater.can_auto_update", return_value=False):
            assert updater.apply_update(zip_path) is False

    def test_generate_update_script_uses_clean_internal_mirror_and_staging(self, tmp_path):
        app_root = tmp_path / "SP Audiobook Player"
        staging_dir = app_root / "_internal" / "data" / "_update"
        update_source = staging_dir / "extracted"
        update_source.mkdir(parents=True)

        script_path = updater.generate_update_script(
            app_root=app_root,
            update_source=update_source,
            exe_name="SP Audiobook Player.exe",
            staging_dir=staging_dir,
        )

        assert script_path.parent == staging_dir
        content = script_path.read_text(encoding="utf-8")

        # Legacy settings migration before mirroring _internal
        assert r'!APP_ROOT!\_internal\resources\settings.ini' in content
        assert r'!APP_ROOT!\_internal\data\settings.ini' in content
        # Clean mirror of _internal preserving data (both dest and source)
        assert r'robocopy "!CONTENT_DIR!\_internal" "!APP_ROOT!\_internal" /MIR /IS /IT /XD "!APP_ROOT!\_internal\data" "!CONTENT_DIR!\_internal\data"' in content
        # Wait labels must not be nested inside parenthesized if/else blocks
        assert "goto wait_done" in content
        assert ") else (" not in content
        # Root files updated with /LEV:1 (does not delete user folders or uninstaller)
        assert r'robocopy "!CONTENT_DIR!" "!APP_ROOT!" /LEV:1 /IS /IT' in content
        # Cleanup staging dir (must use %STAGING_DIR% so it expands before goto ends setlocal)
        assert r'rmdir /s /q "%STAGING_DIR%"' in content

    def test_update_script_end_to_end_sandbox(self, tmp_path):
        """Execute generated update script in a sandbox (without relaunching exe) to verify robocopy, migration, and data preservation."""
        if os.name != "nt":
            pytest.skip("Windows-only batch script test")

        import subprocess

        app_root = tmp_path / "SP Audiobook Player"
        internal_dir = app_root / "_internal"
        res_dir = internal_dir / "resources"
        data_dir = internal_dir / "data"
        user_books_dir = app_root / "Audiobooks"
        staging_dir = data_dir / "_update"
        update_source = staging_dir / "extracted"
        pkg_root = update_source / "SP Audiobook Player"

        # Existing installation state
        res_dir.mkdir(parents=True)
        (res_dir / "settings.ini").write_text("[Display]\ntheme=miku\n", encoding="utf-8")
        (internal_dir / "obsolete_old.dll").write_bytes(b"old")
        (app_root / "SP Audiobook Player.exe").write_bytes(b"old_exe")
        user_books_dir.mkdir(parents=True)
        (user_books_dir / "book.mp3").write_bytes(b"audio")
        data_dir.mkdir(parents=True)
        (data_dir / "audiobooks.db").write_bytes(b"sqlite_user_data")

        # New release payload (even with a rogue _internal/data file to test /XD protection)
        (pkg_root / "_internal" / "resources").mkdir(parents=True)
        (pkg_root / "_internal" / "resources" / "version.txt").write_text("1.9.0", encoding="utf-8")
        (pkg_root / "_internal" / "new_module.dll").write_bytes(b"new")
        (pkg_root / "_internal" / "data").mkdir(parents=True)
        (pkg_root / "_internal" / "data" / "audiobooks.db").write_bytes(b"SHOULD_NOT_OVERWRITE")
        (pkg_root / "SP Audiobook Player.exe").write_bytes(b"new_exe")

        # PID file pointing to a non-existent PID so wait loop exits immediately
        staging_dir.mkdir(parents=True, exist_ok=True)
        (staging_dir / "_update_pid.txt").write_text("99999999", encoding="utf-8")

        script_path = updater.generate_update_script(
            app_root=app_root,
            update_source=update_source,
            exe_name="SP Audiobook Player.exe",
            staging_dir=staging_dir,
        )

        # Neutralize relaunch and self-delete in sandbox so we can inspect exit code cleanly
        text = script_path.read_text(encoding="utf-8")
        text = text.replace('start "" "!APP_ROOT!\\!EXE_NAME!"', "REM skipped relaunch in test")
        text = text.replace(
            '(goto) 2>nul & del /f /q "%~f0" >nul 2>&1 & rmdir /s /q "%STAGING_DIR%" >nul 2>&1',
            "exit /b 0",
        )
        script_path.write_text(text, encoding="utf-8")

        proc = subprocess.run(
            ["cmd", "/c", str(script_path)],
            cwd=str(tmp_path),
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert proc.returncode == 0, f"Script failed: {proc.stdout}\n{proc.stderr}"

        # 1. Legacy settings.ini migrated to data/settings.ini
        assert (data_dir / "settings.ini").exists()
        assert "theme=miku" in (data_dir / "settings.ini").read_text(encoding="utf-8")
        assert not (res_dir / "settings.ini").exists()

        # 2. _internal cleanly mirrored: obsolete file removed, new files installed
        assert not (internal_dir / "obsolete_old.dll").exists()
        assert (internal_dir / "new_module.dll").read_bytes() == b"new"
        assert (res_dir / "version.txt").read_text(encoding="utf-8") == "1.9.0"

        # 3. _internal/data preserved and NOT overwritten by rogue archive data
        assert (data_dir / "audiobooks.db").read_bytes() == b"sqlite_user_data"

        # 4. Root exe updated and sibling user folder untouched
        assert (app_root / "SP Audiobook Player.exe").read_bytes() == b"new_exe"
        assert (user_books_dir / "book.mp3").read_bytes() == b"audio"

        # 5. Extracted staging directory cleaned up
        assert not update_source.exists()
