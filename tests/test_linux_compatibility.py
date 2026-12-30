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


class TestLinuxRNNoise:
    def _make_linux_player(self, tmp_path, monkeypatch, with_ladspa: bool = True):
        import bass_player as bp_mod

        ladspa_file = tmp_path / "librnnoise_ladspa.so"
        if with_ladspa:
            ladspa_file.write_bytes(b"ELF")

        bridge = MagicMock()
        bridge.sp_rnnoise_create.return_value = 0xCAFEBABE
        bridge.sp_rnnoise_dsp_proc = MagicMock()

        monkeypatch.setattr(bp_mod, "bass_vst", None)
        monkeypatch.setattr(bp_mod, "rnnoise_bridge", bridge)

        def fake_get_info(chan, info_ptr):
            info = bp_mod.ctypes.cast(info_ptr, bp_mod.ctypes.POINTER(bp_mod.BASS_CHANNELINFO)).contents
            info.freq = 48000
            info.chans = 2
            return True

        call_order = []
        def fake_remove_dsp(chan, handle):
            call_order.append(("remove_dsp", chan, handle))
            return True
        def fake_stream_free(chan):
            call_order.append(("stream_free", chan))
            return True
        def fake_destroy(state):
            call_order.append(("destroy", state))

        bridge.sp_rnnoise_destroy.side_effect = fake_destroy

        monkeypatch.setattr(bp_mod.bass, "BASS_ChannelGetInfo", fake_get_info, raising=False)
        monkeypatch.setattr(bp_mod.bass, "BASS_ChannelSetDSP", MagicMock(return_value=777), raising=False)
        monkeypatch.setattr(bp_mod.bass, "BASS_ChannelRemoveDSP", MagicMock(side_effect=fake_remove_dsp), raising=False)
        monkeypatch.setattr(bp_mod.bass, "BASS_StreamFree", MagicMock(side_effect=fake_stream_free), raising=False)
        monkeypatch.setattr(bp_mod.bass, "BASS_ChannelSeconds2Bytes", MagicMock(return_value=4000), raising=False)
        monkeypatch.setattr(bp_mod.bass, "BASS_ChannelGetLength", MagicMock(return_value=10000), raising=False)
        monkeypatch.setattr(bp_mod.bass, "BASS_ChannelSetPosition", MagicMock(return_value=True), raising=False)

        player = bp_mod.BassPlayer.__new__(bp_mod.BassPlayer)
        player.initialized = True
        player.chan = 100
        player.chan0 = 101
        player.has_fx = False
        player._chan_has_fx = False
        player.has_vst = False
        player._rnnoise_state = None
        player._rnnoise_dsp_proc_ref = None
        player._rnnoise_ladspa_path = str(ladspa_file)
        player.has_noise_suppression = player.has_vst or (bridge is not None and ladspa_file.exists())
        player.noise_suppression_enabled = False
        player.noise_suppression_handle = 0
        player.vad_threshold = 0.85
        player.vad_grace_period = 0.25
        player.vad_retroactive_grace = 0.1
        player.deesser_handle = 0
        player.compressor_handle = 0
        player.mono_dsp_handle = 0
        player.speed_pos = bp_mod.SPEED_NORMAL
        player._applied_speed_pos = bp_mod.SPEED_NORMAL
        player._sync_handle = 0
        player.temp_file = None
        player._load_generation = 0
        player._stream_load_thread = None
        player._orphaned_threads = []
        player._all_plugins_loaded = True
        player.plugins = {}
        return bp_mod, player, bridge, call_order

    def test_has_noise_suppression_flag(self, tmp_path, monkeypatch):
        import bass_player as bp_mod

        monkeypatch.setattr(bp_mod, "bass_vst", None)
        monkeypatch.setattr(bp_mod.bass, "BASS_Init", MagicMock(return_value=False), raising=False)
        monkeypatch.setattr(bp_mod, "rnnoise_bridge", MagicMock())

        ok_dir = tmp_path / "ok"
        ladspa_ok = ok_dir / "resources" / "bin" / "linux" / "librnnoise_ladspa.so"
        ladspa_ok.parent.mkdir(parents=True)
        ladspa_ok.write_bytes(b"ELF")
        monkeypatch.setattr(bp_mod, "__file__", str(ok_dir / "bass_player.py"))
        player_ok = bp_mod.BassPlayer()
        assert player_ok.has_vst is False
        assert player_ok.has_noise_suppression is True

        missing_dir = tmp_path / "missing"
        missing_dir.mkdir(parents=True)
        monkeypatch.setattr(bp_mod, "__file__", str(missing_dir / "bass_player.py"))
        player_missing = bp_mod.BassPlayer()
        assert player_missing.has_noise_suppression is False

        monkeypatch.setattr(bp_mod, "rnnoise_bridge", None)
        monkeypatch.setattr(bp_mod, "__file__", str(ok_dir / "bass_player.py"))
        player_no_bridge = bp_mod.BassPlayer()
        assert player_no_bridge.has_noise_suppression is False

    def test_apply_and_update_vad_params_on_linux(self, tmp_path, monkeypatch):
        bp_mod, player, bridge, _ = self._make_linux_player(tmp_path, monkeypatch, with_ladspa=True)

        player.set_noise_suppression(True)
        assert player.noise_suppression_handle == 777
        assert player._rnnoise_state == 0xCAFEBABE
        bridge.sp_rnnoise_create.assert_called_once()
        bridge.sp_rnnoise_set_params.assert_called_with(0xCAFEBABE, 0.85, 0.25, 0.1)
        bp_mod.bass.BASS_ChannelSetDSP.assert_called_once_with(
            100, bridge.sp_rnnoise_dsp_proc, 0xCAFEBABE, -1
        )

        player.set_vad_threshold(0.5)
        player.set_vad_grace_period(0.4)
        player.set_retroactive_grace(0.2)
        assert bridge.sp_rnnoise_set_params.call_args[0] == (0xCAFEBABE, 0.5, 0.4, 0.2)

    def test_set_position_resets_rnnoise_state(self, tmp_path, monkeypatch):
        _, player, bridge, _ = self._make_linux_player(tmp_path, monkeypatch, with_ladspa=True)
        player.set_noise_suppression(True)

        assert player.set_position(12.5) is True
        bridge.sp_rnnoise_reset.assert_called_once_with(0xCAFEBABE)

    @pytest.mark.parametrize("action", ["unload", "free", "load"])
    def test_cleanup_order_removes_dsp_before_destroy(self, tmp_path, monkeypatch, action):
        bp_mod, player, _, call_order = self._make_linux_player(tmp_path, monkeypatch, with_ladspa=True)
        player.set_noise_suppression(True)
        call_order.clear()

        if action == "unload":
            player.unload()
        elif action == "free":
            monkeypatch.setattr(bp_mod.bass, "BASS_Free", MagicMock(return_value=True), raising=False)
            player.free()
        elif action == "load":
            audio = tmp_path / "book.mp3"
            audio.write_bytes(b"ID3" + b"\x00" * 16)
            monkeypatch.setattr(player, "ensure_plugin_for_file", lambda fp: None)
            monkeypatch.setattr(bp_mod.bass, "BASS_StreamCreateFile", MagicMock(return_value=200), raising=False)
            monkeypatch.setattr(player, "apply_attributes", lambda: None)
            monkeypatch.setattr(player, "_invalidate_pending_url_load", lambda: None)
            monkeypatch.setattr(bp_mod.bass, "BASS_ChannelSetSync", MagicMock(return_value=1), raising=False)
            player._mono_dsp_callback_ref = MagicMock()
            player._sync_callback_ref = MagicMock()
            player.load(str(audio))

        assert call_order[:3] == [
            ("remove_dsp", 100, 777),
            ("destroy", 0xCAFEBABE),
            ("stream_free", 100),
        ]


class TestLinuxStage7Integrations:
    """Unit tests for Stage 7 Linux features (MPRIS2, X11 hotkeys, LauncherEntry, AppImage update, TTS)."""

    def test_mpris_service_actions_and_status(self):
        import mpris_service

        win = MagicMock()
        win.player.is_playing.return_value = True
        win.player.effective_speed = 1.25
        win.player.volume = 80
        win.player.get_position.return_value = 15.0
        win.playback_controller.current_audiobook_path = "/books/test"
        win.playback_controller.current_audiobook_id = 42
        win.playback_controller.current_file_index = 1
        win.playback_controller.files_list = [
            {"path": "/books/test/01.mp3", "start_offset": 0.0, "duration": 60.0},
            {"path": "/books/test/02.mp3", "start_offset": 10.0, "duration": 120.0},
        ]

        svc = mpris_service.MPRISService(win)
        assert svc.get_playback_status() == "Playing"
        assert svc.get_rate() == 1.25
        assert svc.get_volume() == pytest.approx(0.8)
        assert svc.get_position_us() == 5_000_000

        svc.play_pause()
        win.toggle_play.assert_called_once()
        assert svc.recently_triggered() is True

        svc.next_track()
        win.on_next_clicked.assert_called_once()

        svc.prev_track()
        win.on_prev_clicked.assert_called_once()

    def test_hotkeys_x11_dispatch_and_mpris_dedup(self):
        import hotkeys

        win = MagicMock()
        win.player.is_playing.return_value = True
        win.mpris_service.recently_triggered.return_value = False

        mgr = hotkeys.HotKeyManager.__new__(hotkeys.HotKeyManager)
        mgr.window = win
        mgr._dispatch_x11_keysym(hotkeys.XF86XK_AUDIO_PLAY)
        win.toggle_play.assert_called_once()

        mgr._dispatch_x11_keysym(hotkeys.XF86XK_AUDIO_NEXT)
        win.on_next_clicked.assert_called_once()

        mgr._dispatch_x11_keysym(hotkeys.XF86XK_AUDIO_PREV)
        win.on_prev_clicked.assert_called_once()

        # When MPRIS2 handled the key within 200ms, X11 dispatch must be suppressed
        win.toggle_play.reset_mock()
        win.mpris_service.recently_triggered.return_value = True
        mgr._dispatch_x11_keysym(hotkeys.XF86XK_AUDIO_PLAY)
        win.toggle_play.assert_not_called()

    def test_linux_taskbar_progress_sends_launcher_entry_signal(self, monkeypatch):
        import taskbar_progress as tp

        sent_messages = []

        class FakeMsg:
            def __init__(self, path, iface, name):
                self.path = path
                self.iface = iface
                self.name = name
                self.args = None

            def setArguments(self, args):
                self.args = args

        class FakeBus:
            def isConnected(self):
                return True

            def send(self, msg):
                sent_messages.append(msg)
                return True

        class FakeQDBusConnection:
            @staticmethod
            def sessionBus():
                return FakeBus()

        class FakeQDBusMessage:
            @staticmethod
            def createSignal(path, iface, name):
                return FakeMsg(path, iface, name)

        monkeypatch.setattr(tp.sys, "platform", "linux")
        monkeypatch.setattr(tp, "LINUX_QTDBUS_AVAILABLE", True)
        monkeypatch.setattr(tp, "QDBusConnection", FakeQDBusConnection, raising=False)
        monkeypatch.setattr(tp, "QDBusMessage", FakeQDBusMessage, raising=False)

        ltp = tp.LinuxTaskbarProgress()
        assert ltp.is_available is True

        ltp.update_for_playback(True, 25.0, 100.0)
        assert len(sent_messages) == 1
        assert sent_messages[0].iface == "com.canonical.Unity.LauncherEntry"
        assert sent_messages[0].name == "Update"
        assert sent_messages[0].args[0] == tp.LinuxTaskbarProgress.APP_URI
        assert sent_messages[0].args[1]["progress"] == pytest.approx(0.25)
        assert sent_messages[0].args[1]["progress-visible"] is True

        ltp.set_paused()
        assert sent_messages[-1].args[1]["progress-visible"] is False

        ltp.clear()
        assert sent_messages[-1].args[1] == {"progress": 0.0, "progress-visible": False}

    def test_appimage_auto_update_replaces_and_relaunches(self, tmp_path, monkeypatch):
        import hashlib
        import updater

        current_appimage = tmp_path / "SP_Audiobook_Player_v1.8.49_linux_x86_64.AppImage"
        current_appimage.write_bytes(b"old-appimage")

        new_appimage = tmp_path / "downloaded.AppImage"
        new_bytes = b"new-appimage-binary-content"
        new_appimage.write_bytes(new_bytes)
        expected_sha = hashlib.sha256(new_bytes).hexdigest()

        monkeypatch.setattr(updater.sys, "platform", "linux")
        monkeypatch.setenv("APPIMAGE", str(current_appimage))

        assert updater.can_auto_update() is True

        launched = []
        monkeypatch.setattr(updater.subprocess, "Popen", lambda cmd, **kw: launched.append((cmd, kw)))
        monkeypatch.setattr(updater.os, "chmod", lambda path, mode, **kw: None)

        ok = updater.apply_update(new_appimage, expected_sha256=expected_sha)
        assert ok is True
        assert current_appimage.read_bytes() == new_bytes
        assert not new_appimage.exists()
        assert launched and launched[0][0] == [str(current_appimage)]

    def test_subtitle_translator_unix_tts_fallback(self, monkeypatch):
        from subtitle_translator import TranslationPopup

        popup = TranslationPopup.__new__(TranslationPopup)
        popup.current_original = "Привет мир"

        launched = []
        monkeypatch.setattr(sys, "platform", "linux")
        monkeypatch.setattr("shutil.which", lambda name: "/usr/bin/espeak-ng" if name == "espeak-ng" else None)
        monkeypatch.setattr("subprocess.Popen", lambda cmd, **kw: launched.append(cmd))

        popup._on_pronounce_btn_clicked()
        assert launched == [["/usr/bin/espeak-ng", "-v", "ru", "--", "Привет мир"]]

    @pytest.mark.skipif(sys.platform == "win32", reason="Unix fcntl/AF_UNIX single instance test")
    def test_unix_single_instance_lifecycle(self, tmp_path, monkeypatch):
        from single_instance import SingleInstanceManager

        monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
        mgr1 = SingleInstanceManager("TestUnixStage7")
        assert mgr1.is_already_running() is False

        received = []
        mgr1.message_received.connect(received.append)

        mgr2 = SingleInstanceManager("TestUnixStage7")
        assert mgr2.is_already_running() is True

        mgr1.cleanup()
        mgr3 = SingleInstanceManager("TestUnixStage7")
        assert mgr3.is_already_running() is False
        mgr3.cleanup()
