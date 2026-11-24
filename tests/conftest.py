import sys
import tempfile
from pathlib import Path

import pytest

# Add project src to path so tests can import modules directly
sys.path.append(str(Path(__file__).parent.parent / "src"))


@pytest.fixture
def temp_dir():
    """Create a temporary directory for tests."""
    with tempfile.TemporaryDirectory() as td:
        yield Path(td)


@pytest.fixture
def temp_db(temp_dir):
    """Create a temporary database file."""
    db_path = temp_dir / "test.db"
    yield db_path
    if db_path.exists():
        try:
            db_path.unlink()
        except PermissionError:
            pass


@pytest.fixture
def mock_scanner(temp_db, temp_dir, monkeypatch):
    """Create an AudiobookScanner instance with temporary paths."""
    from scanner import AudiobookScanner

    config_path = temp_dir / "settings.ini"
    config_path.write_text(
        f"[Paths]\nlibrary={temp_dir}\ndatabase={temp_db}\nffprobe=ffprobe\n",
        encoding="utf-8",
    )

    monkeypatch.setattr(
        AudiobookScanner,
        "_load_translations",
        lambda self: setattr(self, "translations", {}),
    )
    return AudiobookScanner(str(config_path))


@pytest.fixture(autouse=True, scope="function")
def isolate_main_user_data(tmp_path, monkeypatch):
    """Prevent tests from reading/writing real src/data or %LOCALAPPDATA% user data."""
    import utils

    real_src_dir = (Path(__file__).parent.parent / "src").resolve()
    test_root = tmp_path / "app_root"
    test_data_dir = test_root / "data"
    test_data_dir.mkdir(parents=True, exist_ok=True)

    orig_get_user_data_root = utils.get_user_data_root

    def _safe_get_user_data_root() -> Path:
        res = orig_get_user_data_root()
        try:
            resolved = res.resolve()
        except OSError:
            resolved = res
        if resolved == real_src_dir or str(resolved).startswith(str(real_src_dir)):
            return test_root
        # Also block writes to real %LOCALAPPDATA%/SP Audiobook Player when not redirected to tmp_path
        try:
            if not resolved.is_relative_to(tmp_path.resolve()):
                return test_root
        except (ValueError, OSError):
            return test_root
        return res

    def _safe_get_data_dir(create: bool = True) -> Path:
        d = _safe_get_user_data_root() / "data"
        if create:
            d.mkdir(parents=True, exist_ok=True)
        return d

    def _safe_get_config_file() -> Path:
        return _safe_get_data_dir(create=True) / "settings.ini"

    monkeypatch.setattr(utils, "get_user_data_root", _safe_get_user_data_root)
    monkeypatch.setattr(utils, "get_data_dir", _safe_get_data_dir)
    monkeypatch.setattr(utils, "get_config_file", _safe_get_config_file)

    for mod_name in ("main", "scanner", "updater", "database", "library"):
        mod = sys.modules.get(mod_name)
        if mod is None:
            continue
        if hasattr(mod, "get_user_data_root"):
            monkeypatch.setattr(mod, "get_user_data_root", _safe_get_user_data_root)
        if hasattr(mod, "get_data_dir"):
            monkeypatch.setattr(mod, "get_data_dir", _safe_get_data_dir)
        if hasattr(mod, "get_config_file"):
            monkeypatch.setattr(mod, "get_config_file", _safe_get_config_file)
