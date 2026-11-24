"""Characterization tests for StyleManager and QSS themes (Section 3.0 Safety Net)."""

import os

from PyQt6.QtGui import QColor, QFont
from PyQt6.QtWidgets import QApplication

from styles import StyleManager


def _ensure_qapp():
    app = QApplication.instance()
    if app is None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        app = QApplication([])
    return app


def test_style_manager_loads_default_vars_and_qss():
    path = StyleManager.get_theme_path("dark")
    assert path.exists(), f"Missing QSS file at {path}"

    default_vars = StyleManager.get_default_vars("dark")
    assert isinstance(default_vars, dict)
    assert len(default_vars) > 0

    qss = StyleManager.get_style(path)
    assert isinstance(qss, str) and len(qss) > 100

    overridden = StyleManager.get_style(path, overrides={"accent": "#FF00AA"})
    assert "#FF00AA" in overridden


def test_style_manager_apply_style_and_theme_properties():
    app = _ensure_qapp()
    StyleManager._proxy_widgets.clear()
    StyleManager._property_cache.clear()
    StyleManager.init(app)
    StyleManager.apply_style(app, theme="dark")

    for prop_name in (
        "delegate_title",
        "delegate_meta",
        "delegate_progress_bg",
        "delegate_progress_fill",
    ):
        font, color = StyleManager.get_theme_property(prop_name)
        assert isinstance(font, QFont)
        assert isinstance(color, QColor)
        assert color.isValid()
