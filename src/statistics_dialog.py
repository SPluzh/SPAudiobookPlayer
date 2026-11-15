"""
Statistics Dialog Module
Displays listening statistics with GitHub-style heatmap visualization.
"""

from datetime import datetime, timedelta
from typing import Dict, Optional, Tuple

from pathlib import Path
from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, 
    QWidget, QGridLayout, QFrame, QScrollArea, QApplication,
    QPushButton, QButtonGroup
)
from PyQt6.QtCore import Qt, QRect, QPoint, QSize, QRectF, QTimer
from PyQt6.QtGui import QPainter, QColor, QFont, QPen, QBrush, QPixmap, QIcon, QPainterPath

from translations import tr, trf
from styles import StyleManager
from utils import load_icon, get_base_path, format_duration, get_icon




class HeatmapToolTip(QFrame):
    """Custom tooltip popup for HeatmapWidget showing detailed daily breakdown"""
    
    def __init__(self, parent=None):
        super().__init__(parent, Qt.WindowType.ToolTip | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setObjectName("heatmapTooltip")
        self.setMinimumWidth(280)
        self.setMaximumWidth(280)
        
        # UI Layout
        self.main_layout = QVBoxLayout(self)
        self.main_layout.setContentsMargins(10, 10, 10, 10)
        self.main_layout.setSpacing(6)
        
        # Header: Date & Total time
        self.header_layout = QHBoxLayout()
        self.header_layout.setSpacing(15)
        
        self.date_label = QLabel(self)
        self.date_label.setObjectName("tooltipDate")
        
        self.total_label = QLabel(self)
        self.total_label.setObjectName("tooltipTotal")
        self.total_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        
        self.header_layout.addWidget(self.date_label)
        self.header_layout.addStretch()
        self.header_layout.addWidget(self.total_label)
        self.main_layout.addLayout(self.header_layout)
        
        # Separator line
        self.separator = QFrame(self)
        self.separator.setObjectName("tooltipSeparator")
        self.separator.setFrameShape(QFrame.Shape.HLine)
        self.separator.setFrameShadow(QFrame.Shadow.Plain)
        self.main_layout.addWidget(self.separator)
        
        # Track active row widgets directly in main_layout to avoid nested layout caching lag
        self.book_row_widgets = []
        
    def _format_duration(self, seconds: float) -> str:
        hours = int(seconds // 3600)
        minutes = int((seconds % 3600) // 60)
        secs = int(seconds % 60)
        
        parts = []
        if hours > 0:
            parts.append(f"{hours}{tr('statistics.hours')}")
        if minutes > 0 or hours > 0:
            parts.append(f"{minutes}{tr('statistics.minutes')}")
        if hours == 0 and minutes == 0:
            parts.append(f"{secs}{tr('statistics.seconds')}")
            
        return " ".join(parts)

    def update_content(self, date_str: str, total_seconds: float, daily_books: list):
        """Update tooltip content with date, total time, and per-book list"""
        # Format Date
        try:
            date_obj = datetime.strptime(date_str, "%Y-%m-%d")
            month_names = {
                1: tr("statistics.jan"), 2: tr("statistics.feb"), 3: tr("statistics.mar"),
                4: tr("statistics.apr"), 5: tr("statistics.may"), 6: tr("statistics.jun"),
                7: tr("statistics.jul"), 8: tr("statistics.aug"), 9: tr("statistics.sep"),
                10: tr("statistics.oct"), 11: tr("statistics.nov"), 12: tr("statistics.dec")
            }
            month_str = month_names.get(date_obj.month, "")
            formatted_date = f"{date_obj.day} {month_str} {date_obj.year}"
        except Exception:
            formatted_date = date_str
            
        self.date_label.setText(formatted_date)
        
        # Format Total Time
        total_time_str = self._format_duration(total_seconds)
        self.total_label.setText(total_time_str)
        
        # Determine target number of row widgets needed
        if not daily_books or total_seconds == 0:
            target_data = [(tr("statistics.no_data"), "")]
        else:
            target_data = []
            for book in daily_books:
                # Book name (Title on line 1, Author on line 2)
                author = book.get('author')
                title = book.get('title')
                if author and title:
                    display_name = f"{title}\n{author}"
                elif title:
                    display_name = title
                elif author:
                    display_name = f"{book.get('audiobook_name', tr('delegate.no_title'))}\n{author}"
                else:
                    display_name = book.get('audiobook_name') or tr('delegate.no_title')
                
                book_seconds = book.get('total_seconds', 0.0)
                duration_str = self._format_duration(book_seconds)
                target_data.append((display_name, duration_str))
                
        # Ensure we have enough widgets in our pool (self.book_row_widgets)
        while len(self.book_row_widgets) < len(target_data):
            row_widget = QWidget(self)
            row_widget.setObjectName("tooltipBookRow")
            row_lay = QHBoxLayout(row_widget)
            row_lay.setContentsMargins(0, 0, 0, 0)
            row_lay.setSpacing(15)
            row_lay.setAlignment(Qt.AlignmentFlag.AlignTop)
            
            title_lbl = QLabel(row_widget)
            title_lbl.setObjectName("tooltipBookTitle")
            title_lbl.setWordWrap(True)
            
            time_lbl = QLabel(row_widget)
            time_lbl.setObjectName("tooltipBookTime")
            time_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop)
            
            row_lay.addWidget(title_lbl, 1)  # Stretch factor 1 - takes available space
            row_lay.addWidget(time_lbl, 0)  # Stretch factor 0 - minimal space
            
            # Store references directly on row_widget to avoid costly findChild queries
            row_widget.title_lbl = title_lbl
            row_widget.time_lbl = time_lbl
            
            self.main_layout.addWidget(row_widget)
            self.book_row_widgets.append(row_widget)
            
        # Update and show required widgets
        for i, (display_name, duration_str) in enumerate(target_data):
            widget = self.book_row_widgets[i]
            widget.title_lbl.setText(display_name)
            widget.time_lbl.setText(duration_str)
            widget.time_lbl.setVisible(bool(duration_str))
            widget.show()
            
        # Hide any unused widgets in the pool
        for i in range(len(target_data), len(self.book_row_widgets)):
            self.book_row_widgets[i].hide()
            
        # Force complete size recalculation with fixed width
        self.setFixedWidth(280)
        self.updateGeometry()
        QApplication.processEvents()
        self.adjustSize()


class HeatmapWidget(QWidget):
    """GitHub-style heatmap widget showing daily listening activity"""
    
    def __init__(self, heatmap_data: Dict[str, float], db_manager=None, parent=None, year: Optional[int] = None):
        """Initialize heatmap widget
        
        Args:
            heatmap_data: Dictionary mapping date strings to seconds listened
            db_manager: DatabaseManager instance
            parent: Parent widget
            year: Selected year (None or current year uses rolling 52 weeks)
        """
        super().__init__(parent)
        self.heatmap_data = heatmap_data
        self.db = db_manager
        self.selected_year = year
        self.db_cache = {}
        self.cell_size = 12
        self.cell_spacing = 2
        self.margin_left = 30
        self.margin_top = 15
        self.margin_bottom = 10
        
        # Calculate max value for color intensity
        self.max_seconds = max(heatmap_data.values()) if heatmap_data else 0
        
        # Prepare grid data (7 rows x 52-53 weeks)
        self.grid_data = self._prepare_grid_data()
        
        # Calculate widget size (reserve 53 weeks so switching years doesn't shift layout)
        width = self.margin_left + 53 * (self.cell_size + self.cell_spacing) + 20
        height = self.margin_top + 7 * (self.cell_size + self.cell_spacing) + self.margin_bottom + 20
        
        self.setMinimumSize(width, height)
        self.setMaximumHeight(height)
        
        # Tooltip
        self.setMouseTracking(True)
        self.hovered_cell = None
        
        # Single-shot timer to debounce tooltip showing and avoid flickering/lag
        self.tooltip_timer = QTimer(self)
        self.tooltip_timer.setSingleShot(True)
        self.tooltip_timer.timeout.connect(self._on_tooltip_timer)
        self.pending_tooltip_data = None
        
        # Pre-cache all daily stats for the displayed range at once to avoid synchronous DB queries on hover
        self._precache_daily_stats()

    def set_data(self, heatmap_data: Dict[str, float], year: Optional[int] = None):
        """Update heatmap data and selected year, then repaint"""
        self.heatmap_data = heatmap_data
        self.selected_year = year
        self.max_seconds = max(heatmap_data.values()) if heatmap_data else 0
        self.hovered_cell = None
        self.pending_tooltip_data = None
        self.tooltip_timer.stop()
        if hasattr(self, 'custom_tooltip') and self.custom_tooltip:
            self.custom_tooltip.hide()

        self.grid_data = self._prepare_grid_data()
        self._precache_daily_stats()
        self.update()

    def _precache_daily_stats(self):
        """Pre-cache daily book breakdown for all dates in grid_data"""
        self.db_cache = {}
        if not (self.grid_data and self.grid_data[0] and self.db):
            return
        try:
            first_cell = None
            last_cell = None
            for col in range(len(self.grid_data[0])):
                for row in range(7):
                    cell = self.grid_data[row][col]
                    if cell and cell[1] >= 0:
                        if first_cell is None:
                            first_cell = cell[0]
                        last_cell = cell[0]

            today_str = datetime.now().date().strftime('%Y-%m-%d')
            if first_cell and last_cell:
                end_date = min(last_cell, today_str)
                all_stats = self.db.get_daily_stats(start_date=first_cell, end_date=end_date)
                for stat in all_stats:
                    d_str = stat.get('date')
                    if d_str not in self.db_cache:
                        self.db_cache[d_str] = []
                    self.db_cache[d_str].append(stat)

                for d_str in self.db_cache:
                    self.db_cache[d_str].sort(key=lambda x: x.get('total_seconds', 0.0), reverse=True)
        except Exception as e:
            print(f"Error pre-caching heatmap stats: {e}")
        
    def _prepare_grid_data(self) -> list:
        """Prepare 2D grid data for rendering (7 rows x 52-53 weeks)."""
        today = datetime.now().date()
        is_rolling = self.selected_year is None or self.selected_year == today.year

        if is_rolling:
            # End on the Sunday of the current week, show 52 weeks
            days_to_sunday = 6 - today.weekday()
            grid_end = today + timedelta(days=days_to_sunday)
            num_weeks = 52
            grid_start = grid_end - timedelta(weeks=num_weeks) + timedelta(days=1)
        else:
            # Specific calendar year: Monday of Jan 1's week to Sunday of Dec 31's week
            jan_1 = datetime(self.selected_year, 1, 1).date()
            dec_31 = datetime(self.selected_year, 12, 31).date()
            grid_start = jan_1 - timedelta(days=jan_1.weekday())
            grid_end = dec_31 + timedelta(days=(6 - dec_31.weekday()))
            num_weeks = ((grid_end - grid_start).days + 1) // 7
        
        # Initialize grid
        grid = [[None] * num_weeks for _ in range(7)]
        
        # Fill grid
        current_date = grid_start
        for week in range(num_weeks):
            for day in range(7):
                date_str = current_date.strftime('%Y-%m-%d')
                in_range = current_date <= today if is_rolling else (
                    current_date.year == self.selected_year and current_date <= today
                )
                
                if in_range:
                    seconds = self.heatmap_data.get(date_str, 0.0)
                    grid[day][week] = (date_str, seconds)
                else:
                    # Future dates or padding dates outside selected year (remain empty)
                    grid[day][week] = (date_str, -1.0)
                    
                current_date += timedelta(days=1)
        
        return grid
    
    def _get_cell_color(self, seconds: float) -> QColor:
        """Calculate cell color based on listening time
        
        Args:
            seconds: Seconds listened on this day
            
        Returns:
            QColor for the cell
        """
        # Get theme colors
        try:
            _, theme_accent = StyleManager.get_theme_property("delegate_accent")
            if not theme_accent or not isinstance(theme_accent, QColor):
                theme_accent = QColor("#018574")  # Fallback
        except:
            theme_accent = QColor("#018574")
        
        if seconds < 0:
            # Future date - transparent
            return QColor(0, 0, 0, 0)
            
        if seconds == 0:
            # No activity - background matching grid
            return QColor(45, 45, 45) # Subtle contrast
        
        # Calculate intensity (0.0 - 1.0)
        intensity = seconds / self.max_seconds if self.max_seconds > 0 else 0
        
        # Map intensity to 5 discrete levels for better visual distinction
        color = QColor(theme_accent)
        if intensity <= 0.2:
            alpha = 60
        elif intensity <= 0.4:
            alpha = 110
        elif intensity <= 0.6:
            alpha = 160
        elif intensity <= 0.8:
            alpha = 210
        else:
            # Level 5: Top 20% - Radical brightness jump
            color = color.lighter(120)
            alpha = 255
            
        color.setAlpha(alpha)
        return color
    
    def paintEvent(self, event):
        """Paint the heatmap grid"""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        
        if not self.grid_data:
            return
            
        # Get label color from theme
        try:
            _, label_color = StyleManager.get_theme_property("delegate_title")
        except:
            label_color = QColor(204, 204, 204)
        
        # Draw cells
        for row in range(7):
            for col in range(len(self.grid_data[row])):
                cell_data = self.grid_data[row][col]
                if cell_data is None:
                    continue
                
                date_str, seconds = cell_data
                
                # Calculate cell position
                x = self.margin_left + col * (self.cell_size + self.cell_spacing)
                y = self.margin_top + row * (self.cell_size + self.cell_spacing)
                
                # Get cell color
                color = self._get_cell_color(seconds)
                
                # Draw cell
                painter.fillRect(x, y, self.cell_size, self.cell_size, color)
                
                # Draw border for hovered cell
                if self.hovered_cell == (row, col):
                    painter.setPen(QPen(QColor(255, 255, 255, 100), 1))
                    painter.drawRect(x, y, self.cell_size, self.cell_size)
        
        # Draw day labels (Mon, Wed, Fri)
        painter.setPen(label_color)
        font = QFont()
        font.setPixelSize(9)
        painter.setFont(font)
        
        day_labels = [tr("statistics.mon"), "", tr("statistics.wed"), "", tr("statistics.fri"), "", tr("statistics.sun")]
        for row, label in enumerate(day_labels):
            if label:
                y = self.margin_top + row * (self.cell_size + self.cell_spacing) + self.cell_size // 2 + 3
                painter.drawText(5, y, label)
        
        # Draw month labels
        self._draw_month_labels(painter, label_color)
        
        # Draw legend
        self._draw_legend(painter, label_color)
    
    def _draw_month_labels(self, painter: QPainter, label_color: QColor):
        """Draw month labels above the heatmap with year indicator"""
        if not self.grid_data or not self.grid_data[0]:
            return
        
        painter.setPen(label_color)
        font = QFont()
        font.setPixelSize(9)
        painter.setFont(font)
        
        current_month = None
        month_names = {
            1: tr("statistics.jan_short"), 2: tr("statistics.feb_short"), 3: tr("statistics.mar_short"),
            4: tr("statistics.apr_short"), 5: tr("statistics.may_short"), 6: tr("statistics.jun_short"),
            7: tr("statistics.jul_short"), 8: tr("statistics.aug_short"), 9: tr("statistics.sep_short"),
            10: tr("statistics.oct_short"), 11: tr("statistics.nov_short"), 12: tr("statistics.dec_short")
        }
        
        num_cols = len(self.grid_data[0])
        today = datetime.now().date()
        is_rolling = self.selected_year is None or self.selected_year == today.year
        for col in range(num_cols):
            # Check any valid day of the week to see if a new month starts here
            month_found = None
            year_found = None
            for row in range(7):
                cell_data = self.grid_data[row][col]
                if cell_data and cell_data[1] >= 0:
                    date_obj = datetime.strptime(cell_data[0], '%Y-%m-%d')
                    if date_obj.month != current_month:
                        month_found = date_obj.month
                        year_found = date_obj.year
                        break
            
            if month_found is not None:
                current_month = month_found
                # Skip drawing the current month of last year on the far left in rolling mode
                if is_rolling and col == 0 and month_found == today.month:
                    continue
                # Add year to the label (e.g., "Янв 24")
                label = f"{month_names.get(current_month, '')} {str(year_found)[2:]}"
                
                x = self.margin_left + col * (self.cell_size + self.cell_spacing)
                
                # Prevent the last label from going off-screen
                if col > num_cols - 4:
                    x -= 20
                
                y = self.margin_top - 5
                painter.drawText(x, y, label)
    
    def _draw_legend(self, painter: QPainter, label_color: QColor):
        """Draw color legend at the bottom"""
        painter.setPen(label_color)
        font = QFont()
        font.setPixelSize(9)
        painter.setFont(font)
        
        legend_y = self.margin_top + 7 * (self.cell_size + self.cell_spacing) + 10
        legend_x = self.margin_left
        
        # "Less" label
        painter.drawText(legend_x, legend_y + 10, tr("statistics.less"))
        legend_x += 40
        
        # Color boxes (0, L1, L2, L3, L4, L5)
        for level in [0, 0.1, 0.3, 0.5, 0.7, 0.9]:
            seconds = level * self.max_seconds
            color = self._get_cell_color(seconds)
            painter.fillRect(legend_x, legend_y, self.cell_size, self.cell_size, color)
            legend_x += self.cell_size + self.cell_spacing
        
        # "More" label
        legend_x += 5
        painter.drawText(legend_x, legend_y + 10, tr("statistics.more"))
    
    def mouseMoveEvent(self, event):
        """Handle mouse move for tooltip"""
        pos = event.pos()
        
        # Calculate row and col in grid using division to avoid dead zones in cell spacing
        col = (pos.x() - self.margin_left) // (self.cell_size + self.cell_spacing)
        row = (pos.y() - self.margin_top) // (self.cell_size + self.cell_spacing)
        
        num_weeks = len(self.grid_data[0]) if self.grid_data else 52
        if 0 <= row < 7 and 0 <= col < num_weeks:
            cell_data = self.grid_data[row][col]
            if cell_data and cell_data[1] >= 0:
                date_str, seconds = cell_data
                if self.hovered_cell != (row, col):
                    self.hovered_cell = (row, col)
                    self.pending_tooltip_data = (date_str, seconds)
                    self.tooltip_timer.start(20)  # Debounce with a short 20ms delay
                    self.update()
                return
        
        if self.hovered_cell is not None:
            self.hovered_cell = None
            self.pending_tooltip_data = None
            self.tooltip_timer.stop()
            if hasattr(self, 'custom_tooltip') and self.custom_tooltip:
                self.custom_tooltip.hide()
            self.update()
            
    def leaveEvent(self, event):
        """Hide custom tooltip when mouse leaves the widget"""
        # Double check if mouse is really outside the widget boundaries
        # This prevents false leaveEvents triggered by OS window mapping
        cursor_pos = self.mapFromGlobal(self.cursor().pos())
        if self.rect().contains(cursor_pos):
            return
            
        if self.hovered_cell is not None:
            self.hovered_cell = None
            self.pending_tooltip_data = None
            self.tooltip_timer.stop()
            if hasattr(self, 'custom_tooltip') and self.custom_tooltip:
                self.custom_tooltip.hide()
            self.update()
            
    def _show_tooltip(self, date_str: str, seconds: float):
        """Show custom floating tooltip for a cell"""
        if seconds < 0:
            if hasattr(self, 'custom_tooltip') and self.custom_tooltip:
                self.custom_tooltip.hide()
            return
            
        # Get books breakdown directly from cache (never query DB here)
        if seconds == 0:
            daily_books = []
        else:
            daily_books = self.db_cache.get(date_str, [])
                
        # Initialize tooltip if not already done
        if not hasattr(self, 'custom_tooltip') or not self.custom_tooltip:
            self.custom_tooltip = HeatmapToolTip(self.window())
            
        self.custom_tooltip.update_content(date_str, seconds, daily_books)
        
        # Force complete layout recalculation with event processing
        self.custom_tooltip.updateGeometry()
        QApplication.processEvents()  # Process all pending layout events
        self.custom_tooltip.layout().activate()
        self.custom_tooltip.adjustSize()
        QApplication.processEvents()  # Ensure size is applied before positioning
        
        # Position the tooltip
        if not self.hovered_cell:
            return
            
        row, col = self.hovered_cell
        cell_x = self.margin_left + col * (self.cell_size + self.cell_spacing)
        cell_y = self.margin_top + row * (self.cell_size + self.cell_spacing)
        
        # Convert local coordinate to global coordinate
        global_pos = self.mapToGlobal(QPoint(cell_x, cell_y))
        
        tooltip_width = self.custom_tooltip.width()
        tooltip_height = self.custom_tooltip.height()
        
        # Default: position above and to the right of the cell to avoid obscuring the cursor
        tooltip_x = global_pos.x() + self.cell_size + 10
        tooltip_y = global_pos.y() - tooltip_height - 10
        
        # Screen boundary checks
        screen = self.screen()
        if screen:
            screen_geom = screen.availableGeometry()
            
            # If goes off the right edge, position to the left of the cell instead
            if tooltip_x + tooltip_width > screen_geom.right():
                tooltip_x = global_pos.x() - tooltip_width - 10
                
            # Keep within horizontal screen bounds
            tooltip_x = max(screen_geom.left(), min(tooltip_x, screen_geom.right() - tooltip_width))
            
            # If goes off the top edge, position below the cell instead
            if tooltip_y < screen_geom.top():
                tooltip_y = global_pos.y() + self.cell_size + 10
                
            # Keep within vertical screen bounds
            tooltip_y = max(screen_geom.top(), min(tooltip_y, screen_geom.bottom() - tooltip_height))
                
        self.custom_tooltip.move(tooltip_x, tooltip_y)
        self.custom_tooltip.show()

    def _on_tooltip_timer(self):
        """Timer callback to show tooltip with dynamic cell data after debouncing"""
        if self.pending_tooltip_data and self.hovered_cell:
            date_str, seconds = self.pending_tooltip_data
            self._show_tooltip(date_str, seconds)


class CoverWithProgress(QWidget):
    """Custom cover widget that renders a cover image and a progress bar below it"""
    def __init__(self, progress_percent: int = 0, parent=None):
        super().__init__(parent)
        self.progress_percent = progress_percent
        self.setFixedSize(75, 82)  # 75px width, 82px height (75 cover + 3 gap + 4 pb)
        self._pixmap = None
        self._icon = None
        
    def setPixmap(self, pixmap_or_icon):
        if isinstance(pixmap_or_icon, QIcon):
            self._icon = pixmap_or_icon
            self._pixmap = None
        else:
            self._pixmap = pixmap_or_icon
            self._icon = None
        self.update()
        
    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        
        # 1. Draw Cover Image (top 75x75)
        cover_rect = QRectF(0, 0, 75, 75)
        path = QPainterPath()
        path.addRoundedRect(cover_rect, 3.0, 3.0)
        
        painter.save()
        painter.setClipPath(path)
        if self._icon and not self._icon.isNull():
            # Pixel-perfect High-DPI rendering:
            # Query the pixmap at the exact physical resolution and set its device pixel ratio
            dpr = self.devicePixelRatioF()
            physical_size = int(75 * dpr)
            pixmap = self._icon.pixmap(physical_size, physical_size)
            pixmap.setDevicePixelRatio(dpr)
            painter.drawPixmap(QRect(0, 0, 75, 75), pixmap)
        elif self._pixmap and not self._pixmap.isNull():
            painter.drawPixmap(QRect(0, 0, 75, 75), self._pixmap)
        painter.restore()
        
        # 2. Draw Progress Bar below cover (Y starts at 78, height is 4)
        pb_rect = QRectF(0, 78, 75, 4)
        
        # Background
        _, bg_color = StyleManager.get_theme_property("overlay_progress_bg")
        painter.fillRect(pb_rect, bg_color)
        
        # Fill
        fill_w = pb_rect.width() * min(100, max(0, self.progress_percent)) / 100.0
        if fill_w > 0:
            fill_rect = QRectF(pb_rect.left(), pb_rect.top(), fill_w, pb_rect.height())
            _, primary_color = StyleManager.get_theme_property("delegate_accent")
            painter.fillRect(fill_rect, primary_color)


class BookListScrollArea(QScrollArea):
    """Custom scroll area that scrolls to align with child items (month headers or book rows) on wheel events"""
    
    def wheelEvent(self, event):
        delta = event.angleDelta().y()
        if delta != 0:
            scrollbar = self.verticalScrollBar()
            widget = self.widget()
            if not widget or not widget.layout():
                super().wheelEvent(event)
                return
                
            layout = widget.layout()
            positions = []
            for i in range(layout.count()):
                item = layout.itemAt(i)
                w = item.widget()
                if w and w.isVisible():
                    positions.append(w.geometry().top())
            
            if not positions:
                super().wheelEvent(event)
                return
                
            positions = sorted(list(set(positions)))
            current_val = scrollbar.value()
            epsilon = 4  # small buffer to account for rounding errors
            
            # Calculate how many standard steps to scroll
            num_steps = max(1, abs(int(delta / 120.0)))
            
            if delta < 0:
                # Scroll down (scrollbar value increases)
                candidates = [p for p in positions if p > current_val + epsilon]
                if candidates:
                    target_index = min(len(candidates) - 1, num_steps - 1)
                    scrollbar.setValue(candidates[target_index])
                else:
                    scrollbar.setValue(scrollbar.value() + 103 * num_steps)
            else:
                # Scroll up (scrollbar value decreases)
                candidates = [p for p in positions if p < current_val - epsilon]
                if candidates:
                    candidates.reverse()
                    target_index = min(len(candidates) - 1, num_steps - 1)
                    scrollbar.setValue(candidates[target_index])
                else:
                    scrollbar.setValue(0)
            
            event.accept()
        else:
            super().wheelEvent(event)


class StatisticsDialog(QDialog):
    """Dialog displaying listening statistics with heatmap"""
    
    def __init__(self, parent, db_manager):
        """Initialize statistics dialog
        
        Args:
            parent: Parent widget
            db_manager: DatabaseManager instance
        """
        super().__init__(parent)
        self.db = db_manager
        
        self.setWindowTitle(tr("statistics.title"))
        self.setMinimumSize(900, 600)
        
        # Load data (52 weeks = 364 days)
        self.available_years = self.db.get_available_listening_years()
        self.selected_year = datetime.now().year
        self.heatmap_data = self.db.get_heatmap_data(364)
        self.book_stats = self.db.get_book_stats_by_month()
        self.statistics = self._calculate_statistics()
        
        # Setup UI
        self._setup_ui()
    
    def _calculate_statistics(self) -> Dict:
        """Calculate summary statistics from heatmap data
        
        Returns:
            Dictionary with calculated statistics
        """
        if not self.heatmap_data:
            return {
                'total_seconds': 0,
                'this_year_seconds': 0,
                'this_month_seconds': 0,
                'this_week_seconds': 0
            }
        
        total_seconds = sum(self.heatmap_data.values())
        
        # Calculate date ranges
        today = datetime.now().date()
        year_start = datetime(today.year, 1, 1).date()
        month_start = datetime(today.year, today.month, 1).date()
        week_start = today - timedelta(days=6)
        
        this_year_seconds = 0
        this_month_seconds = 0
        this_week_seconds = 0
        
        for date_str, seconds in self.heatmap_data.items():
            date_obj = datetime.strptime(date_str, '%Y-%m-%d').date()
            
            if date_obj >= year_start:
                this_year_seconds += seconds
            
            if date_obj >= month_start:
                this_month_seconds += seconds
            
            if date_obj >= week_start:
                this_week_seconds += seconds
        return {
            'total_seconds': total_seconds,
            'this_year_seconds': this_year_seconds,
            'this_month_seconds': this_month_seconds,
            'this_week_seconds': this_week_seconds
        }
    

    def _format_time(self, seconds: float) -> str:
        """Format seconds to human-readable string"""
        if seconds <= 0:
            return "0" + tr("statistics.seconds")
        
        hours = int(seconds // 3600)
        minutes = int((seconds % 3600) // 60)
        secs = int(seconds % 60)
        
        parts = []
        if hours > 0:
            parts.append(f"{hours}{tr('statistics.hours')}")
        if minutes > 0:
            parts.append(f"{minutes}{tr('statistics.minutes')}")
        
        # Show seconds if it's the only unit or if there's remaining seconds
        if secs > 0 or not parts:
            parts.append(f"{secs}{tr('statistics.seconds')}")
            
        return " ".join(parts)
    
    def _setup_ui(self):
        """Setup dialog UI"""
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(8)
        
        # Statistics cards
        stats_layout = QGridLayout()
        stats_layout.setSpacing(10)
        
        # Row 1
        stats_layout.addWidget(self._create_stat_card(
            tr("statistics.total_time"),
            self._format_time(self.statistics['total_seconds'])
        ), 0, 0)
        
        stats_layout.addWidget(self._create_stat_card(
            tr("statistics.this_year"),
            self._format_time(self.statistics['this_year_seconds'])
        ), 0, 1)
        
        stats_layout.addWidget(self._create_stat_card(
            tr("statistics.this_month"),
            self._format_time(self.statistics['this_month_seconds'])
        ), 0, 2)
        
        stats_layout.addWidget(self._create_stat_card(
            tr("statistics.this_week"),
            self._format_time(self.statistics['this_week_seconds'])
        ), 0, 3)
        
        layout.addLayout(stats_layout)
        
        # Separator
        separator = QFrame()
        separator.setFrameShape(QFrame.Shape.HLine)
        separator.setFrameShadow(QFrame.Shadow.Sunken)
        layout.addWidget(separator)
        
        # Heatmap + Year selector buttons
        heatmap_row_layout = QHBoxLayout()
        heatmap_row_layout.setContentsMargins(0, 0, 0, 0)
        heatmap_row_layout.setSpacing(10)

        self.heatmap_widget = HeatmapWidget(self.heatmap_data, self.db, self, year=self.selected_year)
        heatmap_row_layout.addWidget(self.heatmap_widget, 1)

        year_scroll = QScrollArea(self)
        year_scroll.setObjectName("statYearScroll")
        year_scroll.setWidgetResizable(True)
        year_scroll.setFrameShape(QFrame.Shape.NoFrame)
        year_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        year_scroll.setFixedWidth(76)
        year_scroll.setFixedHeight(self.heatmap_widget.maximumHeight())

        year_container = QWidget(year_scroll)
        year_layout = QVBoxLayout(year_container)
        year_layout.setContentsMargins(0, 10, 0, 0)
        year_layout.setSpacing(4)

        self.year_button_group = QButtonGroup(self)
        self.year_button_group.setExclusive(True)
        self.year_buttons = {}

        for year in self.available_years:
            btn = QPushButton(str(year), year_container)
            btn.setObjectName("statYearBtn")
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setChecked(year == self.selected_year)
            btn.clicked.connect(lambda checked, y=year: self._on_year_selected(y))
            self.year_button_group.addButton(btn)
            self.year_buttons[year] = btn
            year_layout.addWidget(btn)

        year_layout.addStretch()
        year_scroll.setWidget(year_container)
        heatmap_row_layout.addWidget(year_scroll, 0, Qt.AlignmentFlag.AlignTop)

        layout.addLayout(heatmap_row_layout)
        
        # Separator for history
        separator2 = QFrame()
        separator2.setFrameShape(QFrame.Shape.HLine)
        separator2.setFrameShadow(QFrame.Shadow.Sunken)
        layout.addWidget(separator2)
        
        # History list
        self._setup_history_list(layout)
        
        # Set minimum size for better scroll area visibility
        self.setMinimumSize(920, 750)

    def _on_year_selected(self, year: int):
        """Handle year button selection to update the heatmap"""
        if year == self.selected_year:
            return
        self.selected_year = year
        current_year = datetime.now().year
        if year == current_year:
            heatmap_data = self.db.get_heatmap_data(364)
        else:
            heatmap_data = self.db.get_heatmap_data(year=year)
        self.heatmap_widget.set_data(heatmap_data, year=year)

    def _setup_history_list(self, main_layout):
        """Setup the scrollable list of books by month"""
        if not self.book_stats:
            main_layout.addStretch()
            return
            
        scroll = BookListScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("background: transparent;")
        scroll.verticalScrollBar().setSingleStep(103)
        
        container = QWidget()
        container.setStyleSheet("background: transparent;")
        history_layout = QVBoxLayout(container)
        history_layout.setContentsMargins(0, 0, 10, 0)
        history_layout.setSpacing(8)
        
        # Month names for translation
        month_names = {
            "01": tr("statistics.jan"), "02": tr("statistics.feb"), "03": tr("statistics.mar"),
            "04": tr("statistics.apr"), "05": tr("statistics.may"), "06": tr("statistics.jun"),
            "07": tr("statistics.jul"), "08": tr("statistics.aug"), "09": tr("statistics.sep"),
            "10": tr("statistics.oct"), "11": tr("statistics.nov"), "12": tr("statistics.dec")
        }
        
        for month_str in sorted(self.book_stats.keys(), reverse=True):
            year, month = month_str.split("-")
            month_name = month_names.get(month, month)
            
            # Calculate total duration for this month
            total_seconds = sum(book.get('seconds', 0.0) for book in self.book_stats[month_str])
            
            hours = int(total_seconds // 3600)
            minutes = int((total_seconds % 3600) // 60)
            secs = int(total_seconds % 60)
            parts = []
            if hours > 0:
                parts.append(f"{hours}{tr('statistics.hours')}")
            if minutes > 0 or hours > 0:
                parts.append(f"{minutes}{tr('statistics.minutes')}")
            if secs > 0 or not parts:
                parts.append(f"{secs}{tr('statistics.seconds')}")
            total_time_str = " ".join(parts)
            
            header_text = f"{month_name} {year}  •  {total_time_str}".upper()
            
            header = QLabel(header_text)
            header.setObjectName("sectionLabel")
            header.setContentsMargins(0, 5, 0, 5)
            history_layout.addWidget(header)
            
            for book in self.book_stats[month_str]:
                row = self._create_book_row(book)
                history_layout.addWidget(row)
        
        history_layout.addStretch()
        scroll.setWidget(container)
        main_layout.addWidget(scroll, 1)

    def _create_book_row(self, book: dict) -> QWidget:
        """Create a single book row widget similar to library items"""
        row = QFrame()
        row.setObjectName("statCard")
        row.setFixedHeight(95)
        
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(10, 5, 20, 5)
        row_layout.setSpacing(15)
        
        # Cover
        progress_val = book.get('progress_percent') or 0
        cover_label = CoverWithProgress(progress_percent=progress_val)
        
        cover_path = book.get('cached_cover_path') or book.get('cover_path')
        icon = None
        if cover_path:
            p = Path(cover_path)
            # Try absolute or relative to script dir
            if not p.is_absolute():
                p = get_base_path() / p
            icon = load_icon(p, 150, force_square=True)
            
        if icon:
            cover_label.setPixmap(icon)
        else:
            # Fallback to default cover if possible
            default_path = get_base_path() / "resources" / "icons" / "default_cover.png"
            default_icon = load_icon(default_path, 150, force_square=True)
            if default_icon:
                cover_label.setPixmap(default_icon)
            
        row_layout.addWidget(cover_label)
        
        # Text block
        text_layout = QVBoxLayout()
        text_layout.setSpacing(2)
        
        # Title goes first
        title_label = QLabel(book.get('title') or tr("delegate.no_title"))
        title_label.setObjectName("delegate_title")
        text_layout.addWidget(title_label)
        
        # Author goes second (with icon like in library)
        author_layout = QHBoxLayout()
        author_layout.setContentsMargins(0, 0, 0, 0)
        author_layout.setSpacing(6)
        author_layout.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        
        author_icon = get_icon("author")
        if author_icon and not author_icon.isNull():
            author_icon_label = QLabel()
            author_icon_label.setPixmap(author_icon.pixmap(14, 14))
            author_icon_label.setFixedSize(14, 14)
            author_layout.addWidget(author_icon_label)
            
        author_label = QLabel(book.get('author') or tr("scanner.unknown_author"))
        author_label.setObjectName("delegate_author")
        author_layout.addWidget(author_label)
        text_layout.addLayout(author_layout)
        
        # Narrator goes third (with icon like in library)
        narrator = book.get('narrator')
        if narrator:
            narrator_layout = QHBoxLayout()
            narrator_layout.setContentsMargins(0, 0, 0, 0)
            narrator_layout.setSpacing(6)
            narrator_layout.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            
            narrator_icon = get_icon("narrator")
            if narrator_icon and not narrator_icon.isNull():
                narrator_icon_label = QLabel()
                narrator_icon_label.setPixmap(narrator_icon.pixmap(14, 14))
                narrator_icon_label.setFixedSize(14, 14)
                narrator_layout.addWidget(narrator_icon_label)
                narrator_text = narrator
            else:
                narrator_text = f"{tr('delegate.narrator_prefix')} {narrator}"
                
            narrator_label = QLabel(narrator_text)
            narrator_label.setObjectName("delegate_narrator")
            narrator_layout.addWidget(narrator_label)
            text_layout.addLayout(narrator_layout)
        
        # Timeline status (Started / Completed / Duration / Progress)
        timeline_layout = QHBoxLayout()
        timeline_layout.setContentsMargins(0, 0, 0, 0)
        timeline_layout.setSpacing(6)
        timeline_layout.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        
        # 1. Progress
        progress_label = QLabel(f"{int(progress_val)}%")
        progress_label.setObjectName("completedLabel")
        timeline_layout.addWidget(progress_label)
        
        # 2. Duration with Icon
        duration_val = book.get('duration') or 0.0
        if duration_val > 0:
            sep_dot = QLabel("•")
            sep_dot.setObjectName("completedLabel")
            timeline_layout.addWidget(sep_dot)
            
            dur_icon = get_icon("info_duration")
            if dur_icon and not dur_icon.isNull():
                dur_icon_label = QLabel()
                dur_icon_label.setPixmap(dur_icon.pixmap(14, 14))
                dur_icon_label.setFixedSize(14, 14)
                timeline_layout.addWidget(dur_icon_label)
                
            duration_str = format_duration(duration_val)
            dur_label = QLabel(duration_str)
            dur_label.setObjectName("completedLabel")
            timeline_layout.addWidget(dur_label)
            
        # 3. Started date
        if book.get('time_started'):
            ts = book['time_started']
            started_date = ""
            try:
                dt = datetime.strptime(ts, '%Y-%m-%d %H:%M:%S')
                started_date = dt.strftime('%d.%m.%Y')
            except ValueError:
                try:
                    dt = datetime.strptime(ts.split()[0], '%Y-%m-%d')
                    started_date = dt.strftime('%d.%m.%Y')
                except:
                    started_date = str(ts)
            if started_date:
                sep_dot = QLabel("•")
                sep_dot.setObjectName("completedLabel")
                timeline_layout.addWidget(sep_dot)
                
                started_label = QLabel(trf("statistics.started_on", date=started_date))
                started_label.setObjectName("completedLabel")
                timeline_layout.addWidget(started_label)
                
        # 4. Completed date
        if book.get('is_completed') and book.get('time_finished'):
            tf = book['time_finished']
            completed_date = ""
            try:
                dt = datetime.strptime(tf, '%Y-%m-%d %H:%M:%S')
                completed_date = dt.strftime('%d.%m.%Y')
            except ValueError:
                try:
                    dt = datetime.strptime(tf.split()[0], '%Y-%m-%d')
                    completed_date = dt.strftime('%d.%m.%Y')
                except:
                    completed_date = str(tf)
            if completed_date:
                sep_dot = QLabel("•")
                sep_dot.setObjectName("completedLabel")
                timeline_layout.addWidget(sep_dot)
                
                completed_label = QLabel(trf("statistics.completed_on", date=completed_date))
                completed_label.setObjectName("completedLabel")
                timeline_layout.addWidget(completed_label)
                
        text_layout.addLayout(timeline_layout)
            
        row_layout.addLayout(text_layout, 1)
        
        # Time
        time_label = QLabel(self._format_time(book['seconds']))
        time_label.setObjectName("bigTimeLabel")
        row_layout.addWidget(time_label)
        
        return row
    
    def _create_stat_card(self, label: str, value: str) -> QWidget:
        """Create a statistics card widget
        
        Args:
            label: Card label
            value: Card value
            
        Returns:
            QWidget containing the card
        """
        card = QFrame()
        card.setObjectName("statCard")
        
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(15, 5, 15, 5)
        card_layout.setSpacing(2)
        
        label_widget = QLabel(label)
        label_widget.setObjectName("statLabel")
        label_widget.setAlignment(Qt.AlignmentFlag.AlignCenter)
        
        value_widget = QLabel(value)
        value_widget.setObjectName("statValue")
        value_widget.setAlignment(Qt.AlignmentFlag.AlignCenter)
        
        card_layout.addWidget(label_widget)
        card_layout.addWidget(value_widget)
        
        return card
