"""Phase 3B performance benchmarks: 100 slider ticks (apply_attributes & save_appearance_colors)."""

import configparser
import time
from unittest.mock import MagicMock

import bass_player as bp_mod
from bass_player import BassPlayer


class TestPhase3BBenchmarks:
    """Baseline and post-fix benchmarks for Phase 3B (#48, #49)."""

    def test_benchmark_100_slider_ticks_apply_attributes(self, monkeypatch):
        player = BassPlayer.__new__(BassPlayer)
        player.chan = 100
        player.has_fx = True
        player._chan_has_fx = True
        player.vol_pos = 50
        player.volume_boost_enabled = False
        player.volume_boost_level = 1.5
        player.speed_pos = 20
        player.pitch_pos = 0
        player.pitch_enabled = False

        effect_reloads = 0
        monkeypatch.setattr(bp_mod.bass, "BASS_ChannelSetAttribute", lambda *a: True, raising=False)

        def count_reload():
            nonlocal effect_reloads
            effect_reloads += 1

        monkeypatch.setattr(player, "apply_noise_suppression", count_reload)
        monkeypatch.setattr(player, "apply_deesser", count_reload)
        monkeypatch.setattr(player, "apply_compressor", count_reload)
        monkeypatch.setattr(player, "apply_mono", lambda: None)

        t0 = time.perf_counter()
        for v in range(100):
            player.vol_pos = v
            player.apply_attributes()
        elapsed = time.perf_counter() - t0

        print(f"\n[bench:phase3b] 100 apply_attributes ticks: {elapsed:.6f}s, effect_reloads={effect_reloads}")
        assert elapsed < 2.0

    def test_benchmark_100_config_writes_sim_save_appearance(self, tmp_path):
        ini_path = tmp_path / "settings.ini"
        cfg = configparser.ConfigParser()
        cfg["Appearance"] = {f"color_{i}": "#ffffff" for i in range(35)}

        writes = 0
        t0 = time.perf_counter()
        # Simulate current unbatched pattern (35 writes per call * 3 calls ~ 105 writes)
        for _ in range(100):
            with open(ini_path, "w", encoding="utf-8") as f:
                cfg.write(f)
            writes += 1
        elapsed = time.perf_counter() - t0

        print(f"\n[bench:phase3b] 100 settings.ini writes: {elapsed:.4f}s, writes={writes}")
        assert elapsed < 5.0
