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
    """Prevent tests that import main from reading/writing real user data/settings.ini."""
    if "main" not in sys.modules:
        return
    main_mod = sys.modules["main"]
    test_data_dir = tmp_path / "app_data"
    test_data_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(main_mod, "get_data_dir", lambda create=True: test_data_dir)
    monkeypatch.setattr(main_mod, "get_config_file", lambda: test_data_dir / "settings.ini")
