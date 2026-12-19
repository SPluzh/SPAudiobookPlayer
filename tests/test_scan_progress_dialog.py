import os
import sys
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from PyQt6.QtCore import QCoreApplication, QEvent
from PyQt6.QtWidgets import QApplication, QDialog, QMainWindow

from library import ScannerThread, ScanProgressDialog
from scanner import AudiobookScanner
from styles import StyleManager
from translations import get_language, set_language, tr


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        app = QApplication([])
    yield app


@pytest.fixture
def scan_dialog(qapp, monkeypatch):
    # Keep Qt's cached theme widgets tied to the application that created them.
    monkeypatch.setattr(StyleManager, "_proxy_widgets", {})
    monkeypatch.setattr(StyleManager, "_property_cache", {})
    original_language = get_language()
    set_language("en")
    dialog = ScanProgressDialog()
    dialog.show()
    qapp.processEvents()
    yield dialog
    dialog.close()
    set_language(original_language)


def test_scan_log_expands_and_keeps_hidden_output(scan_dialog):
    dialog = scan_dialog
    collapsed_size = dialog.size()
    assert collapsed_size.width() == 700
    assert dialog.console.isHidden()
    assert dialog.close_btn.isHidden()
    assert dialog.log_btn.text() == "Show log"

    dialog.append_log("15% | [15/100] Book title")
    assert dialog.status_label.text() == "Processing audiobooks"
    assert dialog.progress_bar.text() == "15% (15/100)"

    dialog.log_btn.click()
    QApplication.processEvents()
    assert (dialog.width(), dialog.height()) == (700, 500)
    assert dialog.console.height() > collapsed_size.height()
    assert dialog.console.isVisible()
    assert "Book title" in dialog.console.toPlainText()
    assert dialog.log_btn.text() == "Hide log"

    set_language("ru")
    dialog.update_texts()
    assert dialog.status_label.text() == "Обработка аудиокниг"
    assert dialog.log_btn.text() == "Скрыть журнал"

    dialog.log_btn.click()
    QApplication.processEvents()
    assert dialog.console.isHidden()
    assert dialog.size() == collapsed_size


@pytest.mark.parametrize("outcome", ["empty", "exception", "missing_directory"])
def test_scan_dialog_closes_only_after_success(scan_dialog, monkeypatch, tmp_path, outcome):
    dialog = scan_dialog
    resume_scan = Event()
    results = []
    dialog.finished.connect(results.append)

    config = tmp_path / "settings.ini"
    config.write_text(f"[Paths]\ndatabase={tmp_path / 'test.db'}\n", encoding="utf-8")
    original_scan = AudiobookScanner.scan_directory

    def scan_directory(self, *args, **kwargs):
        resume_scan.wait(timeout=5)
        if outcome == "exception":
            raise RuntimeError("simulated scan error")
        return original_scan(self, *args, **kwargs)

    monkeypatch.setattr(AudiobookScanner, "scan_directory", scan_directory)
    monkeypatch.setattr("scanner.AudiobookScanner", lambda *args: AudiobookScanner(str(config)))
    monkeypatch.setattr(sys, "__stdout__", None)
    scan_path = tmp_path / "books"
    if outcome != "missing_directory":
        scan_path.mkdir()

    dialog.start_scan([str(scan_path)])

    try:
        dialog.reject()
        assert not dialog.close()
        assert dialog.isVisible()
    finally:
        resume_scan.set()
        assert dialog.thread.wait(5000)
    QCoreApplication.sendPostedEvents(None, QEvent.Type.MetaCall)

    if outcome == "empty":
        assert results == [QDialog.DialogCode.Accepted]
        assert not dialog.isVisible()
    else:
        assert results == []
        assert dialog.isVisible()
        assert dialog.status_label.text() == tr("scan_dialog.failed")
        assert dialog.progress_bar.isVisible()
        assert dialog.progress_bar.maximum() == 100
        assert dialog.progress_bar.value() == 0
        assert dialog.close_btn.isVisible()
        assert dialog.console.isHidden()
        dialog.log_btn.click()
        expected_log = "simulated scan error" if outcome == "exception" else str(scan_path)
        assert expected_log in dialog.console.toPlainText()
        dialog.close_btn.click()
        assert results == [QDialog.DialogCode.Rejected]


@pytest.mark.parametrize("auto_close", [True, False])
def test_success_refreshes_the_library_and_reports_in_status_bar(
    scan_dialog, monkeypatch, tmp_path, auto_close
):
    from main import AudiobookPlayerWindow

    window = QMainWindow()
    window.get_active_library_paths = lambda: [str(tmp_path)]
    window.ffprobe_path = None
    window.auto_close_scan = auto_close
    window.apply_blur = Mock()
    window.remove_blur = Mock()
    window.library_widget = SimpleNamespace(refresh_library=Mock())
    window.db_manager = SimpleNamespace(get_audiobook_count=lambda: 3)

    def scan_successfully(thread):
        thread.succeeded = True

    monkeypatch.setattr(ScannerThread, "run", scan_successfully)
    AudiobookPlayerWindow.rescan_directory(window)
    dialog = window._scan_dialog
    assert dialog.thread.wait(5000)
    QCoreApplication.sendPostedEvents(None, QEvent.Type.MetaCall)

    window.library_widget.refresh_library.assert_called_once()
    assert window.statusBar().currentMessage() == "Scanning complete. 📚 Library: 3 audiobooks"
    if not auto_close:
        assert window._scan_dialog is dialog
        assert dialog.isVisible()
        assert dialog.status_label.text() == "Scanning complete."
        assert dialog.progress_bar.isVisible()
        assert dialog.progress_bar.text() == "100%"
        assert dialog.close_btn.isVisible()
        assert dialog.console.isHidden()
        window.remove_blur.assert_not_called()
        dialog.close_btn.click()
        window.library_widget.refresh_library.assert_called_once()
    assert window._scan_dialog is None
    window.remove_blur.assert_called_once()


@pytest.mark.parametrize("action", ["save", "scan"])
def test_library_scan_auto_close_setting_defaults_to_on_and_persists(
    qapp, monkeypatch, tmp_path, action
):
    from main import AudiobookPlayerWindow
    from settings_dialog import SettingsDialog

    window = AudiobookPlayerWindow.__new__(AudiobookPlayerWindow)
    QMainWindow.__init__(window)
    window.config_file = tmp_path / "settings.ini"
    window.config_file.write_text(f"[Paths]\npaths = {tmp_path}\n", encoding="utf-8")
    window.script_dir = tmp_path
    window.db_manager = None
    window.player = Mock(vol_pos=100, speed_pos=20, speed=1.0, effective_speed=1.0, speed_available=True, volume_boost_enabled=False, volume_boost_level=0)
    window.player_widget = SimpleNamespace(subtitle_panel=SimpleNamespace())
    window.save_appearance_colors = Mock()
    window.rescan_directory = Mock()
    window.load_settings()
    assert window.auto_close_scan is True

    def update_preference(dialog):
        assert dialog.auto_close_scan_checkbox.isChecked()
        dialog.auto_close_scan_checkbox.setChecked(False)
        if action == "save":
            dialog.on_save()
        else:
            dialog.on_scan_requested()

    monkeypatch.setattr(SettingsDialog, "exec", update_preference)
    window.show_settings()
    window.load_settings()
    assert window.auto_close_scan is False
    restored = SettingsDialog(auto_close_scan=window.auto_close_scan)
    assert not restored.auto_close_scan_checkbox.isChecked()
    if action == "scan":
        window.rescan_directory.assert_called_once_with(force_rescan=False)

def test_batched_progress_uses_last_match(scan_dialog):
    scan_dialog.append_log(
        "\r10% | [1/10] First\r40% | [4/10] Fourth\nwarning\n\r90% | [9/10] Ninth"
    )
    assert scan_dialog.progress_bar.value() == 90
    assert scan_dialog.progress_bar.text() == "90% (9/10)"
    assert "warning" in scan_dialog.console.toPlainText()
    assert "Ninth" in scan_dialog.console.toPlainText()


def test_batched_carriage_returns_only_insert_final_updates(scan_dialog):
    scan_dialog.append_log("opening\nprevious")
    changes = []
    scan_dialog.console.document().contentsChange.connect(lambda *args: changes.append(args))
    scan_dialog.append_log(
        " continuation\r10% | [1/10] First\r20% | [2/10] Second\n"
        "warning\n\r30% | [3/10] Third\r40% | [4/10] Fourth"
    )
    assert scan_dialog.console.toPlainText() == (
        "opening\n20% | [2/10] Second\nwarning\n40% | [4/10] Fourth"
    )
    assert len(changes) <= 2
    scan_dialog.append_log("\r" + " " * 90 + "\r")
    scan_dialog.append_log("final diagnostic\n")
    assert scan_dialog.console.toPlainText() == (
        "opening\n20% | [2/10] Second\nwarning\nfinal diagnostic\n"
    )


@pytest.mark.parametrize("failed", [False, True])
def test_scanner_thread_flushes_multiple_roots_before_completion(qapp, monkeypatch, tmp_path, failed):
    roots = [str(tmp_path / "first"), str(tmp_path / "second")]
    visited = []
    def scan(root, **kwargs):
        visited.append(root)
        print("\r10% | [1/10] Example", end="", flush=True)
        print("\r100% | [10/10] Last book", end="", flush=True)
        print("\nFinal diagnostic")
        if failed and root == roots[-1]:
            raise RuntimeError("Root failed")
    fake = SimpleNamespace(scan_directory=scan, mark_missing_roots_unavailable=lambda paths: None)
    monkeypatch.setattr("scanner.AudiobookScanner", lambda *args: fake)
    monkeypatch.setattr(sys, "__stdout__", None)
    thread = ScannerThread(roots)
    messages = []
    thread.progress.connect(messages.append)
    thread.run()
    assert visited == roots
    assert thread.succeeded is not failed
    log = "".join(messages)
    assert log.count("Final diagnostic") == 2
    assert log.count("100% | [10/10]") == 2
    if failed:
        assert "Root failed" in log
