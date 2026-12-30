from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QGroupBox, QHBoxLayout, QLineEdit, QPushButton,
    QLabel, QFileDialog, QSizePolicy, QProgressBar, QMessageBox,
    QCheckBox, QComboBox, QTreeWidget, QTreeWidgetItem, QListWidget,
    QListWidgetItem, QStackedWidget, QWidget
)
from PyQt6.QtCore import pyqtSignal, Qt, QSize
from PyQt6.QtGui import QFont
import os
import configparser
from typing import Union, List, Optional, Tuple
from pathlib import Path
from translations import tr, trf, get_all_translation_languages
from utils import get_icon
from opus_dialog import OpusConversionDialog
from appearance_dialog import AppearanceSettingsWidget


class SettingsDialog(QDialog):
    """Dialogue for configuring application settings"""
    
    # Signals
    path_saved = pyqtSignal(str)                   # Library primary path was updated (backward-compat)
    paths_saved = pyqtSignal(list, list)           # (all_paths, excluded_paths)
    scan_requested = pyqtSignal(str, bool)         # Scan triggered for primary path (backward-compat)
    scan_paths_requested = pyqtSignal(list, list, bool) # Scan triggered: (all_paths, excluded_paths, force_rescan)
    data_reset_requested = pyqtSignal()            # Request to wipe all local database and covers
    opus_convert_requested = pyqtSignal()          # Request to open Opus conversion dialog
    auto_update_toggled = pyqtSignal(bool)         # Auto-update check toggled
    opus_workers_changed = pyqtSignal(int)         # Number of parallel encoding threads updated
    subtitle_target_lang_changed = pyqtSignal(str) # Target translation language updated
    subtitle_translation_provider_changed = pyqtSignal(str) # Translation provider updated
    accent_preview = pyqtSignal(str)
    accent_saved = pyqtSignal(str)
    appearance_preview = pyqtSignal(str, str, str, str, str, str, str, str, str, str, float)
    appearance_saved = pyqtSignal(str, str, str, str, str, str, str, str, str, str, float)
    closed = pyqtSignal()                          # Dialog closed
    
    def __init__(
        self,
        parent=None,
        current_path: Union[str, List[str]] = "",
        ffprobe_path=None,
        db_manager=None,
        auto_check: bool = True,
        opus_workers: int = 0,
        subtitle_target_lang: str = "en",
        subtitle_translation_provider: str = "google",
        excluded_paths: Optional[List[str]] = None,
        appearance_kwargs: Optional[dict] = None,
        initial_tab: int = 0,
        auto_close_scan: bool = True,
        ffmpeg_path=None,
    ):
        """Initialize unified settings dialog with current configuration values"""
        super().__init__(parent)
        self.setWindowTitle(tr("settings.title"))
        self.setMinimumSize(980, 750)
        
        # Parse current_path
        if isinstance(current_path, list):
            self.library_paths = [str(p).strip() for p in current_path if str(p).strip()]
        elif isinstance(current_path, str) and current_path.strip():
            self.library_paths = [p.strip() for p in current_path.split(";") if p.strip()]
        else:
            self.library_paths = []
            
        self.excluded_paths = [str(p).strip() for p in excluded_paths] if excluded_paths else []
        self._deleted_paths: List[str] = []
        
        self.current_path = self.library_paths[0] if self.library_paths else ""
        self.ffprobe_path = ffprobe_path
        self.ffmpeg_path = ffmpeg_path
        self.db_manager = db_manager
        self.auto_check = auto_check
        self.opus_workers = opus_workers
        self.subtitle_target_lang = subtitle_target_lang
        self.subtitle_translation_provider = subtitle_translation_provider
        self.appearance_kwargs = appearance_kwargs or {}
        self.initial_tab = initial_tab
        self._initial_auto_close_scan = auto_close_scan
        
        self.pathslist = None
        self.auto_update_checkbox = None
        self.init_ui()
    
    def init_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setSpacing(12)
        main_layout.setContentsMargins(12, 12, 12, 12)

        content_layout = QHBoxLayout()
        content_layout.setSpacing(14)

        # Left navigation sidebar
        self.nav_list = QListWidget()
        self.nav_list.setObjectName("settingsNavList")
        self.nav_list.setFixedWidth(205)
        self.nav_list.setIconSize(QSize(18, 18))
        self.nav_list.setSpacing(2)

        nav_items = [
            (tr("settings.tab_scan"), "scan"),
            (tr("settings.tab_tools"), "menu_settings"),
            (tr("settings.tab_subtitles"), "languages"),
            (tr("settings.tab_appearance"), "palette"),
        ]
        for label, icon_name in nav_items:
            item = QListWidgetItem(get_icon(icon_name), label)
            item.setData(Qt.ItemDataRole.UserRole, icon_name)
            self.nav_list.addItem(item)

        content_layout.addWidget(self.nav_list)

        # Right stacked pages
        self.stack = QStackedWidget()
        self.stack.setObjectName("settingsStack")
        content_layout.addWidget(self.stack, 1)

        # --- Page 0: Scan Settings ---
        scan_page = QWidget()
        scan_page_layout = QVBoxLayout(scan_page)
        scan_page_layout.setContentsMargins(0, 0, 0, 0)
        scan_page_layout.setSpacing(14)

        # Library Path Configuration (Multi-Source List)
        path_group = QGroupBox(tr("settings.library_path_group"))
        path_group.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)
        path_layout = QVBoxLayout(path_group)
        
        self.pathslist = QTreeWidget()
        self.pathslist.setObjectName("pathsList")
        self.pathslist.setHeaderHidden(True)
        self.pathslist.setIndentation(0)
        self.pathslist.setMinimumHeight(110)
        self.pathslist.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.pathslist.itemChanged.connect(self.on_path_checked)
        path_layout.addWidget(self.pathslist, 1)

        buttons_layout = QHBoxLayout()
        self.add_path_btn = QPushButton(tr("settings.add_path"))
        self.add_path_btn.setObjectName("addPathBtn")
        self.add_path_btn.setIcon(get_icon("add"))
        self.add_path_btn.clicked.connect(self.add_path)
        buttons_layout.addWidget(self.add_path_btn)

        self.edit_path_btn = QPushButton(tr("settings.edit_path"))
        self.edit_path_btn.setObjectName("editPathBtn")
        self.edit_path_btn.setIcon(get_icon("edit"))
        self.edit_path_btn.clicked.connect(self.edit_path)
        buttons_layout.addWidget(self.edit_path_btn)

        self.remove_path_btn = QPushButton(tr("settings.remove_path"))
        self.remove_path_btn.setObjectName("removePathBtn")
        self.remove_path_btn.setIcon(get_icon("delete"))
        self.remove_path_btn.clicked.connect(self.remove_path)
        buttons_layout.addWidget(self.remove_path_btn)

        path_layout.addLayout(buttons_layout)
        scan_page_layout.addWidget(path_group, 1)

        # Populate paths list
        self.pathslist.blockSignals(True)
        for p in self.library_paths:
            item = QTreeWidgetItem([p])
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            norm_excluded = {os.path.normcase(os.path.normpath(ep)) for ep in self.excluded_paths}
            if os.path.normcase(os.path.normpath(p)) in norm_excluded:
                item.setCheckState(0, Qt.CheckState.Unchecked)
                font = item.font(0)
                font.setStrikeOut(True)
                item.setFont(0, font)
            else:
                item.setCheckState(0, Qt.CheckState.Checked)
            self.pathslist.addTopLevelItem(item)
            self._validate_path(item)
        if self.pathslist.topLevelItemCount() > 0:
            self.pathslist.setCurrentItem(self.pathslist.topLevelItem(0))
        self.pathslist.blockSignals(False)

        # Library Scan Group
        scan_group = QGroupBox(tr("settings.scan_group"))
        scan_layout = QVBoxLayout(scan_group)
        
        self.force_rescan_checkbox = QCheckBox(tr("settings.force_rescan"))
        self.force_rescan_checkbox.setObjectName("forceRescanCheckbox")
        scan_layout.addWidget(self.force_rescan_checkbox)

        self.auto_close_scan_checkbox = QCheckBox()
        self.auto_close_scan_checkbox.setObjectName("autoCloseScanCheckbox")
        self.auto_close_scan_checkbox.setChecked(self._initial_auto_close_scan)
        self.update_texts()
        scan_layout.addWidget(self.auto_close_scan_checkbox)

        self.rescan_btn = QPushButton(tr("settings.scan_button"))
        self.rescan_btn.setObjectName("scanBtn")
        self.rescan_btn.setIcon(get_icon("scan"))
        self.rescan_btn.clicked.connect(self.on_scan_requested)
        scan_layout.addWidget(self.rescan_btn)
        
        scan_info = QLabel(tr("settings.scan_info"))
        scan_info.setWordWrap(True)
        scan_layout.addWidget(scan_info)
        
        scan_page_layout.addWidget(scan_group, 0)
        self.stack.addWidget(scan_page)

        # --- Page 1: Tools ---
        tools_page = QWidget()
        tools_page_layout = QVBoxLayout(tools_page)
        tools_page_layout.setContentsMargins(0, 0, 0, 0)
        tools_page_layout.setSpacing(14)

        # Utilities and Tools
        tools_group = QGroupBox(tr("settings.tools_group"))
        tools_layout = QVBoxLayout(tools_group)
        
        self.reset_btn = QPushButton(tr("settings.reset_data_btn"))
        self.reset_btn.setObjectName("resetBtn")
        self.reset_btn.setIcon(get_icon("delete"))
        self.reset_btn.clicked.connect(self.on_reset_data)
        tools_layout.addWidget(self.reset_btn)
        
        reset_info = QLabel(tr("settings.reset_data_info"))
        reset_info.setWordWrap(True)
        reset_info.setObjectName("infoLabelSmall")
        tools_layout.addWidget(reset_info)
        
        tools_layout.addSpacing(10)
        
        self.auto_update_checkbox = QCheckBox(tr("settings.auto_update_label"))
        self.auto_update_checkbox.setObjectName("autoUpdateCheckbox")
        self.auto_update_checkbox.setChecked(self.auto_check)
        tools_layout.addWidget(self.auto_update_checkbox)
        
        auto_update_info = QLabel(tr("settings.auto_update_info"))
        auto_update_info.setWordWrap(True)
        auto_update_info.setObjectName("infoLabelSmall")
        tools_layout.addWidget(auto_update_info)
        
        tools_page_layout.addWidget(tools_group)

        # Opus Conversion Group
        opus_group = QGroupBox(tr("settings.opus_group"))
        opus_layout = QVBoxLayout(opus_group)
        
        opus_btn = QPushButton(tr("opus_converter.settings_btn"))
        opus_btn.clicked.connect(self.on_convert_opus)
        opus_layout.addWidget(opus_btn)
        
        opus_info = QLabel(tr("opus_converter.settings_info"))
        opus_info.setWordWrap(True)
        opus_info.setObjectName("infoLabelSmall")
        opus_layout.addWidget(opus_info)
        
        workers_layout = QHBoxLayout()
        self.workers_lbl = QLabel(tr("settings.opus_workers_label"))
        
        preset_values = [0, 1, 2, 4, 6, 8, 10, 12, 16, 20, 32]
        if self.opus_workers not in preset_values:
            preset_values.append(self.opus_workers)
            preset_values.sort()
            
        self.workers_combo = QComboBox()
        for val in preset_values:
            if val == 0:
                self.workers_combo.addItem(tr("settings.opus_workers_auto"), 0)
            else:
                self.workers_combo.addItem(str(val), val)
                
        self.workers_combo.setCurrentIndex(self.workers_combo.findData(self.opus_workers))
        self.workers_combo.setToolTip(tr("settings.opus_workers_tooltip"))
        
        workers_layout.addWidget(self.workers_lbl)
        workers_layout.addWidget(self.workers_combo)
        workers_layout.addStretch()
        opus_layout.addLayout(workers_layout)
        
        tools_page_layout.addWidget(opus_group)
        tools_page_layout.addStretch()
        self.stack.addWidget(tools_page)

        # --- Page 2: Subtitle Settings ---
        subtitles_page = QWidget()
        subtitles_page_layout = QVBoxLayout(subtitles_page)
        subtitles_page_layout.setContentsMargins(0, 0, 0, 0)
        subtitles_page_layout.setSpacing(14)

        translation_group = QGroupBox(tr("settings.translation_group"))
        translation_layout = QVBoxLayout(translation_group)

        lang_layout = QHBoxLayout()
        self.lang_lbl = QLabel(tr("settings.translation_lang_label"))
        
        self.lang_combo = QComboBox()
        for code, name in get_all_translation_languages():
            self.lang_combo.addItem(name, code)
        self.lang_combo.setCurrentIndex(self.lang_combo.findData(self.subtitle_target_lang))
        
        lang_layout.addWidget(self.lang_lbl)
        lang_layout.addWidget(self.lang_combo)
        lang_layout.addStretch()
        translation_layout.addLayout(lang_layout)

        provider_layout = QHBoxLayout()
        self.provider_lbl = QLabel(tr("settings.translation_provider_label"))
        
        self.provider_combo = QComboBox()
        self.provider_combo.addItem("Google", "google")
        self.provider_combo.addItem("Free Dictionary", "freedict")
        self.provider_combo.setCurrentIndex(self.provider_combo.findData(self.subtitle_translation_provider))
        self.provider_combo.setToolTip(tr("settings.translation_provider_tooltip"))
        
        provider_layout.addWidget(self.provider_lbl)
        provider_layout.addWidget(self.provider_combo)
        provider_layout.addStretch()
        translation_layout.addLayout(provider_layout)

        subtitles_page_layout.addWidget(translation_group)
        subtitles_page_layout.addStretch()
        self.stack.addWidget(subtitles_page)

        # --- Page 3: Appearance Settings ---
        appearance_page = QWidget()
        appearance_page_layout = QVBoxLayout(appearance_page)
        appearance_page_layout.setContentsMargins(0, 0, 0, 0)
        self.appearance_widget = AppearanceSettingsWidget(
            parent=self,
            embedded=True,
            **self.appearance_kwargs,
        )
        self.appearance_widget.accent_preview.connect(self.accent_preview)
        self.appearance_widget.accent_saved.connect(self.accent_saved)
        self.appearance_widget.appearance_preview.connect(self.appearance_preview)
        self.appearance_widget.appearance_saved.connect(self.appearance_saved)
        appearance_page_layout.addWidget(self.appearance_widget)
        self.stack.addWidget(appearance_page)

        # Sync navigation selection
        self.nav_list.currentRowChanged.connect(self._on_tab_changed)
        tab_index = max(0, min(self.initial_tab, self.nav_list.count() - 1))

        main_layout.addLayout(content_layout, 1)

        # Bottom Actions (Stretch, then Default [Appearance only] / Cancel / Save)
        actions_layout = QHBoxLayout()
        actions_layout.setSpacing(10)
        actions_layout.addStretch()

        self.default_btn = QPushButton(tr("appearance.default_btn"))
        self.default_btn.setObjectName("defaultColorBtn")
        self.default_btn.setMinimumHeight(34)
        self.default_btn.setMinimumWidth(140)
        self.default_btn.clicked.connect(self.appearance_widget.reset_to_default)
        self.appearance_widget.default_btn = self.default_btn
        actions_layout.addWidget(self.default_btn)

        self.cancel_button = QPushButton(tr("appearance.cancel_btn"))
        self.cancel_button.setObjectName("cancelBtn")
        self.cancel_button.setIcon(get_icon("cancel") or get_icon("close"))
        self.cancel_button.setMinimumHeight(34)
        self.cancel_button.setMinimumWidth(140)
        self.cancel_button.clicked.connect(self.reject)
        actions_layout.addWidget(self.cancel_button)

        self.save_button = QPushButton(tr("settings.save"))
        self.save_button.setObjectName("saveBtn")
        self.save_button.setIcon(get_icon("save"))
        self.save_button.setMinimumHeight(34)
        self.save_button.setMinimumWidth(140)
        self.save_button.clicked.connect(self.on_save)
        actions_layout.addWidget(self.save_button)

        main_layout.addLayout(actions_layout)

        self.nav_list.setCurrentRow(tab_index)
        self._on_tab_changed(tab_index)

    def _on_tab_changed(self, index: int):
        """Switch active settings page and show Default button only on the Appearance tab"""
        self.stack.setCurrentIndex(index)
        if hasattr(self, "default_btn") and self.default_btn:
            self.default_btn.setVisible(index == 3)

    def _validate_path(self, item: QTreeWidgetItem):
        """Check if path exists on disk and assign corresponding icon and tooltip"""
        path = item.text(0)
        if os.path.exists(path):
            item.setIcon(0, get_icon("check"))
            item.setToolTip(0, trf("settings.path_valid", path=path))
        else:
            item.setIcon(0, get_icon("fail"))
            item.setToolTip(0, trf("settings.path_invalid", path=path))

    def on_path_checked(self, item: QTreeWidgetItem, column: int):
        """Update font strikeout when path active state changes"""
        font = item.font(0)
        is_unchecked = (item.checkState(0) == Qt.CheckState.Unchecked)
        font.setStrikeOut(is_unchecked)
        item.setFont(0, font)

    def add_path(self):
        """Open directory chooser and add a new path to the list"""
        directory = QFileDialog.getExistingDirectory(self, tr("settings.choose_directory"))
        if directory:
            norm = os.path.normpath(directory)
            for i in range(self.pathslist.topLevelItemCount()):
                if os.path.normpath(self.pathslist.topLevelItem(i).text(0)) == norm:
                    return
            item = QTreeWidgetItem([norm])
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(0, Qt.CheckState.Checked)
            self.pathslist.addTopLevelItem(item)
            self._validate_path(item)
            self.pathslist.setCurrentItem(item)
            if hasattr(self, "_deleted_paths") and norm in self._deleted_paths:
                self._deleted_paths.remove(norm)

    def edit_path(self):
        """Edit currently selected path"""
        current = self.pathslist.currentItem()
        if not current:
            return
        old_path = current.text(0)
        directory = QFileDialog.getExistingDirectory(self, tr("settings.choose_directory"), old_path)
        if directory:
            norm = os.path.normpath(directory)
            norm_old = os.path.normpath(old_path)
            if norm != norm_old:
                for i in range(self.pathslist.topLevelItemCount()):
                    if os.path.normpath(self.pathslist.topLevelItem(i).text(0)) == norm:
                        return
                if not hasattr(self, "_relocated_paths"):
                    self._relocated_paths = []
                self._relocated_paths.append((norm_old, norm))
                if hasattr(self, "_deleted_paths") and norm in self._deleted_paths:
                    self._deleted_paths.remove(norm)
                current.setText(0, norm)
                self._validate_path(current)

    def remove_path(self):
        """Prompt and remove selected path from list"""
        current = self.pathslist.currentItem()
        if not current:
            return
        reply = QMessageBox.question(
            self,
            tr("settings.confirm"),
            tr("settings.remove_path_confirm"),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )
        if reply == QMessageBox.StandardButton.Yes:
            path_to_remove = current.text(0)
            norm = os.path.normpath(path_to_remove)
            if not hasattr(self, "_deleted_paths"):
                self._deleted_paths = []
            if norm not in self._deleted_paths:
                self._deleted_paths.append(norm)
            index = self.pathslist.indexOfTopLevelItem(current)
            self.pathslist.takeTopLevelItem(index)

    def _collect_paths_from_ui(self) -> Tuple[List[str], List[str], str]:
        """Collect all paths, excluded paths, and primary path from the tree widget"""
        all_paths = []
        excluded_paths = []
        for i in range(self.pathslist.topLevelItemCount()):
            item = self.pathslist.topLevelItem(i)
            p = item.text(0)
            all_paths.append(p)
            if item.checkState(0) == Qt.CheckState.Unchecked:
                excluded_paths.append(p)
        active_paths = [p for p in all_paths if p not in excluded_paths]
        primary_path = active_paths[0] if active_paths else (all_paths[0] if all_paths else "")
        if hasattr(self, "_relocated_paths") and self._relocated_paths and self.db_manager:
            for old_p, new_p in self._relocated_paths:
                if hasattr(self.db_manager, "relocate_root"):
                    self.db_manager.relocate_root(old_p, new_p)
            self._relocated_paths.clear()
        if hasattr(self, "_deleted_paths") and self._deleted_paths and self.db_manager:
            for p in self._deleted_paths:
                if hasattr(self.db_manager, "delete_audiobooks_by_root"):
                    self.db_manager.delete_audiobooks_by_root(p)
            self._deleted_paths.clear()
        return all_paths, excluded_paths, primary_path

    def get_path(self) -> str:
        """Return primary active library path"""
        _, _, primary_path = self._collect_paths_from_ui()
        return primary_path

    def browse_directory(self):
        """Backward-compatible directory browser triggering add_path"""
        self.add_path()

    def on_save(self):
        """Emit save signals with updated paths, configurations, and appearance settings, then accept dialog"""
        all_paths, excluded_paths, primary_path = self._collect_paths_from_ui()
        self.paths_saved.emit(all_paths, excluded_paths)
        if primary_path:
            self.path_saved.emit(primary_path)
            
        # Emit auto-update toggled signal
        self.auto_update_toggled.emit(self.auto_update_checkbox.isChecked())
        
        # Emit opus workers changed signal
        self.opus_workers_changed.emit(self.workers_combo.currentData())

        # Emit target language and translation provider signals
        self.subtitle_target_lang_changed.emit(self.lang_combo.currentData())
        self.subtitle_translation_provider_changed.emit(self.provider_combo.currentData())

        # Emit appearance saved signals
        if hasattr(self, "appearance_widget") and self.appearance_widget:
            self.appearance_widget.save_changes()
        
        self.accept()

    def reject(self):
        """Revert any live-previewed appearance changes and close dialog"""
        if hasattr(self, "appearance_widget") and self.appearance_widget:
            self.appearance_widget.revert_changes()
        super().reject()

    def get_info_settings(self) -> dict:
        return self.appearance_widget.get_info_settings()

    def get_interface_settings(self) -> dict:
        return self.appearance_widget.get_interface_settings()

    def get_grid_settings(self) -> dict:
        return self.appearance_widget.get_grid_settings()

    def get_buttons_settings(self) -> dict:
        return self.appearance_widget.get_buttons_settings()

    def reload_icons(self):
        """Refresh dialog icons when icon color or thickness changes"""
        if hasattr(self, "nav_list"):
            for i in range(self.nav_list.count()):
                item = self.nav_list.item(i)
                icon_name = item.data(Qt.ItemDataRole.UserRole)
                if icon_name:
                    item.setIcon(get_icon(icon_name))
        if hasattr(self, "add_path_btn"):
            self.add_path_btn.setIcon(get_icon("add"))
        if hasattr(self, "edit_path_btn"):
            self.edit_path_btn.setIcon(get_icon("edit"))
        if hasattr(self, "remove_path_btn"):
            self.remove_path_btn.setIcon(get_icon("delete"))
        if hasattr(self, "rescan_btn"):
            self.rescan_btn.setIcon(get_icon("scan"))
        if hasattr(self, "reset_btn"):
            self.reset_btn.setIcon(get_icon("delete"))
        if hasattr(self, "cancel_button"):
            self.cancel_button.setIcon(get_icon("cancel") or get_icon("close"))
        if hasattr(self, "save_button"):
            self.save_button.setIcon(get_icon("save"))

    def update_texts(self) -> None:
        """Refresh the scan window preference label."""
        self.auto_close_scan_checkbox.setText(tr("settings.auto_close_scan"))

    def on_scan_requested(self):
        """Emit scan requested signal with the active paths"""
        all_paths, excluded_paths, primary_path = self._collect_paths_from_ui()
        active_paths = [p for p in all_paths if p not in excluded_paths]
        if not active_paths:
            QMessageBox.warning(self, tr("settings.title"), tr("settings.specify_path"))
            return
        force = self.force_rescan_checkbox.isChecked()
        self.scan_paths_requested.emit(all_paths, excluded_paths, force)
        self.scan_requested.emit(primary_path, force)

    def on_convert_opus(self):
        """Open Opus conversion dialog"""
        from utils import get_ffmpeg_binary

        self.apply_blur()
        ffprobe_cfg = str(self.ffprobe_path) if self.ffprobe_path else None
        resolved_ffprobe = get_ffmpeg_binary("ffprobe", configured_path=ffprobe_cfg)
        ffmpeg_cfg = str(self.ffmpeg_path) if self.ffmpeg_path else None
        if not ffmpeg_cfg and ffprobe_cfg:
            ffmpeg_name = "ffmpeg.exe" if sys.platform == "win32" else "ffmpeg"
            ffmpeg_cfg = str(Path(ffprobe_cfg).with_name(ffmpeg_name))
        resolved_ffmpeg = get_ffmpeg_binary("ffmpeg", configured_path=ffmpeg_cfg)
        dialog = OpusConversionDialog(
            parent=self,
            library_path=self.current_path,
            ffmpeg_path=str(resolved_ffmpeg) if resolved_ffmpeg else 'ffmpeg',
            ffprobe_path=str(resolved_ffprobe) if resolved_ffprobe else 'ffprobe',
            max_workers=self.workers_combo.currentData()
        )
        # Connect file conversion signal to database update
        if self.db_manager:
            dialog.file_converted.connect(
                lambda old, new, br: self.db_manager.update_file_extension(old, new, br)
            )
        dialog.conversion_complete.connect(lambda: self.opus_convert_requested.emit())
        dialog.exec()
        self.remove_blur()

    def _on_opus_file_converted(self, old_path: str, new_path: str):
        """Forward individual file conversion to whoever is listening"""
        pass

    def on_reset_data(self):
        """Handle library data reset with user confirmation"""
        self.apply_blur()
        reply = QMessageBox.question(
            self,
            tr("settings.reset_confirm_title"),
            tr("settings.reset_confirm_msg"),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )
        self.remove_blur()
        
        if reply == QMessageBox.StandardButton.Yes:
            self.data_reset_requested.emit()

    def apply_blur(self):
        """Proxy blur request to parent window if supported"""
        if self.parent() and hasattr(self.parent(), 'apply_blur'):
            self.parent().apply_blur()

    def remove_blur(self):
        """Proxy blur remove request to parent window if supported"""
        if self.parent() and hasattr(self.parent(), 'remove_blur'):
            self.parent().remove_blur()
