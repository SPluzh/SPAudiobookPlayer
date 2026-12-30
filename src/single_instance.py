import os
import sys
import ctypes
import socket
import tempfile
import threading
from pathlib import Path
from typing import Optional
from PyQt6.QtCore import QObject, pyqtSignal

if sys.platform != "win32":
    try:
        import fcntl
    except ImportError:
        fcntl = None
else:
    fcntl = None

ERROR_ALREADY_EXISTS = 183
HWND_BROADCAST = 0xFFFF
MSGFLT_ADD = 1

if sys.platform == "win32":
    from ctypes import wintypes

    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _kernel32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
    _kernel32.CreateMutexW.restype = wintypes.HANDLE
    _kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    _kernel32.CloseHandle.restype = wintypes.BOOL

    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    _user32.RegisterWindowMessageW.argtypes = [wintypes.LPCWSTR]
    _user32.RegisterWindowMessageW.restype = wintypes.UINT
    _user32.ChangeWindowMessageFilter.argtypes = [wintypes.UINT, wintypes.DWORD]
    _user32.ChangeWindowMessageFilter.restype = wintypes.BOOL
    _user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    _user32.PostMessageW.restype = wintypes.BOOL
    _user32.AllowSetForegroundWindow.argtypes = [wintypes.DWORD]
    _user32.AllowSetForegroundWindow.restype = wintypes.BOOL
    _user32.IsIconic.argtypes = [wintypes.HWND]
    _user32.IsIconic.restype = wintypes.BOOL
    _user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    _user32.ShowWindow.restype = wintypes.BOOL
    _user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    _user32.SetForegroundWindow.restype = wintypes.BOOL
else:
    _kernel32 = None
    _user32 = None


class SingleInstanceManager(QObject):
    """
    Manages single-instance application lifecycle using native Windows Mutex and Messages.
    Ensures only one instance of the player runs per Windows user session without depending
    on external Qt network modules.
    """

    message_received = pyqtSignal(str)
    _show_message_id: Optional[int] = None

    def __init__(self, app_id: str = "SPAudiobookPlayer", parent: Optional[QObject] = None):
        super().__init__(parent)
        username = os.environ.get("USERNAME") or os.environ.get("USER") or "default_user"
        self.app_id = app_id
        self.mutex_name = f"Local\\{app_id}_{username}_Mutex"
        self.message_name = f"{app_id}_{username}_ShowMessage"
        self.mutex_handle = None
        self._lock_file = None
        self._unix_socket = None
        self._unix_socket_path: Optional[Path] = None
        self._unix_stop_event = threading.Event()
        self._unix_thread: Optional[threading.Thread] = None
        runtime_dir = Path(os.environ.get("XDG_RUNTIME_DIR") or tempfile.gettempdir())
        safe_user = "".join(c if c.isalnum() or c in "-_" else "_" for c in username)
        self._lock_path = runtime_dir / f"{app_id}_{safe_user}.lock"
        self._socket_path = runtime_dir / f"{app_id}_{safe_user}.sock"

    @classmethod
    def get_show_message_id(cls, app_id: str = "SPAudiobookPlayer") -> int:
        """Returns the registered Windows message ID used to notify the running instance."""
        if cls._show_message_id is None:
            if sys.platform == "win32":
                try:
                    username = os.environ.get("USERNAME", "default_user")
                    message_name = f"{app_id}_{username}_ShowMessage"
                    msg_id = _user32.RegisterWindowMessageW(message_name)
                    # Allow this message to pass through UIPI (User Interface Privilege Isolation)
                    try:
                        _user32.ChangeWindowMessageFilter(msg_id, MSGFLT_ADD)
                    except Exception:
                        pass
                    cls._show_message_id = msg_id
                except Exception:
                    cls._show_message_id = 0
            else:
                cls._show_message_id = 0
        return cls._show_message_id

    def is_already_running(self) -> bool:
        """
        Attempts to acquire a single-instance lock.
        On Windows uses a named Mutex + WM broadcast; on Linux uses fcntl.flock + Unix socket.
        """
        if sys.platform != "win32":
            return self._is_already_running_unix()

        try:
            self.mutex_handle = _kernel32.CreateMutexW(None, False, self.mutex_name)
            last_error = ctypes.get_last_error()

            if last_error == ERROR_ALREADY_EXISTS:
                # Another instance is already running
                self._allow_set_foreground_window()
                self._notify_running_instance()
                if self.mutex_handle:
                    _kernel32.CloseHandle(self.mutex_handle)
                    self.mutex_handle = None
                return True

            return False
        except Exception as e:
            print(f"Error checking single instance: {e}")
            return False

    def _is_already_running_unix(self) -> bool:
        if fcntl is None or not hasattr(socket, "AF_UNIX"):
            return False
        try:
            self._lock_path.parent.mkdir(parents=True, exist_ok=True)
            lock_fp = open(self._lock_path, "a+", encoding="utf-8")
            try:
                fcntl.flock(lock_fp.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except (BlockingIOError, OSError):
                lock_fp.close()
                self._notify_unix_instance()
                return True

            self._lock_file = lock_fp
            self._start_unix_listener()
            return False
        except Exception as e:
            print(f"Error checking Unix single instance: {e}")
            return False

    def _notify_unix_instance(self):
        if not hasattr(socket, "AF_UNIX") or not self._socket_path.exists():
            return
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
                client.settimeout(1.0)
                client.connect(str(self._socket_path))
                client.sendall(b"SHOW\n")
        except Exception:
            pass

    def _start_unix_listener(self):
        if not hasattr(socket, "AF_UNIX"):
            return
        try:
            if self._socket_path.exists():
                self._socket_path.unlink()
            srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            srv.bind(str(self._socket_path))
            srv.listen(4)
            srv.settimeout(0.2)
            self._unix_socket = srv
            self._unix_socket_path = self._socket_path
            self._unix_stop_event.clear()

            def _serve():
                while not self._unix_stop_event.is_set():
                    try:
                        conn, _ = srv.accept()
                    except socket.timeout:
                        continue
                    except OSError:
                        break
                    try:
                        with conn:
                            data = conn.recv(256).decode("utf-8", errors="ignore").strip()
                            self.message_received.emit(data or "SHOW")
                    except Exception:
                        pass

            self._unix_thread = threading.Thread(target=_serve, daemon=True)
            self._unix_thread.start()
        except Exception:
            pass

    def _notify_running_instance(self):
        """Broadcasts registered window message to activate the running instance."""
        try:
            msg_id = self.get_show_message_id(self.app_id)
            if msg_id:
                _user32.PostMessageW(HWND_BROADCAST, msg_id, 0, 0)
        except Exception as e:
            print(f"Error notifying running instance: {e}")

    def cleanup(self):
        """Releases the mutex handle or Unix lock/socket upon application termination."""
        if self.mutex_handle:
            try:
                _kernel32.CloseHandle(self.mutex_handle)
            except Exception:
                pass
            self.mutex_handle = None

        self._unix_stop_event.set()
        if self._unix_socket is not None:
            try:
                self._unix_socket.close()
            except Exception:
                pass
            self._unix_socket = None
        if self._unix_socket_path and self._unix_socket_path.exists():
            try:
                self._unix_socket_path.unlink()
            except Exception:
                pass
            self._unix_socket_path = None
        if self._lock_file is not None:
            try:
                if fcntl is not None:
                    fcntl.flock(self._lock_file.fileno(), fcntl.LOCK_UN)
                self._lock_file.close()
            except Exception:
                pass
            self._lock_file = None

    @staticmethod
    def _allow_set_foreground_window():
        """
        Grants permission to any process to bring their window to the foreground.
        This allows the already running instance to reliably take focus in Windows 10/11.
        """
        if sys.platform == "win32":
            try:
                # ASFW_ANY = 0xFFFFFFFF
                _user32.AllowSetForegroundWindow(0xFFFFFFFF)
            except Exception:
                pass

    @staticmethod
    def activate_window(window):
        """
        Brings the specified QWidget/QMainWindow to the foreground and focuses it,
        restoring it from minimized/hidden state if necessary.
        """
        if not window:
            return

        # Restore Qt window states
        if window.isMinimized():
            window.showNormal()
        else:
            window.show()

        window.raise_()
        window.activateWindow()

        # Native Windows foreground restoration
        if sys.platform == "win32":
            try:
                hwnd = int(window.winId())
                if hwnd:
                    # SW_RESTORE = 9, SW_SHOW = 5
                    if _user32.IsIconic(hwnd):
                        _user32.ShowWindow(hwnd, 9)
                    else:
                        _user32.ShowWindow(hwnd, 5)

                    _user32.SetForegroundWindow(hwnd)
            except Exception as e:
                print(f"Error bringing window to foreground: {e}")
