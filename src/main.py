import sys
import os
import io
import subprocess
import sqlite3
import configparser
import threading
import shutil
from pathlib import Path
from typing import Dict, List, Tuple, Optional

ROOT_DIR = Path(__file__).parent
from PyQt6.QtWidgets import (
    QMainWindow,
    QWidget,
    QVBoxLayout,
    QSplitter,
    QApplication,
    QMessageBox,
    QHBoxLayout,
    QLineEdit,
    QMenu,
    QStyle,
    QPushButton,
    QButtonGroup,
    QDialog,
    QDialogButtonBox,
    QGroupBox,
    QLabel,
    QFileDialog,
    QSlider,
    QProgressBar,
    QListWidget,
    QListWidgetItem,
    QFrame,
    QTextEdit,
    QSizePolicy,
    QGraphicsBlurEffect,
    QToolTip,
    QToolButton,
    QSystemTrayIcon,
)
from PyQt6.QtCore import (
    Qt,
    QTimer,
    QSize,
    pyqtSignal,
    QRect,
    QRectF,
    QPoint,
    QPointF,
    QThread,
    QByteArray,
    QUrl,
)
from PyQt6.QtGui import (
    QIcon,
    QAction,
    QPixmap,
    QBrush,
    QColor,
    QFont,
    QPen,
    QPainter,
    QPolygon,
    QTextCursor,
    QPainterPath,
    QFontMetrics,
    QDesktopServices,
)
from bass_player import BassPlayer
from database import DatabaseManager
from styles import StyleManager
import ctypes
if sys.platform == "win32":
    from ctypes import wintypes
from hotkeys import HotKeyManager
from player import PlayerWidget, PlaybackController, MicroPlayerWidget
from translations import (
    tr,
    trf,
    get_available_languages,
    get_language,
    set_language,
    Language,
)
from utils import (
    get_base_path,
    get_app_root,
    get_user_data_root,
    get_data_dir,
    get_config_file,
    get_ffmpeg_binary,
    migrate_legacy_settings,
    to_portable_path,
    resolve_portable_path,
    find_relocated_drive,
    get_icon,
    load_icon,
    resize_icon,
    format_duration,
    format_time,
    format_time_short,
    format_size,
    OutputCapture,
    set_icon_color,
    set_icon_stroke_width,
)
from listening_tracker import ListeningTracker
from library import (
    ScannerThread,
    ScanProgressDialog,
    LibraryTree,
    MultiLineDelegate,
    LibraryWidget,
    CopyThread,
)
from single_instance import SingleInstanceManager

DEFAULT_PLAYER_BUTTONS_ORDER = (
    "timer,id3,subtitles,auto_rewind,bookmarks,separator,volume_boost,deesser,compressor,noise_suppression,pitch,mono"
)
DEFAULT_PLAYER_BUTTONS_VISIBLE = (
    "timer,id3,subtitles,auto_rewind,bookmarks,volume_boost,deesser,compressor,noise_suppression,pitch,mono"
)
PLAYER_BUTTON_WIDTHS = {
    "timer": 40,
    "id3": 40,
    "subtitles": 40,
    "auto_rewind": 40,
    "bookmarks": 60,
    "volume_boost": 40,
    "deesser": 40,
    "compressor": 40,
    "noise_suppression": 40,
    "pitch": 40,
    "mono": 40,
}
PLAYER_BUTTON_SPACING = 5


class _DeferredTaskbarProgress:
    """Lightweight placeholder until taskbar_progress (comtypes) is lazily initialized."""

    taskbar = None

    def set_hwnd(self, hwnd: int):
        pass

    def set_normal(self):
        pass

    def set_paused(self):
        pass

    def update_for_playback(self, *args, **kwargs):
        pass

    def refresh_state(self):
        pass

    def clear(self):
        pass


class AudiobookPlayerWindow(QMainWindow):
    status_requested = pyqtSignal(str)

    def __init__(self):
        """Initialize the main application window, establishing directory structures, loading configurations, and assembling core components"""
        super().__init__()

        # Filesystem path orchestration
        self.script_dir = get_base_path()
        self.config_dir = self.script_dir / "resources"
        self.data_dir = get_data_dir()

        self.config_file = get_config_file()
        self.db_file = self.data_dir / "audiobooks.db"
        self.icons_dir = self.config_dir / "icons"

        # Auto-rewind state tracking
        self.single_instance_manager: Optional[SingleInstanceManager] = None
        self.auto_rewind = False
        self.deesser_enabled = False
        self.compressor_enabled = False
        self.noise_suppression_enabled = False
        self.vad_threshold = 90  # Default 90% (0-100)
        self.vad_grace_period = 0  # Default 0 (0-100)
        self.vad_retroactive_grace = 0  # Default 0 (0-100)
        self.deesser_preset = 1  # 0=Light, 1=Medium, 2=Strong
        self.compressor_preset = 1  # 0=Light, 1=Medium, 2=Strong
        self.pitch_enabled = False
        self.pitch_value = 0.0
        self.mono_enabled = False
        self.last_pause_time = None
        self.sleep_timer_mode = None  # None, "minutes", "end_of_chapter"
        self.sleep_timer_remaining_sec = 0.0
        self.sleep_timer_last_minutes = 30
        self._sleep_timer_last_tick = None
        self.show_visualizer = True
        self.show_nesting_lines = True
        self.nesting_lines_single_color = True
        self.nesting_lines_color = "#808080"
        self.show_detailed_info = True
        self.show_status_triangle = True
        self.show_statusbar = False
        self.show_subtitles = False
        self.subtitle_autoscroll = True
        
        # Book info settings
        self.show_info_progress = True
        self.show_info_file_count = True
        self.show_info_duration = True
        self.show_info_size = True
        self.show_info_technical = True
        self.show_info_year_written = True
        self.show_info_year_recorded = True
        self.show_info_language = False
        self.info_order = "progress,file_count,duration,size,technical,year_written,year_recorded,language"
        self.player_buttons_order = DEFAULT_PLAYER_BUTTONS_ORDER
        self.player_buttons_visible = DEFAULT_PLAYER_BUTTONS_VISIBLE
        self.normal_geometry = None
        self.minimal_geometry = None
        self.normal_splitter_state = None
        self.player_splitter_state = None
        self.player_saved_splitter_state = None
        self.always_on_top = False
        self.remember_filter_folders = True
        self.library_show_folders = {
            "all": False,
            "not_started": False,
            "in_progress": False,
            "completed": False,
        }

        # Load user configurations and localization settings
        self.db_manager = DatabaseManager(self.db_file)
        self.player = BassPlayer()

        self.load_settings()
        self.load_language_preference()

        # Configure window aesthetics
        self.setWindowTitle(tr("window.title"))
        self.setWindowIcon(get_icon("app_icon", self.icons_dir))

        # Dependency Injection and Component Instantiation
        self.playback_controller = PlaybackController(self.player, self.db_manager)
        if self.default_path:
            self.playback_controller.library_root = Path(self.default_path)

        # Initialize listening tracker for statistics
        self.listening_tracker = ListeningTracker(self.db_manager)
        self.playback_controller.listening_tracker = self.listening_tracker
        self.playback_controller.on_load_start = self.on_stream_load_start
        self.playback_controller.on_load_error = self.on_stream_load_error
        self.playback_controller.on_status_update = self._on_playback_status
        self.status_requested.connect(self.statusBar().showMessage)

        self.taskbar_progress = _DeferredTaskbarProgress()

        # UI Presentation Delegate Initialization
        self.delegate = None
        try:
            self.delegate = MultiLineDelegate(self)
            self.delegate.audiobook_row_height = self.audiobook_row_height
            self.delegate.folder_row_height = self.folder_row_height
            self.delegate.audiobook_icon_size = self.audiobook_icon_size
            self.delegate.show_nesting_lines = self.show_nesting_lines
            self.delegate.nesting_lines_single_color = self.nesting_lines_single_color
            self.delegate.nesting_lines_color = self.nesting_lines_color
            self.delegate.show_detailed_info = self.show_detailed_info
            self.delegate.show_status_triangle = self.show_status_triangle
            self.delegate.show_info_progress = self.show_info_progress
            self.delegate.show_info_file_count = self.show_info_file_count
            self.delegate.show_info_duration = self.show_info_duration
            self.delegate.show_info_size = self.show_info_size
            self.delegate.show_info_technical = self.show_info_technical
            self.delegate.show_info_year_written = self.show_info_year_written
            self.delegate.show_info_year_recorded = self.show_info_year_recorded
            self.delegate.show_info_language = self.show_info_language
            self.delegate.info_order = self.info_order
        except Exception as e:
            print(f"Failed to create delegate: {e}")

        # Interface assembly and event mapping
        self.micro_player: Optional[MicroPlayerWidget] = None
        self.micro_tray: Optional[QSystemTrayIcon] = None
        self.micro_interface = False
        self.setup_ui()
        self.setup_menu()
        self.connect_signals()

        # Initialize hotkey manager (defer global HWND registration until after window.show())
        self.hotkey_manager = HotKeyManager(self, defer_global=True)

        # Data hydration (session recovery is deferred to _post_show_init so window appears immediately)
        self.library_widget.load_audiobooks()

        # Periodic UI synchronization timer (e.g., for playback position)
        self.timer = QTimer()
        self.timer.timeout.connect(self.update_ui)
        self.timer.start(100)

        # Window geometry restoration
        display_restored = False
        if self.saved_geometry_hex:
            display_restored = self.restoreGeometry(
                QByteArray.fromHex(self.saved_geometry_hex.encode())
            )

        if not display_restored:
            # Fallback to manual coordinates, but ensure they are sane
            # Fix potential "creeping" issues from previous bugs where coordinates became negative or zero
            safe_x = max(0, self.window_x)
            safe_y = max(30, self.window_y)  # Ensure title bar is likely visible
            safe_width = max(self.minimal_width, self.window_width)
            safe_height = max(450, self.window_height)
            self.setGeometry(safe_x, safe_y, safe_width, safe_height)

        # Final Safety Check: Ensure window is actually visible on the screen
        # This catches cases where restored geometry might be on a disconnected monitor
        # or if calculations were still wrong.
        screen_geo = self.screen().availableGeometry()
        frame_geo = self.frameGeometry()

        # If the top-left corner is completely out of bounds or the title bar is cut off
        if not screen_geo.intersects(frame_geo) or frame_geo.top() < screen_geo.top():
            # Reset to center of screen
            center_point = screen_geo.center()
            frame_geo.moveCenter(center_point)
            self.move(frame_geo.topLeft())

        # Apply final size constraints and force minimal dimension if active
        if getattr(self, "minimal_interface", False):
            if self.isMaximized() or self.isFullScreen():
                self.setWindowState(
                    self.windowState()
                    & ~Qt.WindowState.WindowMaximized
                    & ~Qt.WindowState.WindowFullScreen
                )
            self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint, False)
            mh = self.get_minimal_height()
            self.setFixedSize(self.minimal_width, mh)
        else:
            self.setMinimumSize(self.normal_min_width, self.normal_min_height)
            if hasattr(self, "setMaximumSize"):
                self.setMaximumSize(16777215, 16777215)

        if self.always_on_top:
            self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)

        if not self.playback_controller.current_audiobook_path:
            self.statusBar().showMessage(tr("status.load_library"))

        # Blur Effect Stacking logic to handle nested modal dialogs
        self._blur_count = 0

        # Drop Overlay
        self.drop_overlay = QLabel(
            tr("window.drop_files") + "\n\n" + tr("window.drop_hint"), self
        )
        self.drop_overlay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.drop_overlay.setObjectName("dropOverlay")
        self.drop_overlay.hide()
        self.drop_overlay.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._blur_effect = None

        # Ensure the main window has focus so hotkeys work correctly
        # Ensure the main window has focus so hotkeys work correctly
        self.setFocus()

        # Enable Drag and Drop
        self.setAcceptDrops(True)
        self._initial_reveal_done = False
        self._post_show_init_done = False

        # Deferred post-show initialization (session restore, global hotkeys, taskbar COM, remaining BASS plugins)
        QTimer.singleShot(0, self._post_show_init)
        QTimer.singleShot(150, self._init_taskbar_integration)

        # Auto-check for updates on startup (delayed)
        QTimer.singleShot(3000, self.check_for_updates_auto)

    def load_language_preference(self):
        """Retrieve and apply the user's preferred application language from the configuration file"""
        config = configparser.ConfigParser()
        config.read(self.config_file, encoding="utf-8")

        lang_code = config.get("Display", "language", fallback="en")

        # Verify language code exists in available languages
        available_codes = [lang[0] for lang in get_available_languages()]
        if lang_code in available_codes:
            set_language(lang_code)
        else:
            set_language(Language.RUSSIAN)

    def save_language_preference(self):
        """Commit the current language setting to the persistent configuration file"""
        config = configparser.ConfigParser()
        config.read(self.config_file, encoding="utf-8")

        if "Display" not in config:
            config["Display"] = {}

        config["Display"]["language"] = get_language()

        with open(self.config_file, "w", encoding="utf-8") as f:
            config.write(f)

    def setup_ui(self):
        """Build the top-level interface structure using a splitter to contain the library and player widgets"""
        central = QWidget()
        self.setCentralWidget(central)
        main_layout = QVBoxLayout(central)
        main_layout.setContentsMargins(5, 5, 5, 5)

        # Horizontal Splitter for layout flexibility
        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setChildrenCollapsible(True)

        # Audiobook Library Component
        self.library_widget = LibraryWidget(
            self.db_manager,
            {
                "audiobook_icon_size": self.audiobook_icon_size,
                "folder_icon_size": self.folder_icon_size,
                "default_cover_file": self.default_cover_file,
                "folder_cover_file": self.folder_cover_file,
                "default_path": self.default_path,
                "library_paths": getattr(self, "library_paths", [self.default_path] if self.default_path else []),
                "excluded_library_paths": getattr(self, "excluded_library_paths", []),
                "source_filter_active": getattr(self, "source_filter_active", False),
                "selected_sources": getattr(self, "selected_sources", set()),
                "ffprobe_path": self.ffprobe_path,
                "tag_filter_active": self.tag_filter_active,
                "tag_filter_ids": self.tag_filter_ids,
                "meta_filter_active": self.meta_filter_active,
                "current_meta_filter": self.current_meta_filter,
                "filter_mode": self.library_filter_mode,
                "favorites_active": self.library_favorites_active,
                "sort_orders": self.library_sort_orders,
                "sort_fields": self.library_sort_fields,
                "remember_filter_folders": self.remember_filter_folders,
                "show_folders_by_filter": self.library_show_folders,
                "opus_workers": self.opus_workers,
                "tile_view": self.library_tile_view,
                "show_nesting_lines": self.show_nesting_lines,
                "nesting_lines_single_color": self.nesting_lines_single_color,
                "nesting_lines_color": self.nesting_lines_color,
            },
            self.delegate,
            show_folders=self.show_folders,
            show_filter_labels=self.show_filter_labels,
        )
        self.library_widget.show_status_triangle = self.show_status_triangle
        self.library_widget.nesting_lines_single_color = self.nesting_lines_single_color
        self.library_widget.nesting_lines_color = self.nesting_lines_color
        self.library_widget.setMinimumWidth(200)
        self.splitter.addWidget(self.library_widget)

        # Playback Controls Component
        self.player_widget = PlayerWidget()
        self.player_widget.set_volume(self.player.vol_pos)
        self.apply_player_buttons_settings(self.player_buttons_order, self.player_buttons_visible)
        self.player_widget.id3_btn.setChecked(self.show_id3)
        self.player_widget.on_id3_toggled(self.show_id3)

        self.player_widget.id3_toggled_signal.connect(self.on_id3_state_toggled)

        self.player_widget.auto_rewind_toggled_signal.connect(
            self.on_auto_rewind_state_toggled
        )

        self.player_widget.deesser_toggled_signal.connect(self.on_deesser_state_toggled)

        self.player_widget.compressor_toggled_signal.connect(
            self.on_compressor_state_toggled
        )

        self.player_widget.noise_suppression_toggled_signal.connect(
            self.on_noise_suppression_state_toggled
        )

        self.player_widget.pitch_toggled_signal.connect(self.on_pitch_toggled)
        self.player_widget.pitch_changed_signal.connect(self.on_pitch_changed)
        self.player_widget.mono_toggled_signal.connect(self.on_mono_toggled)
        self.player_widget.volume_boost_toggled_signal.connect(self.player.set_volume_boost)
        self.player_widget.volume_boost_level_changed_signal.connect(self.player.set_volume_boost_level)

        # VAD threshold slider
        self.player_widget.vad_threshold_changed_signal.connect(
            self.on_vad_threshold_changed
        )

        # VAD grace period sliders
        self.player_widget.vad_grace_period_changed_signal.connect(
            self.on_vad_grace_period_changed
        )
        self.player_widget.vad_retroactive_grace_changed_signal.connect(
            self.on_vad_retro_grace_changed
        )

        # DeEsser & Compressor Presets
        self.player_widget.deesser_preset_changed_signal.connect(
            self.on_deesser_preset_changed
        )
        self.player_widget.compressor_preset_changed_signal.connect(
            self.on_compressor_preset_changed
        )
        self.player_widget.subtitles_toggled_signal.connect(
            self.on_subtitles_state_toggled
        )
        self.player_widget.subtitle_panel.font_size_changed.connect(
            self.on_subtitle_font_size_changed
        )
        self.player_widget.subtitle_panel.translation_on_hover_changed.connect(
            self.on_subtitle_translation_on_hover_changed
        )
        self.player_widget.subtitle_panel.autoscroll_changed.connect(
            self.on_subtitle_autoscroll_changed
        )
        self.player_widget.timer_toggled_signal.connect(self.on_timer_toggled)
        self.player_widget.timer_minutes_changed_signal.connect(self.on_timer_minutes_changed)
        self.player_widget.timer_mode_changed_signal.connect(self.on_timer_mode_changed)

        # Set initial states
        self.player_widget.id3_btn.setChecked(self.show_id3)
        self.player_widget.auto_rewind_btn.setChecked(self.auto_rewind)
        self.player_widget.deesser_btn.setChecked(self.deesser_enabled)
        self.player_widget.compressor_btn.setChecked(self.compressor_enabled)
        if getattr(self.player, "has_noise_suppression", getattr(self.player, "has_vst", False)):
            self.player_widget.noise_suppression_btn.setChecked(
                self.noise_suppression_enabled
            )
        else:
            self.player_widget.noise_suppression_btn.setChecked(False)
            self.player_widget.noise_suppression_btn.setEnabled(False)
            self.player_widget.noise_suppression_btn.setToolTip(
                tr("player.tooltip_noise_suppression_windows_only")
            )
        self.player_widget.pitch_btn.setChecked(self.pitch_enabled)
        self.player_widget.mono_btn.setChecked(self.mono_enabled)
        self.player_widget.volume_boost_btn.setChecked(self.volume_boost_enabled)
        self.player_widget.set_volume_boost_level_value(self.volume_boost_level)
        self.player_widget.play_btn.visualizer_enabled = self.show_visualizer
        self.player_widget.subtitles_btn.setChecked(self.show_subtitles)
        self.player_widget._on_subtitles_toggled(self.show_subtitles)
        # Restore player splitter states
        if getattr(self, "player_saved_splitter_state", None):
            try:
                self.player_widget._saved_splitter_state = QByteArray.fromHex(
                    self.player_saved_splitter_state.encode()
                )
            except Exception:
                pass
        if getattr(self, "player_splitter_state", None):
            try:
                self.player_widget.splitter.restoreState(
                    QByteArray.fromHex(self.player_splitter_state.encode())
                )
            except Exception:
                pass
        self.player_widget.subtitle_panel.font_size = self.subtitle_font_size
        self.player_widget.subtitle_panel.translation_on_hover = (
            self.subtitle_translation_on_hover
        )
        self.player_widget.subtitle_panel.autoscroll = (
            self.subtitle_autoscroll
        )
        self.player_widget.subtitle_panel.translation_target_lang = (
            self.subtitle_target_lang
        )
        self.player_widget.subtitle_panel.translation_provider = (
            self.subtitle_translation_provider
        )

        # Set initial values for sliders
        self.player_widget.set_vad_threshold_value(self.vad_threshold)
        self.player_widget.set_vad_grace_value(self.vad_grace_period)
        self.player_widget.set_vad_retro_value(self.vad_retroactive_grace)
        self.player_widget.set_deesser_preset_value(self.deesser_preset)
        self.player_widget.set_compressor_preset_value(self.compressor_preset)
        self.player_widget.set_pitch_value(self.pitch_value)
        self.player_widget.set_timer_minutes_value(self.sleep_timer_last_minutes)

        self.splitter.addWidget(self.player_widget)
        self.splitter.setStretchFactor(0, 1)
        self.splitter.setStretchFactor(1, 0)

        main_layout.addWidget(self.splitter, 1)

        # Apply Minimal Interface state
        if getattr(self, "minimal_interface", False):
            mh = self.get_minimal_height()
            self.setFixedSize(self.minimal_width, mh)
            self.library_widget.hide()
            self.player_widget.file_list.hide()
        else:
            self.setMinimumSize(self.normal_min_width, self.normal_min_height)
            if hasattr(self, "setMaximumSize"):
                self.setMaximumSize(16777215, 16777215)

    def setup_menu(self):
        """Construct the main application menu bar, including Library, View, and Help menus with localized actions"""
        menubar = self.menuBar()

        library_menu = menubar.addMenu(tr("menu.library"))

        # Global Settings Context
        self.settings_action = QAction(tr("menu.settings"), self)
        self.settings_action.setIcon(get_icon("menu_settings"))
        self.settings_action.setShortcut("Ctrl+,")
        self.settings_action.triggered.connect(lambda: self.show_settings(0))
        library_menu.addAction(self.settings_action)

        library_menu.addSeparator()

        # Directory Synchronization
        self.scan_action = QAction(tr("menu.scan"), self)
        self.scan_action.setIcon(get_icon("menu_scan"))
        self.scan_action.setShortcut("Ctrl+R")
        self.scan_action.triggered.connect(self.rescan_directory)
        library_menu.addAction(self.scan_action)

        library_menu.addSeparator()

        # Listening Statistics
        self.statistics_action = QAction(tr("menu.statistics"), self)
        self.statistics_action.setIcon(get_icon("statistics"))
        self.statistics_action.setShortcut("Ctrl+T")
        self.statistics_action.triggered.connect(self.show_statistics)
        library_menu.addAction(self.statistics_action)

        # Open Library Folder
        self.open_folder_action = QAction(tr("menu.open_library_folder"), self)
        self.open_folder_action.setIcon(get_icon("context_open_folder"))
        self.open_folder_action.triggered.connect(self.open_library_folder)

        view_menu = menubar.addMenu(tr("menu.view"))

        # Language Selection Nested Menu
        self.language_menu = view_menu.addMenu(tr("menu.language"))
        self.language_menu.setIcon(get_icon("languages"))

        available_langs = get_available_languages()
        self.language_actions = {}

        for code, name in available_langs:
            action = QAction(name, self)
            action.setCheckable(True)
            action.setChecked(get_language() == code)
            # Use default argument to capture current loop variable
            action.triggered.connect(lambda checked, c=code: self.change_language(c))
            self.language_menu.addAction(action)
            self.language_actions[code] = action

        view_menu.addSeparator()

        # Library Visibility & Navigation
        self.reveal_action = QAction(tr("menu.reveal_current"), self)
        self.reveal_action.setIcon(get_icon("locate"))
        self.reveal_action.setShortcut("L")
        self.reveal_action.triggered.connect(self.reveal_current_audiobook)
        view_menu.addAction(self.reveal_action)

        self.expand_action = QAction(tr("menu.expand_all"), self)
        self.expand_action.setIcon(get_icon("expand"))
        self.expand_action.setShortcut("E")
        self.expand_action.triggered.connect(self.library_widget.expand_all_folders)
        view_menu.addAction(self.expand_action)

        self.collapse_action = QAction(tr("menu.collapse_all"), self)
        self.collapse_action.setIcon(get_icon("collapse"))
        self.collapse_action.setShortcut("W")
        self.collapse_action.triggered.connect(self.library_widget.collapse_all_folders)
        view_menu.addAction(self.collapse_action)

        view_menu.addSeparator()

        # Minimal Interface Toggle
        self.minimal_interface_action = QAction(tr("menu.minimal_interface"), self)
        self.minimal_interface_action.setCheckable(True)
        self.minimal_interface_action.setChecked(
            getattr(self, "minimal_interface", False)
        )
        self.minimal_interface_action.setShortcut("P")
        self.minimal_interface_action.triggered.connect(self.toggle_minimal_interface)
        view_menu.addAction(self.minimal_interface_action)

        # Micro Player Toggle
        self.micro_interface_action = QAction(tr("menu.micro_interface"), self)
        self.micro_interface_action.setCheckable(True)
        self.micro_interface_action.setChecked(
            getattr(self, "micro_interface", False)
        )
        self.micro_interface_action.setShortcut("Shift+P")
        self.micro_interface_action.triggered.connect(self.toggle_micro_interface)
        view_menu.addAction(self.micro_interface_action)

        # Always on Top Toggle
        self.always_on_top_action = QAction(tr("menu.always_on_top"), self)
        self.always_on_top_action.setCheckable(True)
        self.always_on_top_action.setChecked(self.always_on_top)
        self.always_on_top_action.setShortcut("T")
        self.always_on_top_action.triggered.connect(self.toggle_always_on_top)
        view_menu.addAction(self.always_on_top_action)

        # Define actions for settings compatibility and tests (not added to View menu)
        self.visualizer_action = QAction(tr("menu.visualizer", "Visualizer"), self)
        self.visualizer_action.setCheckable(True)
        self.visualizer_action.setChecked(self.show_visualizer)
        self.visualizer_action.triggered.connect(self.toggle_visualizer)

        self.nesting_lines_action = QAction(tr("menu.show_nesting_lines"), self)
        self.nesting_lines_action.setCheckable(True)
        self.nesting_lines_action.setChecked(self.show_nesting_lines)
        self.nesting_lines_action.triggered.connect(self.toggle_nesting_lines)

        self.show_status_triangle_action = QAction(tr("menu.show_status_triangle"), self)
        self.show_status_triangle_action.setCheckable(True)
        self.show_status_triangle_action.setChecked(self.show_status_triangle)
        self.show_status_triangle_action.triggered.connect(self.toggle_status_triangle)

        self.statusbar_action = QAction(tr("menu.show_statusbar"), self)
        self.statusbar_action.setCheckable(True)
        self.statusbar_action.setChecked(self.show_statusbar)
        self.statusbar_action.triggered.connect(self.toggle_statusbar)

        self.remember_filter_folders_action = QAction(tr("menu.remember_filter_folders"), self)
        self.remember_filter_folders_action.setCheckable(True)
        self.remember_filter_folders_action.setChecked(self.remember_filter_folders)
        self.remember_filter_folders_action.triggered.connect(self.toggle_remember_filter_folders)

        # Appearance Settings Action
        self.appearance_action = QAction(tr("appearance.title"), self)
        self.appearance_action.setIcon(get_icon("palette"))
        self.appearance_action.triggered.connect(self.show_appearance_settings)
        view_menu.addAction(self.appearance_action)

        help_menu = menubar.addMenu(tr("menu.help"))

        # Check for Updates
        self.check_update_action = QAction(tr("menu.check_updates"), self)
        self.check_update_action.setIcon(get_icon("update"))
        self.check_update_action.triggered.connect(self.check_for_updates_manual)
        help_menu.addAction(self.check_update_action)

        help_menu.addSeparator()

        # About Dialog Trigger
        self.about_action = QAction(tr("menu.about"), self)
        self.about_action.setIcon(get_icon("menu_about"))
        self.about_action.triggered.connect(self.show_about)
        help_menu.addAction(self.about_action)

        # Quick Mini / Micro Player buttons in the top-right corner of the menu bar
        if not getattr(self, "_menu_corner_widget", None):
            corner_widget = QWidget(menubar)
            corner_layout = QHBoxLayout(corner_widget)
            corner_layout.setContentsMargins(0, 0, 0, 0)
            corner_layout.setSpacing(2)

            self.mini_corner_btn = QToolButton(corner_widget)
            self.mini_corner_btn.setObjectName("miniCornerBtn")
            self.mini_corner_btn.setIcon(get_icon("chevron-down"))
            self.mini_corner_btn.setIconSize(QSize(14, 14))
            self.mini_corner_btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            self.mini_corner_btn.setCheckable(True)
            self.mini_corner_btn.setAutoRaise(True)
            self.mini_corner_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self.mini_corner_btn.clicked.connect(self.toggle_minimal_interface)
            corner_layout.addWidget(self.mini_corner_btn)

            self.micro_corner_btn = QToolButton(corner_widget)
            self.micro_corner_btn.setObjectName("microCornerBtn")
            self.micro_corner_btn.setIcon(get_icon("collapse"))
            self.micro_corner_btn.setIconSize(QSize(14, 14))
            self.micro_corner_btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            self.micro_corner_btn.setAutoRaise(True)
            self.micro_corner_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self.micro_corner_btn.clicked.connect(lambda: self.toggle_micro_interface(True))
            corner_layout.addWidget(self.micro_corner_btn)

            self._menu_corner_widget = corner_widget
            menubar.setCornerWidget(corner_widget, Qt.Corner.TopRightCorner)
            corner_widget.show()

        self.mini_corner_btn.setText(tr("menu.mini_player"))
        self.mini_corner_btn.setChecked(getattr(self, "minimal_interface", False))
        self.mini_corner_btn.setToolTip(f"{tr('menu.minimal_interface')} (P)")
        self.micro_corner_btn.setText(tr("menu.micro_interface"))
        self.micro_corner_btn.setToolTip(f"{tr('menu.micro_interface')} (Shift+P)")
        self._menu_corner_widget.layout().activate()
        self._menu_corner_widget.adjustSize()
        menubar.setCornerWidget(self._menu_corner_widget, Qt.Corner.TopRightCorner)
        self._menu_corner_widget.show()
        menubar.updateGeometry()

    def reload_icons(self):
        """Reload all SVG-based application icons to apply the new icon color"""
        self.setWindowIcon(get_icon("app_icon", self.icons_dir))
        if hasattr(self, "settings_action"):
            self.settings_action.setIcon(get_icon("menu_settings"))
        if hasattr(self, "scan_action"):
            self.scan_action.setIcon(get_icon("menu_scan"))
        if hasattr(self, "statistics_action"):
            self.statistics_action.setIcon(get_icon("statistics"))
        if hasattr(self, "open_folder_action"):
            self.open_folder_action.setIcon(get_icon("context_open_folder"))
        if hasattr(self, "language_menu"):
            self.language_menu.setIcon(get_icon("languages"))
        if hasattr(self, "reveal_action"):
            self.reveal_action.setIcon(get_icon("locate"))
        if hasattr(self, "expand_action"):
            self.expand_action.setIcon(get_icon("expand"))
        if hasattr(self, "collapse_action"):
            self.collapse_action.setIcon(get_icon("collapse"))
        if hasattr(self, "appearance_action"):
            self.appearance_action.setIcon(get_icon("palette"))
        if hasattr(self, "check_update_action"):
            self.check_update_action.setIcon(get_icon("update"))
        if hasattr(self, "mini_corner_btn") and self.mini_corner_btn:
            self.mini_corner_btn.setIcon(get_icon("chevron-down"))
        if hasattr(self, "micro_corner_btn") and self.micro_corner_btn:
            self.micro_corner_btn.setIcon(get_icon("collapse"))
        if hasattr(self, "about_action"):
            self.about_action.setIcon(get_icon("menu_about"))

        if hasattr(self, "player_widget") and self.player_widget:
            self.player_widget.load_icons()
        if hasattr(self, "library_widget") and self.library_widget:
            self.library_widget.load_icons()
        if hasattr(self, "thumbnail_buttons") and self.thumbnail_buttons:
            self.thumbnail_buttons.refresh_icons()
        if getattr(self, "micro_player", None):
            self.micro_player.setWindowIcon(self.windowIcon())
            self.micro_player.load_icons()
        if getattr(self, "micro_tray", None):
            self.micro_tray.setIcon(self.windowIcon())
            self._rebuild_micro_tray_menu()

    def change_language(self, language: str):
        """Update the application's language preference and immediately refresh all UI components without requiring a restart"""
        if get_language() == language:
            return

        set_language(language)
        self.save_language_preference()

        # Synchronize checkmarks in the language menu
        for lang, action in self.language_actions.items():
            action.setChecked(lang == language)

        # Propagate translation updates across the entire interface
        self.update_all_texts()

    def toggle_visualizer(self, checked: bool):
        """Toggle the audio spectrum visualization on the play button"""
        self.show_visualizer = checked
        if hasattr(self, "visualizer_action"):
            self.visualizer_action.setChecked(checked)
        if hasattr(self, "player_widget"):
            self.player_widget.play_btn.visualizer_enabled = checked
            self.player_widget.play_btn.update()
        if getattr(self, "micro_player", None):
            self.micro_player.set_visualizer_enabled(checked)
        self.save_settings()

    def toggle_nesting_lines(self, checked: bool):
        """Toggle the visibility of nesting lines in the library tree"""
        self.show_nesting_lines = checked
        if hasattr(self, "nesting_lines_action"):
            self.nesting_lines_action.setChecked(checked)
        if hasattr(self, "delegate") and self.delegate:
            self.delegate.show_nesting_lines = checked
            if hasattr(self, "library_widget"):
                self.library_widget.show_nesting_lines = checked
                self.library_widget.tree.viewport().update()
                if hasattr(self.library_widget, "tile_view") and self.library_widget.tile_view:
                    if hasattr(self.library_widget.tile_view, "canvas") and self.library_widget.tile_view.canvas:
                        self.library_widget.tile_view.canvas.update_layout()
                        self.library_widget.tile_view.canvas.update()
                    self.library_widget.tile_view.update()
        self.save_settings()


    def toggle_status_triangle(self, checked: bool):
        """Toggle the visibility of the book status corner triangle in the library tree"""
        self.show_status_triangle = checked
        if hasattr(self, "show_status_triangle_action"):
            self.show_status_triangle_action.setChecked(checked)
        if hasattr(self, "delegate") and self.delegate:
            self.delegate.show_status_triangle = checked
            if hasattr(self, "library_widget"):
                self.library_widget.show_status_triangle = checked
                self.library_widget.tree.viewport().update()
                if hasattr(self.library_widget, "tile_view") and self.library_widget.tile_view:
                    if hasattr(self.library_widget.tile_view, "canvas") and self.library_widget.tile_view.canvas:
                        self.library_widget.tile_view.canvas.update()
        self.save_settings()

    def get_minimal_height(self) -> int:
        """Calculate the minimum window height for minimal interface mode based on statusbar, subtitle, and buttons visibility"""
        base_h = self.minimal_height if self.show_statusbar else 243
        visible_str = getattr(self, "player_buttons_visible", DEFAULT_PLAYER_BUTTONS_VISIBLE)
        has_visible_buttons = any(
            k.strip() in PLAYER_BUTTON_WIDTHS
            for k in visible_str.split(",")
            if k.strip() and k.strip() != "separator"
        )
        btn_reduction = 0 if has_visible_buttons else 36
        if self.show_subtitles:
            return base_h * 2 - btn_reduction
        return base_h - btn_reduction

    def toggle_minimal_interface(self, enabled: bool):
        """Toggle visibility of library and playlist for a minimized interface, resizing window accordingly"""
        self.minimal_interface = enabled
        if hasattr(self, "minimal_interface_action"):
            self.minimal_interface_action.setChecked(enabled)
        if hasattr(self, "mini_corner_btn") and self.mini_corner_btn:
            self.mini_corner_btn.setChecked(enabled)

        if enabled:
            # Save current geometry and splitter state before minimizing
            self.normal_geometry = self.saveGeometry().toHex().data().decode()
            if hasattr(self, "splitter"):
                self.normal_splitter_state = (
                    self.splitter.saveState().toHex().data().decode()
                )

            if self.isMaximized() or self.isFullScreen():
                self.showNormal()

            # Disable maximize button in minimal mode
            was_visible = self.isVisible()
            self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint, False)
            if was_visible:
                self.show()

            mh = self.get_minimal_height()

            # Hide widgets
            if hasattr(self, "library_widget"):
                self.library_widget.hide()
            if hasattr(self, "player_widget") and hasattr(
                self.player_widget, "file_list"
            ):
                self.player_widget.file_list.hide()

            # Restore saved minimal geometry/position if available, then lock window size
            if getattr(self, "minimal_geometry", None):
                self.restoreGeometry(QByteArray.fromHex(self.minimal_geometry.encode()))
                if self.isMaximized() or self.isFullScreen():
                    self.showNormal()

            # Fix window size to prevent stretching in minimal mode
            self.setFixedSize(self.minimal_width, mh)
        else:
            # Save current minimal geometry/position before restoring normal UI
            self.minimal_geometry = self.saveGeometry().toHex().data().decode()

            # Restore normal size constraints BEFORE re-enabling maximize flag & showing,
            # otherwise Qt/Windows sees min == max during show() and keeps WS_MAXIMIZEBOX disabled
            self.setMinimumSize(self.normal_min_width, self.normal_min_height)
            self.setMaximumSize(16777215, 16777215)

            was_visible = self.isVisible()
            self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint, True)
            if was_visible:
                self.show()

            # Show widgets
            if hasattr(self, "library_widget"):
                self.library_widget.show()
            if hasattr(self, "player_widget") and hasattr(
                self.player_widget, "file_list"
            ):
                self.player_widget.file_list.show()

            # Restore saved geometry and splitter state if available
            if self.normal_geometry:
                self.restoreGeometry(QByteArray.fromHex(self.normal_geometry.encode()))
            if self.normal_splitter_state and hasattr(self, "splitter"):
                self.splitter.restoreState(
                    QByteArray.fromHex(self.normal_splitter_state.encode())
                )

        # Update settings
        self.save_settings()
        if hasattr(self, "taskbar_progress"):
            self.taskbar_progress.refresh_state()

    def _ensure_micro_player(self) -> MicroPlayerWidget:
        """Lazily create and wire up the floating MicroPlayerWidget."""
        if self.micro_player is None:
            micro = MicroPlayerWidget()
            micro.setWindowIcon(self.windowIcon())
            micro.set_player(self.player)
            micro.set_visualizer_enabled(getattr(self, "show_visualizer", True))
            micro.play_clicked.connect(self.toggle_play)
            micro.rewind_clicked.connect(self.playback_controller.rewind)
            micro.volume_step_requested.connect(self._on_micro_volume_step)
            micro.speed_changed.connect(self._on_micro_speed_changed)
            micro.restore_requested.connect(lambda: self.toggle_micro_interface(False))
            micro.always_on_top_toggled.connect(self._on_micro_always_on_top_toggled)
            micro.minimize_to_tray_toggled.connect(self._on_micro_minimize_to_tray_toggled)
            micro.opacity_changed.connect(self._on_micro_opacity_changed)
            micro.close_requested.connect(self.close)
            self.micro_player = micro
        return self.micro_player

    def _on_micro_volume_step(self, delta: int):
        """Adjust playback volume from the micro player scroll wheel."""
        new_vol = max(0, min(100, self.player.vol_pos + delta))
        if hasattr(self, "player_widget") and hasattr(self.player_widget, "volume_slider"):
            self.player_widget.volume_slider.setValue(new_vol)
        else:
            self.player.set_volume(new_vol)
        if getattr(self, "micro_player", None) and self.micro_player.isVisible():
            pos = self.micro_player.mapToGlobal(
                QPoint(self.micro_player.width() // 2, -24)
            )
            QToolTip.showText(
                pos,
                f"{tr('player.volume')}: {trf('formats.percent', value=new_vol)}",
                self.micro_player,
                self.micro_player.rect(),
                1200,
            )

    def _on_micro_always_on_top_toggled(self, enabled: bool):
        self.micro_always_on_top = bool(enabled)
        self.save_settings()

    def _can_use_micro_tray(self) -> bool:
        return bool(QSystemTrayIcon.isSystemTrayAvailable())

    def _ensure_micro_tray(self) -> Optional[QSystemTrayIcon]:
        if not self._can_use_micro_tray():
            return None
        if self.micro_tray is None:
            tray = QSystemTrayIcon(self.windowIcon(), self)
            tray.activated.connect(self._on_micro_tray_activated)
            self.micro_tray = tray
            self._rebuild_micro_tray_menu()
            self._update_micro_tray_tooltip()
        return self.micro_tray

    def _show_and_raise_micro_player(self):
        if getattr(self, "micro_player", None):
            self.micro_player.show()
            self.micro_player.raise_()
            self.micro_player.activateWindow()

    def _rebuild_micro_tray_menu(self):
        if not getattr(self, "micro_tray", None):
            return
        menu = QMenu(self)
        is_playing = bool(hasattr(self, "player") and self.player and self.player.is_playing())
        self._micro_tray_last_playing = is_playing
        play_label = tr("player.pause") if is_playing else tr("player.play")
        play_action = QAction(get_icon("pause" if is_playing else "play"), play_label, menu)
        play_action.triggered.connect(self.toggle_play)
        menu.addAction(play_action)

        rw_action = QAction(get_icon("rewind_10"), tr("player.rewind_10"), menu)
        rw_action.triggered.connect(self.on_rewind_10_clicked)
        menu.addAction(rw_action)

        ff_action = QAction(get_icon("forward_10"), tr("player.forward_10"), menu)
        ff_action.triggered.connect(self.on_forward_10_clicked)
        menu.addAction(ff_action)

        menu.addSeparator()

        show_micro_action = QAction(tr("micro.show_micro"), menu)
        show_micro_action.triggered.connect(self._show_and_raise_micro_player)
        menu.addAction(show_micro_action)

        restore_action = QAction(get_icon("expand"), tr("micro.restore"), menu)
        restore_action.triggered.connect(lambda: self.toggle_micro_interface(False))
        menu.addAction(restore_action)

        menu.addSeparator()

        quit_action = QAction(tr("micro.quit"), menu)
        quit_action.triggered.connect(self.close)
        menu.addAction(quit_action)

        old_menu = getattr(self, "_micro_tray_menu", None)
        self._micro_tray_menu = menu
        self.micro_tray.setContextMenu(menu)
        if old_menu is not None and old_menu is not menu:
            old_menu.deleteLater()

    def _update_micro_tray_tooltip(self):
        if not getattr(self, "micro_tray", None):
            return
        if (
            hasattr(self, "playback_controller")
            and self.playback_controller.current_audiobook_path
        ):
            title = self.playback_controller.get_audiobook_title()
            tooltip = trf("window.title_with_book", title=title)
        else:
            tooltip = tr("window.title")
        self.micro_tray.setToolTip(tooltip)

    def _sync_micro_tray_state(self):
        use_tray = bool(
            getattr(self, "micro_interface", False)
            and getattr(self, "micro_minimize_to_tray", True)
            and self._can_use_micro_tray()
        )
        app = QApplication.instance()
        if app is not None:
            app.setQuitOnLastWindowClosed(not use_tray)
        if use_tray:
            tray = self._ensure_micro_tray()
            if tray is not None:
                self._update_micro_tray_tooltip()
                self._rebuild_micro_tray_menu()
                tray.show()
        else:
            if getattr(self, "micro_tray", None) is not None:
                self.micro_tray.hide()

    def _on_micro_tray_activated(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self._show_and_raise_micro_player()
        elif reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            self.toggle_micro_interface(False)
        elif reason == QSystemTrayIcon.ActivationReason.MiddleClick:
            self.toggle_play()

    def _on_micro_minimize_to_tray_toggled(self, enabled: bool):
        self.micro_minimize_to_tray = bool(enabled)
        use_tray = bool(self.micro_minimize_to_tray and self._can_use_micro_tray())
        app = QApplication.instance()
        if app is not None:
            app.setQuitOnLastWindowClosed(False)
        try:
            if getattr(self, "micro_player", None):
                self.micro_player.set_minimize_to_tray(use_tray)
            self._sync_micro_tray_state()
        finally:
            if app is not None and not (
                getattr(self, "micro_interface", False) and use_tray
            ):
                app.setQuitOnLastWindowClosed(True)
        self.save_settings()

    def _on_micro_opacity_changed(self, opacity: float):
        self.micro_opacity = float(opacity)
        if not hasattr(self, "_micro_opacity_save_timer"):
            self._micro_opacity_save_timer = QTimer(self)
            self._micro_opacity_save_timer.setSingleShot(True)
            self._micro_opacity_save_timer.timeout.connect(self.save_settings)
        self._micro_opacity_save_timer.start(300)

    def _on_micro_speed_changed(self, value: int):
        self.on_speed_changed(value)

    def toggle_micro_interface(self, enabled: bool):
        """Switch between the main window (Normal/Minimal) and the floating Micro Player."""
        enabled = bool(enabled)
        if enabled == getattr(self, "micro_interface", False) and (
            not enabled or (self.micro_player is not None and self.micro_player.isVisible())
        ):
            return

        self.micro_interface = enabled
        if hasattr(self, "micro_interface_action"):
            self.micro_interface_action.setChecked(enabled)

        if enabled:
            micro = self._ensure_micro_player()
            use_tray = bool(
                getattr(self, "micro_minimize_to_tray", True)
                and self._can_use_micro_tray()
            )
            app = QApplication.instance()
            if app is not None:
                app.setQuitOnLastWindowClosed(False)

            # Preserve current geometry for the active main window mode before hiding
            if getattr(self, "minimal_interface", False):
                self.minimal_geometry = self.saveGeometry().toHex().data().decode()
            else:
                self.normal_geometry = self.saveGeometry().toHex().data().decode()

            self.hide()

            saved_x = getattr(self, "micro_x", None)
            saved_y = getattr(self, "micro_y", None)
            saved_pos = (
                QPoint(saved_x, saved_y)
                if saved_x is not None and saved_y is not None
                else None
            )
            micro.position_safely(saved_pos)
            micro.set_minimize_to_tray(use_tray)
            micro.set_always_on_top(getattr(self, "micro_always_on_top", True))
            micro.set_opacity_level(getattr(self, "micro_opacity", 1.0))
            micro.set_speed(self.player.speed_pos)
            micro.set_speed_available(bool(self.player.speed_available))
            micro.set_visualizer_enabled(getattr(self, "show_visualizer", True))
            micro.set_playing(self.player.is_playing())
            micro.set_stream_loading(
                getattr(self.playback_controller, "_url_loading", False)
            )
            title = (
                self.playback_controller.get_audiobook_title()
                if self.playback_controller.current_audiobook_path
                else ""
            )
            micro.set_book_title(title)
            total_pos = (
                self.playback_controller.get_current_position()
                if self.playback_controller.current_audiobook_path
                else 0.0
            )
            micro.update_book_progress(
                total_pos, self.playback_controller.total_duration
            )
            micro.show()
            micro.activateWindow()
            self._sync_micro_tray_state()
            self._update_micro_tray_tooltip()
        else:
            self.show()
            self.activateWindow()
            self.raise_()

            if getattr(self, "micro_player", None):
                self.micro_x = self.micro_player.x()
                self.micro_y = self.micro_player.y()
                self.micro_player.hide()

            self._sync_micro_tray_state()

            if getattr(self, "minimal_interface", False) and getattr(
                self, "minimal_geometry", None
            ):
                self.restoreGeometry(QByteArray.fromHex(self.minimal_geometry.encode()))
            elif getattr(self, "normal_geometry", None):
                self.restoreGeometry(QByteArray.fromHex(self.normal_geometry.encode()))

            if hasattr(self, "taskbar_progress"):
                self.taskbar_progress.refresh_state()
            self.save_settings()

    def toggle_always_on_top(self, enabled: bool):
        """Toggle the 'Always on Top' window state using standard Qt methods"""
        self.always_on_top = enabled
        if hasattr(self, "always_on_top_action"):
            self.always_on_top_action.setChecked(enabled)

        # Changing window flags at runtime in Qt usually requires re-showing the window
        # to ensure the desktop environment/window manager applies the change.
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, enabled)
        self.show()
        if hasattr(self, "taskbar_progress"):
            self.taskbar_progress.refresh_state()

        self.save_settings()

    def toggle_statusbar(self, enabled: bool):
        """Toggle the visibility of the status bar"""
        self.show_statusbar = enabled
        self.statusBar().setVisible(enabled)
        if getattr(self, "minimal_interface", False):
            h = self.get_minimal_height()
            self.setFixedSize(self.minimal_width, h)
        self.save_settings()

    def toggle_remember_filter_folders(self, enabled: bool):
        """Toggle whether folder visibility is remembered per library filter"""
        self.remember_filter_folders = enabled
        if hasattr(self, "remember_filter_folders_action"):
            self.remember_filter_folders_action.setChecked(enabled)
        if hasattr(self, "library_widget"):
            self.library_widget.remember_filter_folders = enabled
            if enabled:
                current_filter = self.library_widget.current_filter
                self.library_widget.show_folders_by_filter[current_filter] = self.library_widget.show_folders
        self.save_settings()

    def update_all_texts(self):
        """Synchronize window titles, menus, and sub-widget labels after a language change event"""
        # Revise window title with localized formatting
        if (
            hasattr(self, "playback_controller")
            and self.playback_controller.current_audiobook_path
        ):
            book_title = self.playback_controller.get_audiobook_title()
            self.setWindowTitle(trf("window.title_with_book", title=book_title))
        else:
            self.setWindowTitle(tr("window.title"))

        # Update Drop Overlay
        self.drop_overlay.setText(
            tr("window.drop_files") + "\n\n" + tr("window.drop_hint")
        )

        # Reconstruct the menu bar to apply new translations
        self.menuBar().clear()
        self.setup_menu()
        if hasattr(self, "statusbar_action"):
            self.statusbar_action.setChecked(self.show_statusbar)

        # Refresh player controls
        if hasattr(self, "player_widget"):
            self.player_widget.update_texts()
        if getattr(self, "micro_player", None):
            self.micro_player.update_texts()
        if getattr(self, "micro_tray", None):
            self._rebuild_micro_tray_menu()
            self._update_micro_tray_tooltip()

        # Refresh library filters and search fields
        if hasattr(self, "library_widget"):
            self.library_widget.update_texts()

        if getattr(self, "_scan_dialog", None):
            self._scan_dialog.update_texts()
        if getattr(self, "appearance_dialog", None):
            self.appearance_dialog.update_texts()

        # Reload the library tree to apply new delegate formatting
        if hasattr(self, "library_widget"):
            self.library_widget.load_audiobooks()

    def open_library_folder(self):
        """Open the current library folder in the system's default file manager"""
        path = None
        if hasattr(self, "playback_controller"):
            active_root = getattr(self.playback_controller, "current_book_root", None) or self.playback_controller.library_root
            if active_root:
                path = str(active_root)
        if not path:
            active_paths = self.get_active_library_paths()
            path = active_paths[0] if active_paths else self.default_path

        if path and os.path.isdir(path):
            QDesktopServices.openUrl(QUrl.fromLocalFile(path))
        else:
            QMessageBox.warning(
                self, tr("error"), tr("status.no_database")
            )  # Using generic error or strictly "Path not found" if we had a key.
            # "status.no_database" says "Database not found...", maybe not perfect but close enough for "Library not set".
            # Better might be just a silent fail or console log if we want to be less obtrusive,
            # but user clicked a button so they expect something.
            # Let's check if we have a better key. "settings.specify_path" is "Specify path...".
            pass

    def show_statistics(self):
        """Open the listening statistics dialog"""
        from statistics_dialog import StatisticsDialog
        self.apply_blur()
        dialog = StatisticsDialog(self, self.db_manager)
        dialog.exec()
        self.remove_blur()

    def connect_signals(self):
        """Map signals from sub-widgets (Library and Player) to their respective handler methods in the main window"""
        # Library Navigation Signals
        self.library_widget.audiobook_selected.connect(self.on_audiobook_selected)
        self.library_widget.tree.play_button_clicked.connect(
            self.on_library_play_clicked
        )
        self.library_widget.show_folders_toggled.connect(self.on_show_folders_toggled)
        self.library_widget.sort_order_changed.connect(self.on_sort_order_changed)
        self.library_widget.delete_requested.connect(self.on_delete_requested)
        self.library_widget.folder_delete_requested.connect(
            self.on_folder_delete_requested
        )
        self.library_widget.scan_requested.connect(self.rescan_directory)
        self.library_widget.settings_requested.connect(self.show_settings)

        # Playback Control Signals
        # Playback Control Signals
        self.player_widget.play_clicked.connect(self.toggle_play)
        self.player_widget.next_clicked.connect(self.on_next_clicked)
        self.player_widget.prev_clicked.connect(self.on_prev_clicked)
        self.player_widget.rewind_clicked.connect(self.playback_controller.rewind)
        self.player_widget.position_changed.connect(self.on_position_changed)
        self.player_widget.volume_changed.connect(self.player.set_volume)
        self.player_widget.speed_changed.connect(self.on_speed_changed)
        self.player_widget.file_selected.connect(self.on_file_selected)
        self.player_widget.bookmarks_clicked.connect(self.show_bookmarks)
        self.player_widget.add_bookmark_clicked.connect(self.add_bookmark)

    def show_bookmarks(self):
        """Open the bookmarks manager dialog"""
        if not self.playback_controller.current_audiobook_id:
            QMessageBox.information(
                self, tr("info"), tr("bookmarks.no_book_playing")
            )  # We might need a key for this or just fail silently/log.
            # Assuming we can just ignore if no book playing.
            return

        # Pause playback while managing bookmarks? iterating on user preference.
        # Let's keep it playing unless user wants to jump.
        # OR: capturing current position requires precision. If playing, it changes.
        # But we capture it at the moment of opening the dialog.

        current_pos = self.playback_controller.player.get_position()
        current_idx = self.playback_controller.current_file_index
        current_file = (
            self.playback_controller.files_list[current_idx]["name"]
            if self.playback_controller.files_list
            else ""
        )

        from bookmarks_dialog import BookmarksListDialog

        dlg = BookmarksListDialog(
            self,
            self.db_manager,
            self.playback_controller.current_audiobook_id,
            current_idx,
            current_file,
            current_pos,
        )

        dlg.bookmark_selected.connect(self.on_bookmark_selected)
        dlg.exec()
        self.update_progress_bar_markers()

    def add_bookmark(self):
        """Open the add bookmark dialog directly"""
        if not self.playback_controller.current_audiobook_id:
            QMessageBox.information(
                self, tr("info"), tr("bookmarks.no_book_playing")
            )
            return

        current_pos = self.playback_controller.player.get_position()
        current_idx = self.playback_controller.current_file_index
        current_file = (
            self.playback_controller.files_list[current_idx]["name"]
            if self.playback_controller.files_list
            else ""
        )

        from utils import format_time_short
        from bookmarks_dialog import BookmarkEditorDialog

        timestamp = format_time_short(current_pos)
        default_title = f"{tr('bookmarks.bookmark_at')} {timestamp}"

        dlg = BookmarkEditorDialog(
            self,
            title=default_title,
            description="",
            files_list=self.playback_controller.files_list,
            current_index=current_idx,
            position=current_pos
        )
        dlg.setWindowTitle(tr("bookmarks.add_title"))

        if dlg.exec() == QDialog.DialogCode.Accepted:
            title, desc = dlg.get_data()
            if not title:
                title = default_title

            self.db_manager.add_bookmark(
                self.playback_controller.current_audiobook_id,
                current_file,
                current_pos,
                title,
                desc
            )
            self.update_progress_bar_markers()

    def on_bookmark_selected(self, bookmark_id: int):
        """Handle jump to bookmark, ensuring UI and session state are updated"""
        if self.playback_controller.jump_to_bookmark(bookmark_id):
            self.player_widget.highlight_current_file(
                self.playback_controller.current_file_index
            )
            self.save_last_session()
            self.refresh_audiobook_in_tree()

    def get_active_library_paths(self) -> List[str]:
        """Return all non-excluded library paths"""
        if not hasattr(self, "library_paths") or not self.library_paths:
            return [self.default_path] if getattr(self, "default_path", None) else []
        excluded = {os.path.normcase(os.path.normpath(p)) for p in getattr(self, "excluded_library_paths", [])}
        return [p for p in self.library_paths if os.path.normcase(os.path.normpath(p)) not in excluded]

    def load_settings(self):
        """Retrieve and initialize application state (paths, window geometry, styles) from the 'settings.ini' file"""
        if not self.config_file.exists():
            self.create_default_settings()

        class _SafeConfigParser(configparser.ConfigParser):
            def getint(self, section, option, *, raw=False, vars=None, fallback=configparser._UNSET):
                try:
                    return super().getint(section, option, raw=raw, vars=vars, fallback=fallback)
                except (ValueError, configparser.Error):
                    if fallback is not configparser._UNSET:
                        return fallback
                    raise

            def getfloat(self, section, option, *, raw=False, vars=None, fallback=configparser._UNSET):
                try:
                    return super().getfloat(section, option, raw=raw, vars=vars, fallback=fallback)
                except (ValueError, configparser.Error):
                    if fallback is not configparser._UNSET:
                        return fallback
                    raise

            def getboolean(self, section, option, *, raw=False, vars=None, fallback=configparser._UNSET):
                try:
                    return super().getboolean(section, option, raw=raw, vars=vars, fallback=fallback)
                except (ValueError, configparser.Error):
                    if fallback is not configparser._UNSET:
                        return fallback
                    raise

        config = _SafeConfigParser()
        try:
            config.read(self.config_file, encoding="utf-8")
        except configparser.Error as e:
            print(f"Warning: failed to parse settings.ini, using defaults: {e}")

        # Window Geometry Persistence
        self.window_x = config.getint("Display", "window_x", fallback=100)
        self.window_y = config.getint("Display", "window_y", fallback=100)
        self.window_width = config.getint("Display", "window_width", fallback=1200)
        self.window_height = config.getint("Display", "window_height", fallback=800)
        self.saved_geometry_hex = config.get(
            "Display", "window_geometry", fallback=None
        )
        self.normal_geometry = config.get("Display", "normal_geometry", fallback=None)
        self.minimal_geometry = config.get("Display", "minimal_geometry", fallback=None)
        self.normal_splitter_state = config.get(
            "Display", "normal_splitter_state", fallback=None
        )
        self.normal_min_width = config.getint(
            "Display", "normal_min_width", fallback=700
        )
        self.normal_min_height = config.getint(
            "Display", "normal_min_height", fallback=450
        )
        self.minimal_width = config.getint("Display", "minimal_width", fallback=545)
        self.minimal_height = config.getint("Display", "minimal_height", fallback=268)
        if self.minimal_height == 275 or self.minimal_height < 268:
            self.minimal_height = 268
        self.current_theme = config.get("Display", "theme", fallback="dark")
        self.accent_color = config.get("Appearance", "accent_color", fallback="")
        self.window_color = config.get("Appearance", "window_color", fallback="")
        self.bg_dark_color = config.get("Appearance", "bg_dark_color", fallback="")
        self.text_color = config.get("Appearance", "text_color", fallback="")
        self.border_color = config.get("Appearance", "border_color", fallback="")
        self.status_new_color = config.get("Appearance", "status_new_color", fallback="")
        self.status_started_color = config.get("Appearance", "status_started_color", fallback="")
        self.status_completed_color = config.get("Appearance", "status_completed_color", fallback="")
        self.cover_progress_color = config.get("Appearance", "cover_progress_color", fallback="")
        self.icon_color = config.get("Appearance", "icon_color", fallback="")
        self.icon_thickness = config.getfloat("Appearance", "icon_thickness", fallback=2.0)
        self.grid_show_language = config.getboolean("Appearance", "grid_show_language", fallback=False)
        self.grid_badge_text_color = config.get("Appearance", "grid_badge_text_color", fallback=config.get("Appearance", "grid_duration_text_color", fallback=""))
        self.grid_badge_font_size = config.getint("Appearance", "grid_badge_font_size", fallback=config.getint("Appearance", "grid_duration_font_size", fallback=10))
        self.grid_badge_bg_color = config.get("Appearance", "grid_badge_bg_color", fallback=config.get("Appearance", "grid_duration_bg_color", fallback=""))
        self.grid_lang_text_color = self.grid_badge_text_color
        self.grid_lang_font_size = self.grid_badge_font_size
        self.grid_lang_bg_color = self.grid_badge_bg_color
        self.grid_duration_text_color = self.grid_badge_text_color
        self.grid_duration_font_size = self.grid_badge_font_size
        self.grid_duration_bg_color = self.grid_badge_bg_color
        self.grid_title_max_lines = config.getint("Appearance", "grid_title_max_lines", fallback=5)
        self.grid_title_font_size = config.getint("Appearance", "grid_title_font_size", fallback=13)
        self.grid_author_font_size = config.getint("Appearance", "grid_author_font_size", fallback=12)
        self.grid_narrator_font_size = config.getint("Appearance", "grid_narrator_font_size", fallback=12)
        set_icon_color(self.icon_color or "#cccccc")
        set_icon_stroke_width(self.icon_thickness)

        # Filesystem Path Configurations
        app_root = get_app_root()
        raw_paths = config.get("Paths", "paths", fallback="")
        raw_excluded = config.get("Paths", "excluded_paths", fallback="")
        self.auto_close_scan = config.getboolean("Paths", "auto_close_scan", fallback=True)
        self.library_paths = [
            str(resolve_portable_path(p.strip(), app_root))
            for p in raw_paths.split(";") if p.strip()
        ]
        self.excluded_library_paths = [
            str(resolve_portable_path(p.strip(), app_root))
            for p in raw_excluded.split(";") if p.strip()
        ]
        default_path_raw = config.get("Paths", "default_path", fallback="")
        if not self.library_paths and default_path_raw.strip():
            self.library_paths = [str(resolve_portable_path(default_path_raw.strip(), app_root))]

        # Auto-relocate missing library roots if only the drive letter changed (e.g. USB/external drive)
        relocated_map = {}
        updated_library_paths = []
        for p in self.library_paths:
            if p and not os.path.exists(p):
                relocated = find_relocated_drive(p)
                if relocated:
                    relocated_map[p] = relocated
                    updated_library_paths.append(relocated)
                    continue
            updated_library_paths.append(p)
        if relocated_map:
            self.library_paths = updated_library_paths
            self.excluded_library_paths = [
                relocated_map.get(p, p) for p in self.excluded_library_paths
            ]
            if hasattr(self, "db_manager") and self.db_manager:
                for old_p, new_p in relocated_map.items():
                    self.db_manager.relocate_root(old_p, new_p)

        # Also check any DB roots not present in settings.ini for drive relocation
        if hasattr(self, "db_manager") and self.db_manager and hasattr(self.db_manager, "get_all_roots"):
            for db_root in self.db_manager.get_all_roots():
                if db_root and not os.path.exists(db_root):
                    relocated = find_relocated_drive(db_root)
                    if relocated:
                        self.db_manager.relocate_root(db_root, relocated)

        active_paths = self.get_active_library_paths()
        if active_paths:
            self.default_path = active_paths[0]
        elif self.library_paths:
            self.default_path = self.library_paths[0]
        else:
            self.default_path = ""
        ff_path_str = config.get("Paths", "ffprobe_path", fallback="")
        resolved_ffprobe = get_ffmpeg_binary("ffprobe", configured_path=ff_path_str or None)
        if resolved_ffprobe is not None:
            self.ffprobe_path = resolved_ffprobe
        else:
            default_ffprobe = (
                "resources/bin/ffprobe.exe"
                if sys.platform == "win32"
                else "resources/bin/linux/ffprobe"
            )
            self.ffprobe_path = self.script_dir / default_ffprobe

        ffmpeg_path_str = config.get("Paths", "ffmpeg_path", fallback="")
        self.ffmpeg_path = get_ffmpeg_binary("ffmpeg", configured_path=ffmpeg_path_str or None)

        covers_dir_str = config.get(
            "Paths", "covers_dir", fallback="data/extracted_covers"
        )
        self.covers_dir = Path(covers_dir_str)
        if not self.covers_dir.is_absolute():
            self.covers_dir = get_user_data_root() / self.covers_dir

        self.default_cover_file = config.get(
            "Paths", "default_cover_file", fallback="resources/icons/default_cover.png"
        )
        self.folder_cover_file = config.get(
            "Paths", "folder_cover_file", fallback="resources/icons/folder_cover.png"
        )

        if "Covers" not in config:
            config["Covers"] = {}
        self.inherit_parent_cover = config.getboolean(
            "Covers", "inherit_parent_cover", fallback=False
        )

        # Visual Style Metrics
        self.audiobook_icon_size = config.getint(
            "Audiobook_Style", "icon_size", fallback=100
        )
        self.audiobook_row_height = config.getint(
            "Audiobook_Style", "row_height", fallback=120
        )
        self.folder_icon_size = config.getint("Folder_Style", "icon_size", fallback=35)
        self.folder_row_height = config.getint(
            "Folder_Style", "row_height", fallback=45
        )

        # Splitter Layout State
        self.splitter_state = config.get("Layout", "splitter_state", fallback="")
        self.player_splitter_state = config.get("Layout", "player_splitter_state", fallback="")
        self.player_saved_splitter_state = config.get("Layout", "player_saved_splitter_state", fallback="")

        # Player Functional Preferences
        self.player_buttons_order = config.get(
            "Player", "buttons_order", fallback=DEFAULT_PLAYER_BUTTONS_ORDER
        )
        self.player_buttons_visible = config.get(
            "Player", "buttons_visible", fallback=DEFAULT_PLAYER_BUTTONS_VISIBLE
        )

        self.show_id3 = config.getboolean("Player", "show_id3", fallback=False)
        self.minimal_interface = config.getboolean(
            "Player", "minimal_interface", fallback=False
        )
        self.auto_rewind = config.getboolean("Player", "auto_rewind", fallback=False)
        self.auto_check_updates = config.getboolean(
            "Player", "auto_check_updates", fallback=True
        )
        self.show_visualizer = config.getboolean(
            "Player", "show_visualizer", fallback=True
        )
        self.always_on_top = config.getboolean(
            "Display", "always_on_top", fallback=False
        )
        self.show_statusbar = config.getboolean(
            "Display", "show_statusbar", fallback=False
        )
        raw_micro_x = config.get("Display", "micro_x", fallback="")
        raw_micro_y = config.get("Display", "micro_y", fallback="")
        try:
            self.micro_x = int(raw_micro_x) if raw_micro_x != "" else None
            self.micro_y = int(raw_micro_y) if raw_micro_y != "" else None
        except ValueError:
            self.micro_x = None
            self.micro_y = None
        self.micro_opacity = config.getfloat("Display", "micro_opacity", fallback=1.0)
        self.micro_always_on_top = config.getboolean(
            "Display", "micro_always_on_top", fallback=True
        )
        self.micro_minimize_to_tray = config.getboolean(
            "Display", "micro_minimize_to_tray", fallback=True
        )
        self.show_subtitles = config.getboolean(
            "Player", "show_subtitles", fallback=False
        )
        self.subtitle_font_size = config.getint(
            "Player", "subtitle_font_size", fallback=15
        )
        self.subtitle_translation_on_hover = config.getboolean(
            "Player", "subtitle_translation_on_hover", fallback=True
        )
        self.subtitle_autoscroll = config.getboolean(
            "Player", "subtitle_autoscroll", fallback=True
        )
        self.subtitle_target_lang = config.get(
            "Player", "subtitle_target_lang", fallback="en"
        )
        self.subtitle_translation_provider = config.get(
            "Player", "subtitle_translation_provider", fallback="google"
        )
        self.sleep_timer_last_minutes = max(1, min(90, config.getint(
            "Player", "sleep_timer_minutes", fallback=30
        )))

        # Audio Settings (Unified in [Audio])
        self.deesser_enabled = config.getboolean(
            "Audio",
            "deesser",
            fallback=config.getboolean("Player", "deesser_enabled", fallback=False),
        )
        self.compressor_enabled = config.getboolean(
            "Audio",
            "compressor",
            fallback=config.getboolean("Player", "compressor_enabled", fallback=False),
        )
        self.noise_suppression_enabled = config.getboolean(
            "Audio",
            "noise_suppression",
            fallback=config.getboolean(
                "Player", "noise_suppression_enabled", fallback=False
            ),
        )
        self.vad_threshold = config.getint(
            "Audio",
            "vad_threshold",
            fallback=config.getint("Player", "vad_threshold", fallback=90),
        )
        self.vad_grace_period = config.getint(
            "Audio",
            "vad_grace_period",
            fallback=config.getint("Player", "vad_grace_period", fallback=0),
        )
        self.vad_retroactive_grace = config.getint(
            "Audio",
            "vad_retroactive_grace",
            fallback=config.getint("Player", "vad_retroactive_grace", fallback=0),
        )
        self.deesser_preset = config.getint("Audio", "deesser_preset", fallback=1)
        self.compressor_preset = config.getint("Audio", "compressor_preset", fallback=1)
        self.pitch_enabled = config.getboolean("Audio", "pitch_enabled", fallback=False)
        self.pitch_value = config.getfloat("Audio", "pitch_value", fallback=0.0)
        self.mono_enabled = config.getboolean("Audio", "mono_enabled", fallback=False)
        
        # Volume Boost
        self.volume_boost_enabled = config.getboolean("Audio", "volume_boost_enabled", fallback=False)
        self.volume_boost_level = config.getfloat("Audio", "volume_boost_level", fallback=4.0)

        # Opus Workers
        self.opus_workers = config.getint("Audio", "opus_workers", fallback=0)

        # Apply settings
        self.player.set_volume(config.getint("Audio", "volume", fallback=100))

        self.player.set_deesser_preset(self.deesser_preset)
        self.player.set_deesser(self.deesser_enabled)

        self.player.set_compressor_preset(self.compressor_preset)
        self.player.set_compressor(self.compressor_enabled)

        self.player.set_vad_threshold(self.vad_threshold)
        self.player.set_vad_grace_period(self.vad_grace_period)
        self.player.set_retroactive_grace(self.vad_retroactive_grace)
        self.player.set_noise_suppression(self.noise_suppression_enabled)
        self.player.set_pitch(self.pitch_value)
        self.player.set_pitch_enabled(self.pitch_enabled)
        self.player.set_mono_enabled(self.mono_enabled)
        self.player.set_volume_boost(self.volume_boost_enabled)
        self.player.set_volume_boost_level(self.volume_boost_level)
        self.source_filter_active = config.getboolean("Library", "source_filter_active", fallback=False)
        raw_selected_sources = config.get("Library", "selected_sources", fallback="")
        self.selected_sources = {p.strip() for p in raw_selected_sources.split(";") if p.strip()}
        self.show_folders = config.getboolean("Library", "show_folders", fallback=False)
        self.library_tile_view = config.getboolean("Library", "tile_view", fallback=False)
        self.remember_filter_folders = config.getboolean(
            "Library", "remember_filter_folders", fallback=True
        )
        self.library_show_folders = {
            "all": config.getboolean("Library", "show_folders_all", fallback=self.show_folders),
            "not_started": config.getboolean("Library", "show_folders_not_started", fallback=self.show_folders),
            "in_progress": config.getboolean("Library", "show_folders_in_progress", fallback=self.show_folders),
            "completed": config.getboolean("Library", "show_folders_completed", fallback=self.show_folders),
        }
        self.show_filter_labels = config.getboolean(
            "Library", "show_filter_labels", fallback=True
        )
        self.show_nesting_lines = config.getboolean(
            "Library", "show_nesting_lines", fallback=True
        )
        self.nesting_lines_single_color = config.getboolean(
            "Library", "nesting_lines_single_color", fallback=True
        )
        self.nesting_lines_color = config.get(
            "Library", "nesting_lines_color", fallback="#808080"
        )
        self.show_detailed_info = config.getboolean(
            "Library", "show_detailed_info", fallback=True
        )
        self.show_status_triangle = config.getboolean(
            "Library", "show_status_triangle", fallback=True
        )
        self.show_info_progress = config.getboolean("Library", "show_info_progress", fallback=True)
        self.show_info_file_count = config.getboolean("Library", "show_info_file_count", fallback=True)
        self.show_info_duration = config.getboolean("Library", "show_info_duration", fallback=True)
        self.show_info_size = config.getboolean("Library", "show_info_size", fallback=True)
        self.show_info_technical = config.getboolean("Library", "show_info_technical", fallback=True)
        self.show_info_year_written = config.getboolean("Library", "show_info_year_written", fallback=True)
        self.show_info_year_recorded = config.getboolean("Library", "show_info_year_recorded", fallback=True)
        self.show_info_language = config.getboolean("Library", "show_info_language", fallback=False)
        self.info_order = config.get("Library", "info_order", fallback="progress,file_count,duration,size,technical,year_written,year_recorded,language")
        self.library_filter_mode = config.get("Library", "filter_mode", fallback="all")
        self.library_favorites_active = config.getboolean(
            "Library", "favorites_active", fallback=False
        )
        old_sort = config.get("Library", "sort_order", fallback="asc")
        self.library_sort_orders = {
            "all": config.get("Library", "sort_order_all", fallback=old_sort),
            "not_started": config.get("Library", "sort_order_not_started", fallback="desc"),
            "in_progress": config.get("Library", "sort_order_in_progress", fallback="desc"),
            "completed": config.get("Library", "sort_order_completed", fallback="desc"),
        }
        old_field = config.get("Library", "sort_field", fallback="name")
        self.library_sort_fields = {
            "all": config.get("Library", "sort_field_all", fallback=old_field),
            "not_started": config.get("Library", "sort_field_not_started", fallback="time_added"),
            "in_progress": config.get("Library", "sort_field_in_progress", fallback="last_updated"),
            "completed": config.get("Library", "sort_field_completed", fallback="time_finished"),
        }

        self.tag_filter_active = config.getboolean(
            "Library", "tag_filter_active", fallback=False
        )
        self.meta_filter_active = config.getboolean(
            "Library", "meta_filter_active", fallback=False
        )
        self.current_meta_filter = config.get(
            "Library", "current_meta_filter", fallback="no_cover"
        )
        tag_ids_str = config.get("Library", "tag_filter_ids", fallback="")
        self.tag_filter_ids = set()
        if tag_ids_str:
            try:
                self.tag_filter_ids = {
                    int(x) for x in tag_ids_str.split(",") if x.strip()
                }
            except ValueError:
                pass

        # Synchronize library root with controller if active
        if hasattr(self, "playback_controller"):
            if self.default_path:
                self.playback_controller.library_root = Path(self.default_path)
            else:
                self.playback_controller.library_root = None

        self.statusBar().setVisible(self.show_statusbar)

    def create_default_settings(self):
        """Generate a fresh 'settings.ini' file with standard defaults for first-time application launch"""
        config = configparser.ConfigParser()
        config["Paths"] = {
            "default_path": "",
            "paths": "",
            "excluded_paths": "",
            "auto_close_scan": "True",
            "ffprobe_path": "resources/bin/ffprobe.exe" if sys.platform == "win32" else "ffprobe",
            "ffmpeg_path": "resources/bin/ffmpeg.exe" if sys.platform == "win32" else "ffmpeg",
            "covers_dir": "data/extracted_covers",
            "temp_dir": "data/temp",
            "default_cover_file": "resources/icons/default_cover.png",
            "folder_cover_file": "resources/icons/folder_cover.png",
        }
        config["Covers"] = {
            "names": "cover.jpg,cover.png,cover.jpeg,cover.webp,folder.jpg,folder.png,folder.webp",
            "inherit_parent_cover": "False",
        }
        config["Audio"] = {
            "extensions": ".mp3,.m4a,.m4b,.mp4,.ogg,.flac,.wav,.aac,.wma,.opus,.ape",
            "opus_workers": "0"
        }
        config["Display"] = {
            "window_width": "1200",
            "window_height": "800",
            "window_x": "100",
            "window_y": "100",
            "normal_min_width": "700",
            "normal_min_height": "450",
            "minimal_width": "545",
            "minimal_height": "268",
            "language": "en",
            "show_statusbar": "False",
        }
        config["Audiobook_Style"] = {"icon_size": "100", "row_height": "120"}
        config["Folder_Style"] = {"icon_size": "35", "row_height": "45"}
        config["Layout"] = {"splitter_state": ""}
        config["Player"] = {
            "buttons_order": DEFAULT_PLAYER_BUTTONS_ORDER,
            "buttons_visible": DEFAULT_PLAYER_BUTTONS_VISIBLE,
            "show_id3": "True",
            "auto_rewind": "True",
            "auto_check_updates": "True",
            "deesser_enabled": "False",
            "compressor_enabled": "False",
            "show_visualizer": "True",
            "show_subtitles": "False",
            "subtitle_font_size": "15",
            "subtitle_translation_on_hover": "True",
            "subtitle_autoscroll": "True",
            "subtitle_target_lang": "en",
            "subtitle_translation_provider": "google",
            "sleep_timer_minutes": "30",
        }
        config["Library"] = {
            "show_folders": "False",
            "show_filter_labels": "False",
            "filter_mode": "all",
            "favorites_active": "False",
            "show_nesting_lines": "True",
            "nesting_lines_single_color": "True",
            "nesting_lines_color": "#808080",
            "show_detailed_info": "True",
            "show_status_triangle": "True",
            "show_info_language": "False",
            "info_order": "progress,file_count,duration,size,technical,year_written,year_recorded,language",
            "sort_order_all": "asc",
            "sort_order_not_started": "desc",
            "sort_order_in_progress": "desc",
            "sort_order_completed": "desc",
            "sort_field_all": "name",
            "sort_field_not_started": "time_added",
            "sort_field_in_progress": "last_updated",
            "sort_field_completed": "time_finished",
        }
        config["LastSession"] = {
            "last_audiobook_id": "0",
            "last_file_index": "0",
            "last_position": "0.0",
        }
        with open(self.config_file, "w", encoding="utf-8") as f:
            config.write(f)

    def save_settings(self):
        """Commit all current application settings (window state, paths, layout, styles) to the 'settings.ini' file"""
        config = configparser.ConfigParser()
        # Read the existing file first to preserve non-managed sections like 'LastSession'
        if self.config_file.exists():
            config.read(self.config_file, encoding="utf-8")

        # Serialized Window Geometry
        rect = self.geometry()
        if "Display" not in config:
            config["Display"] = {}
        config["Display"]["window_x"] = str(rect.x())
        config["Display"]["window_y"] = str(rect.y())
        config["Display"]["window_width"] = str(rect.width())
        config["Display"]["window_height"] = str(rect.height())
        config["Display"]["window_geometry"] = (
            self.saveGeometry().toHex().data().decode()
        )
        if getattr(self, "minimal_interface", False):
            self.minimal_geometry = self.saveGeometry().toHex().data().decode()
        if self.normal_geometry:
            config["Display"]["normal_geometry"] = self.normal_geometry
        if getattr(self, "minimal_geometry", None):
            config["Display"]["minimal_geometry"] = self.minimal_geometry
        if self.normal_splitter_state:
            config["Display"]["normal_splitter_state"] = self.normal_splitter_state
        config["Display"]["normal_min_width"] = str(self.normal_min_width)
        config["Display"]["normal_min_height"] = str(self.normal_min_height)
        config["Display"]["minimal_width"] = str(self.minimal_width)
        config["Display"]["minimal_height"] = str(self.minimal_height)
        config["Display"]["theme"] = self.current_theme
        config["Display"]["always_on_top"] = str(self.always_on_top)
        config["Display"]["show_statusbar"] = str(self.show_statusbar)
        if getattr(self, "micro_player", None) and self.micro_player.isVisible():
            self.micro_x = self.micro_player.x()
            self.micro_y = self.micro_player.y()
        if getattr(self, "micro_x", None) is not None and getattr(self, "micro_y", None) is not None:
            config["Display"]["micro_x"] = str(self.micro_x)
            config["Display"]["micro_y"] = str(self.micro_y)
        config["Display"]["micro_opacity"] = str(getattr(self, "micro_opacity", 1.0))
        config["Display"]["micro_always_on_top"] = str(
            getattr(self, "micro_always_on_top", True)
        )
        config["Display"]["micro_minimize_to_tray"] = str(
            getattr(self, "micro_minimize_to_tray", True)
        )

        # Appearance Persistence
        if "Appearance" not in config:
            config["Appearance"] = {}
        if getattr(self, "accent_color", ""):
            config["Appearance"]["accent_color"] = self.accent_color
        else:
            if "Appearance" in config and "accent_color" in config["Appearance"]:
                del config["Appearance"]["accent_color"]
        if getattr(self, "window_color", ""):
            config["Appearance"]["window_color"] = self.window_color
        else:
            if "Appearance" in config and "window_color" in config["Appearance"]:
                del config["Appearance"]["window_color"]
        if getattr(self, "bg_dark_color", ""):
            config["Appearance"]["bg_dark_color"] = self.bg_dark_color
        else:
            if "Appearance" in config and "bg_dark_color" in config["Appearance"]:
                del config["Appearance"]["bg_dark_color"]
        if getattr(self, "text_color", ""):
            config["Appearance"]["text_color"] = self.text_color
        else:
            if "Appearance" in config and "text_color" in config["Appearance"]:
                del config["Appearance"]["text_color"]
        if getattr(self, "border_color", ""):
            config["Appearance"]["border_color"] = self.border_color
        else:
            if "Appearance" in config and "border_color" in config["Appearance"]:
                del config["Appearance"]["border_color"]

        if getattr(self, "status_new_color", ""):
            config["Appearance"]["status_new_color"] = self.status_new_color
        else:
            if "Appearance" in config and "status_new_color" in config["Appearance"]:
                del config["Appearance"]["status_new_color"]
        if getattr(self, "status_started_color", ""):
            config["Appearance"]["status_started_color"] = self.status_started_color
        else:
            if "Appearance" in config and "status_started_color" in config["Appearance"]:
                del config["Appearance"]["status_started_color"]
        if getattr(self, "status_completed_color", ""):
            config["Appearance"]["status_completed_color"] = self.status_completed_color
        else:
            if "Appearance" in config and "status_completed_color" in config["Appearance"]:
                del config["Appearance"]["status_completed_color"]
        if getattr(self, "cover_progress_color", ""):
            config["Appearance"]["cover_progress_color"] = self.cover_progress_color
        else:
            if "Appearance" in config and "cover_progress_color" in config["Appearance"]:
                del config["Appearance"]["cover_progress_color"]
        if getattr(self, "icon_color", ""):
            config["Appearance"]["icon_color"] = self.icon_color
        else:
            if "Appearance" in config and "icon_color" in config["Appearance"]:
                del config["Appearance"]["icon_color"]
        config["Appearance"]["icon_thickness"] = str(getattr(self, "icon_thickness", 2.0))
        config["Appearance"]["grid_show_language"] = str(getattr(self, "grid_show_language", False))
        config["Appearance"]["grid_badge_text_color"] = getattr(self, "grid_badge_text_color", "")
        config["Appearance"]["grid_badge_font_size"] = str(getattr(self, "grid_badge_font_size", 10))
        config["Appearance"]["grid_badge_bg_color"] = getattr(self, "grid_badge_bg_color", "")
        config["Appearance"]["grid_title_max_lines"] = str(getattr(self, "grid_title_max_lines", 5))
        config["Appearance"]["grid_title_font_size"] = str(getattr(self, "grid_title_font_size", 13))
        config["Appearance"]["grid_author_font_size"] = str(getattr(self, "grid_author_font_size", 12))
        config["Appearance"]["grid_narrator_font_size"] = str(getattr(self, "grid_narrator_font_size", 12))
        if "Appearance" in config and not config["Appearance"]:
            del config["Appearance"]

        # Filesystem Path Configs
        if "Paths" not in config:
            config["Paths"] = {}
        app_root = get_app_root()
        portable_paths = [to_portable_path(p, app_root) for p in getattr(self, "library_paths", []) if p]
        portable_excluded = [to_portable_path(p, app_root) for p in getattr(self, "excluded_library_paths", []) if p]
        config["Paths"]["paths"] = ";".join(portable_paths)
        config["Paths"]["excluded_paths"] = ";".join(portable_excluded)
        config["Paths"]["auto_close_scan"] = str(self.auto_close_scan)
        active_paths = self.get_active_library_paths()
        primary_path = active_paths[0] if active_paths else (self.library_paths[0] if getattr(self, "library_paths", None) else "")
        config["Paths"]["default_path"] = to_portable_path(primary_path, app_root) if primary_path else ""
        config["Paths"]["default_cover_file"] = self.default_cover_file
        config["Paths"]["folder_cover_file"] = self.folder_cover_file

        if "Covers" not in config:
            config["Covers"] = {}
        config["Covers"]["inherit_parent_cover"] = str(self.inherit_parent_cover)

        # Serialized Layout State
        if "Layout" not in config:
            config["Layout"] = {}
        if hasattr(self, "splitter"):
            config["Layout"]["splitter_state"] = (
                self.splitter.saveState().toHex().data().decode()
            )
        if hasattr(self, "player_widget") and hasattr(self.player_widget, "splitter"):
            config["Layout"]["player_splitter_state"] = (
                self.player_widget.splitter.saveState().toHex().data().decode()
            )
            saved_state = getattr(self.player_widget, "_saved_splitter_state", None)
            if saved_state:
                config["Layout"]["player_saved_splitter_state"] = (
                    saved_state.toHex().data().decode()
                )
            else:
                if "player_saved_splitter_state" in config["Layout"]:
                    del config["Layout"]["player_saved_splitter_state"]

        # Player and Audio Functional Preferences
        if "Player" not in config:
            config["Player"] = {}
        config["Player"]["buttons_order"] = self.player_buttons_order
        config["Player"]["buttons_visible"] = self.player_buttons_visible
        config["Player"]["show_id3"] = str(self.show_id3)
        config["Player"]["minimal_interface"] = str(
            getattr(self, "minimal_interface", False)
        )
        config["Player"]["auto_rewind"] = str(self.auto_rewind)
        config["Player"]["auto_check_updates"] = str(self.auto_check_updates)
        config["Player"]["show_visualizer"] = str(self.show_visualizer)
        config["Player"]["show_subtitles"] = str(self.show_subtitles)
        config["Player"]["subtitle_font_size"] = str(self.subtitle_font_size)
        config["Player"]["subtitle_translation_on_hover"] = str(
            self.subtitle_translation_on_hover
        )
        config["Player"]["subtitle_autoscroll"] = str(
            self.subtitle_autoscroll
        )
        config["Player"]["subtitle_target_lang"] = self.subtitle_target_lang
        config["Player"]["subtitle_translation_provider"] = self.subtitle_translation_provider
        config["Player"]["sleep_timer_minutes"] = str(self.sleep_timer_last_minutes)

        if "Audio" not in config:
            config["Audio"] = {}
        config["Audio"]["volume"] = str(self.player.vol_pos)
        config["Audio"]["speed"] = str(round(self.player.speed * 10))
        config["Audio"]["deesser"] = str(self.deesser_enabled)
        config["Audio"]["compressor"] = str(self.compressor_enabled)
        config["Audio"]["noise_suppression"] = str(self.noise_suppression_enabled)
        config["Audio"]["vad_threshold"] = str(self.vad_threshold)
        config["Audio"]["vad_grace_period"] = str(self.vad_grace_period)
        config["Audio"]["vad_retroactive_grace"] = str(self.vad_retroactive_grace)
        config["Audio"]["deesser_preset"] = str(self.deesser_preset)
        config["Audio"]["compressor_preset"] = str(self.compressor_preset)
        config["Audio"]["pitch_enabled"] = str(self.pitch_enabled)
        config["Audio"]["pitch_value"] = str(self.pitch_value)
        config["Audio"]["mono_enabled"] = str(self.mono_enabled)
        config["Audio"]["volume_boost_enabled"] = str(self.player.volume_boost_enabled)
        config["Audio"]["volume_boost_level"] = str(self.player.volume_boost_level)
        config["Audio"]["opus_workers"] = str(self.opus_workers)
        if "Library" not in config:
            config["Library"] = {}

        if hasattr(self, "library_widget"):
            self.remember_filter_folders = self.library_widget.remember_filter_folders
            self.library_show_folders = self.library_widget.show_folders_by_filter
            self.show_folders = self.library_widget.show_folders
            self.library_tile_view = self.library_widget.is_tile_view

        config["Library"]["source_filter_active"] = str(getattr(self.library_widget, "is_source_filter_active", False)) if hasattr(self, "library_widget") else str(getattr(self, "source_filter_active", False))
        config["Library"]["selected_sources"] = ";".join(getattr(self.library_widget, "selected_sources", set())) if hasattr(self, "library_widget") else ";".join(getattr(self, "selected_sources", set()))
        config["Library"]["remember_filter_folders"] = str(self.remember_filter_folders)
        config["Library"]["show_folders"] = str(self.show_folders)
        config["Library"]["tile_view"] = str(self.library_tile_view)
        config["Library"]["show_folders_all"] = str(self.library_show_folders.get("all", False))
        config["Library"]["show_folders_not_started"] = str(self.library_show_folders.get("not_started", False))
        config["Library"]["show_folders_in_progress"] = str(self.library_show_folders.get("in_progress", False))
        config["Library"]["show_folders_completed"] = str(self.library_show_folders.get("completed", False))
        config["Library"]["show_filter_labels"] = str(self.show_filter_labels)
        config["Library"]["show_nesting_lines"] = str(self.show_nesting_lines)
        config["Library"]["nesting_lines_single_color"] = str(self.nesting_lines_single_color)
        config["Library"]["nesting_lines_color"] = str(self.nesting_lines_color)
        config["Library"]["show_detailed_info"] = str(self.show_detailed_info)
        config["Library"]["show_status_triangle"] = str(self.show_status_triangle)
        config["Library"]["show_info_progress"] = str(self.show_info_progress)
        config["Library"]["show_info_file_count"] = str(self.show_info_file_count)
        config["Library"]["show_info_duration"] = str(self.show_info_duration)
        config["Library"]["show_info_size"] = str(self.show_info_size)
        config["Library"]["show_info_technical"] = str(self.show_info_technical)
        config["Library"]["show_info_year_written"] = str(self.show_info_year_written)
        config["Library"]["show_info_year_recorded"] = str(self.show_info_year_recorded)
        config["Library"]["show_info_language"] = str(self.show_info_language)
        config["Library"]["info_order"] = self.info_order
        if hasattr(self, "library_widget"):
            config["Library"]["tag_filter_active"] = str(
                self.library_widget.is_tag_filter_active
            )
            config["Library"]["meta_filter_active"] = str(
                self.library_widget.is_meta_filter_active
            )
            config["Library"]["current_meta_filter"] = self.library_widget.current_meta_filter
            if self.library_widget.tag_filter_ids:
                config["Library"]["tag_filter_ids"] = ",".join(
                    map(str, self.library_widget.tag_filter_ids)
                )
            else:
                config["Library"]["tag_filter_ids"] = ""
            config["Library"]["filter_mode"] = self.library_widget.current_filter
            config["Library"]["favorites_active"] = str(
                self.library_widget.is_favorites_filter_active
            )
            config["Library"]["sort_order_all"] = self.library_widget.sort_orders.get("all", "asc")
            config["Library"]["sort_order_not_started"] = self.library_widget.sort_orders.get("not_started", "asc")
            config["Library"]["sort_order_in_progress"] = self.library_widget.sort_orders.get("in_progress", "asc")
            config["Library"]["sort_order_completed"] = self.library_widget.sort_orders.get("completed", "asc")
            config["Library"]["sort_field_all"] = self.library_widget.sort_fields.get("all", "name")
            config["Library"]["sort_field_not_started"] = self.library_widget.sort_fields.get("not_started", "name")
            config["Library"]["sort_field_in_progress"] = self.library_widget.sort_fields.get("in_progress", "name")
            config["Library"]["sort_field_completed"] = self.library_widget.sort_fields.get("completed", "name")

        # Visual Style Persistence
        if "Audiobook_Style" not in config:
            config["Audiobook_Style"] = {}
        config["Audiobook_Style"]["icon_size"] = str(self.audiobook_icon_size)
        config["Audiobook_Style"]["row_height"] = str(self.audiobook_row_height)

        if "Folder_Style" not in config:
            config["Folder_Style"] = {}
        config["Folder_Style"]["icon_size"] = str(self.folder_icon_size)
        config["Folder_Style"]["row_height"] = str(self.folder_row_height)

        with open(self.config_file, "w", encoding="utf-8") as f:
            config.write(f)

    def save_last_session(self):
        """Encapsulate the current playback state (active book, file, and position) into the configuration for future restoration"""
        config = configparser.ConfigParser()
        config.read(self.config_file, encoding="utf-8")

        if "LastSession" not in config:
            config["LastSession"] = {}

        config["LastSession"]["last_audiobook_id"] = str(
            self.playback_controller.current_audiobook_id or 0
        )
        config["LastSession"]["last_file_index"] = str(
            self.playback_controller.current_file_index
        )
        start_offset = 0
        if (self.playback_controller.files_list and 
            0 <= self.playback_controller.current_file_index < len(self.playback_controller.files_list)):
            start_offset = self.playback_controller.files_list[
                self.playback_controller.current_file_index
            ].get("start_offset", 0)
        pos = self.player.get_position()
        if not isinstance(pos, (int, float)):
            pos = 0.0
        config["LastSession"]["last_position"] = str(
            max(start_offset, pos)
        )

        if "Display" not in config:
            config["Display"] = {}

        config["Display"]["window_width"] = str(self.width())
        config["Display"]["window_height"] = str(self.height())
        config["Display"]["window_x"] = str(self.x())
        config["Display"]["window_y"] = str(self.y())
        config["Display"]["window_geometry"] = (
            self.saveGeometry().toHex().data().decode()
        )

        # Persist the relative sizes of layout panes
        if hasattr(self, "splitter"):
            sizes = self.splitter.sizes()
            config["Display"]["splitter_sizes"] = ",".join(map(str, sizes))

        with open(self.config_file, "w", encoding="utf-8") as f:
            config.write(f)

    def restore_last_session(self):
        """Re-establish the application's previous state by reloading playback meta-data and layout preferences"""
        self.last_pause_time = None
        config = configparser.ConfigParser()
        config.read(self.config_file, encoding="utf-8")

        audiobook_id = config.getint("LastSession", "last_audiobook_id", fallback=0)
        file_index = config.getint("LastSession", "last_file_index", fallback=0)
        position = config.getfloat("LastSession", "last_position", fallback=0.0)

        # Restore layout splitter proportions
        splitter_sizes_str = config.get("Display", "splitter_sizes", fallback="")
        if splitter_sizes_str and hasattr(self, "splitter"):
            try:
                sizes = [int(s) for s in splitter_sizes_str.split(",")]
                if len(sizes) == 2:
                    self.splitter.setSizes(sizes)
            except (ValueError, TypeError):
                pass

        if audiobook_id <= 0:
            return

        # Lookup audiobook relative path and completion status by unique identifier
        import sqlite3

        connection = sqlite3.connect(self.db_file)
        cursor = connection.cursor()
        cursor.execute("SELECT path, is_completed FROM audiobooks WHERE id = ?", (audiobook_id,))
        row = cursor.fetchone()
        connection.close()

        if row:
            audiobook_path = row[0]
            is_completed = row[1]
            if is_completed == 1:
                return

            # Wire up the async-load callback so that UI is updated once the stream is ready
            self.playback_controller.on_load_complete = self._on_url_load_complete

            if self.playback_controller.load_audiobook(audiobook_path):
                # Inform the delegate of the active playback path for visual feedback
                if self.delegate:
                    self.delegate.playing_path = audiobook_path

                safe_file_index = max(0, min(file_index, len(self.playback_controller.files_list) - 1)) if self.playback_controller.files_list else 0
                current_file_info = self.playback_controller.files_list[safe_file_index] if self.playback_controller.files_list else {}
                start_offset = current_file_info.get("start_offset", 0)
                target_pos = max(start_offset, position)

                if self.playback_controller._url_loading:
                    # URL track: re-inject the saved position and file_index into the context
                    # so _on_url_stream_ready() will seek correctly after connection.
                    ctx = self.playback_controller._url_load_context
                    ctx['saved_position'] = target_pos if target_pos > 0 else ctx.get('saved_position')
                    ctx['restore_paused'] = True
                    # Update the UI for what we know so far (playlist, cover, speed)
                    self.update_ui_for_audiobook()
                    self.library_widget.tree.viewport().update()
                    self.library_widget.update_tile_playback_state()
                    return  # playback will start in _on_url_load_complete once connected

                # Synchronous path (local file) — same as before
                self.playback_controller.current_file_index = safe_file_index
                self.playback_controller.play_file_at_index(safe_file_index, False)
                if target_pos > 0:
                    self.player.set_position(target_pos)

                self.update_ui_for_audiobook()
                self.library_widget.tree.viewport().update()
                self.library_widget.update_tile_playback_state()
                self.statusBar().showMessage(tr("status.restored_session"))

    def on_id3_state_toggled(self, state: bool):
        """Persist the preference for ID3 tag visibility for the currently active audiobook"""
        if self.playback_controller.current_audiobook_id:
            self.db_manager.update_audiobook_id3_state(
                self.playback_controller.current_audiobook_id, state
            )

    def on_subtitles_state_toggled(self, checked: bool):
        """Update and persist the subtitles visibility preference"""
        self.show_subtitles = checked
        self.save_settings()
        if checked:
            self._load_subtitles_for_current_file()
        if getattr(self, "minimal_interface", False):
            h = self.get_minimal_height()
            self.setFixedSize(self.minimal_width, h)

    def _load_subtitles_for_current_file(self):
        """Load SRT subtitles for the current file if available, otherwise clear the panel"""
        if not hasattr(self.player_widget, 'subtitle_panel'):
            return

        controller = self.playback_controller
        if not controller.current_audiobook_id or controller.current_file_index < 0 or controller.current_file_index >= len(controller.files_list):
            self.player_widget.subtitle_panel.clear()
            return

        file_info = controller.files_list[controller.current_file_index]
        srt_rel_path = file_info.get('srt_path', '')
        
        # If relative path is empty, try to see if there's any fallback SRT next to the audio file in filesystem
        audio_path_str = file_info.get('path', '')
        
        srt_abs_path = None
        active_root = getattr(controller, "current_book_root", None) or controller.library_root
        if srt_rel_path:
            # Resolve relative to active root
            if active_root:
                srt_abs_path = active_root / srt_rel_path
            else:
                srt_abs_path = Path(srt_rel_path)
        elif audio_path_str and not file_info.get('is_url', False):
            # Fallback path finding on filesystem
            audio_path = Path(audio_path_str)
            if not audio_path.is_absolute() and active_root:
                audio_path = active_root / audio_path
            # Check same directory .srt
            candidates = [
                audio_path.with_suffix('.srt'),
                audio_path.parent / 'subtitles' / audio_path.with_suffix('.srt').name,
                audio_path.parent / 'subtitles' / f'{audio_path.parent.name}.srt',
            ]
            for c in candidates:
                if c.exists():
                    srt_abs_path = c
                    break

        if srt_abs_path and srt_abs_path.exists():
            if not self.player_widget.subtitle_panel.load_srt(srt_abs_path):
                self.player_widget.subtitle_panel.show_no_subtitles_notice()
        else:
            self.player_widget.subtitle_panel.show_no_subtitles_notice()

    def on_subtitles_toggled(self, checked: bool):
        """Update and persist the subtitles visibility preference"""
        self.on_subtitles_state_toggled(checked)

    def on_subtitle_font_size_changed(self, size: int):
        """Update and persist the subtitle font size preference"""
        self.subtitle_font_size = size
        self.save_settings()

    def on_subtitle_translation_on_hover_changed(self, enabled: bool):
        """Update and persist the translation-on-hover preference"""
        self.subtitle_translation_on_hover = enabled
        self.save_settings()

    def on_subtitle_autoscroll_changed(self, enabled: bool):
        """Update and persist the subtitle auto-scroll preference"""
        self.subtitle_autoscroll = enabled
        self.save_settings()

    def on_auto_rewind_state_toggled(self, state: bool):
        """Update and persist the auto-rewind preference"""
        self.auto_rewind = state
        self.save_settings()

    def on_deesser_state_toggled(self, state: bool):
        """Update and persist the DeEsser preference"""
        self.deesser_enabled = state
        self.player.set_deesser(state)
        self.save_settings()

    def on_compressor_state_toggled(self, state: bool):
        """Update and persist the Compressor preference"""
        self.compressor_enabled = state
        self.player.set_compressor(state)
        self.save_settings()

    def on_noise_suppression_state_toggled(self, state: bool):
        """Update and persist the Noise Suppression preference"""
        self.noise_suppression_enabled = state
        self.player.set_noise_suppression(state)
        self.save_settings()

    def on_vad_threshold_changed(self, value: int):
        """Update VAD threshold when slider changed"""
        self.vad_threshold = value
        self.player.set_vad_threshold(value / 100.0)
        self.save_settings()

    def on_vad_grace_period_changed(self, value: int):
        """Update VAD Grace Period when slider changed"""
        self.vad_grace_period = value
        self.player.set_vad_grace_period(value / 100.0)
        self.save_settings()

    def on_vad_retro_grace_changed(self, value: int):
        """Update Retroactive VAD Grace when slider changed"""
        self.vad_retroactive_grace = value
        self.player.set_retroactive_grace(value / 100.0)
        self.save_settings()

    def on_deesser_preset_changed(self, value: int):
        """Handle DeEsser preset change"""
        self.deesser_preset = value
        self.player.set_deesser_preset(value)
        self.save_settings()

    def on_compressor_preset_changed(self, value: int):
        """Handle Compressor preset change"""
        self.compressor_preset = value
        self.player.set_compressor_preset(value)
        self.save_settings()

    def on_pitch_toggled(self, checked):
        """Update and persist pitch enabled state"""
        self.pitch_enabled = checked
        self.player.set_pitch_enabled(checked)
        self.save_settings()

    def on_pitch_changed(self, value):
        """Update and persist pitch value"""
        self.pitch_value = value
        self.player.set_pitch(value)
        self.save_settings()

    def on_mono_toggled(self, checked):
        """Update and persist mono enabled state"""
        self.mono_enabled = checked
        self.player.set_mono_enabled(checked)
        self.save_settings()

    def on_timer_toggled(self, active: bool):
        """Handle timer button toggle state"""
        if active:
            mode = getattr(self.player_widget, "timer_mode", "minutes")
            self.start_sleep_timer(mode)
        else:
            self.cancel_sleep_timer()

    def on_timer_minutes_changed(self, minutes: int):
        """Handle timer slider value change"""
        self.sleep_timer_last_minutes = minutes
        self.save_settings()
        if self.sleep_timer_mode == "minutes":
            self.start_sleep_timer("minutes", minutes=minutes)

    def on_timer_mode_changed(self, mode: str):
        """Handle timer mode change between minutes and end_of_chapter"""
        self.start_sleep_timer(mode)

    def start_sleep_timer(self, mode: str, minutes: Optional[int] = None):
        """Start or re-arm sleep timer with the specified mode"""
        self.sleep_timer_mode = mode
        self._sleep_timer_last_tick = __import__("time").monotonic()

        if mode == "minutes":
            mins = minutes if minutes is not None else getattr(self.player_widget, "timer_minutes", 30)
            self.sleep_timer_remaining_sec = float(mins * 60)
            text = f"{mins}m"
            tooltip = trf("player.timer_remaining", time=f"{mins}:00")
            self.player_widget.set_timer_active(True, text=text, tooltip=tooltip)
        elif mode == "end_of_chapter":
            text = tr("player.timer_end_of_chapter")[:3]
            tooltip = tr("player.timer_end_of_chapter")
            self.player_widget.set_timer_active(True, text=text, tooltip=tooltip)

    def cancel_sleep_timer(self):
        """Cancel and reset sleep timer"""
        self.sleep_timer_mode = None
        self.sleep_timer_remaining_sec = 0.0
        self._sleep_timer_last_tick = None
        self.player_widget.set_timer_active(False)

    # Drag and Drop Events
    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.accept()
            # Apply blur
            self.apply_blur()

            # Show overlay
            self.drop_overlay.resize(self.size())
            self.drop_overlay.raise_()
            self.drop_overlay.show()
        else:
            event.ignore()

    def dragLeaveEvent(self, event):
        self.drop_overlay.hide()
        self.remove_blur()
        event.accept()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.drop_overlay.isVisible():
            self.drop_overlay.resize(self.size())

    def dropEvent(self, event):
        self.drop_overlay.hide()
        self.remove_blur()
        if not self.default_path:
            QMessageBox.warning(self, tr("error"), tr("settings.specify_path"))
            return

        urls = event.mimeData().urls()
        if not urls:
            return

        if getattr(self, "copy_thread", None) and self.copy_thread.isRunning():
            return

        self.statusBar().showMessage(tr("status.starting_copy"))

        # We need to keep a reference to the thread so it doesn't get GC'd
        self.copy_thread = CopyThread(urls, self.default_path)
        self.copy_thread.progress.connect(self.on_copy_progress)
        self.copy_thread.finished_copy.connect(self.on_copy_finished)
        self.copy_thread.start()

    def on_copy_progress(self, message):
        self.statusBar().showMessage(message)

    def on_copy_finished(self, count):
        # Use a localized string or fallback
        msg = trf("status.copy_complete", count=count)
        if msg == "status.copy_complete":
            msg = f"Copied {count} items."

        self.statusBar().showMessage(msg, 5000)
        if count > 0:
            self.rescan_directory()

    def on_show_folders_toggled(self, checked):
        """Update and persist the folder visibility preference"""
        self.show_folders = checked
        if hasattr(self, "library_widget"):
            self.library_show_folders = self.library_widget.show_folders_by_filter
        self.save_settings()

    def on_sort_order_changed(self, filter_mode, sort_order, sort_field):
        """Update and persist the library sort order preference"""
        self.library_sort_orders[filter_mode] = sort_order
        self.library_sort_fields[filter_mode] = sort_field
        self.save_settings()

    def on_audiobook_selected(self, audiobook_path: str):
        """Handle the user's selection of an audiobook from the library, initiating playback and updating status"""
        self.last_pause_time = None
        # Wire up the async-load callback before loading
        self.playback_controller.on_load_complete = self._on_url_load_complete

        # Provide immediate feedback during metadata lookup/playlist loading
        self.statusBar().showMessage(tr("player.loading_playlist"))
        QApplication.processEvents()

        if self.playback_controller.load_audiobook(audiobook_path):
            # Update database status to mark the book as currently reading
            if self.playback_controller.current_audiobook_id:
                self.db_manager.mark_audiobook_started(
                    self.playback_controller.current_audiobook_id
                )

            # Sync the delegate with the newly active track
            if self.delegate:
                self.delegate.playing_path = audiobook_path

            self.update_ui_for_audiobook()

            if self.playback_controller._url_loading:
                # URL track: stream is loading in background — do NOT call toggle_play().
                # Playback will start in _on_url_load_complete() once the stream is ready.
                self.library_widget.load_audiobooks(use_cache=False)
            else:
                # Local file: ensure any prior network loading indicator is cleared and start playback
                self.player_widget.set_stream_loading(False)
                self.toggle_play()
                self.library_widget.load_audiobooks(use_cache=False)

    def _on_url_load_complete(self):
        """Called in the main thread once an async URL stream has connected and is ready."""
        self.player_widget.set_stream_loading(False)
        self._sync_speed_controls()
        ctx = self.playback_controller._url_load_context
        restore_paused = ctx.get('restore_paused', False)

        # If the player is not yet playing (e.g. user selected a book), start now
        if not self.player.is_playing() and not restore_paused:
            self.playback_controller.is_finished = False
            self.player.play()

        if self.player.is_playing():
            self.taskbar_progress.set_normal()
        else:
            self.taskbar_progress.set_paused()
        self.player_widget.set_playing(self.player.is_playing())
        if getattr(self, "micro_player", None):
            self.micro_player.set_stream_loading(False)
            self.micro_player.set_playing(self.player.is_playing())
        if getattr(self, "micro_tray", None) and self.micro_tray.isVisible():
            self._rebuild_micro_tray_menu()

        # Sync the listening tracker for statistics
        if hasattr(self, 'listening_tracker') and self.playback_controller.current_audiobook_id:
            if not self.listening_tracker.is_active:
                self.listening_tracker.start_session(
                    self.playback_controller.current_audiobook_id,
                    self.player.effective_speed
                )

        # Sync taskbar thumbnail play/pause state
        if hasattr(self, 'thumbnail_buttons'):
            self.thumbnail_buttons.update_play_state(self.player.is_playing())

        # Refresh the playlist panel to show updated durations
        self.player_widget.load_files(
            self.playback_controller.files_list,
            self.playback_controller.current_file_index,
        )
        self.update_progress_bar_markers()

        # Update library to reflect started status
        self.library_widget.load_audiobooks(use_cache=False)
        if ctx.get("restore_paused"):
            self.statusBar().showMessage(tr("status.restored_session"))
        else:
            self.statusBar().showMessage(tr("player.stream_ready"))

    def update_ui_for_audiobook(self):
        """Synchronize various UI elements to reflect the metadata and state of the currently loaded audiobook"""
        # Revise window title to include the book's title
        title = self.playback_controller.get_audiobook_title()
        self.setWindowTitle(trf("window.title_with_book", title=title))
        if getattr(self, "micro_player", None):
            self.micro_player.set_book_title(title)
        if getattr(self, "micro_tray", None):
            self._update_micro_tray_tooltip()

        # Populate the playlist widget with the book's file list
        self.player_widget.load_files(
            self.playback_controller.files_list,
            self.playback_controller.current_file_index,
        )

        # Restore the persistent ID3 visibility preference
        self.player_widget.id3_btn.setChecked(self.playback_controller.use_id3_tags)

        # Apply visual focus to the book in the library tree
        self.library_widget.highlight_audiobook(
            self.playback_controller.current_audiobook_path
        )

        # Synchronize speed controls without issuing a playback command.
        self._sync_speed_controls()

        # Update bookmark markers on progress bar
        self.update_progress_bar_markers()
        
        # Load subtitles for current audiobook segment
        self._load_subtitles_for_current_file()

        if hasattr(self, "mpris_service") and self.mpris_service:
            self.mpris_service.sync_state()

    def unload_active_book(self, save_progress: bool = True):
        """Stop playback, save current progress (optional), and completely unload the active audiobook"""
        self.last_pause_time = None
        if self.playback_controller.current_audiobook_path:
            if save_progress:
                self.playback_controller.save_current_progress()
                self.save_last_session()

            # Stop active playback and unload file to release locks
            self.player.unload()

            # Clear the internal state of the playback controller
            self.playback_controller.current_audiobook_id = None
            self.playback_controller.current_audiobook_path = ""
            self.playback_controller.files_list = []
            self.playback_controller.saved_file_index = 0
            self.playback_controller.saved_position = 0
            self.playback_controller.is_finished = False

            # Clear active subtitles
            if hasattr(self.player_widget, 'subtitle_panel'):
                self.player_widget.subtitle_panel.clear()

            # Synchronize UI components to the empty state
            self.update_ui_for_audiobook()

            # Reset player UI components specifically
            self.player_widget.position_slider.setValue(0)
            self.player_widget.total_progress_bar.setValue(0)
            self.player_widget.time_current.setText("0:00")
            self.player_widget.time_duration.setText("0:00")
            self.player_widget.total_time_label.setText("0:00:00")
            self.player_widget.total_duration_label.setText("0:00:00")
            self.player_widget.total_percent_label.setText(
                trf("formats.percent", value=0)
            )
            self.player_widget.time_left_label.setText(tr("player.time_left_unknown"))

            if self.delegate:
                self.delegate.playing_path = None  # Remove tree highlighting

            self.library_widget.tree.viewport().update()
            if hasattr(self.library_widget, "update_tile_playback_state"):
                self.library_widget.update_tile_playback_state()

    def update_progress_bar_markers(self):
        """Update the bookmarks markers on the total progress bar"""
        percentages = self.playback_controller.get_bookmarks_percentages()
        self.player_widget.total_progress_bar.set_markers(percentages)

    def toggle_play(self):
        """Toggle between active playback and paused states, updating UI indicators and background controllers accordingly"""
        # Guard: Ignore play/pause clicks while a network stream is connecting or seeking
        if self.playback_controller._url_loading:
            return

        if not self.playback_controller.current_audiobook_path:
            return

        if self.player.is_playing():
            self.player.pause()
            self.last_pause_time = __import__("time").time()
            self.taskbar_progress.set_paused()
            
            # End listening session on pause
            if hasattr(self, 'listening_tracker'):
                self.listening_tracker.end_session()
        else:
            if self.playback_controller.is_finished:
                if not self.auto_rewind:
                    if self.delegate:
                        self.delegate.is_paused = True
                        self.library_widget.tree.viewport().update()
                        if hasattr(self.library_widget, "update_tile_playback_state"):
                            self.library_widget.update_tile_playback_state()
                    self.player_widget.set_playing(False)
                    return
                self.playback_controller.rewind(-30)
            elif self.auto_rewind and self.last_pause_time:
                pause_duration = __import__("time").time() - self.last_pause_time
                if pause_duration > 1:  # Only rewind if pause was longer than 1 seconds
                    # Rewind logic: base 1s + 1s per 30s of pause, up to 30s total
                    # So: 1min pause -> 5 + 2 = 7s, 10min pause -> 5 + 20 = 25s
                    rewind_amount = min(30, 5 + (pause_duration / 30.0))
                    self.playback_controller.rewind(-rewind_amount)

            self.playback_controller.is_finished = False
            self.player.play()
            self.last_pause_time = None
            self.taskbar_progress.set_normal()

            # Resume/Start listening session when playing
            if hasattr(self, 'listening_tracker') and self.playback_controller.current_audiobook_id:
                if not self.listening_tracker.is_active:
                    self.listening_tracker.start_session(
                        self.playback_controller.current_audiobook_id,
                        self.player.effective_speed
                    )

        # Sync the session delegate for visual consistency in the library
        if self.delegate:
            self.delegate.is_paused = not self.player.is_playing()
            self.library_widget.tree.viewport().update()
            if hasattr(self.library_widget, "update_tile_playback_state"):
                self.library_widget.update_tile_playback_state()

        self.player_widget.set_playing(self.player.is_playing())
        if getattr(self, "micro_player", None):
            self.micro_player.set_stream_loading(False)
            self.micro_player.set_playing(self.player.is_playing())
        if getattr(self, "micro_tray", None) and self.micro_tray.isVisible():
            self._rebuild_micro_tray_menu()

        # Synchronize taskbar thumbnail buttons
        if hasattr(self, "thumbnail_buttons"):
            self.thumbnail_buttons.update_play_state(self.player.is_playing())

        if hasattr(self, "mpris_service") and self.mpris_service:
            self.mpris_service.sync_state()

        self.playback_controller.save_current_progress()
        self.save_last_session()

    def _position_finished_book(self):
        """Position the finished book at the end of the last file (100%)."""
        files = self.playback_controller.files_list
        idx = self.playback_controller.current_file_index
        if not files or not (0 <= idx < len(files)):
            return

        current_file_info = files[idx]
        start_offset = current_file_info.get("start_offset", 0)
        chapter_duration = current_file_info.get("duration", self.player.get_duration())
        if chapter_duration <= 0:
            chapter_duration = self.player.get_duration()
        chapter_end = start_offset + max(0.0, chapter_duration)

        self.player.set_position(chapter_end)
        self.last_pause_time = None
        self.playback_controller.save_current_progress(update_timestamp=False)

        chapter_pos = max(0.0, chapter_end - start_offset)
        self.player_widget.update_file_progress(
            chapter_pos, chapter_duration, self.player.effective_speed
        )
        total_pos = self.playback_controller.global_position + chapter_pos
        self.player_widget.update_total_progress(
            total_pos,
            self.playback_controller.total_duration,
            self.player.effective_speed,
        )
        if self.playback_controller.total_duration > 0:
            self.taskbar_progress.update_for_playback(
                is_playing=False,
                current=total_pos,
                total=self.playback_controller.total_duration,
            )

    def on_next_clicked(self, auto_transition: bool = False):
        """Transition playback to the subsequent file in the audiobook sequence"""
        if auto_transition and self.sleep_timer_mode == "end_of_chapter":
            self.cancel_sleep_timer()
            if self.player.is_playing():
                self.player.pause()
            self.last_pause_time = __import__("time").time()
            self.taskbar_progress.set_paused()
            if hasattr(self, "listening_tracker"):
                self.listening_tracker.end_session()

            if self.playback_controller.next_file(auto_next=False):
                self.player_widget.highlight_current_file(
                    self.playback_controller.current_file_index
                )
                self._load_subtitles_for_current_file()
            else:
                self._position_finished_book()

            if self.delegate:
                self.delegate.is_paused = True
                self.library_widget.tree.viewport().update()
                if hasattr(self.library_widget, "update_tile_playback_state"):
                    self.library_widget.update_tile_playback_state()

            self.player_widget.set_playing(False)
            if hasattr(self, "thumbnail_buttons"):
                self.thumbnail_buttons.update_play_state(False)
            if getattr(self, "micro_tray", None) and self.micro_tray.isVisible():
                self._rebuild_micro_tray_menu()

            self.save_last_session()
            self.refresh_audiobook_in_tree()
            self.statusBar().showMessage(tr("player.timer_stopped"), 5000)
            return

        if self.playback_controller.next_file():
            self.player_widget.highlight_current_file(
                self.playback_controller.current_file_index
            )
            self._load_subtitles_for_current_file()
        else:
            if self.delegate:
                self.delegate.is_paused = True
                self.library_widget.tree.viewport().update()
                if hasattr(self.library_widget, "update_tile_playback_state"):
                    self.library_widget.update_tile_playback_state()
            self.player_widget.set_playing(False)
            if hasattr(self, "thumbnail_buttons"):
                self.thumbnail_buttons.update_play_state(False)
            if getattr(self, "micro_tray", None) and self.micro_tray.isVisible():
                self._rebuild_micro_tray_menu()
            self._position_finished_book()
            self.statusBar().showMessage(tr("status.audiobook_complete"))
        self.save_last_session()
        self.refresh_audiobook_in_tree()

    def on_prev_clicked(self):
        """Transition playback to the preceding file in the audiobook sequence"""
        if self.playback_controller.prev_file():
            self.player_widget.highlight_current_file(
                self.playback_controller.current_file_index
            )
            self._load_subtitles_for_current_file()
            self.save_last_session()
            self.refresh_audiobook_in_tree()

    def on_rewind_10_clicked(self):
        """Rewind playback by a fixed 10-second interval within the current file"""
        self.playback_controller.rewind(-10)
        self.playback_controller.save_current_progress()

    def on_forward_10_clicked(self):
        """Advance playback by a fixed 10-second interval within the current file"""
        self.playback_controller.rewind(10)
        self.playback_controller.save_current_progress()

    def on_file_selected(self, index: int):
        """Handle manual file selection from the track list, initiating playback for the chosen segment"""
        self.last_pause_time = None
        self.playback_controller.play_file_at_index(index)
        if not self.playback_controller._url_loading:
            self.player_widget.set_stream_loading(False)
        self.player_widget.highlight_current_file(index)
        self._load_subtitles_for_current_file()
        self.save_last_session()
        self.refresh_audiobook_in_tree()

    def on_position_changed(self, normalized: float):
        """Seek to a specific temporal position within the active chapter based on normalized slider input"""
        # Guard: Ignore seek attempts while a network stream is connecting or seeking
        if self.playback_controller._url_loading:
            return

        if not self.playback_controller.files_list or self.playback_controller.current_file_index < 0 or self.playback_controller.current_file_index >= len(self.playback_controller.files_list):
            return
            
        current_file_info = self.playback_controller.files_list[
            self.playback_controller.current_file_index
        ]
        start_offset = current_file_info.get("start_offset", 0)
        chapter_duration = current_file_info.get("duration", self.player.get_duration())

        if chapter_duration > 0:
            target_pos = start_offset + (normalized * chapter_duration)
            self.playback_controller._target_seek_position = None  # Cancel any pending auto-seek retries
            if target_pos < start_offset + chapter_duration - 1.5:
                self.playback_controller.is_finished = False
            self.player.set_position(target_pos)
            self.playback_controller.save_current_progress()

    def _sync_speed_controls(self):
        self.player_widget.set_speed(self.player.speed_pos)
        self.player_widget.set_speed_available(bool(self.player.speed_available))
        if getattr(self, "micro_player", None):
            self.micro_player.set_speed(self.player.speed_pos)
            self.micro_player.set_speed_available(bool(self.player.speed_available))

    def on_speed_changed(self, value: int):
        """Apply a user-selected speed and persist the accepted book preference."""
        accepted = value != self.player.speed_pos and self.player.set_speed(value)
        self._sync_speed_controls()
        if not accepted:
            return
        if self.playback_controller.current_audiobook_id:
            self.db_manager.update_audiobook_speed(
                self.playback_controller.current_audiobook_id, self.player.speed
            )
        self._update_playback_times()

    def _update_playback_times(self):
        controller = self.playback_controller
        idx = controller.current_file_index
        if not self.player.chan or not (0 <= idx < len(controller.files_list)):
            return
        file_info = controller.files_list[idx]
        duration = file_info.get("duration", self.player.get_duration())
        position = max(0.0, self.player.get_position() - file_info.get("start_offset", 0))
        if controller.is_finished:
            position = max(0.0, duration)
        speed = self.player.effective_speed
        self.player_widget.update_file_progress(position, duration, speed)
        self.player_widget.update_total_progress(controller.get_current_position(), controller.total_duration, speed)

    def on_library_play_clicked(self, audiobook_path: str):
        """Initiate or resume playback from the library view via the 'Play' overlay button"""
        if self.playback_controller.current_audiobook_path == audiobook_path:
            self.toggle_play()
        else:
            # If a different book is targeted, load its session and begin playback immediately
            self.on_audiobook_selected(audiobook_path)
            # Guard: for async network books, do not call toggle_play() immediately because it
            # will run while the channel is still 0 and overwrite the saved position with 0.
            # Instead, the playback will automatically start in _on_url_load_complete().
            if not self.playback_controller._url_loading and not self.player.is_playing():
                self.toggle_play()

        # Force a refresh to reflect progress/started status changes immediately
        self.refresh_audiobook_in_tree()

        # Trigger an immediate viewport update to reflect the changed play/pause status in the overlay
        self.library_widget.tree.viewport().update()

    def _post_show_init(self):
        """Run non-blocking post-show initialization: global hotkeys and last session restoration."""
        if getattr(self, "_post_show_init_done", False):
            return
        self._post_show_init_done = True

        if hasattr(self, "hotkey_manager") and self.hotkey_manager:
            self.hotkey_manager.register_global_hotkeys()

        self.restore_last_session()

        if self.playback_controller.current_audiobook_path and not getattr(self, "_initial_reveal_done", False):
            self._initial_reveal_done = True
            self.reveal_current_audiobook()

    def _init_taskbar_integration(self):
        """Lazily import comtypes/taskbar_progress and attach taskbar controls after window is visible."""
        if hasattr(self, "player") and self.player and hasattr(self.player, "ensure_all_plugins_loaded"):
            self.player.ensure_all_plugins_loaded()

        if sys.platform != "win32":
            if sys.platform.startswith("linux"):
                try:
                    from taskbar_progress import LinuxTaskbarProgress
                    self.taskbar_progress = LinuxTaskbarProgress()
                except Exception as e:
                    print(f"Failed to initialize LinuxTaskbarProgress: {e}")
                try:
                    from mpris_service import MPRISService
                    self.mpris_service = MPRISService(self)
                    self.mpris_service.sync_state()
                except Exception as e:
                    print(f"Failed to initialize MPRISService: {e}")
                if hasattr(self, "hotkey_manager"):
                    self.hotkey_manager.register_global_hotkeys()
            return

        if not isinstance(getattr(self, "taskbar_progress", None), _DeferredTaskbarProgress):
            return
        try:
            from taskbar_progress import TaskbarProgress, TaskbarThumbnailButtons

            self.taskbar_progress = TaskbarProgress()
            hwnd = int(self.winId())
            self.taskbar_progress.set_hwnd(hwnd)

            if self.taskbar_progress.taskbar:
                self.thumbnail_buttons = TaskbarThumbnailButtons(
                    self.taskbar_progress.taskbar, hwnd, self.icons_dir
                )
                QTimer.singleShot(850, self.thumbnail_buttons.add_buttons)
                self.thumbnail_buttons.update_play_state(self.player.is_playing())
        except Exception as e:
            print(f"Failed to lazily initialize taskbar integration: {e}")

    def showEvent(self, event):
        """Integrate with the Windows shell upon window display, configuring taskbar progress and thumbnail control buttons"""
        super().showEvent(event)

        if sys.platform == "win32" and not isinstance(self.taskbar_progress, _DeferredTaskbarProgress):
            # Link the system window handle to the taskbar progress manager
            hwnd = int(self.winId())
            self.taskbar_progress.set_hwnd(hwnd)

            # Initialize taskbar overlay controls
            if self.taskbar_progress.taskbar:
                from taskbar_progress import TaskbarThumbnailButtons

                self.thumbnail_buttons = TaskbarThumbnailButtons(
                    self.taskbar_progress.taskbar, hwnd, self.icons_dir
                )
                # Defer button addition to ensure the window is fully registered with the taskbar
                QTimer.singleShot(1000, self.thumbnail_buttons.add_buttons)

                # Synchronize initial visual state
                self.thumbnail_buttons.update_play_state(self.player.is_playing())

        if not getattr(self, "_initial_reveal_done", False):
            if self.playback_controller.current_audiobook_path:
                self._initial_reveal_done = True
                QTimer.singleShot(0, self.reveal_current_audiobook)
            elif getattr(self, "_post_show_init_done", False) or not isinstance(self.taskbar_progress, _DeferredTaskbarProgress):
                self._initial_reveal_done = True

    def refresh_audiobook_in_tree(self):
        """Trigger a metadata refresh for the active audiobook's visual representation in the library tree"""
        self.library_widget.refresh_audiobook_item(
            self.playback_controller.current_audiobook_path
        )

    def reveal_current_audiobook(self):
        """Scroll to the currently playing audiobook in the library tree"""
        if not self.playback_controller.current_audiobook_path:
            self.statusBar().showMessage(tr("status.no_audiobook_playing"), 3000)
            return

        # Clear search filter and scroll to current book
        self.library_widget.reveal_current_audiobook(
            self.playback_controller.current_audiobook_path
        )

    def _on_playback_status(self, message: str):
        """Route status messages from PlaybackController to the status bar via thread-safe signal."""
        self.status_requested.emit(message)

    def on_stream_load_start(self, url: str):
        """Handle network stream load start by showing connecting message"""
        self.player_widget.set_stream_loading(True)
        if getattr(self, "micro_player", None):
            self.micro_player.set_stream_loading(True)
        msg = tr("player.connecting", "Connecting...")
        self.statusBar().showMessage(msg)

    def on_stream_load_error(self, url: str):
        """Handle network stream load failure by showing network error message"""
        self.player_widget.set_stream_loading(False)
        if getattr(self, "micro_player", None):
            self.micro_player.set_stream_loading(False)
        self.statusBar().showMessage(tr("player.network_error", "Network error"), 5000)

    def update_ui(self):
        """Perform periodic synchronization of all UI components (sliders, labels, taskbar) with the current engine state"""
        if self.player.chan == 0:
            return

        files_list = self.playback_controller.files_list
        idx = self.playback_controller.current_file_index
        if not files_list or not (0 <= idx < len(files_list)):
            return

        pos = self.player.get_position()
        duration = self.player.get_duration()

        current_file_info = files_list[idx]
        start_offset = current_file_info.get("start_offset", 0)
        chapter_duration = current_file_info.get("duration", duration)

        # Synchronize availability after a track or stream transition.
        self.player_widget.set_speed_available(bool(self.player.speed_available))
        if getattr(self, "micro_player", None):
            self.micro_player.set_speed_available(bool(self.player.speed_available))
        # Synchronize individual track progress indicators
        if self.playback_controller.is_finished:
            chapter_pos = max(0.0, chapter_duration)
        else:
            chapter_pos = max(0.0, pos - start_offset)
        self.player_widget.update_file_progress(
            chapter_pos, chapter_duration, self.player.effective_speed
        )

        # Synchronize Subtitles position
        if self.show_subtitles and hasattr(self.player_widget, 'subtitle_panel'):
            self.player_widget.subtitle_panel.update_position(chapter_pos)

        # Synchronize aggregate audiobook progress indicators
        total_pos = self.playback_controller.get_current_position()
        self.player_widget.update_total_progress(
            total_pos,
            self.playback_controller.total_duration,
            self.player.effective_speed,
        )

        # Perform low-priority library viewport updates (throttled to 1Hz)
        if not hasattr(self, "_library_update_counter"):
            self._library_update_counter = 0

        self._library_update_counter += 1
        if self._library_update_counter >= 10:  # 100ms * 10 = 1000ms
            self._library_update_counter = 0
            if self.playback_controller.current_audiobook_path:
                progress_percent = self.playback_controller.get_progress_percent()
                self.library_widget.update_item_progress(
                    self.playback_controller.current_audiobook_path,
                    total_pos,
                    progress_percent,
                )

        # Synchronize play/pause button aesthetics
        is_playing_now = self.player.is_playing()
        self.player_widget.set_playing(is_playing_now)
        if getattr(self, "micro_player", None) and self.micro_player.isVisible():
            self.micro_player.update_book_progress(
                total_pos, self.playback_controller.total_duration
            )
            self.micro_player.set_playing(is_playing_now)
        if (
            getattr(self, "micro_tray", None)
            and self.micro_tray.isVisible()
            and getattr(self, "_micro_tray_last_playing", None) != is_playing_now
        ):
            self._rebuild_micro_tray_menu()

        # Update listening statistics tracker
        if hasattr(self, 'listening_tracker'):
            is_playing = self.player.is_playing()
            current_speed = self.player.effective_speed
            self.listening_tracker.update_session(is_playing, current_speed)

        # Periodic progress autosave during active playback (every 15s) to prevent loss on sleep/crash
        if self.player.is_playing():
            now_save = __import__("time").monotonic()
            last_save = getattr(self, "_last_progress_autosave", None)
            if last_save is None:
                self._last_progress_autosave = now_save
            elif now_save - last_save >= 15.0:
                self._last_progress_autosave = now_save
                self.playback_controller.save_current_progress(update_timestamp=False)
                self.save_last_session()
        else:
            self._last_progress_autosave = None

        # Synchronize Windows taskbar progress metrics
        if self.playback_controller.total_duration > 0:
            self.taskbar_progress.update_for_playback(
                is_playing=self.player.is_playing(),
                current=total_pos,
                total=self.playback_controller.total_duration,
            )

        # Update sleep timer countdown if active
        if self.sleep_timer_mode == "minutes":
            now = __import__("time").monotonic()
            if self._sleep_timer_last_tick is not None:
                elapsed = min(max(0.0, now - self._sleep_timer_last_tick), 1.0)
                if self.player.is_playing():
                    self.sleep_timer_remaining_sec = max(0.0, self.sleep_timer_remaining_sec - elapsed)
            self._sleep_timer_last_tick = now

            if self.sleep_timer_remaining_sec <= 0.0:
                self.cancel_sleep_timer()
                if self.player.is_playing():
                    self.toggle_play()
                else:
                    self.playback_controller.save_current_progress()
                    self.save_last_session()
                self.statusBar().showMessage(tr("player.timer_stopped"), 5000)
            else:
                rem_mins = int(self.sleep_timer_remaining_sec // 60)
                rem_secs = int(self.sleep_timer_remaining_sec % 60)
                time_str = f"{rem_mins}:{rem_secs:02d}"
                text = f"{rem_mins}m" if rem_mins > 0 else f"{rem_secs}s"
                tooltip = trf("player.timer_remaining", time=time_str)
                self.player_widget.set_timer_active(True, text=text, tooltip=tooltip)
        elif self.sleep_timer_mode == "end_of_chapter":
            self._sleep_timer_last_tick = __import__("time").monotonic()
            text = tr("player.timer_end_of_chapter")[:3]
            tooltip = tr("player.timer_end_of_chapter")
            self.player_widget.set_timer_active(True, text=text, tooltip=tooltip)

        # Update streaming information in the status bar
        if self.playback_controller._url_loading:
            pass  # Do not touch the status bar while a URL is loading/seeking/connecting asynchronously
        elif getattr(self.player, "is_streaming", False):
            info = self.player.get_stream_info()
            curr_msg = self.statusBar().currentMessage()
            
            is_our_msg = (
                not curr_msg or 
                "Streaming" in curr_msg or 
                "Connecting" in curr_msg or 
                "Buffering" in curr_msg or
                "Буферизация" in curr_msg or
                "Поточное" in curr_msg or
                "Подключение" in curr_msg or
                tr("player.buffering") in curr_msg or
                tr("player.connecting") in curr_msg or
                tr("player.streaming") in curr_msg
            )
            
            if is_our_msg:
                if info.get("is_stalled", False):
                    msg = tr("player.buffering", "Buffering...")
                    if info.get("buffering_percent", -1) >= 0:
                        msg += f" {info['buffering_percent']}%"
                    
                    if info.get("downloaded", 0) > 0:
                        dl_str = format_size(info["downloaded"])
                        if info.get("total_size", 0) > 0:
                            tot_str = format_size(info["total_size"])
                            msg += f" ({dl_str} / {tot_str})"
                        else:
                            msg += f" ({dl_str})"
                    self.statusBar().showMessage(msg)
                else:
                    dl = info.get("downloaded", 0)
                    tot = info.get("total_size", 0)
                    if dl > 0:
                        if tot > 0 and dl >= tot:
                            self.statusBar().clearMessage()
                        else:
                            msg = tr("player.streaming", "Streaming...")
                            dl_str = format_size(dl)
                            if tot > 0:
                                tot_str = format_size(tot)
                                msg += f" ({dl_str} / {tot_str})"
                            else:
                                msg += f" ({dl_str})"
                            self.statusBar().showMessage(msg)
                    else:
                        self.statusBar().showMessage(tr("player.connecting", "Connecting..."))
        else:
            curr_msg = self.statusBar().currentMessage()
            is_our_msg = (
                curr_msg and (
                    "Streaming" in curr_msg or 
                    "Connecting" in curr_msg or 
                    "Buffering" in curr_msg or
                    "Буферизация" in curr_msg or
                    "Поточное" in curr_msg or
                    "Подключение" in curr_msg or
                    tr("player.buffering") in curr_msg or
                    tr("player.connecting") in curr_msg or
                    tr("player.streaming") in curr_msg
                )
            )
            if is_our_msg:
                self.statusBar().clearMessage()

        # Automate track transition upon reaching the end of the current file or chapter
        chapter_end = start_offset + chapter_duration
        
        # 1. Primary: callback-based stream end detection
        if self.playback_controller.check_stream_end():
            self.on_next_clicked(auto_transition=True)
            return

        # 2. Fallback: position-based detection (safety net if callback fails or file stops early)
        # Only trigger when playback has actually stopped AND we are near the end.
        # This avoids cutting off audio that is still playing or re-triggering after completion.
        if (
            not self.playback_controller.is_finished
            and not self.player.is_playing()
            and duration > 0
            and pos >= chapter_end - 1.5
        ):
            self.on_next_clicked(auto_transition=True)

    def rescan_directory(self, target_path: str = "", force_rescan: bool = False):
        """Initiate a comprehensive scan of the configured media directory with progress feedback via a dialog"""
        if isinstance(target_path, bool):
            target_path = ""
        active_paths = self.get_active_library_paths()
        if not active_paths:
            QMessageBox.warning(self, tr("settings.title"), tr("settings.specify_path"))
            return

        # Prevent opening multiple scan dialogs simultaneously
        if hasattr(self, "_scan_dialog") and self._scan_dialog and self._scan_dialog.isVisible():
            self._scan_dialog.raise_()
            self._scan_dialog.activateWindow()
            return

        def start_scanning_process():
            # Apply blur effect to central widget
            self.apply_blur()

            dialog = ScanProgressDialog(self, auto_close=self.auto_close_scan)
            dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
            self._scan_dialog = dialog

            # Refresh the library view and status bar metrics upon scan completion
            def on_scan_finished(succeeded: bool) -> None:
                self.library_widget.refresh_library()
                total_count = self.db_manager.get_audiobook_count()
                message = trf("status.library_count", count=total_count)
                if succeeded:
                    message = f"{tr('scan_dialog.complete')} {message}"
                self.statusBar().showMessage(message)

            def on_dialog_closed() -> None:
                self._scan_dialog = None
                self.remove_blur()

            dialog.scan_finished.connect(on_scan_finished)
            dialog.finished.connect(on_dialog_closed)
            dialog.show()
            subfolder_path = target_path if target_path else None
            dialog.start_scan(active_paths, self.ffprobe_path, subfolder_path=subfolder_path, force_rescan=force_rescan)

        start_scanning_process()

    def _build_style_overrides(
        self,
        accent: Optional[str] = None,
        window: Optional[str] = None,
        bg_dark: Optional[str] = None,
        text: Optional[str] = None,
        border: Optional[str] = None,
        status_new: Optional[str] = None,
        status_started: Optional[str] = None,
        status_completed: Optional[str] = None,
        cover_progress: Optional[str] = None,
    ) -> dict:
        """Build QSS variable overrides from explicit values or saved appearance attributes"""
        mapping = [
            ("accent", accent, "accent_color"),
            ("bg-main", window, "window_color"),
            ("bg-dark", bg_dark, "bg_dark_color"),
            ("text", text, "text_color"),
            ("border", border, "border_color"),
            ("status-error", status_new, "status_new_color"),
            ("status-warning", status_started, "status_started_color"),
            ("status-ok", status_completed, "status_completed_color"),
            ("theme-primary", cover_progress, "cover_progress_color"),
        ]
        overrides = {}
        for var_name, value, attr_name in mapping:
            resolved = getattr(self, attr_name, "") if value is None else value
            if resolved:
                overrides[var_name] = resolved
        return overrides

    def reload_styles(self):
        """Immediately re-apply global CSS styles and update presentation delegates to reflect theme changes"""
        try:
            from styles import StyleManager

            overrides = self._build_style_overrides()

            StyleManager.apply_style(QApplication.instance(), theme=self.current_theme, overrides=overrides)

            # Synchronize item rendering delegates
            if self.delegate:
                self.delegate.update_styles()

            # Force StyleManager to refresh its cache based on the new stylesheet
            StyleManager.refresh_cache()

            self.statusBar().showMessage(tr("status.styles_reloaded"))
        except Exception as e:
            self.statusBar().showMessage(trf("status.styles_error", error=str(e)))

    def calculate_player_min_width(self, visible_keys: set) -> tuple:
        """Calculate minimum width for player widget and main window based on visible buttons"""
        base_player_min_w = 535
        total_reduction = 0
        for key, width in PLAYER_BUTTON_WIDTHS.items():
            if key not in visible_keys:
                total_reduction += (width + PLAYER_BUTTON_SPACING)
        player_min_w = max(435, base_player_min_w - total_reduction)
        normal_min_w = player_min_w + 10
        return player_min_w, normal_min_w

    def apply_player_buttons_settings(self, order_str: str, visible_str: str):
        """Apply player buttons ordering, visibility, and adjust minimum window dimensions"""
        self.player_buttons_order = order_str
        self.player_buttons_visible = visible_str

        order = [k.strip() for k in order_str.split(",") if k.strip() in PLAYER_BUTTON_WIDTHS or k.strip() == "separator"]
        if "separator" not in order:
            if "bookmarks" in order:
                idx = order.index("bookmarks") + 1
                order.insert(idx, "separator")
            else:
                order.append("separator")
        for k in PLAYER_BUTTON_WIDTHS:
            if k not in order:
                order.append(k)

        visible_keys = set(k.strip() for k in visible_str.split(",") if k.strip() != "separator")
        visibility = {k: (k in visible_keys) for k in PLAYER_BUTTON_WIDTHS}

        player_min_w, normal_min_w = self.calculate_player_min_width(visible_keys)
        margins_w = 10
        if hasattr(self, "centralWidget") and self.centralWidget() and self.centralWidget().layout():
            m = self.centralWidget().layout().contentsMargins()
            margins_w = m.left() + m.right()
        self.minimal_width = player_min_w + margins_w
        self.normal_min_width = normal_min_w

        if hasattr(self, "player_widget") and self.player_widget:
            self.player_widget.update_buttons_layout(order, visibility)
            self.player_widget.setMinimumWidth(player_min_w)

        if getattr(self, "minimal_interface", False):
            mh = self.get_minimal_height()
            self.setFixedSize(self.minimal_width, mh)
        else:
            self.setMinimumSize(self.normal_min_width, self.normal_min_height)
            if hasattr(self, "setMaximumSize"):
                self.setMaximumSize(16777215, 16777215)

    def show_appearance_settings(self):
        """Display the unified settings dialog opened on the Appearance tab"""
        self.show_settings(initial_tab=3)

    def apply_appearance_preview(self, accent_hex: str, window_hex: str, bg_dark_hex: str, text_hex: str = "", border_hex: str = "",
                                 status_new_hex: str = "", status_started_hex: str = "", status_completed_hex: str = "", icon_hex: str = "",
                                 cover_progress_hex: str = "", icon_thickness: float = 2.0):
        """Apply temporary accent, window background, secondary background, font, border, icon color, and cover progress color overrides for live previewing"""
        try:
            target_icon_color = icon_hex or "#cccccc"
            icons_changed = (
                getattr(self, "_last_preview_icon_color", None) != target_icon_color or
                getattr(self, "_last_preview_icon_thickness", None) != icon_thickness
            )
            if icons_changed:
                self._last_preview_icon_color = target_icon_color
                self._last_preview_icon_thickness = icon_thickness
                set_icon_color(target_icon_color)
                set_icon_stroke_width(icon_thickness)
                self.reload_icons()
            
            from styles import StyleManager
            overrides = self._build_style_overrides(
                accent=accent_hex,
                window=window_hex,
                bg_dark=bg_dark_hex,
                text=text_hex,
                border=border_hex,
                status_new=status_new_hex,
                status_started=status_started_hex,
                status_completed=status_completed_hex,
                cover_progress=cover_progress_hex,
            )
            StyleManager.apply_style(QApplication.instance(), theme=self.current_theme, overrides=overrides)
            
            # Apply temporary settings if previewing
            layout_changed = False
            if hasattr(self, "appearance_dialog") and self.appearance_dialog:
                settings = self.appearance_dialog.get_info_settings()
                if self.delegate:
                    if (
                        self.delegate.show_detailed_info != settings["show_detailed_info"] or
                        self.delegate.show_info_progress != settings["show_info_progress"] or
                        self.delegate.show_info_file_count != settings["show_info_file_count"] or
                        self.delegate.show_info_duration != settings["show_info_duration"] or
                        self.delegate.show_info_size != settings["show_info_size"] or
                        self.delegate.show_info_technical != settings["show_info_technical"] or
                        self.delegate.show_info_year_written != settings["show_info_year_written"] or
                        self.delegate.show_info_year_recorded != settings["show_info_year_recorded"] or
                        self.delegate.show_info_language != settings["show_info_language"] or
                        self.delegate.info_order != settings.get("info_order", self.delegate.info_order)
                    ):
                        layout_changed = True
                    self.delegate.show_detailed_info = settings["show_detailed_info"]
                    self.delegate.show_info_progress = settings["show_info_progress"]
                    self.delegate.show_info_file_count = settings["show_info_file_count"]
                    self.delegate.show_info_duration = settings["show_info_duration"]
                    self.delegate.show_info_size = settings["show_info_size"]
                    self.delegate.show_info_technical = settings["show_info_technical"]
                    self.delegate.show_info_year_written = settings["show_info_year_written"]
                    self.delegate.show_info_year_recorded = settings["show_info_year_recorded"]
                    self.delegate.show_info_language = settings["show_info_language"]
                    self.delegate.info_order = settings.get("info_order", self.delegate.info_order)
                
                # Interface settings preview
                interface_settings = self.appearance_dialog.get_interface_settings()
                
                # Visualizer
                if hasattr(self, "player_widget") and self.player_widget.play_btn.visualizer_enabled != interface_settings["show_visualizer"]:
                    self.player_widget.play_btn.visualizer_enabled = interface_settings["show_visualizer"]
                    self.player_widget.play_btn.update()
                
                # Nesting lines & status triangle
                if self.delegate:
                    if self.delegate.show_nesting_lines != interface_settings["show_nesting_lines"]:
                        layout_changed = True
                    self.delegate.show_nesting_lines = interface_settings["show_nesting_lines"]
                    self.delegate.nesting_lines_single_color = interface_settings["nesting_lines_single_color"]
                    self.delegate.nesting_lines_color = interface_settings["nesting_lines_color"]
                    self.delegate.show_status_triangle = interface_settings["show_status_triangle"]
                if hasattr(self, "library_widget") and self.library_widget:
                    if self.library_widget.show_nesting_lines != interface_settings["show_nesting_lines"]:
                        layout_changed = True
                    self.library_widget.show_nesting_lines = interface_settings["show_nesting_lines"]
                    self.library_widget.nesting_lines_single_color = interface_settings["nesting_lines_single_color"]
                    self.library_widget.nesting_lines_color = interface_settings["nesting_lines_color"]
                    self.library_widget.show_status_triangle = interface_settings["show_status_triangle"]
                    if hasattr(self.library_widget, "tile_view") and self.library_widget.tile_view:
                        if hasattr(self.library_widget.tile_view, "canvas") and self.library_widget.tile_view.canvas:
                            if layout_changed:
                                self.library_widget.tile_view.canvas.update_layout()
                            self.library_widget.tile_view.canvas.update()
                
                # Status bar
                if self.statusBar().isVisible() != interface_settings["show_statusbar"]:
                    self.statusBar().setVisible(interface_settings["show_statusbar"])
                
                # Remember filter folders
                if hasattr(self, "library_widget") and self.library_widget.remember_filter_folders != interface_settings["remember_filter_folders"]:
                    self.library_widget.remember_filter_folders = interface_settings["remember_filter_folders"]
                
                # Grid view badge settings preview
                if hasattr(self.appearance_dialog, "get_grid_settings"):
                    grid_settings = self.appearance_dialog.get_grid_settings()
                    if hasattr(self, "library_widget") and self.library_widget:
                        if hasattr(self.library_widget, "tile_view") and self.library_widget.tile_view:
                            self.library_widget.tile_view.set_grid_badge_settings(
                                show_language=grid_settings["grid_show_language"],
                                badge_text_color=grid_settings.get("grid_badge_text_color", grid_settings["grid_duration_text_color"]),
                                badge_font_size=grid_settings.get("grid_badge_font_size", grid_settings["grid_duration_font_size"]),
                                badge_bg_color=grid_settings.get("grid_badge_bg_color", grid_settings["grid_duration_bg_color"]),
                                title_max_lines=grid_settings.get("grid_title_max_lines"),
                                title_font_size=grid_settings.get("grid_title_font_size"),
                                author_font_size=grid_settings.get("grid_author_font_size"),
                                narrator_font_size=grid_settings.get("grid_narrator_font_size"),
                            )

                # Player control buttons settings preview
                if hasattr(self.appearance_dialog, "get_buttons_settings"):
                    btn_settings = self.appearance_dialog.get_buttons_settings()
                    self.apply_player_buttons_settings(
                        btn_settings["player_buttons_order"],
                        btn_settings["player_buttons_visible"],
                    )
                


            if self.delegate:
                self.delegate.update_styles()
                
            StyleManager.refresh_cache()
            self.update()
            if hasattr(self, "library_widget") and self.library_widget:
                if hasattr(self.library_widget, "tree"):
                    if layout_changed:
                        self.library_widget.tree.doItemsLayout()
                    self.library_widget.tree.viewport().update()
        except Exception as e:
            print(f"Error applying appearance preview: {e}")

    def save_appearance_colors(self, accent_hex: str, window_hex: str, bg_dark_hex: str, text_hex: str = "", border_hex: str = "",
                               status_new_hex: str = "", status_started_hex: str = "", status_completed_hex: str = "", icon_hex: str = "",
                               cover_progress_hex: str = "", icon_thickness: float = 2.0):
        """Save the chosen accent, window, secondary background, font, border, icon, and cover progress colors to settings.ini and apply them permanently"""
        self.accent_color = accent_hex
        self.window_color = window_hex
        self.bg_dark_color = bg_dark_hex
        self.text_color = text_hex
        self.border_color = border_hex
        self.status_new_color = status_new_hex
        self.status_started_color = status_started_hex
        self.status_completed_color = status_completed_hex
        self.icon_color = icon_hex
        self.icon_thickness = icon_thickness
        self.cover_progress_color = cover_progress_hex
        self.save_setting("Appearance", "accent_color", accent_hex)
        self.save_setting("Appearance", "window_color", window_hex)
        self.save_setting("Appearance", "bg_dark_color", bg_dark_hex)
        self.save_setting("Appearance", "text_color", text_hex)
        self.save_setting("Appearance", "border_color", border_hex)
        self.save_setting("Appearance", "status_new_color", status_new_hex)
        self.save_setting("Appearance", "status_started_color", status_started_hex)
        self.save_setting("Appearance", "status_completed_color", status_completed_hex)
        self.save_setting("Appearance", "cover_progress_color", cover_progress_hex)
        self.save_setting("Appearance", "icon_color", icon_hex)
        self.save_setting("Appearance", "icon_thickness", str(icon_thickness))
        
        set_icon_color(icon_hex or "#cccccc")
        set_icon_stroke_width(icon_thickness)
        self.reload_icons()
        
        if hasattr(self, "appearance_dialog") and self.appearance_dialog:
            settings = self.appearance_dialog.get_info_settings()
            self.show_detailed_info = settings["show_detailed_info"]
            self.show_info_progress = settings["show_info_progress"]
            self.show_info_file_count = settings["show_info_file_count"]
            self.show_info_duration = settings["show_info_duration"]
            self.show_info_size = settings["show_info_size"]
            self.show_info_technical = settings["show_info_technical"]
            self.show_info_year_written = settings["show_info_year_written"]
            self.show_info_year_recorded = settings["show_info_year_recorded"]
            self.show_info_language = settings["show_info_language"]
            self.info_order = settings.get("info_order", self.info_order)
            
            self.save_setting("Library", "show_detailed_info", str(self.show_detailed_info))
            self.save_setting("Library", "show_info_progress", str(self.show_info_progress))
            self.save_setting("Library", "show_info_file_count", str(self.show_info_file_count))
            self.save_setting("Library", "show_info_duration", str(self.show_info_duration))
            self.save_setting("Library", "show_info_size", str(self.show_info_size))
            self.save_setting("Library", "show_info_technical", str(self.show_info_technical))
            self.save_setting("Library", "show_info_year_written", str(self.show_info_year_written))
            self.save_setting("Library", "show_info_year_recorded", str(self.show_info_year_recorded))
            self.save_setting("Library", "show_info_language", str(self.show_info_language))
            self.save_setting("Library", "info_order", self.info_order)
            
            if self.delegate:
                self.delegate.show_detailed_info = self.show_detailed_info
                self.delegate.show_info_progress = self.show_info_progress
                self.delegate.show_info_file_count = self.show_info_file_count
                self.delegate.show_info_duration = self.show_info_duration
                self.delegate.show_info_size = self.show_info_size
                self.delegate.show_info_technical = self.show_info_technical
                self.delegate.show_info_year_written = self.show_info_year_written
                self.delegate.show_info_year_recorded = self.show_info_year_recorded
                self.delegate.show_info_language = self.show_info_language
                self.delegate.info_order = self.info_order
                
            interface_settings = self.appearance_dialog.get_interface_settings()
            

                
            if interface_settings["show_statusbar"] != self.show_statusbar:
                self.toggle_statusbar(interface_settings["show_statusbar"])
            else:
                self.save_setting("Display", "show_statusbar", str(self.show_statusbar))
                
            if interface_settings["remember_filter_folders"] != self.remember_filter_folders:
                self.toggle_remember_filter_folders(interface_settings["remember_filter_folders"])
            else:
                self.save_setting("Library", "remember_filter_folders", str(self.remember_filter_folders))

            new_micro_tray = interface_settings.get(
                "micro_minimize_to_tray",
                getattr(self, "micro_minimize_to_tray", True),
            )
            if new_micro_tray != getattr(self, "micro_minimize_to_tray", True):
                self._on_micro_minimize_to_tray_toggled(new_micro_tray)
            else:
                self.save_setting("Display", "micro_minimize_to_tray", str(getattr(self, "micro_minimize_to_tray", True)))

            if interface_settings["show_nesting_lines"] != self.show_nesting_lines:
                self.toggle_nesting_lines(interface_settings["show_nesting_lines"])
            else:
                self.save_setting("Library", "show_nesting_lines", str(self.show_nesting_lines))

            self.nesting_lines_single_color = interface_settings["nesting_lines_single_color"]
            self.nesting_lines_color = interface_settings["nesting_lines_color"]
            self.save_setting("Library", "nesting_lines_single_color", str(self.nesting_lines_single_color))
            self.save_setting("Library", "nesting_lines_color", str(self.nesting_lines_color))
            if self.delegate:
                self.delegate.nesting_lines_single_color = self.nesting_lines_single_color
                self.delegate.nesting_lines_color = self.nesting_lines_color
            if hasattr(self, "library_widget") and self.library_widget:
                self.library_widget.nesting_lines_single_color = self.nesting_lines_single_color
                self.library_widget.nesting_lines_color = self.nesting_lines_color

            if interface_settings["show_status_triangle"] != self.show_status_triangle:
                self.toggle_status_triangle(interface_settings["show_status_triangle"])
            else:
                self.save_setting("Library", "show_status_triangle", str(self.show_status_triangle))

            if interface_settings["show_visualizer"] != self.show_visualizer:
                self.toggle_visualizer(interface_settings["show_visualizer"])
            else:
                self.save_setting("Player", "show_visualizer", str(self.show_visualizer))

            if hasattr(self.appearance_dialog, "get_grid_settings"):
                grid_settings = self.appearance_dialog.get_grid_settings()
                self.grid_show_language = grid_settings["grid_show_language"]
                self.grid_badge_text_color = grid_settings.get("grid_badge_text_color", grid_settings["grid_duration_text_color"])
                self.grid_badge_font_size = grid_settings.get("grid_badge_font_size", grid_settings["grid_duration_font_size"])
                self.grid_badge_bg_color = grid_settings.get("grid_badge_bg_color", grid_settings["grid_duration_bg_color"])
                self.grid_lang_text_color = self.grid_badge_text_color
                self.grid_lang_font_size = self.grid_badge_font_size
                self.grid_lang_bg_color = self.grid_badge_bg_color
                self.grid_duration_text_color = self.grid_badge_text_color
                self.grid_duration_font_size = self.grid_badge_font_size
                self.grid_duration_bg_color = self.grid_badge_bg_color
                self.grid_title_max_lines = grid_settings.get("grid_title_max_lines", 5)
                self.grid_title_font_size = grid_settings.get("grid_title_font_size", 13)
                self.grid_author_font_size = grid_settings.get("grid_author_font_size", 12)
                self.grid_narrator_font_size = grid_settings.get("grid_narrator_font_size", 12)

                self.save_setting("Appearance", "grid_show_language", str(self.grid_show_language))
                self.save_setting("Appearance", "grid_badge_text_color", self.grid_badge_text_color)
                self.save_setting("Appearance", "grid_badge_font_size", str(self.grid_badge_font_size))
                self.save_setting("Appearance", "grid_badge_bg_color", self.grid_badge_bg_color)
                self.save_setting("Appearance", "grid_title_max_lines", str(self.grid_title_max_lines))
                self.save_setting("Appearance", "grid_title_font_size", str(self.grid_title_font_size))
                self.save_setting("Appearance", "grid_author_font_size", str(self.grid_author_font_size))
                self.save_setting("Appearance", "grid_narrator_font_size", str(self.grid_narrator_font_size))

                if hasattr(self, "library_widget") and self.library_widget:
                    if hasattr(self.library_widget, "tile_view") and self.library_widget.tile_view:
                        self.library_widget.tile_view.set_grid_badge_settings(
                            show_language=self.grid_show_language,
                            badge_text_color=self.grid_badge_text_color,
                            badge_font_size=self.grid_badge_font_size,
                            badge_bg_color=self.grid_badge_bg_color,
                            title_max_lines=self.grid_title_max_lines,
                            title_font_size=self.grid_title_font_size,
                            author_font_size=self.grid_author_font_size,
                            narrator_font_size=self.grid_narrator_font_size,
                        )

            # Save player control buttons settings
            if hasattr(self.appearance_dialog, "get_buttons_settings"):
                btn_settings = self.appearance_dialog.get_buttons_settings()
                self.player_buttons_order = btn_settings["player_buttons_order"]
                self.player_buttons_visible = btn_settings["player_buttons_visible"]
                self.save_setting("Player", "buttons_order", self.player_buttons_order)
                self.save_setting("Player", "buttons_visible", self.player_buttons_visible)
                self.apply_player_buttons_settings(self.player_buttons_order, self.player_buttons_visible)
                
        self.reload_styles()
        if hasattr(self, "library_widget") and self.library_widget:
            if hasattr(self.library_widget, "tree"):
                self.library_widget.tree.doItemsLayout()
                self.library_widget.tree.viewport().update()

    def apply_accent_preview(self, color_hex: str):
        """Apply a temporary accent color override for live previewing (backward compatibility)"""
        try:
            from styles import StyleManager
            overrides = self._build_style_overrides(accent=color_hex)
            StyleManager.apply_style(QApplication.instance(), theme=self.current_theme, overrides=overrides)
            
            if self.delegate:
                self.delegate.update_styles()
                
            StyleManager.refresh_cache()
            self.update()
        except Exception as e:
            print(f"Error applying accent preview: {e}")

    def save_accent_color(self, color_hex: str):
        """Save the chosen accent color to settings.ini and apply it permanently (backward compatibility)"""
        self.accent_color = color_hex
        self.save_setting("Appearance", "accent_color", color_hex)
        self.reload_styles()

    def show_settings(self, initial_tab: int = 0):
        """Display the unified configuration dialog for managing library, tools, subtitles, and appearance"""
        from settings_dialog import SettingsDialog
        from styles import StyleManager

        theme_vars = StyleManager.get_default_vars(self.current_theme)
        appearance_kwargs = {
            "current_accent": getattr(self, "accent_color", ""),
            "default_accent": theme_vars.get("accent", "#018574"),
            "current_window": getattr(self, "window_color", ""),
            "default_window": theme_vars.get("bg-main", "#444444"),
            "current_bg_dark": getattr(self, "bg_dark_color", ""),
            "default_bg_dark": theme_vars.get("bg-dark", "#373737"),
            "current_text": getattr(self, "text_color", ""),
            "default_text": theme_vars.get("text", "#eaeaea"),
            "current_border": getattr(self, "border_color", ""),
            "default_border": theme_vars.get("border", "#808080"),
            "current_status_new": getattr(self, "status_new_color", ""),
            "default_status_new": theme_vars.get("status-error", "#ff6b6b"),
            "current_status_started": getattr(self, "status_started_color", ""),
            "default_status_started": theme_vars.get("status-warning", "#f9ca24"),
            "current_status_completed": getattr(self, "status_completed_color", ""),
            "default_status_completed": theme_vars.get("status-ok", "#4ecca3"),
            "current_icon_color": getattr(self, "icon_color", ""),
            "default_icon_color": "#cccccc",
            "current_icon_thickness": getattr(self, "icon_thickness", 2.0),
            "default_icon_thickness": 2.0,
            "current_cover_progress": getattr(self, "cover_progress_color", ""),
            "default_cover_progress": theme_vars.get("theme-primary", "#2ecc71"),
            "show_detailed_info": self.show_detailed_info,
            "show_info_progress": self.show_info_progress,
            "show_info_file_count": self.show_info_file_count,
            "show_info_duration": self.show_info_duration,
            "show_info_size": self.show_info_size,
            "show_info_technical": self.show_info_technical,
            "show_info_year_written": self.show_info_year_written,
            "show_info_year_recorded": self.show_info_year_recorded,
            "show_info_language": self.show_info_language,
            "show_visualizer": self.show_visualizer,
            "show_nesting_lines": self.show_nesting_lines,
            "show_status_triangle": self.show_status_triangle,
            "show_statusbar": self.show_statusbar,
            "remember_filter_folders": self.remember_filter_folders,
            "micro_minimize_to_tray": getattr(self, "micro_minimize_to_tray", True),
            "info_order": self.info_order,
            "nesting_lines_single_color": self.nesting_lines_single_color,
            "nesting_lines_color": self.nesting_lines_color,
            "default_nesting_lines_color": "#808080",
            "current_grid_show_language": getattr(self, "grid_show_language", False),
            "default_grid_show_language": False,
            "current_grid_badge_text_color": getattr(self, "grid_badge_text_color", getattr(self, "grid_duration_text_color", "")),
            "default_grid_badge_text_color": "#FFFFFF",
            "current_grid_badge_font_size": getattr(self, "grid_badge_font_size", getattr(self, "grid_duration_font_size", 10)),
            "default_grid_badge_font_size": 10,
            "current_grid_badge_bg_color": getattr(self, "grid_badge_bg_color", getattr(self, "grid_duration_bg_color", "")),
            "default_grid_badge_bg_color": "#000000",
            "current_grid_title_max_lines": getattr(self, "grid_title_max_lines", 5),
            "default_grid_title_max_lines": 5,
            "current_grid_title_font_size": getattr(self, "grid_title_font_size", 13),
            "default_grid_title_font_size": 13,
            "current_grid_author_font_size": getattr(self, "grid_author_font_size", 12),
            "default_grid_author_font_size": 12,
            "current_grid_narrator_font_size": getattr(self, "grid_narrator_font_size", 12),
            "default_grid_narrator_font_size": 12,
            "player_buttons_order": self.player_buttons_order,
            "default_player_buttons_order": DEFAULT_PLAYER_BUTTONS_ORDER,
            "player_buttons_visible": self.player_buttons_visible,
            "default_player_buttons_visible": DEFAULT_PLAYER_BUTTONS_VISIBLE,
        }

        dialog = SettingsDialog(
            self,
            self.library_paths if getattr(self, "library_paths", None) else self.default_path,
            self.ffprobe_path,
            db_manager=self.db_manager,
            auto_check=self.auto_check_updates,
            opus_workers=self.opus_workers,
            subtitle_target_lang=self.subtitle_target_lang,
            subtitle_translation_provider=self.subtitle_translation_provider,
            excluded_paths=getattr(self, "excluded_library_paths", None),
            appearance_kwargs=appearance_kwargs,
            initial_tab=initial_tab,
            auto_close_scan=self.auto_close_scan,
            ffmpeg_path=getattr(self, "ffmpeg_path", None),
        )
        self.appearance_dialog = dialog

        def on_paths_saved(all_paths, excluded_paths):
            self.auto_close_scan = dialog.auto_close_scan_checkbox.isChecked()
            self.library_paths = all_paths
            self.excluded_library_paths = excluded_paths
            active = self.get_active_library_paths()
            primary = active[0] if active else (all_paths[0] if all_paths else "")
            self.default_path = primary
            if hasattr(self, "playback_controller"):
                self.playback_controller.library_root = Path(primary) if primary else None
            if hasattr(self, "library_widget"):
                self.library_widget.config["default_path"] = primary
                self.library_widget.config["library_paths"] = all_paths
                self.library_widget.config["excluded_library_paths"] = excluded_paths
                self.library_widget.load_audiobooks()
            self.save_settings()
            self.statusBar().showMessage(tr("status.path_saved"))

        def on_scan_paths_requested(all_paths, excluded_paths, force_rescan):
            self.auto_close_scan = dialog.auto_close_scan_checkbox.isChecked()
            self.library_paths = all_paths
            self.excluded_library_paths = excluded_paths
            active = self.get_active_library_paths()
            primary = active[0] if active else (all_paths[0] if all_paths else "")
            self.default_path = primary
            if hasattr(self, "playback_controller"):
                self.playback_controller.library_root = Path(primary) if primary else None
            if hasattr(self, "library_widget"):
                self.library_widget.config["default_path"] = primary
                self.library_widget.config["library_paths"] = all_paths
                self.library_widget.config["excluded_library_paths"] = excluded_paths
            self.save_settings()
            self.rescan_directory(force_rescan=force_rescan)


        conversion_performed = False

        def on_conversion_complete():
            nonlocal conversion_performed
            conversion_performed = True

        def on_auto_update_toggled(checked):
            self.auto_check_updates = checked
            self.save_settings()

        def on_opus_workers_changed(workers):
            self.opus_workers = workers
            self.save_settings()
            if hasattr(self, "library_widget"):
                self.library_widget.config["opus_workers"] = workers

        def on_subtitle_target_lang_changed(lang):
            self.subtitle_target_lang = lang
            self.save_settings()
            self.player_widget.subtitle_panel.translation_target_lang = lang

        def on_subtitle_translation_provider_changed(provider):
            self.subtitle_translation_provider = provider
            self.save_settings()
            self.player_widget.subtitle_panel.translation_provider = provider

        # Connect signals
        dialog.paths_saved.connect(on_paths_saved)
        dialog.scan_paths_requested.connect(on_scan_paths_requested)
        dialog.data_reset_requested.connect(self.perform_full_reset)
        dialog.opus_convert_requested.connect(on_conversion_complete)
        dialog.auto_update_toggled.connect(on_auto_update_toggled)
        dialog.opus_workers_changed.connect(on_opus_workers_changed)
        dialog.subtitle_target_lang_changed.connect(on_subtitle_target_lang_changed)
        dialog.subtitle_translation_provider_changed.connect(on_subtitle_translation_provider_changed)
        dialog.appearance_preview.connect(self.apply_appearance_preview)
        dialog.appearance_saved.connect(self.save_appearance_colors)

        dialog.exec()
        self.appearance_dialog = None

        if conversion_performed:
            self.on_opus_conversion_complete()

    def on_opus_conversion_complete(self):
        """Rescan library after opus conversion to reflect updated files"""
        self.rescan_directory()
        self.statusBar().showMessage(tr("opus_converter.conversion_done"))

    def perform_full_reset(self):
        """Execute a comprehensive wipe of all library metadata, database records, and extracted cover assets while the application remains active"""
        try:
            # 1. Stop active playback and unload file to release locks
            self.player.unload()

            # End active listening session if any
            if hasattr(self, 'listening_tracker'):
                self.listening_tracker.end_session()

            # 2. Reset the internal state of the playback controller
            self.playback_controller.current_audiobook_id = None
            self.playback_controller.current_audiobook_path = ""
            self.playback_controller.files_list = []
            self.playback_controller.saved_file_index = 0
            self.playback_controller.saved_position = 0

            # 3. Clear the tree and filter state
            self.library_widget.search_edit.clear()
            self.library_widget.cached_library_data = None
            self.library_widget.tree.clear()

            # 4. Wipe all database tables
            self.db_manager.clear_all_data()

            # 5. Delete the extracted covers repository
            if self.covers_dir.exists():
                try:
                    shutil.rmtree(self.covers_dir)
                except Exception as e:
                    print(f"Could not delete covers dir: {e}")

            # 6. Synchronize UI components to the empty state
            self.update_ui_for_audiobook()  # Resets labels and playlist

            # Reset player UI components specifically
            self.player_widget.position_slider.setValue(0)
            self.player_widget.total_progress_bar.setValue(0)
            self.player_widget.time_current.setText("0:00")
            self.player_widget.time_duration.setText("0:00")
            self.player_widget.total_time_label.setText("0:00:00")
            self.player_widget.total_duration_label.setText("0:00:00")
            self.player_widget.total_percent_label.setText(
                trf("formats.percent", value=0)
            )
            self.player_widget.time_left_label.setText(tr("player.time_left_unknown"))

            if self.delegate:
                self.delegate.playing_path = None  # Remove tree highlighting
            self.library_widget.load_audiobooks()  # Populate empty tree
            if hasattr(self.library_widget, "update_tile_playback_state"):
                self.library_widget.update_tile_playback_state()

            self.statusBar().showMessage(tr("status.reset_success"))

        except Exception as e:
            QMessageBox.critical(
                self, "Error", f"Failed to completely clear library data: {e}"
            )

    def on_delete_requested(self, audiobook_id: int, rel_path: str, delete_from_disk: bool = False):
        """Coordinate the comprehensive removal of an audiobook from the filesystem, database, and UI"""
        book_root = None
        if hasattr(self.db_manager, "get_item_root_path"):
            res = self.db_manager.get_item_root_path(path=rel_path, audiobook_id=audiobook_id)
            if isinstance(res, (str, Path)) and str(res).strip():
                book_root = str(res)
        root_to_use = book_root or self.default_path
        if not root_to_use:
            return

        abs_path = Path(root_to_use) / rel_path

        # 1. Terminate active playback if the target book is currently loaded
        if self.playback_controller.current_audiobook_id == audiobook_id:
            self.unload_active_book(save_progress=False)

        # 2. Delete the files from the disk if requested
        if delete_from_disk and abs_path.exists():
            try:
                if abs_path.is_dir():
                    shutil.rmtree(abs_path)
                else:
                    abs_path.unlink()
            except Exception as e:
                QMessageBox.critical(
                    self,
                    tr("library.confirm_delete_title"),
                    trf("library.delete_error", error=str(e)),
                )
                return

        # 3. Finalize data synchronization across database and view
        try:
            self.db_manager.delete_audiobook(audiobook_id)
            self.library_widget.remove_audiobook_from_ui(rel_path)
            self.statusBar().showMessage(tr("status.delete_success"))
        except Exception as e:
            QMessageBox.critical(
                self,
                tr("library.confirm_delete_title"),
                trf("library.delete_error", error=str(e)),
            )

    def on_folder_delete_requested(self, rel_path: str):
        """Recursively remove a folder and its contents from the player, database, and UI"""
        # 1. Check if currently playing audiobook is inside this folder
        current_book_path = self.playback_controller.current_audiobook_path
        inside_folder = current_book_path == rel_path or current_book_path.startswith(
            rel_path + os.sep
        )

        if inside_folder:
            self.unload_active_book(save_progress=False)

        # 2. Database and UI synchronization
        try:
            self.db_manager.delete_folder(rel_path)
            self.library_widget.remove_folder_from_ui(rel_path)
            self.statusBar().showMessage(tr("status.delete_success"))
        except Exception as e:
            QMessageBox.critical(
                self,
                tr("library.confirm_delete_folder_title"),
                trf("library.delete_error", error=str(e)),
            )

    def apply_blur(self):
        """Increment blur request counter and apply graphics effect to the entire window"""
        self._blur_count += 1
        if self._blur_count == 1:
            if not self._blur_effect:
                self._blur_effect = QGraphicsBlurEffect()
                self._blur_effect.setBlurRadius(5)

            # Apply to the entire window (self) instead of centralWidget to include menu bar and status bar
            self.setGraphicsEffect(self._blur_effect)

    def remove_blur(self):
        """Decrement blur request counter and remove graphics effect if zero"""
        self._blur_count = max(0, self._blur_count - 1)
        if self._blur_count == 0:
            self.setGraphicsEffect(None)
            self._blur_effect = None

    def show_about(self):
        """Display the application information dialog, including versioning and credit details"""
        from about_dialog import AboutDialog

        # Apply blur effect
        self.apply_blur()

        dialog = AboutDialog(self)
        dialog.exec()

        # Remove blur effect
        self.remove_blur()

    def check_for_updates_auto(self):
        """Silently check for updates on startup"""
        if not self.auto_check_updates:
            return
        if getattr(self, "_update_check_thread", None) and self._update_check_thread.isRunning():
            return
        from update_dialog import UpdateCheckThread
        self._update_check_thread = UpdateCheckThread()
        self._update_check_thread.result_ready.connect(self._on_update_check_auto)
        self._update_check_thread.start()

    def _on_update_check_auto(self, result):
        """Handle auto-check result (silent - only show if update available)"""
        if result.update_available:
            self._show_update_dialog(result)

    def check_for_updates_manual(self):
        """Manual check for updates from menu"""
        if getattr(self, "_update_check_thread", None) and self._update_check_thread.isRunning():
            return
        from update_dialog import UpdateCheckThread
        self._update_check_thread = UpdateCheckThread()
        self._update_check_thread.result_ready.connect(self._on_update_check_manual)
        self._update_check_thread.start()
        self.statusBar().showMessage(tr("updater.checking"))

    def _on_update_check_manual(self, result):
        """Handle manual check result (show message even if up-to-date)"""
        if result.error:
            msg_box = QMessageBox(self)
            msg_box.setIcon(QMessageBox.Icon.Warning)
            msg_box.setWindowTitle(tr("error"))
            
            error_msg = trf("updater.check_error", error=result.error)
            manual_hint = tr("updater.manual_download_hint")
            
            msg_box.setText(f"{error_msg}<br><br>{manual_hint}")
            msg_box.setTextFormat(Qt.TextFormat.RichText)
            msg_box.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
            msg_box.exec()
        elif result.update_available:
            self._show_update_dialog(result)
        else:
            from updater import get_current_version
            QMessageBox.information(
                self,
                tr("info"),
                trf(
                    "updater.up_to_date",
                    version=result.remote_version or get_current_version(),
                ),
            )

    def _show_update_dialog(self, result):
        """Show the update dialog"""
        from update_dialog import UpdateDialog
        self.apply_blur()
        dialog = UpdateDialog(result, self)
        dialog.update_accepted.connect(self._on_update_restart)
        dialog.exec()
        self.remove_blur()

    def _on_update_restart(self):
        """Handle restart request from update dialog"""
        # Save current session before closing
        self.save_last_session()
        self.save_settings()
        # Close the application to let the update script take over
        QApplication.quit()

    def save_setting(self, section: str, key: str, value: str):
        """Update a specific configuration entry in 'settings.ini' without overwriting other existing sections"""
        config = configparser.ConfigParser()
        config.read(self.config_file, encoding="utf-8")

        if not value:
            if section in config and key in config[section]:
                del config[section][key]
                if not config[section]:
                    del config[section]
        else:
            if section not in config:
                config[section] = {}
            config[section][key] = value

        with open(self.config_file, "w", encoding="utf-8") as f:
            config.write(f)

    def closeEvent(self, event):
        """Perform cleanup operations upon application termination, including session saving and engine release"""
        # Immediately hide the window so the user experiences instant closure
        self.hide()

        # Stop UI timers immediately to avoid race conditions with freed resources
        if hasattr(self, "timer") and self.timer:
            self.timer.stop()
        if hasattr(self, "_micro_opacity_save_timer") and self._micro_opacity_save_timer:
            self._micro_opacity_save_timer.stop()
        if (
            hasattr(self, "player_widget")
            and hasattr(self.player_widget, "play_btn")
            and hasattr(self.player_widget.play_btn, "stop")
        ):
            self.player_widget.play_btn.stop()
        if getattr(self, "micro_player", None):
            if self.micro_player.isVisible():
                self.micro_x = self.micro_player.x()
                self.micro_y = self.micro_player.y()
            self.micro_player.stop()
            self.micro_player.force_close()
        if getattr(self, "micro_tray", None):
            self.micro_tray.hide()
            self.micro_tray.deleteLater()
            self.micro_tray = None
        app = QApplication.instance()
        if app is not None:
            app.setQuitOnLastWindowClosed(True)

        # Clean up background threads in library (e.g., CoverLoader, scanner)
        if hasattr(self, "library_widget") and hasattr(self.library_widget, "cleanup"):
            self.library_widget.cleanup()

        # Clean up file copy thread if active
        if hasattr(self, "copy_thread") and self.copy_thread and self.copy_thread.isRunning():
            try:
                self.copy_thread.quit()
                self.copy_thread.wait(300)
            except Exception:
                pass

        # Clean up update check thread if active
        if hasattr(self, "_update_check_thread") and self._update_check_thread:
            try:
                self._update_check_thread.result_ready.disconnect()
            except Exception:
                pass
            try:
                if self._update_check_thread.isRunning():
                    self._update_check_thread.quit()
                    self._update_check_thread.wait(200)
            except Exception:
                pass

        self.save_settings()

        # Check if the current audiobook is completed to skip automatic rewinding
        is_completed = False
        if self.playback_controller.current_audiobook_id:
            try:
                import sqlite3
                with sqlite3.connect(self.db_file) as connection:
                    cursor = connection.cursor()
                    cursor.execute(
                        "SELECT is_completed FROM audiobooks WHERE id = ?",
                        (self.playback_controller.current_audiobook_id,),
                    )
                    row = cursor.fetchone()
                    if row and row[0] == 1:
                        is_completed = True
            except Exception as e:
                print(f"Error checking is_completed in closeEvent: {e}")

        if self.auto_rewind and not is_completed:
            self.playback_controller.rewind(-30)

        if hasattr(self, "mpris_service") and self.mpris_service:
            self.mpris_service.sync_state()

        self.playback_controller.save_current_progress()
        self.save_last_session()
        
        # Close active listening session
        if hasattr(self, 'listening_tracker'):
            self.listening_tracker.end_session()
        
        self.taskbar_progress.clear()

        # Unregister global hotkeys
        if hasattr(self, "hotkey_manager"):
            self.hotkey_manager.unregister_all()

        if hasattr(self, "mpris_service") and self.mpris_service:
            self.mpris_service.unregister()

        if hasattr(self, "single_instance_manager") and self.single_instance_manager:
            self.single_instance_manager.cleanup()

        self.player.free()
        event.accept()
        if app is not None:
            app.quit()


from PyQt6.QtCore import QAbstractNativeEventFilter


class TaskbarEventFilter(QAbstractNativeEventFilter):
    """Custom event filter for intercepting Windows-native messages specifically for taskbar thumbnail button interactions"""

    def __init__(self, window):
        super().__init__()
        self.window = window

    def nativeEventFilter(self, eventType, message):
        """Monitor for native Windows messages, including WM_COMMAND and WM_POWERBROADCAST for sleep/wake recovery"""
        if eventType == b"windows_generic_MSG" and message:
            try:
                msg_ptr = int(message)
                if msg_ptr:
                    msg = wintypes.MSG.from_address(msg_ptr)

                    # Handle multimedia keys and other global hotkeys via HotKeyManager
                    if self.window.hotkey_manager.handle_native_event(msg):
                        return True, 0

                    # Handle single instance activation from subsequent launch attempts
                    show_msg_id = SingleInstanceManager.get_show_message_id()
                    if show_msg_id and msg.message == show_msg_id:
                        if getattr(self.window, "micro_interface", False):
                            self.window.toggle_micro_interface(False)
                        SingleInstanceManager.activate_window(self.window)
                        return True, 0

                    # Handle system resume from sleep to refresh taskbar progress state cache
                    if msg.message == 0x0218:  # WM_POWERBROADCAST
                        # PBT_APMRESUMEAUTOMATIC = 0x0012, PBT_APMRESUMESUSPEND = 0x0007
                        if msg.wParam in (0x0012, 0x0007):
                            if hasattr(self.window, "taskbar_progress"):
                                self.window.taskbar_progress.refresh_state()

                    if msg.message == 0x0111:  # WM_COMMAND
                        if (msg.wParam >> 16) & 0xFFFF == 0x1800:  # THBN_CLICKED
                            button_id = msg.wParam & 0xFFFF
                            if button_id == 0:
                                self.window.on_prev_clicked()
                                return True, 0
                            elif button_id == 1:
                                self.window.toggle_play()
                                return True, 0
                            elif button_id == 2:
                                self.window.on_next_clicked()
                                return True, 0
                            elif button_id == 3:
                                self.window.on_rewind_10_clicked()
                                return True, 0
                            elif button_id == 4:
                                self.window.on_forward_10_clicked()
                                return True, 0
            except Exception:
                # Silently fail on malformed Windows messages
                pass
        return False, 0


class SafeApplication(QApplication):
    """QApplication subclass that intercepts unhandled exceptions in Qt events and slots,
    logging them safely to crash.log instead of letting the application abruptly terminate."""

    def notify(self, receiver, event):
        try:
            return super().notify(receiver, event)
        except Exception:
            try:
                import traceback
                err_msg = traceback.format_exc()
                print("CRITICAL ERROR (Qt Event Exception):", err_msg, file=sys.stderr)
                _append_to_crash_log("Qt Event Exception", err_msg)
            except Exception:
                pass
            return False


def _append_to_crash_log(category: str, err_msg: str, max_size_bytes: int = 1024 * 1024) -> None:
    """Appends an error entry to data/crash.log with size-based log rotation."""
    import datetime
    try:
        log_dir = get_data_dir()
        log_file = log_dir / "crash.log"

        if log_file.exists() and log_file.stat().st_size > max_size_bytes:
            backup_file = log_dir / "crash.log.old"
            try:
                if backup_file.exists():
                    backup_file.unlink()
                log_file.rename(backup_file)
            except Exception:
                pass

        with open(log_file, "a", encoding="utf-8") as f:
            f.write(f"\n[{datetime.datetime.now().isoformat()}] {category}:\n")
            f.write(err_msg if err_msg.endswith("\n") else err_msg + "\n")
            f.write("=" * 80 + "\n")
    except Exception as log_err:
        print(f"Failed to write crash log: {log_err}", file=sys.stderr)
        try:
            import tempfile
            fallback_log = Path(tempfile.gettempdir()) / "SPAudiobookPlayer_crash.log"
            with open(fallback_log, "a", encoding="utf-8") as f:
                f.write(f"\n[{datetime.datetime.now().isoformat()}] {category}:\n")
                f.write(err_msg if err_msg.endswith("\n") else err_msg + "\n")
                f.write("=" * 80 + "\n")
        except Exception:
            pass


def _setup_crash_guards() -> Optional[object]:
    """Configures multi-layer crash handlers: faulthandler, thread hook, unraisable hook, Qt message handler."""
    import traceback
    import faulthandler
    from PyQt6.QtCore import qInstallMessageHandler, QtMsgType

    # 1. Native crash handler (SIGSEGV, SIGFPE, SIGABRT, Windows Access Violation)
    native_log_fp = None
    try:
        log_dir = get_data_dir()
        native_log = log_dir / "native_crash.log"
        if native_log.exists() and native_log.stat().st_size > 1024 * 1024:
            backup_native = log_dir / "native_crash.log.old"
            try:
                if backup_native.exists():
                    backup_native.unlink()
                native_log.rename(backup_native)
            except Exception:
                pass
        native_log_fp = open(native_log, "a", encoding="utf-8")
        faulthandler.enable(file=native_log_fp, all_threads=True)
    except Exception as fh_err:
        print(f"Failed to enable faulthandler: {fh_err}", file=sys.stderr)

    # 2. Main thread uncaught exceptions
    def log_uncaught_exception(exctype, value, tb):
        err_msg = "".join(traceback.format_exception(exctype, value, tb))
        print("CRITICAL ERROR (Uncaught Exception):", err_msg, file=sys.stderr)
        _append_to_crash_log("Uncaught Exception", err_msg)
        sys.__excepthook__(exctype, value, tb)

    sys.excepthook = log_uncaught_exception

    # 3. Background thread uncaught exceptions (Python 3.8+)
    def log_thread_exception(args):
        err_msg = "".join(traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback))
        thread_name = getattr(args.thread, "name", "unknown")
        print(f"CRITICAL ERROR (Thread Exception in '{thread_name}'):\n{err_msg}", file=sys.stderr)
        _append_to_crash_log(f"Thread Exception ({thread_name})", err_msg)

    threading.excepthook = log_thread_exception

    # 4. Unraisable exceptions (e.g., inside __del__ or garbage collection)
    def log_unraisable_exception(unraisable):
        err_msg = f"Message: {unraisable.err_msg}\nObject: {unraisable.object}\n"
        if unraisable.exc_type:
            err_msg += "".join(traceback.format_exception(unraisable.exc_type, unraisable.exc_value, unraisable.exc_traceback))
        print("CRITICAL ERROR (Unraisable Exception):\n", err_msg, file=sys.stderr)
        _append_to_crash_log("Unraisable Exception", err_msg)

    sys.unraisablehook = log_unraisable_exception

    # 5. Qt C++ message handler (captures QtCriticalMsg / QtFatalMsg)
    def qt_message_handler(mode, context, message):
        if mode in (QtMsgType.QtCriticalMsg, QtMsgType.QtFatalMsg):
            ctx_info = f"[{context.file}:{context.line}] " if context.file else ""
            full_msg = f"Qt {mode.name}: {ctx_info}{message}"
            print(full_msg, file=sys.stderr)
            _append_to_crash_log(f"Qt Message ({mode.name})", full_msg)

    try:
        qInstallMessageHandler(qt_message_handler)
    except Exception as q_err:
        print(f"Failed to install Qt message handler: {q_err}", file=sys.stderr)

    return native_log_fp


def main():
    """Application entry point: initializes the Qt application context, registers native event filters, and launches the main window"""
    import traceback

    migrate_legacy_settings()
    native_log_fp = _setup_crash_guards()

    try:
        print("Starting SPAudiobookPlayer...")
        app = SafeApplication(sys.argv)
        app.setWindowIcon(get_icon("app_icon"))
        if sys.platform.startswith("linux"):
            app.setApplicationName("SP Audiobook Player")
            app.setDesktopFileName("sp-audiobook-player")
        print("QApplication created.")

        single_instance = SingleInstanceManager("SPAudiobookPlayer")
        if single_instance.is_already_running():
            print("Another instance of SPAudiobookPlayer is already running. Exiting.")
            sys.exit(0)

        app.aboutToQuit.connect(single_instance.cleanup)

        app.setStyle("Fusion")
        # Load theme from settings
        config = configparser.ConfigParser()
        config_file = get_config_file()
        current_theme = "dark"
        accent_color = ""
        window_color = ""
        bg_dark_color = ""
        text_color = ""
        border_color = ""
        status_new_color = ""
        status_started_color = ""
        status_completed_color = ""
        cover_progress_color = ""
        if config_file.exists():
            config.read(config_file, encoding="utf-8")
            current_theme = config.get("Display", "theme", fallback="dark")
            accent_color = config.get("Appearance", "accent_color", fallback="")
            window_color = config.get("Appearance", "window_color", fallback="")
            bg_dark_color = config.get("Appearance", "bg_dark_color", fallback="")
            text_color = config.get("Appearance", "text_color", fallback="")
            border_color = config.get("Appearance", "border_color", fallback="")
            status_new_color = config.get("Appearance", "status_new_color", fallback="")
            status_started_color = config.get("Appearance", "status_started_color", fallback="")
            status_completed_color = config.get("Appearance", "status_completed_color", fallback="")
            cover_progress_color = config.get("Appearance", "cover_progress_color", fallback="")

        # Apply Stylesheet
        overrides = {}
        if accent_color:
            overrides["accent"] = accent_color
        if window_color:
            overrides["bg-main"] = window_color
        if bg_dark_color:
            overrides["bg-dark"] = bg_dark_color
        if text_color:
            overrides["text"] = text_color
        if border_color:
            overrides["border"] = border_color
        if status_new_color:
            overrides["status-error"] = status_new_color
        if status_started_color:
            overrides["status-warning"] = status_started_color
        if status_completed_color:
            overrides["status-ok"] = status_completed_color
        if cover_progress_color:
            overrides["theme-primary"] = cover_progress_color
        StyleManager.apply_style(app, theme=current_theme, overrides=overrides)

        print("Initializing Style Manager...")
        StyleManager.init(app)

        print("Initializing Main Window...")
        window = AudiobookPlayerWindow()
        window.single_instance_manager = single_instance
        single_instance.message_received.connect(
            lambda _msg: SingleInstanceManager.activate_window(window)
        )

        # Connect player instance to visualizer button
        if hasattr(window, "player_widget") and hasattr(window, "player"):
            if hasattr(window.player_widget, "play_btn"):
                window.player_widget.play_btn.set_player(window.player)

        # Register the native event filter for taskbar button interaction (Windows only)
        if sys.platform == "win32":
            event_filter = TaskbarEventFilter(window)
            app.installNativeEventFilter(event_filter)

        print("Showing window.")
        window.show()
        window.activateWindow()
        window.raise_()

        sys.exit(app.exec())
    except Exception as e:
        tb_str = traceback.format_exc()
        print("\n" + "=" * 50)
        print("CRITICAL STARTUP ERROR:")
        print("=" * 50)
        print(tb_str)
        print("=" * 50)
        _append_to_crash_log("Critical Startup Error", tb_str)

        if sys.stdin is not None and getattr(sys.stdin, "isatty", lambda: False)():
            try:
                input("\nPress Enter to exit...")
            except RuntimeError:
                pass
        else:
            err_text = f"SP Audiobook Player failed to start:\n\n{e}\n\nDetails were saved to crash.log."
            try:
                if QApplication.instance() is not None:
                    QMessageBox.critical(None, "SP Audiobook Player - Startup Error", err_text)
                elif sys.platform == "win32":
                    ctypes.windll.user32.MessageBoxW(0, err_text, "SP Audiobook Player - Startup Error", 0x10)
            except Exception:
                pass
        sys.exit(1)


if __name__ == "__main__":
    main()
