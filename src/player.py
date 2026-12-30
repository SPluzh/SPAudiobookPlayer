import sys
from pathlib import Path
from typing import List, Dict, Optional, Callable
from PyQt6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QSlider, 
    QLabel, QProgressBar, QListWidget, QListWidgetItem, QSizePolicy,
    QFrame, QGridLayout, QStyle, QStyleOptionSlider, QStyleOptionProgressBar,
    QSplitter, QMenu, QWidgetAction, QSystemTrayIcon
)
from PyQt6.QtCore import Qt, pyqtSignal, QSize, QPoint, QRect, QRectF, QTimer, pyqtProperty, QSignalBlocker, QEvent
from PyQt6.QtGui import QPainter, QPen, QColor, QBrush, QPaintEvent, QIcon, QAction
from PyQt6 import sip

from bass_player import BassPlayer, SPEED_MIN, SPEED_NORMAL, SPEED_MAX, speed_to_multiplier, multiplier_to_speed
from database import DatabaseManager
from translations import tr, trf
from subtitle_panel import SubtitlePanel

from utils import get_icon, format_time, format_time_short
from visualizer import VisualizerButton, draw_indeterminate_bar, get_accent_color


class PlaybackController:
    """Manages playback logic, including file switching, progress tracking, and session persistence"""
    def __init__(self, player: BassPlayer, db_manager: DatabaseManager):
        """Initialize the controller with audio player and database manager"""
        self.player = player
        self.db = db_manager
        self.library_root: Optional[Path] = None
        self.current_book_root: Optional[Path] = None
        self.listening_tracker = None  # Will be set by main.py
        
        # Playback state
        self.current_audiobook_id: Optional[int] = None
        self.current_audiobook_path: str = "" # Relative path as stored in database
        self.current_file_index: int = 0
        self.files_list: List[Dict] = []
        self.global_position: float = 0.0
        self.total_duration: float = 0.0
        self.use_id3_tags: bool = True
        self.current_description: str = ""
        
        # Saved state for session restoration
        self.saved_file_index: Optional[int] = None
        self.saved_position: Optional[float] = None

        # Stream end callback flag
        self._stream_end_pending = False
        self.is_finished = False
        self.player.on_stream_end = self._on_stream_ended
        self.on_load_start = None
        self.on_load_error = None
        self.on_load_complete = None   # called after async URL stream is ready
        self.on_status_update: Optional[Callable[[str], None]] = None
        self._url_loading = False       # True while a URL is being loaded asynchronously
        self._url_load_context: dict = {}  # stores state needed after async load completes
        self._load_token: int = 0       # increments on every track/book load to ignore stale callbacks
        self._target_seek_position: Optional[float] = None
        self.max_connect_attempts = 5

    def _emit_status(self, msg: str):
        """Helper to safely trigger the on_status_update callback if defined"""
        if callable(self.on_status_update):
            self.on_status_update(msg)

    def _on_stream_ended(self):
        """Callback triggered when the BASS stream finishes playing"""
        self._stream_end_pending = True

    def check_stream_end(self) -> bool:
        """Check if the stream end event has been triggered, resetting it in the process"""
        if self._stream_end_pending:
            self._stream_end_pending = False
            return True
        return False
    
    def load_audiobook(self, audiobook_path: str) -> bool:
        """Load audiobook data from the database and prepare the player for playback"""
        self._stream_end_pending = False
        self.is_finished = False
        self.player.pause()
        
        # Save current progress before switching, but DO NOT update the timestamp
        # for the book we are leaving (to keep it below the new one in recency)
        # Guard: Only save if we are switching to a DIFFERENT book!
        if self.current_audiobook_path and self.current_audiobook_path != audiobook_path:
            self.save_current_progress(update_timestamp=False)
        
        # End current listening session before switching books
        if self.listening_tracker and self.current_audiobook_id:
            self.listening_tracker.end_session()
        
        # Retrieve audiobook metadata
        audiobook_info = self.db.get_audiobook_info(audiobook_path)
        if not audiobook_info:
            return False
        
        audiobook_id, abook_name, author, title, saved_file_index, \
        saved_position, total_dur, saved_speed, use_id3_tags, \
        cover_path, cached_cover_path, description = audiobook_info
        
        # Update internal state with database values
        self.current_audiobook_id = audiobook_id
        self.current_audiobook_path = audiobook_path
        self._target_seek_position = None
        self.total_duration = total_dur or 0
        self.saved_file_index = saved_file_index
        self.saved_position = saved_position
        self.use_id3_tags = bool(use_id3_tags)
        self.current_description = description or ""
        
        # Prioritize cached cover path
        self.current_cover_path = cached_cover_path if cached_cover_path else cover_path
        
        # Load audiobook file list
        files = self.db.get_audiobook_files(audiobook_id)
        self.files_list = []
        
        for file_path, file_name, duration, track_num, tag_title, start_offset, is_url, srt_path in files:
            self.files_list.append({
                'path': file_path,
                'name': file_name,
                'tag_title': tag_title or '',
                'duration': duration or 0,
                'start_offset': start_offset or 0,
                'is_url': bool(is_url),
                'srt_path': srt_path or ''
            })
        
        # Clear any lingering status from a previous book or show loading for URLs
        if any(f.get('is_url') for f in self.files_list):
            self._emit_status(tr("player.loading_playlist"))
        else:
            self._emit_status("")
        
        # Release the old stream before storing the new book's speed.
        self.player.unload()
        self.player.set_speed(multiplier_to_speed(saved_speed))
        
        # Initialize with the last played (or first) file
        if self.files_list:
            self.current_file_index = max(0, min(saved_file_index or 0, len(self.files_list) - 1))
            self.calculate_global_position()
            
            # Determine root path of current audiobook
            book_root = None
            if hasattr(self.db, "get_item_root_path"):
                res = self.db.get_item_root_path(path=audiobook_path, audiobook_id=audiobook_id)
                if isinstance(res, (str, Path)) and str(res).strip():
                    book_root = str(res)
            if book_root:
                self.current_book_root = Path(book_root)
            else:
                self.current_book_root = self.library_root

            if self.current_cover_path:
                from utils import resolve_cover_path
                resolved_cov = resolve_cover_path(
                    self.current_cover_path,
                    str(self.current_book_root) if self.current_book_root else None,
                )
                if resolved_cov:
                    self.current_cover_path = str(resolved_cov)

            # Resolve path relative to active root
            file_info = self.files_list[self.current_file_index]
            rel_file_path = file_info['path']
            is_url = file_info.get('is_url', False)
            active_root = self.current_book_root or self.library_root
            if is_url:
                abs_file_path = rel_file_path
            elif active_root:
                abs_file_path = str(active_root / rel_file_path)
            else:
                abs_file_path = rel_file_path

            self._load_token += 1
            if is_url:
                # Async path: set loading guard BEFORE on_load_start so re-entrant UI events see it
                self._url_loading = True
                self._url_load_context = {
                    'file_info': file_info,
                    'saved_position': saved_position,
                    'audiobook_id': audiobook_id,
                    'start_playing': False,   # load_audiobook doesn't auto-play
                    'restore_paused': False,
                    'connect_attempt': 1,     # explicit reset for clean retry state
                    'load_token': self._load_token,
                }
                if getattr(self, 'on_load_start', None):
                    self.on_load_start(abs_file_path)
                self.player.load_url_async(
                    abs_file_path,
                    on_ready=self._on_url_stream_ready,
                    on_error=self._on_url_stream_error,
                )
                return True  # return immediately; UI is not blocked

            # Synchronous path for local files: clear any prior network loading state
            self._url_loading = False
            self._url_load_context = {}

            # Synchronous path for local files
            if self.player.load(abs_file_path):
                # Seek to saved position if present and within chapter, otherwise to chapter start
                start_offset = file_info.get('start_offset', 0)
                target_pos = start_offset
                if saved_position is not None and saved_position > start_offset:
                    target_pos = saved_position
                if target_pos > 0:
                    self.player.set_position(target_pos)

                chapter_duration = file_info.get('duration', self.player.get_duration())
                if (
                    self.current_file_index == len(self.files_list) - 1
                    and chapter_duration > 0
                    and target_pos >= start_offset + chapter_duration - 1.5
                ):
                    self.is_finished = True
                
                # Update last_updated timestamp in database
                self.db.update_last_updated(self.current_audiobook_id)
                
                # Start listening session for statistics tracking
                if self.listening_tracker:
                    self.listening_tracker.start_session(
                        self.current_audiobook_id,
                        self.player.effective_speed
                    )
                
                return True
        
        return False

    def _finalize_url_load(self, start_playing: bool):
        """Finalize the URL load process: clear loading status, trigger play if requested, and notify UI.
        
        The stream may already be in the correct paused state if _retry_seek_url left it there.
        Only call play() when the caller explicitly requested playback.
        """
        self._url_loading = False
        self._target_seek_position = None

        ctx = self._url_load_context
        restore_paused = ctx.get('restore_paused', False)

        # Start playback ONLY if explicitly requested and not in restore-paused mode.
        # When start_playing=False the stream was already paused by _retry_seek_url
        # (or never started), so we must NOT call play() here.
        if start_playing and not restore_paused:
            self.player.play()

        # Notify the UI
        if self.on_load_complete:
            self.on_load_complete()

    def _on_url_stream_ready(self):
        """Called in the main thread when the async URL stream has connected."""
        # Note: self._url_loading remains True during the retry-seek phase
        # to guard database progress saving and prevent race conditions.
        ctx = self._url_load_context
        if ctx.get('load_token') != self._load_token:
            return
        file_info = ctx.get('file_info')
        saved_position = ctx.get('saved_position')
        audiobook_id = ctx.get('audiobook_id')
        start_playing = ctx.get('start_playing', False)

        if file_info is None:
            self._url_loading = False
            return

        # Lazy-update duration of URL track
        if file_info.get('duration', 0) == 0:
            actual_dur = self.player.get_duration()
            if actual_dur > 0:
                file_info['duration'] = actual_dur
                self.total_duration = sum(f['duration'] for f in self.files_list)
                if self.db and audiobook_id:
                    self.db.update_file_duration(
                        audiobook_id=audiobook_id,
                        file_path=file_info['path'],
                        duration=actual_dur
                    )

        # Update DB timestamp and listening session
        if audiobook_id:
            self.db.update_last_updated(audiobook_id)
        if self.listening_tracker and audiobook_id:
            self.listening_tracker.start_session(audiobook_id, self.player.effective_speed)

        # Seek to saved position or start offset
        start_offset = file_info.get('start_offset', 0)
        target_pos = start_offset
        if saved_position is not None and saved_position > start_offset:
            target_pos = saved_position

        if target_pos > 0:
            # Skip seek entirely for live / unbounded streams (e.g. radio)
            if not self.player.is_seekable():
                self._emit_status(tr("player.restoring_position"))  # brief status then finalize
                self._finalize_url_load(start_playing)
                return

            self._target_seek_position = target_pos
            self._emit_status(tr("player.restoring_position"))
            self._retry_seek_url(target_pos, start_playing=start_playing)
        else:
            self._finalize_url_load(start_playing)

    def _retry_seek_url(self, position: float, attempt: int = 1, max_attempts: int = 20,
                        delay_ms: int = 150, start_playing: bool = False):
        """Retry seeking to a position for a network stream.

        BASS network streams require the channel to be *playing* before
        get_position() returns a reliable value — while paused the buffer
        does not advance and the reported position stays at 0.
        The method therefore temporarily starts playback to let BASS buffer
        enough data, attempts the seek, then pauses again if the caller did
        not request auto-play.  Retries use an exponential back-off so that
        slow connections are given more time without hammering the server.
        """
        if self._target_seek_position != position:
            return

        if attempt > 1:
            self._emit_status(trf("player.seeking", attempt=attempt))

        # BASS needs the channel to be playing to buffer data; without this
        # get_position() always reads 0 while paused on a network stream.
        was_playing = self.player.is_playing()
        if not was_playing:
            self.player.play()

        success = self.player.set_position(position)
        current_pos = self.player.get_position() if success else 0.0

        print(f"[seek] attempt={attempt}/{max_attempts}, target={position:.1f}s, "
              f"success={success}, current={current_pos:.3f}s")

        # Retry if seek returned False, or position hasn't advanced close enough
        # (BASS may reset the position while re-buffering after a seek)
        seek_ok = success and (position <= 0.5 or current_pos >= position * 0.9)

        if not seek_ok:
            # Return to paused state while waiting for the next attempt
            if not start_playing and not was_playing:
                self.player.pause()
            if attempt < max_attempts:
                from PyQt6.QtCore import QTimer
                # Exponential back-off: 150 → 300 → 600 → … capped at 2000 ms
                next_delay = min(delay_ms * 2, 2000)
                QTimer.singleShot(delay_ms, lambda: self._retry_seek_url(
                    position, attempt + 1, max_attempts, next_delay, start_playing))
            else:
                # Max attempts reached — finalize without a successful seek
                self._finalize_url_load(start_playing)
        else:
            # Seek succeeded — pause unless the caller asked for playback
            if not start_playing:
                self.player.pause()
            self._finalize_url_load(start_playing)

    def _on_url_stream_error(self):
        """Called in the main thread when the async URL stream fails to connect. Retries with a delay if attempts remaining."""
        token = self._url_load_context.get('load_token')
        if token != self._load_token:
            return
        attempt = self._url_load_context.get('connect_attempt', 1)
        max_attempts = self.max_connect_attempts
        file_info = self._url_load_context.get('file_info')
        
        if attempt < max_attempts and file_info:
            self._url_load_context['connect_attempt'] = attempt + 1
            abs_file_path = file_info['path']
            
            # Emit status bar update about the retry attempt
            self._emit_status(trf("player.connecting_retry", attempt=attempt, max_attempts=max_attempts))
            
            def do_retry():
                # Only execute if the context has not been replaced or cleared in the meantime
                if (
                    self._url_loading
                    and self._url_load_context.get('load_token') == self._load_token
                    and self._url_load_context.get('file_info') is file_info
                ):
                    self.player.load_url_async(
                        abs_file_path,
                        on_ready=self._on_url_stream_ready,
                        on_error=self._on_url_stream_error,
                    )
            
            from PyQt6.QtCore import QTimer
            QTimer.singleShot(2000, do_retry)
            return

        self._url_loading = False
        if getattr(self, 'on_load_error', None) and file_info:
            url = file_info.get('path', '')
            self.on_load_error(url)

    
    def play_file_at_index(self, index: int, start_playing: bool = True) -> bool:
        """Load and optionally start playback of a file at the specified index"""
        if not (0 <= index < len(self.files_list)):
            return False
        
        self._stream_end_pending = False
        self.is_finished = False
        self._target_seek_position = None
        was_playing = self.player.is_playing()
        self.current_file_index = index
        
        file_info = self.files_list[index]
        is_url = file_info.get('is_url', False)
        
        # Resolve absolute file path
        active_root = getattr(self, "current_book_root", None) or self.library_root
        if is_url:
            abs_file_path = file_info['path']
        elif active_root:
            abs_file_path = str(active_root / file_info['path'])
        else:
            abs_file_path = file_info['path']

        self._load_token += 1
        if is_url:
            # Async path for URL tracks: set loading guard BEFORE on_load_start
            self._url_loading = True
            self._url_load_context = {
                'file_info': file_info,
                'saved_position': None,
                'audiobook_id': self.current_audiobook_id,
                'start_playing': start_playing or was_playing,
                'restore_paused': False,
                'connect_attempt': 1,     # explicit reset for clean retry state
                'load_token': self._load_token,
            }
            if getattr(self, 'on_load_start', None):
                self.on_load_start(abs_file_path)
            self.player.load_url_async(
                abs_file_path,
                on_ready=self._on_url_stream_ready,
                on_error=self._on_url_stream_error,
            )
            return True  # return immediately; stream loads in background

        # Synchronous path for local files: clear any prior network loading state
        self._url_loading = False
        self._url_load_context = {}

        # Synchronous path for local files
        if self.player.load(abs_file_path):
            # Lazy-update duration of URL track
            if file_info.get('duration', 0) == 0:
                actual_dur = self.player.get_duration()
                if actual_dur > 0:
                    file_info['duration'] = actual_dur
                    self.total_duration = sum(f['duration'] for f in self.files_list)
                    if self.db and self.current_audiobook_id:
                        self.db.update_file_duration(
                            audiobook_id=self.current_audiobook_id,
                            file_path=file_info['path'],
                            duration=actual_dur
                        )

            self.calculate_global_position()
            
            start_offset = file_info.get('start_offset', 0)
            if start_offset > 0:
                self.player.set_position(start_offset)
                
            if start_playing or was_playing:
                self.player.play()
            return True
        else:
            if getattr(self, 'on_load_error', None):
                self.on_load_error(abs_file_path)
        return False
    
    def next_file(self, auto_next: bool = True) -> bool:
        """Switch to the next sequential file in the collection"""
        if self.current_file_index < len(self.files_list) - 1:
            self.play_file_at_index(
                self.current_file_index + 1, 
                self.player.is_playing() or auto_next
            )
            self.save_current_progress()
            return True
        else:
            # End of collection reached
            self.player.stop()
            self.is_finished = True
            
            if self.current_audiobook_id and self.total_duration > 0:
                self.db.mark_audiobook_completed(
                    self.current_audiobook_id, 
                    self.total_duration
                )
            
            if self.listening_tracker:
                self.listening_tracker.end_session()
            return False
    
    def prev_file(self) -> bool:
        """Switch to the previous file or restart the current one based on position"""
        if not self.files_list or self.current_file_index < 0 or self.current_file_index >= len(self.files_list):
            return False
        self.is_finished = False
        current_file_info = self.files_list[self.current_file_index]
        start_offset = current_file_info.get('start_offset', 0)
        
        if self.player.get_position() > start_offset + 3:
            # If more than 3 seconds into the chapter, just restart it
            self.player.set_position(start_offset)
            return True
        elif self.current_file_index > 0:
            # Otherwise, go back to the previous file
            self.play_file_at_index(
                self.current_file_index - 1, 
                self.player.is_playing()
            )
            self.save_current_progress()
            return True
        return False

    def rewind(self, seconds: float):
        """Rewind or fast forward by specified seconds, respecting chapter boundaries and start_offset"""
        if getattr(self, '_url_loading', False):
            return

        if not self.files_list or self.current_file_index < 0 or self.current_file_index >= len(self.files_list):
            self.player.rewind(seconds)
            return

        file_info = self.files_list[self.current_file_index]
        start_offset = file_info.get('start_offset', 0)
        chapter_duration = file_info.get('duration', self.player.get_duration())

        current_pos = self.player.get_position()
        min_pos = start_offset
        max_pos = start_offset + chapter_duration if chapter_duration > 0 else self.player.get_duration()

        target_pos = max(min_pos, min(max_pos, current_pos + seconds))
        if seconds < 0 or target_pos < max_pos - 1.5:
            self.is_finished = False
        self.player.set_position(target_pos)
    
    def calculate_global_position(self):
        """Update the aggregate duration of all files preceding the current one"""
        self.global_position = sum(
            f['duration'] for f in self.files_list[:self.current_file_index]
        )
    
    def get_current_position(self) -> float:
        """Calculate the total elapsed time across the entire audiobook"""
        if self.is_finished and self.total_duration > 0:
            return self.total_duration
        if not self.files_list or self.current_file_index < 0 or self.current_file_index >= len(self.files_list):
            return 0.0
        # total_pos = sum(durations of previous virtual files) + (current_physical_pos - chapter_start_offset)
        current_file_info = self.files_list[self.current_file_index]
        start_offset = current_file_info.get('start_offset', 0)
        return self.global_position + max(0, self.player.get_position() - start_offset)
    
    def get_progress_percent(self) -> int:
        """Calculate the current playback progress as a percentage (0-100)"""
        if self.total_duration <= 0:
            return 0
        if self.is_finished:
            return 100
            
        current = self.get_current_position()
        
        # Consider finished if within 1 second of total duration
        if current >= self.total_duration - 1:
            return 100
        
        return int((current / self.total_duration) * 100)
    
    def save_current_progress(self, update_timestamp: bool = True):
        """Commit current playback state and accumulated metrics to the database"""
        if not self.current_audiobook_id:
            return
        
        # Guard: Do not save progress while a network URL stream is loading in the background
        # since the BASS channel is temporarily 0 and we would overwrite valid progress with 0.
        if getattr(self, '_url_loading', False):
            return
        
        current_file_info = self.files_list[self.current_file_index]
        start_offset = current_file_info.get('start_offset', 0)
        if self.is_finished:
            chapter_duration = current_file_info.get('duration', self.player.get_duration())
            position = start_offset + max(0.0, chapter_duration)
        else:
            position = max(start_offset, self.player.get_position())
        speed = self.player.speed
        listened_duration = self.get_current_position()
        progress_percent = self.get_progress_percent()
        
        self.db.save_progress(
            self.current_audiobook_id,
            self.current_file_index,
            position,
            speed,
            listened_duration,
            progress_percent,
            update_timestamp=update_timestamp
        )
        
        # Pause listening session when saving progress (e.g., on pause)
        if self.listening_tracker and update_timestamp:
            self.listening_tracker.pause_session()
        
        # Update library if we are in a recency-sensitive view
        if hasattr(self, 'parent_app') and hasattr(self.parent_app, 'library_widget') and \
           self.parent_app.library_widget.current_filter == 'in_progress':
            self.parent_app.library_widget.refresh_audiobook_item(self.current_audiobook_path)
    
    def get_audiobook_title(self) -> str:
        """Fetch the displayable name for the currently playing audiobook"""
        if not self.current_audiobook_path:
            return "Audiobook Player"
            
        info = self.db.get_audiobook_info(self.current_audiobook_path)
        if info:
            # info contains 12 fields (including description and covers)
            _, name, author, title, _, _, _, _, _, _, _, _ = info
            return name
        return "Audiobook Player"

    def add_current_as_bookmark(self, title: str, description: str = "") -> bool:
        """Save the current playback position as a bookmark"""
        if not self.current_audiobook_id:
            return False
            
        current_file = self.files_list[self.current_file_index]
        file_name = current_file['name']
        position = self.player.get_position()
        
        # If no title provided, generate one from timestamp
        if not title:
            timestamp = format_time_short(self.get_current_position())
            title = f"{tr('bookmarks.bookmark_at')} {timestamp}"
            
        return self.db.add_bookmark(
            self.current_audiobook_id,
            file_name,
            position,
            title,
            description
        ) is not None

    def jump_to_bookmark(self, bookmark_id: int) -> bool:
        """Resume playback from a specific bookmark"""
        bookmarks = self.db.get_bookmarks(self.current_audiobook_id)
        target_bookmark = next((b for b in bookmarks if b['id'] == bookmark_id), None)
        
        if not target_bookmark:
            return False
            
        # Find the file index matching the bookmark's file name
        target_file_index = -1
        for i, file_info in enumerate(self.files_list):
            if file_info['name'] == target_bookmark['file_name']:
                target_file_index = i
                break
                
        if target_file_index == -1:
            return False
            
        # Play file and seek to position
        if self.play_file_at_index(target_file_index, start_playing=True):
            self.player.set_position(target_bookmark['time_position'])
            return True
            
        return False

    def get_bookmarks_percentages(self) -> List[float]:
        """Calculate relative positions of all bookmarks for the current audiobook as percentages (0.0 to 1.0)"""
        if not self.current_audiobook_id or self.total_duration <= 0:
            return []
            
        bookmarks = self.db.get_bookmarks(self.current_audiobook_id)
        if not bookmarks:
            return []
            
        percentages = []
        for b in bookmarks:
            file_name = b['file_name']
            time_position = b['time_position']
            
            file_start_pos = 0.0
            for f in self.files_list:
                if f['name'] == file_name:
                    bookmark_global_pos = file_start_pos + max(0, time_position - f.get('start_offset', 0))
                    percentages.append(bookmark_global_pos / self.total_duration)
                    break
                file_start_pos += f['duration']
                
        return percentages


class ClickableSlider(QSlider):
    """A slider that jumps directly to the clicked position"""
    
    def __init__(self, orientation=Qt.Orientation.Horizontal):
        super().__init__(orientation)

    def mousePressEvent(self, event):
        """Handle mouse click to jump to value"""
        if event.button() == Qt.MouseButton.LeftButton:
            val = self.pixelPosToRangeValue(event.pos())
            self.setValue(val)
            self.sliderMoved.emit(val)  # Emit signal continuously
            self.sliderPressed.emit() # Inform about start of interaction 
            event.accept()
        super().mousePressEvent(event)
        
    def pixelPosToRangeValue(self, pos):
        """Convert pixel coordinate to slider value"""
        opt = QStyleOptionSlider()
        self.initStyleOption(opt)
        
        # Calculate available slider length
        slider_len = self.style().pixelMetric(QStyle.PixelMetric.PM_SliderLength, opt, self)
        available_width = self.width() - slider_len
        
        if available_width <= 0:
            return self.minimum()
            
        # Calculate relative position
        pos_x = pos.x() - (slider_len // 2)
        pos_x = max(0, min(pos_x, available_width))
        
        # Map to range
        range_val = self.maximum() - self.minimum()
        val = self.minimum() + (pos_x / available_width) * range_val
        
        return int(max(self.minimum(), min(self.maximum(), val)))


class SpeedSlider(ClickableSlider):
    """Advance one speed position per full wheel detent."""

    def __init__(self, orientation=Qt.Orientation.Horizontal):
        super().__init__(orientation)
        self._wheel_delta = 0
        self.setRange(SPEED_MIN, SPEED_MAX)
        self.setSingleStep(1)
        self.setValue(SPEED_NORMAL)

    def wheelEvent(self, event):
        delta = event.angleDelta().y()
        if self._wheel_delta * delta < 0:
            self._wheel_delta = 0
        self._wheel_delta += delta
        steps = int(self._wheel_delta / 120)
        self._wheel_delta -= steps * 120
        if steps:
            self.setValue(self.value() + steps)
        event.accept()


class SpeedLabel(QLabel):
    """Reserve enough space for the translated text of every speed."""

    def set_speed(self, position: int):
        self.setText(trf("formats.speed", value=speed_to_multiplier(position)))
        self._resize_for_speed()

    def _resize_for_speed(self):
        metrics = self.fontMetrics()
        width = max(metrics.horizontalAdvance(trf("formats.speed", value=speed_to_multiplier(p)))
                    for p in range(SPEED_MIN, SPEED_MAX + 1))
        padding = self.sizeHint().width() - metrics.horizontalAdvance(self.text())
        self.setMinimumWidth(width + max(0, padding))

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() in (QEvent.Type.FontChange, QEvent.Type.StyleChange):
            self._resize_for_speed()


class TimerButton(QPushButton):
    """Timer button that displays a bottom bar animation while active"""

    def __init__(self, text: str = "", parent: Optional[QWidget] = None):
        super().__init__(text, parent)
        self._timer_running = False
        self._corner_icon_enabled = False
        self._blink_visible = False
        self._corner_icon = QIcon()
        self._blink_timer = QTimer(self)
        self._blink_timer.setInterval(1000)
        self._blink_timer.timeout.connect(self._on_blink_timeout)

        self._anim_phase = 0.0
        self._anim_color = QColor("#018574")
        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(1000 // 30)
        self._anim_timer.timeout.connect(self._on_anim_timeout)

        self.toggled.connect(self.set_timer_running)

    def set_corner_icon(self, icon: QIcon):
        """Set the clock icon rendered in the top-right corner"""
        self._corner_icon = icon
        self.update()

    def _on_blink_timeout(self):
        """Toggle corner clock icon visibility and repaint"""
        self._blink_visible = not self._blink_visible
        self.update()

    def _on_anim_timeout(self):
        """Advance bottom bar animation phase while timer is active"""
        if self._timer_running and self.isVisible():
            self._anim_phase = (self._anim_phase + 0.03) % 1.0
            self.update()

    def set_timer_running(self, active: bool):
        """Start or stop the bottom bar animation (and corner icon if enabled)"""
        active = bool(active)
        if active == self._timer_running:
            return
        self._timer_running = active
        if active:
            if self._corner_icon_enabled:
                self._blink_visible = True
                self._blink_timer.start()
            self._anim_phase = 0.0
            self._anim_color = get_accent_color()
            self._anim_timer.start()
        else:
            self._blink_timer.stop()
            self._blink_visible = False
            self._anim_timer.stop()
            self._anim_phase = 0.0
        self.update()

    def paintEvent(self, event: QPaintEvent):
        """Draw standard button and bottom bar animation when active"""
        super().paintEvent(event)
        if not self._timer_running:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        try:
            if self._corner_icon_enabled and self._blink_visible and not self._corner_icon.isNull():
                self._corner_icon.paint(painter, QRect(self.width() - 12, 2, 10, 10))
            draw_indeterminate_bar(
                painter,
                self.width(),
                self.height(),
                self._anim_phase,
                self._anim_color,
                track_color=QColor(45, 45, 45, 220),
            )
        finally:
            painter.end()


class BookProgressBar(QProgressBar):
    """A progress bar that can display markers for bookmarks"""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setRange(0, 10000)
        self.markers = []
        self._marker_color = QColor(255, 165, 0, 200) # Default orange
        
    @pyqtProperty(QColor)
    def markerColor(self):
        return self._marker_color
        
    @markerColor.setter
    def markerColor(self, color):
        self._marker_color = color
        self.update()
        
    def set_markers(self, markers: List[float]):
        self.markers = markers
        self.update()
        
    def paintEvent(self, event: QPaintEvent):
        super().paintEvent(event)
        
        if not self.markers:
            return
            
        opt = QStyleOptionProgressBar()
        self.initStyleOption(opt)
        rect = self.style().subElementRect(QStyle.SubElement.SE_ProgressBarContents, opt, self)
        
        painter = QPainter(self)
        pen = QPen(self._marker_color)
        pen.setWidth(2) # 2 pixels wide
        painter.setPen(pen)
        
        for marker in self.markers:
            marker = max(0.0, min(1.0, marker))
            x = int(rect.left() + marker * rect.width())
            painter.drawLine(x, rect.top(), x, rect.bottom())


class PlayerWidget(QWidget):
    """UI widget containing playback controls, progress sliders, and the file list"""
    
    # Navigation and setting update signals
    play_clicked = pyqtSignal()
    next_clicked = pyqtSignal()
    prev_clicked = pyqtSignal()
    rewind_clicked = pyqtSignal(int)
    position_changed = pyqtSignal(float)
    volume_changed = pyqtSignal(int)
    speed_changed = pyqtSignal(int)
    file_selected = pyqtSignal(int)
    id3_toggled_signal = pyqtSignal(bool)
    auto_rewind_toggled_signal = pyqtSignal(bool)
    deesser_toggled_signal = pyqtSignal(bool)
    compressor_toggled_signal = pyqtSignal(bool)
    noise_suppression_toggled_signal = pyqtSignal(bool)
    vad_threshold_changed_signal = pyqtSignal(int)  # 0-100
    vad_grace_period_changed_signal = pyqtSignal(int)  # 0-100 (mapped to 0-1000ms?)
    vad_retroactive_grace_changed_signal = pyqtSignal(int)  # 0-100
    deesser_preset_changed_signal = pyqtSignal(int) # 0, 1, 2
    compressor_preset_changed_signal = pyqtSignal(int) # 0, 1, 2
    pitch_toggled_signal = pyqtSignal(bool)
    pitch_changed_signal = pyqtSignal(float)
    mono_toggled_signal = pyqtSignal(bool)
    volume_boost_toggled_signal = pyqtSignal(bool)
    volume_boost_level_changed_signal = pyqtSignal(float)
    timer_toggled_signal = pyqtSignal(bool)
    timer_minutes_changed_signal = pyqtSignal(int)
    timer_mode_changed_signal = pyqtSignal(str) # "minutes" or "end_of_chapter"
    bookmarks_clicked = pyqtSignal()
    add_bookmark_clicked = pyqtSignal()
    subtitles_toggled_signal = pyqtSignal(bool)
    
    def __init__(self):
        """Initialize widget state and prepare basic icon properties"""
        super().__init__()
        self.show_id3 = False
        self.visualizer = None # Deprecated
        self.slider_dragging = False
        self.current_file_duration = 0.0
        self.current_speed = 1.0
        
        # State variables for presets (default to Medium=1)
        self.deesser_preset = 1
        self.compressor_preset = 1
        self.volume_boost_level = 4.0  # 400%
        self.timer_minutes = 30
        self.timer_mode = "minutes"  # "minutes" or "end_of_chapter"
        
        # Icon resources
        self.play_icon = None
        self.pause_icon = None
        
        self.setup_ui()
        self.load_icons()
    
    def setup_ui(self):
        """Build the player user interface using stylized frames and layouts"""
        layout = QVBoxLayout(self)
        layout.setContentsMargins(5, 0, 0, 0)
        layout.setSpacing(0)
        
        # Primary player container
        player_frame = QFrame()
        player_layout = QVBoxLayout(player_frame)
        player_layout.setContentsMargins(9, 2, 9, 9)
        
        # The instruction implies that self.volume_slider should be a ClickableSlider and defined here.
        # The original code defines it later as a QSlider.
        # I will define it here as ClickableSlider and remove its later QSlider definition.
        self.volume_slider = ClickableSlider(Qt.Orientation.Horizontal)
        self.volume_slider.setRange(0, 100)
        self.volume_slider.setValue(100)

        settings_layout = QVBoxLayout()
        settings_layout.setSpacing(10)
        
        # Audio Effect Buttons Row (Above Volume)
        self.btns_row = QHBoxLayout()
        self.btns_row.setSpacing(5)
        
        icon_size = QSize(20, 20) # Added as per instruction
        
        # Sleep Timer Toggle (placed to the left of ID3 button)
        self.timer_btn = TimerButton(tr("player.btn_timer"))
        self.timer_btn.setCheckable(True)
        self.timer_btn.setFixedWidth(40)
        self.timer_btn.setIconSize(QSize(14, 14))
        self.timer_btn.setObjectName("timerBtn")
        self.timer_btn.setToolTip(tr("player.tooltip_timer"))
        self.timer_btn.clicked.connect(self._on_timer_btn_clicked)
        self.timer_btn.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.timer_btn.customContextMenuRequested.connect(self.show_timer_popup)
        self.btns_row.addWidget(self.timer_btn)

        # ID3 Meta-tag Toggle
        self.id3_btn = QPushButton(tr("player.btn_id3"))
        self.id3_btn.setCheckable(True)
        self.id3_btn.setFixedWidth(40)
        self.id3_btn.setObjectName("id3Btn")
        self.id3_btn.setToolTip(tr("player.show_id3"))
        self.id3_btn.toggled.connect(self.on_id3_toggled)
        self.btns_row.addWidget(self.id3_btn)
        
        # Subtitles Toggle
        self.subtitles_btn = QPushButton(tr("player.btn_subtitles"))
        self.subtitles_btn.setCheckable(True)
        self.subtitles_btn.setFixedWidth(40)
        self.subtitles_btn.setObjectName("subtitlesBtn")
        self.subtitles_btn.setToolTip(tr("player.show_subtitles"))
        self.subtitles_btn.toggled.connect(self._on_subtitles_toggled)
        self.btns_row.addWidget(self.subtitles_btn)
        
        # Auto-rewind Toggle
        self.auto_rewind_btn = QPushButton(tr("player.btn_autorewind"))
        self.auto_rewind_btn.setCheckable(True)
        self.auto_rewind_btn.setFixedWidth(40)
        self.auto_rewind_btn.setObjectName("autoRewindBtn")
        self.auto_rewind_btn.setToolTip(tr("player.tooltip_auto_rewind"))
        self.auto_rewind_btn.toggled.connect(self.on_auto_rewind_toggled)
        self.btns_row.addWidget(self.auto_rewind_btn)

        # Bookmarks container widget to group list and add button flush together and prevent overlap on resize
        bookmarks_container = QWidget()
        bookmarks_container.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        bookmarks_container.setFixedWidth(60)
        self.bookmarks_container = bookmarks_container
        bookmarks_layout = QHBoxLayout(bookmarks_container)
        bookmarks_layout.setSpacing(0)
        bookmarks_layout.setContentsMargins(0, 0, 0, 0)
        bookmarks_layout.setSizeConstraint(QHBoxLayout.SizeConstraint.SetFixedSize)

        # Bookmarks Button
        self.bookmarks_btn = QPushButton(tr("bookmarks.button_label"))
        self.bookmarks_btn.setCheckable(False) # Unlike ID3, this opens a dialog
        self.bookmarks_btn.setFixedWidth(40)
        self.bookmarks_btn.setObjectName("bookmarksBtn")
        self.bookmarks_btn.setToolTip(tr("bookmarks.list_title"))
        self.bookmarks_btn.clicked.connect(self.bookmarks_clicked)
        bookmarks_layout.addWidget(self.bookmarks_btn)

        # Add Bookmark Button
        self.add_bookmark_btn = QPushButton("+")
        self.add_bookmark_btn.setCheckable(False)
        self.add_bookmark_btn.setFixedWidth(20)
        self.add_bookmark_btn.setObjectName("addBookmarkBtn")
        self.add_bookmark_btn.setToolTip(tr("bookmarks.add"))
        self.add_bookmark_btn.clicked.connect(self.add_bookmark_clicked)
        bookmarks_layout.addWidget(self.add_bookmark_btn)

        self.btns_row.addWidget(bookmarks_container)

        self.btns_row.addStretch()
        
        # Volume Boost Toggle
        self.volume_boost_btn = QPushButton(tr("player.btn_volume_boost"))
        self.volume_boost_btn.setCheckable(True)
        self.volume_boost_btn.setFixedWidth(40)
        self.volume_boost_btn.setObjectName("volumeBoostBtn")
        self.volume_boost_btn.setToolTip(tr("player.tooltip_volume_boost"))
        self.volume_boost_btn.toggled.connect(self.on_volume_boost_toggled)
        # Right-click for Volume Boost level
        self.volume_boost_btn.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.volume_boost_btn.customContextMenuRequested.connect(self.show_volume_boost_popup)
        self.btns_row.addWidget(self.volume_boost_btn)
        
        # DeEsser Toggle
        self.deesser_btn = QPushButton(tr("player.btn_deesser"))
        self.deesser_btn.setCheckable(True)
        self.deesser_btn.setFixedWidth(40)
        self.deesser_btn.setObjectName("deesserBtn")
        self.deesser_btn.setToolTip(tr("player.tooltip_deesser"))
        self.deesser_btn.toggled.connect(self.on_deesser_toggled)
        # Right-click for DeEsser presets
        self.deesser_btn.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.deesser_btn.customContextMenuRequested.connect(self.show_deesser_popup)
        self.btns_row.addWidget(self.deesser_btn)
        
        self.compressor_btn = QPushButton(tr("player.btn_compressor"))
        self.compressor_btn.setCheckable(True)
        self.compressor_btn.setFixedWidth(40)
        self.compressor_btn.setObjectName("compressorBtn")
        self.compressor_btn.setToolTip(tr("player.tooltip_compressor"))
        self.compressor_btn.toggled.connect(self.on_compressor_toggled)
        # Right-click for Compressor presets
        self.compressor_btn.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.compressor_btn.customContextMenuRequested.connect(self.show_compressor_popup)
        self.btns_row.addWidget(self.compressor_btn)
        
        # Noise Suppression Toggle
        self.noise_suppression_btn = QPushButton(tr("player.btn_noise_suppression"))
        self.noise_suppression_btn.setCheckable(True)
        self.noise_suppression_btn.setFixedWidth(40)
        self.noise_suppression_btn.setObjectName("noiseSuppressionBtn")
        self.noise_suppression_btn.setToolTip(tr("player.tooltip_noise_suppression"))
        self.noise_suppression_btn.toggled.connect(self.on_noise_suppression_toggled)
        # Right-click for VAD threshold popup
        self.noise_suppression_btn.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.noise_suppression_btn.customContextMenuRequested.connect(self.show_vad_slider_popup)
        self.btns_row.addWidget(self.noise_suppression_btn)
        
        # Pitch Toggle
        self.pitch_btn = QPushButton(tr("player.btn_pitch"))
        self.pitch_btn.setCheckable(True)
        self.pitch_btn.setFixedWidth(40)
        self.pitch_btn.setObjectName("pitchBtn")
        self.pitch_btn.setToolTip(tr("player.tooltip_pitch"))
        self.pitch_btn.toggled.connect(self.on_pitch_toggled)
        # Right-click for Pitch settings
        self.pitch_btn.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.pitch_btn.customContextMenuRequested.connect(self.show_pitch_popup)
        self.btns_row.addWidget(self.pitch_btn)
        
        # Mono Toggle
        self.mono_btn = QPushButton(tr("player.btn_mono"))
        self.mono_btn.setCheckable(True)
        self.mono_btn.setFixedWidth(40)
        self.mono_btn.setObjectName("monoBtn")
        self.mono_btn.setToolTip(tr("player.tooltip_mono"))
        self.mono_btn.toggled.connect(self.on_mono_toggled)
        self.btns_row.addWidget(self.mono_btn)

        self.action_buttons = {
            "timer": self.timer_btn,
            "id3": self.id3_btn,
            "subtitles": self.subtitles_btn,
            "auto_rewind": self.auto_rewind_btn,
            "bookmarks": self.bookmarks_container,
            "volume_boost": self.volume_boost_btn,
            "deesser": self.deesser_btn,
            "compressor": self.compressor_btn,
            "noise_suppression": self.noise_suppression_btn,
            "pitch": self.pitch_btn,
            "mono": self.mono_btn,
        }
        
        # VAD Threshold Popup (Advanced Settings)
        self.vad_popup = QWidget(self, Qt.WindowType.Popup)
        self.vad_popup.setObjectName("vadPopup")
        vad_layout = QGridLayout(self.vad_popup)
        vad_layout.setContentsMargins(8, 8, 8, 8)
        vad_layout.setSpacing(8)
        
        # 1. Sensitivity (Threshold)
        self.vad_sens_label_title = QLabel(tr("player.vad_sens_label"))
        vad_layout.addWidget(self.vad_sens_label_title, 0, 0)
        self.vad_slider = QSlider(Qt.Orientation.Horizontal)
        self.vad_slider.setRange(0, 100)
        self.vad_slider.setValue(90)
        self.vad_slider.setFixedWidth(120)
        self.vad_slider.setToolTip(tr("player.tooltip_vad_threshold"))
        self.vad_slider.valueChanged.connect(self.on_vad_threshold_changed)
        vad_layout.addWidget(self.vad_slider, 0, 1)
        self.vad_label = QLabel("90%")
        self.vad_label.setFixedWidth(35)
        vad_layout.addWidget(self.vad_label, 0, 2)
        
        # 2. Grace Period
        self.vad_grace_label_title = QLabel(tr("player.vad_grace_label"))
        vad_layout.addWidget(self.vad_grace_label_title, 1, 0)
        self.vad_grace_slider = QSlider(Qt.Orientation.Horizontal)
        self.vad_grace_slider.setRange(0, 100) # 0-100% (arbitrary scale)
        self.vad_grace_slider.setValue(20)
        self.vad_grace_slider.setFixedWidth(120)
        self.vad_grace_slider.setToolTip(tr("player.tooltip_vad_grace"))
        self.vad_grace_slider.valueChanged.connect(self.on_vad_grace_changed)
        vad_layout.addWidget(self.vad_grace_slider, 1, 1)
        self.vad_grace_label = QLabel("20%")
        self.vad_grace_label.setFixedWidth(35)
        vad_layout.addWidget(self.vad_grace_label, 1, 2)
        
        # 3. Retroactive Grace
        self.vad_retro_label_title = QLabel(tr("player.vad_retro_label"))
        vad_layout.addWidget(self.vad_retro_label_title, 2, 0)
        self.vad_retro_slider = QSlider(Qt.Orientation.Horizontal)
        self.vad_retro_slider.setRange(0, 100)
        self.vad_retro_slider.setValue(0)
        self.vad_retro_slider.setFixedWidth(120)
        self.vad_retro_slider.setToolTip(tr("player.tooltip_vad_retro"))
        self.vad_retro_slider.valueChanged.connect(self.on_vad_retro_changed)
        vad_layout.addWidget(self.vad_retro_slider, 2, 1)
        self.vad_retro_label = QLabel("0%")
        self.vad_retro_label.setFixedWidth(35)
        vad_layout.addWidget(self.vad_retro_label, 2, 2)
        
        # DeEsser Preset Popup
        self.deesser_popup = QWidget(self, Qt.WindowType.Popup)
        self.deesser_popup.setObjectName("deesserPopup")
        deesser_layout = QHBoxLayout(self.deesser_popup)
        deesser_layout.setContentsMargins(8, 4, 8, 4)
        
        self.deesser_slider = QSlider(Qt.Orientation.Horizontal)
        self.deesser_slider.setRange(0, 2) # 0=Light, 1=Medium, 2=Strong
        self.deesser_slider.setValue(1)
        self.deesser_slider.setFixedWidth(80)
        self.deesser_slider.valueChanged.connect(self.on_deesser_preset_changed)
        deesser_layout.addWidget(self.deesser_slider)
        
        self.deesser_desc_label = QLabel(tr("player.preset_medium")) # Default
        self.deesser_desc_label.setFixedWidth(60)
        self.deesser_desc_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        deesser_layout.addWidget(self.deesser_desc_label)
        
        # Compressor Preset Popup
        self.compressor_popup = QWidget(self, Qt.WindowType.Popup)
        self.compressor_popup.setObjectName("compressorPopup")
        comp_layout = QHBoxLayout(self.compressor_popup)
        comp_layout.setContentsMargins(8, 4, 8, 4)
        
        self.comp_slider = QSlider(Qt.Orientation.Horizontal)
        self.comp_slider.setRange(0, 2) # 0=Light, 1=Medium, 2=Strong
        self.comp_slider.setValue(1)
        self.comp_slider.setFixedWidth(80)
        self.comp_slider.valueChanged.connect(self.on_compressor_preset_changed)
        comp_layout.addWidget(self.comp_slider)
        
        self.comp_desc_label = QLabel(tr("player.preset_medium")) # Default
        self.comp_desc_label.setFixedWidth(60)
        self.comp_desc_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        comp_layout.addWidget(self.comp_desc_label)
        
        # Pitch Popup
        self.pitch_popup = QWidget(self, Qt.WindowType.Popup)
        self.pitch_popup.setObjectName("pitchPopup")
        pitch_layout = QHBoxLayout(self.pitch_popup)
        pitch_layout.setContentsMargins(8, 4, 8, 4)
        
        self.pitch_slider = QSlider(Qt.Orientation.Horizontal)
        self.pitch_slider.setRange(-120, 120) # -12.0 to +12.0 semitones
        self.pitch_slider.setValue(0)
        self.pitch_slider.setFixedWidth(120)
        self.pitch_slider.valueChanged.connect(self.on_pitch_slider_changed)
        pitch_layout.addWidget(self.pitch_slider)
        
        self.pitch_val_label = QLabel(f"0.0 {tr('player.pitch_label')}")
        self.pitch_val_label.setFixedWidth(60)
        self.pitch_val_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        pitch_layout.addWidget(self.pitch_val_label)
        
        # Volume Boost Popup
        self.volume_boost_popup = QWidget(self, Qt.WindowType.Popup)
        self.volume_boost_popup.setObjectName("volumeBoostPopup")
        vb_layout = QHBoxLayout(self.volume_boost_popup)
        vb_layout.setContentsMargins(8, 4, 8, 4)
        
        self.volume_boost_slider = QSlider(Qt.Orientation.Horizontal)
        self.volume_boost_slider.setRange(200, 400)  # 200% to 400%
        self.volume_boost_slider.setValue(400)  # Default 400%
        self.volume_boost_slider.setSingleStep(100)
        self.volume_boost_slider.setPageStep(100)
        self.volume_boost_slider.setTickPosition(QSlider.TickPosition.TicksBelow)
        self.volume_boost_slider.setTickInterval(100)
        self.volume_boost_slider.setFixedWidth(120)
        self.volume_boost_slider.valueChanged.connect(self.on_volume_boost_level_changed)
        vb_layout.addWidget(self.volume_boost_slider)
        
        self.volume_boost_label = QLabel("400%")
        self.volume_boost_label.setFixedWidth(50)
        self.volume_boost_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        vb_layout.addWidget(self.volume_boost_label)

        # Sleep Timer Popup
        self.timer_popup = QWidget(self, Qt.WindowType.Popup)
        self.timer_popup.setObjectName("timerPopup")
        timer_popup_layout = QVBoxLayout(self.timer_popup)
        timer_popup_layout.setContentsMargins(8, 8, 8, 8)
        timer_popup_layout.setSpacing(6)

        timer_presets_row = QHBoxLayout()
        timer_presets_row.setSpacing(4)
        self.timer_preset_btns = {}
        for mins in (5, 15, 30, 60):
            btn = QPushButton(str(mins))
            btn.setObjectName("timerPresetBtn")
            btn.setToolTip(trf("player.timer_minutes", mins=mins))
            btn.clicked.connect(lambda _checked=False, m=mins: self._on_timer_preset_clicked(m))
            timer_presets_row.addWidget(btn)
            self.timer_preset_btns[mins] = btn
        timer_popup_layout.addLayout(timer_presets_row)

        timer_slider_row = QHBoxLayout()
        timer_slider_row.setSpacing(6)
        self.timer_slider = ClickableSlider(Qt.Orientation.Horizontal)
        self.timer_slider.setRange(1, 90)
        self.timer_slider.setValue(self.timer_minutes)
        self.timer_slider.setFixedWidth(130)
        self.timer_slider.valueChanged.connect(self._on_timer_slider_changed)
        timer_slider_row.addWidget(self.timer_slider)

        self.timer_val_label = QLabel(trf("player.timer_minutes", mins=self.timer_minutes))
        self.timer_val_label.setFixedWidth(55)
        self.timer_val_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        timer_slider_row.addWidget(self.timer_val_label)
        timer_popup_layout.addLayout(timer_slider_row)

        self.timer_chapter_btn = QPushButton(tr("player.timer_end_of_chapter"))
        self.timer_chapter_btn.setCheckable(True)
        self.timer_chapter_btn.setIconSize(QSize(14, 14))
        self.timer_chapter_btn.setObjectName("timerChapterBtn")
        self.timer_chapter_btn.clicked.connect(self._on_timer_chapter_clicked)
        timer_popup_layout.addWidget(self.timer_chapter_btn)

        settings_layout.addLayout(self.btns_row)
        
        # Sliders Row (Volume + Speed)
        sliders_row = QHBoxLayout()
        sliders_row.setSpacing(5)
        
        # Volume
        # Volume (already defined as ClickableSlider above)
        self.volume_slider.setObjectName("volumeSlider")
        self.volume_slider.setMinimumWidth(100)
        self.volume_slider.setToolTip(tr("player.volume"))
        self.volume_slider.valueChanged.connect(self.on_volume_changed)
        sliders_row.addWidget(self.volume_slider)
        
        self.volume_label = QLabel(trf("formats.percent", value=100))
        self.volume_label.setMinimumWidth(45)
        sliders_row.addWidget(self.volume_label)
        
        sliders_row.addStretch()
        
        # Speed
        self.speed_label = SpeedLabel()
        self.speed_label.setObjectName("speedLabel")
        self.speed_label.set_speed(SPEED_NORMAL)
        sliders_row.addWidget(self.speed_label)
        
        self.speed_slider = SpeedSlider()
        self.speed_slider.setObjectName("speedSlider")
        self.speed_slider.setMinimumWidth(100)
        self.speed_slider.setToolTip(tr("player.speed"))
        self.speed_slider.valueChanged.connect(self.on_speed_changed)
        sliders_row.addWidget(self.speed_slider)
        
        settings_layout.addLayout(sliders_row)
        player_layout.addLayout(settings_layout)
        
        # Main Navigation Controls
        controls = QHBoxLayout()
        controls.setSpacing(5)
        
        icon_size = QSize(24, 24)
        
        self.btn_prev = self.create_button("navBtn", tr("player.prev_track"), icon_size)
        self.btn_prev.clicked.connect(self.prev_clicked)
        controls.addWidget(self.btn_prev)
        
        self.btn_rw60 = self.create_button("rewindBtn", tr("player.rewind_60"), icon_size)
        self.btn_rw60.clicked.connect(lambda: self.rewind_clicked.emit(-60))
        controls.addWidget(self.btn_rw60)
        
        self.btn_rw10 = self.create_button("rewindBtn", tr("player.rewind_10"), icon_size)
        self.btn_rw10.clicked.connect(lambda: self.rewind_clicked.emit(-10))
        controls.addWidget(self.btn_rw10)
        
        # Core Play/Pause Action (VisualizerButton)
        self.play_btn = VisualizerButton()
        self.play_btn.setObjectName("playBtn")
        self.play_btn.setToolTip(tr("player.play"))
        self.play_btn.setIconSize(icon_size) # Use smaller icon size for button to leave room for vis? Or standard 32? Let's keep 32.
        self.play_btn.setIconSize(QSize(32, 32))
        self.play_btn.clicked.connect(self.play_clicked)
        self.play_btn.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Fixed
        )
        controls.addWidget(self.play_btn)

        
        self.btn_ff10 = self.create_button("rewindBtn", tr("player.forward_10"), icon_size)
        self.btn_ff10.clicked.connect(lambda: self.rewind_clicked.emit(10))
        controls.addWidget(self.btn_ff10)
        
        self.btn_ff60 = self.create_button("rewindBtn", tr("player.forward_60"), icon_size)
        self.btn_ff60.clicked.connect(lambda: self.rewind_clicked.emit(60))
        controls.addWidget(self.btn_ff60)
        
        self.btn_next = self.create_button("navBtn", tr("player.next_track"), icon_size)
        self.btn_next.clicked.connect(self.next_clicked)
        controls.addWidget(self.btn_next)
        
        player_layout.addLayout(controls)
        
        # File/Track Progress Section
        file_box = QVBoxLayout()

        
        file_times = QHBoxLayout()
        self.time_current = QLabel("0:00")
        self.time_current.setObjectName("timeLabel")
        self.time_duration = QLabel("0:00")
        self.time_duration.setObjectName("timeLabel")
        file_times.addWidget(self.time_current)
        file_times.addStretch()
        file_times.addWidget(self.time_duration)
        file_box.addLayout(file_times)
        
        self.position_slider = QSlider(Qt.Orientation.Horizontal)
        self.position_slider.setRange(0, 1000)
        self.position_slider.sliderPressed.connect(self.on_position_pressed)
        self.position_slider.sliderReleased.connect(self.on_position_released)
        self.position_slider.sliderMoved.connect(self.on_position_moved)
        file_box.addWidget(self.position_slider)
        
        player_layout.addLayout(file_box)
        
        total_box = QVBoxLayout()
        total_box.setSpacing(8)
        
        total_times = QHBoxLayout()
        self.total_percent_label = QLabel(trf("formats.percent", value=0))
        self.total_percent_label.setObjectName("timeLabel")
        self.total_time_label = QLabel("0:00:00")
        self.total_time_label.setObjectName("timeLabel")
        self.total_duration_label = QLabel("0:00:00")
        self.total_duration_label.setObjectName("timeLabel")
        self.time_left_label = QLabel(tr("player.time_left_unknown"))
        self.time_left_label.setObjectName("timeLabel")
        
        total_times.addWidget(self.total_time_label)
        total_times.addWidget(QLabel(tr("player.of"), objectName="timeLabel"))
        total_times.addWidget(self.total_duration_label)
        total_times.addStretch()
        total_times.addWidget(self.total_percent_label)
        total_times.addStretch()
        total_times.addWidget(self.time_left_label)
        total_box.addLayout(total_times)
        
        self.total_progress_bar = BookProgressBar()
        self.total_progress_bar.setTextVisible(False)
        total_box.addWidget(self.total_progress_bar)
        
        player_layout.addLayout(total_box)
        layout.addWidget(player_frame)
        
        # Splitter for subtitle panel and file list
        self.splitter = QSplitter(Qt.Orientation.Vertical)
        self.splitter.setObjectName("playerSplitter")
        
        # Subtitle Panel (between player_frame and file_list)
        self.subtitle_panel = SubtitlePanel()
        self.subtitle_panel.setVisible(False)
        self.splitter.addWidget(self.subtitle_panel)
        
        self.file_list = QListWidget()
        self.file_list.setObjectName("fileList")
        self.file_list.setSelectionMode(QListWidget.SelectionMode.NoSelection)
        self.file_list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.file_list.itemDoubleClicked.connect(self.on_file_double_clicked)
        self.splitter.addWidget(self.file_list)
        
        self.splitter.setCollapsible(0, True)
        self.splitter.setCollapsible(1, True)
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        
        layout.addWidget(self.splitter)
        
        # Seek Tooltip
        self.seek_tooltip = QLabel(self)
        self.seek_tooltip.setObjectName("seekTooltip")
        self.seek_tooltip.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.seek_tooltip.hide()
    
    def create_button(self, object_name: str, tooltip: str, icon_size: QSize) -> QPushButton:
        btn = QPushButton()
        btn.setObjectName(object_name)
        btn.setToolTip(tooltip)
        btn.setIconSize(icon_size)
        return btn

    
    def update_buttons_layout(self, order: list, visibility: dict):
        """Reorder and update visibility of player action buttons, keeping left and right groups aligned"""
        while self.btns_row.count():
            item = self.btns_row.takeAt(0)
            widget = item.widget()
            if widget:
                widget.setParent(self)

        has_stretch = False
        for key in order:
            if key == "separator":
                self.btns_row.addStretch(1)
                has_stretch = True
                continue
            widget = self.action_buttons.get(key)
            if widget:
                is_visible = visibility.get(key, True)
                widget.setVisible(is_visible)
                self.btns_row.addWidget(widget)

        if not has_stretch:
            self.btns_row.addStretch(1)

    def load_icons(self):
        self.play_icon = get_icon("play")
        self.pause_icon = get_icon("pause")
        self.next_icon = get_icon("next")
        self.timer_next_icon = get_icon("next", stroke_width=3.0)
        
        self.play_btn.setIcon(self.play_icon)
        self.btn_prev.setIcon(get_icon("prev"))
        self.btn_next.setIcon(self.next_icon)
        self.btn_rw10.setIcon(get_icon("rewind_10"))
        self.btn_rw60.setIcon(get_icon("rewind_60"))
        self.btn_ff10.setIcon(get_icon("forward_10"))
        self.btn_ff60.setIcon(get_icon("forward_60"))
        if hasattr(self, 'timer_chapter_btn') and self.timer_chapter_btn:
            self.timer_chapter_btn.setIcon(self.timer_next_icon)
        if hasattr(self, 'timer_btn') and self.timer_btn:
            self.timer_btn.set_corner_icon(get_icon("info_duration", stroke_width=2.6))
            if self.timer_btn.isChecked() and self.timer_mode == "end_of_chapter":
                self.timer_btn.setIcon(self.timer_next_icon)
    
    def on_volume_changed(self, value: int):
        self.volume_label.setText(trf("formats.percent", value=value))
        self.volume_changed.emit(value)
    
    def on_speed_changed(self, value: int):
        self.speed_label.set_speed(value)
        self.speed_changed.emit(value)
    
    def on_position_pressed(self):
        if self.current_file_duration <= 0:
            return
        self.slider_dragging = True
        self._update_seek_tooltip(self.position_slider.value())
        self.seek_tooltip.show()
    
    def on_position_released(self):
        self.seek_tooltip.hide()
        if not self.slider_dragging:
            return
        self.slider_dragging = False
        val = min(self.position_slider.value(), 999)
        self.position_changed.emit(val / 1000.0)
    
    def on_position_moved(self, value: int):
        if self.current_file_duration <= 0:
            return
        self._update_seek_tooltip(value)
        self.seek_tooltip.show()
        
    def _update_seek_tooltip(self, value: int):
        """Calculate, format, and position the seek tooltip above the slider handle"""
        if self.current_file_duration <= 0:
            return

        # Calculate time based on slider value (0-1000 range)
        fraction = value / 1000.0
        time_sec = fraction * self.current_file_duration

        # Adjust display time by speed for real listening time, to match time_current
        display_time = time_sec / self.current_speed if self.current_speed > 0 else time_sec

        # Format text
        if self.current_file_duration >= 3600:
            text = format_time(display_time)
        else:
            text = format_time_short(display_time)
        self.seek_tooltip.setText(text)
        self.seek_tooltip.adjustSize()

        # Calculate horizontal handle position
        opt = QStyleOptionSlider()
        self.position_slider.initStyleOption(opt)
        slider_len = self.position_slider.style().pixelMetric(
            QStyle.PixelMetric.PM_SliderLength, opt, self.position_slider
        )
        available_width = self.position_slider.width() - slider_len
        
        if available_width > 0:
            x_local = int(fraction * available_width) + (slider_len // 2)
        else:
            x_local = slider_len // 2

        # Map local slider coordinates to PlayerWidget (self)
        tooltip_width = self.seek_tooltip.sizeHint().width()
        tooltip_height = self.seek_tooltip.sizeHint().height()

        parent_pos = self.position_slider.mapTo(self, QPoint(x_local, 0))
        x_parent = parent_pos.x() - (tooltip_width // 2)
        y_parent = parent_pos.y() - tooltip_height - 6  # 6px spacing above the slider

        # Ensure the tooltip stays within PlayerWidget horizontal bounds
        x_parent = max(5, min(x_parent, self.width() - tooltip_width - 5))

        self.seek_tooltip.move(x_parent, y_parent)
    
    def on_file_double_clicked(self, item):
        index = self.file_list.row(item)
        self.file_selected.emit(index)
    
    def set_playing(self, is_playing: bool):
        self.play_btn.setIcon(self.pause_icon if is_playing else self.play_icon)
        self.play_btn.setToolTip(tr("player.pause") if is_playing else tr("player.play"))

    def set_stream_loading(self, loading: bool):
        """Show or hide the connecting/loading progress bar on the play button."""
        if hasattr(self, "play_btn") and hasattr(self.play_btn, "set_loading"):
            self.play_btn.set_loading(loading)
    
    def update_file_progress(self, position: float, duration: float, speed: float = 1.0):
        self.current_file_duration = duration
        self.current_speed = speed
        if self.seek_tooltip.isVisible():
            self._update_seek_tooltip(self.position_slider.value())
        if not self.slider_dragging:
            display_pos = position / speed if speed > 0 else position
            if duration >= 3600:
                self.time_current.setText(format_time(display_pos))
            else:
                self.time_current.setText(format_time_short(display_pos))
                
            if duration > 0:
                self.position_slider.setValue(int((position / duration) * 1000))
        
        display_dur = duration / speed if speed > 0 else duration
        if duration >= 3600:
            self.time_duration.setText(format_time(display_dur))
        else:
            self.time_duration.setText(format_time_short(display_dur))
    
    def update_total_progress(self, current: float, total: float, speed: float = 1.0):
        if speed > 0:
            self.total_time_label.setText(format_time(current / speed))
            self.total_duration_label.setText(format_time(total / speed))
        else:
            self.total_time_label.setText(format_time(current))
            self.total_duration_label.setText(format_time(total))
        
        if total > 0:
            val = int((current / total) * 10000)
            self.total_progress_bar.setValue(val)
            percent = 100 if current >= total - 1 else int((current / total) * 100)
            self.total_percent_label.setText(trf("formats.percent", value=percent))
            
            time_left = (total - current) / speed
            self.time_left_label.setText(trf("player.time_left", time=format_time(time_left)))
        else:
            self.time_left_label.setText(tr("player.time_left_unknown"))
    
    def _on_subtitles_toggled(self, checked: bool):
        """Show/hide the subtitle panel"""
        if not checked:
            if self.subtitle_panel.isVisible():
                self._saved_splitter_state = self.splitter.saveState()
            self.subtitle_panel.setVisible(False)
        else:
            self.subtitle_panel.setVisible(True)
            if hasattr(self, '_saved_splitter_state') and self._saved_splitter_state:
                self.splitter.restoreState(self._saved_splitter_state)
        self.subtitles_toggled_signal.emit(checked)
        
    def on_id3_toggled(self, checked):
        self.show_id3 = checked
        if hasattr(self, 'last_files_list') and self.last_files_list:
            current_row = self.file_list.currentRow()
            self.load_files(self.last_files_list, current_row)
        self.id3_toggled_signal.emit(checked)
    
    def on_auto_rewind_toggled(self, checked):
        self.auto_rewind_toggled_signal.emit(checked)

    def on_deesser_toggled(self, checked):
        self.deesser_toggled_signal.emit(checked)

    def on_compressor_toggled(self, checked):
        self.compressor_toggled_signal.emit(checked)
    
    def on_noise_suppression_toggled(self, checked):
        self.noise_suppression_toggled_signal.emit(checked)
    
    def _show_popup_for_button(self, popup: QWidget, button: QWidget):
        """Show a popup anchored to button, clamped within the current screen bounds."""
        popup.adjustSize()
        w = popup.width()
        h = popup.height()

        btn_top_left = button.mapToGlobal(QPoint(0, 0))
        btn_bottom_left = button.mapToGlobal(QPoint(0, button.height()))
        x = btn_bottom_left.x()
        y = btn_bottom_left.y()

        screen = QApplication.screenAt(btn_top_left) or button.screen() or QApplication.primaryScreen()
        if screen is not None:
            # Intersect with screen.geometry() because on Windows with fractional DPI
            # and a docked taskbar, availableGeometry() can extend past the physical screen edge.
            screen_geo = screen.availableGeometry().intersected(screen.geometry())
            if screen_geo.isEmpty():
                screen_geo = screen.geometry()
            margin = 8

            max_x = screen_geo.right() - w - margin
            x = max(screen_geo.left() + margin, min(x, max_x))

            if y + h > screen_geo.bottom() - margin:
                above_y = btn_top_left.y() - h
                if above_y >= screen_geo.top() + margin:
                    y = above_y
                else:
                    y = max(screen_geo.top() + margin, screen_geo.bottom() - h - margin)
            elif y < screen_geo.top() + margin:
                y = screen_geo.top() + margin

        popup.move(x, y)
        popup.show()

    def show_vad_slider_popup(self, pos):
        """Show VAD threshold slider popup on right-click"""
        self._show_popup_for_button(self.vad_popup, self.noise_suppression_btn)
    
    def on_vad_threshold_changed(self, value):
        """Handle VAD threshold slider change"""
        self.vad_label.setText(f"{value}%")
        self.vad_threshold_changed_signal.emit(value)
    
    def set_vad_threshold_value(self, value: int):
        """Set VAD slider value programmatically (from settings)"""
        self.vad_slider.blockSignals(True)
        self.vad_slider.setValue(value)
        self.vad_label.setText(f"{value}%")
        self.vad_slider.blockSignals(False)

    def on_vad_grace_changed(self, value: int):
        """Handle VAD Grace Period slider change"""
        self.vad_grace_label.setText(f"{value}%")
        self.vad_grace_period_changed_signal.emit(value)

    def set_vad_grace_value(self, value: int):
        """Set VAD Grace Period slider value programmatically"""
        self.vad_grace_slider.blockSignals(True)
        self.vad_grace_slider.setValue(value)
        self.vad_grace_label.setText(f"{value}%")
        self.vad_grace_slider.blockSignals(False)

    def on_vad_retro_changed(self, value: int):
        """Handle Retroactive VAD Grace slider change"""
        self.vad_retro_label.setText(f"{value}%")
        self.vad_retroactive_grace_changed_signal.emit(value)

    def set_vad_retro_value(self, value: int):
        """Programmatically update VAD retroactive grace slider"""
        self.vad_retro_slider.blockSignals(True)
        self.vad_retro_slider.setValue(int(value))
        self.vad_retro_label.setText(f"{value}%")
        self.vad_retro_slider.blockSignals(False)

    def show_deesser_popup(self, pos):
        """Show DeEsser preset popup below the button"""
        self._show_popup_for_button(self.deesser_popup, self.deesser_btn)

    def on_deesser_preset_changed(self, value: int):
        """Handle changes to DeEsser preset slider"""
        # Update label text
        labels = {
            0: tr("player.preset_light"),
            1: tr("player.preset_medium"),
            2: tr("player.preset_strong")
        }
        self.deesser_desc_label.setText(labels.get(value, ""))
        self.deesser_preset_changed_signal.emit(value)

    def set_deesser_preset_value(self, value: int):
        """Programmatically set DeEsser preset"""
        self.deesser_slider.blockSignals(True)
        self.deesser_slider.setValue(value)
        # Also update label
        labels = {
            0: tr("player.preset_light"),
            1: tr("player.preset_medium"),
            2: tr("player.preset_strong")
        }
        self.deesser_desc_label.setText(labels.get(value, ""))
        self.deesser_slider.blockSignals(False)

    def show_compressor_popup(self, pos):
        """Show Compressor preset popup below the button"""
        self._show_popup_for_button(self.compressor_popup, self.compressor_btn)

    def on_compressor_preset_changed(self, value: int):
        """Handle changes to Compressor preset slider"""
        labels = {
            0: tr("player.preset_light"),
            1: tr("player.preset_medium"),
            2: tr("player.preset_strong")
        }
        self.comp_desc_label.setText(labels.get(value, ""))
        self.compressor_preset_changed_signal.emit(value)

    def set_compressor_preset_value(self, value: int):
        """Programmatically set Compressor preset"""
        self.comp_slider.blockSignals(True)
        self.comp_slider.setValue(value)
        # Also update label
        labels = {
            0: tr("player.preset_light"),
            1: tr("player.preset_medium"),
            2: tr("player.preset_strong")
        }
        self.comp_desc_label.setText(labels.get(value, ""))
        self.comp_slider.blockSignals(False)

    def on_pitch_toggled(self, checked):
        self.pitch_toggled_signal.emit(checked)

    def show_pitch_popup(self, pos):
        """Show Pitch settings popup below the button"""
        self._show_popup_for_button(self.pitch_popup, self.pitch_btn)

    def on_pitch_slider_changed(self, value: int):
        """Handle pitch slider change (value is x10 semitones)"""
        semitones = value / 10.0
        self.pitch_val_label.setText(f"{semitones:+.1f} {tr('player.pitch_label')}")
        self.pitch_changed_signal.emit(semitones)

    def set_pitch_value(self, semitones: float):
        """Programmatically set pitch value"""
        self.pitch_slider.blockSignals(True)
        self.pitch_slider.setValue(int(semitones * 10))
        self.pitch_val_label.setText(f"{semitones:+.1f} {tr('player.pitch_label')}")
        self.pitch_slider.blockSignals(False)

    def on_mono_toggled(self, checked):
        self.mono_toggled_signal.emit(checked)

    def on_volume_boost_toggled(self, checked):
        self.volume_boost_toggled_signal.emit(checked)

    def show_volume_boost_popup(self, pos):
        """Show Volume Boost level popup below the button"""
        self._show_popup_for_button(self.volume_boost_popup, self.volume_boost_btn)

    def on_volume_boost_level_changed(self, value: int):
        """Handle volume boost level slider change (200-400)"""
        snapped = round(value / 100) * 100
        if snapped != value:
            self.volume_boost_slider.blockSignals(True)
            self.volume_boost_slider.setValue(snapped)
            self.volume_boost_slider.blockSignals(False)
            value = snapped
        self.volume_boost_level = value / 100.0
        self.volume_boost_label.setText(f"{value}%")
        self.volume_boost_level_changed_signal.emit(self.volume_boost_level)

    def set_volume_boost_level_value(self, level: float):
        """Programmatically set volume boost level (2.0-4.0)"""
        self.volume_boost_slider.blockSignals(True)
        value = int(level * 100)
        self.volume_boost_slider.setValue(value)
        self.volume_boost_label.setText(f"{value}%")
        self.volume_boost_slider.blockSignals(False)

    def show_timer_popup(self, pos=None):
        """Show sleep timer settings popup below timer button"""
        self._show_popup_for_button(self.timer_popup, self.timer_btn)

    def _on_timer_btn_clicked(self):
        """Handle left click on timer button: toggle on/off without showing popup"""
        is_active = self.timer_btn.isChecked()
        if is_active:
            # Turning ON with current timer_mode and timer_minutes
            self.timer_toggled_signal.emit(True)
        else:
            # Turning OFF
            self.timer_toggled_signal.emit(False)
            self.timer_btn.setIcon(QIcon())
            self.timer_btn.setText(tr("player.btn_timer"))
            self.timer_btn.setToolTip(tr("player.tooltip_timer"))
            self.timer_chapter_btn.setChecked(self.timer_mode == "end_of_chapter")

    def _on_timer_preset_clicked(self, minutes: int):
        """Handle preset button click in sleep timer popup"""
        self.timer_slider.blockSignals(True)
        self.timer_slider.setValue(minutes)
        self.timer_slider.blockSignals(False)
        self._on_timer_slider_changed(minutes)

    def _on_timer_slider_changed(self, value: int):
        """Handle minutes slider change in sleep timer popup"""
        self.timer_minutes = value
        self.timer_mode = "minutes"
        self.timer_val_label.setText(trf("player.timer_minutes", mins=value))
        self.timer_chapter_btn.setChecked(False)
        self.timer_btn.setIcon(QIcon())
        self.timer_minutes_changed_signal.emit(value)
        self.timer_mode_changed_signal.emit("minutes")
        if not self.timer_btn.isChecked():
            self.timer_btn.setChecked(True)
            self.timer_toggled_signal.emit(True)

    def _on_timer_chapter_clicked(self, checked: bool = False):
        """Handle 'End of chapter' checkbox click in sleep timer popup"""
        if checked:
            self.timer_mode = "end_of_chapter"
            self.timer_btn.setIcon(self.timer_next_icon)
            self.timer_btn.setText("")
            self.timer_mode_changed_signal.emit("end_of_chapter")
            if not self.timer_btn.isChecked():
                self.timer_btn.setChecked(True)
                self.timer_toggled_signal.emit(True)
        else:
            self.timer_mode = "minutes"
            self.timer_btn.setIcon(QIcon())
            if self.timer_btn.isChecked():
                self.timer_mode_changed_signal.emit("minutes")

    def set_timer_active(self, active: bool, text: Optional[str] = None, tooltip: Optional[str] = None):
        """Update timer button appearance from main window timer tick"""
        self.timer_btn.blockSignals(True)
        self.timer_btn.setChecked(active)
        self.timer_btn.blockSignals(False)
        self.timer_btn.set_timer_running(active)
        if active:
            if self.timer_mode == "end_of_chapter":
                self.timer_btn.setIcon(self.timer_next_icon)
                self.timer_btn.setText("")
            else:
                self.timer_btn.setIcon(QIcon())
                if text:
                    self.timer_btn.setText(text)
            if tooltip:
                self.timer_btn.setToolTip(tooltip)
        else:
            self.timer_btn.setIcon(QIcon())
            self.timer_btn.setText(tr("player.btn_timer"))
            self.timer_btn.setToolTip(tr("player.tooltip_timer"))
        self.timer_chapter_btn.setChecked(self.timer_mode == "end_of_chapter")

    def set_timer_minutes_value(self, minutes: int):
        """Set timer minutes slider programmatically"""
        self.timer_minutes = max(1, min(90, minutes))
        self.timer_slider.blockSignals(True)
        self.timer_slider.setValue(self.timer_minutes)
        self.timer_val_label.setText(trf("player.timer_minutes", mins=self.timer_minutes))
        self.timer_slider.blockSignals(False)

    
    def set_noise_suppression_active(self, active: bool):
        """Visual indicator when noise suppression is processing"""
        self.noise_suppression_btn.setProperty("processing", active)
        self.noise_suppression_btn.style().unpolish(self.noise_suppression_btn)
        self.noise_suppression_btn.style().polish(self.noise_suppression_btn)
    
    def load_files(self, files_list: list, current_index: int = 0):
        self.last_files_list = files_list
        self.file_list.clear()
        
        for i, file_info in enumerate(files_list):
            duration = file_info.get('duration', 0)
            if duration >= 3600:
                dur_str = format_time(duration)
            else:
                dur_str = format_time_short(duration)
            display_name = file_info['name']
            
            if self.show_id3 and file_info.get('tag_title'):
                display_name = file_info['tag_title']
            
            list_item = QListWidgetItem(
                trf("formats.file_number", 
                    number=i+1, 
                    name=display_name, 
                    duration=dur_str)
            )
            list_item.setData(Qt.ItemDataRole.UserRole, file_info['path'])
            self.file_list.addItem(list_item)
        
        if 0 <= current_index < len(files_list):
            self.file_list.setCurrentRow(current_index)
            self.highlight_current_file(current_index)
    
    def highlight_current_file(self, index: int):
        for i in range(self.file_list.count()):
            item = self.file_list.item(i)
            original_text = item.data(Qt.ItemDataRole.UserRole + 1)
            if not original_text and i == index:
                original_text = item.text()
                item.setData(Qt.ItemDataRole.UserRole + 1, original_text)
            
            if i == index:
                item.setText(trf("formats.playing_indicator", text=original_text))
                font = item.font()
                font.setBold(True)
                item.setFont(font)
            else:
                if original_text:
                    item.setText(original_text)
                    item.setData(Qt.ItemDataRole.UserRole + 1, None)
                
                font = item.font()
                font.setBold(False)
                item.setFont(font)
    
    def set_speed(self, value: int):
        with QSignalBlocker(self.speed_slider):
            self.speed_slider.setValue(value)
        self.speed_label.set_speed(self.speed_slider.value())

    def set_speed_available(self, enabled: bool):
        self.speed_slider.setEnabled(enabled)
    
    def set_volume(self, value: int):
        self.volume_slider.setValue(value)
        self.volume_label.setText(trf("formats.percent", value=value))
    
    def update_texts(self):
        """Update UI texts when language changes"""
        # Buttons
        if hasattr(self, 'timer_btn') and self.timer_btn:
            if not self.timer_btn.isChecked():
                self.timer_btn.setText(tr("player.btn_timer"))
                self.timer_btn.setToolTip(tr("player.tooltip_timer"))
        if hasattr(self, 'timer_chapter_btn') and self.timer_chapter_btn:
            self.timer_chapter_btn.setText(tr("player.timer_end_of_chapter"))
        if hasattr(self, 'timer_val_label') and self.timer_val_label:
            self.timer_val_label.setText(trf("player.timer_minutes", mins=self.timer_minutes))
        if hasattr(self, 'timer_preset_btns') and self.timer_preset_btns:
            for mins, btn in self.timer_preset_btns.items():
                btn.setToolTip(trf("player.timer_minutes", mins=mins))

        self.id3_btn.setText(tr("player.btn_id3"))
        self.id3_btn.setToolTip(tr("player.show_id3"))
        
        if hasattr(self, 'subtitles_btn') and self.subtitles_btn:
            self.subtitles_btn.setText(tr("player.btn_subtitles"))
            self.subtitles_btn.setToolTip(tr("player.show_subtitles"))
        
        self.bookmarks_btn.setText(tr("bookmarks.button_label"))
        self.bookmarks_btn.setToolTip(tr("bookmarks.list_title"))
        if hasattr(self, 'add_bookmark_btn') and self.add_bookmark_btn:
            self.add_bookmark_btn.setToolTip(tr("bookmarks.add"))
        
        self.auto_rewind_btn.setText(tr("player.btn_autorewind"))
        self.auto_rewind_btn.setToolTip(tr("player.tooltip_auto_rewind"))
        
        self.deesser_btn.setText(tr("player.btn_deesser"))
        self.deesser_btn.setToolTip(tr("player.tooltip_deesser"))
        
        self.compressor_btn.setText(tr("player.btn_compressor"))
        self.compressor_btn.setToolTip(tr("player.tooltip_compressor"))
        
        self.noise_suppression_btn.setText(tr("player.btn_noise_suppression"))
        if self.noise_suppression_btn.isEnabled():
            self.noise_suppression_btn.setToolTip(tr("player.tooltip_noise_suppression"))
        else:
            self.noise_suppression_btn.setToolTip(
                tr("player.tooltip_noise_suppression_windows_only")
            )
        
        self.pitch_btn.setText(tr("player.btn_pitch"))
        self.pitch_btn.setToolTip(tr("player.tooltip_pitch"))
        
        self.mono_btn.setText(tr("player.btn_mono"))
        self.mono_btn.setToolTip(tr("player.tooltip_mono"))
        
        self.volume_boost_btn.setText(tr("player.btn_volume_boost"))
        self.volume_boost_btn.setToolTip(tr("player.tooltip_volume_boost"))
        
        # Sliders
        self.volume_slider.setToolTip(tr("player.volume"))
        self.speed_slider.setToolTip(tr("player.speed"))
        
        # Update dynamic labels
        self.speed_label.set_speed(self.speed_slider.value())
        self.volume_label.setText(trf("formats.percent", value=self.volume_slider.value()))
        
        # Control Buttons Tooltips
        self.btn_prev.setToolTip(tr("player.prev_track"))
        self.btn_next.setToolTip(tr("player.next_track"))
        self.btn_rw60.setToolTip(tr("player.rewind_60"))
        self.btn_rw10.setToolTip(tr("player.rewind_10"))
        self.btn_ff10.setToolTip(tr("player.forward_10"))
        self.btn_ff60.setToolTip(tr("player.forward_60"))
        self.play_btn.setToolTip(tr("player.play"))
        
        # Popups
        if hasattr(self, 'deesser_desc_label'):
             # Re-trigger preset changed to update label text
             self.on_deesser_preset_changed(self.deesser_preset)
             
        if hasattr(self, 'comp_desc_label'):
             self.on_compressor_preset_changed(self.compressor_preset)
             
        if hasattr(self, 'vad_label'):
            # Update VAD labels if needed, though they are usually numeric. 
            # But the static labels "Sensitivity:", etc are in the popup layout.
            if hasattr(self, 'vad_sens_label_title'):
                self.vad_sens_label_title.setText(tr("player.vad_sens_label"))
            if hasattr(self, 'vad_grace_label_title'):
                self.vad_grace_label_title.setText(tr("player.vad_grace_label"))
            if hasattr(self, 'vad_retro_label_title'):
                self.vad_retro_label_title.setText(tr("player.vad_retro_label"))
            
            # Update tooltips for VAD sliders
            if hasattr(self, 'vad_slider'):
                self.vad_slider.setToolTip(tr("player.tooltip_vad_threshold"))
            if hasattr(self, 'vad_grace_slider'):
                self.vad_grace_slider.setToolTip(tr("player.tooltip_vad_grace"))
            if hasattr(self, 'vad_retro_slider'):
                self.vad_retro_slider.setToolTip(tr("player.tooltip_vad_retro"))
        
        if hasattr(self, 'pitch_val_label'):
             # Update pitch label unit "st"
             semitones = self.pitch_slider.value() / 10.0
             self.pitch_val_label.setText(f"{semitones:+.1f} {tr('player.pitch_label')}")

        if hasattr(self, 'subtitle_panel') and self.subtitle_panel:
             self.subtitle_panel.update_texts()


def _get_win32_monitor_work_rects(screen_name: str, fallback_x: int, fallback_y: int):
    """Return (rcMonitor, rcWork) tuples via Win32 EnumDisplayMonitors matched by szDevice, with MonitorFromPoint fallback."""
    import ctypes
    from ctypes import wintypes

    class _MONITORINFOEXW(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("rcMonitor", wintypes.RECT),
            ("rcWork", wintypes.RECT),
            ("dwFlags", wintypes.DWORD),
            ("szDevice", wintypes.WCHAR * 32),
        ]

    user32 = ctypes.windll.user32
    matched = []

    if screen_name:
        enum_proc_type = ctypes.WINFUNCTYPE(
            wintypes.BOOL,
            wintypes.HMONITOR,
            wintypes.HDC,
            ctypes.POINTER(wintypes.RECT),
            wintypes.LPARAM,
        )

        def _callback(hmon, _hdc, _lprect, _lparam):
            info = _MONITORINFOEXW()
            info.cbSize = ctypes.sizeof(_MONITORINFOEXW)
            if user32.GetMonitorInfoW(hmon, ctypes.byref(info)) and info.szDevice == screen_name:
                m, w = info.rcMonitor, info.rcWork
                matched.append(
                    (
                        (m.left, m.top, m.right, m.bottom),
                        (w.left, w.top, w.right, w.bottom),
                    )
                )
                return False
            return True

        user32.EnumDisplayMonitors(None, None, enum_proc_type(_callback), 0)
        if matched:
            return matched[0]

    pt = wintypes.POINT(fallback_x, fallback_y)
    hmon = user32.MonitorFromPoint(pt, 2)  # MONITOR_DEFAULTTONEAREST
    if hmon:
        info = _MONITORINFOEXW()
        info.cbSize = ctypes.sizeof(_MONITORINFOEXW)
        if user32.GetMonitorInfoW(hmon, ctypes.byref(info)):
            m, w = info.rcMonitor, info.rcWork
            return (
                (m.left, m.top, m.right, m.bottom),
                (w.left, w.top, w.right, w.bottom),
            )
    return None


def get_screen_available_geometry(screen) -> QRect:
    """Return accurate logical availableGeometry() for a screen (working around Qt6 Win32 DPI bug)."""
    if screen is None:
        return QRect(0, 0, 1920, 1080)

    geo = screen.geometry()
    avail = screen.availableGeometry()

    if sys.platform == "win32":
        try:
            dpr = screen.devicePixelRatio() or 1.0
            center = geo.center()
            rects = _get_win32_monitor_work_rects(
                screen.name() or "",
                int(round(center.x() * dpr)),
                int(round(center.y() * dpr)),
            )
            if rects is not None:
                (m_left, m_top, _, _), (w_left, w_top, w_right, w_bottom) = rects
                x = geo.x() + round((w_left - m_left) / dpr)
                y = geo.y() + round((w_top - m_top) / dpr)
                width = round((w_right - w_left) / dpr)
                height = round((w_bottom - w_top) / dpr)
                fixed = QRect(x, y, width, height).intersected(geo)
                if fixed.isValid():
                    return fixed
        except Exception:
            pass

    intersected = avail.intersected(geo)
    return intersected if intersected.isValid() else avail


def snap_point_to_rect(
    pos: QPoint, size: QSize, bounds: QRect, snap_distance: int = 16
) -> QPoint:
    """Keep widget inside bounds and snap to edges/corners within snap_distance."""
    min_x = bounds.x()
    max_x = max(min_x, bounds.x() + bounds.width() - size.width())
    min_y = bounds.y()
    max_y = max(min_y, bounds.y() + bounds.height() - size.height())

    x = max(min_x, min(pos.x(), max_x))
    y = max(min_y, min(pos.y(), max_y))

    if abs(x - min_x) <= snap_distance:
        x = min_x
    elif abs(x - max_x) <= snap_distance:
        x = max_x

    if abs(y - min_y) <= snap_distance:
        y = min_y
    elif abs(y - max_y) <= snap_distance:
        y = max_y

    return QPoint(x, y)


def clamp_point_to_screens(
    pos: Optional[QPoint], size: QSize, screen_rects: List[QRect], margin: int = 8
) -> QPoint:
    """Ensure saved position is visible on an active screen, falling back to primary bottom-right."""
    if not screen_rects:
        return pos if pos is not None else QPoint(margin, margin)

    primary = screen_rects[0]
    default_x = max(primary.x(), primary.x() + primary.width() - size.width() - margin)
    default_y = max(primary.y(), primary.y() + primary.height() - size.height() - margin)
    default_pos = QPoint(default_x, default_y)

    if pos is None:
        return default_pos

    widget_rect = QRect(pos, size)
    min_overlap_w = min(24, size.width())
    min_overlap_h = min(24, size.height())

    for rect in screen_rects:
        intersection = widget_rect.intersected(rect)
        if intersection.width() >= min_overlap_w and intersection.height() >= min_overlap_h:
            return snap_point_to_rect(pos, size, rect, snap_distance=0)

    return default_pos


class MicroDragHandle(QWidget):
    """Compact vertical grip handle for dragging and double-clicking to restore."""

    double_clicked = pyqtSignal()

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setObjectName("microDragHandle")
        self.setFixedWidth(12)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.update_texts()
        self._hovered = False

    def update_texts(self):
        self.setToolTip(tr("micro.drag_tooltip"))

    def enterEvent(self, event):
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
        event.ignore()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.setCursor(Qt.CursorShape.OpenHandCursor)
        event.ignore()

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.double_clicked.emit()
            event.accept()
            return
        event.ignore()

    def paintEvent(self, event: QPaintEvent):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        dot_color = QColor("#a0a0a0")
        try:
            from styles import StyleManager

            prop_name = "delegate_accent" if self._hovered else "delegate_text_dim"
            _, theme_color = StyleManager.get_theme_property(prop_name)
            if theme_color and theme_color.isValid():
                dot_color = QColor(theme_color)
        except Exception:
            if self._hovered:
                dot_color = QColor("#018574")

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(dot_color))

        cols = 2
        rows = 4
        dot_size = 2.2
        col_gap = 4.0
        row_gap = 5.0
        total_w = (cols - 1) * col_gap + dot_size
        total_h = (rows - 1) * row_gap + dot_size
        start_x = (self.width() - total_w) / 2.0
        start_y = (self.height() - total_h) / 2.0

        for r in range(rows):
            for c in range(cols):
                x = start_x + c * col_gap
                y = start_y + r * row_gap
                painter.drawEllipse(QRectF(x, y, dot_size, dot_size))


class MicroPlayerWidget(QWidget):
    """Ultra-compact floating player widget for corner/overlay playback control."""

    play_clicked = pyqtSignal()
    rewind_clicked = pyqtSignal(int)
    volume_step_requested = pyqtSignal(int)
    speed_changed = pyqtSignal(int)
    restore_requested = pyqtSignal()
    always_on_top_toggled = pyqtSignal(bool)
    minimize_to_tray_toggled = pyqtSignal(bool)
    opacity_changed = pyqtSignal(float)
    close_requested = pyqtSignal()

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setObjectName("microPlayerWindow")
        self.setWindowFlags(
            Qt.WindowType.Window
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setFixedSize(196, 46)

        self._is_playing = False
        self._always_on_top = True
        self._minimize_to_tray = False
        self._opacity = 1.0
        self._speed_pos = SPEED_NORMAL
        self._speed_available = True
        self._menu_speed_slider = None
        self._book_title = ""
        self._dragging = False
        self._drag_offset = QPoint()
        self._allow_close = False

        self._setup_ui()
        self.load_icons()
        self.update_texts()

    def _setup_ui(self):
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        self.container = QFrame(self)
        self.container.setObjectName("microPlayerContainer")
        root_layout.addWidget(self.container)

        main_layout = QHBoxLayout(self.container)
        main_layout.setContentsMargins(2, 4, 5, 2)
        main_layout.setSpacing(3)

        self.drag_handle = MicroDragHandle(self.container)
        self.drag_handle.double_clicked.connect(self.restore_requested.emit)
        main_layout.addWidget(self.drag_handle)

        right_col = QVBoxLayout()
        right_col.setContentsMargins(0, 0, 0, 0)
        right_col.setSpacing(2)

        controls_row = QHBoxLayout()
        controls_row.setContentsMargins(0, 0, 0, 0)
        controls_row.setSpacing(3)

        self.btn_rw10 = QPushButton(self.container)
        self.btn_rw10.setObjectName("microRewindBtn")
        self.btn_rw10.setFixedSize(32, 32)
        self.btn_rw10.setIconSize(QSize(18, 18))
        self.btn_rw10.clicked.connect(lambda: self.rewind_clicked.emit(-10))
        controls_row.addWidget(self.btn_rw10)

        self.play_btn = VisualizerButton(self.container)
        self.play_btn.setObjectName("microPlayBtn")
        self.play_btn.setFixedHeight(32)
        self.play_btn.setMinimumWidth(52)
        self.play_btn.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        self.play_btn.setIconSize(QSize(18, 18))
        self.play_btn.clicked.connect(self.play_clicked.emit)
        controls_row.addWidget(self.play_btn, 1)

        self.btn_ff10 = QPushButton(self.container)
        self.btn_ff10.setObjectName("microRewindBtn")
        self.btn_ff10.setFixedSize(32, 32)
        self.btn_ff10.setIconSize(QSize(18, 18))
        self.btn_ff10.clicked.connect(lambda: self.rewind_clicked.emit(10))
        controls_row.addWidget(self.btn_ff10)

        self.btn_restore = QPushButton(self.container)
        self.btn_restore.setObjectName("microRestoreBtn")
        self.btn_restore.setFixedSize(26, 32)
        self.btn_restore.setIconSize(QSize(14, 14))
        self.btn_restore.clicked.connect(self.restore_requested.emit)
        controls_row.addWidget(self.btn_restore)

        right_col.addLayout(controls_row)

        self.progress_bar = QProgressBar(self.container)
        self.progress_bar.setObjectName("microBookProgressBar")
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setRange(0, 1000)
        self.progress_bar.setValue(0)
        self.progress_bar.setFixedHeight(4)
        self.progress_bar.setAttribute(
            Qt.WidgetAttribute.WA_TransparentForMouseEvents, True
        )
        right_col.addWidget(self.progress_bar)

        main_layout.addLayout(right_col, 1)

    def set_player(self, player):
        self.play_btn.set_player(player)

    def set_visualizer_enabled(self, enabled: bool):
        self.play_btn.visualizer_enabled = bool(enabled)
        self.play_btn.update()

    def set_stream_loading(self, loading: bool):
        self.play_btn.set_loading(bool(loading))

    def set_playing(self, is_playing: bool):
        self._is_playing = bool(is_playing)
        self.play_btn.setIcon(self.pause_icon if self._is_playing else self.play_icon)
        self.play_btn.setToolTip(
            tr("player.pause") if self._is_playing else tr("player.play")
        )

    def _update_window_title(self):
        if self._book_title:
            self.setWindowTitle(trf("window.title_with_book", title=self._book_title))
        else:
            self.setWindowTitle(tr("window.title"))

    def set_book_title(self, title: str):
        self._book_title = title or ""
        self._update_window_title()

    def update_book_progress(self, current_total: float, total_duration: float):
        if total_duration > 0:
            ratio = max(0.0, min(1.0, current_total / total_duration))
            val = int(round(ratio * 1000))
            pct = int(round(ratio * 100))
        else:
            val = 0
            pct = 0

        self.progress_bar.setValue(val)
        cur_str = format_time(max(0.0, current_total))
        tot_str = format_time(max(0.0, total_duration))
        progress_line = f"{cur_str} / {tot_str} ({pct}%)"
        tooltip = f"{self._book_title}\n{progress_line}" if self._book_title else progress_line
        self.progress_bar.setToolTip(tooltip)
        self.container.setToolTip(tooltip)

    def _apply_window_flags(self):
        base_type = (
            Qt.WindowType.Tool if self._minimize_to_tray else Qt.WindowType.Window
        )
        flags = base_type | Qt.WindowType.FramelessWindowHint
        if self._always_on_top:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        if flags == self.windowFlags():
            return
        was_visible = self.isVisible()
        pos = self.pos() if was_visible else None
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        if was_visible:
            self.show()
            if pos is not None:
                self.move(pos)

    def set_always_on_top(self, enabled: bool):
        enabled = bool(enabled)
        if self._always_on_top == enabled:
            return
        self._always_on_top = enabled
        self._apply_window_flags()

    def set_minimize_to_tray(self, enabled: bool):
        enabled = bool(enabled)
        if self._minimize_to_tray == enabled:
            return
        self._minimize_to_tray = enabled
        self._apply_window_flags()

    def set_opacity_level(self, opacity: float):
        clamped = max(0.3, min(1.0, float(opacity)))
        self._opacity = clamped
        self.setWindowOpacity(clamped)

    def set_speed(self, value: int):
        self._speed_pos = max(SPEED_MIN, min(SPEED_MAX, int(value)))
        slider = self._menu_speed_slider
        if slider is not None and not sip.isdeleted(slider):
            with QSignalBlocker(slider):
                slider.setValue(self._speed_pos)
            slider.parentWidget().findChild(SpeedLabel).set_speed(self._speed_pos)

    def set_speed_available(self, enabled: bool):
        self._speed_available = enabled
        slider = self._menu_speed_slider
        if slider is not None and not sip.isdeleted(slider):
            slider.setEnabled(enabled)

    def position_safely(self, saved_pos: Optional[QPoint]):
        screens = QApplication.screens()
        screen_rects = [get_screen_available_geometry(s) for s in screens] if screens else []
        target = clamp_point_to_screens(saved_pos, self.size(), screen_rects)
        self.move(target)

    def load_icons(self):
        self.play_icon = get_icon("play")
        self.pause_icon = get_icon("pause")
        self.btn_rw10.setIcon(get_icon("rewind_10"))
        self.btn_ff10.setIcon(get_icon("forward_10"))
        self.btn_restore.setIcon(get_icon("expand"))
        self.set_playing(self._is_playing)

    def update_texts(self):
        self._update_window_title()
        self.drag_handle.update_texts()
        self.btn_rw10.setToolTip(tr("player.rewind_10"))
        self.btn_ff10.setToolTip(tr("player.forward_10"))
        self.btn_restore.setToolTip(tr("micro.restore"))
        self.play_btn.setToolTip(
            tr("player.pause") if self._is_playing else tr("player.play")
        )
        self.set_speed(self._speed_pos)

    def force_close(self):
        """Close the widget bypassing external-close interception (used by main window)."""
        self._allow_close = True
        self.close()

    def closeEvent(self, event):
        if self._allow_close:
            self._allow_close = False
            super().closeEvent(event)
            return
        event.ignore()
        self.close_requested.emit()

    def stop(self):
        if hasattr(self, "play_btn") and hasattr(self.play_btn, "stop"):
            self.play_btn.stop()

    def _current_screen_bounds(self, global_pos: Optional[QPoint] = None) -> QRect:
        screen = None
        if global_pos is not None:
            screen = QApplication.screenAt(global_pos)
        if screen is None:
            screen = self.screen() or QApplication.primaryScreen()
        return get_screen_available_geometry(screen)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.MiddleButton:
            self.restore_requested.emit()
            event.accept()
            return
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = True
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._dragging and (event.buttons() & Qt.MouseButton.LeftButton):
            global_pt = event.globalPosition().toPoint()
            target = global_pt - self._drag_offset
            snapped = snap_point_to_rect(
                target, self.size(), self._current_screen_bounds(global_pt)
            )
            self.move(snapped)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self._dragging:
            self._dragging = False
            self.drag_handle.setCursor(Qt.CursorShape.OpenHandCursor)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.restore_requested.emit()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def wheelEvent(self, event):
        delta = event.angleDelta().y()
        if delta > 0:
            self.volume_step_requested.emit(5)
        elif delta < 0:
            self.volume_step_requested.emit(-5)
        event.accept()

    def keyPressEvent(self, event):
        key = event.key()
        mods = event.modifiers()
        if key == Qt.Key.Key_Escape or (
            key == Qt.Key.Key_P and bool(mods & Qt.KeyboardModifier.ShiftModifier)
        ):
            self.restore_requested.emit()
            event.accept()
            return
        if key == Qt.Key.Key_Space:
            self.play_clicked.emit()
            event.accept()
            return
        if key == Qt.Key.Key_Left:
            self.rewind_clicked.emit(-10)
            event.accept()
            return
        if key == Qt.Key.Key_Right:
            self.rewind_clicked.emit(10)
            event.accept()
            return
        super().keyPressEvent(event)

    def _create_menu_slider_action(
        self,
        menu: QMenu,
        title: str,
        minimum: int,
        maximum: int,
        value: int,
        step: int,
        formatter,
        on_changed,
        is_speed: bool = False,
    ):
        """Create a QWidgetAction row with title, horizontal slider, and live value label."""
        row_widget = QWidget(menu)
        row_widget.setObjectName("microMenuSliderRow")
        layout = QHBoxLayout(row_widget)
        layout.setContentsMargins(12, 4, 12, 4)
        layout.setSpacing(8)

        title_label = QLabel(title, row_widget)
        title_label.setObjectName("microMenuSliderTitle")
        title_label.setMinimumWidth(85)
        layout.addWidget(title_label)

        slider = SpeedSlider() if is_speed else ClickableSlider(Qt.Orientation.Horizontal)
        slider.setParent(row_widget)
        slider.setObjectName("microMenuSlider")
        slider.setRange(minimum, maximum)
        slider.setSingleStep(step)
        slider.setPageStep(step * 2)
        slider.setValue(value)
        slider.setFixedWidth(90)
        layout.addWidget(slider)

        val_label = SpeedLabel(formatter(value), row_widget) if is_speed else QLabel(formatter(value), row_widget)
        val_label.setObjectName("microMenuSliderValue")
        if is_speed:
            val_label.set_speed(value)
        else:
            val_label.setFixedWidth(40)
        val_label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        layout.addWidget(val_label)

        def _handle_change(val: int):
            val_label.setText(formatter(val))
            on_changed(val)

        slider.valueChanged.connect(_handle_change)

        action = QWidgetAction(menu)
        action.setDefaultWidget(row_widget)
        menu.addAction(action)
        return action, slider

    def build_context_menu(self) -> QMenu:
        menu = QMenu(self)

        play_label = tr("player.pause") if self._is_playing else tr("player.play")
        play_action = QAction(
            get_icon("pause" if self._is_playing else "play"), play_label, menu
        )
        play_action.triggered.connect(self.play_clicked.emit)
        menu.addAction(play_action)

        rw_action = QAction(get_icon("rewind_10"), tr("player.rewind_10"), menu)
        rw_action.triggered.connect(lambda: self.rewind_clicked.emit(-10))
        menu.addAction(rw_action)

        ff_action = QAction(get_icon("forward_10"), tr("player.forward_10"), menu)
        ff_action.triggered.connect(lambda: self.rewind_clicked.emit(10))
        menu.addAction(ff_action)

        menu.addSeparator()

        _, self._menu_speed_slider = self._create_menu_slider_action(
            menu=menu,
            title=tr("player.speed"),
            minimum=SPEED_MIN,
            maximum=SPEED_MAX,
            value=self._speed_pos,
            step=1,
            formatter=lambda v: trf("formats.speed", value=speed_to_multiplier(v)),
            on_changed=self._on_speed_action,
            is_speed=True,
        )
        self._menu_speed_slider.setEnabled(self._speed_available)

        opacity_pct = max(30, min(100, int(round(self._opacity * 100))))
        _, self._menu_opacity_slider = self._create_menu_slider_action(
            menu=menu,
            title=tr("micro.opacity"),
            minimum=30,
            maximum=100,
            value=opacity_pct,
            step=5,
            formatter=lambda v: trf("formats.percent", value=v),
            on_changed=lambda v: self._on_opacity_action(v / 100.0),
        )

        menu.addSeparator()

        top_action = QAction(tr("menu.always_on_top"), menu)
        top_action.setCheckable(True)
        top_action.setChecked(self._always_on_top)
        top_action.triggered.connect(self._on_always_on_top_action)
        menu.addAction(top_action)

        tray_action = QAction(tr("micro.minimize_to_tray"), menu)
        tray_action.setCheckable(True)
        tray_action.setChecked(self._minimize_to_tray)
        if not QSystemTrayIcon.isSystemTrayAvailable():
            tray_action.setEnabled(False)
        tray_action.triggered.connect(self._on_minimize_to_tray_action)
        menu.addAction(tray_action)

        menu.addSeparator()

        restore_action = QAction(get_icon("expand"), tr("micro.restore"), menu)
        restore_action.triggered.connect(self.restore_requested.emit)
        menu.addAction(restore_action)

        return menu

    def contextMenuEvent(self, event):
        menu = self.build_context_menu()
        try:
            menu.exec(event.globalPos())
        finally:
            menu.deleteLater()

    def _on_speed_action(self, value: int):
        self.set_speed(value)
        self.speed_changed.emit(self._speed_pos)

    def _on_always_on_top_action(self, checked: bool):
        self.set_always_on_top(checked)
        self.always_on_top_toggled.emit(checked)

    def _on_minimize_to_tray_action(self, checked: bool):
        self.set_minimize_to_tray(checked)
        self.minimize_to_tray_toggled.emit(bool(checked))

    def _on_opacity_action(self, level: float):
        self.set_opacity_level(level)
        self.opacity_changed.emit(level)
