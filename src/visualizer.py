
from PyQt6.QtWidgets import QPushButton
from PyQt6.QtCore import QTimer, Qt, QRectF, QSize
from PyQt6.QtGui import QPainter, QColor, QBrush, QPen, QIcon
from typing import Optional
import math


def get_accent_color(default: str = "#018574") -> QColor:
    """Return the theme accent color for button animations, with a fallback."""
    try:
        from styles import StyleManager
        _, accent = StyleManager.get_theme_property("delegate_accent")
        if accent and accent.isValid():
            return QColor(accent)
    except Exception:
        pass
    return QColor(default)


def draw_indeterminate_bar(
    painter: QPainter,
    width: int,
    height: int,
    phase: float,
    color: QColor,
    track_color: Optional[QColor] = None,
) -> None:
    """Draw an indeterminate progress bar along the bottom edge of a button."""
    if width < 16 or height < 10:
        return

    bar_height = 3.0
    margin_x = 4.0
    track_w = width - margin_x * 2
    track_y = height - bar_height - 2.0
    radius = bar_height / 2.0

    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QBrush(track_color if track_color is not None else QColor(255, 255, 255, 40)))
    painter.drawRoundedRect(QRectF(margin_x, track_y, track_w, bar_height), radius, radius)

    indicator_w = max(12.0, track_w * 0.35)
    pos_ratio = 0.5 - 0.5 * math.cos(phase * 2.0 * math.pi)
    indicator_x = margin_x + pos_ratio * (track_w - indicator_w)

    painter.setBrush(QBrush(color))
    painter.drawRoundedRect(QRectF(indicator_x, track_y, indicator_w, bar_height), radius, radius)


class VisualizerButton(QPushButton):
    """
    A QPushButton that renders a real-time frequency spectrum visualization 
    as its background.
    """
    def __init__(self, parent=None, fps=30):
        super().__init__(parent)
        self.player = None
        self.fps = fps
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.update_visualization)
        
        self.bar_count = 20  # Fewer bars for a button
        self.bar_color = QColor("#CCCCCC")
        self.bar_color.setAlpha(180) # Slightly transparent
        self.decay = [0.0] * self.bar_count
        self.decay_speed = 0.2
        self.visualizer_enabled = True
        self._loading = False
        self._loading_phase = 0.0
        self._loading_color = QColor("#018574")
        
        # Start animation
        self.timer.start(1000 // self.fps)
        
    def set_player(self, player):
        self.player = player

    def set_loading(self, loading: bool):
        """Show or hide indeterminate loading progress bar at the bottom of the button."""
        loading = bool(loading)
        if self._loading == loading:
            return
        self._loading = loading
        self._loading_phase = 0.0
        if loading:
            self._loading_color = get_accent_color()
        self.update()

    def stop(self):
        """Stop animation timer"""
        if hasattr(self, "timer") and self.timer:
            self.timer.stop()
        
    def update_visualization(self):
        if self._loading and self.isVisible():
            self._loading_phase = (self._loading_phase + 0.03) % 1.0
            self.update()

        if not getattr(self, 'visualizer_enabled', True):
            if any(x > 0.01 for x in self.decay):
                self.decay = [0.0] * self.bar_count
                self.update()
            return

        if self.isVisible() and self.player and self.player.is_playing():
             self.update()
        elif self.player and not self.player.is_playing():
             # Ensure we clear the vis when stopped
             if any(x > 0.01 for x in self.decay):
                 self.update()
            
    def paintEvent(self, event):
        # 1. Run standard button painting (background, border, etc.)
        # We can either let super() paint first, or replace it.
        # Let's let super() paint everything (including icon), but we want vis BEHIND icon.
        # So we should paint vis first, then call super() but super() might draw background over it.
        # Actually, standard QPushButton paints background. 
        # Best approach: Paint our own background + vis, then call standard paint for Icon/Text?
        # Or just paint vis on top of background? 
        
        # Let's try:
        # 1. Custom paint background (if needed)
        # 2. Paint Vis
        # 3. Call super().paintEvent(event) ? No, super will draw background over.
        
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        
        # Draw styling (simulated from stylesheet or just simple)
        # Since we use QSS, we might want to respect it. 
        # But for valid QSS background + custom painting, it's tricky.
        # Let's draw the visualization *over* the button background but *under* the icon.
        
        # To do this correctly with QSS:
        # We invoke the style to draw the Control (background/border)
        opt = self.initStyleOption_()
        self.style().drawControl(Qt.Style.CE_PushButton, opt, painter, self)
        
        # Now draw visualization
        if self.player and self.player.is_playing():
            self.draw_spectrum(painter)
            
        # Now draw the Icon manually (to ensure it's on top)
        # The style().drawControl already drew the icon if we didn't mask it.
        # But since we drew spectrum AFTER drawControl, we might be drawing over the icon?
        # No, Audio spectrum is usually at bottom or full fill? 
        
        # Wait, if we use drawControl, it draws EVERYTHING (Background + Icon + Text).
        # So if we draw spectrum AFTER, it is ON TOP of Icon. bad.
        # If we draw spectrum BEFORE, drawControl (Background) overwrites it.
        
        # Solution:
        # 1. Draw spectrum.
        # 2. Draw Icon manually.
        # But we lose the nice QSS background styling unless we replicate it or assume transparent background.
        
        # Alternative: 
        # Use a transparent background for the button in QSS, paint our own background + spectrum, then draw Icon.
        pass # Replaced by actual code below

    def paintEvent(self, event):
        # 1. Let standard button paint itself first (Background, Border, Icon, Text)
        super().paintEvent(event)
        
        # 2. Draw spectrum visualization OVER background but potentially UNDER content needed?
        # Since super() paints everything, we are painting ON TOP of everything (including text/icon).
        # We will re-paint the icon at the end to ensure it's visible.
        
        draw_vis = getattr(self, 'visualizer_enabled', True) and self.player and self.player.is_playing()
        if draw_vis or self._loading:
            painter = QPainter(self)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            try:
                if draw_vis:
                    self.draw_spectrum(painter)

                    # 3. Re-draw icon to be on top of spectrum
                    if not self.icon().isNull():
                        icon = self.icon()
                        rect = self.rect()
                        size = self.iconSize()

                        # Center icon
                        x = (rect.width() - size.width()) // 2
                        y = (rect.height() - size.height()) // 2

                        # Get correct state
                        mode = QIcon.Mode.Normal
                        if not self.isEnabled():
                            mode = QIcon.Mode.Disabled
                        elif self.isDown():
                            mode = QIcon.Mode.Selected

                        icon.paint(painter, x, y, size.width(), size.height(), Qt.AlignmentFlag.AlignCenter, mode)

                if self._loading:
                    self.draw_loading_bar(painter)
            finally:
                painter.end()

    def draw_loading_bar(self, painter: QPainter):
        """Draw an indeterminate progress bar along the bottom edge of the button."""
        draw_indeterminate_bar(
            painter, self.width(), self.height(), self._loading_phase, self._loading_color
        )
                
    def draw_spectrum(self, painter):
        # Get FFT data
        data = self.player.get_spectrum()
        if not data:
            return
            
        width = self.width()
        height = self.height()
        mid_y = height / 2
        
        useful_data = data[:100] # less bins for button
        step = len(useful_data) / self.bar_count
        
        current_levels = []
        for i in range(self.bar_count):
            idx = int(i * step)
            val = useful_data[idx] 
            boosted = math.sqrt(val) * 3 
            
            if boosted > self.decay[i]:
                self.decay[i] = boosted
            else:
                self.decay[i] = max(0, self.decay[i] - self.decay_speed)
            current_levels.append(self.decay[i])

        # Draw centered bars
        bar_width = width / self.bar_count
        gap = 1
        draw_width = max(1, bar_width - gap)
        
        painter.setBrush(QBrush(self.bar_color))
        painter.setPen(Qt.PenStyle.NoPen)
        
        for i, val in enumerate(current_levels):
            # Scale to button height
            pixel_height = min(height, val * height * 0.8)
            
            # Center mirrored
            y = mid_y - (pixel_height / 2)
            x = i * bar_width + (gap / 2)
            
            painter.drawRoundedRect(QRectF(x, y, draw_width, pixel_height), 1, 1)

    # Helper for paintEvent to use Style
    def initStyleOption_(self):
        # Create a QStyleOptionButton initialized from this widget
        from PyQt6.QtWidgets import QStyleOptionButton
        opt = QStyleOptionButton()
        opt.initFrom(self)
        opt.text = self.text()
        opt.icon = self.icon()
        opt.iconSize = self.iconSize()
        return opt
