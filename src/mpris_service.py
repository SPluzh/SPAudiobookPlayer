"""
MPRIS2 D-Bus integration for Linux desktop environments (GNOME, KDE, XFCE, etc.).
Exposes org.mpris.MediaPlayer2 and org.mpris.MediaPlayer2.Player on the session bus.
"""
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from PyQt6.QtCore import QObject, pyqtClassInfo, pyqtProperty, pyqtSignal, pyqtSlot

QTDBUS_AVAILABLE = False
if sys.platform.startswith("linux"):
    try:
        from PyQt6.QtDBus import (
            QDBusAbstractAdaptor,
            QDBusConnection,
            QDBusMessage,
            QDBusObjectPath,
            QDBusVariant,
        )
        QTDBUS_AVAILABLE = True
    except ImportError:
        QTDBUS_AVAILABLE = False


MPRIS_SERVICE_NAME = "org.mpris.MediaPlayer2.sp-audiobook-player"
MPRIS_OBJECT_PATH = "/org/mpris/MediaPlayer2"
MPRIS_ROOT_INTERFACE = "org.mpris.MediaPlayer2"
MPRIS_PLAYER_INTERFACE = "org.mpris.MediaPlayer2.Player"


def is_desktop_media_keys_active() -> bool:
    """Return True if GNOME or KDE media-keys daemon is active on the D-Bus session bus."""
    if not QTDBUS_AVAILABLE:
        return False
    try:
        bus = QDBusConnection.sessionBus()
        if not bus.isConnected():
            return False
        iface = bus.interface()
        if not iface:
            return False
        for service in ("org.gnome.SettingsDaemon.MediaKeys", "org.kde.kglobalaccel"):
            reply = iface.isServiceRegistered(service)
            if reply.isValid() and bool(reply.value()):
                return True
    except Exception:
        pass
    return False


if QTDBUS_AVAILABLE:

    @pyqtClassInfo("D-Bus Interface", MPRIS_ROOT_INTERFACE)
    class _MPRISRootAdaptor(QDBusAbstractAdaptor):

        def __init__(self, service: "MPRISService"):
            super().__init__(service)
            self._service = service

        @pyqtProperty(bool)
        def CanQuit(self) -> bool:
            return True

        @pyqtProperty(bool)
        def CanRaise(self) -> bool:
            return True

        @pyqtProperty(bool)
        def HasTrackList(self) -> bool:
            return False

        @pyqtProperty(str)
        def Identity(self) -> str:
            return "SP Audiobook Player"

        @pyqtProperty(str)
        def DesktopEntry(self) -> str:
            return "sp-audiobook-player"

        @pyqtProperty("QStringList")
        def SupportedUriSchemes(self) -> List[str]:
            return ["file"]

        @pyqtProperty("QStringList")
        def SupportedMimeTypes(self) -> List[str]:
            return [
                "audio/mpeg",
                "audio/mp4",
                "audio/ogg",
                "audio/flac",
                "audio/opus",
                "audio/wav",
                "audio/x-ape",
            ]

        @pyqtSlot()
        def Raise(self):
            self._service.raise_window()

        @pyqtSlot()
        def Quit(self):
            self._service.quit_app()

    @pyqtClassInfo("D-Bus Interface", MPRIS_PLAYER_INTERFACE)
    class _MPRISPlayerAdaptor(QDBusAbstractAdaptor):

        Seeked = pyqtSignal("qlonglong")

        def __init__(self, service: "MPRISService"):
            super().__init__(service)
            self._service = service

        @pyqtProperty(str)
        def PlaybackStatus(self) -> str:
            return self._service.get_playback_status()

        @pyqtProperty(str)
        def LoopStatus(self) -> str:
            return "None"

        @pyqtProperty(float)
        def Rate(self) -> float:
            return self._service.get_rate()

        @Rate.setter
        def Rate(self, value: float):
            self._service.set_rate(value)

        @pyqtProperty(float)
        def MinimumRate(self) -> float:
            return 0.5

        @pyqtProperty(float)
        def MaximumRate(self) -> float:
            return 3.0

        @pyqtProperty(bool)
        def Shuffle(self) -> bool:
            return False

        @pyqtProperty("QVariantMap")
        def Metadata(self) -> Dict[str, Any]:
            return self._service.get_metadata()

        @pyqtProperty(float)
        def Volume(self) -> float:
            return self._service.get_volume()

        @Volume.setter
        def Volume(self, value: float):
            self._service.set_volume(value)

        @pyqtProperty("qlonglong")
        def Position(self) -> int:
            return self._service.get_position_us()

        @pyqtProperty(bool)
        def CanGoNext(self) -> bool:
            return self._service.has_book()

        @pyqtProperty(bool)
        def CanGoPrevious(self) -> bool:
            return self._service.has_book()

        @pyqtProperty(bool)
        def CanPlay(self) -> bool:
            return self._service.has_book()

        @pyqtProperty(bool)
        def CanPause(self) -> bool:
            return self._service.has_book()

        @pyqtProperty(bool)
        def CanSeek(self) -> bool:
            return self._service.has_book()

        @pyqtProperty(bool)
        def CanControl(self) -> bool:
            return True

        @pyqtSlot()
        def Next(self):
            self._service.next_track()

        @pyqtSlot()
        def Previous(self):
            self._service.prev_track()

        @pyqtSlot()
        def Pause(self):
            self._service.pause()

        @pyqtSlot()
        def PlayPause(self):
            self._service.play_pause()

        @pyqtSlot()
        def Stop(self):
            self._service.stop()

        @pyqtSlot()
        def Play(self):
            self._service.play()

        @pyqtSlot("qlonglong")
        def Seek(self, offset_us: int):
            self._service.seek_relative_us(offset_us)

        @pyqtSlot(QDBusObjectPath, "qlonglong")
        def SetPosition(self, track_id: QDBusObjectPath, pos_us: int):
            self._service.set_position_us(track_id.path(), pos_us)


class MPRISService(QObject):
    """MPRIS2 controller registered on the D-Bus session bus on Linux."""

    def __init__(self, window, parent: Optional[QObject] = None):
        super().__init__(parent)
        self.window = window
        self._registered = False
        self._bus = None
        self._root_adaptor = None
        self._player_adaptor = None
        self._last_action_ts = 0.0
        self._last_status = ""
        self._last_track_key = None

        if sys.platform.startswith("linux") and QTDBUS_AVAILABLE:
            self._register()

    @property
    def is_available(self) -> bool:
        return self._registered

    def _register(self):
        try:
            bus = QDBusConnection.sessionBus()
            if not bus.isConnected():
                return
            self._root_adaptor = _MPRISRootAdaptor(self)
            self._player_adaptor = _MPRISPlayerAdaptor(self)
            if not bus.registerObject(
                MPRIS_OBJECT_PATH,
                self,
                QDBusConnection.RegisterOption.ExportAllAdaptors,
            ):
                return
            if not bus.registerService(MPRIS_SERVICE_NAME):
                bus.unregisterObject(MPRIS_OBJECT_PATH)
                return
            self._bus = bus
            self._registered = True
        except Exception as e:
            print(f"MPRIS2 registration skipped: {e}")
            self._registered = False

    def unregister(self):
        if self._registered and self._bus:
            try:
                self._bus.unregisterService(MPRIS_SERVICE_NAME)
                self._bus.unregisterObject(MPRIS_OBJECT_PATH)
            except Exception:
                pass
            self._registered = False

    def _mark_action(self):
        self._last_action_ts = time.monotonic()

    def recently_triggered(self, window_sec: float = 0.2) -> bool:
        """Return True if an MPRIS2 media action ran within window_sec (dedup vs XGrabKey)."""
        return (time.monotonic() - self._last_action_ts) < window_sec

    def has_book(self) -> bool:
        pc = getattr(self.window, "playback_controller", None)
        return bool(pc and getattr(pc, "current_audiobook_path", ""))

    def get_playback_status(self) -> str:
        if not self.has_book():
            return "Stopped"
        player = getattr(self.window, "player", None)
        if player and player.is_playing():
            return "Playing"
        return "Paused"

    def get_rate(self) -> float:
        player = getattr(self.window, "player", None)
        if player:
            try:
                return float(getattr(player, "effective_speed", 1.0) or 1.0)
            except Exception:
                pass
        return 1.0

    def set_rate(self, value: float):
        player = getattr(self.window, "player", None)
        if player and hasattr(player, "set_speed"):
            clamped = max(0.5, min(3.0, float(value)))
            player.set_speed(int(round(clamped * 20)))
            self.emit_properties_changed({"Rate": self.get_rate()})

    def get_volume(self) -> float:
        player = getattr(self.window, "player", None)
        if player and hasattr(player, "volume"):
            try:
                return max(0.0, min(1.0, float(player.volume) / 100.0))
            except Exception:
                pass
        return 1.0

    def set_volume(self, value: float):
        player = getattr(self.window, "player", None)
        if player and hasattr(player, "set_volume"):
            vol = int(round(max(0.0, min(1.0, float(value))) * 100))
            player.set_volume(vol)
            self.emit_properties_changed({"Volume": self.get_volume()})

    def get_position_us(self) -> int:
        player = getattr(self.window, "player", None)
        pc = getattr(self.window, "playback_controller", None)
        if not player:
            return 0
        try:
            pos = float(player.get_position() or 0.0)
            if pc and pc.files_list and 0 <= pc.current_file_index < len(pc.files_list):
                offset = float(pc.files_list[pc.current_file_index].get("start_offset", 0.0) or 0.0)
                pos = max(0.0, pos - offset)
            return int(pos * 1_000_000)
        except Exception:
            return 0

    def _current_track_id(self) -> str:
        pc = getattr(self.window, "playback_controller", None)
        idx = getattr(pc, "current_file_index", 0) if pc else 0
        book_id = getattr(pc, "current_audiobook_id", 0) if pc else 0
        return f"/org/mpris/MediaPlayer2/Track/{book_id or 0}_{max(0, int(idx))}"

    def get_metadata(self) -> Dict[str, Any]:
        if not QTDBUS_AVAILABLE:
            return {}
        track_path = self._current_track_id()
        meta: Dict[str, Any] = {
            "mpris:trackid": QDBusObjectPath(track_path),
        }
        pc = getattr(self.window, "playback_controller", None)
        if not pc or not pc.current_audiobook_path:
            return meta

        title = pc.get_audiobook_title() if hasattr(pc, "get_audiobook_title") else ""
        chapter_title = ""
        duration_sec = 0.0
        if pc.files_list and 0 <= pc.current_file_index < len(pc.files_list):
            finfo = pc.files_list[pc.current_file_index]
            chapter_title = finfo.get("title") or Path(finfo.get("path", "")).stem
            duration_sec = float(finfo.get("duration", 0.0) or 0.0)
        if duration_sec <= 0:
            player = getattr(self.window, "player", None)
            if player:
                try:
                    duration_sec = float(player.get_duration() or 0.0)
                except Exception:
                    duration_sec = 0.0

        meta["xesam:title"] = chapter_title or title or "SP Audiobook Player"
        meta["xesam:album"] = title or "SP Audiobook Player"
        meta["mpris:length"] = int(max(0.0, duration_sec) * 1_000_000)

        author = getattr(pc, "current_author", "") or ""
        if author:
            meta["xesam:artist"] = [author]

        cover_path = getattr(pc, "current_cover_path", "") or ""
        if cover_path and Path(cover_path).exists():
            meta["mpris:artUrl"] = Path(cover_path).resolve().as_uri()
        return meta

    def emit_properties_changed(self, changed: Dict[str, Any]):
        if not self._registered or not self._bus or not changed:
            return
        try:
            msg = QDBusMessage.createSignal(
                MPRIS_OBJECT_PATH,
                "org.freedesktop.DBus.Properties",
                "PropertiesChanged",
            )
            msg.setArguments([MPRIS_PLAYER_INTERFACE, changed, []])
            self._bus.send(msg)
        except Exception:
            pass

    def sync_state(self):
        """Emit PropertiesChanged when playback status or active track changes."""
        if not self._registered:
            return
        status = self.get_playback_status()
        pc = getattr(self.window, "playback_controller", None)
        track_key = (
            getattr(pc, "current_audiobook_path", ""),
            getattr(pc, "current_file_index", -1),
        )
        changed: Dict[str, Any] = {}
        if status != self._last_status:
            self._last_status = status
            changed["PlaybackStatus"] = status
        if track_key != self._last_track_key:
            self._last_track_key = track_key
            changed["Metadata"] = self.get_metadata()
            has_b = self.has_book()
            changed["CanPlay"] = has_b
            changed["CanPause"] = has_b
            changed["CanGoNext"] = has_b
            changed["CanGoPrevious"] = has_b
            changed["CanSeek"] = has_b
        if changed:
            self.emit_properties_changed(changed)

    def raise_window(self):
        if not self.window:
            return
        if self.window.isMinimized():
            self.window.showNormal()
        else:
            self.window.show()
        self.window.raise_()
        self.window.activateWindow()

    def quit_app(self):
        if self.window:
            self.window.close()

    def play_pause(self):
        self._mark_action()
        if self.window and hasattr(self.window, "toggle_play"):
            self.window.toggle_play()
            self.sync_state()

    def play(self):
        self._mark_action()
        player = getattr(self.window, "player", None)
        if self.window and player and not player.is_playing():
            self.window.toggle_play()
            self.sync_state()

    def pause(self):
        self._mark_action()
        player = getattr(self.window, "player", None)
        if self.window and player and player.is_playing():
            self.window.toggle_play()
            self.sync_state()

    def stop(self):
        self._mark_action()
        player = getattr(self.window, "player", None)
        if self.window and player and player.is_playing():
            self.window.toggle_play()
            self.sync_state()

    def next_track(self):
        self._mark_action()
        if self.window and hasattr(self.window, "on_next_clicked"):
            self.window.on_next_clicked()
            self.sync_state()

    def prev_track(self):
        self._mark_action()
        if self.window and hasattr(self.window, "on_prev_clicked"):
            self.window.on_prev_clicked()
            self.sync_state()

    def seek_relative_us(self, offset_us: int):
        pc = getattr(self.window, "playback_controller", None)
        if pc and hasattr(pc, "rewind"):
            pc.rewind(offset_us / 1_000_000.0)
            if self._player_adaptor:
                self._player_adaptor.Seeked.emit(self.get_position_us())

    def set_position_us(self, track_id: str, pos_us: int):
        if track_id != self._current_track_id():
            return
        pc = getattr(self.window, "playback_controller", None)
        player = getattr(self.window, "player", None)
        if not pc or not player:
            return
        offset = 0.0
        if pc.files_list and 0 <= pc.current_file_index < len(pc.files_list):
            offset = float(pc.files_list[pc.current_file_index].get("start_offset", 0.0) or 0.0)
        target = offset + max(0.0, pos_us / 1_000_000.0)
        player.set_position(target)
        if self._player_adaptor:
            self._player_adaptor.Seeked.emit(self.get_position_us())
