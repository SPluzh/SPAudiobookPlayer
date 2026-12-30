"""Characterization tests for BassPlayer (Section 3.0 Safety Net)."""

import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

import bass_player as bp_mod
from bass_player import BassPlayer


def _make_player(monkeypatch):
    player = BassPlayer.__new__(BassPlayer)
    player.initialized = True
    player.chan = 100
    player.chan0 = 101
    player.has_fx = True
    player._chan_has_fx = True
    player.has_vst = True
    player.is_url = False
    player.temp_file = None
    player.vol_pos = 80
    player.speed_pos = 20
    player._applied_speed_pos = 20
    player.pitch_pos = 0
    player.pitch_enabled = False
    player.mono_enabled = False
    player.mono_dsp_handle = 0
    player.volume_boost_enabled = False
    player.volume_boost_level = 1.5
    player.noise_suppression_enabled = False
    player.noise_suppression_handle = 0
    player.vad_threshold = 0.5
    player.vad_grace_period = 0.2
    player.vad_retroactive_grace = 0.1
    player.deesser_enabled = False
    player.deesser_handle = 0
    player.deesser_preset = 1
    player.compressor_enabled = False
    player.compressor_handle = 0
    player.compressor_preset = 1
    player.end_callback = None
    player.sync_proc = None
    player._load_generation = 0
    player._stream_load_thread = None
    player._orphaned_threads = []
    player._mono_dsp_callback_ref = MagicMock()
    player._sync_callback_ref = MagicMock()
    player._all_plugins_loaded = True
    player._sync_handle = 0

    monkeypatch.setattr(bp_mod.bass, "BASS_ChannelPlay", MagicMock(return_value=True), raising=False)
    monkeypatch.setattr(bp_mod.bass, "BASS_ChannelPause", MagicMock(return_value=True), raising=False)
    monkeypatch.setattr(bp_mod.bass, "BASS_ChannelStop", MagicMock(return_value=True), raising=False)
    monkeypatch.setattr(bp_mod.bass, "BASS_ChannelIsActive", MagicMock(return_value=1), raising=False)
    monkeypatch.setattr(bp_mod.bass, "BASS_ChannelGetPosition", MagicMock(return_value=1000), raising=False)
    monkeypatch.setattr(bp_mod.bass, "BASS_ChannelSetPosition", MagicMock(return_value=True), raising=False)
    monkeypatch.setattr(bp_mod.bass, "BASS_ChannelGetLength", MagicMock(return_value=10000), raising=False)
    monkeypatch.setattr(bp_mod.bass, "BASS_ChannelBytes2Seconds", MagicMock(return_value=42.5), raising=False)
    monkeypatch.setattr(bp_mod.bass, "BASS_ChannelSeconds2Bytes", MagicMock(return_value=4250), raising=False)
    monkeypatch.setattr(bp_mod.bass, "BASS_ChannelSetAttribute", MagicMock(return_value=True), raising=False)
    monkeypatch.setattr(bp_mod.bass, "BASS_ChannelSetDSP", MagicMock(return_value=555), raising=False)
    monkeypatch.setattr(bp_mod.bass, "BASS_ChannelRemoveDSP", MagicMock(return_value=True), raising=False)
    monkeypatch.setattr(bp_mod.bass, "BASS_StreamFree", MagicMock(return_value=True), raising=False)
    monkeypatch.setattr(bp_mod.bass, "BASS_ChannelSetSync", MagicMock(return_value=1), raising=False)
    monkeypatch.setattr(bp_mod.bass, "BASS_ChannelRemoveSync", MagicMock(return_value=True), raising=False)
    return player


def test_load_and_unload_local_file(tmp_path, monkeypatch):
    audio = tmp_path / "01.mp3"
    audio.write_bytes(b"ID3" + b"\x00" * 32)
    player = _make_player(monkeypatch)
    player.chan = 0
    player.chan0 = 0
    player.has_fx = False

    monkeypatch.setattr(player, "ensure_plugin_for_file", lambda fp: None)
    monkeypatch.setattr(bp_mod.bass, "BASS_StreamCreateFile", MagicMock(return_value=200), raising=False)
    monkeypatch.setattr(player, "apply_attributes", lambda: None)

    assert player.load(str(audio)) is True
    assert player.chan == 200

    player.unload()
    assert player.chan == 0
    assert player.chan0 == 0


def test_play_pause_stop_is_playing(monkeypatch):
    player = _make_player(monkeypatch)
    player.play()
    bp_mod.bass.BASS_ChannelPlay.assert_called_once()
    assert player.is_playing() is True

    player.pause()
    bp_mod.bass.BASS_ChannelPause.assert_called_once()

    player.stop()
    bp_mod.bass.BASS_ChannelStop.assert_called_once()


def test_position_duration_and_rewind(monkeypatch):
    player = _make_player(monkeypatch)
    assert player.get_position() == pytest.approx(42.5)
    assert player.get_duration() == pytest.approx(42.5)
    assert player.set_position(15.0) is True
    bp_mod.bass.BASS_ChannelSetPosition.assert_called()

    player.rewind(10.0)
    bp_mod.bass.BASS_ChannelSeconds2Bytes.assert_called()


def test_volume_boost_speed_and_pitch(monkeypatch):
    player = _make_player(monkeypatch)
    monkeypatch.setattr(player, "apply_attributes", MagicMock())

    player.set_volume(65)
    assert player.vol_pos == 65

    player.set_volume_boost(True)
    assert player.volume_boost_enabled is True
    player.set_volume_boost_level(2.0)
    assert player.volume_boost_level == pytest.approx(2.0)

    player.set_speed(30)
    assert player.speed_pos == 30

    player.set_pitch(2.5)
    assert player.pitch_pos == pytest.approx(2.5)
    player.set_pitch_enabled(True)
    assert player.pitch_enabled is True


def test_speed_and_pitch_use_separate_bass_attributes(monkeypatch):
    player = _make_player(monkeypatch)
    player.set_pitch_enabled(True)
    player.set_pitch(2.5)
    setters = bp_mod.bass.BASS_ChannelSetAttribute
    assert any(args[1] == bp_mod.BASS_ATTRIB_TEMPO_PITCH and args[2].value == 2.5
               for args, _ in setters.call_args_list)
    setters.reset_mock()
    assert player.set_speed(25)
    args = setters.call_args.args
    assert args[1] == bp_mod.BASS_ATTRIB_TEMPO and args[2].value == 25
    assert setters.call_count == 1
    assert player.pitch_pos == 2.5


def test_speed_survives_fx_fallback_and_url_reopen(tmp_path, monkeypatch):
    audio = tmp_path / "test.mp3"
    audio.write_bytes(b"ID3")
    player = _make_player(monkeypatch)
    player.chan = player.chan0 = 0
    monkeypatch.setattr(player, "ensure_plugin_for_file", lambda fp: None)
    monkeypatch.setattr(player, "apply_attributes", MagicMock())
    monkeypatch.setattr(bp_mod.bass, "BASS_StreamCreateFile", MagicMock(return_value=200))
    tempo_create = MagicMock(side_effect=[0, 300, 0, 400])
    monkeypatch.setattr(bp_mod.bass_fx, "BASS_FX_TempoCreate", tempo_create)
    monkeypatch.setattr(bp_mod.bass, "BASS_StreamCreateURL", MagicMock(return_value=201))

    assert player.set_speed(25)
    assert player.load(str(audio))
    assert player.has_fx and not player.speed_available
    assert player.speed == 1.25 and player.effective_speed == 1.0
    assert player.load(str(audio))
    assert player.speed_available and player.effective_speed == 1.25

    player.unload()
    player._pending_url = "https://example.test/book"
    player._on_url_ready_cb = MagicMock()
    player._on_url_error_cb = MagicMock()
    player._finish_url_load(301, player._load_generation)
    assert player.has_fx and not player.speed_available
    assert player.speed == 1.25 and player.effective_speed == 1.0
    player.unload()
    player._finish_url_load(302, player._load_generation - 1)
    assert player.chan == 0
    player._finish_url_load(303, player._load_generation)
    assert player.speed_available and player.effective_speed == 1.25


def test_vad_and_presets(monkeypatch):
    player = _make_player(monkeypatch)
    player.set_vad_threshold(0.75)
    assert player.vad_threshold == pytest.approx(0.75)
    player.set_vad_grace_period(0.4)
    assert player.vad_grace_period == pytest.approx(0.4)
    player.set_retroactive_grace(0.25)
    assert player.vad_retroactive_grace == pytest.approx(0.25)

    player.set_deesser_preset(2)
    assert player.deesser_preset == 2
    player.set_compressor_preset(0)
    assert player.compressor_preset == 0


def test_mono_dsp_attach_and_remove(monkeypatch):
    player = _make_player(monkeypatch)
    player.set_mono_enabled(True)
    assert player.mono_enabled is True

    player.set_mono_enabled(False)
    assert player.mono_enabled is False


@pytest.mark.skipif(sys.platform != "win32", reason="Windows VST only")
def test_vst_noise_suppression_attach_and_remove(tmp_path, monkeypatch):
    player = _make_player(monkeypatch)
    vst_dir = tmp_path / "vst"
    vst_dir.mkdir()
    (vst_dir / "rnnoise_x64.dll").write_bytes(b"MZ")

    monkeypatch.setattr(bp_mod, "get_base_path", lambda: tmp_path, raising=False)
    monkeypatch.setattr(bp_mod, "bass_vst", MagicMock(
        BASS_VST_ChannelSetDSP=MagicMock(return_value=777),
        BASS_VST_ChannelRemoveDSP=MagicMock(return_value=True),
        BASS_VST_SetParam=MagicMock(return_value=True),
        BASS_VST_GetParamCount=MagicMock(return_value=4),
    ), raising=False)

    player.has_vst = True
    player.noise_suppression_enabled = True
    player.apply_noise_suppression()
    assert player.noise_suppression_handle == 777

    player.noise_suppression_enabled = False
    player.apply_noise_suppression()
    assert player.noise_suppression_handle == 0


def test_url_async_ready_and_error_callbacks(monkeypatch):
    player = _make_player(monkeypatch)
    player.chan = 0
    player.chan0 = 0
    player.has_fx = False
    ready = MagicMock()
    err = MagicMock()

    class FakeThread:
        def __init__(self, url, flags):
            self.stream_ready = MagicMock()
            self.stream_error = MagicMock()
            self.finished = MagicMock()
        def start(self):
            pass
        def isRunning(self):
            return False

    monkeypatch.setattr(bp_mod, "StreamLoadThread", FakeThread)
    monkeypatch.setattr(bp_mod.bass, "BASS_StreamCreateURL", MagicMock(return_value=999), raising=False)
    monkeypatch.setattr(player, "unload", lambda: None)

    player.load_url_async("https://example.com/a.mp3", ready, err)
    gen = player._load_generation
    monkeypatch.setattr(player, "apply_attributes", lambda: None)

    player._finish_url_load(999, generation=gen)
    ready.assert_called_once()

    player._on_url_error_cb = err
    player._load_generation = gen + 1
    player._on_url_load_failed("https://example.com/a.mp3", generation=gen + 1)
    err.assert_called_once()
