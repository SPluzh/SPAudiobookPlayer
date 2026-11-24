"""
Database Manager Module
Provides database operations for the audiobook player application.
"""

import os
import sqlite3
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Callable


def init_database(db_file: Path, log_func: Callable[[str], None] = print):
    """
    Initialize the database - create tables and indexes.
    Called from scanner.py during library scanning.
    
    Args:
        db_file: Path to the database file
        log_func: Function for logging output (default is print)
    """
    conn = sqlite3.connect(db_file)
    try:
        with conn:
            c = conn.cursor()
            c.execute("PRAGMA foreign_keys = ON")
        
        # Audiobooks table
        c.execute("""
            CREATE TABLE IF NOT EXISTS audiobooks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                path TEXT UNIQUE NOT NULL,
                parent_path TEXT,
                name TEXT NOT NULL,
                author TEXT,
                title TEXT,
                narrator TEXT,
                tag_author TEXT,
                tag_title TEXT,
                tag_narrator TEXT,
                tag_year TEXT,
                cover_path TEXT,
                file_count INTEGER DEFAULT 0,
                duration REAL DEFAULT 0,
                listened_duration REAL DEFAULT 0,
                is_folder INTEGER NOT NULL,
                current_file_index INTEGER DEFAULT 0,
                current_position REAL DEFAULT 0,
                playback_speed REAL DEFAULT 1.0,
                progress_percent INTEGER DEFAULT 0,
                is_started INTEGER DEFAULT 0,
                is_completed INTEGER DEFAULT 0,
                is_available INTEGER DEFAULT 1,
                use_id3_tags INTEGER DEFAULT 1,
                is_expanded INTEGER DEFAULT 0,
                state_hash TEXT,
                last_updated TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                is_favorite INTEGER DEFAULT 0,
                is_merged INTEGER DEFAULT 0,
                total_size INTEGER DEFAULT 0,
                is_playlist INTEGER DEFAULT 0,
                playlist_path TEXT,
                language TEXT,
                year_written TEXT,
                year_recorded TEXT,
                content_hash TEXT,
                root_path TEXT
            )
        """)
        
        # Audiobook files table
        c.execute("""
            CREATE TABLE IF NOT EXISTS audiobook_files (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                audiobook_id INTEGER NOT NULL,
                file_path TEXT NOT NULL,
                file_name TEXT,
                track_number INTEGER,
                duration REAL DEFAULT 0,
                start_offset REAL DEFAULT 0,
                tag_title TEXT,
                tag_artist TEXT,
                tag_album TEXT,
                tag_genre TEXT,
                tag_comment TEXT,
                is_url INTEGER DEFAULT 0,
                srt_path TEXT DEFAULT '',
                FOREIGN KEY(audiobook_id) REFERENCES audiobooks(id)
                    ON DELETE CASCADE
            )
        """)
        
        
        # Tags table
        c.execute("""
            CREATE TABLE IF NOT EXISTS tags (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT UNIQUE NOT NULL,
                color TEXT
            )
        """)
        
        # Audiobooks-Tags Link Table
        c.execute("""
            CREATE TABLE IF NOT EXISTS audiobook_tags (
                audiobook_id INTEGER,
                tag_id INTEGER,
                PRIMARY KEY (audiobook_id, tag_id),
                FOREIGN KEY (audiobook_id) REFERENCES audiobooks(id) ON DELETE CASCADE,
                FOREIGN KEY (tag_id) REFERENCES tags(id) ON DELETE CASCADE
            )
        """)

        # Bookmarks table
        c.execute("""
            CREATE TABLE IF NOT EXISTS bookmarks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                audiobook_id INTEGER NOT NULL,
                file_name TEXT NOT NULL,
                time_position REAL NOT NULL,
                title TEXT,
                description TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(audiobook_id) REFERENCES audiobooks(id)
                    ON DELETE CASCADE
            )
        """)

        # Indexes
        c.execute("CREATE INDEX IF NOT EXISTS idx_parent_path ON audiobooks(parent_path)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_is_folder ON audiobooks(is_folder)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_is_started ON audiobooks(is_started)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_is_completed ON audiobooks(is_completed)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_audiobook_id ON audiobook_files(audiobook_id)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_bookmarks_audiobook_id ON bookmarks(audiobook_id)")


        # Migration: add is_expanded column if it doesn't exist
        try:
            c.execute("ALTER TABLE audiobooks ADD COLUMN is_expanded INTEGER DEFAULT 0")
            if log_func:
                log_func("scanner.db_added_expanded")
        except sqlite3.OperationalError:
            pass # Column already exists

        # Migration: add state_hash column if it doesn't exist
        try:
            c.execute("ALTER TABLE audiobooks ADD COLUMN state_hash TEXT")
        except sqlite3.OperationalError:
            pass # Column already exists

        # Migration: add start_offset column to audiobook_files if it doesn't exist
        try:
            c.execute("ALTER TABLE audiobook_files ADD COLUMN start_offset REAL DEFAULT 0")
        except sqlite3.OperationalError:
            pass # Column already exists

        # Migration: add technical info columns
        new_columns = {
            'codec': 'TEXT',
            'bitrate_min': 'INTEGER',
            'bitrate_max': 'INTEGER',
            'bitrate_mode': 'TEXT',
            'container': 'TEXT',
            'time_added': 'TIMESTAMP',
            'time_started': 'TIMESTAMP',
            'time_finished': 'TIMESTAMP'
        }
        
        for col, type_ in new_columns.items():
            try:
                c.execute(f"ALTER TABLE audiobooks ADD COLUMN {col} {type_}")
                if log_func:
                    log_func(f"scanner.db_added_{col}")
            except sqlite3.OperationalError:
                pass

        # Migration: add is_favorite column
        try:
            c.execute("ALTER TABLE audiobooks ADD COLUMN is_favorite INTEGER DEFAULT 0")
            if log_func:
                log_func("scanner.db_added_is_favorite")
        except sqlite3.OperationalError:
            pass # Column already exists
            
        # Migration: create tags tables if they don't exist (handled by CREATE TABLE IF NOT EXISTS above)

        # Migration: add is_merged column
        try:
            c.execute("ALTER TABLE audiobooks ADD COLUMN is_merged INTEGER DEFAULT 0")
            if log_func:
                log_func("scanner.db_added_is_merged")
        except sqlite3.OperationalError:
            pass

        # Migration: add cached_cover_path column
        try:
            c.execute("ALTER TABLE audiobooks ADD COLUMN cached_cover_path TEXT")
            if log_func:
                log_func("scanner.db_added_cached_cover_path")
        except sqlite3.OperationalError:
            pass

        # Migration: add description column
        try:
            c.execute("ALTER TABLE audiobooks ADD COLUMN description TEXT")
            if log_func:
                log_func("scanner.db_added_description")
        except sqlite3.OperationalError:
            pass

        # Migration: add total_size column
        try:
            c.execute("ALTER TABLE audiobooks ADD COLUMN total_size INTEGER DEFAULT 0")
            if log_func:
                log_func("scanner.db_added_total_size")
        except sqlite3.OperationalError:
            pass

        # Migration: add is_playlist column
        try:
            c.execute("ALTER TABLE audiobooks ADD COLUMN is_playlist INTEGER DEFAULT 0")
        except sqlite3.OperationalError:
            pass

        # Migration: add playlist_path column
        try:
            c.execute("ALTER TABLE audiobooks ADD COLUMN playlist_path TEXT")
        except sqlite3.OperationalError:
            pass

        # Migration: add language column
        try:
            c.execute("ALTER TABLE audiobooks ADD COLUMN language TEXT")
        except sqlite3.OperationalError:
            pass  # Column already exists

        # Migration: add year_written column
        try:
            c.execute("ALTER TABLE audiobooks ADD COLUMN year_written TEXT")
        except sqlite3.OperationalError:
            pass

        # Migration: add year_recorded column
        try:
            c.execute("ALTER TABLE audiobooks ADD COLUMN year_recorded TEXT")
        except sqlite3.OperationalError:
            pass

        # Migration: add is_url column to audiobook_files
        try:
            c.execute("ALTER TABLE audiobook_files ADD COLUMN is_url INTEGER DEFAULT 0")
        except sqlite3.OperationalError:
            pass

        # Migration: add srt_path column to audiobook_files
        try:
            c.execute("ALTER TABLE audiobook_files ADD COLUMN srt_path TEXT DEFAULT ''")
        except sqlite3.OperationalError:
            pass

        # Migration: add content_hash column to audiobooks
        try:
            c.execute("ALTER TABLE audiobooks ADD COLUMN content_hash TEXT DEFAULT NULL")
        except sqlite3.OperationalError:
            pass

        # Index for content_hash
        c.execute("CREATE INDEX IF NOT EXISTS idx_content_hash ON audiobooks(content_hash)")

        # Migration: add root_path column to audiobooks
        try:
            c.execute("ALTER TABLE audiobooks ADD COLUMN root_path TEXT")
            if log_func:
                log_func("scanner.db_added_root_path")
        except sqlite3.OperationalError:
            pass

        # Auto-backfill empty root_path for existing records from settings.ini
        try:
            c.execute("SELECT COUNT(*) FROM audiobooks WHERE root_path IS NULL OR root_path = ''")
            row = c.fetchone()
            if row and row[0] > 0:
                from utils import get_config_file
                settings_file = get_config_file()
                fallback_root = ""
                if settings_file.exists():
                    import configparser
                    cfg = configparser.ConfigParser()
                    cfg.read(settings_file, encoding="utf-8")
                    fallback_root = cfg.get("Paths", "default_path", fallback="")
                    if not fallback_root:
                        raw_paths = cfg.get("Paths", "paths", fallback="")
                        if raw_paths:
                            fallback_root = raw_paths.split(";")[0].strip()
                if fallback_root:
                    from utils import get_app_root, to_portable_path
                    c.execute(
                        "UPDATE audiobooks SET root_path = ? WHERE root_path IS NULL OR root_path = ''",
                        (to_portable_path(fallback_root, get_app_root()),)
                    )
        except Exception as e:
            print(f"Error backfilling root_path: {e}")


        # Table: audiobook_covers
        c.execute("""
            CREATE TABLE IF NOT EXISTS audiobook_covers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                audiobook_id INTEGER NOT NULL,
                original_path TEXT,
                cached_path TEXT NOT NULL,
                is_selected INTEGER DEFAULT 0,
                source_type TEXT NOT NULL,
                FOREIGN KEY(audiobook_id) REFERENCES audiobooks(id) ON DELETE CASCADE
            )
        """)
        c.execute("CREATE INDEX IF NOT EXISTS idx_covers_book_id ON audiobook_covers(audiobook_id)")

        # Migration: populate audiobook_covers with existing covers
        try:
            c.execute("SELECT COUNT(*) FROM audiobook_covers")
            if c.fetchone()[0] == 0:
                c.execute("""
                    INSERT INTO audiobook_covers (audiobook_id, original_path, cached_path, is_selected, source_type)
                    SELECT id, cover_path, cached_cover_path, 1, 'file'
                    FROM audiobooks
                    WHERE cached_cover_path IS NOT NULL AND cached_cover_path != ''
                """)
        except (sqlite3.OperationalError, sqlite3.IntegrityError):
            pass
            
        # File Metadata Cache table for faster rescanning
        c.execute("""
            CREATE TABLE IF NOT EXISTS file_metadata_cache (
                file_path TEXT PRIMARY KEY,
                file_size INTEGER NOT NULL,
                mtime REAL NOT NULL,
                duration REAL NOT NULL DEFAULT 0,
                bitrate INTEGER NOT NULL DEFAULT 0,
                codec TEXT DEFAULT '',
                is_vbr INTEGER DEFAULT 0,
                cached_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        c.execute("CREATE INDEX IF NOT EXISTS idx_file_cache_path ON file_metadata_cache(file_path)")
        
        # Migration: Create listening_sessions table for tracking actual listening time
        c.execute("""
            CREATE TABLE IF NOT EXISTS listening_sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                audiobook_id INTEGER NOT NULL,
                session_date DATE NOT NULL,
                session_start TIMESTAMP NOT NULL,
                session_end TIMESTAMP,
                duration_seconds REAL DEFAULT 0,
                playback_speed REAL DEFAULT 1.0,
                is_active INTEGER DEFAULT 1,
                FOREIGN KEY(audiobook_id) REFERENCES audiobooks(id) ON DELETE CASCADE
            )
        """)
        c.execute("CREATE INDEX IF NOT EXISTS idx_sessions_audiobook_date ON listening_sessions(audiobook_id, session_date)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_sessions_date ON listening_sessions(session_date)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_sessions_active ON listening_sessions(is_active)")
        
        # Migration: Create daily_listening_stats table for aggregated statistics
        c.execute("""
            CREATE TABLE IF NOT EXISTS daily_listening_stats (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                audiobook_id INTEGER NOT NULL,
                listen_date DATE NOT NULL,
                total_seconds REAL DEFAULT 0,
                session_count INTEGER DEFAULT 0,
                UNIQUE(audiobook_id, listen_date),
                FOREIGN KEY(audiobook_id) REFERENCES audiobooks(id) ON DELETE CASCADE
            )
        """)
        c.execute("CREATE INDEX IF NOT EXISTS idx_daily_stats_date ON daily_listening_stats(listen_date)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_daily_stats_audiobook ON daily_listening_stats(audiobook_id)")
        
        # Subtitle translation cache table with provider support
        c.execute("""
            CREATE TABLE IF NOT EXISTS translations_cache (
                original_text TEXT NOT NULL,
                target_lang TEXT NOT NULL,
                provider TEXT NOT NULL DEFAULT 'google',
                translation TEXT NOT NULL,
                parts_of_speech_json TEXT,
                synonyms_json TEXT,
                phonetic TEXT DEFAULT '',
                audio_url TEXT DEFAULT '',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (original_text, target_lang, provider)
            )
        """)

        # Migration: ensure provider column exists in translations_cache
        try:
            c.execute("PRAGMA table_info(translations_cache)")
            cols = [r[1] for r in c.fetchall()]
            if 'provider' not in cols:
                c.execute("""
                    CREATE TABLE translations_cache_new (
                        original_text TEXT NOT NULL,
                        target_lang TEXT NOT NULL,
                        provider TEXT NOT NULL DEFAULT 'google',
                        translation TEXT NOT NULL,
                        parts_of_speech_json TEXT,
                        synonyms_json TEXT,
                        phonetic TEXT DEFAULT '',
                        audio_url TEXT DEFAULT '',
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        PRIMARY KEY (original_text, target_lang, provider)
                    )
                """)
                c.execute("""
                    INSERT OR IGNORE INTO translations_cache_new 
                    (original_text, target_lang, provider, translation, parts_of_speech_json, synonyms_json, created_at)
                    SELECT original_text, target_lang, 'google', translation, parts_of_speech_json, synonyms_json, created_at
                    FROM translations_cache
                """)
                c.execute("DROP TABLE translations_cache")
                c.execute("ALTER TABLE translations_cache_new RENAME TO translations_cache")
            else:
                if 'phonetic' not in cols:
                    try:
                        c.execute("ALTER TABLE translations_cache ADD COLUMN phonetic TEXT DEFAULT ''")
                    except sqlite3.OperationalError:
                        pass
                if 'audio_url' not in cols:
                    try:
                        c.execute("ALTER TABLE translations_cache ADD COLUMN audio_url TEXT DEFAULT ''")
                    except sqlite3.OperationalError:
                        pass
        except Exception as e:
            print(f"Migration error for translations_cache: {e}")

        # Dictionary table
        c.execute("""
            CREATE TABLE IF NOT EXISTS dictionary (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                word TEXT UNIQUE NOT NULL,
                translation TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # Migration: normalize legacy absolute cached cover paths inside data/extracted_covers to portable relative paths
        try:
            from utils import get_user_data_root
            base_dir = get_user_data_root()

            def _to_portable_cached_cover(raw_path: Optional[str]) -> Optional[str]:
                if not raw_path:
                    return None
                norm = raw_path.replace("\\", "/")
                marker = "/data/extracted_covers/"
                idx = norm.lower().find(marker)
                if idx != -1:
                    rel_part = norm[idx + 1:]  # data/extracted_covers/...
                    if (base_dir / rel_part).exists():
                        return rel_part
                return None

            c.execute("SELECT id, cached_cover_path FROM audiobooks WHERE cached_cover_path IS NOT NULL AND cached_cover_path != ''")
            updates_books = []
            for row_id, raw_cp in c.fetchall():
                if Path(raw_cp).is_absolute():
                    rel_cp = _to_portable_cached_cover(raw_cp)
                    if rel_cp:
                        updates_books.append((rel_cp, row_id))
            if updates_books:
                c.executemany("UPDATE audiobooks SET cached_cover_path = ? WHERE id = ?", updates_books)

            c.execute("SELECT id, cached_path FROM audiobook_covers WHERE cached_path IS NOT NULL AND cached_path != ''")
            updates_covers = []
            for row_id, raw_cp in c.fetchall():
                if Path(raw_cp).is_absolute():
                    rel_cp = _to_portable_cached_cover(raw_cp)
                    if rel_cp:
                        updates_covers.append((rel_cp, row_id))
            if updates_covers:
                c.executemany("UPDATE audiobook_covers SET cached_path = ? WHERE id = ?", updates_covers)
        except Exception as e:
            print(f"Migration error for portable covers: {e}")

        conn.commit()
    finally:
        conn.close()


class DatabaseManager:
    """Manager for audiobook database operations"""
    
    def __init__(self, db_file: Path):
        """Initialize with database file path"""
        self.db_file = db_file
        # Ensure database and migrations are initialized on startup for backward compatibility
        try:
            init_database(self.db_file, log_func=None)
        except Exception as e:
            print(f"Error during DatabaseManager startup migration: {e}")
        self.recover_crashed_sessions()

    @staticmethod
    def _resolve_root_str(raw_root: Optional[str]) -> str:
        """Resolve a stored root_path (absolute or portable relative) to a normalized absolute string."""
        if not raw_root or not str(raw_root).strip():
            return ""
        from utils import get_app_root, resolve_portable_path
        return str(resolve_portable_path(raw_root, get_app_root()))

    def recover_crashed_sessions(self):
        """Find any sessions that were left active (e.g. due to app crash) and close them properly, updating daily stats"""
        import datetime
        conn = sqlite3.connect(self.db_file)
        active_sessions = []
        try:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT id, session_start, duration_seconds
                FROM listening_sessions
                WHERE is_active = 1
            """)
            active_sessions = cursor.fetchall()
        except sqlite3.Error as e:
            # Table might not exist yet on fresh install
            print(f"Database error finding crashed sessions (or table missing): {e}")
        finally:
            conn.close()
            
        for session_id, session_start, duration_seconds in active_sessions:
            try:
                start_dt = datetime.datetime.strptime(session_start, '%Y-%m-%d %H:%M:%S')
            except:
                start_dt = datetime.datetime.now()
                
            end_dt = start_dt + datetime.timedelta(seconds=int(duration_seconds))
            self.close_listening_session(session_id, end_dt)

    # --- Bookmarks Methods ---

    def add_bookmark(self, audiobook_id: int, file_name: str, time_position: float, title: str = None, description: str = None) -> Optional[int]:
        """Add a new bookmark"""
        if not audiobook_id:
            return None
            
        conn = sqlite3.connect(self.db_file)
        try:
            cursor = conn.cursor()
            cursor.execute('''
                INSERT INTO bookmarks (audiobook_id, file_name, time_position, title, description)
                VALUES (?, ?, ?, ?, ?)
            ''', (audiobook_id, file_name, time_position, title, description))
            bookmark_id = cursor.lastrowid
            conn.commit()
            return bookmark_id
        except sqlite3.Error as e:
            print(f"Database error in add_bookmark: {e}")
            return None
        finally:
            conn.close()

    def get_bookmarks(self, audiobook_id: int) -> List[Dict]:
        """Get all bookmarks for a specific audiobook"""
        if not audiobook_id:
            return []
            
        conn = sqlite3.connect(self.db_file)
        try:
            cursor = conn.cursor()
            cursor.execute('''
                SELECT id, file_name, time_position, title, description, created_at
                FROM bookmarks
                WHERE audiobook_id = ?
                ORDER BY time_position ASC
            ''', (audiobook_id,))
            
            bookmarks = []
            for row in cursor.fetchall():
                bookmarks.append({
                    'id': row[0],
                    'file_name': row[1],
                    'time_position': row[2],
                    'title': row[3],
                    'description': row[4],
                    'created_at': row[5]
                })
            return bookmarks
        except sqlite3.Error as e:
            print(f"Database error in get_bookmarks: {e}")
            return []
        finally:
            conn.close()

    def update_bookmark(self, bookmark_id: int, title: str, description: str) -> bool:
        """Update a bookmark's title and description"""
        if not bookmark_id:
            return False
            
        conn = sqlite3.connect(self.db_file)
        try:
            cursor = conn.cursor()
            cursor.execute('''
                UPDATE bookmarks
                SET title = ?, description = ?
                WHERE id = ?
            ''', (title, description, bookmark_id))
            conn.commit()
            return cursor.rowcount > 0
        except sqlite3.Error as e:
            print(f"Database error in update_bookmark: {e}")
            return False
        finally:
            conn.close()

    def delete_bookmark(self, bookmark_id: int) -> bool:
        """Delete a bookmark"""
        if not bookmark_id:
            return False
            
        conn = sqlite3.connect(self.db_file)
        try:
            cursor = conn.cursor()
            cursor.execute('DELETE FROM bookmarks WHERE id = ?', (bookmark_id,))
            conn.commit()
            return cursor.rowcount > 0
        except sqlite3.Error as e:
            print(f"Database error in delete_bookmark: {e}")
            return False
        finally:
            conn.close()

    def clear_all_data(self):
        """Completely clear all database tables"""
        if not self.db_file or not Path(self.db_file).exists():
            return
            
        conn = sqlite3.connect(self.db_file)
        try:
            cursor = conn.cursor()
            cursor.execute("PRAGMA foreign_keys = OFF")
            cursor.execute("DELETE FROM audiobook_files")
            cursor.execute("DELETE FROM audiobooks")
            cursor.execute("DELETE FROM audiobook_covers")
            cursor.execute("DELETE FROM bookmarks")
            cursor.execute("DELETE FROM audiobook_tags")
            cursor.execute("DELETE FROM tags")
            cursor.execute("DELETE FROM listening_sessions")
            cursor.execute("DELETE FROM daily_listening_stats")
            cursor.execute("DELETE FROM file_metadata_cache")
            conn.commit()
        except sqlite3.Error as e:
            print(f"Error clearing database: {e}")
            raise e
        finally:
            conn.close()
    
    def load_audiobooks_from_db(self, filter_type: str = 'all') -> Dict:
        """Load audiobooks from database with specified filter"""
        if not self.db_file or not Path(self.db_file).exists():
            return {}
        
        conn = sqlite3.connect(self.db_file)
        try:
            cursor = conn.cursor()
            
            columns = '''
                path, parent_path, name, author, title, narrator, cover_path, cached_cover_path,
                is_folder, file_count, duration, listened_duration, progress_percent,
                is_started, is_completed, is_available, is_expanded, last_updated,
                codec, bitrate_min, bitrate_max, bitrate_mode, container,
                time_added, time_started, time_finished, is_favorite, is_merged, description, total_size,
                COALESCE(is_playlist, 0) as is_playlist, id, language, year_written, year_recorded,
                root_path
            '''
            
            columns_with_prefix = '''
                p.path, p.parent_path, p.name, p.author, p.title, p.narrator, p.cover_path, p.cached_cover_path,
                p.is_folder, p.file_count, p.duration, p.listened_duration, p.progress_percent,
                p.is_started, p.is_completed, p.is_available, p.is_expanded, p.last_updated,
                p.codec, p.bitrate_min, p.bitrate_max, p.bitrate_mode, p.container,
                p.time_added, p.time_started, p.time_finished, p.is_favorite, p.is_merged, p.description, p.total_size,
                COALESCE(p.is_playlist, 0) as is_playlist, p.id, p.language, p.year_written, p.year_recorded,
                p.root_path
            '''
            
            if filter_type == 'all':
                query = f'SELECT {columns} FROM audiobooks WHERE is_available = 1 ORDER BY is_folder DESC, name'
                cursor.execute(query)
                
            else:
                # Filter condition for audiobooks (not folders)
                filter_condition = 'is_folder = 0'
                order_by = 'is_folder DESC, name'
                
                if filter_type == 'completed':
                    filter_condition += ' AND is_completed = 1'
                    order_by = 'is_folder DESC, time_finished DESC, name'
                elif filter_type == 'in_progress':
                    filter_condition += ' AND is_started = 1 AND is_completed = 0'
                    # Sort primarily by recency, so active books (and their folders) jump to top
                    # is_folder DESC is removed from primary sort so folders don't artificially float to top
                    order_by = 'last_updated DESC, is_folder DESC, name'
                elif filter_type == 'not_started':
                    # "New" filter: Not started, sorted by time_added
                    filter_condition += ' AND is_started = 0'
                    order_by = 'is_folder DESC, time_added DESC, name'
                elif filter_type == 'favorites':
                    filter_condition += ' AND is_favorite = 1'
                    order_by = 'is_folder DESC, name'
                
                # Always filter by availability
                filter_condition += ' AND is_available = 1'
                
                # Recursive query to get all levels of parent folders
                query = f'''
                    WITH RECURSIVE 
                    -- 1. Filtered audiobooks
                    filtered_audiobooks AS (
                        SELECT {columns} 
                        FROM audiobooks 
                        WHERE {filter_condition}
                    ),
                    -- 2. Recursive search for ALL parent folders
                    all_parent_folders AS (
                        -- Base case: direct parents of filtered audiobooks
                        SELECT {columns_with_prefix}
                        FROM audiobooks p
                        WHERE p.is_folder = 1 
                          AND p.path IN (SELECT parent_path FROM filtered_audiobooks)
                        
                        UNION
                        
                        -- Recursion: parents of parents
                        SELECT {columns_with_prefix}
                        FROM audiobooks p
                        INNER JOIN all_parent_folders apf ON p.path = apf.parent_path
                        WHERE p.is_folder = 1
                    )
                    -- 3. Combine audiobooks and ALL their parent folders
                    SELECT * FROM (
                        SELECT * FROM filtered_audiobooks
                        UNION
                        SELECT * FROM all_parent_folders
                    )
                    ORDER BY {order_by}
                '''
                cursor.execute(query)
            
            rows = cursor.fetchall()
            
            data_by_parent = {}
            for row in rows:
                path, parent_path, name, author, title, narrator, cover_path, cached_cover_path, \
                is_folder, file_count, duration, listened_duration, progress_percent, \
                is_started, is_completed, is_available, is_expanded, last_updated, \
                codec, bitrate_min, bitrate_max, bitrate_mode, container, \
                time_added, time_started, time_finished, is_favorite, is_merged, description, total_size, \
                is_playlist, audiobook_id, language, year_written, year_recorded, root_path = row
                
                data_by_parent.setdefault(parent_path, []).append({
                    'path': path,
                    'name': name,
                    'author': author,
                    'title': title,
                    'narrator': narrator,
                    'cover_path': cover_path,
                    'cached_cover_path': cached_cover_path,
                    'is_folder': bool(is_folder),
                    'file_count': file_count or 0,
                    'duration': duration or 0,
                    'listened_duration': listened_duration or 0,
                    'progress_percent': progress_percent or 0,
                    'is_started': bool(is_started),
                    'is_completed': bool(is_completed),
                    'is_available': bool(is_available),
                    'is_expanded': bool(is_expanded),
                    'last_updated': last_updated,
                    'codec': codec,
                    'bitrate_min': bitrate_min,
                    'bitrate_max': bitrate_max,
                    'bitrate_mode': bitrate_mode,
                    'container': container,
                    'time_added': time_added,
                    'time_started': time_started,
                    'time_finished': time_finished,
                    'is_favorite': bool(is_favorite),
                    'is_merged': bool(is_merged),
                    'is_playlist': bool(is_playlist),
                    'description': description,
                    'total_size': total_size or 0,
                    'id': audiobook_id,
                    'language': language,
                    'year_written': year_written,
                    'year_recorded': year_recorded,
                    'root_path': self._resolve_root_str(root_path)
                })
            
            return data_by_parent
        except sqlite3.Error as e:
            print(f"Database error in load_audiobooks_from_db: {e}")
            return {}
        finally:
            conn.close()

    def update_last_updated(self, audiobook_id: int):
        """Update the last_updated timestamp for an audiobook"""
        if not audiobook_id:
            return
            
        conn = sqlite3.connect(self.db_file)
        try:
            cursor = conn.cursor()
            cursor.execute('''
                UPDATE audiobooks
                SET last_updated = CURRENT_TIMESTAMP
                WHERE id = ?
            ''', (audiobook_id,))
            
            # Propagate update to parents
            self._propagate_last_updated(cursor, audiobook_id)
            
            conn.commit()
        except sqlite3.Error as e:
            print(f"Database error in update_last_updated: {e}")
        finally:
            conn.close()

    def mark_audiobook_started(self, audiobook_id: int):
        """Mark an audiobook as started"""
        if not audiobook_id:
            return
            
        conn = sqlite3.connect(self.db_file)
        try:
            cursor = conn.cursor()
            cursor.execute('''
                UPDATE audiobooks
                SET is_started = 1, is_completed = 0,
                    time_started = COALESCE(time_started, CURRENT_TIMESTAMP),
                    last_updated = CURRENT_TIMESTAMP
                WHERE id = ?
            ''', (audiobook_id,))
            
            # Propagate update to parents
            self._propagate_last_updated(cursor, audiobook_id)
            
            conn.commit()
        except sqlite3.Error as e:
            print(f"Database error in mark_audiobook_started: {e}")
        finally:
            conn.close()

    def mark_audiobook_completed(self, audiobook_id: int, total_duration: float):
        """Mark an audiobook as completely listened"""
        conn = sqlite3.connect(self.db_file)
        try:
            cursor = conn.cursor()
            cursor.execute('''
                UPDATE audiobooks
                SET listened_duration = ?, progress_percent = 100,
                    is_completed = 1, is_started = 1,
                    time_started = COALESCE(time_started, CURRENT_TIMESTAMP),
                    time_finished = COALESCE(time_finished, CURRENT_TIMESTAMP),
                    last_updated = CURRENT_TIMESTAMP
                WHERE id = ?
            ''', (total_duration, audiobook_id))
            
            # Propagate update to parents
            self._propagate_last_updated(cursor, audiobook_id)
            
            conn.commit()
        except sqlite3.Error as e:
            print(f"Database error in mark_audiobook_completed: {e}")
        finally:
            conn.close()

    def reset_audiobook_status(self, audiobook_id: int):
        """Reset audiobook status to 'not started'"""
        if not audiobook_id:
            return
            
        conn = sqlite3.connect(self.db_file)
        try:
            cursor = conn.cursor()
            cursor.execute('''
                UPDATE audiobooks
                SET listened_duration = 0, progress_percent = 0,
                    current_file_index = 0, current_position = 0,
                    is_started = 0, is_completed = 0,
                    time_started = NULL, time_finished = NULL,
                    last_updated = CURRENT_TIMESTAMP
                WHERE id = ?
            ''', (audiobook_id,))
            
            # Propagate update to parents
            self._propagate_last_updated(cursor, audiobook_id)
            
            conn.commit()
        except sqlite3.Error as e:
            print(f"Database error in reset_audiobook_status: {e}")
        finally:
            conn.close()

    def _propagate_last_updated(self, cursor, audiobook_id):
        """Helper to recursively update last_updated for parent folders"""
        cursor.execute("SELECT path FROM audiobooks WHERE id = ?", (audiobook_id,))
        row = cursor.fetchone()
        if not row:
            return
        current_path = row[0]
        
        from pathlib import Path
        path_obj = Path(current_path)
        
        while True:
            parent = path_obj.parent
            if str(parent) == '.' or str(parent) == str(path_obj):
                break
                
            path_obj = parent
            parent_str = str(path_obj).replace('\\', '/')
            
            cursor.execute('''
                UPDATE audiobooks 
                SET last_updated = CURRENT_TIMESTAMP 
                WHERE path = ? AND is_folder = 1
            ''', (parent_str,))
            
            if cursor.rowcount == 0:
                 pass

    def find_audiobook_by_content_hash(self, content_hash: str) -> Optional[dict]:
        """Find audiobook by content hash"""
        if not content_hash:
            return None
        conn = sqlite3.connect(self.db_file)
        try:
            cursor = conn.cursor()
            cursor.execute('''
                SELECT id, path FROM audiobooks
                WHERE content_hash = ? AND is_folder = 0
            ''', (content_hash,))
            row = cursor.fetchone()
            if row:
                return {'id': row[0], 'path': row[1]}
            return None
        except sqlite3.Error as e:
            print(f"Database error in find_audiobook_by_content_hash: {e}")
            return None
        finally:
            conn.close()

    def get_audiobook_info(self, audiobook_path: str) -> Optional[Tuple]:
        """Get information about a specific audiobook by path"""
        conn = sqlite3.connect(self.db_file)
        try:
            cursor = conn.cursor()
            cursor.execute('''
            SELECT id, name, author, title, current_file_index, current_position, duration, 
                   COALESCE(playback_speed, 1.0), COALESCE(use_id3_tags, 1),
                   cover_path, cached_cover_path, description
            FROM audiobooks WHERE path = ? AND is_folder = 0
        ''', (audiobook_path,))
            return cursor.fetchone()
        except sqlite3.Error as e:
            print(f"Database error in get_audiobook_info: {e}")
            return None
        finally:
            conn.close()
    
    def get_audiobook_files(self, audiobook_id: int) -> List[Tuple]:
        """Get list of files for a specific audiobook by ID"""
        conn = sqlite3.connect(self.db_file)
        try:
            cursor = conn.cursor()
            cursor.execute('''
                SELECT file_path, file_name, duration, track_number, tag_title, start_offset,
                       COALESCE(is_url, 0) as is_url, COALESCE(srt_path, '') as srt_path
                FROM audiobook_files WHERE audiobook_id = ?
                ORDER BY track_number, start_offset, file_name
            ''', (audiobook_id,))
            return cursor.fetchall()
        except sqlite3.Error as e:
            print(f"Database error in get_audiobook_files: {e}")
            return []
        finally:
            conn.close()
    
    def save_progress(self, audiobook_id: int, file_index: int, position: float,
                      speed: float, listened_duration: float, progress_percent: int,
                      update_timestamp: bool = True):
        """Save playback progress for an audiobook"""
        if not audiobook_id:
            return
        
        conn = sqlite3.connect(self.db_file)
        cursor = conn.cursor()
        
        try:
            # Determine status
            # Do not reset is_started or is_completed to 0 if they are already 1
            cursor.execute("SELECT is_started, is_completed FROM audiobooks WHERE id = ?", (audiobook_id,))
            row = cursor.fetchone()
            old_is_started = row[0] if (row and len(row) > 0) else 0
            old_is_completed = row[1] if (row and len(row) > 1) else 0
            
            is_started = 1 if (old_is_started or progress_percent > 0) else 0
            is_completed = 1 if (old_is_completed or progress_percent >= 100) else 0
            
            update_sql = '''
                UPDATE audiobooks
                SET current_file_index = ?, current_position = ?, playback_speed = ?,
                    listened_duration = ?, progress_percent = ?,
                    is_started = ?, is_completed = ?,
                    time_started = CASE WHEN ? = 1 AND time_started IS NULL THEN CURRENT_TIMESTAMP ELSE time_started END,
                    time_finished = CASE WHEN ? = 1 AND time_finished IS NULL THEN CURRENT_TIMESTAMP ELSE time_finished END
            '''
            
            params = [file_index, position, speed, listened_duration, progress_percent,
                      is_started, is_completed, is_started, is_completed]
            
            if update_timestamp:
                update_sql += ", last_updated = CURRENT_TIMESTAMP "
            
            update_sql += " WHERE id = ?"
            params.append(audiobook_id)
            
            cursor.execute(update_sql, tuple(params))
            
            if update_timestamp:
                # Recursively update last_updated for all parent folders
                self._propagate_last_updated(cursor, audiobook_id)
            
            conn.commit()
        except sqlite3.Error as e:
            print(f"Database error in save_progress: {e}")
        finally:
            conn.close()

    def delete_audiobook(self, audiobook_id: int):
        """Delete an audiobook and its associated files from the database"""
        if not audiobook_id:
            return
            
        conn = sqlite3.connect(self.db_file)
        try:
            cursor = conn.cursor()
            cursor.execute("PRAGMA foreign_keys = ON")
            cursor.execute("DELETE FROM audiobooks WHERE id = ?", (audiobook_id,))
            conn.commit()
        except sqlite3.Error as e:
            print(f"Database error in delete_audiobook: {e}")
            raise e
        finally:
            conn.close()

    @staticmethod
    def _escape_like(value: str) -> str:
        """Escape SQL LIKE wildcard characters (\\, %, _)."""
        return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")

    def delete_folder(self, folder_path: str):
        """Recursively delete a folder and all its contents (audiobooks and subfolders) from the database"""
        if not folder_path:
            return
            
        conn = sqlite3.connect(self.db_file)
        try:
            cursor = conn.cursor()
            cursor.execute("PRAGMA foreign_keys = ON")
            # Delete the folder itself and everything starting with 'folder_path\'
            pattern = self._escape_like(folder_path + os.sep) + '%'
            cursor.execute('''
                DELETE FROM audiobooks 
                WHERE path = ? OR path LIKE ? ESCAPE '\\'
            ''', (folder_path, pattern))
            conn.commit()
        except sqlite3.Error as e:
            print(f"Database error in delete_folder: {e}")
            raise e
        finally:
            conn.close()

    def get_folder_contents(self, folder_path: str) -> List[Tuple[str, bool]]:
        """Get names of all nested audiobooks and subfolders for a given folder path"""
        if not folder_path:
            return []
            
        conn = sqlite3.connect(self.db_file)
        try:
            cursor = conn.cursor()
            pattern = self._escape_like(folder_path + os.sep) + '%'
            cursor.execute('''
                SELECT name, is_folder FROM audiobooks 
                WHERE path LIKE ? ESCAPE '\\'
                ORDER BY is_folder DESC, name ASC
            ''', (pattern,))
            return cursor.fetchall()
        except sqlite3.Error as e:
            print(f"Database error in get_folder_contents: {e}")
            return []
        finally:
            conn.close()

    def update_audiobook_speed(self, audiobook_id: int, speed: float):
        """Update playback speed for an audiobook"""
        if not audiobook_id:
            return
            
        conn = sqlite3.connect(self.db_file)
        try:
            cursor = conn.cursor()
            cursor.execute('''
                UPDATE audiobooks
                SET playback_speed = ?
                WHERE id = ?
            ''', (speed, audiobook_id))
            conn.commit()
        except sqlite3.Error as e:
            print(f"Database error in update_audiobook_speed: {e}")
        finally:
            conn.close()
    
    def update_audiobook_id3_state(self, audiobook_id: int, state: bool):
        """Update ID3 tags usage state for an audiobook"""
        if not audiobook_id:
            return
            
        conn = sqlite3.connect(self.db_file)
        try:
            cursor = conn.cursor()
            cursor.execute('''
                UPDATE audiobooks
                SET use_id3_tags = ?
                WHERE id = ?
            ''', (1 if state else 0, audiobook_id))
            conn.commit()
        except sqlite3.Error as e:
            print(f"Database error in update_audiobook_id3_state: {e}")
        finally:
            conn.close()
    
    def get_audiobook_count(self) -> int:
        """Get total number of audiobooks in the library"""
        if not self.db_file or not Path(self.db_file).exists():
            return 0
            
        conn = sqlite3.connect(self.db_file)
        try:
            cursor = conn.cursor()
            cursor.execute('SELECT COUNT(*) FROM audiobooks WHERE is_folder = 0')
            return cursor.fetchone()[0]
        except sqlite3.Error as e:
            print(f"Database error in get_audiobook_count: {e}")
            return 0
        finally:
            conn.close()
    
    def get_audiobook_by_path(self, path: str) -> Optional[Dict]:
        """Get audiobook data by its path for tree updates"""
        conn = sqlite3.connect(self.db_file)
        try:
            cursor = conn.cursor()
            cursor.execute('''
                SELECT author, title, narrator, file_count, duration, 
                       listened_duration, progress_percent, is_started, is_completed,
                       codec, bitrate_min, bitrate_max, bitrate_mode, container,
                       time_added, time_started, time_finished, is_favorite, description,
                       cover_path, cached_cover_path, total_size, COALESCE(is_playlist, 0) as is_playlist,
                       language, year_written, year_recorded, root_path
                FROM audiobooks 
                WHERE path = ? AND is_folder = 0
            ''', (path,))
            row = cursor.fetchone()
            
            if row:
                return {
                    'author': row[0],
                    'title': row[1],
                    'narrator': row[2],
                    'file_count': row[3],
                    'duration': row[4],
                    'listened_duration': row[5],
                    'progress_percent': row[6],
                    'is_started': bool(row[7]),
                    'is_completed': bool(row[8]),
                    'codec': row[9],
                    'bitrate_min': row[10],
                    'bitrate_max': row[11],
                    'bitrate_mode': row[12],
                    'container': row[13],
                    'time_added': row[14],
                    'time_started': row[15],
                    'time_finished': row[16],
                    'is_favorite': bool(row[17]),
                    'description': row[18],
                    'cover_path': row[19],
                    'cached_cover_path': row[20],
                    'total_size': row[21],
                    'is_playlist': bool(row[22]),
                    'language': row[23],
                    'year_written': row[24],
                    'year_recorded': row[25],
                    'root_path': self._resolve_root_str(row[26])
                }
            return None
        except sqlite3.Error as e:
            print(f"Database error in get_audiobook_by_path: {e}")
            return None
        finally:
            conn.close()


    def update_folder_expanded_state(self, path: str, is_expanded: bool):
        """Update the is_expanded state for a folder"""
        conn = sqlite3.connect(self.db_file)
        try:
            cursor = conn.cursor()
            cursor.execute('''
                UPDATE audiobooks
                SET is_expanded = ?
                WHERE path = ? AND is_folder = 1
            ''', (1 if is_expanded else 0, path))
            conn.commit()
        except sqlite3.Error as e:
            print(f"Database error in update_folder_expanded_state: {e}")
        finally:
            conn.close()

    def set_folder_merged(self, path: str, is_merged: bool):
        """Update the is_merged state for a folder"""
        conn = sqlite3.connect(self.db_file)
        try:
            cursor = conn.cursor()
            cursor.execute('''
                UPDATE audiobooks
                SET is_merged = ?
                WHERE path = ? AND is_folder = 1
            ''', (1 if is_merged else 0, path))
            conn.commit()
        except sqlite3.Error as e:
            print(f"Database error in set_folder_merged: {e}")
        finally:
            conn.close()

    # --- Favorites & Tags Methods ---

    def toggle_favorite(self, audiobook_id: int) -> bool:
        """Toggle the favorite status of an audiobook. Returns the new state."""
        if not audiobook_id:
            return False

        conn = sqlite3.connect(self.db_file)
        try:
            cursor = conn.cursor()
            
            # Get current state
            cursor.execute("SELECT is_favorite FROM audiobooks WHERE id = ?", (audiobook_id,))
            row = cursor.fetchone()
            if not row:
                return False
                
            new_state = 0 if row[0] else 1
            
            cursor.execute("UPDATE audiobooks SET is_favorite = ? WHERE id = ?", (new_state, audiobook_id))
            conn.commit()
            return bool(new_state)
        except sqlite3.Error as e:
            print(f"Database error in toggle_favorite: {e}")
            return False
        finally:
            conn.close()

    def create_tag(self, name: str, color: str = None) -> Optional[int]:
        """Create a new tag. Returns the tag ID or None if failed (e.g. duplicate)."""
        conn = sqlite3.connect(self.db_file)
        try:
            cursor = conn.cursor()
            cursor.execute("INSERT INTO tags (name, color) VALUES (?, ?)", (name, color))
            tag_id = cursor.lastrowid
            conn.commit()
            return tag_id
        except sqlite3.IntegrityError:
            return None # Duplicate name
        except sqlite3.Error as e:
            print(f"Database error in create_tag: {e}")
            return None
        finally:
            conn.close()

    def delete_tag(self, tag_id: int):
        """Delete a tag."""
        conn = sqlite3.connect(self.db_file)
        try:
            cursor = conn.cursor()
            cursor.execute("PRAGMA foreign_keys = ON")
            cursor.execute("DELETE FROM tags WHERE id = ?", (tag_id,))
            conn.commit()
        except sqlite3.Error as e:
            print(f"Database error in delete_tag: {e}")
        finally:
            conn.close()
            
    def update_tag(self, tag_id: int, name: str, color: str):
        """Update a tag's name and color."""
        conn = sqlite3.connect(self.db_file)
        try:
            cursor = conn.cursor()
            cursor.execute("UPDATE tags SET name = ?, color = ? WHERE id = ?", (name, color, tag_id))
            conn.commit()
        except sqlite3.Error as e:
            print(f"Database error in update_tag: {e}")
        finally:
            conn.close()

    def add_tag_to_audiobook(self, audiobook_id: int, tag_id: int):
        """Assign a tag to an audiobook."""
        conn = sqlite3.connect(self.db_file)
        try:
            cursor = conn.cursor()
            cursor.execute("INSERT OR IGNORE INTO audiobook_tags (audiobook_id, tag_id) VALUES (?, ?)", 
                           (audiobook_id, tag_id))
            conn.commit()
        except sqlite3.Error as e:
            print(f"Database error in add_tag_to_audiobook: {e}")
        finally:
            conn.close()

    def remove_tag_from_audiobook(self, audiobook_id: int, tag_id: int):
        """Remove a tag from an audiobook."""
        conn = sqlite3.connect(self.db_file)
        try:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM audiobook_tags WHERE audiobook_id = ? AND tag_id = ?", 
                           (audiobook_id, tag_id))
            conn.commit()
        except sqlite3.Error as e:
            print(f"Database error in remove_tag_from_audiobook: {e}")
        finally:
            conn.close()

    def remove_all_tags_from_audiobook(self, audiobook_id: int):
        """Remove all tags from an audiobook."""
        conn = sqlite3.connect(self.db_file)
        try:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM audiobook_tags WHERE audiobook_id = ?", 
                           (audiobook_id,))
            conn.commit()
        except sqlite3.Error as e:
            print(f"Database error in remove_all_tags_from_audiobook: {e}")
        finally:
            conn.close()

    def get_all_tags(self) -> List[Dict]:
        """Get all defined tags."""
        conn = sqlite3.connect(self.db_file)
        try:
            cursor = conn.cursor()
            cursor.execute("SELECT id, name, color FROM tags ORDER BY name")
            return [{'id': row[0], 'name': row[1], 'color': row[2]} for row in cursor.fetchall()]
        except sqlite3.Error as e:
            print(f"Database error in get_all_tags: {e}")
            return []
        finally:
            conn.close()

    def get_tags_for_audiobook(self, audiobook_id: int) -> List[Dict]:
        """Get tags assigned to a specific audiobook."""
        conn = sqlite3.connect(self.db_file)
        try:
            cursor = conn.cursor()
            query = """
                SELECT t.id, t.name, t.color 
                FROM tags t
                JOIN audiobook_tags at ON t.id = at.tag_id
                WHERE at.audiobook_id = ?
                ORDER BY t.color, t.name
            """
            cursor.execute(query, (audiobook_id,))
            return [{'id': row[0], 'name': row[1], 'color': row[2]} for row in cursor.fetchall()]
        except sqlite3.Error as e:
            print(f"Database error in get_tags_for_audiobook: {e}")
            return []
        finally:
            conn.close()

    def get_all_audiobook_tags(self) -> Dict[int, List[Dict]]:
        """
        Get a mapping of audiobook_id -> list of tags. 
        Used for efficient bulk loading in the library view.
        """
        conn = sqlite3.connect(self.db_file)
        try:
            cursor = conn.cursor()
            query = """
                SELECT at.audiobook_id, t.id, t.name, t.color
                FROM tags t
                JOIN audiobook_tags at ON t.id = at.tag_id
                ORDER BY t.color, t.name
            """
            cursor.execute(query)
            
            result = {}
            for row in cursor.fetchall():
                aid = row[0]
                tag = {'id': row[1], 'name': row[2], 'color': row[3]}
                result.setdefault(aid, []).append(tag)
            return result
        except sqlite3.Error as e:
            print(f"Database error in get_all_audiobook_tags: {e}")
            return {}
        finally:
            conn.close()

    def get_audiobook_metadata(self, audiobook_id: int) -> Optional[Dict]:
        """Get editable metadata and tag values for an audiobook"""
        if not audiobook_id:
            return None
            
        conn = sqlite3.connect(self.db_file)
        try:
            cursor = conn.cursor()
            cursor.execute('''
                SELECT author, title, narrator, tag_author, tag_title, tag_narrator, tag_year,
                       language, year_written, year_recorded, root_path
                FROM audiobooks 
                WHERE id = ?
            ''', (audiobook_id,))
            row = cursor.fetchone()
            
            if row:
                return {
                    'author': row[0],
                    'title': row[1],
                    'narrator': row[2],
                    'tag_author': row[3],
                    'tag_title': row[4],
                    'tag_narrator': row[5],
                    'tag_year': row[6],
                    'language': row[7],
                    'year_written': row[8],
                    'year_recorded': row[9],
                    'root_path': self._resolve_root_str(row[10]) if len(row) > 10 else ''
                }
            return None
        except sqlite3.Error as e:
            print(f"Database error in get_audiobook_metadata: {e}")
            return None
        finally:
            conn.close()

    def update_audiobook_metadata(self, audiobook_id: int, author: str, title: str, narrator: str,
                                  language: Optional[str] = None, year_written: Optional[str] = None, year_recorded: Optional[str] = None):
        """Update audiobook metadata"""
        if not audiobook_id:
            return

        conn = sqlite3.connect(self.db_file)
        try:
            cursor = conn.cursor()
            cursor.execute('''
                UPDATE audiobooks
                SET author = ?, title = ?, narrator = ?, language = ?, year_written = ?, year_recorded = ?
                WHERE id = ?
            ''', (author, title, narrator, language, year_written, year_recorded, audiobook_id))
            conn.commit()
        except sqlite3.Error as e:
            print(f"Database error in update_audiobook_metadata: {e}")
        finally:
            conn.close()

    ALLOWED_METADATA_COLUMNS = frozenset({
        "name", "author", "title", "narrator",
        "tag_author", "tag_title", "tag_narrator", "tag_year",
        "language", "year_written", "year_recorded",
        "series", "series_index", "genre", "description",
        "publisher", "comments", "use_id3_tags",
        "is_favorite", "is_available", "playback_speed",
    })

    def update_multiple_audiobooks_metadata_fields(self, audiobook_ids: List[int], fields: dict):
        """Update specific metadata fields for multiple audiobooks"""
        if not audiobook_ids or not fields:
            return

        invalid_cols = [col for col in fields if col not in self.ALLOWED_METADATA_COLUMNS]
        if invalid_cols:
            raise ValueError(f"Disallowed metadata column(s): {', '.join(invalid_cols)}")

        conn = sqlite3.connect(self.db_file)
        try:
            cursor = conn.cursor()
            set_parts = []
            params = []
            for col, val in fields.items():
                set_parts.append(f"{col} = ?")
                params.append(val)
            
            placeholders = ", ".join("?" for _ in audiobook_ids)
            query = f"UPDATE audiobooks SET {', '.join(set_parts)} WHERE id IN ({placeholders})"
            cursor.execute(query, params + list(audiobook_ids))
            conn.commit()
        except sqlite3.Error as e:
            print(f"Database error in update_multiple_audiobooks_metadata_fields: {e}")
        finally:
            conn.close()


    def get_audiobook_covers(self, audiobook_id: int) -> List[Dict]:
        """Get all cover options for an audiobook"""
        if not audiobook_id:
            return []
        conn = sqlite3.connect(self.db_file)
        try:
            cursor = conn.cursor()
            cursor.execute('''
                SELECT id, original_path, cached_path, is_selected, source_type
                FROM audiobook_covers
                WHERE audiobook_id = ?
            ''', (audiobook_id,))
            rows = cursor.fetchall()
            from utils import resolve_cover_path
            return [
                {
                    'id': r[0],
                    'original_path': r[1],
                    'cached_path': str(resolve_cover_path(r[2])) if r[2] else r[2],
                    'is_selected': bool(r[3]),
                    'source_type': r[4]
                }
                for r in rows
            ]
        except sqlite3.Error as e:
            print(f"Database error in get_audiobook_covers: {e}")
            return []
        finally:
            conn.close()

    def set_selected_audiobook_cover(self, audiobook_id: int, cover_id: Optional[int]):
        """Set which cover is selected for the audiobook and update the main table"""
        if not audiobook_id:
            return
        conn = sqlite3.connect(self.db_file)
        try:
            cursor = conn.cursor()
            if cover_id is not None:
                # 1. Reset all covers for this book to is_selected = 0
                cursor.execute('''
                    UPDATE audiobook_covers
                    SET is_selected = 0
                    WHERE audiobook_id = ?
                ''', (audiobook_id,))
                
                # 2. Set the target cover to is_selected = 1
                cursor.execute('''
                    UPDATE audiobook_covers
                    SET is_selected = 1
                    WHERE id = ? AND audiobook_id = ?
                ''', (cover_id, audiobook_id))
                
                # 3. Retrieve the selected cover's paths
                cursor.execute('''
                    SELECT original_path, cached_path
                    FROM audiobook_covers
                    WHERE id = ? AND audiobook_id = ?
                ''', (cover_id, audiobook_id))
                row = cursor.fetchone()
                if row:
                    orig_path, cached_path = row
                    # 4. Update the main audiobooks table
                    cursor.execute('''
                        UPDATE audiobooks
                        SET cover_path = ?, cached_cover_path = ?
                        WHERE id = ?
                    ''', (orig_path, cached_path, audiobook_id))
            else:
                # Option "no cover" selected
                cursor.execute('''
                    UPDATE audiobook_covers
                    SET is_selected = 0
                    WHERE audiobook_id = ?
                ''', (audiobook_id,))
                cursor.execute('''
                    UPDATE audiobooks
                    SET cover_path = NULL, cached_cover_path = NULL
                    WHERE id = ?
                ''', (audiobook_id,))
            conn.commit()
        except sqlite3.Error as e:
            print(f"Database error in set_selected_audiobook_cover: {e}")
        finally:
            conn.close()

    def get_all_authors(self) -> List[str]:
        """Get list of all unique authors (including from tags)"""
        return self._get_unique_merged_values('author', 'tag_author')

    def get_all_titles(self) -> List[str]:
        """Get list of all unique titles (including from tags)"""
        return self._get_unique_merged_values('title', 'tag_title')

    def get_all_narrators(self) -> List[str]:
        """Get list of all unique narrators (including from tags)"""
        return self._get_unique_merged_values('narrator', 'tag_narrator')

    def _get_unique_merged_values(self, col1: str, col2: str) -> List[str]:
        """Helper to get unique non-empty values from two columns"""
        if not self.db_file or not Path(self.db_file).exists():
            return []
            
        conn = sqlite3.connect(self.db_file)
        try:
            cursor = conn.cursor()
            # Union of both columns, distinct, non-empty
            query = f"""
                SELECT {col1} FROM audiobooks WHERE {col1} IS NOT NULL AND {col1} != ''
                UNION
                SELECT {col2} FROM audiobooks WHERE {col2} IS NOT NULL AND {col2} != ''
                ORDER BY 1
            """
            cursor.execute(query)
            return [row[0] for row in cursor.fetchall()]
        except sqlite3.Error as e:
            print(f"Database error in _get_unique_merged_values for {col1}/{col2}: {e}")
            return []
        finally:
            conn.close()

    def get_all_book_raw_tags(self, audiobook_id: int) -> List[str]:
        """
        Get a flat list of ALL unique text values found in the metadata 
        for a specific audiobook (file tags and book tags).
        Useful for suggesting values when tags are mixed up (e.g. Author in Title tag).
        """
        if not audiobook_id:
            return []
            
        conn = sqlite3.connect(self.db_file)
        values = set()
        try:
            cursor = conn.cursor()
            
            # 1. Get tags from audiobook record
            cursor.execute('''
                SELECT author, title, narrator, tag_author, tag_title, tag_narrator
                FROM audiobooks WHERE id = ?
            ''', (audiobook_id,))
            row = cursor.fetchone()
            if row:
                for val in row:
                    if val and isinstance(val, str):
                        values.add(val.strip())
            
            # 2. Get tags from all files belonging to this audiobook
            # We check standard tag columns
            cursor.execute('''
                SELECT tag_title, tag_artist, tag_album, tag_genre, tag_comment
                FROM audiobook_files WHERE audiobook_id = ?
            ''', (audiobook_id,))
            
            file_rows = cursor.fetchall()
            for f_row in file_rows:
                for val in f_row:
                    if val and isinstance(val, str):
                        val_clean = val.strip()
                        # specific filter to avoid junk like "Track 1" if possible, but keep it simple for now
                        if val_clean and len(val_clean) > 1: 
                            values.add(val_clean)
                            
            return sorted(list(values))
            
        except sqlite3.Error as e:
            print(f"Database error in get_all_book_raw_tags: {e}")
            return []
        finally:
            conn.close()

    def get_filename_for_metadata(self, audiobook_id: int) -> Optional[str]:
        """Get the folder name or filename for metadata parsing."""
        if not audiobook_id:
            return None
            
        conn = sqlite3.connect(self.db_file)
        try:
            cursor = conn.cursor()
            
            # 1. First try to get the main audiobook path (usually the folder)
            cursor.execute('SELECT path, is_folder FROM audiobooks WHERE id = ?', (audiobook_id,))
            row = cursor.fetchone()
            if row:
                path, is_folder = row
                # Always return the basename of the main path first
                # For folders: "C:/Books/Stephen King - The Shining" -> "Stephen King - The Shining"
                # For single files: "C:/Books/Book.mp3" -> "Book.mp3"
                if path:
                    return os.path.basename(path)

            # 2. Fallback to individual files if main path is somehow missing or weird
            cursor.execute('SELECT file_name FROM audiobook_files WHERE audiobook_id = ? ORDER BY track_number, file_name LIMIT 1', (audiobook_id,))
            row = cursor.fetchone()
            if row and row[0]:
                return row[0]
                
            return None
        except sqlite3.Error as e:
            print(f"Database error in get_filename_for_metadata: {e}")
            return None
        finally:
            conn.close()

    def get_bookmarks(self, audiobook_id: int) -> List[Dict]:
        """Get all bookmarks for an audiobook, sorted by position"""
        if not audiobook_id:
            return []
            
        conn = sqlite3.connect(self.db_file)
        # Enable row factory to access columns by name
        conn.row_factory = sqlite3.Row 
        try:
            cursor = conn.cursor()
            # Sort by track number (from joined files table) then by time position
            # If no track number (e.g. single file book or missing metadata), fallback to file_name
            query = """
                SELECT b.id, b.audiobook_id, b.file_name, b.time_position, b.title, b.description, b.created_at
                FROM bookmarks b
                LEFT JOIN audiobook_files f ON b.audiobook_id = f.audiobook_id AND b.file_name = f.file_name
                WHERE b.audiobook_id = ?
                ORDER BY 
                    CASE WHEN f.track_number IS NULL THEN 9999 ELSE f.track_number END,
                    b.file_name,
                    b.time_position
            """
            cursor.execute(query, (audiobook_id,))
            
            bookmarks = []
            for row in cursor.fetchall():
                bookmarks.append(dict(row))
            return bookmarks
        except sqlite3.Error as e:
            print(f"Database error in get_bookmarks: {e}")
            return []
        finally:
            conn.close()

    def add_bookmark(self, audiobook_id: int, file_name: str, time_position: float, title: str, description: str) -> Optional[int]:
        """Add a new bookmark"""
        if not audiobook_id:
            return None
            
        conn = sqlite3.connect(self.db_file)
        try:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO bookmarks (audiobook_id, file_name, time_position, title, description)
                VALUES (?, ?, ?, ?, ?)
            """, (audiobook_id, file_name, time_position, title, description))
            conn.commit()
            return cursor.lastrowid
        except sqlite3.Error as e:
            print(f"Database error in add_bookmark: {e}")
            return None
        finally:
            conn.close()

    def update_bookmark(self, bookmark_id: int, title: str, description: str):
        """Update an existing bookmark"""
        if not bookmark_id:
            return
            
        conn = sqlite3.connect(self.db_file)
        try:
            cursor = conn.cursor()
            cursor.execute("""
                UPDATE bookmarks
                SET title = ?, description = ?
                WHERE id = ?
            """, (title, description, bookmark_id))
            conn.commit()
        except sqlite3.Error as e:
            print(f"Database error in update_bookmark: {e}")
        finally:
            conn.close()

    def delete_bookmark(self, bookmark_id: int):
        """Delete a bookmark"""
        if not bookmark_id:
            return
            
        conn = sqlite3.connect(self.db_file)
        try:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM bookmarks WHERE id = ?", (bookmark_id,))
            conn.commit()
        except sqlite3.Error as e:
            print(f"Database error in delete_bookmark: {e}")
        finally:
            conn.close()

    def update_file_extension(self, old_path: str, new_path: str, bitrate: str = "", audiobook_id: Optional[int] = None):
        """Update file paths and names in audiobook_files and bookmarks after conversion.
        
        Args:
            old_path: The original full file path (e.g., .../book/chapter1.mp3)
            new_path: The new full file path (e.g., .../book/chapter1.opus)
            bitrate: The target bitrate string (e.g., '48k')
            audiobook_id: Optional explicit audiobook ID to scope updates
        """
        import os
        old_name = os.path.basename(old_path)
        new_name = os.path.basename(new_path)
        
        # Parse bitrate string like '48k' -> 48
        bitrate_value = None
        if bitrate:
            try:
                bitrate_value = int(bitrate.lower().replace('k', ''))
            except (ValueError, AttributeError):
                pass
        
        conn = sqlite3.connect(self.db_file)
        try:
            cursor = conn.cursor()

            matched_old_rel = None
            matched_new_rel = None

            # Resolve target audiobook_id from exact old_path if not explicitly provided
            if audiobook_id is None:
                cursor.execute(
                    "SELECT audiobook_id FROM audiobook_files WHERE file_path = ? LIMIT 1",
                    (old_path,),
                )
                row = cursor.fetchone()
                if row:
                    audiobook_id = row[0]
                else:
                    from utils import get_app_root, resolve_portable_path

                    app_root = get_app_root()
                    norm_old = os.path.normcase(os.path.normpath(old_path))
                    cursor.execute('''
                        SELECT af.audiobook_id, af.file_path, a.root_path
                        FROM audiobook_files af
                        JOIN audiobooks a ON a.id = af.audiobook_id
                        WHERE af.file_name = ?
                    ''', (old_name,))
                    for cand_book_id, cand_rel_path, cand_root in cursor.fetchall():
                        if not cand_root:
                            continue
                        resolved_root = resolve_portable_path(cand_root, app_root)
                        cand_abs = os.path.normcase(
                            os.path.normpath(str(resolved_root / cand_rel_path))
                        )
                        if cand_abs == norm_old:
                            audiobook_id = cand_book_id
                            matched_old_rel = cand_rel_path
                            try:
                                matched_new_rel = str(
                                    Path(new_path).resolve().relative_to(resolved_root.resolve())
                                )
                            except ValueError:
                                rel_dir = os.path.dirname(cand_rel_path)
                                matched_new_rel = (
                                    os.path.join(rel_dir, new_name) if rel_dir else new_name
                                )
                            break

            if audiobook_id is not None:
                target_old_path = matched_old_rel if matched_old_rel is not None else old_path
                target_new_path = matched_new_rel if matched_new_rel is not None else new_path

                # Update exact file_path within the target audiobook
                cursor.execute('''
                    UPDATE audiobook_files
                    SET file_path = ?, file_name = ?
                    WHERE file_path = ? AND audiobook_id = ?
                ''', (target_new_path, new_name, target_old_path, audiobook_id))

                # Fallback for relative paths within the same audiobook_id only
                if cursor.rowcount == 0:
                    cursor.execute('''
                        UPDATE audiobook_files
                        SET file_path = REPLACE(file_path, ?, ?),
                            file_name = ?
                        WHERE file_name = ? AND audiobook_id = ?
                    ''', (old_name, new_name, new_name, old_name, audiobook_id))

                # Update bookmarks strictly for this audiobook_id
                cursor.execute('''
                    UPDATE bookmarks
                    SET file_name = ?
                    WHERE file_name = ? AND audiobook_id = ?
                ''', (new_name, old_name, audiobook_id))

                # Update codec/container/bitrate for the parent audiobook
                if bitrate_value:
                    cursor.execute('''
                        UPDATE audiobooks
                        SET codec = 'opus', container = 'ogg',
                            bitrate_min = ?, bitrate_max = ?,
                            bitrate_mode = 'VBR'
                        WHERE id = ?
                    ''', (bitrate_value, bitrate_value, audiobook_id))
                else:
                    cursor.execute('''
                        UPDATE audiobooks
                        SET codec = 'opus', container = 'ogg',
                            bitrate_mode = 'VBR'
                        WHERE id = ?
                    ''', (audiobook_id,))
            else:
                # Exact path fallback only — never update unrelated books by bare file_name
                cursor.execute('''
                    UPDATE audiobook_files
                    SET file_path = ?, file_name = ?
                    WHERE file_path = ?
                ''', (new_path, new_name, old_path))
            
            conn.commit()
        except sqlite3.Error as e:
            print(f"Database error in update_file_extension: {e}")
        finally:
            conn.close()

    def update_file_duration(self, audiobook_id: int, file_path: str, duration: float):
        """Update duration of a specific file in audiobook_files and recalculate book duration."""
        conn = sqlite3.connect(self.db_file)
        try:
            cursor = conn.cursor()
            cursor.execute("""
                UPDATE audiobook_files
                SET duration = ?
                WHERE audiobook_id = ? AND file_path = ? AND (duration = 0 OR duration IS NULL)
            """, (duration, audiobook_id, file_path))

            # Recalculate book duration
            cursor.execute("""
                UPDATE audiobooks
                SET duration = (
                    SELECT COALESCE(SUM(duration), 0)
                    FROM audiobook_files
                    WHERE audiobook_id = ?
                )
                WHERE id = ?
            """, (audiobook_id, audiobook_id))

            conn.commit()
        except sqlite3.Error as e:
            print(f"Error updating file duration: {e}")
        finally:
            conn.close()

    # --- Listening Statistics Methods ---


    def create_listening_session(self, audiobook_id: int, start_time, speed: float) -> Optional[int]:
        """Create new listening session, returns session_id
        
        Args:
            audiobook_id: ID of the audiobook
            start_time: datetime object for session start
            speed: Playback speed
            
        Returns:
            Session ID or None if failed
        """
        if not audiobook_id:
            return None
            
        conn = sqlite3.connect(self.db_file)
        try:
            cursor = conn.cursor()
            session_date = start_time.strftime('%Y-%m-%d')
            session_start_str = start_time.strftime('%Y-%m-%d %H:%M:%S')
            
            cursor.execute("""
                INSERT INTO listening_sessions 
                (audiobook_id, session_date, session_start, playback_speed, is_active)
                VALUES (?, ?, ?, ?, 1)
            """, (audiobook_id, session_date, session_start_str, speed))
            
            session_id = cursor.lastrowid
            conn.commit()
            return session_id
        except sqlite3.Error as e:
            print(f"Database error in create_listening_session: {e}")
            return None
        finally:
            conn.close()

    def update_listening_session(self, session_id: int, duration_seconds: float, speed: float):
        """Update session duration and speed
        
        Args:
            session_id: ID of the session
            duration_seconds: Additional seconds to add
            speed: Current playback speed
        """
        if not session_id:
            return
            
        conn = sqlite3.connect(self.db_file)
        try:
            cursor = conn.cursor()
            cursor.execute("""
                UPDATE listening_sessions
                SET duration_seconds = duration_seconds + ?,
                    playback_speed = ?
                WHERE id = ?
            """, (duration_seconds, speed, session_id))
            conn.commit()
        except sqlite3.Error as e:
            print(f"Database error in update_listening_session: {e}")
        finally:
            conn.close()

    def close_listening_session(self, session_id: int, end_time):
        """Mark session as complete and update daily stats
        
        Args:
            session_id: ID of the session
            end_time: datetime object for session end
        """
        if not session_id:
            return
            
        conn = sqlite3.connect(self.db_file)
        try:
            cursor = conn.cursor()
            
            # Get session info
            cursor.execute("""
                SELECT audiobook_id, session_date, duration_seconds
                FROM listening_sessions
                WHERE id = ?
            """, (session_id,))
            row = cursor.fetchone()
            
            if not row:
                return
                
            audiobook_id, session_date, duration_seconds = row
            end_time_str = end_time.strftime('%Y-%m-%d %H:%M:%S')
            
            # Close the session
            cursor.execute("""
                UPDATE listening_sessions
                SET session_end = ?,
                    is_active = 0
                WHERE id = ?
            """, (end_time_str, session_id))
            
            # Update daily stats
            if duration_seconds > 0:
                cursor.execute("""
                    INSERT INTO daily_listening_stats (audiobook_id, listen_date, total_seconds, session_count)
                    VALUES (?, ?, ?, 1)
                    ON CONFLICT(audiobook_id, listen_date) 
                    DO UPDATE SET 
                        total_seconds = total_seconds + ?,
                        session_count = session_count + 1
                """, (audiobook_id, session_date, duration_seconds, duration_seconds))
            
            conn.commit()
        except sqlite3.Error as e:
            print(f"Database error in close_listening_session: {e}")
        finally:
            conn.close()

    def get_daily_stats(self, audiobook_id: int = None, start_date: str = None, end_date: str = None) -> List[Dict]:
        """Retrieve daily listening statistics with optional filters
        
        Args:
            audiobook_id: Filter by specific audiobook (optional)
            start_date: Start date in YYYY-MM-DD format (optional)
            end_date: End date in YYYY-MM-DD format (optional)
            
        Returns:
            List of dictionaries with daily statistics
        """
        conn = sqlite3.connect(self.db_file)
        try:
            cursor = conn.cursor()
            
            query = """
                SELECT 
                    d.audiobook_id,
                    a.name as audiobook_name,
                    a.author,
                    a.title,
                    d.listen_date,
                    d.total_seconds,
                    d.session_count
                FROM daily_listening_stats d
                LEFT JOIN audiobooks a ON d.audiobook_id = a.id
                WHERE 1=1
            """
            params = []
            
            if audiobook_id:
                query += " AND d.audiobook_id = ?"
                params.append(audiobook_id)
            
            if start_date:
                query += " AND d.listen_date >= ?"
                params.append(start_date)
            
            if end_date:
                query += " AND d.listen_date <= ?"
                params.append(end_date)
            
            query += " ORDER BY d.listen_date DESC, d.audiobook_id"
            
            cursor.execute(query, params)
            
            results = []
            for row in cursor.fetchall():
                results.append({
                    'audiobook_id': row[0],
                    'audiobook_name': row[1],
                    'author': row[2],
                    'title': row[3],
                    'date': row[4],
                    'total_seconds': row[5],
                    'session_count': row[6]
                })
            
            return results
        except sqlite3.Error as e:
            print(f"Database error in get_daily_stats: {e}")
            return []
        finally:
            conn.close()

    def get_monthly_stats(self, audiobook_id: int = None, year: int = None, month: int = None) -> List[Dict]:
        """Aggregate daily stats into monthly totals
        
        Args:
            audiobook_id: Filter by specific audiobook (optional)
            year: Filter by year (optional)
            month: Filter by month 1-12 (optional)
            
        Returns:
            List of dictionaries with monthly statistics
        """
        conn = sqlite3.connect(self.db_file)
        try:
            cursor = conn.cursor()
            
            query = """
                SELECT 
                    d.audiobook_id,
                    a.name as audiobook_name,
                    strftime('%Y-%m', d.listen_date) as month,
                    SUM(d.total_seconds) as total_seconds,
                    SUM(d.session_count) as session_count
                FROM daily_listening_stats d
                LEFT JOIN audiobooks a ON d.audiobook_id = a.id
                WHERE 1=1
            """
            params = []
            
            if audiobook_id:
                query += " AND d.audiobook_id = ?"
                params.append(audiobook_id)
            
            if year:
                query += " AND strftime('%Y', d.listen_date) = ?"
                params.append(str(year))
            
            if month:
                query += " AND strftime('%m', d.listen_date) = ?"
                params.append(f"{month:02d}")
            
            query += " GROUP BY d.audiobook_id, month ORDER BY month DESC, d.audiobook_id"
            
            cursor.execute(query, params)
            
            results = []
            for row in cursor.fetchall():
                results.append({
                    'audiobook_id': row[0],
                    'audiobook_name': row[1],
                    'month': row[2],
                    'total_seconds': row[3],
                    'session_count': row[4]
                })
            
            return results
        except sqlite3.Error as e:
            print(f"Database error in get_monthly_stats: {e}")
            return []
        finally:
            conn.close()

    def get_yearly_stats(self, audiobook_id: int = None, year: int = None) -> List[Dict]:
        """Aggregate daily stats into yearly totals
        
        Args:
            audiobook_id: Filter by specific audiobook (optional)
            year: Filter by year (optional)
            
        Returns:
            List of dictionaries with yearly statistics
        """
        conn = sqlite3.connect(self.db_file)
        try:
            cursor = conn.cursor()
            
            query = """
                SELECT 
                    d.audiobook_id,
                    a.name as audiobook_name,
                    strftime('%Y', d.listen_date) as year,
                    SUM(d.total_seconds) as total_seconds,
                    SUM(d.session_count) as session_count
                FROM daily_listening_stats d
                LEFT JOIN audiobooks a ON d.audiobook_id = a.id
                WHERE 1=1
            """
            params = []
            
            if audiobook_id:
                query += " AND d.audiobook_id = ?"
                params.append(audiobook_id)
            
            if year:
                query += " AND strftime('%Y', d.listen_date) = ?"
                params.append(str(year))
            
            query += " GROUP BY d.audiobook_id, year ORDER BY year DESC, d.audiobook_id"
            
            cursor.execute(query, params)
            
            results = []
            for row in cursor.fetchall():
                results.append({
                    'audiobook_id': row[0],
                    'audiobook_name': row[1],
                    'year': row[2],
                    'total_seconds': row[3],
                    'session_count': row[4]
                })
            
            return results
        except sqlite3.Error as e:
            print(f"Database error in get_yearly_stats: {e}")
            return []
        finally:
            conn.close()

    def get_available_listening_years(self) -> List[int]:
        """Get list of years with listening data, sorted descending, always including current year."""
        from datetime import datetime
        current_year = datetime.now().year
        years = {current_year}

        conn = sqlite3.connect(self.db_file)
        try:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT DISTINCT CAST(strftime('%Y', listen_date) AS INTEGER) as year
                FROM daily_listening_stats
                WHERE listen_date IS NOT NULL
            """)
            for row in cursor.fetchall():
                if row[0] is not None:
                    years.add(int(row[0]))
        except sqlite3.Error as e:
            print(f"Database error in get_available_listening_years: {e}")
        finally:
            conn.close()

        return sorted(years, reverse=True)

    def get_heatmap_data(self, days: int = 365, year: Optional[int] = None) -> Dict[str, float]:
        """Get daily listening data for heatmap visualization (last N days or a specific year)
        
        Args:
            days: Number of days to retrieve when year is None (default 365)
            year: Specific calendar year to retrieve (optional)
            
        Returns:
            Dictionary mapping date strings (YYYY-MM-DD) to total seconds listened
            Example: {'2026-04-30': 3600.0, '2026-04-29': 1800.0, ...}
        """
        from datetime import datetime, timedelta
        
        conn = sqlite3.connect(self.db_file)
        try:
            cursor = conn.cursor()
            
            # Calculate date range
            today = datetime.now().date()
            if year is not None:
                start_date = datetime(year, 1, 1).date()
                end_date = min(datetime(year, 12, 31).date(), today)
            else:
                end_date = today
                start_date = end_date - timedelta(days=days - 1)
            
            if start_date > end_date:
                return {}
            
            # Query aggregated daily stats (sum across all audiobooks)
            query = """
                SELECT listen_date, SUM(total_seconds) as total
                FROM daily_listening_stats
                WHERE listen_date >= ? AND listen_date <= ?
                GROUP BY listen_date
                ORDER BY listen_date
            """
            
            cursor.execute(query, (start_date.strftime('%Y-%m-%d'), end_date.strftime('%Y-%m-%d')))
            
            # Build result dictionary with all dates (fill missing with 0)
            result = {}
            current_date = start_date
            
            # Initialize all dates with 0
            while current_date <= end_date:
                result[current_date.strftime('%Y-%m-%d')] = 0.0
                current_date += timedelta(days=1)
            
            # Fill in actual data
            for row in cursor.fetchall():
                date_str = row[0]
                total_seconds = row[1] or 0.0
                result[date_str] = total_seconds
            
            return result
            
        except sqlite3.Error as e:
            print(f"Database error in get_heatmap_data: {e}")
            return {}
        finally:
            conn.close()

    def get_book_stats_by_month(self) -> Dict[str, list]:
        """Get listening statistics for books grouped by month
        
        Returns:
            Dictionary mapping month strings (YYYY-MM) to list of book stats:
            {
                '2026-05': [
                    {'id': 1, 'title': '...', 'author': '...', 'cover': '...', 'seconds': 3600},
                    ...
                ],
                ...
            }
        """
        conn = sqlite3.connect(self.db_file)
        try:
            cursor = conn.cursor()
            
            query = """
                SELECT 
                    strftime('%Y-%m', s.session_date) as month_str,
                    a.id, a.author, a.title, a.cover_path, a.cached_cover_path,
                    SUM(s.duration_seconds) as month_total,
                    MAX(COALESCE(s.session_end, s.session_start)) as last_activity,
                    a.is_completed, a.time_finished, a.time_started, a.progress_percent,
                    a.narrator, a.duration
                FROM listening_sessions s
                JOIN audiobooks a ON s.audiobook_id = a.id
                GROUP BY month_str, a.id
                ORDER BY month_str DESC, last_activity DESC
            """
            
            cursor.execute(query)
            
            result = {}
            for row in cursor.fetchall():
                month_str = row[0]
                book_data = {
                    'id': row[1],
                    'author': row[2] or "",
                    'title': row[3] or "",
                    'cover_path': row[4],
                    'cached_cover_path': row[5],
                    'seconds': row[6] or 0.0,
                    'is_completed': row[8],
                    'time_finished': row[9],
                    'time_started': row[10],
                    'progress_percent': 100 if row[8] else (row[11] or 0),
                    'narrator': row[12] or "",
                    'duration': row[13] or 0.0
                }
                
                if month_str not in result:
                    result[month_str] = []
                result[month_str].append(book_data)
                
            return result
            
        except sqlite3.Error as e:
            print(f"Database error in get_book_stats_by_month: {e}")
            return {}
        finally:
            conn.close()

    # ===================== TRANSLATIONS CACHE =====================
    def get_cached_translation(self, text: str, target_lang: str, provider: str = "google") -> Optional[dict]:
        """Retrieves a cached translation from the database for a specific provider."""
        import json
        cleaned = text.strip()
        conn = sqlite3.connect(self.db_file)
        try:
            conn.row_factory = sqlite3.Row
            c = conn.cursor()
            c.execute(
                "SELECT translation, parts_of_speech_json, synonyms_json, phonetic, audio_url FROM translations_cache WHERE original_text = ? AND target_lang = ? AND provider = ?",
                (cleaned, target_lang, provider)
            )
            row = c.fetchone()
            if row:
                res = {
                    "translation": row["translation"],
                    "parts_of_speech": json.loads(row["parts_of_speech_json"]) if row["parts_of_speech_json"] else {},
                    "synonyms": json.loads(row["synonyms_json"]) if row["synonyms_json"] else {},
                    "provider": provider
                }
                keys = row.keys()
                if "phonetic" in keys and row["phonetic"]:
                    res["phonetic"] = row["phonetic"]
                if "audio_url" in keys and row["audio_url"]:
                    res["audio_url"] = row["audio_url"]
                return res
        except Exception as e:
            print(f"Error reading translation cache: {e}")
        finally:
            conn.close()
        return None

    def save_cached_translation(self, text: str, target_lang: str, result_dict: dict, provider: str = "google"):
        """Saves a translation result to the database cache for a specific provider."""
        import json
        cleaned = text.strip()
        translation = result_dict.get("translation", "")
        parts_of_speech_json = json.dumps(result_dict.get("parts_of_speech", {}))
        synonyms_json = json.dumps(result_dict.get("synonyms", {}))
        phonetic = result_dict.get("phonetic", "")
        audio_url = result_dict.get("audio_url", "")
        conn = sqlite3.connect(self.db_file)
        try:
            c = conn.cursor()
            c.execute(
                """
                INSERT OR REPLACE INTO translations_cache 
                (original_text, target_lang, provider, translation, parts_of_speech_json, synonyms_json, phonetic, audio_url)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (cleaned, target_lang, provider, translation, parts_of_speech_json, synonyms_json, phonetic, audio_url)
            )
            conn.commit()
        except Exception as e:
            print(f"Error writing to translation cache: {e}")
        finally:
            conn.close()

    # ===================== USER DICTIONARY =====================
    def add_to_dictionary(self, word: str, translation: str) -> bool:
        """
        Adds a word and its translation to the user dictionary.
        Returns True if added successfully, False otherwise.
        """
        cleaned_word = word.strip()
        cleaned_trans = translation.strip()
        if not cleaned_word:
            return False
        conn = sqlite3.connect(self.db_file)
        try:
            c = conn.cursor()
            c.execute(
                "INSERT OR IGNORE INTO dictionary (word, translation) VALUES (?, ?)",
                (cleaned_word, cleaned_trans)
            )
            conn.commit()
            return True
        except Exception as e:
            print(f"Error adding to dictionary: {e}")
            return False
        finally:
            conn.close()

    def is_in_dictionary(self, word: str) -> bool:
        """Checks if a word is already in the dictionary."""
        cleaned_word = word.strip()
        if not cleaned_word:
            return False
        conn = sqlite3.connect(self.db_file)
        try:
            c = conn.cursor()
            c.execute(
                "SELECT 1 FROM dictionary WHERE LOWER(word) = LOWER(?)",
                (cleaned_word,)
            )
            return c.fetchone() is not None
        except Exception as e:
            print(f"Error checking dictionary: {e}")
            return False
        finally:
            conn.close()

    def remove_from_dictionary(self, word: str) -> bool:
        """Removes a word from the dictionary."""
        cleaned_word = word.strip()
        if not cleaned_word:
            return False
        conn = sqlite3.connect(self.db_file)
        try:
            c = conn.cursor()
            c.execute(
                "DELETE FROM dictionary WHERE LOWER(word) = LOWER(?)",
                (cleaned_word,)
            )
            conn.commit()
            return True
        except Exception as e:
            print(f"Error removing from dictionary: {e}")
            return False
        finally:
            conn.close()





    def get_item_root_path(self, path: Optional[str] = None, audiobook_id: Optional[int] = None) -> Optional[str]:
        """Get root_path of an audiobook or folder by path or ID"""
        if not self.db_file or not Path(self.db_file).exists():
            return None
        conn = sqlite3.connect(self.db_file)
        try:
            cursor = conn.cursor()
            if audiobook_id is not None:
                cursor.execute("SELECT root_path FROM audiobooks WHERE id = ?", (audiobook_id,))
            elif path is not None:
                cursor.execute("SELECT root_path FROM audiobooks WHERE path = ?", (path,))
            else:
                return None
            row = cursor.fetchone()
            if row and row[0]:
                return self._resolve_root_str(row[0])
            return None
        except sqlite3.Error as e:
            print(f"Database error in get_item_root_path: {e}")
            return None
        finally:
            conn.close()

    def resolve_item_path(self, rel_path: str, audiobook_id: Optional[int] = None, fallback_roots: Optional[List[str]] = None) -> Path:
        """Resolve relative audiobook path to absolute Path using its stored root_path or fallback roots"""
        p = Path(rel_path)
        if p.is_absolute():
            return p
        root_path = self.get_item_root_path(path=rel_path, audiobook_id=audiobook_id)
        if isinstance(root_path, str) and root_path.strip():
            return Path(root_path) / rel_path
        if fallback_roots:
            for r in fallback_roots:
                if r:
                    cand = Path(r) / rel_path
                    if cand.exists():
                        return cand
            if fallback_roots[0]:
                return Path(fallback_roots[0]) / rel_path
        return p

    def delete_audiobooks_by_root(self, root_path: str):
        """Permanently delete audiobooks associated with a specific root path"""
        if not self.db_file or not Path(self.db_file).exists() or not root_path:
            return
        from utils import get_app_root, to_portable_path
        norm_root = os.path.normpath(root_path)
        portable_root = to_portable_path(norm_root, get_app_root())
        candidates = list({
            norm_root,
            norm_root.replace('\\', '/'),
            norm_root.replace('/', '\\'),
            portable_root,
            portable_root.replace('\\', '/'),
            portable_root.replace('/', '\\'),
        })
        placeholders = ",".join("?" for _ in candidates)
        conn = sqlite3.connect(self.db_file)
        try:
            cursor = conn.cursor()
            cursor.execute("PRAGMA foreign_keys = ON")
            cursor.execute(
                f"DELETE FROM audiobooks WHERE root_path IN ({placeholders})",
                candidates,
            )
            conn.commit()
        except sqlite3.Error as e:
            print(f"Database error in delete_audiobooks_by_root: {e}")
        finally:
            conn.close()

    def get_available_roots(self) -> List[str]:
        """Return list of distinct non-empty root_paths for available audiobooks"""
        if not self.db_file or not Path(self.db_file).exists():
            return []
        conn = sqlite3.connect(self.db_file)
        try:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT DISTINCT root_path FROM audiobooks WHERE is_available = 1 AND root_path IS NOT NULL AND root_path != ''"
            )
            roots = []
            for row in cursor.fetchall():
                if row[0]:
                    norm = self._resolve_root_str(row[0])
                    if norm and norm not in roots:
                        roots.append(norm)
            return roots
        except sqlite3.Error as e:
            print(f"Database error in get_available_roots: {e}")
            return []
        finally:
            conn.close()

    def get_all_roots(self) -> List[str]:
        """Return list of distinct non-empty resolved root_paths across all audiobooks."""
        if not self.db_file or not Path(self.db_file).exists():
            return []
        conn = sqlite3.connect(self.db_file)
        try:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT DISTINCT root_path FROM audiobooks WHERE root_path IS NOT NULL AND root_path != ''"
            )
            roots = []
            for row in cursor.fetchall():
                if row[0]:
                    norm = self._resolve_root_str(row[0])
                    if norm and norm not in roots:
                        roots.append(norm)
            return roots
        except sqlite3.Error as e:
            print(f"Database error in get_all_roots: {e}")
            return []
        finally:
            conn.close()

    def relocate_root(self, old_root: str, new_root: str) -> int:
        """
        Update audiobooks.root_path from ``old_root`` to ``new_root`` (stored in portable form
        if applicable) without rescanning or losing progress. Returns updated row count.
        """
        if not self.db_file or not Path(self.db_file).exists() or not old_root or not new_root:
            return 0
        from utils import get_app_root, to_portable_path
        app_root = get_app_root()
        norm_old = os.path.normpath(old_root)
        portable_old = to_portable_path(norm_old, app_root)
        new_stored = to_portable_path(new_root, app_root)

        candidates = list({
            norm_old,
            norm_old.replace('\\', '/'),
            norm_old.replace('/', '\\'),
            portable_old,
            portable_old.replace('\\', '/'),
            portable_old.replace('/', '\\'),
        })
        placeholders = ",".join("?" for _ in candidates)
        conn = sqlite3.connect(self.db_file)
        try:
            cursor = conn.cursor()
            cursor.execute(
                f"UPDATE audiobooks SET root_path = ? WHERE root_path IN ({placeholders})",
                [new_stored, *candidates],
            )
            updated = cursor.rowcount
            conn.commit()
            return updated
        except sqlite3.Error as e:
            print(f"Database error in relocate_root: {e}")
            return 0
        finally:
            conn.close()
