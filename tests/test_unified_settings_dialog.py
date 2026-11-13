import sys
from PyQt6.QtWidgets import QApplication
from settings_dialog import SettingsDialog


def _get_app():
    return QApplication.instance() or QApplication(sys.argv)


def test_unified_settings_tabs_and_initial_tab():
    _get_app()
    dialog = SettingsDialog(
        current_path=["C:/Books"],
        auto_check=True,
        opus_workers=4,
        subtitle_target_lang="ru",
        subtitle_translation_provider="freedict",
        appearance_kwargs={
            "current_accent": "#112233",
            "default_accent": "#018574",
        },
        initial_tab=3,
    )

    assert dialog.nav_list.count() == 4
    assert dialog.stack.count() == 4
    assert dialog.nav_list.currentRow() == 3
    assert dialog.stack.currentIndex() == 3
    assert not dialog.default_btn.isHidden()

    # Switching sidebar rows switches stacked pages and toggles default_btn visibility
    for idx in range(4):
        dialog.nav_list.setCurrentRow(idx)
        assert dialog.stack.currentIndex() == idx
        assert dialog.default_btn.isHidden() == (idx != 3)

    dialog.close()


def test_unified_settings_appearance_reset_only_resets_appearance():
    _get_app()
    dialog = SettingsDialog(
        current_path=["C:/Books"],
        subtitle_target_lang="ru",
        appearance_kwargs={
            "current_accent": "#AABBCC",
            "default_accent": "#018574",
        },
        initial_tab=3,
    )

    assert dialog.appearance_widget.default_btn is not None
    dialog.appearance_widget.default_btn.click()

    assert dialog.appearance_widget.current_accent == "#018574"
    assert dialog.pathslist.topLevelItemCount() == 1
    assert dialog.pathslist.topLevelItem(0).text(0) == "C:/Books"
    assert dialog.lang_combo.currentData() == "ru"

    dialog.close()


def test_unified_settings_save_and_reject_signals():
    _get_app()
    dialog = SettingsDialog(
        current_path=["C:/Books"],
        auto_check=False,
        opus_workers=2,
        subtitle_target_lang="en",
        subtitle_translation_provider="google",
        appearance_kwargs={
            "current_accent": "#123456",
            "default_accent": "#018574",
        },
        initial_tab=0,
    )

    previews = []
    dialog.appearance_preview.connect(lambda *args: previews.append(args[0]))
    dialog.appearance_widget.accent_hex_input.setText("#654321")
    assert dialog.appearance_widget.current_accent == "#654321"

    dialog.reject()
    assert dialog.appearance_widget.current_accent == "#123456"
    assert previews[-1] == "#123456"

    dialog2 = SettingsDialog(
        current_path=["C:/Books"],
        auto_check=True,
        opus_workers=8,
        subtitle_target_lang="ru",
        subtitle_translation_provider="freedict",
        appearance_kwargs={
            "current_accent": "#654321",
            "default_accent": "#018574",
        },
    )

    saved_paths = []
    saved_appearance = []
    saved_lang = []
    dialog2.paths_saved.connect(lambda all_p, exc_p: saved_paths.append((all_p, exc_p)))
    dialog2.appearance_saved.connect(lambda *args: saved_appearance.append(args[0]))
    dialog2.subtitle_target_lang_changed.connect(lambda lang: saved_lang.append(lang))

    dialog2.on_save()
    QApplication.processEvents()

    assert saved_paths == [(["C:/Books"], [])]
    assert saved_appearance == ["#654321"]
    assert saved_lang == ["ru"]


def test_unified_settings_grid_title_lines_and_author_narrator_sizes():
    _get_app()
    dialog = SettingsDialog(
        current_path=["C:/Books"],
        appearance_kwargs={
            "current_grid_title_max_lines": 3,
            "default_grid_title_max_lines": 5,
            "current_grid_title_font_size": 15,
            "default_grid_title_font_size": 13,
            "current_grid_author_font_size": 14,
            "default_grid_author_font_size": 12,
            "current_grid_narrator_font_size": 13,
            "default_grid_narrator_font_size": 12,
        },
        initial_tab=3,
    )

    aw = dialog.appearance_widget
    assert aw.grid_title_lines_slider.value() == 3
    assert aw.grid_title_lines_label.text() == "3"
    assert aw.grid_title_size_slider.value() == 15
    assert aw.grid_title_size_label.text() == "15 px"
    assert aw.grid_author_size_slider.value() == 14
    assert aw.grid_author_size_label.text() == "14 px"
    assert aw.grid_narrator_size_slider.value() == 13
    assert aw.grid_narrator_size_label.text() == "13 px"

    # Change values via sliders
    aw.grid_title_lines_slider.setValue(7)
    aw.grid_title_size_slider.setValue(18)
    aw.grid_author_size_slider.setValue(16)
    aw.grid_narrator_size_slider.setValue(15)

    gs = dialog.get_grid_settings()
    assert gs["grid_title_max_lines"] == 7
    assert gs["grid_title_font_size"] == 18
    assert gs["grid_author_font_size"] == 16
    assert gs["grid_narrator_font_size"] == 15

    # Reset to defaults
    dialog.default_btn.click()
    gs_def = dialog.get_grid_settings()
    assert gs_def["grid_title_max_lines"] == 5
    assert gs_def["grid_title_font_size"] == 13
    assert gs_def["grid_author_font_size"] == 12
    assert gs_def["grid_narrator_font_size"] == 12

    # Reject reverts to original
    dialog.reject()
    gs_orig = dialog.get_grid_settings()
    assert gs_orig["grid_title_max_lines"] == 3
    assert gs_orig["grid_title_font_size"] == 15
    assert gs_orig["grid_author_font_size"] == 14
    assert gs_orig["grid_narrator_font_size"] == 13
