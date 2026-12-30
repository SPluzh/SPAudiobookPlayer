import os
import sys
import ctypes
from PyQt6.QtGui import QShortcut, QKeySequence
from PyQt6.QtCore import Qt, QObject, QTimer
from PyQt6.QtWidgets import QAbstractSlider

# Windows-specific constants for multimedia keys (WM_APPCOMMAND)
WM_APPCOMMAND = 0x0319
WM_HOTKEY = 0x0312

# Multimedia commands (via WM_APPCOMMAND)
APPCOMMAND_MEDIA_NEXTTRACK = 11
APPCOMMAND_MEDIA_PREVTRACK = 12
APPCOMMAND_MEDIA_STOP = 13
APPCOMMAND_MEDIA_PLAY_PAUSE = 14
APPCOMMAND_MEDIA_PLAY = 46
APPCOMMAND_MEDIA_PAUSE = 47

# Virtual key codes (via WM_HOTKEY)
VK_MEDIA_NEXT_TRACK = 0xB0
VK_MEDIA_PREV_TRACK = 0xB1
VK_MEDIA_STOP = 0xB2
VK_MEDIA_PLAY_PAUSE = 0xB3

# Hotkey IDs
HOTKEY_ID_PLAY_PAUSE = 101
HOTKEY_ID_NEXT = 102
HOTKEY_ID_PREV = 103
HOTKEY_ID_STOP = 104

# X11 multimedia keysyms (XF86Audio*)
XF86XK_AUDIO_PLAY = 0x1008FF14
XF86XK_AUDIO_STOP = 0x1008FF15
XF86XK_AUDIO_PREV = 0x1008FF16
XF86XK_AUDIO_NEXT = 0x1008FF17
XF86XK_AUDIO_PAUSE = 0x1008FF31
X11_LOCK_MASK = 2
X11_MOD2_MASK = 16
X11_GRAB_MODE_ASYNC = 1
X11_KEY_PRESS = 2

# Load User32 for HotKey functions on Windows
if sys.platform == "win32":
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
    user32.RegisterHotKey.restype = wintypes.BOOL
    user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.UnregisterHotKey.restype = wintypes.BOOL
    _x11 = None
else:
    user32 = None
    _x11 = None


class _XKeyEvent(ctypes.Structure):
    _fields_ = [
        ("type", ctypes.c_int),
        ("serial", ctypes.c_ulong),
        ("send_event", ctypes.c_int),
        ("display", ctypes.c_void_p),
        ("window", ctypes.c_ulong),
        ("root", ctypes.c_ulong),
        ("subwindow", ctypes.c_ulong),
        ("time", ctypes.c_ulong),
        ("x", ctypes.c_int),
        ("y", ctypes.c_int),
        ("x_root", ctypes.c_int),
        ("y_root", ctypes.c_int),
        ("state", ctypes.c_uint),
        ("keycode", ctypes.c_uint),
        ("same_screen", ctypes.c_int),
    ]


class _XEvent(ctypes.Union):
    _fields_ = [
        ("type", ctypes.c_int),
        ("xkey", _XKeyEvent),
        ("pad", ctypes.c_long * 24),
    ]


_X11_ERROR_HANDLER_TYPE = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p)


def _safe_x11_error_handler(_display, _error_event) -> int:
    """Ignore non-fatal X11 errors such as BadAccess when a media key is already grabbed."""
    return 0


_SAFE_X11_ERROR_CB = _X11_ERROR_HANDLER_TYPE(_safe_x11_error_handler)


def _load_x11():
    """Lazily load libX11.so.6 for XGrabKey fallback on minimal X11 WMs."""
    global _x11
    if _x11 is not None:
        return _x11
    try:
        lib = ctypes.CDLL("libX11.so.6")
        lib.XOpenDisplay.argtypes = [ctypes.c_char_p]
        lib.XOpenDisplay.restype = ctypes.c_void_p
        lib.XCloseDisplay.argtypes = [ctypes.c_void_p]
        lib.XCloseDisplay.restype = ctypes.c_int
        lib.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
        lib.XDefaultRootWindow.restype = ctypes.c_ulong
        lib.XKeysymToKeycode.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
        lib.XKeysymToKeycode.restype = ctypes.c_uint
        lib.XGrabKey.argtypes = [
            ctypes.c_void_p,
            ctypes.c_int,
            ctypes.c_uint,
            ctypes.c_ulong,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
        ]
        lib.XGrabKey.restype = ctypes.c_int
        lib.XUngrabKey.argtypes = [
            ctypes.c_void_p,
            ctypes.c_int,
            ctypes.c_uint,
            ctypes.c_ulong,
        ]
        lib.XUngrabKey.restype = ctypes.c_int
        lib.XSync.argtypes = [ctypes.c_void_p, ctypes.c_int]
        lib.XSync.restype = ctypes.c_int
        lib.XSetErrorHandler.argtypes = [_X11_ERROR_HANDLER_TYPE]
        lib.XSetErrorHandler.restype = ctypes.c_void_p
        lib.XPending.argtypes = [ctypes.c_void_p]
        lib.XPending.restype = ctypes.c_int
        lib.XNextEvent.argtypes = [ctypes.c_void_p, ctypes.POINTER(_XEvent)]
        lib.XNextEvent.restype = ctypes.c_int
        _x11 = lib
    except Exception:
        _x11 = None
    return _x11


class HotKeyManager(QObject):
    """
    Manages application-wide hotkeys and global multimedia keys.
    """

    def __init__(self, window, defer_global: bool = False):
        """
        Initialize the hotkey manager.

        Args:
            window: The main application window (AudiobookPlayerWindow)
            defer_global: If True, skip register_global_hotkeys() until called explicitly
                          (avoids forcing native HWND creation before window.show()).
        """
        super().__init__()
        self.window = window
        self._global_hotkeys_registered = False
        self._x11_display = None
        self._x11_root = 0
        self._x11_grabbed = []
        self._x11_keycode_map = {}
        self._x11_poll_timer = None
        self.setup_shortcuts()
        if not defer_global:
            self.register_global_hotkeys()

    def register_global_hotkeys(self):
        """Registers multimedia keys as global hotkeys to work even when not in focus."""
        if self._global_hotkeys_registered:
            return
        if sys.platform == "win32":
            if user32 is None:
                return
            hwnd = int(self.window.winId())
            # We don't check results here to avoid crashing if another app already registered them
            user32.RegisterHotKey(hwnd, HOTKEY_ID_PLAY_PAUSE, 0, VK_MEDIA_PLAY_PAUSE)
            user32.RegisterHotKey(hwnd, HOTKEY_ID_NEXT, 0, VK_MEDIA_NEXT_TRACK)
            user32.RegisterHotKey(hwnd, HOTKEY_ID_PREV, 0, VK_MEDIA_PREV_TRACK)
            user32.RegisterHotKey(hwnd, HOTKEY_ID_STOP, 0, VK_MEDIA_STOP)
            self._global_hotkeys_registered = True
        elif sys.platform.startswith("linux"):
            self._register_x11_hotkeys()

    def _register_x11_hotkeys(self):
        """Register X11 XGrabKey multimedia hotkeys for minimal WMs when DE media-keys daemon is absent."""
        if not os.environ.get("DISPLAY"):
            return
        if os.environ.get("XDG_SESSION_TYPE", "").lower() == "wayland":
            return
        try:
            from mpris_service import is_desktop_media_keys_active
            if is_desktop_media_keys_active():
                return
        except Exception:
            pass

        x11 = _load_x11()
        if x11 is None:
            return

        try:
            x11.XSetErrorHandler(_SAFE_X11_ERROR_CB)
            display = x11.XOpenDisplay(None)
            if not display:
                return
            root = x11.XDefaultRootWindow(display)
            keysyms = (
                XF86XK_AUDIO_PLAY,
                XF86XK_AUDIO_PAUSE,
                XF86XK_AUDIO_STOP,
                XF86XK_AUDIO_NEXT,
                XF86XK_AUDIO_PREV,
            )
            modifiers = (0, X11_LOCK_MASK, X11_MOD2_MASK, X11_LOCK_MASK | X11_MOD2_MASK)
            self._x11_keycode_map = {}
            self._x11_grabbed = []

            for sym in keysyms:
                keycode = int(x11.XKeysymToKeycode(display, sym))
                if not keycode:
                    continue
                self._x11_keycode_map[keycode] = sym
                for mod in modifiers:
                    x11.XGrabKey(
                        display,
                        keycode,
                        mod,
                        root,
                        1,
                        X11_GRAB_MODE_ASYNC,
                        X11_GRAB_MODE_ASYNC,
                    )
                    self._x11_grabbed.append((keycode, mod))

            x11.XSync(display, 0)
            if not self._x11_grabbed:
                x11.XCloseDisplay(display)
                return

            self._x11_display = display
            self._x11_root = root
            self._x11_poll_timer = QTimer(self)
            self._x11_poll_timer.setInterval(50)
            self._x11_poll_timer.timeout.connect(self._poll_x11_events)
            self._x11_poll_timer.start()
            self._global_hotkeys_registered = True
        except Exception:
            self._cleanup_x11_hotkeys()

    def _poll_x11_events(self):
        """Process pending X11 KeyPress events for grabbed multimedia keys."""
        if not self._x11_display or _x11 is None:
            return
        try:
            event = _XEvent()
            while _x11.XPending(self._x11_display) > 0:
                _x11.XNextEvent(self._x11_display, ctypes.byref(event))
                if event.type != X11_KEY_PRESS:
                    continue
                sym = self._x11_keycode_map.get(int(event.xkey.keycode))
                if sym is not None:
                    self._dispatch_x11_keysym(sym)
        except Exception:
            pass

    def _dispatch_x11_keysym(self, sym: int):
        """Execute playback command for an X11 XF86Audio* keysym, deduplicating against MPRIS2."""
        mpris = getattr(self.window, "mpris_service", None)
        if mpris and hasattr(mpris, "recently_triggered") and mpris.recently_triggered():
            return
        if sym == XF86XK_AUDIO_PLAY:
            self.window.toggle_play()
        elif sym == XF86XK_AUDIO_PAUSE:
            if hasattr(self.window, "player") and self.window.player.is_playing():
                self.window.toggle_play()
        elif sym == XF86XK_AUDIO_STOP:
            if hasattr(self.window, "player") and self.window.player.is_playing():
                self.window.toggle_play()
        elif sym == XF86XK_AUDIO_NEXT:
            self.window.on_next_clicked()
        elif sym == XF86XK_AUDIO_PREV:
            self.window.on_prev_clicked()

    def _cleanup_x11_hotkeys(self):
        if self._x11_poll_timer is not None:
            self._x11_poll_timer.stop()
            self._x11_poll_timer = None
        if self._x11_display and _x11 is not None:
            try:
                _x11.XSetErrorHandler(_SAFE_X11_ERROR_CB)
                for keycode, mod in self._x11_grabbed:
                    _x11.XUngrabKey(self._x11_display, keycode, mod, self._x11_root)
                _x11.XSync(self._x11_display, 0)
                _x11.XCloseDisplay(self._x11_display)
            except Exception:
                pass
        self._x11_display = None
        self._x11_root = 0
        self._x11_grabbed = []
        self._x11_keycode_map = {}

    def unregister_all(self):
        """Unregisters all global hotkeys."""
        if not self._global_hotkeys_registered:
            return
        if sys.platform == "win32":
            if user32 is None:
                return
            hwnd = int(self.window.winId())
            user32.UnregisterHotKey(hwnd, HOTKEY_ID_PLAY_PAUSE)
            user32.UnregisterHotKey(hwnd, HOTKEY_ID_NEXT)
            user32.UnregisterHotKey(hwnd, HOTKEY_ID_PREV)
            user32.UnregisterHotKey(hwnd, HOTKEY_ID_STOP)
            self._global_hotkeys_registered = False
        elif sys.platform.startswith("linux"):
            self._cleanup_x11_hotkeys()
            self._global_hotkeys_registered = False

    def setup_shortcuts(self):
        """
        Configures keyboard shortcuts that work when the application is in focus.
        """
        # Play/Pause: Space
        self.shortcut_play_pause = QShortcut(
            QKeySequence(Qt.Key.Key_Space), self.window
        )
        self.shortcut_play_pause.activated.connect(self.window.toggle_play)

        # Skip to Next/Previous File: [ and ]
        self.shortcut_prev_file = QShortcut(
            QKeySequence(Qt.Key.Key_BracketLeft), self.window
        )
        self.shortcut_prev_file.activated.connect(self.window.on_prev_clicked)

        self.shortcut_next_file = QShortcut(
            QKeySequence(Qt.Key.Key_BracketRight), self.window
        )
        self.shortcut_next_file.activated.connect(self.window.on_next_clicked)

        # Seek: Left/Right Arrows (10s), Shift + Left/Right (60s)
        self.shortcut_rewind_10 = QShortcut(QKeySequence(Qt.Key.Key_Left), self.window)
        self.shortcut_rewind_10.activated.connect(
            lambda: self.window.playback_controller.rewind(-10)
        )

        self.shortcut_forward_10 = QShortcut(
            QKeySequence(Qt.Key.Key_Right), self.window
        )
        self.shortcut_forward_10.activated.connect(
            lambda: self.window.playback_controller.rewind(10)
        )

        self.shortcut_rewind_60 = QShortcut(
            QKeySequence(Qt.Modifier.SHIFT | Qt.Key.Key_Left), self.window
        )
        self.shortcut_rewind_60.activated.connect(
            lambda: self.window.playback_controller.rewind(-60)
        )

        self.shortcut_forward_60 = QShortcut(
            QKeySequence(Qt.Modifier.SHIFT | Qt.Key.Key_Right), self.window
        )
        self.shortcut_forward_60.activated.connect(
            lambda: self.window.playback_controller.rewind(60)
        )

        # Playback Speed: Up/Down Arrows (0.05x steps)
        self.shortcut_speed_up = QShortcut(QKeySequence(Qt.Key.Key_Up), self.window)
        self.shortcut_speed_up.activated.connect(self.speed_up)

        self.shortcut_speed_down = QShortcut(QKeySequence(Qt.Key.Key_Down), self.window)
        self.shortcut_speed_down.activated.connect(self.speed_down)

        # Volume: Shift + Up/Down Arrows (5% steps)
        self.shortcut_volume_up = QShortcut(
            QKeySequence(Qt.Modifier.SHIFT | Qt.Key.Key_Up), self.window
        )
        self.shortcut_volume_up.activated.connect(self.volume_up)

        self.shortcut_volume_down = QShortcut(
            QKeySequence(Qt.Modifier.SHIFT | Qt.Key.Key_Down), self.window
        )
        self.shortcut_volume_down.activated.connect(self.volume_down)

    def speed_up(self):
        """Increments playback speed by 0.05x"""
        slider = self.window.player_widget.speed_slider
        if slider.isEnabled():
            slider.triggerAction(QAbstractSlider.SliderAction.SliderSingleStepAdd)

    def speed_down(self):
        """Decrements playback speed by 0.05x"""
        slider = self.window.player_widget.speed_slider
        if slider.isEnabled():
            slider.triggerAction(QAbstractSlider.SliderAction.SliderSingleStepSub)

    def volume_up(self):
        """Increments volume by 5%"""
        current_vol = self.window.player_widget.volume_slider.value()
        self.window.player_widget.volume_slider.setValue(min(100, current_vol + 5))

    def volume_down(self):
        """Decrements volume by 5%"""
        current_vol = self.window.player_widget.volume_slider.value()
        self.window.player_widget.volume_slider.setValue(max(0, current_vol - 5))

    def handle_native_event(self, msg):
        """
        Handles Windows-native events for multimedia keys (both in-focus and global).

        Args:
            msg: The Windows MSG structure

        Returns:
            bool: True if the event was handled, False otherwise
        """
        if sys.platform != "win32":
            return False
        if msg.message == WM_APPCOMMAND:
            # The command is in the high word of the lParam
            command = (msg.lParam >> 16) & 0xFFFF
            return self.process_command(command)

        elif msg.message == WM_HOTKEY:
            # The hotkey ID is in the wParam
            hotkey_id = msg.wParam
            if hotkey_id == HOTKEY_ID_PLAY_PAUSE:
                self.window.toggle_play()
                return True
            elif hotkey_id == HOTKEY_ID_NEXT:
                self.window.playback_controller.rewind(10)
                return True
            elif hotkey_id == HOTKEY_ID_PREV:
                self.window.playback_controller.rewind(-10)
                return True
            elif hotkey_id == HOTKEY_ID_STOP:
                if self.window.player.is_playing():
                    self.window.toggle_play()
                return True

        return False

    def process_command(self, command):
        """Processes an APPCOMMAND value originating from WM_APPCOMMAND."""
        if command == APPCOMMAND_MEDIA_PLAY_PAUSE:
            self.window.toggle_play()
            return True
        elif command == APPCOMMAND_MEDIA_PLAY:
            if not self.window.player.is_playing():
                self.window.toggle_play()
            return True
        elif command == APPCOMMAND_MEDIA_PAUSE:
            if self.window.player.is_playing():
                self.window.toggle_play()
            return True
        elif command == APPCOMMAND_MEDIA_STOP:
            if self.window.player.is_playing():
                self.window.toggle_play()
            return True
        elif command == APPCOMMAND_MEDIA_NEXTTRACK:
            self.window.playback_controller.rewind(10)
            return True
        elif command == APPCOMMAND_MEDIA_PREVTRACK:
            self.window.playback_controller.rewind(-10)
            return True
        return False
