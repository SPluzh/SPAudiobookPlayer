from unittest.mock import MagicMock, patch
from PyQt6.QtCore import QRectF
from PyQt6.QtGui import QImage, QPainter, QShowEvent
from PyQt6.QtWidgets import QMainWindow

from library_list import MultiLineDelegate
from main import AudiobookPlayerWindow
from styles import draw_reveal_outline


def _make_minimal_window(current_path):
    """Create an uninitialized AudiobookPlayerWindow stub with required attributes for showEvent."""
    win = AudiobookPlayerWindow.__new__(AudiobookPlayerWindow)
    QMainWindow.__init__(win)
    win.closeEvent = lambda event: event.accept()
    win._initial_reveal_done = False
    win.taskbar_progress = MagicMock()
    win.taskbar_progress.taskbar = None
    win.player = MagicMock()
    win.player.is_playing.return_value = False
    win.playback_controller = MagicMock()
    win.playback_controller.current_audiobook_path = current_path
    win.reveal_current_audiobook = MagicMock()
    return win


def test_show_event_reveals_current_audiobook_once():
    win = _make_minimal_window("Author/Book")
    try:
        with patch("main.QTimer.singleShot") as mock_single_shot:
            win.showEvent(QShowEvent())
            mock_single_shot.assert_called_once_with(0, win.reveal_current_audiobook)

            # Second showEvent should not schedule reveal again
            win.showEvent(QShowEvent())
            mock_single_shot.assert_called_once()
    finally:
        win.close()
        win.deleteLater()


def test_show_event_skips_reveal_when_no_current_audiobook():
    win = _make_minimal_window(None)
    try:
        with patch("main.QTimer.singleShot") as mock_single_shot:
            win.showEvent(QShowEvent())
            mock_single_shot.assert_not_called()
            assert win._initial_reveal_done is True
    finally:
        win.close()
        win.deleteLater()


def test_delegate_reveal_animation_lifecycle():
    delegate = MultiLineDelegate()
    assert hasattr(delegate, "mouse_pos")
    assert hasattr(delegate, "NESTING_COLORS")
    assert delegate.cover_cache is None
    assert delegate.cover_loader is None

    cover_cache = {}
    cover_loader = MagicMock()
    delegate.cover_cache = cover_cache
    delegate.cover_loader = cover_loader

    mock_tree = MagicMock()
    mock_viewport = MagicMock()
    mock_tree.viewport.return_value = mock_viewport

    delegate.start_reveal_animation("Author/Book", tree=mock_tree)
    assert delegate.reveal_path == "Author/Book"
    assert delegate._reveal_anim is not None

    delegate._on_reveal_anim_value(0.5)
    assert delegate.reveal_progress == 0.5
    mock_viewport.update.assert_called()

    delegate._on_reveal_anim_finished()
    assert delegate.reveal_path is None
    assert delegate.reveal_progress == 0.0
    assert delegate.cover_cache is cover_cache
    assert delegate.cover_loader is cover_loader


def test_draw_reveal_outline_renders_shimmer_and_snake_along_border():
    for style in ("shimmer", "snake", "both"):
        img = QImage(40, 40, QImage.Format.Format_ARGB32)
        img.fill(0)
        painter = QPainter(img)
        try:
            draw_reveal_outline(painter, QRectF(4, 4, 32, 32), 0.5, radius=7.0, style=style)
        finally:
            painter.end()

        # Verify at least one border pixel has visible alpha
        border_alphas = [img.pixelColor(x, 4).alpha() for x in range(4, 37)] + [
            img.pixelColor(36, y).alpha() for y in range(4, 37)
        ]
        assert max(border_alphas) > 0, f"Expected visible border pixels for style={style}"
