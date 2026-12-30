import sys
import os
import io
import shutil
import tempfile
import threading
import time
from pathlib import Path
from functools import lru_cache
from typing import Optional, Union
from PyQt6.QtWidgets import QApplication
from PyQt6.QtCore import Qt, QSize
from PyQt6.QtGui import QIcon, QPixmap, QPainter
from translations import tr, trf

APP_NAME = "SP Audiobook Player"
_PORTABLE_MODE_CACHE: Optional[bool] = None


def get_base_path():
    """Return the base path for application resources (handles frozen exe and dev modes)"""
    if getattr(sys, 'frozen', False):
        if hasattr(sys, '_MEIPASS'):
            # One-file / PyInstaller 6+ _internal mode
            return Path(sys._MEIPASS)
        # One-dir mode
        return Path(sys.executable).parent
    # Dev mode
    return Path(__file__).parent


def get_app_root() -> Path:
    """Return the portable application root directory (exe folder in frozen mode, repo root in dev mode)."""
    if getattr(sys, 'frozen', False):
        return Path(sys.executable).parent
    return Path(__file__).parent.parent


def is_dir_writable(path: Path) -> bool:
    """Test whether a directory is actually writable by creating and removing a temp file."""
    try:
        target = Path(path)
        while not target.exists():
            parent = target.parent
            if parent == target:
                return False
            target = parent
        if not target.is_dir():
            return False
        fd, tmp_name = tempfile.mkstemp(prefix=".sp_write_test_", dir=str(target))
        os.close(fd)
        os.unlink(tmp_name)
        return True
    except Exception:
        return False


def reset_storage_mode_cache():
    """Reset cached portable-mode detection (primarily for tests)."""
    global _PORTABLE_MODE_CACHE
    _PORTABLE_MODE_CACHE = None


def is_portable_mode() -> bool:
    """Return True if user data can be written inside the application directory (portable mode)."""
    global _PORTABLE_MODE_CACHE
    if _PORTABLE_MODE_CACHE is not None:
        return _PORTABLE_MODE_CACHE

    if os.environ.get("APPIMAGE") or os.environ.get("APPDIR"):
        _PORTABLE_MODE_CACHE = False
        return False

    base = get_base_path()
    data_dir = base / "data"
    probe_dir = data_dir if data_dir.exists() else base
    _PORTABLE_MODE_CACHE = is_dir_writable(probe_dir)
    return _PORTABLE_MODE_CACHE


def get_user_data_root() -> Path:
    """
    Return the root directory for writable user data.
    In portable mode this is ``get_base_path()``; when installed in a read-only
    location (e.g. Program Files or Linux AppImage) this falls back to the
    platform-specific user data directory.
    """
    if is_portable_mode():
        return get_base_path()
    if sys.platform == "win32":
        local_app_data = os.environ.get("LOCALAPPDATA")
        if local_app_data:
            return Path(local_app_data) / APP_NAME
        return Path.home() / "AppData" / "Local" / APP_NAME
    xdg_data_home = os.environ.get("XDG_DATA_HOME")
    if xdg_data_home:
        return Path(xdg_data_home) / "SPAudiobookPlayer"
    return Path.home() / ".local" / "share" / "SPAudiobookPlayer"


def get_ffmpeg_binary(name: str, configured_path: Optional[str] = None) -> Optional[Path]:
    """
    Locate an ffmpeg/ffprobe executable for the current platform.
    Checks ``configured_path`` first (if it exists), then bundled binaries,
    then falls back to ``shutil.which(name)``.
    """
    if configured_path:
        raw = str(configured_path).strip()
        if raw:
            p = Path(raw)
            if not p.is_absolute():
                p = get_base_path() / p
            if p.is_file():
                return p

    base = get_base_path()
    if sys.platform == "win32":
        bundled = base / "resources" / "bin" / f"{name}.exe"
    else:
        bundled = base / "resources" / "bin" / "linux" / name

    if bundled.is_file():
        return bundled

    system_bin = shutil.which(name)
    if system_bin:
        return Path(system_bin)
    return None


def get_data_dir(create: bool = True) -> Path:
    """Return the writable ``data`` directory and optionally create it."""
    data_dir = get_user_data_root() / "data"
    if create:
        data_dir.mkdir(parents=True, exist_ok=True)
    return data_dir


def get_config_file() -> Path:
    """Return the path to ``settings.ini`` inside the writable ``data`` directory."""
    return get_data_dir(create=True) / "settings.ini"


def migrate_legacy_settings() -> Optional[Path]:
    """
    Migrate legacy ``resources/settings.ini`` to ``data/settings.ini`` if needed.
    Moves the file in portable mode and copies it in read-only (e.g. Program Files) mode.
    Never overwrites an existing ``data/settings.ini``.
    """
    target = get_data_dir(create=True) / "settings.ini"
    if target.exists():
        return target

    legacy = get_base_path() / "resources" / "settings.ini"
    if not legacy.exists():
        return None

    try:
        if is_portable_mode() and is_dir_writable(legacy.parent):
            shutil.move(str(legacy), str(target))
        else:
            shutil.copy2(str(legacy), str(target))
        return target
    except Exception as e:
        print(f"Failed to migrate legacy settings.ini: {e}")
        return None


def to_portable_path(
    path_value: Union[str, Path],
    base_dir: Optional[Path] = None,
    max_parent_levels: int = 1,
) -> str:
    """
    Convert an absolute path to a portable relative path if it resides within
    ``base_dir`` or at most ``max_parent_levels`` parent directories above it.
    Otherwise return the normalized original path.
    """
    if not path_value:
        return ""
    raw = str(path_value).strip()
    if not raw:
        return ""
    if raw.startswith(("http://", "https://")):
        return raw

    p = Path(raw)
    if not p.is_absolute():
        return raw.replace("\\", "/")

    base = Path(base_dir) if base_dir is not None else get_app_root()
    try:
        abs_target = os.path.abspath(raw)
        abs_base = os.path.abspath(str(base))
        drive_t, _ = os.path.splitdrive(abs_target)
        drive_b, _ = os.path.splitdrive(abs_base)
        if drive_t.lower() != drive_b.lower():
            return os.path.normpath(raw)

        rel = os.path.relpath(abs_target, abs_base)
        parts = Path(rel).parts
        up_count = 0
        for part in parts:
            if part == "..":
                up_count += 1
            else:
                break
        if up_count <= max_parent_levels:
            return rel.replace("\\", "/")
    except Exception:
        pass
    return os.path.normpath(raw)


def resolve_portable_path(path_str: Union[str, Path], base_dir: Optional[Path] = None) -> Path:
    """Resolve a potentially relative portable path against ``base_dir`` (default: ``get_app_root()``)."""
    if not path_str:
        return Path("")
    raw = str(path_str).strip()
    if not raw:
        return Path("")
    p = Path(raw)
    if p.is_absolute():
        return Path(os.path.normpath(raw))
    base = Path(base_dir) if base_dir is not None else get_app_root()
    return Path(os.path.normpath(str(base / p)))


def resolve_cover_path(path_str: Optional[str], book_root: Optional[str] = None) -> Optional[Path]:
    """
    Resolve a stored cover path (cached or original) to an absolute Path.
    Supports:
    - absolute paths (legacy)
    - paths relative to ``get_user_data_root()`` or ``get_base_path()`` (e.g. ``data/extracted_covers/...``)
    - paths relative to ``book_root`` (e.g. ``Author/Book/cover.jpg``)
    """
    if not path_str:
        return None
    raw = str(path_str).strip()
    if not raw:
        return None
    p = Path(raw)
    if p.is_absolute():
        return Path(os.path.normpath(raw))

    cand_user = Path(os.path.normpath(str(get_user_data_root() / p)))
    if cand_user.exists():
        return cand_user

    cand_base = Path(os.path.normpath(str(get_base_path() / p)))
    if cand_base.exists():
        return cand_base

    if book_root:
        abs_root = resolve_portable_path(book_root, get_app_root())
        cand_book = Path(os.path.normpath(str(abs_root / p)))
        if cand_book.exists():
            return cand_book
        if not raw.replace("\\", "/").startswith(("data/", "resources/")):
            return cand_book

    if raw.replace("\\", "/").startswith("data/"):
        return cand_user
    return cand_base


def find_relocated_drive(missing_path: str) -> Optional[str]:
    """
    On Windows, if ``missing_path`` does not exist, probe other mounted drive letters
    for the same relative tail (e.g. ``D:\\Audiobooks`` -> ``E:\\Audiobooks``).
    """
    if sys.platform != "win32" or not missing_path:
        return None
    p = Path(missing_path)
    if not p.is_absolute() or p.exists():
        return None
    try:
        import ctypes
        drive, tail = os.path.splitdrive(os.path.abspath(missing_path))
        if not drive or not tail or not tail.strip("\\/"):
            return None
        bitmask = ctypes.windll.kernel32.GetLogicalDrives()
        for i in range(2, 26):  # Skip A: and B:
            if bitmask & (1 << i):
                letter = chr(65 + i) + ":"
                if letter.lower() == drive.lower():
                    continue
                candidate = f"{letter}{tail}"
                if os.path.isdir(candidate):
                    return os.path.normpath(candidate)
    except Exception:
        pass
    return None

ICON_COLOR = "#cccccc"
ICON_STROKE_WIDTH = 2.0

def set_icon_color(color_hex: str):
    """Set the global icon color and clear cache if needed"""
    global ICON_COLOR
    if ICON_COLOR == color_hex:
        return
    ICON_COLOR = color_hex
    get_colored_svg_pixmap.cache_clear()

def set_icon_stroke_width(width: float):
    """Set the global icon stroke width and clear cache if needed"""
    global ICON_STROKE_WIDTH
    if abs(ICON_STROKE_WIDTH - width) < 1e-4:
        return
    ICON_STROKE_WIDTH = width
    get_colored_svg_pixmap.cache_clear()

@lru_cache(maxsize=512)
def get_colored_svg_pixmap(path_str: str, color_hex: str, stroke_width: float) -> QPixmap:
    """Load, recolor and render SVG icon using QSvgRenderer at 64x64 for high quality scaling"""
    import re
    from PyQt6.QtSvg import QSvgRenderer
    try:
        path = Path(path_str)
        svg_content = path.read_text(encoding="utf-8")
        
        def replace_color(match):
            attr = match.group(1)
            val = match.group(2)
            if val.lower() == 'none':
                return f'{attr}="none"'
            return f'{attr}="{color_hex}"'
        
        colored_svg = re.sub(r'(stroke|fill)="([^"]+)"', replace_color, svg_content)
        colored_svg = re.sub(r'stroke-width="([^"]+)"', f'stroke-width="{stroke_width}"', colored_svg)
        
        renderer = QSvgRenderer(colored_svg.encode("utf-8"))
        # Render at 64x64 for high-DPI and crisp scaling
        pixmap = QPixmap(64, 64)
        pixmap.fill(Qt.GlobalColor.transparent)
        
        painter = QPainter(pixmap)
        renderer.render(painter)
        painter.end()
        
        return pixmap
    except Exception as e:
        print(f"Error rendering SVG pixmap {path_str}: {e}")
        return None

def get_colored_svg_icon(path_str: str, color_hex: str, stroke_width: float) -> QIcon:
    pixmap = get_colored_svg_pixmap(path_str, color_hex, stroke_width)
    if pixmap:
        return QIcon(pixmap)
    return QIcon(path_str)

def get_icon(name: str, icons_dir: Path = None, active_color: str = None, stroke_width: float = None) -> QIcon:
    """
    Load an icon by name from the specified or default icons directory
    
    Args:
        name: Icon name (without extension)
        icons_dir: Path to the icons folder (defaults to ./resources/icons)
        active_color: Optional hex color for State.On (checked) state
        stroke_width: Optional SVG stroke width override
    
    Returns:
        QIcon or an empty icon if not found
    """
    if icons_dir is None:
        icons_dir = get_base_path() / "resources" / "icons"
    
    sw = stroke_width if stroke_width is not None else ICON_STROKE_WIDTH

    # SVG has priority
    svg_path = icons_dir / f"{name}.svg"
    if svg_path.exists():
        if active_color:
            icon = QIcon()
            # Render normal/off state
            pixmap_off = get_colored_svg_pixmap(str(svg_path), ICON_COLOR, sw)
            if pixmap_off:
                icon.addPixmap(pixmap_off, QIcon.Mode.Normal, QIcon.State.Off)
                icon.addPixmap(pixmap_off, QIcon.Mode.Active, QIcon.State.Off)
                icon.addPixmap(pixmap_off, QIcon.Mode.Selected, QIcon.State.Off)
            
            # Render checked/on state
            pixmap_on = get_colored_svg_pixmap(str(svg_path), active_color, sw)
            if pixmap_on:
                icon.addPixmap(pixmap_on, QIcon.Mode.Normal, QIcon.State.On)
                icon.addPixmap(pixmap_on, QIcon.Mode.Active, QIcon.State.On)
                icon.addPixmap(pixmap_on, QIcon.Mode.Selected, QIcon.State.On)
            return icon
        else:
            return get_colored_svg_icon(str(svg_path), ICON_COLOR, sw)
        
    # Fallback to other formats
    for ext in ['.png', '.ico']:
        path = icons_dir / f"{name}{ext}"
        if path.exists():
            if name == "app_icon" and ext == ".png":
                pixmap = QPixmap(str(path))
                if not pixmap.isNull() and (pixmap.width() > 256 or pixmap.height() > 256):
                    icon = QIcon()
                    for size in (16, 32, 48, 64, 128, 256):
                        icon.addPixmap(
                            pixmap.scaled(
                                size,
                                size,
                                Qt.AspectRatioMode.KeepAspectRatio,
                                Qt.TransformationMode.SmoothTransformation,
                            )
                        )
                    return icon
            return QIcon(str(path))
    
    return QIcon()

@lru_cache(maxsize=512)
def load_icon(file_path: Path, target_size: int, force_square: bool = False) -> QIcon:
    """Load, scale and return a QIcon from a file path"""
    if file_path.exists() and file_path.is_file():
        pixmap = QPixmap(str(file_path))
        if not pixmap.isNull():
            size_px = int(target_size * 1.5)
            
            # 1. Scale original image once (Foreground)
            fg = pixmap.scaled(size_px, size_px, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            
            if force_square and (fg.width() < size_px or fg.height() < size_px):
                # Create a square canvas
                result = QPixmap(size_px, size_px)
                result.fill(Qt.GlobalColor.black)
                
                painter = QPainter(result)
                try:
                    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
                    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
                    
                    # Logic to fill gaps by stretching edges
                    blur_factor = 0.05 # Strong blur for the background
                    
                    if fg.height() < size_px: # Landscape
                        y_offset = (size_px - fg.height()) // 2
                        
                        # Top
                        if y_offset > 0:
                            top_strip = fg.copy(0, 0, fg.width(), 1)
                            top_bg = top_strip.scaled(size_px, y_offset, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
                            # Blur
                            small = top_bg.scaled(int(size_px * blur_factor), int(y_offset * blur_factor) or 1, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
                            blurred = small.scaled(size_px, y_offset, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
                            painter.drawPixmap(0, 0, blurred)
                        
                        # Bottom
                        if size_px - (y_offset + fg.height()) > 0:
                            bot_h = size_px - (y_offset + fg.height())
                            bot_strip = fg.copy(0, fg.height()-1, fg.width(), 1)
                            bot_bg = bot_strip.scaled(size_px, bot_h, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
                            # Blur
                            small = bot_bg.scaled(int(size_px * blur_factor), int(bot_h * blur_factor) or 1, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
                            blurred = small.scaled(size_px, bot_h, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
                            painter.drawPixmap(0, y_offset + fg.height(), blurred)
                        
                    elif fg.width() < size_px: # Portrait
                        x_offset = (size_px - fg.width()) // 2
                        
                        # Left
                        if x_offset > 0:
                            left_strip = fg.copy(0, 0, 1, fg.height())
                            left_bg = left_strip.scaled(x_offset, size_px, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
                            # Blur
                            small = left_bg.scaled(int(x_offset * blur_factor) or 1, int(size_px * blur_factor), Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
                            blurred = small.scaled(x_offset, size_px, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
                            painter.drawPixmap(0, 0, blurred)
                        
                        # Right
                        if size_px - (x_offset + fg.width()) > 0:
                            right_w = size_px - (x_offset + fg.width())
                            right_strip = fg.copy(fg.width()-1, 0, 1, fg.height())
                            right_bg = right_strip.scaled(right_w, size_px, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
                            # Blur
                            small = right_bg.scaled(int(right_w * blur_factor) or 1, int(size_px * blur_factor), Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
                            blurred = small.scaled(right_w, size_px, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
                            painter.drawPixmap(x_offset + fg.width(), 0, blurred)
                        
                    # 2. Draw original image in center
                    x = (size_px - fg.width()) // 2
                    y = (size_px - fg.height()) // 2
                    painter.drawPixmap(x, y, fg)
                finally:
                    painter.end()
                
                pixmap = result
            else:
                 pixmap = fg
            
            icon = QIcon()
            icon.addPixmap(pixmap)
            return icon
    return None

def resize_icon(icon: QIcon, size: int) -> QIcon:
    """Resize an existing QIcon to the specified size"""
    return QIcon(icon.pixmap(QSize(size, size)))

def format_duration(seconds):
    """Format duration in seconds to a human readable string for tree display"""
    if not seconds:
        return ""
    hours, remainder = divmod(int(seconds), 3600)
    minutes, secs = divmod(remainder, 60)
    if hours:
        return trf("formats.duration_hours", hours=hours, minutes=minutes)
    return trf("formats.duration_minutes", minutes=minutes) if minutes else trf("formats.duration_seconds", seconds=secs)

def format_time(seconds):
    """Format time in seconds to HH:MM:SS string"""
    if seconds < 0:
        seconds = 0
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    secs = int(seconds % 60)
    return trf("formats.time_hms", hours=hours, minutes=minutes, seconds=secs)

def format_time_short(seconds):
    """Format time in seconds to MM:SS string"""
    if seconds < 0:
        seconds = 0
    minutes = int(seconds // 60)
    secs = int(seconds % 60)
    return trf("formats.time_ms", minutes=minutes, seconds=secs)

def format_size(size_bytes: int) -> str:
    """Format bytes into human readable string"""
    if size_bytes < 1024:
        return f"{size_bytes} B"
    elif size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.1f} KB"
    elif size_bytes < 1024 * 1024 * 1024:
        return f"{size_bytes / (1024 * 1024):.1f} MB"
    else:
        return f"{size_bytes / (1024 * 1024 * 1024):.1f} GB"

class OutputCapture(io.StringIO):
    """Intercepts print output and sends it via signals"""
    def __init__(self, signal, interval: float = 0):
        """Initialize the capture with an optional GUI batching interval in seconds."""
        super().__init__()
        self.signal = signal
        self._real_stdout = sys.__stdout__
        self._interval = interval
        self._pending = []
        self._lock = threading.RLock()
        self._emitting = False
        self._timer = None
        self._last_emit = time.monotonic()

    def _emit_pending(self):
        if self._emitting:
            return
        self._emitting = True
        try:
            while self._pending and self._timer is None:
                text = "".join(self._pending)
                self._pending.clear()
                self._last_emit = time.monotonic()
                # Finish delivering this batch before sending any reentrant writes.
                self.signal.emit(text)
        finally:
            self._emitting = False

    def flush_pending(self):
        """Send remaining messages before the worker reports completion."""
        with self._lock:
            if self._timer is not None:
                self._timer.cancel()
                self._timer = None
            self._emit_pending()

    def _buffer_text(self, text):
        with self._lock:
            self._pending.append(text)
            if self._timer is None:
                delay = self._interval - (time.monotonic() - self._last_emit)
                if delay <= 0:
                    self._emit_pending()
                else:
                    self._timer = threading.Timer(delay, self.flush_pending)
                    self._timer.daemon = True
                    self._timer.start()

    def write(self, text):
        """Write text to the signal and original stdout"""
        if text:
            # Send to signal
            if self._interval:
                self._buffer_text(text)
            else:
                self.signal.emit(text)
            # Duplicate to real stdout for debugging
            if self._real_stdout:
                try:
                    self._real_stdout.write(text)
                except UnicodeEncodeError:
                    # Handle cases where console doesn't support the encoding
                    try:
                        safe_text = text.encode(self._real_stdout.encoding or 'utf-8', errors='replace').decode(self._real_stdout.encoding or 'utf-8')
                        self._real_stdout.write(safe_text)
                    except Exception:
                        pass
    
    def flush(self):
        """Flush the original stdout"""
        if self._real_stdout:
            self._real_stdout.flush()
