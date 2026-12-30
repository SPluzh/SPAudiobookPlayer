"""
Update dialog for SP Audiobook Player.
Shows available update info, download progress, and handles the update flow.
"""
import sys
from pathlib import Path
from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QProgressBar, QFrame, QApplication, QTextEdit
)
from PyQt6.QtCore import Qt, QThread, pyqtSignal, QSize, QUrl
from PyQt6.QtGui import QFont, QDesktopServices

from translations import tr, trf
from updater import (
    check_for_update, UpdateDownloader, apply_update,
    get_app_root, get_current_version, format_size,
    can_auto_update, get_update_staging_dir, GITHUB_RELEASES_URL,
    UpdateCheckResult
)

_ORPHAN_DOWNLOAD_THREADS = []


class UpdateCheckThread(QThread):
    """Background thread for checking updates"""
    result_ready = pyqtSignal(object)  # UpdateCheckResult
    
    def run(self):
        result = check_for_update()
        self.result_ready.emit(result)


class UpdateDownloadThread(QThread):
    """Background thread for downloading updates"""
    progress = pyqtSignal(float, str)  # percent, status_text
    finished = pyqtSignal(bool, str)   # success, zip_path or error
    
    def __init__(self, url: str, target_path: Path):
        super().__init__()
        self.url = url
        self.target_path = target_path
        self.downloader = None
    
    def run(self):
        def on_progress(percent, downloaded, total, speed, eta):
            speed_str = f"{speed / (1024 * 1024):.1f} MB/s"
            eta_min = int(eta // 60)
            eta_sec = int(eta % 60)
            eta_str = f"{eta_min}m {eta_sec}s" if eta_min > 0 else f"{eta_sec}s"
            status = f"{format_size(downloaded)} / {format_size(total)} ({speed_str}, ETA: {eta_str})"
            self.progress.emit(percent, status)
        
        self.downloader = UpdateDownloader(
            self.url, self.target_path,
            progress_callback=on_progress
        )
        
        success = self.downloader.download()
        if success:
            self.finished.emit(True, str(self.target_path))
        else:
            self.finished.emit(False, tr("updater.download_error"))
    
    def cancel(self):
        if self.downloader:
            self.downloader.cancel()


class UpdateDialog(QDialog):
    """Dialog for showing update availability and handling download/install"""
    
    update_accepted = pyqtSignal()  # Signal to restart the app
    
    def __init__(self, update_info: UpdateCheckResult, parent=None):
        super().__init__(parent)
        self.update_info = update_info
        self.download_thread = None
        
        self.setWindowTitle(tr("updater.title"))
        self.setMinimumWidth(500)
        self.setMinimumHeight(350)
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowType.WindowContextHelpButtonHint)
        
        self.setup_ui()
    
    def setup_ui(self):
        layout = QVBoxLayout(self)    
        
        # Current version info
        current_ver = get_current_version()
        version_info = QLabel(trf("updater.version_info", 
                                   current=current_ver, 
                                   new=self.update_info.remote_version))
        version_info.setObjectName("updateVersionInfo")
        layout.addWidget(version_info)
        
        # Separator
        line = QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        line.setObjectName("updateSeparator")
        layout.addWidget(line)
        
        # Release notes
        if self.update_info.release_notes:            
            self.notes_text = QTextEdit()
            self.notes_text.setObjectName("updateNotes")
            self.notes_text.setReadOnly(True)
            self.notes_text.setMarkdown(self.update_info.release_notes)
            layout.addWidget(self.notes_text, 1)
        
        # Download size
        if self.update_info.download_size > 0:
            size_label = QLabel(trf("updater.download_size", 
                                     size=format_size(self.update_info.download_size)))
            layout.addWidget(size_label)

        self.can_write = can_auto_update()
        if not self.can_write:
            msg_key = (
                "updater.no_write_permission"
                if sys.platform == "win32"
                else "updater.linux_manual_update"
            )
            perm_label = QLabel(tr(msg_key))
            perm_label.setObjectName("updatePermissionWarning")
            perm_label.setWordWrap(True)
            layout.addWidget(perm_label)
        
        # Progress section (hidden initially)
        self.progress_frame = QFrame()
        progress_layout = QVBoxLayout(self.progress_frame)
        progress_layout.setContentsMargins(0, 0, 0, 0)
        
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        progress_layout.addWidget(self.progress_bar)
        
        self.progress_label = QLabel("")
        self.progress_label.setObjectName("updateProgressLabel")
        progress_layout.addWidget(self.progress_label)
        
        self.progress_frame.hide()
        layout.addWidget(self.progress_frame)
        
        # Spacer
        if not self.update_info.release_notes:
            layout.addStretch()
        
        # Buttons
        btn_layout = QHBoxLayout()
        btn_layout.addStretch()
        
        self.skip_btn = QPushButton(tr("updater.skip"))
        self.skip_btn.clicked.connect(self.reject)
        if self.can_write:
            self.skip_btn.hide()  # Hidden initially to remove the "Later" option
        else:
            self.skip_btn.setText(tr("updater.close"))
        btn_layout.addWidget(self.skip_btn)
        
        if self.can_write:
            self.update_btn = QPushButton(tr("updater.update_now"))
            self.update_btn.clicked.connect(self.start_download)
        else:
            self.update_btn = QPushButton(tr("updater.download_github"))
            self.update_btn.clicked.connect(self.open_github_releases)
        self.update_btn.setDefault(True)
        self.update_btn.setObjectName("updateButton")
        btn_layout.addWidget(self.update_btn)
        
        layout.addLayout(btn_layout)

    def open_github_releases(self):
        """Open the GitHub releases page in the default browser."""
        QDesktopServices.openUrl(QUrl(GITHUB_RELEASES_URL))
        self.accept()
    
    def start_download(self):
        """Start downloading the update"""
        if self.download_thread and self.download_thread.isRunning():
            return
        self.update_btn.setEnabled(False)
        self.update_btn.setText(tr("updater.downloading"))
        self.skip_btn.setText(tr("updater.cancel"))
        self.skip_btn.clicked.disconnect()
        self.skip_btn.clicked.connect(self.cancel_download)
        self.skip_btn.show()
        
        self.progress_frame.show()
        self.progress_label.setText(tr("updater.starting_download"))
        
        # Download to writable data/_update staging directory
        zip_path = get_update_staging_dir() / "_update_download.zip"
        
        self.download_thread = UpdateDownloadThread(
            self.update_info.download_url, zip_path
        )
        self.download_thread.progress.connect(self.on_download_progress)
        self.download_thread.finished.connect(self.on_download_finished)
        self.download_thread.start()
    
    def _stop_download_thread(self):
        """Cancel and safely detach/wait for the active download thread."""
        thread = self.download_thread
        if not thread:
            return
        if thread.isRunning():
            thread.cancel()
            try:
                thread.progress.disconnect()
            except TypeError:
                pass
            try:
                thread.finished.disconnect()
            except TypeError:
                pass
            if not thread.wait(2000):
                thread.setParent(None)
                _ORPHAN_DOWNLOAD_THREADS.append(thread)
                thread.finished.connect(
                    lambda *_, t=thread: _ORPHAN_DOWNLOAD_THREADS.remove(t)
                    if t in _ORPHAN_DOWNLOAD_THREADS
                    else None
                )
        self.download_thread = None

    def cancel_download(self):
        """Cancel the ongoing download"""
        self._stop_download_thread()
        self.reject()
    
    def on_download_progress(self, percent: float, status: str):
        """Update progress bar and label"""
        self.progress_bar.setValue(int(percent))
        self.progress_label.setText(status)
    
    def on_download_finished(self, success: bool, result: str):
        """Handle download completion"""
        if not success:
            self.progress_label.setText(trf("updater.error", error=result))
            self.update_btn.setEnabled(True)
            self.update_btn.setText(tr("updater.retry"))
            self.skip_btn.setText(tr("updater.close"))
            self.skip_btn.clicked.disconnect()
            self.skip_btn.clicked.connect(self.reject)
            self.skip_btn.show()
            return
        
        # Download succeeded, now apply update
        self.progress_label.setText(tr("updater.extracting"))
        self.progress_bar.setRange(0, 0)  # Indeterminate mode
        
        zip_path = Path(result)
        
        def on_apply_progress(status=""):
            pass
        
        success = apply_update(
            zip_path,
            progress_callback=on_apply_progress,
            expected_sha256=getattr(self.update_info, "expected_sha256", None),
        )
        
        if success:
            self.progress_label.setText(tr("updater.restart_required"))
            self.progress_bar.setRange(0, 100)
            self.progress_bar.setValue(100)
            
            self.skip_btn.hide()
            self.update_btn.setEnabled(True)
            self.update_btn.setText(tr("updater.restart_now"))
            self.update_btn.clicked.disconnect()
            self.update_btn.clicked.connect(self.restart_app)
        else:
            self.progress_label.setText(tr("updater.apply_error"))
            self.progress_bar.setRange(0, 100)
            self.progress_bar.setValue(0)
            self.skip_btn.setText(tr("updater.close"))
            self.skip_btn.clicked.disconnect()
            self.skip_btn.clicked.connect(self.reject)
            self.skip_btn.show()
    
    def restart_app(self):
        """Close the app to let the update script take over"""
        self.update_accepted.emit()
        # The main window will handle closing the app
        self.accept()
    
    def reject(self):
        """Handle dialog rejection (cancel download if active)"""
        self._stop_download_thread()
        super().reject()

    def closeEvent(self, event):
        """Ensure active download thread is cancelled/detached before closing."""
        self._stop_download_thread()
        super().closeEvent(event)
