"""Benchmark repeat scanning on an isolated library and database.

Run from the repository root, with a new or previously used benchmark directory:
    python tests/benchmark_rescan.py C:/Temp/sp-rescan
"""
import argparse
import contextlib
import io
import json
import shutil
import sqlite3
import statistics
import subprocess
import sys
import time
import types
import wave
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))


def load_baseline(ref):
    """Load the original implementation without modifying the working tree."""
    for name in ("utils", "scanner", "library"):
        code = subprocess.check_output(
            ["git", "show", f"{ref}:src/{name}.py"], cwd=REPO_ROOT
        )
        module = types.ModuleType(name)
        module.__file__ = str(REPO_ROOT / "src" / f"{name}.py")
        sys.modules[name] = module
        exec(compile(code, module.__file__, "exec"), module.__dict__)


def create_fixture(root):
    root.mkdir()
    for i in range(48):
        folder = root / f"Author - Book {i:03}"
        folder.mkdir()
        for j in range(2):
            with wave.open(str(folder / f"{j:02}.wav"), "wb") as wav:
                wav.setparams((1, 2, 22050, 0, "NONE", "not compressed"))
                wav.writeframes(bytes([i, j]) * (2**21 if j == 0 else 22050))
        (folder / "description.txt").write_text("Description", encoding="utf-8")


def copy_sample(source_root, source_db, root, db, limit_mib):
    """Copy a size-limited sample of local books and their existing database records."""
    root.mkdir()
    budget = limit_mib * 1024**2
    selected = []
    with contextlib.closing(sqlite3.connect(source_db.as_uri() + "?mode=ro", uri=True)) as source:
        rows = source.execute(
            """SELECT id, path, total_size FROM audiobooks
            WHERE root_path=? AND is_folder=0 AND is_playlist=0 AND total_size>0
            ORDER BY total_size""", (str(source_root),)
        ).fetchall()
        for book_id, relative_path, size in rows:
            relative = Path(relative_path)
            if relative.is_absolute() or ".." in relative.parts or size > budget:
                continue
            original = source_root / relative
            target = root / relative
            if not original.exists():
                continue
            if original.is_dir():
                shutil.copytree(original, target, dirs_exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(original, target)
            selected.append(book_id)
            budget -= size
        if not selected:
            raise RuntimeError("No local books fit the sample budget")
        with contextlib.closing(sqlite3.connect(db)) as target, target:
            source.backup(target)
            target.execute("PRAGMA foreign_keys=ON")
            placeholders = ",".join("?" for _ in selected)
            target.execute(f"DELETE FROM audiobooks WHERE id NOT IN ({placeholders})", selected)
            target.execute("UPDATE audiobooks SET root_path=?", (str(root),))

            def remap_original(value):
                if not value:
                    return value
                path = Path(value)
                if not path.is_absolute():
                    return value
                try:
                    return str(root / path.relative_to(source_root))
                except ValueError:
                    return value

            def copy_cached(value):
                if not value:
                    return value
                original = Path(value)
                if not original.is_absolute():
                    original = source_db.parent.parent / original
                local = db.parent / "covers" / original.name
                if original.is_file():
                    local.parent.mkdir(exist_ok=True)
                    shutil.copy2(original, local)
                return str(local)

            for book_id, cover, cache in target.execute(
                "SELECT id, cover_path, cached_cover_path FROM audiobooks"
            ).fetchall():
                target.execute(
                    "UPDATE audiobooks SET cover_path=?, cached_cover_path=? WHERE id=?",
                    (remap_original(cover), copy_cached(cache), book_id),
                )
            for cover_id, original, cache in target.execute(
                "SELECT id, original_path, cached_path FROM audiobook_covers"
            ).fetchall():
                target.execute(
                    "UPDATE audiobook_covers SET original_path=?, cached_path=? WHERE id=?",
                    (remap_original(original), copy_cached(cache), cover_id),
                )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--baseline-ref")
    parser.add_argument("--sample-root", type=Path)
    parser.add_argument("--sample-db", type=Path)
    parser.add_argument("--sample-limit-mib", type=int, default=180)
    parser.add_argument("--refresh-library", action="store_true")
    args = parser.parse_args()
    if bool(args.sample_root) != bool(args.sample_db):
        parser.error("--sample-root and --sample-db must be supplied together")
    if args.baseline_ref:
        load_baseline(args.baseline_ref)
    from PyQt6.QtWidgets import QApplication
    from database import DatabaseManager
    from library import LibraryWidget, ScanProgressDialog
    import scanner as scanner_module

    base = args.directory.resolve()
    base.mkdir(parents=True, exist_ok=True)
    root = base / "library"
    config = base / "settings.ini"
    db = base / "books.db"
    app = QApplication([])
    scanner_module.get_user_data_root = lambda: base
    if not root.exists():
        if args.sample_root:
            copy_sample(args.sample_root, args.sample_db.resolve(), root, db, args.sample_limit_mib)
        else:
            create_fixture(root)
        config.write_text(f"[Paths]\ndatabase={db}\ncovers_dir={base / 'covers'}\n", encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()):
            scanner_module.AudiobookScanner(str(config)).scan_directory(root)
    with contextlib.redirect_stdout(io.StringIO()):
        scanner = scanner_module.AudiobookScanner(str(config))
    library = LibraryWidget(DatabaseManager(db), {}) if args.refresh_library else None
    orig_hash = scanner._get_content_hash
    orig_state = scanner._calculate_state_hash
    orig_section = scanner._log_section
    orig_stdout = sys.__stdout__
    sys.__stdout__ = None  # Avoid measuring terminal rendering.
    original_factory = scanner_module.AudiobookScanner
    scanner_module.AudiobookScanner = lambda *args: scanner
    runs = []
    try:
        for i in range(4):
            metrics = {"hash_calls": 0, "hash_bytes": 0, "state_s": 0.0}
            sections = {}

            def content(path):
                metrics["hash_calls"] += 1
                metrics["hash_bytes"] += min(Path(path).stat().st_size, 4 * 1024**2)
                return orig_hash(path)

            def state(*a, **kw):
                start = time.perf_counter()
                try:
                    return orig_state(*a, **kw)
                finally:
                    metrics["state_s"] += time.perf_counter() - start

            def section(title):
                sections[title] = time.perf_counter()
                return orig_section(title)

            scanner._get_content_hash = content
            scanner._calculate_state_hash = state
            scanner._log_section = section
            dialog = ScanProgressDialog(auto_close=False)

            def finished(succeeded):
                assert succeeded
                if library:
                    library.refresh_library()
                metrics["gui_s"] = time.perf_counter() - start

            dialog.scan_finished.connect(finished)
            start = time.perf_counter()
            dialog.start_scan(str(root))
            while dialog._scanning:
                app.processEvents()
                time.sleep(0.001)
            metrics["walk_s"] = sections[scanner.tr("scanner.processing_books")] - sections[scanner.tr("scanner.searching_books")]
            assert dialog.thread.succeeded
            dialog.thread.wait()
            dialog.deleteLater()
            if i:
                runs.append(metrics)
        with contextlib.closing(sqlite3.connect(db)) as conn:
            snapshot = {
                table: conn.execute(f"SELECT * FROM {table} ORDER BY rowid").fetchall()
                for table in ("audiobooks", "audiobook_files", "bookmarks", "audiobook_covers")
            }
            books = conn.execute("SELECT count(*) FROM audiobooks WHERE is_folder=0 AND is_available=1").fetchone()[0]
            files = len(snapshot["audiobook_files"])
        snapshot_file = base / "snapshot.json"
        if snapshot_file.exists():
            assert json.loads(snapshot_file.read_text(encoding="utf-8")) == json.loads(json.dumps(snapshot))
        else:
            snapshot_file.write_text(json.dumps(snapshot), encoding="utf-8")
    finally:
        if library is not None:
            library.cleanup()
            library.close()
        sys.__stdout__ = orig_stdout
        scanner_module.AudiobookScanner = original_factory
    print(json.dumps({
        "books": books, "files": files, "runs": runs,
        "median": {key: statistics.median(r[key] for r in runs) for key in runs[0]},
    }))


if __name__ == "__main__":
    main()
