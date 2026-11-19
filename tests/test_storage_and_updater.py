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

        monkeypatch.setattr(utils, "get_base_path", lambda: base_dir)
        monkeypatch.setattr(utils, "is_dir_writable", lambda p: False)
        monkeypatch.setenv("LOCALAPPDATA", str(local_app_data))

        resolved = utils.resolve_cover_path("data/extracted_covers/cover.jpg")
        assert resolved == Path(os.path.normpath(str(cover_file)))


class TestUpdaterReadOnlyAndCleanMirror:
    def test_can_auto_update_reflects_writability(self, tmp_path):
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
        # Clean mirror of _internal preserving data
        assert r'robocopy "!CONTENT_DIR!\_internal" "!APP_ROOT!\_internal" /MIR /IS /IT /XD "!APP_ROOT!\_internal\data"' in content
        # Root files updated with /LEV:1 (does not delete user folders or uninstaller)
        assert r'robocopy "!CONTENT_DIR!" "!APP_ROOT!" /LEV:1 /IS /IT' in content
        # Cleanup staging dir (must use %STAGING_DIR% so it expands before goto ends setlocal)
        assert r'rmdir /s /q "%STAGING_DIR%"' in content
