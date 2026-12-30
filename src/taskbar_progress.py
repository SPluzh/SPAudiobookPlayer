"""
Module for displaying progress on the Windows taskbar button
Requires: pip install comtypes
"""
import sys
import time
import zlib
from typing import Optional

from translations import tr

LINUX_QTDBUS_AVAILABLE = False
if sys.platform.startswith("linux"):
    try:
        from PyQt6.QtDBus import QDBusConnection, QDBusMessage
        LINUX_QTDBUS_AVAILABLE = True
    except ImportError:
        LINUX_QTDBUS_AVAILABLE = False

COMTYPES_AVAILABLE = False

if sys.platform == 'win32':
    try:
        import ctypes
        from ctypes import POINTER, HRESULT, byref, wintypes
        from ctypes.wintypes import HWND, DWORD, LONG, WORD, BOOL, HBITMAP, HICON
        import comtypes
        from comtypes import IUnknown, GUID, COMMETHOD
        import comtypes.client
        COMTYPES_AVAILABLE = True
    except ImportError:
        print("comtypes is not installed. Install it with: pip install comtypes")


if COMTYPES_AVAILABLE:
    # Define ITaskbarList3 interface using comtypes
    class ITaskbarList(IUnknown):
        _iid_ = GUID('{56FDF342-FD6D-11d0-958A-006097C9A090}')
        _methods_ = [
            COMMETHOD([], HRESULT, 'HrInit'),
            COMMETHOD([], HRESULT, 'AddTab', (['in'], HWND, 'hwnd')),
            COMMETHOD([], HRESULT, 'DeleteTab', (['in'], HWND, 'hwnd')),
            COMMETHOD([], HRESULT, 'ActivateTab', (['in'], HWND, 'hwnd')),
            COMMETHOD([], HRESULT, 'SetActiveAlt', (['in'], HWND, 'hwnd')),
        ]

    class ITaskbarList2(ITaskbarList):
        _iid_ = GUID('{602D4995-B13A-429b-A66E-1935E44F4317}')
        _methods_ = [
            COMMETHOD([], HRESULT, 'MarkFullscreenWindow',
                      (['in'], HWND, 'hwnd'),
                      (['in'], ctypes.c_int, 'fFullscreen')),
        ]

    # Structure for thumbnail toolbar buttons
    class THUMBBUTTON(ctypes.Structure):
        _fields_ = [
            ('dwMask', ctypes.c_uint),
            ('iId', ctypes.c_uint),
            ('iBitmap', ctypes.c_uint),
            ('hIcon', ctypes.c_void_p),
            ('szTip', ctypes.c_wchar * 260),
            ('dwFlags', ctypes.c_uint),
        ]

    # Thumbnail button constants
    THB_BITMAP = 0x1
    THB_ICON = 0x2
    THB_TOOLTIP = 0x4
    THB_FLAGS = 0x8
    
    THBF_ENABLED = 0x0
    THBF_DISABLED = 0x1
    THBF_DISMISSONCLICK = 0x2
    THBF_NOBACKGROUND = 0x4
    THBF_HIDDEN = 0x8
    
    # Custom button IDs
    THUMBBUTTON_PREV = 0
    THUMBBUTTON_PLAYPAUSE = 1
    THUMBBUTTON_NEXT = 2
    THUMBBUTTON_REWIND = 3
    THUMBBUTTON_FORWARD = 4

    class ITaskbarList3(ITaskbarList2):
        _iid_ = GUID('{ea1afb91-9e28-4b86-90e9-9e9f8a5eefaf}')
        _methods_ = [
            COMMETHOD([], HRESULT, 'SetProgressValue',
                      (['in'], HWND, 'hwnd'),
                      (['in'], ctypes.c_ulonglong, 'ullCompleted'),
                      (['in'], ctypes.c_ulonglong, 'ullTotal')),
            COMMETHOD([], HRESULT, 'SetProgressState',
                      (['in'], HWND, 'hwnd'),
                      (['in'], ctypes.c_int, 'tbpFlags')),
            COMMETHOD([], HRESULT, 'RegisterTab',
                      (['in'], HWND, 'hwndTab'),
                      (['in'], HWND, 'hwndMDI')),
            COMMETHOD([], HRESULT, 'UnregisterTab',
                      (['in'], HWND, 'hwndTab')),
            COMMETHOD([], HRESULT, 'SetTabOrder',
                      (['in'], HWND, 'hwndTab'),
                      (['in'], HWND, 'hwndInsertBefore')),
            COMMETHOD([], HRESULT, 'SetTabActive',
                      (['in'], HWND, 'hwndTab'),
                      (['in'], HWND, 'hwndMDI'),
                      (['in'], ctypes.c_uint, 'dwReserved')),
            COMMETHOD([], HRESULT, 'ThumbBarAddButtons',
                      (['in'], HWND, 'hwnd'),
                      (['in'], ctypes.c_uint, 'cButtons'),
                      (['in'], POINTER(THUMBBUTTON), 'pButtons')),
            COMMETHOD([], HRESULT, 'ThumbBarUpdateButtons',
                      (['in'], HWND, 'hwnd'),
                      (['in'], ctypes.c_uint, 'cButtons'),
                      (['in'], POINTER(THUMBBUTTON), 'pButtons')),
            COMMETHOD([], HRESULT, 'ThumbBarSetImageList',
                      (['in'], HWND, 'hwnd'),
                      (['in'], ctypes.c_void_p, 'himl')),
            COMMETHOD([], HRESULT, 'SetOverlayIcon',
                      (['in'], HWND, 'hwnd'),
                      (['in'], ctypes.c_void_p, 'hIcon'),
                      (['in'], ctypes.c_wchar_p, 'pszDescription')),
            COMMETHOD([], HRESULT, 'SetThumbnailTooltip',
                      (['in'], HWND, 'hwnd'),
                      (['in'], ctypes.c_wchar_p, 'pszTip')),
            COMMETHOD([], HRESULT, 'SetThumbnailClip',
                      (['in'], HWND, 'hwnd'),
                      (['in'], ctypes.c_void_p, 'prcClip')),
        ]

    # TaskbarList CLSID
    CLSID_TaskbarList = GUID('{56FDF344-FD6D-11d0-958A-006097C9A090}')


class TaskbarProgress:
    """Manages progress bar display on the Windows taskbar button"""
    
    # Progress states
    TBPF_NOPROGRESS = 0x0
    TBPF_INDETERMINATE = 0x1
    TBPF_NORMAL = 0x2
    TBPF_ERROR = 0x4
    TBPF_PAUSED = 0x8
    
    def __init__(self):
        """Initialize taskbar interface"""
        self.hwnd = None
        self.taskbar = None
        self._initialized = False
        self._current_state = self.TBPF_NOPROGRESS
        
        if sys.platform == 'win32' and COMTYPES_AVAILABLE:
            self._init_taskbar()

    def refresh_state(self):
        """Reset the current state cache to force the next update to re-apply the state to the taskbar"""
        self._current_state = -1
    
    def _init_taskbar(self):
        """Internal initialization of the COM interface"""
        try:
            taskbar = comtypes.client.CreateObject(
                CLSID_TaskbarList,
                interface=ITaskbarList3
            )
            
            taskbar.HrInit()
            
            self.taskbar = taskbar
            self._initialized = True
            
        except Exception as e:
            print(f"Failed to initialize TaskbarProgress: {e}")
            self._initialized = False
    
    @property
    def is_available(self) -> bool:
        """Check if taskbar functionality is available for current window"""
        return self._initialized and self.hwnd is not None
    
    def set_hwnd(self, hwnd: int):
        """Register the window handle for taskbar updates"""
        self.hwnd = hwnd
    
    def set_progress(self, current: float, total: float):
        """Set numerical progress value"""
        if not self.is_available:
            return
        
        try:
            # Convert to integers for API
            current_int = max(0, int(current))
            total_int = max(1, int(total))
            
            self.taskbar.SetProgressValue(self.hwnd, current_int, total_int)
            
        except Exception:
            pass
    
    def set_progress_percent(self, percent: int):
        """Set progress as percentage (0-100)"""
        self.set_progress(percent, 100)
    
    def set_state(self, state: int):
        """Set progress bar visual state (normal, paused, error, etc.)"""
        if not self.is_available:
            return
        
        try:
            self.taskbar.SetProgressState(self.hwnd, state)
            self._current_state = state
        except Exception:
            pass
    
    def set_normal(self):
        """Set progress bar to normal (green) state"""
        self.set_state(self.TBPF_NORMAL)
    
    def set_paused(self):
        """Set progress bar to paused (yellow) state"""
        self.set_state(self.TBPF_PAUSED)
    
    def set_error(self):
        """Set progress bar to error (red) state"""
        self.set_state(self.TBPF_ERROR)
    
    def set_indeterminate(self):
        """Set progress bar to indeterminate (pulsing) state"""
        self.set_state(self.TBPF_INDETERMINATE)
    
    def clear(self):
        """Hide the progress bar from the taskbar button"""
        self.set_state(self.TBPF_NOPROGRESS)
    
    def update_for_playback(self, is_playing: bool, current: float, total: float):
        """Sync taskbar progress and state with playback status"""
        if not self.is_available:
            return
        
        # Set progress first, because SetProgressValue can reset or affect the progress state
        self.set_progress(current, total)
        
        # Set state based on playing status
        new_state = self.TBPF_NORMAL if is_playing else self.TBPF_PAUSED
        
        if new_state != self._current_state:
            self.set_state(new_state)


class LinuxTaskbarProgress:
    """Manages dock/taskbar progress display on Linux via com.canonical.Unity.LauncherEntry D-Bus signal."""

    APP_URI = "application://sp-audiobook-player.desktop"
    DBUS_INTERFACE = "com.canonical.Unity.LauncherEntry"

    def __init__(self, app_uri: str = APP_URI):
        self.app_uri = app_uri
        self._object_path = (
            f"/com/canonical/unity/launcherentry/{zlib.crc32(app_uri.encode('utf-8')) & 0xFFFFFFFF}"
        )
        self._bus = None
        self._initialized = False
        self._last_progress = -1.0
        self._last_visible: Optional[bool] = None
        self._last_sent_ts = 0.0

        if sys.platform.startswith("linux") and LINUX_QTDBUS_AVAILABLE:
            self._init_dbus()

    def _init_dbus(self):
        try:
            bus = QDBusConnection.sessionBus()
            if bus and bus.isConnected():
                self._bus = bus
                self._initialized = True
        except Exception:
            self._initialized = False

    @property
    def is_available(self) -> bool:
        return self._initialized and self._bus is not None

    def set_hwnd(self, hwnd: int):
        """No-op on Linux; kept for API parity with TaskbarProgress."""
        pass

    def refresh_state(self):
        """Reset cached state so the next update is sent immediately."""
        self._last_progress = -1.0
        self._last_visible = None
        self._last_sent_ts = 0.0

    def _send_update(self, progress: float, visible: bool, force: bool = False):
        if not self.is_available:
            return
        clamped = max(0.0, min(1.0, float(progress)))
        now = time.monotonic()
        if not force and visible == self._last_visible:
            if abs(clamped - self._last_progress) < 0.005 and (now - self._last_sent_ts) < 0.5:
                return
        try:
            msg = QDBusMessage.createSignal(
                self._object_path,
                self.DBUS_INTERFACE,
                "Update",
            )
            msg.setArguments(
                [
                    self.app_uri,
                    {
                        "progress": clamped,
                        "progress-visible": bool(visible),
                    },
                ]
            )
            self._bus.send(msg)
            self._last_progress = clamped
            self._last_visible = bool(visible)
            self._last_sent_ts = now
        except Exception:
            pass

    def set_progress(self, current: float, total: float):
        if total <= 0:
            self._send_update(0.0, False)
            return
        self._send_update(max(0.0, float(current)) / float(total), True)

    def set_progress_percent(self, percent: int):
        self.set_progress(percent, 100.0)

    def set_normal(self):
        if self._last_progress >= 0.0:
            self._send_update(self._last_progress, True, force=True)

    def set_paused(self):
        self._send_update(max(0.0, self._last_progress), False, force=True)

    def set_error(self):
        self._send_update(max(0.0, self._last_progress), False, force=True)

    def set_indeterminate(self):
        pass

    def clear(self):
        self._send_update(0.0, False, force=True)

    def update_for_playback(self, is_playing: bool, current: float, total: float):
        if not self.is_available:
            return
        if not is_playing or total <= 0:
            ratio = (max(0.0, float(current)) / float(total)) if total > 0 else 0.0
            self._send_update(ratio, False)
            return
        self._send_update(max(0.0, float(current)) / float(total), True)


if COMTYPES_AVAILABLE:
    class _BITMAPV5HEADER(ctypes.Structure):
        _fields_ = [
            ('bV5Size', DWORD),
            ('bV5Width', LONG),
            ('bV5Height', LONG),
            ('bV5Planes', WORD),
            ('bV5BitCount', WORD),
            ('bV5Compression', DWORD),
            ('bV5SizeImage', DWORD),
            ('bV5XPelsPerMeter', LONG),
            ('bV5YPelsPerMeter', LONG),
            ('bV5ClrUsed', DWORD),
            ('bV5ClrImportant', DWORD),
            ('bV5RedMask', DWORD),
            ('bV5GreenMask', DWORD),
            ('bV5BlueMask', DWORD),
            ('bV5AlphaMask', DWORD),
            ('bV5CSType', DWORD),
            ('bV5Endpoints', ctypes.c_byte * 36),
            ('bV5GammaRed', DWORD),
            ('bV5GammaGreen', DWORD),
            ('bV5GammaBlue', DWORD),
            ('bV5Intent', DWORD),
            ('bV5ProfileData', DWORD),
            ('bV5ProfileSize', DWORD),
            ('bV5Reserved', DWORD),
        ]

    class _ICONINFO(ctypes.Structure):
        _fields_ = [
            ('fIcon', BOOL),
            ('xHotspot', DWORD),
            ('yHotspot', DWORD),
            ('hbmMask', HBITMAP),
            ('hbmColor', HBITMAP),
        ]


def _qpixmap_to_hicon(pixmap) -> Optional[int]:
    """Convert a Qt QPixmap to a Windows HICON handle with full alpha support."""
    if not COMTYPES_AVAILABLE or pixmap is None or pixmap.isNull():
        return None

    from PyQt6.QtGui import QImage

    img = pixmap.toImage().convertToFormat(QImage.Format.Format_ARGB32)
    width, height = img.width(), img.height()
    if width <= 0 or height <= 0:
        return None

    bi = _BITMAPV5HEADER()
    bi.bV5Size = ctypes.sizeof(_BITMAPV5HEADER)
    bi.bV5Width = width
    bi.bV5Height = -height  # Top-down DIB
    bi.bV5Planes = 1
    bi.bV5BitCount = 32
    bi.bV5Compression = 3  # BI_BITFIELDS
    bi.bV5RedMask = 0x00FF0000
    bi.bV5GreenMask = 0x0000FF00
    bi.bV5BlueMask = 0x000000FF
    bi.bV5AlphaMask = 0xFF000000

    gdi32 = ctypes.windll.gdi32
    user32 = ctypes.windll.user32
    gdi32.CreateDIBSection.argtypes = [
        ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint,
        ctypes.c_void_p, ctypes.c_void_p, DWORD,
    ]
    gdi32.CreateDIBSection.restype = HBITMAP
    gdi32.CreateBitmap.argtypes = [
        ctypes.c_int, ctypes.c_int, ctypes.c_uint, ctypes.c_uint, ctypes.c_void_p
    ]
    gdi32.CreateBitmap.restype = HBITMAP
    gdi32.DeleteObject.argtypes = [ctypes.c_void_p]
    user32.GetDC.argtypes = [HWND]
    user32.GetDC.restype = ctypes.c_void_p
    user32.ReleaseDC.argtypes = [HWND, ctypes.c_void_p]
    user32.CreateIconIndirect.argtypes = [POINTER(_ICONINFO)]
    user32.CreateIconIndirect.restype = HICON
    user32.DestroyIcon.argtypes = [HICON]

    bits = ctypes.c_void_p()
    hdc = user32.GetDC(0)
    hbm_color = gdi32.CreateDIBSection(hdc, byref(bi), 0, byref(bits), None, 0)
    user32.ReleaseDC(0, hdc)
    if not hbm_color or not bits.value:
        if hbm_color:
            gdi32.DeleteObject(hbm_color)
        return None

    ptr = img.constBits()
    ptr.setsize(img.sizeInBytes())
    ctypes.memmove(bits, bytes(ptr), img.sizeInBytes())

    hbm_mask = gdi32.CreateBitmap(width, height, 1, 1, None)
    icon_info = _ICONINFO(True, 0, 0, hbm_mask, hbm_color)
    hicon = user32.CreateIconIndirect(byref(icon_info))

    gdi32.DeleteObject(hbm_color)
    if hbm_mask:
        gdi32.DeleteObject(hbm_mask)

    return hicon


class TaskbarThumbnailButtons:
    """Manages playback control buttons in the Windows taskbar thumbnail preview"""

    def __init__(self, taskbar_interface, hwnd: int, icons_dir):
        """Initialize thumbnail buttons with taskbar interface and window handle"""
        self.taskbar = taskbar_interface
        self.hwnd = hwnd
        self.icons_dir = icons_dir
        self._buttons_added = False
        self._is_playing = False
        self._buttons_cache = None  # Cache buttons array to prevent GC collection
        self._hicons: dict = {}  # Track active HICON handles by button ID

    def _get_hicon(self, name: str):
        """Load icon (preferring SVG rendered identically to player UI) and return Windows HICON."""
        import utils
        from PyQt6.QtGui import QPixmap

        # 1. SVG (exact match with player buttons)
        svg_path = self.icons_dir / f"{name}.svg"
        if svg_path.exists():
            pixmap = utils.get_colored_svg_pixmap(
                str(svg_path), utils.ICON_COLOR, utils.ICON_STROKE_WIDTH
            )
            hicon = _qpixmap_to_hicon(pixmap)
            if hicon:
                return hicon

        # 2. Fallback to ICO
        ico_path = self.icons_dir / f"{name}.ico"
        if ico_path.exists():
            load_image = ctypes.windll.user32.LoadImageW
            load_image.argtypes = [
                wintypes.HINSTANCE,
                wintypes.LPCWSTR,
                wintypes.UINT,
                ctypes.c_int,
                ctypes.c_int,
                wintypes.UINT,
            ]
            load_image.restype = HICON
            return load_image(None, str(ico_path), 1, 64, 64, 0x10)

        # 3. Fallback to PNG via QPixmap
        png_path = self.icons_dir / f"{name}.png"
        if png_path.exists():
            return _qpixmap_to_hicon(QPixmap(str(png_path)))

        return None

    def _destroy_hicon(self, hicon) -> None:
        """Release a Windows HICON handle."""
        if hicon and COMTYPES_AVAILABLE:
            destroy_icon = ctypes.windll.user32.DestroyIcon
            destroy_icon.argtypes = [HICON]
            destroy_icon.restype = wintypes.BOOL
            destroy_icon(HICON(hicon))

    def _button_specs(self):
        """Return (button_id, icon_name, tooltip) tuples for all thumbnail buttons."""
        play_icon = 'pause' if self._is_playing else 'play'
        play_tip = tr('taskbar.pause') if self._is_playing else tr('taskbar.play')
        return [
            (THUMBBUTTON_PREV, 'prev', tr('taskbar.prev')),
            (THUMBBUTTON_REWIND, 'rewind_10', tr('taskbar.rewind')),
            (THUMBBUTTON_PLAYPAUSE, play_icon, play_tip),
            (THUMBBUTTON_FORWARD, 'forward_10', tr('taskbar.forward')),
            (THUMBBUTTON_NEXT, 'next', tr('taskbar.next')),
        ]

    def add_buttons(self):
        """Add playback control buttons to the thumbnail toolbar"""
        if not COMTYPES_AVAILABLE or not self.taskbar or self._buttons_added:
            return

        try:
            buttons = (THUMBBUTTON * 5)()
            self._buttons_cache = buttons

            for idx, (btn_id, icon_name, tooltip) in enumerate(self._button_specs()):
                hicon = self._get_hicon(icon_name)
                self._hicons[btn_id] = hicon
                buttons[idx].dwMask = THB_ICON | THB_TOOLTIP | THB_FLAGS
                buttons[idx].iId = btn_id
                buttons[idx].hIcon = hicon
                buttons[idx].szTip = tooltip
                buttons[idx].dwFlags = THBF_ENABLED

            buttons_ptr = ctypes.cast(buttons, POINTER(THUMBBUTTON))

            hr = self.taskbar.ThumbBarAddButtons(self.hwnd, 5, buttons_ptr)

            if hr == 0:
                self._buttons_added = True

        except Exception as e:
            print(f"Error adding thumbnail buttons: {e}")
            import traceback
            traceback.print_exc()

    def refresh_icons(self):
        """Re-render and update all thumbnail button icons (e.g. after appearance settings change)."""
        if not COMTYPES_AVAILABLE or not self._buttons_added or not self.taskbar:
            return

        try:
            specs = self._button_specs()
            buttons = (THUMBBUTTON * len(specs))()
            new_hicons = {}

            for idx, (btn_id, icon_name, tooltip) in enumerate(specs):
                hicon = self._get_hicon(icon_name)
                new_hicons[btn_id] = hicon
                buttons[idx].dwMask = THB_ICON | THB_TOOLTIP
                buttons[idx].iId = btn_id
                buttons[idx].hIcon = hicon
                buttons[idx].szTip = tooltip

            buttons_ptr = ctypes.cast(buttons, POINTER(THUMBBUTTON))
            self.taskbar.ThumbBarUpdateButtons(self.hwnd, len(specs), buttons_ptr)

            for btn_id, old_hicon in self._hicons.items():
                if old_hicon and old_hicon != new_hicons.get(btn_id):
                    self._destroy_hicon(old_hicon)
            self._hicons = new_hicons

        except Exception as e:
            print(f"Error refreshing thumbnail button icons: {e}")

    def update_play_state(self, is_playing: bool):
        """Update the central play/pause button icon and tooltip"""
        if not COMTYPES_AVAILABLE or not self._buttons_added or not self.taskbar:
            return

        if is_playing == self._is_playing:
            return

        self._is_playing = is_playing

        try:
            new_hicon = self._get_hicon('pause' if is_playing else 'play')
            buttons = (THUMBBUTTON * 1)()
            buttons[0].dwMask = THB_ICON | THB_TOOLTIP
            buttons[0].iId = THUMBBUTTON_PLAYPAUSE
            buttons[0].hIcon = new_hicon
            buttons[0].szTip = tr('taskbar.pause') if is_playing else tr('taskbar.play')

            buttons_ptr = ctypes.cast(buttons, POINTER(THUMBBUTTON))
            self.taskbar.ThumbBarUpdateButtons(self.hwnd, 1, buttons_ptr)

            old_hicon = self._hicons.get(THUMBBUTTON_PLAYPAUSE)
            self._hicons[THUMBBUTTON_PLAYPAUSE] = new_hicon
            if old_hicon and old_hicon != new_hicon:
                self._destroy_hicon(old_hicon)

        except Exception as e:
            print(f"Error updating thumbnail button: {e}")
