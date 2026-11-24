"""Phase 3B regression tests: BassPlayer, PlayerWidget, HotKeyManager, Taskbar, ListeningTracker."""

import configparser
import ctypes
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

import bass_player as bp_mod
from bass_player import BassPlayer
from listening_tracker import ListeningTracker


class TestPhase3BBassPlayer:
    """Tests for Phase 3B audio engine fixes (#16, #30, #31, #32, #48, #60)."""

    @pytest.mark.xfail(reason="Phase 3B #16: _mono_dsp_callback averages pairs without checking info.chans == 2")
    def test_mono_dsp_callback_does_not_corrupt_mono_or_multichannel(self, monkeypatch):
        player = BassPlayer.__new__(BassPlayer)
        player.mono_enabled = True

        # Simulate 1-channel mono stream (chans=1): samples [1.0, 0.0, 1.0, 0.0]
        arr = (ctypes.c_float * 4)(1.0, 0.0, 1.0, 0.0)
        original = list(arr)

        # Mock BASS_ChannelGetInfo returning chans=1
        if hasattr(bp_mod, "bass") and bp_mod.bass is not None:
            def fake_get_info(chan, info_ptr):
                info_obj = ctypes.cast(info_ptr, ctypes.POINTER(bp_mod.BASS_CHANNELINFO)).contents
                info_obj.chans = 1
                return True
            monkeypatch.setattr(bp_mod.bass, "BASS_ChannelGetInfo", fake_get_info, raising=False)

        player._mono_dsp_callback(0, 123, ctypes.addressof(arr), ctypes.sizeof(arr), 0)
        # Mono stream must not be altered by L+R averaging
        assert list(arr) == pytest.approx(original)

    @pytest.mark.xfail(reason="Phase 3B #30: BassPlayer.set_speed clamps to 20 (2.0x) instead of 30 (3.0x)")
    def test_set_speed_allows_up_to_3x(self):
        player = BassPlayer.__new__(BassPlayer)
        player.chan = 0
        player.has_fx = True
        player.speed_pos = 10
        player.set_speed(30)
        assert player.speed_pos == 30

    @pytest.mark.xfail(reason="Phase 3B #31: _free_channel() missing; VST handles not removed and typo self.mono_handle")
    def test_free_channel_removes_vst_and_resets_mono_dsp_handle(self):
        assert hasattr(BassPlayer, "_free_channel"), "BassPlayer should define _free_channel()"
        src_text = Path("src/bass_player.py").read_text(encoding="utf-8")
        assert "self.mono_handle = 0" not in src_text
        assert "BASS_VST_ChannelRemoveDSP" in src_text

    @pytest.mark.xfail(reason="Phase 3B #32: BASS_FX_TempoCreate failure mutates global self.has_fx = False")
    def test_tempo_create_failure_does_not_disable_global_has_fx(self):
        src_text = Path("src/bass_player.py").read_text(encoding="utf-8")
        # Should use per-channel flag (_chan_has_fx) instead of mutating self.has_fx = False
        assert "self.has_fx = False" not in src_text

    @pytest.mark.xfail(reason="Phase 3B #48: apply_attributes() calls apply_noise_suppression/deesser/compressor every tick")
    def test_apply_attributes_does_not_recreate_effects_on_volume_tick(self, monkeypatch):
        player = BassPlayer.__new__(BassPlayer)
        player.chan = 100
        player.has_fx = True
        player.vol_pos = 80
        player.volume_boost_enabled = False
        player.volume_boost_level = 1.5
        player.speed_pos = 10
        player.pitch_pos = 0
        player.pitch_enabled = False

        calls = {"ns": 0, "de": 0, "comp": 0}
        monkeypatch.setattr(bp_mod.bass, "BASS_ChannelSetAttribute", lambda *a: True, raising=False)
        monkeypatch.setattr(player, "apply_noise_suppression", lambda: calls.__setitem__("ns", calls["ns"] + 1))
        monkeypatch.setattr(player, "apply_deesser", lambda: calls.__setitem__("de", calls["de"] + 1))
        monkeypatch.setattr(player, "apply_compressor", lambda: calls.__setitem__("comp", calls["comp"] + 1))
        monkeypatch.setattr(player, "apply_mono", lambda: None)

        player.apply_attributes()
        assert calls["ns"] == 0 and calls["de"] == 0 and calls["comp"] == 0

    @pytest.mark.xfail(reason="Phase 3B #60: temp .opus file leaked when FFmpeg fallback fails")
    def test_temp_opus_cleaned_up_on_ffmpeg_failure(self, tmp_path, monkeypatch):
        import subprocess
        temp_dir = tmp_path / "temp"
        temp_dir.mkdir()
        fake_ffmpeg = tmp_path / "ffmpeg.exe"
        fake_ffmpeg.write_bytes(b"exe")
        input_audio = tmp_path / "book.opus"
        input_audio.write_bytes(b"OggS" + b"\x00" * 32)

        player = BassPlayer.__new__(BassPlayer)
        player.chan = 0
        player.chan0 = 0
        player.has_fx = False
        player.temp_file = None
        player.is_url = False
        player.vst_handles = []
        player.compressor_handle = 0
        player.deesser_handle = 0
        player.mono_dsp_handle = 0
        player.noise_suppression_handle = 0
        player.config_path = str(tmp_path / "settings.ini")
        (tmp_path / "settings.ini").write_text(f"[Paths]\nffmpeg_path={fake_ffmpeg}\n", encoding="utf-8")

        monkeypatch.setattr(bp_mod, "get_base_path", lambda: tmp_path, raising=False)
        monkeypatch.setattr(bp_mod, "get_user_data_path", lambda: tmp_path, raising=False)
        monkeypatch.setattr(player, "_get_startupinfo", lambda: None, raising=False)
        monkeypatch.setattr(bp_mod.bass, "BASS_StreamCreateFile", lambda *a: 0, raising=False)
        monkeypatch.setattr(bp_mod.bass, "BASS_StreamFree", lambda *a: True, raising=False)
        monkeypatch.setattr(bp_mod.bass, "BASS_ErrorGetCode", lambda: 0, raising=False)
        monkeypatch.setattr("tempfile.gettempdir", lambda: str(temp_dir))

        created_temps = []
        orig_mkstemp = __import__("tempfile").mkstemp

        def tracking_mkstemp(*args, **kwargs):
            fd, path = orig_mkstemp(*args, **kwargs)
            created_temps.append(Path(path))
            return fd, path

        monkeypatch.setattr("tempfile.mkstemp", tracking_mkstemp)
        monkeypatch.setattr(
            subprocess,
            "run",
            lambda *a, **kw: (_ for _ in ()).throw(subprocess.CalledProcessError(1, "ffmpeg")),
        )

        result = player.load(str(input_audio))
        assert result is False
        assert created_temps, "Expected FFmpeg fallback to create a temp .opus file"
        for p in created_temps:
            assert not p.exists(), f"Temp .opus file {p} leaked after FFmpeg failure"


class TestPhase3BPlayerHotkeysTaskbarTracker:
    """Tests for Phase 3B VAD, HotKeyManager, Taskbar, ListeningTracker, PlayerWidget, Main."""

    @pytest.mark.xfail(reason="Phase 3B #29: load_settings passes int 0..100 directly to set_vad_* instead of / 100.0")
    def test_vad_settings_converted_from_percent_to_float(self):
        src_text = Path("src/main.py").read_text(encoding="utf-8")
        assert "self.vad_threshold / 100.0" in src_text or "vad_threshold / 100" in src_text

    @pytest.mark.xfail(reason="Phase 3B #33: TaskbarThumbnailButtons recreated on every showEvent and lacks cleanup()")
    def test_taskbar_thumbnail_buttons_cleanup_and_single_init(self):
        from taskbar_progress import TaskbarThumbnailButtons
        assert hasattr(TaskbarThumbnailButtons, "cleanup"), "TaskbarThumbnailButtons must implement cleanup()"
        src_main = Path("src/main.py").read_text(encoding="utf-8")
        # Should guard against recreating thumbnail_buttons on repeated showEvent
        assert "self.thumbnail_buttons is None" in src_main or "not self.thumbnail_buttons" in src_main

    @pytest.mark.xfail(reason="Phase 3B #34 & #60: WM_APPCOMMAND uses 0xFFFF mask instead of 0x0FFF; unregister_all uses stale winId")
    def test_hotkeys_appcommand_mask_and_saved_hwnd(self):
        from hotkeys import HotKeyManager
        # Test WM_APPCOMMAND with device bits (e.g. FAPPCOMMAND_OEM = 0x8000) + APPCOMMAND_MEDIA_PLAY_PAUSE (14)
        mgr = HotKeyManager.__new__(HotKeyManager)
        received = []
        mgr.process_command = lambda cmd: received.append(cmd) or True

        lparam = ((0x8000 | 14) << 16)
        msg = SimpleNamespace(message=0x0319, lParam=lparam, wParam=0)
        mgr.handle_native_event(msg)
        assert received == [14]

    @pytest.mark.xfail(reason="Phase 3B #35: ListeningTracker counts pauses <30s and uses datetime.now() instead of monotonic")
    def test_listening_tracker_does_not_count_pause_time(self, tmp_path, monkeypatch):
        db = MagicMock()
        db.create_listening_session.return_value = 1
        tracker = ListeningTracker(db)
        tracker.start_session(1, speed=1.0)

        t = [100.0]
        monkeypatch.setattr("time.monotonic", lambda: t[0], raising=False)

        # Simulate playing 5 seconds
        tracker.update_session(True, 1.0)
        t[0] += 5.0
        tracker.update_session(True, 1.0)
        assert tracker.accumulated_seconds == pytest.approx(5.0, abs=0.5)

        # Pause for 15 seconds (< 30s)
        tracker.pause_session()
        t[0] += 15.0
        tracker.update_session(True, 1.0)
        # Should NOT have added the 15s pause
        assert tracker.accumulated_seconds < 6.0

    @pytest.mark.xfail(reason="Phase 3B #36: bookmark jump on URL stream calls set_position while chan==0")
    def test_bookmark_jump_sets_url_load_context_saved_position(self):
        src_player = Path("src/player.py").read_text(encoding="utf-8")
        # Check jump_to_bookmark or on_bookmark_selected handles URL streams via _url_load_context
        idx = src_player.find("def jump_to_bookmark")
        if idx == -1:
            idx = src_player.find("set_position(time_pos)")
        snippet = src_player[max(0, idx - 400):idx + 600]
        assert "_url_load_context" in snippet

    @pytest.mark.xfail(reason="Phase 3B #37: update restart calls QApplication.quit() instead of self.close()")
    def test_update_restart_calls_self_close(self):
        src_main = Path("src/main.py").read_text(encoding="utf-8")
        idx = src_main.find("on_update_restart")
        if idx == -1:
            idx = src_main.find("QApplication.quit()")
        snippet = src_main[max(0, idx - 200):idx + 500]
        assert "QApplication.quit()" not in snippet

    @pytest.mark.xfail(reason="Phase 3B #38: PlayerWidget.update_texts resets presets and rewrites settings")
    def test_player_update_texts_does_not_reset_presets(self):
        src_player = Path("src/player.py").read_text(encoding="utf-8")
        idx = src_player.rfind("def update_texts(self)")
        snippet = src_player[idx:]
        assert "on_deesser_preset_changed(" not in snippet
        assert "on_compressor_preset_changed(" not in snippet

    @pytest.mark.xfail(reason="Phase 3B #59: division by speed without zero guard in player.py:1601")
    def test_player_speed_zero_division_guard(self):
        src_player = Path("src/player.py").read_text(encoding="utf-8")
        idx = src_player.find("time_left =")
        snippet = src_player[max(0, idx - 120):idx + 120]
        assert "speed <= 0" in snippet or "speed > 0" in snippet or "max(" in snippet

    @pytest.mark.xfail(reason="Phase 3B #60 & 2.5 polish: volume_boost save, UpdateDownloadThread super().finished, _ORPHAN_TRANSLATION_WORKERS")
    def test_phase3b_polish_items(self):
        src_update = Path("src/update_dialog.py").read_text(encoding="utf-8")
        src_sub = Path("src/subtitle_translator.py").read_text(encoding="utf-8")
        assert "self._cancelled" in src_update
        assert "_ORPHAN_TRANSLATION_WORKERS" in src_sub

    @pytest.mark.xfail(reason="Phase 3B #60: ClickableSlider.mousePressEvent calls super().mousePressEvent after handling LeftButton")
    def test_clickable_slider_does_not_double_handle_left_click(self, monkeypatch):
        import os
        from PyQt6.QtCore import QPointF, Qt
        from PyQt6.QtGui import QMouseEvent
        from PyQt6.QtWidgets import QApplication, QSlider
        from player import ClickableSlider

        app = QApplication.instance()
        if app is None:
            os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
            app = QApplication([])

        slider = ClickableSlider(Qt.Orientation.Horizontal)
        slider.setRange(0, 100)
        slider.resize(200, 30)

        super_calls = []
        monkeypatch.setattr(QSlider, "mousePressEvent", lambda self, ev: super_calls.append(ev.button()))

        ev = QMouseEvent(
            QMouseEvent.Type.MouseButtonPress,
            QPointF(100.0, 15.0),
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
        slider.mousePressEvent(ev)
        assert super_calls == [], "LeftButton click should not fall through to QSlider.mousePressEvent"

    @pytest.mark.xfail(reason="Phase 3B #60: volume_boost signals in main.py do not trigger save_settings")
    def test_volume_boost_signals_connected_to_save_settings(self):
        src_main = Path("src/main.py").read_text(encoding="utf-8")
        assert "volume_boost_changed" in src_main
        idx = src_main.find("volume_boost_changed")
        snippet = src_main[idx:idx + 300]
        assert "save_settings" in snippet

    @pytest.mark.xfail(reason="Phase 3B #60: HotKeyManager.unregister_all uses stale widget.winId() instead of saved HWND")
    def test_hotkey_manager_unregister_all_uses_saved_hwnd(self, monkeypatch):
        from hotkeys import HotKeyManager
        mgr = HotKeyManager.__new__(HotKeyManager)
        mgr.registered_ids = [1]
        mgr._hwnd = 12345
        mgr.window = MagicMock()
        mgr.window.winId.return_value = 99999  # stale / changed HWND

        unreg_hwnds = []
        import hotkeys as hk_mod
        monkeypatch.setattr(hk_mod.user32, "UnregisterHotKey", lambda hwnd, hid: unreg_hwnds.append(hwnd) or True)
        mgr.unregister_all()
        assert unreg_hwnds == [12345]
