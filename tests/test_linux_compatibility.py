import importlib
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

import hotkeys
import single_instance
import updater
import utils


@pytest.fixture(autouse=True)
def reset_portable_cache():
    utils.reset_storage_mode_cache()
    yield
    utils.reset_storage_mode_cache()


class TestLinuxPathsAndStorage:
    @pytest.mark.parametrize("env_var", ["APPIMAGE", "APPDIR"])
    def test_is_portable_mode_false_in_appimage(self, tmp_path, monkeypatch, env_var):
        base_dir = tmp_path / "squashfs-root" / "usr" / "bin" / "_internal"
        base_dir.mkdir(parents=True)
        monkeypatch.setattr(utils, "get_base_path", lambda: base_dir)
        monkeypatch.setattr(utils, "is_dir_writable", lambda p: True)
        monkeypatch.delenv("APPIMAGE", raising=False)
        monkeypatch.delenv("APPDIR", raising=False)
        monkeypatch.setenv(env_var, "/tmp/.mount_SPAudio123")

        assert utils.is_portable_mode() is False

    def test_get_user_data_root_linux_xdg_data_home(self, tmp_path, monkeypatch):
        xdg_dir = tmp_path / "xdg_data"
        monkeypatch.setattr(utils.sys, "platform", "linux")
        monkeypatch.setattr(utils, "is_portable_mode", lambda: False)
        monkeypatch.setenv("XDG_DATA_HOME", str(xdg_dir))

        assert utils.get_user_data_root() == xdg_dir / "SPAudiobookPlayer"

    def test_get_user_data_root_linux_home_fallback(self, tmp_path, monkeypatch):
        fake_home = tmp_path / "home" / "user"
        monkeypatch.setattr(utils.sys, "platform", "linux")
        monkeypatch.setattr(utils, "is_portable_mode", lambda: False)
        monkeypatch.delenv("XDG_DATA_HOME", raising=False)
        monkeypatch.setattr(Path, "home", classmethod(lambda cls: fake_home))

        assert utils.get_user_data_root() == fake_home / ".local" / "share" / "SPAudiobookPlayer"


class TestGetFfmpegBinary:
    def test_linux_ignores_nonexistent_windows_exe_and_uses_bundled_or_which(self, tmp_path, monkeypatch):
        base_dir = tmp_path / "app"
        linux_bin = base_dir / "resources" / "bin" / "linux"
        linux_bin.mkdir(parents=True)
        bundled_ffprobe = linux_bin / "ffprobe"
        bundled_ffprobe.write_bytes(b"#!/bin/sh\n")

        monkeypatch.setattr(utils.sys, "platform", "linux")
        monkeypatch.setattr(utils, "get_base_path", lambda: base_dir)
        monkeypatch.setattr(utils.shutil, "which", lambda name: None)

        res = utils.get_ffmpeg_binary("ffprobe", configured_path="resources/bin/ffprobe.exe")
        assert res == bundled_ffprobe

    def test_linux_falls_back_to_system_which(self, tmp_path, monkeypatch):
        base_dir = tmp_path / "app"
        base_dir.mkdir(parents=True)
        monkeypatch.setattr(utils.sys, "platform", "linux")
        monkeypatch.setattr(utils, "get_base_path", lambda: base_dir)
        monkeypatch.setattr(utils.shutil, "which", lambda name: f"/usr/bin/{name}")

        assert utils.get_ffmpeg_binary("ffmpeg", configured_path="resources/bin/ffmpeg.exe") == Path("/usr/bin/ffmpeg")

    def test_windows_uses_bundled_exe_when_configured_missing(self, tmp_path, monkeypatch):
        base_dir = tmp_path / "app"
        win_bin = base_dir / "resources" / "bin"
        win_bin.mkdir(parents=True)
        bundled_ffmpeg = win_bin / "ffmpeg.exe"
        bundled_ffmpeg.write_bytes(b"MZ")

        monkeypatch.setattr(utils.sys, "platform", "win32")
        monkeypatch.setattr(utils, "get_base_path", lambda: base_dir)
        monkeypatch.setattr(utils.shutil, "which", lambda name: None)

        assert utils.get_ffmpeg_binary("ffmpeg", configured_path="missing/ffmpeg.exe") == bundled_ffmpeg

    def test_returns_existing_configured_relative_path(self, tmp_path, monkeypatch):
        base_dir = tmp_path / "app"
        custom = base_dir / "custom" / "ffprobe"
        custom.parent.mkdir(parents=True)
        custom.write_bytes(b"bin")

        monkeypatch.setattr(utils, "get_base_path", lambda: base_dir)
        assert utils.get_ffmpeg_binary("ffprobe", configured_path="custom/ffprobe") == custom


class TestLinuxUpdater:
    def test_can_auto_update_false_on_linux(self, tmp_path, monkeypatch):
        monkeypatch.setattr(updater.sys, "platform", "linux")
        monkeypatch.setattr(updater, "is_dir_writable", lambda p: True)
        assert updater.can_auto_update(tmp_path) is False

    @pytest.mark.parametrize(
        "platform,assets,expected_url",
        [
            (
                "win32",
                [
                    {"name": "SP-linux.AppImage", "browser_download_url": "https://github.com/a/b.AppImage", "size": 10},
                    {"name": "SP-win.zip", "browser_download_url": "https://github.com/a/b.zip", "size": 20},
                ],
                "https://github.com/a/b.zip",
            ),
            (
                "linux",
                [
                    {"name": "SP-win.zip", "browser_download_url": "https://github.com/a/b.zip", "size": 20},
                    {"name": "SP-linux.tar.gz", "browser_download_url": "https://github.com/a/b.tar.gz", "size": 15},
                    {"name": "SP-linux.AppImage", "browser_download_url": "https://github.com/a/b.AppImage", "size": 30},
                ],
                "https://github.com/a/b.AppImage",
            ),
            (
                "linux",
                [
                    {"name": "SP-win.zip", "browser_download_url": "https://github.com/a/b.zip", "size": 20},
                    {"name": "SP-linux.tar.gz", "browser_download_url": "https://github.com/a/b.tar.gz", "size": 15},
                ],
                "https://github.com/a/b.tar.gz",
            ),
        ],
    )
    def test_check_via_releases_api_selects_platform_asset(self, monkeypatch, platform, assets, expected_url):
        payload = json.dumps({"tag_name": "v9.9.9", "body": "", "assets": assets}).encode("utf-8")
        monkeypatch.setattr(updater.sys, "platform", platform)
        monkeypatch.setattr(updater, "get_current_version", lambda: "1.0.0")
        monkeypatch.setattr(updater, "_urlopen_with_retry", lambda req: payload)

        res = updater._check_via_releases_api()
        assert res.error is None
        assert res.update_available is True
        assert res.download_url == expected_url

    def test_check_via_releases_api_linux_without_asset_still_notifies(self, monkeypatch):
        payload = json.dumps(
            {
                "tag_name": "v9.9.9",
                "body": "Release notes",
                "assets": [{"name": "SP-win.zip", "browser_download_url": "https://github.com/a/b.zip", "size": 20}],
            }
        ).encode("utf-8")
        monkeypatch.setattr(updater.sys, "platform", "linux")
        monkeypatch.setattr(updater, "get_current_version", lambda: "1.0.0")
        monkeypatch.setattr(updater, "_urlopen_with_retry", lambda req: payload)

        res = updater._check_via_releases_api()
        assert res.error is None
        assert res.update_available is True
        assert res.download_url == ""


class TestHotkeysAndSingleInstanceNonWindows:
    def test_hotkeys_non_windows_import_and_noop(self, monkeypatch):
        monkeypatch.setattr(hotkeys.sys, "platform", "linux")
        monkeypatch.setattr(hotkeys, "user32", None)
        monkeypatch.setattr(hotkeys, "QShortcut", MagicMock())

        mgr = hotkeys.HotKeyManager(MagicMock(), defer_global=False)
        assert mgr._global_hotkeys_registered is False
        mgr.register_global_hotkeys()
        assert mgr._global_hotkeys_registered is False
        mgr.unregister_all()
        assert mgr.handle_native_event(SimpleNamespace(message=hotkeys.WM_APPCOMMAND, lParam=0, wParam=0)) is False

    def test_single_instance_non_windows_noop(self, monkeypatch):
        monkeypatch.setattr(single_instance.sys, "platform", "linux")
        monkeypatch.setattr(single_instance.SingleInstanceManager, "_show_message_id", None)
        mgr = single_instance.SingleInstanceManager("TestApp")
        assert mgr.is_already_running() is False
        assert single_instance.SingleInstanceManager.get_show_message_id("TestApp") == 0
        mgr.cleanup()
