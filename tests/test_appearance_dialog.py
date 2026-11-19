import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication
from PyQt6.QtGui import QColor
from appearance_dialog import AppearanceDialog, ColorPickerDialog

def test_appearance_dialog_ui_and_signals():
    # Ensure a QApplication instance exists
    app = QApplication.instance() or QApplication([])

    dialog = AppearanceDialog(
        parent=None,
        current_accent="#FF0000",
        default_accent="#00FF00"
    )

    # 1. Verify initial states
    assert dialog.original_accent == "#FF0000"
    assert dialog.current_accent == "#FF0000"
    assert dialog.default_accent == "#00FF00"
    assert dialog.hex_input is not None
    assert dialog.hex_input.text() == "#FF0000"
    assert dialog.custom_color_btn is not None

    # 2. Check reset to default button behavior and signals
    preview_emitted = []
    dialog.accent_preview.connect(lambda val: preview_emitted.append(val))

    dialog.default_btn.click()
    assert dialog.current_accent == "#00FF00"
    assert dialog.hex_input.text() == "#00FF00"
    assert preview_emitted == ["#00FF00"]

    # 3. Check save/accept behavior and accent_saved signal
    saved_emitted = []
    dialog.accent_saved.connect(lambda val: saved_emitted.append(val))

    # Accept will save empty string because current_accent is equal to default_accent
    dialog.accept()
    assert saved_emitted == [""]

def test_appearance_dialog_ui_and_signals_with_non_default_saved():
    app = QApplication.instance() or QApplication([])

    dialog = AppearanceDialog(
        parent=None,
        current_accent="#FF0000",
        default_accent="#00FF00"
    )

    saved_emitted = []
    dialog.accent_saved.connect(lambda val: saved_emitted.append(val))

    # Accept with non-default current_accent (should emit the current color value)
    dialog.accept()
    assert saved_emitted == ["#FF0000"]

def test_appearance_dialog_reject_reverts_preview():
    app = QApplication.instance() or QApplication([])

    dialog = AppearanceDialog(
        parent=None,
        current_accent="#FF0000",
        default_accent="#00FF00"
    )

    dialog.current_accent = "#FFFFFF"
    preview_emitted = []
    dialog.accent_preview.connect(lambda val: preview_emitted.append(val))

    dialog.reject()
    # Reject should emit the original accent color to revert it
    assert preview_emitted == ["#FF0000"]

def test_appearance_dialog_hex_input_changes():
    app = QApplication.instance() or QApplication([])

    dialog = AppearanceDialog(
        parent=None,
        current_accent="#000000",
        default_accent="#00FF00"
    )

    preview_emitted = []
    dialog.accent_preview.connect(lambda val: preview_emitted.append(val))

    # Change text input to a valid hex color
    dialog.hex_input.setText("#0000FF")
    assert dialog.current_accent == "#0000FF"
    assert preview_emitted == ["#0000FF"]

def test_color_picker_dialog_interaction():
    app = QApplication.instance() or QApplication([])

    picker_dialog = ColorPickerDialog(
        parent=None,
        initial_color=QColor("#FF0000")
    )

    colors_emitted = []
    picker_dialog.colorChanged.connect(lambda c: colors_emitted.append(c.name().upper()))

    # 1. Change Saturation and Value via picker
    picker_dialog.picker.set_sv(128, 128)
    picker_dialog.picker.colorChanged.emit(128, 128)  # Sat=128, Val=128
    assert len(colors_emitted) > 0
    
    # 2. Change Hue via slider
    picker_dialog.hue_slider.setValue(180)
    assert colors_emitted[-1] == QColor.fromHsv(180, 128, 128).name().upper()


def test_appearance_dialog_window_color_ui_and_signals():
    app = QApplication.instance() or QApplication([])

    dialog = AppearanceDialog(
        parent=None,
        current_accent="#FF0000",
        default_accent="#00FF00",
        current_window="#111111",
        default_window="#222222",
        current_bg_dark="#333333",
        default_bg_dark="#444444",
        current_text="#555555",
        default_text="#666666",
        current_border="#777777",
        default_border="#888888",
        current_status_new="#AA0000",
        default_status_new="#BB0000",
        current_status_started="#CC0000",
        default_status_started="#DD0000",
        current_status_completed="#EE0000",
        default_status_completed="#FF0000",
        current_icon_color="#CCCCCC",
        default_icon_color="#DDDDDD"
    )

    # 1. Verify initial states
    assert dialog.original_window == "#111111"
    assert dialog.current_window == "#111111"
    assert dialog.default_window == "#222222"
    assert dialog.window_hex_input is not None
    assert dialog.window_hex_input.text() == "#111111"
    assert dialog.window_color_btn is not None

    assert dialog.original_bg_dark == "#333333"
    assert dialog.current_bg_dark == "#333333"
    assert dialog.default_bg_dark == "#444444"
    assert dialog.bg_dark_hex_input is not None
    assert dialog.bg_dark_hex_input.text() == "#333333"
    assert dialog.bg_dark_color_btn is not None

    assert dialog.original_text == "#555555"
    assert dialog.current_text == "#555555"
    assert dialog.default_text == "#666666"
    assert dialog.text_hex_input is not None
    assert dialog.text_hex_input.text() == "#555555"
    assert dialog.text_color_btn is not None

    assert dialog.original_border == "#777777"
    assert dialog.current_border == "#777777"
    assert dialog.default_border == "#888888"
    assert dialog.border_hex_input is not None
    assert dialog.border_hex_input.text() == "#777777"
    assert dialog.border_color_btn is not None

    assert dialog.original_icon_color == "#CCCCCC"
    assert dialog.current_icon_color == "#CCCCCC"
    assert dialog.default_icon_color == "#DDDDDD"
    assert dialog.icon_hex_input is not None
    assert dialog.icon_hex_input.text() == "#CCCCCC"
    assert dialog.icon_color_btn is not None

    assert dialog.original_status_new == "#AA0000"
    assert dialog.current_status_new == "#AA0000"
    assert dialog.default_status_new == "#BB0000"
    assert dialog.status_new_hex_input is not None
    assert dialog.status_new_hex_input.text() == "#AA0000"
    assert dialog.status_new_color_btn is not None

    # 2. Check reset to default button behavior and signals
    preview_emitted = []
    dialog.appearance_preview.connect(lambda acc, win, dark, txt, bord, s_new, s_started, s_completed, icon: preview_emitted.append((acc, win, dark, txt, bord, s_new, s_started, s_completed, icon)))

    dialog.default_btn.click()
    assert dialog.current_window == "#222222"
    assert dialog.window_hex_input.text() == "#222222"
    assert dialog.current_bg_dark == "#444444"
    assert dialog.bg_dark_hex_input.text() == "#444444"
    assert dialog.current_text == "#666666"
    assert dialog.text_hex_input.text() == "#666666"
    assert dialog.current_border == "#888888"
    assert dialog.border_hex_input.text() == "#888888"
    assert dialog.current_icon_color == "#DDDDDD"
    assert dialog.icon_hex_input.text() == "#DDDDDD"
    assert dialog.current_status_new == "#BB0000"
    assert dialog.status_new_hex_input.text() == "#BB0000"
    assert dialog.current_status_started == "#DD0000"
    assert dialog.status_started_hex_input.text() == "#DD0000"
    assert dialog.current_status_completed == "#FF0000"
    assert dialog.status_completed_hex_input.text() == "#FF0000"
    assert preview_emitted == [("#00FF00", "#222222", "#444444", "#666666", "#888888", "#BB0000", "#DD0000", "#FF0000", "#DDDDDD")]

    # 3. Check save/accept behavior and appearance_saved signal
    saved_emitted = []
    dialog.appearance_saved.connect(lambda acc, win, dark, txt, bord, s_new, s_started, s_completed, icon: saved_emitted.append((acc, win, dark, txt, bord, s_new, s_started, s_completed, icon)))

    # Since values equal their defaults, they should be cleared (empty strings saved)
    dialog.accept()
    assert saved_emitted == [("", "", "", "", "", "", "", "", "")]


def test_appearance_dialog_text_color_hex_input_and_reject():
    app = QApplication.instance() or QApplication([])

    dialog = AppearanceDialog(
        parent=None,
        current_accent="#FF0000",
        default_accent="#00FF00",
        current_window="#111111",
        default_window="#222222",
        current_bg_dark="#333333",
        default_bg_dark="#444444",
        current_text="#555555",
        default_text="#666666",
        current_border="#777777",
        default_border="#888888",
        current_status_new="#AA0000",
        default_status_new="#BB0000",
        current_status_started="#CC0000",
        default_status_started="#DD0000",
        current_status_completed="#EE0000",
        default_status_completed="#FF0000",
        current_icon_color="#CCCCCC",
        default_icon_color="#DDDDDD"
    )

    preview_emitted = []
    dialog.appearance_preview.connect(lambda acc, win, dark, txt, bord, s_new, s_started, s_completed, icon: preview_emitted.append((acc, win, dark, txt, bord, s_new, s_started, s_completed, icon)))

    # Change text input to a valid hex color
    dialog.text_hex_input.setText("#999999")
    assert dialog.current_text == "#999999"
    assert preview_emitted[-1] == ("#FF0000", "#111111", "#333333", "#999999", "#777777", "#AA0000", "#CC0000", "#EE0000", "#CCCCCC")

    # Change border input to a valid hex color
    dialog.border_hex_input.setText("#AAAAAA")
    assert dialog.current_border == "#AAAAAA"
    assert preview_emitted[-1] == ("#FF0000", "#111111", "#333333", "#999999", "#AAAAAA", "#AA0000", "#CC0000", "#EE0000", "#CCCCCC")

    # Change icon input to a valid hex color
    dialog.icon_hex_input.setText("#123456")
    assert dialog.current_icon_color == "#123456"
    assert preview_emitted[-1] == ("#FF0000", "#111111", "#333333", "#999999", "#AAAAAA", "#AA0000", "#CC0000", "#EE0000", "#123456")

    # Change status_new input to a valid hex color
    dialog.status_new_hex_input.setText("#BBBBBB")
    assert dialog.current_status_new == "#BBBBBB"
    assert preview_emitted[-1] == ("#FF0000", "#111111", "#333333", "#999999", "#AAAAAA", "#BBBBBB", "#CC0000", "#EE0000", "#123456")

    # Reject reverts the values
    dialog.reject()
    assert preview_emitted[-1] == ("#FF0000", "#111111", "#333333", "#555555", "#777777", "#AA0000", "#CC0000", "#EE0000", "#CCCCCC")


def test_appearance_dialog_info_checkboxes():
    app = QApplication.instance() or QApplication([])

    dialog = AppearanceDialog(
        parent=None,
        show_detailed_info=True,
        show_info_progress=True,
        show_info_file_count=False,
        show_info_duration=True,
        show_info_size=False,
        show_info_technical=True,
        show_info_year_written=False,
        show_info_year_recorded=True,
        show_info_language=False
    )

    def get_item(key):
        for idx in range(dialog.info_list_widget.count()):
            item = dialog.info_list_widget.item(idx)
            if item.data(Qt.ItemDataRole.UserRole) == key:
                return item
        return None

    # 1. Verify initial checkbox states (widgets and internal properties)
    assert dialog.current_show_detailed_info is True
    assert dialog.current_show_info_progress is True
    assert dialog.current_show_info_file_count is False
    assert dialog.current_show_info_duration is True
    assert dialog.current_show_info_size is False
    assert dialog.current_show_info_technical is True
    assert dialog.current_show_info_year_written is False
    assert dialog.current_show_info_year_recorded is True
    assert dialog.current_show_info_language is False

    assert dialog.chk_show_detailed_info.isChecked() is True
    assert get_item("progress").checkState() == Qt.CheckState.Checked
    assert get_item("file_count").checkState() == Qt.CheckState.Unchecked
    assert get_item("duration").checkState() == Qt.CheckState.Checked
    assert get_item("size").checkState() == Qt.CheckState.Unchecked
    assert get_item("technical").checkState() == Qt.CheckState.Checked
    assert get_item("year_written").checkState() == Qt.CheckState.Unchecked
    assert get_item("year_recorded").checkState() == Qt.CheckState.Checked
    assert get_item("language").checkState() == Qt.CheckState.Unchecked

    # Child widgets should be enabled
    assert dialog.info_list_widget.isEnabled() is True

    # 2. Modify checkboxes and check updates
    get_item("progress").setCheckState(Qt.CheckState.Unchecked)
    get_item("file_count").setCheckState(Qt.CheckState.Checked)
    
    assert dialog.current_show_info_progress is False
    assert dialog.current_show_info_file_count is True

    # Toggle master checkbox off and verify child widgets become disabled
    dialog.chk_show_detailed_info.setChecked(False)
    assert dialog.current_show_detailed_info is False
    assert dialog.info_list_widget.isEnabled() is False

    # 3. Test reset to default (should make all checkboxes True and enabled)
    dialog.reset_to_default()
    assert dialog.current_show_detailed_info is True
    assert dialog.current_show_info_progress is True
    assert dialog.current_show_info_file_count is True
    assert dialog.chk_show_detailed_info.isChecked() is True
    assert get_item("progress").checkState() == Qt.CheckState.Checked
    assert get_item("file_count").checkState() == Qt.CheckState.Checked
    assert dialog.info_list_widget.isEnabled() is True

    # 4. Test reject restores original constructor values
    dialog.reject()
    assert dialog.current_show_detailed_info is True
    assert dialog.current_show_info_progress is True
    assert dialog.current_show_info_file_count is False
    assert dialog.current_show_info_duration is True
    assert dialog.current_show_info_size is False
    assert dialog.current_show_info_technical is True
    assert dialog.current_show_info_year_written is False
    assert dialog.current_show_info_year_recorded is True
    assert dialog.current_show_info_language is False
    assert dialog.chk_show_detailed_info.isChecked() is True
    assert dialog.info_list_widget.isEnabled() is True


def test_appearance_dialog_interface_checkboxes():
    app = QApplication.instance() or QApplication([])

    dialog = AppearanceDialog(
        parent=None,
        show_visualizer=True,
        show_nesting_lines=False,
        show_status_triangle=True,
        show_statusbar=False,
        remember_filter_folders=True
    )

    # 1. Verify initial checkbox states
    assert dialog.current_show_visualizer is True
    assert dialog.current_show_nesting_lines is False
    assert dialog.current_show_status_triangle is True
    assert dialog.current_show_statusbar is False
    assert dialog.current_remember_filter_folders is True

    assert dialog.chk_visualizer.isChecked() is True
    assert dialog.chk_nesting_lines.isChecked() is False
    assert dialog.chk_status_triangle.isChecked() is True
    assert dialog.chk_statusbar.isChecked() is False
    assert dialog.chk_remember_filter_folders.isChecked() is True

    # 2. Modify checkboxes and check updates
    dialog.chk_visualizer.setChecked(False)
    dialog.chk_nesting_lines.setChecked(True)
    
    assert dialog.current_show_visualizer is False
    assert dialog.current_show_nesting_lines is True

    # 3. Test reset to default
    dialog.reset_to_default()
    assert dialog.current_show_visualizer is True
    assert dialog.current_show_nesting_lines is True
    assert dialog.current_show_status_triangle is True
    assert dialog.current_show_statusbar is False
    assert dialog.current_remember_filter_folders is True

    # 4. Test reject restores original constructor values
    dialog.chk_visualizer.setChecked(False)
    dialog.reject()
    assert dialog.current_show_visualizer is True
    assert dialog.current_show_nesting_lines is False
    assert dialog.current_show_status_triangle is True
    assert dialog.current_show_statusbar is False
    assert dialog.current_remember_filter_folders is True


def test_appearance_dialog_info_order():
    app = QApplication.instance() or QApplication([])

    dialog = AppearanceDialog(
        parent=None,
        info_order="duration,progress,size"
    )

    # 1. Verify initial order in list widget
    assert dialog.info_list_widget.count() == 8
    
    order = [dialog.info_list_widget.item(i).data(Qt.ItemDataRole.UserRole) for i in range(8)]
    assert order[:3] == ["duration", "progress", "size"]

    # 2. Select the second item ("progress" at index 1) and move it up
    dialog.info_list_widget.setCurrentRow(1)
    dialog.btn_up.click()
    
    order = [dialog.info_list_widget.item(i).data(Qt.ItemDataRole.UserRole) for i in range(8)]
    assert order[:3] == ["progress", "duration", "size"]
    assert dialog.get_info_settings()["info_order"].startswith("progress,duration,size")

    # 3. Select the third item ("size" at index 2) and move it down
    dialog.info_list_widget.setCurrentRow(2)
    dialog.btn_down.click()
    
    order = [dialog.info_list_widget.item(i).data(Qt.ItemDataRole.UserRole) for i in range(8)]
    assert order[:4] == ["progress", "duration", "file_count", "size"]
    assert dialog.get_info_settings()["info_order"].startswith("progress,duration,file_count,size")

    # 4. Reject reverts to original order
    dialog.reject()
    assert dialog.current_info_order == "duration,progress,size"


def test_appearance_dialog_tooltips():
    app = QApplication.instance() or QApplication([])

    dialog = AppearanceDialog(
        parent=None,
        current_accent="#FF0000",
        default_accent="#00FF00"
    )

    # Verify tooltips are set on color inputs, buttons and checkboxes
    assert dialog.accent_color_btn.toolTip() != ""
    assert dialog.accent_hex_input.toolTip() != ""
    
    assert dialog.window_color_btn.toolTip() != ""
    assert dialog.window_hex_input.toolTip() != ""

    assert dialog.bg_dark_color_btn.toolTip() != ""
    assert dialog.bg_dark_hex_input.toolTip() != ""

    assert dialog.text_color_btn.toolTip() != ""
    assert dialog.text_hex_input.toolTip() != ""

    assert dialog.border_color_btn.toolTip() != ""
    assert dialog.border_hex_input.toolTip() != ""

    assert dialog.chk_statusbar.toolTip() != ""
    assert dialog.chk_status_triangle.toolTip() != ""

    assert dialog.status_new_color_btn.toolTip() != ""
    assert dialog.status_new_hex_input.toolTip() != ""
    assert dialog.status_started_color_btn.toolTip() != ""
    assert dialog.status_started_hex_input.toolTip() != ""
    assert dialog.status_completed_color_btn.toolTip() != ""
    assert dialog.status_completed_hex_input.toolTip() != ""

    assert dialog.chk_show_detailed_info.toolTip() != ""
    assert dialog.info_list_widget.toolTip() != ""
    
    assert dialog.chk_nesting_lines.toolTip() != ""
    assert dialog.chk_remember_filter_folders.toolTip() != ""
    assert dialog.chk_visualizer.toolTip() != ""

    # Verify tooltips are set on list widget items
    assert dialog.info_list_widget.count() > 0
    for idx in range(dialog.info_list_widget.count()):
        item = dialog.info_list_widget.item(idx)
        assert item.toolTip() != ""


def test_appearance_dialog_icon_thickness():
    app = QApplication.instance() or QApplication([])

    dialog = AppearanceDialog(
        parent=None,
        current_icon_thickness=2.5,
        default_icon_thickness=2.0
    )

    # 1. Verify initial states
    assert dialog.original_icon_thickness == 2.5
    assert dialog.current_icon_thickness == 2.5
    assert dialog.default_icon_thickness == 2.0
    assert dialog.thickness_slider.value() == 25
    assert "2.5 px" in dialog.thickness_value_label.text()

    # 2. Check value changes
    preview_emitted = []
    dialog.appearance_preview.connect(lambda *args: preview_emitted.append(args))
    
    dialog.thickness_slider.setValue(35)
    assert dialog.current_icon_thickness == 3.5
    assert "3.5 px" in dialog.thickness_value_label.text()
    assert len(preview_emitted) > 0
    assert preview_emitted[-1][-1] == 3.5  # Last argument is icon thickness

    # 3. Check reset to default
    dialog.default_btn.click()
    assert dialog.current_icon_thickness == 2.0
    assert dialog.thickness_slider.value() == 20
    assert "2.0 px" in dialog.thickness_value_label.text()

    # 4. Check save / accept
    saved_emitted = []
    dialog.appearance_saved.connect(lambda *args: saved_emitted.append(args))
    dialog.accept()
    assert len(saved_emitted) == 1
    assert saved_emitted[0][-1] == 2.0  # Saved thickness should be 2.0

    # 5. Check reject reverts changes
    dialog2 = AppearanceDialog(
        parent=None,
        current_icon_thickness=2.5,
        default_icon_thickness=2.0
    )
    dialog2.thickness_slider.setValue(15)
    assert dialog2.current_icon_thickness == 1.5
    dialog2.reject()
    # It should revert to original (2.5)
    assert dialog2.current_icon_thickness == 2.5


def test_library_widget_load_icons_updates_icons(monkeypatch):
    from library import LibraryWidget, MultiLineDelegate
    import utils

    app = QApplication.instance() or QApplication([])

    # Mock DB manager
    class DummyDB:
        def get_all_tags(self):
            return {}
        def load_audiobooks_from_db(self, *args, **kwargs):
            return {}
        def get_audiobook_count(self):
            return 0
        def get_all_audiobook_tags(self):
            return {}

    # Track icons loaded
    loaded_icons = []
    original_get_icon = utils.get_icon
    def mock_get_icon(name, *args, **kwargs):
        loaded_icons.append(name)
        return original_get_icon(name, *args, **kwargs)
    monkeypatch.setattr(utils, "get_icon", mock_get_icon)
    import library
    monkeypatch.setattr(library, "get_icon", mock_get_icon)

    config = {
        "audiobook_icon_size": 100,
        "folder_icon_size": 35,
        "sort_orders": {"all": "asc"},
        "sort_fields": {"all": "name"}
    }

    delegate = MultiLineDelegate()
    widget = LibraryWidget(db_manager=DummyDB(), config=config, delegate=delegate)

    # Clear loaded_icons list to only record what is loaded in the reload call
    loaded_icons.clear()

    # Call reload
    widget.load_icons()

    # Verify that get_icon was called for buttons and for the delegate icons
    assert "narrator" in loaded_icons
    assert "author" in loaded_icons
    assert "info_bitrate" in loaded_icons
    assert "info_file_count" in loaded_icons
    assert "info_duration" in loaded_icons
    assert "info_size" in loaded_icons
    assert "languages" in loaded_icons
    assert "square-check" in loaded_icons
    assert "chevron-down" in loaded_icons
    assert "favorites" in loaded_icons
    assert "context_tags" in loaded_icons

    # Break references and clean up to avoid crash on exit
    delegate.tree = None
    widget.delegate = None
    widget.tree.setItemDelegate(None)
    widget.deleteLater()
    app.processEvents()



def test_appearance_dialog_save_cancel_buttons_update_icons(monkeypatch):
    import utils
    app = QApplication.instance() or QApplication([])

    # Keep track of icons reloaded during reload_icons
    reloaded_icons = []
    original_get_icon = utils.get_icon
    def mock_get_icon(name, *args, **kwargs):
        reloaded_icons.append(name)
        return original_get_icon(name, *args, **kwargs)
    monkeypatch.setattr(utils, "get_icon", mock_get_icon)
    import appearance_dialog
    monkeypatch.setattr(appearance_dialog, "get_icon", mock_get_icon)

    dialog = AppearanceDialog(
        parent=None,
        current_icon_color="#ff0000",
        current_icon_thickness=2.0
    )

    reloaded_icons.clear()
    dialog.thickness_slider.setValue(30) # triggers on_thickness_slider_changed -> emit_preview -> reload_icons

    assert "cancel" in reloaded_icons or "close" in reloaded_icons
    assert "save" in reloaded_icons


def test_appearance_dialog_cover_progress_color():
    app = QApplication.instance() or QApplication([])

    dialog = AppearanceDialog(
        parent=None,
        current_cover_progress="#112233",
        default_cover_progress="#445566"
    )

    # 1. Verify initial states
    assert dialog.original_cover_progress == "#112233"
    assert dialog.current_cover_progress == "#112233"
    assert dialog.default_cover_progress == "#445566"
    assert dialog.cover_progress_hex_input is not None
    assert dialog.cover_progress_hex_input.text() == "#112233"
    assert dialog.cover_progress_color_btn is not None

    # 2. Check value changes
    preview_emitted = []
    dialog.appearance_preview.connect(lambda *args: preview_emitted.append(args))

    dialog.cover_progress_hex_input.setText("#AABBCC")
    assert dialog.current_cover_progress == "#AABBCC"
    assert len(preview_emitted) > 0
    # Cover progress is the 10th argument (index 9)
    assert preview_emitted[-1][9] == "#AABBCC"

    # 3. Check reset to default
    dialog.default_btn.click()
    assert dialog.current_cover_progress == "#445566"
    assert dialog.cover_progress_hex_input.text() == "#445566"

    # 4. Check save / accept
    saved_emitted = []
    dialog.appearance_saved.connect(lambda *args: saved_emitted.append(args))
    dialog.accept()
    assert len(saved_emitted) == 1
    # Since current_cover_progress matches default_cover_progress, it gets stored as empty string
    assert saved_emitted[0][9] == ""


def test_appearance_dialog_color_hex_inputs_width_and_style():
    app = QApplication.instance() or QApplication([])

    dialog = AppearanceDialog(parent=None)

    inputs = [
        ("accentHexInput", dialog.accent_hex_input),
        ("windowHexInput", dialog.window_hex_input),
        ("bgDarkHexInput", dialog.bg_dark_hex_input),
        ("textHexInput", dialog.text_hex_input),
        ("borderHexInput", dialog.border_hex_input),
        ("iconHexInput", dialog.icon_hex_input),
        ("coverProgressHexInput", dialog.cover_progress_hex_input),
        ("statusNewHexInput", dialog.status_new_hex_input),
        ("statusStartedHexInput", dialog.status_started_hex_input),
        ("statusCompletedHexInput", dialog.status_completed_hex_input),
        ("nestingLinesHexInput", dialog.nesting_lines_hex_input),
    ]

    # 1. Assert width is at least 80
    for name, inp in inputs:
        assert inp.maximumWidth() >= 80, f"{name} width is too small: {inp.maximumWidth()}"

    # 2. Check style.qss contains all object names so they get compact padding
    import os
    qss_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "src", "resources", "styles", "style.qss")
    if os.path.exists(qss_path):
        with open(qss_path, "r", encoding="utf-8") as f:
            content = f.read()
        for name, _ in inputs:
            assert f"#{name}" in content, f"style.qss is missing selector for #{name}"


def test_appearance_dialog_nesting_lines_single_color():
    app = QApplication.instance() or QApplication([])

    dialog = AppearanceDialog(
        parent=None,
        nesting_lines_single_color=True,
        nesting_lines_color="#123456",
        default_nesting_lines_color="#808080"
    )

    # 1. Verify initial states
    assert dialog.original_nesting_lines_single_color is True
    assert dialog.current_nesting_lines_single_color is True
    assert dialog.current_nesting_lines_color == "#123456"
    assert dialog.default_nesting_lines_color == "#808080"
    assert dialog.chk_single_nesting_color.isChecked() is True
    assert dialog.nesting_lines_hex_input.text() == "#123456"

    # 2. Modify value
    dialog.chk_single_nesting_color.setChecked(False)
    assert dialog.current_nesting_lines_single_color is False

    dialog.nesting_lines_hex_input.setText("#abcdef")
    assert dialog.current_nesting_lines_color == "#ABCDEF"

    # 3. Test reset to default
    dialog.reset_to_default()
    assert dialog.current_nesting_lines_single_color is True
    assert dialog.current_nesting_lines_color == "#808080"
    assert dialog.chk_single_nesting_color.isChecked() is True
    assert dialog.nesting_lines_hex_input.text() == "#808080"

    # 4. Test reject restores original values
    dialog.reject()
    assert dialog.current_nesting_lines_single_color is True
    assert dialog.current_nesting_lines_color == "#123456"


def test_changing_accent_color_preserves_secondary_bg_and_other_colors(tmp_path):
    """Changing Accent Color in Appearance Settings must not reset Secondary BG or other colors."""
    from unittest.mock import patch
    from main import AudiobookPlayerWindow
    from styles import StyleManager

    app = QApplication.instance() or QApplication([])

    resources_dir = tmp_path / "resources"
    resources_dir.mkdir(parents=True, exist_ok=True)
    settings_file = resources_dir / "settings.ini"
    settings_file.write_text("", encoding="utf-8")

    with patch("main.DatabaseManager") as mock_db_class, \
         patch("main.BassPlayer"), \
         patch("main.get_base_path", return_value=tmp_path), \
         patch("main.get_config_file", return_value=settings_file):

        mock_db = mock_db_class.return_value
        mock_db.get_audiobook_count.return_value = 0
        mock_db.load_audiobooks_from_db.return_value = {}
        mock_db.get_all_audiobook_tags.return_value = {}
        mock_db.get_all_tags.return_value = []

        window = AudiobookPlayerWindow()

        applied_calls = []
        original_apply_style = StyleManager.apply_style

        def spy_apply_style(app_inst, theme="dark", overrides=None):
            applied_calls.append(dict(overrides or {}))
            return original_apply_style(app_inst, theme=theme, overrides=overrides)

        def fake_exec(dialog_self):
            # 1. Change Secondary BG and Font Color first
            dialog_self.bg_dark_hex_input.setText("#123456")
            dialog_self.text_hex_input.setText("#FEDCBA")
            applied_calls.clear()

            # 2. Change Accent Color via hex input and picker preview
            dialog_self.accent_hex_input.setText("#FF00AA")
            dialog_self.select_accent_color_preview(QColor("#00AAFF"))

            # Verify no preview call dropped Secondary BG or Font Color
            assert len(applied_calls) == 2
            for call_overrides in applied_calls:
                assert call_overrides.get("bg-dark") == "#123456"
                assert call_overrides.get("text") == "#FEDCBA"
            assert applied_calls[-1].get("accent") == "#00AAFF"

            dialog_self.accept()
            return dialog_self.DialogCode.Accepted

        with patch.object(StyleManager, "apply_style", side_effect=spy_apply_style), \
             patch.object(AppearanceDialog, "exec", fake_exec):
            window.show_appearance_settings()

        assert window.bg_dark_color == "#123456"
        assert window.text_color == "#FEDCBA"
        assert window.accent_color == "#00AAFF"
        assert applied_calls[-1].get("bg-dark") == "#123456"
        assert applied_calls[-1].get("accent") == "#00AAFF"

        saved_ini = settings_file.read_text(encoding="utf-8")
        assert "bg_dark_color = #123456" in saved_ini
        assert "accent_color = #00AAFF" in saved_ini


def test_cancelling_accent_change_and_direct_apply_accent_preview_preserve_colors(tmp_path):
    """Cancelling after accent change and calling apply_accent_preview directly must preserve saved colors."""
    from unittest.mock import patch
    from main import AudiobookPlayerWindow
    from styles import StyleManager

    app = QApplication.instance() or QApplication([])

    resources_dir = tmp_path / "resources"
    resources_dir.mkdir(parents=True, exist_ok=True)
    settings_file = resources_dir / "settings.ini"
    settings_file.write_text(
        "[Appearance]\n"
        "bg_dark_color = #223344\n"
        "text_color = #EEEEEE\n"
        "border_color = #999999\n"
        "cover_progress_color = #44AA88\n",
        encoding="utf-8",
    )

    with patch("main.DatabaseManager") as mock_db_class, \
         patch("main.BassPlayer"), \
         patch("main.get_base_path", return_value=tmp_path), \
         patch("main.get_config_file", return_value=settings_file):

        mock_db = mock_db_class.return_value
        mock_db.get_audiobook_count.return_value = 0
        mock_db.load_audiobooks_from_db.return_value = {}
        mock_db.get_all_audiobook_tags.return_value = {}
        mock_db.get_all_tags.return_value = []

        window = AudiobookPlayerWindow()

        applied_calls = []
        original_apply_style = StyleManager.apply_style

        def spy_apply_style(app_inst, theme="dark", overrides=None):
            applied_calls.append(dict(overrides or {}))
            return original_apply_style(app_inst, theme=theme, overrides=overrides)

        def fake_exec_reject(dialog_self):
            dialog_self.accent_hex_input.setText("#FF5500")
            dialog_self.reject()
            return dialog_self.DialogCode.Rejected

        with patch.object(StyleManager, "apply_style", side_effect=spy_apply_style), \
             patch.object(AppearanceDialog, "exec", fake_exec_reject):
            window.show_appearance_settings()

        # Final call (from reject) must keep all saved appearance colors intact
        assert applied_calls[-1].get("bg-dark") == "#223344"
        assert applied_calls[-1].get("text") == "#EEEEEE"
        assert applied_calls[-1].get("border") == "#999999"
        assert applied_calls[-1].get("theme-primary") == "#44AA88"
        assert "accent" not in applied_calls[-1]

        # Direct call to backward-compatibility apply_accent_preview also preserves all saved colors
        applied_calls.clear()
        with patch.object(StyleManager, "apply_style", side_effect=spy_apply_style):
            window.apply_accent_preview("#ABCDEF")

        assert len(applied_calls) == 1
        assert applied_calls[0].get("accent") == "#ABCDEF"
        assert applied_calls[0].get("bg-dark") == "#223344"
        assert applied_calls[0].get("text") == "#EEEEEE"
        assert applied_calls[0].get("border") == "#999999"
        assert applied_calls[0].get("theme-primary") == "#44AA88"


def test_appearance_dialog_grid_settings_defaults():
    app = QApplication.instance() or QApplication([])

    dialog = AppearanceDialog(parent=None)
    grid_settings = dialog.get_grid_settings()

    assert grid_settings["grid_show_language"] is False
    assert grid_settings["grid_badge_font_size"] == 10
    assert grid_settings["grid_badge_text_color"] == "#FFFFFF"
    assert grid_settings["grid_badge_bg_color"] == "#000000"
    assert dialog.chk_grid_show_language.isChecked() is False
    assert dialog.grid_badge_size_slider.value() == 10
    assert dialog.grid_badge_text_color_btn.isEnabled() is True
    assert dialog.grid_badge_text_hex_input.isEnabled() is True
    assert dialog.grid_badge_bg_color_btn.isEnabled() is True


def test_appearance_dialog_grid_settings_changes_and_preview():
    app = QApplication.instance() or QApplication([])

    dialog = AppearanceDialog(
        parent=None,
        current_grid_show_language=False,
        current_grid_badge_text_color="#112233",
        current_grid_badge_font_size=12,
        current_grid_badge_bg_color="#334455",
    )

    grid_settings = dialog.get_grid_settings()
    assert grid_settings["grid_show_language"] is False
    assert grid_settings["grid_badge_text_color"] == "#112233"
    assert grid_settings["grid_badge_font_size"] == 12
    assert grid_settings["grid_badge_bg_color"] == "#334455"

    # Test changing values
    dialog.chk_grid_show_language.setChecked(True)
    assert dialog.current_grid_show_language is True

    dialog.grid_badge_text_hex_input.setText("#AABBCC")
    assert dialog.current_grid_badge_text_color == "#AABBCC"

    dialog.grid_badge_bg_hex_input.setText("#DDEEFF")
    assert dialog.current_grid_badge_bg_color == "#DDEEFF"

    dialog.grid_badge_size_slider.setValue(16)
    assert dialog.current_grid_badge_font_size == 16
    assert dialog.grid_badge_size_label.text() == "16 px"


def test_appearance_dialog_grid_settings_reset_to_default():
    app = QApplication.instance() or QApplication([])

    dialog = AppearanceDialog(
        parent=None,
        current_grid_show_language=True,
        current_grid_badge_text_color="#123456",
        current_grid_badge_font_size=15,
        default_grid_badge_font_size=10,
        default_grid_badge_text_color="#FFFFFF",
    )

    dialog.default_btn.click()
    settings = dialog.get_grid_settings()
    assert settings["grid_show_language"] is False
    assert settings["grid_badge_font_size"] == 10
    assert settings["grid_badge_text_color"] == "#FFFFFF"


def test_appearance_dialog_grid_settings_reject_reverts():
    app = QApplication.instance() or QApplication([])

    dialog = AppearanceDialog(
        parent=None,
        current_grid_show_language=False,
        current_grid_badge_font_size=10,
    )

    dialog.chk_grid_show_language.setChecked(True)
    dialog.grid_badge_size_slider.setValue(18)

    dialog.reject()
    settings = dialog.get_grid_settings()
    assert settings["grid_show_language"] is False
    assert settings["grid_badge_font_size"] == 10


def test_show_detailed_info_label_and_tooltip_indicates_list_mode():
    app = QApplication.instance() or QApplication([])

    dialog = AppearanceDialog(parent=None)
    # Check that tooltip or text conveys list mode
    text = dialog.chk_show_detailed_info.text().lower()
    tooltip = dialog.chk_show_detailed_info.toolTip().lower()
    assert "списк" in text or "list" in text or "списк" in tooltip or "list" in tooltip


def test_grid_show_language_label_indicates_grid_mode():
    app = QApplication.instance() or QApplication([])

    dialog = AppearanceDialog(parent=None)
    text = dialog.chk_grid_show_language.text().lower()
    tooltip = dialog.chk_grid_show_language.toolTip().lower()
    assert "сетк" in text or "grid" in text or "сетк" in tooltip or "grid" in tooltip


def test_cover_progress_widget_positioned_below_status_colors_and_spacing_reduced():
    app = QApplication.instance() or QApplication([])

    dialog = AppearanceDialog(parent=None)
    
    # Check that cover_progress_widget is positioned immediately after status_colors_widget
    layout = dialog.status_colors_widget.parentWidget().layout()

    # Check that remember_filter_folders is positioned at the very top of library settings
    assert layout.indexOf(dialog.chk_remember_filter_folders) == 0
    status_idx = layout.indexOf(dialog.status_colors_widget)
    cover_idx = layout.indexOf(dialog.cover_progress_widget)
    
    assert status_idx >= 0
    assert cover_idx == status_idx + 1

    # Check reduced vertical spacing in library settings layout
    assert layout.spacing() <= 4


def test_info_list_widget_item_spacing_reduced():
    from styles import StyleManager
    app = QApplication.instance() or QApplication([])
    StyleManager.apply_style(app, 'dark')

    dialog = AppearanceDialog(parent=None)
    assert dialog.info_list_widget.count() > 0
    for i in range(dialog.info_list_widget.count()):
        assert dialog.info_list_widget.sizeHintForRow(i) <= 25


def test_appearance_dialog_default_options():
    app = QApplication.instance() or QApplication([])

    dialog = AppearanceDialog(parent=None)
    assert dialog.chk_single_nesting_color.isChecked() is True
    assert dialog.current_nesting_lines_single_color is True

    assert dialog.chk_statusbar.isChecked() is False
    assert dialog.current_show_statusbar is False

    assert dialog.current_show_info_language is False
    for idx in range(dialog.info_list_widget.count()):
        item = dialog.info_list_widget.item(idx)
        if item.data(Qt.ItemDataRole.UserRole) == "language":
            assert item.checkState() == Qt.CheckState.Unchecked








