"""Characterization tests for HotKeyManager and TaskbarThumbnailButtons (Section 3.0 Safety Net)."""

import sys
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

import hotkeys as hk_mod
from hotkeys import HotKeyManager
from taskbar_progress import TaskbarThumbnailButtons


@pytest.mark.skipif(sys.platform != "win32", reason="Windows-only native event handling")
def test_hotkey_manager_wm_appcommand_and_wm_hotkey(monkeypatch):
    monkeypatch.setattr(hk_mod, "QShortcut", MagicMock())
    win = MagicMock()
    mgr = HotKeyManager(win, defer_global=True)

    # Standard APPCOMMAND_MEDIA_PLAY_PAUSE (14) without OEM device bits
    msg = SimpleNamespace(message=hk_mod.WM_APPCOMMAND, lParam=(14 << 16), wParam=0)
    assert mgr.handle_native_event(msg) is True
    win.toggle_play.assert_called_once()

    # WM_HOTKEY HOTKEY_ID_PLAY_PAUSE -> toggle_play
    msg_hk = SimpleNamespace(message=hk_mod.WM_HOTKEY, wParam=hk_mod.HOTKEY_ID_PLAY_PAUSE, lParam=0)
    assert mgr.handle_native_event(msg_hk) is True
    assert win.toggle_play.call_count == 2


@pytest.mark.skipif(sys.platform != "win32", reason="Windows-only user32 hotkeys")
def test_hotkey_manager_register_and_unregister(monkeypatch):
    monkeypatch.setattr(hk_mod, "QShortcut", MagicMock())
    win = MagicMock()
    win.winId.return_value = 54321
    mgr = HotKeyManager(win, defer_global=True)

    monkeypatch.setattr(hk_mod.user32, "RegisterHotKey", MagicMock(return_value=True))
    monkeypatch.setattr(hk_mod.user32, "UnregisterHotKey", MagicMock(return_value=True))

    mgr.register_global_hotkeys()
    assert mgr._global_hotkeys_registered is True
    assert hk_mod.user32.RegisterHotKey.call_count == 4

    mgr.unregister_all()
    assert mgr._global_hotkeys_registered is False
    assert hk_mod.user32.UnregisterHotKey.call_count == 4


@pytest.mark.skipif(sys.platform != "win32", reason="Windows-only COM taskbar")
def test_taskbar_thumbnail_buttons_add_and_update(tmp_path, monkeypatch):
    taskbar = MagicMock()
    taskbar.ThumbBarAddButtons.return_value = 0
    taskbar.ThumbBarUpdateButtons.return_value = 0

    btns = TaskbarThumbnailButtons(taskbar, 12345, tmp_path)
    monkeypatch.setattr(btns, "_get_hicon", lambda name: 100 + len(name))

    btns.add_buttons()
    taskbar.ThumbBarAddButtons.assert_called_once()
    assert btns._buttons_added is True

    btns.update_play_state(True)
    assert btns._is_playing is True
    taskbar.ThumbBarUpdateButtons.assert_called_once()

    btns.refresh_icons()
    assert taskbar.ThumbBarUpdateButtons.call_count == 2
