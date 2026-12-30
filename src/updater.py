"""
Auto-updater module for SP Audiobook Player.
Checks GitHub releases for new versions, downloads and applies updates.
Works both in development mode and PyInstaller-built exe.
"""
import sys
import os
import re
import ssl
import json
import time
import hashlib
import shutil
import zipfile
import tempfile
import threading
import subprocess
import urllib.request
import urllib.error
import urllib.parse
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

from utils import get_app_root, get_data_dir, is_dir_writable


# GitHub repository info
GITHUB_REPO = "SPluzh/SPAudiobookPlayer"
GITHUB_API_URL = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
GITHUB_RELEASES_URL = f"https://github.com/{GITHUB_REPO}/releases/latest"

# Fallback: check raw version file (public branch)
GITHUB_RAW_VERSION_URL = (
    f"https://raw.githubusercontent.com/{GITHUB_REPO}/main/resources/version.txt"
)

# User-Agent for GitHub API requests
USER_AGENT = "SPAudiobookPlayer-Updater/1.0"

# Network settings
_TIMEOUT = 12          # seconds per attempt
_MAX_RETRIES = 2       # how many times to retry on transient errors
_RETRY_DELAY = 1.5     # seconds between retries

# Token file name (placed next to exe or src/, never committed)
_TOKEN_FILE = ".github_token"


def _get_github_token() -> str:
    """
    Load a GitHub Personal Access Token for authenticated API requests.
    Priority:
      1. Environment variable GITHUB_TOKEN
      2. File .github_token next to the exe / src directory
    Returns empty string if not found.
    """
    # 1. Env var
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if token:
        return token
    # 2. Token file
    if getattr(sys, 'frozen', False):
        token_path = Path(sys.executable).parent / _TOKEN_FILE
    else:
        token_path = Path(__file__).parent / _TOKEN_FILE
    if token_path.exists():
        try:
            token = token_path.read_text("utf-8").strip()
        except Exception:
            pass
    return token


def can_auto_update(app_root: Path = None) -> bool:
    """Return True if the application can be updated in-place."""
    if sys.platform.startswith("linux"):
        appimage = os.environ.get("APPIMAGE", "")
        if not appimage:
            return False
        appimage_path = Path(appimage)
        return appimage_path.is_file() and is_dir_writable(appimage_path.parent)
    if sys.platform != "win32":
        return False
    target = Path(app_root) if app_root is not None else get_app_root()
    return is_dir_writable(target)


def get_update_staging_dir() -> Path:
    """Return the writable staging directory inside data/ for update downloads and scripts."""
    staging = get_data_dir(create=True) / "_update"
    staging.mkdir(parents=True, exist_ok=True)
    return staging


def get_current_version() -> str:
    """Read current version from resources/version.txt"""
    if getattr(sys, 'frozen', False):
        # In frozen mode, resources are in _internal/resources/
        version_file = Path(sys.executable).parent / "_internal" / "resources" / "version.txt"
    else:
        version_file = Path(__file__).parent / "resources" / "version.txt"
    
    try:
        if version_file.exists():
            return version_file.read_text("utf-8").strip()
    except Exception:
        pass
    return "0.0.0"


def parse_version(version_str: str) -> tuple:
    """Parse version string like '1.4.1' into tuple (1, 4, 1) for comparison"""
    version_str = version_str.lstrip("vV").strip()
    try:
        parts = [int(x) for x in version_str.split(".")]
        # Pad to 3 elements
        while len(parts) < 3:
            parts.append(0)
        return tuple(parts)
    except (ValueError, AttributeError):
        return (0, 0, 0)


def is_newer_version(remote: str, local: str) -> bool:
    """Check if remote version is newer than local version"""
    return parse_version(remote) > parse_version(local)


class UpdateCheckResult:
    """Result of checking for updates"""
    def __init__(self):
        self.update_available = False
        self.remote_version = ""
        self.download_url = ""
        self.download_size = 0
        self.expected_sha256 = ""
        self.release_notes = ""
        self.error = None


TRUSTED_DOWNLOAD_HOSTS = frozenset({"github.com", "objects.githubusercontent.com"})
_DANGEROUS_BAT_CHARS = re.compile(r'[!%&|^<>"]')


def _is_trusted_download_url(url: str) -> bool:
    """Verify that an update download URL uses HTTPS and points to a trusted GitHub host."""
    if not url:
        return False
    try:
        parsed = urllib.parse.urlparse(url)
    except ValueError:
        return False
    host = (parsed.hostname or "").lower()
    return parsed.scheme == "https" and (
        host in TRUSTED_DOWNLOAD_HOSTS or host.endswith(".githubusercontent.com")
    )


def verify_sha256(file_path: Path, expected_sha256: str) -> bool:
    """Verify file SHA-256 hex digest against an expected checksum."""
    expected = (expected_sha256 or "").strip().lower()
    if not expected:
        return True
    h = hashlib.sha256()
    with open(file_path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest().lower() == expected


def _make_ssl_context(verify: bool = True) -> ssl.SSLContext:
    """Create a verified SSL context (certificate verification is always enforced)."""
    return ssl.create_default_context()


def _urlopen_with_retry(req: urllib.request.Request, timeout: int = _TIMEOUT) -> bytes:
    """
    Open a URL with retry logic using strict SSL/TLS verification.
    Returns response bytes. Raises on final failure.
    """
    last_error = None
    ctx = _make_ssl_context(verify=True)

    for attempt in range(_MAX_RETRIES + 1):
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
                return resp.read()
        except urllib.error.HTTPError:
            # HTTP errors (4xx/5xx) are final — no point retrying
            raise
        except (urllib.error.URLError, OSError) as e:
            last_error = e
            if attempt < _MAX_RETRIES:
                time.sleep(_RETRY_DELAY)

    raise last_error or Exception("Unknown network error")


def _describe_url_error(e: urllib.error.URLError) -> str:
    """Turn a URLError into a user-friendly Russian/English message."""
    reason = str(e.reason) if e.reason else str(e)
    reason_lower = reason.lower()
    if "ssl" in reason_lower or "certificate" in reason_lower:
        return f"SSL error: {reason}"
    if "timed out" in reason_lower or "timeout" in reason_lower:
        return f"Connection timed out (server did not respond in {_TIMEOUT}s)"
    if "name or service not known" in reason_lower or "getaddrinfo" in reason_lower:
        return "DNS lookup failed — check your internet connection"
    if "connection refused" in reason_lower:
        return "Connection refused by server"
    return f"Network error: {reason}"


def _check_via_releases_api() -> "UpdateCheckResult":
    """Primary method: fetch the latest release from GitHub API."""
    result = UpdateCheckResult()
    headers = {
        'User-Agent': USER_AGENT,
        'Accept': 'application/vnd.github.v3+json'
    }
    token = _get_github_token()
    if token:
        headers['Authorization'] = f'Bearer {token}'
    req = urllib.request.Request(GITHUB_API_URL, headers=headers)
    try:
        raw = _urlopen_with_retry(req)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            result.error = "Repository or releases not found on GitHub (404)"
        elif e.code == 403:
            result.error = "GitHub API rate limit exceeded — try again later (403)"
        else:
            result.error = f"GitHub API error: HTTP {e.code}"
        return result
    except urllib.error.URLError as e:
        result.error = _describe_url_error(e)
        return result
    except Exception as e:
        result.error = str(e)
        return result

    try:
        data = json.loads(raw.decode('utf-8'))
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        result.error = f"Invalid API response: {e}"
        return result

    remote_version = data.get("tag_name", "").lstrip("vV")
    local_version = get_current_version()
    result.remote_version = remote_version
    result.release_notes = data.get("body", "")

    assets = data.get("assets", [])
    selected_asset = None
    if sys.platform == "win32":
        for asset in assets:
            if asset.get("name", "").endswith(".zip"):
                selected_asset = asset
                break
    else:
        # Prefer .AppImage on Linux, fall back to .tar.gz
        for suffix in (".AppImage", ".tar.gz"):
            for asset in assets:
                if asset.get("name", "").endswith(suffix):
                    selected_asset = asset
                    break
            if selected_asset is not None:
                break

    if selected_asset is not None:
        candidate_url = selected_asset.get("browser_download_url", "")
        if not _is_trusted_download_url(candidate_url):
            result.error = "Untrusted update download URL"
            return result
        result.download_url = candidate_url
        result.download_size = selected_asset.get("size", 0)

    sha_match = re.search(r'\b([0-9a-fA-F]{64})\b', result.release_notes or "")
    if sha_match:
        result.expected_sha256 = sha_match.group(1).lower()

    if remote_version and (result.download_url or not can_auto_update()):
        result.update_available = is_newer_version(remote_version, local_version)
    elif remote_version and not result.download_url:
        # Release exists but has no zip asset yet
        result.error = f"Release v{remote_version} found but has no downloadable asset"

    return result


def _check_via_raw_version() -> "UpdateCheckResult":
    """
    Fallback method: read version.txt from GitHub raw content.
    Only tells us whether a newer version exists — no download URL.
    """
    result = UpdateCheckResult()
    headers = {'User-Agent': USER_AGENT}
    token = _get_github_token()
    if token:
        headers['Authorization'] = f'Bearer {token}'
    req = urllib.request.Request(GITHUB_RAW_VERSION_URL, headers=headers)
    try:
        raw = _urlopen_with_retry(req)
        remote_version = raw.decode('utf-8').strip().lstrip("vV")
        local_version = get_current_version()
        result.remote_version = remote_version
        if remote_version:
            result.update_available = is_newer_version(remote_version, local_version)
    except urllib.error.HTTPError as e:
        result.error = f"Raw version check failed: HTTP {e.code}"
    except urllib.error.URLError as e:
        result.error = _describe_url_error(e)
    except Exception as e:
        result.error = str(e)
    return result


def check_for_update() -> UpdateCheckResult:
    """
    Check GitHub releases for a newer version.
    Tries the Releases API first; falls back to raw version.txt if the API
    fails with a network error (not an HTTP error like 404/403).
    Returns UpdateCheckResult with all relevant info.
    """
    result = _check_via_releases_api()

    # If the API failed with a non-HTTP network error, try the simpler fallback
    if result.error and not result.remote_version:
        raw_result = _check_via_raw_version()
        if not raw_result.error:
            # Fallback worked: report availability but no download URL
            raw_result.release_notes = "[Detailed release info unavailable — update via GitHub Releases page]"
            return raw_result
        # Both failed — return the original API error (more informative)
        result.error = f"{result.error}; fallback also failed: {raw_result.error}"

    return result


class UpdateDownloader:
    """Downloads update zip with progress reporting via callback"""
    
    def __init__(self, url: str, target_path: Path, progress_callback=None, num_threads=4):
        self.url = url
        self.target_path = target_path
        self.progress_callback = progress_callback
        self.num_threads = num_threads
        self.total_size = 0
        self.downloaded = 0
        self.lock = threading.Lock()
        self.start_time = 0
        self.cancelled = False
        self.headers = {
            'User-Agent': USER_AGENT
        }
    
    def cancel(self):
        """Cancel the download"""
        self.cancelled = True
    
    def _download_chunk(self, start, end, expect_range: bool = True):
        """Download a specific byte range"""
        if self.cancelled:
            return
        if not _is_trusted_download_url(self.url):
            raise ValueError(f"Untrusted download URL: {self.url}")

        req = urllib.request.Request(self.url, headers=self.headers)
        if expect_range and end != '':
            req.add_header('Range', f'bytes={start}-{end}')

        ctx = _make_ssl_context(verify=True)
        with urllib.request.urlopen(req, timeout=_TIMEOUT, context=ctx) as response:
            status = getattr(response, "status", None)
            expected_statuses = (200, 206) if not expect_range else (206, 200)
            if status is not None and status not in expected_statuses:
                raise ValueError(f"Unexpected HTTP status during download: {status}")
            if expect_range and status == 200 and start > 0:
                raise ValueError("Server ignored Range header (returned 200 for non-zero offset)")
            with open(self.target_path, 'r+b') as f:
                f.seek(start)
                chunk_size = 256 * 1024  # 256KB
                while not self.cancelled:
                    chunk = response.read(chunk_size)
                    if not chunk:
                        break
                    f.write(chunk)
                    with self.lock:
                        self.downloaded += len(chunk)
                        self._report_progress()
    
    def _report_progress(self):
        """Report download progress via callback"""
        if not self.progress_callback or self.total_size <= 0:
            return
        
        elapsed = time.time() - self.start_time
        if elapsed > 0:
            speed = self.downloaded / elapsed
            percent = (self.downloaded / self.total_size) * 100
            remaining = (self.total_size - self.downloaded) / speed if speed > 0 else 0
            
            self.progress_callback(
                percent=percent,
                downloaded=self.downloaded,
                total=self.total_size,
                speed=speed,
                eta=remaining
            )
    
    def download(self) -> bool:
        """Execute the download. Returns True on success."""
        try:
            if not _is_trusted_download_url(self.url):
                raise ValueError(f"Untrusted download URL: {self.url}")

            ctx = _make_ssl_context(verify=True)
            # Get file size
            req = urllib.request.Request(self.url, headers=self.headers, method='HEAD')
            with urllib.request.urlopen(req, timeout=_TIMEOUT, context=ctx) as response:
                status = getattr(response, "status", None)
                if status is not None and status >= 400:
                    return False
                self.total_size = int(response.info().get('Content-Length', 0))
                accept_ranges = response.info().get('Accept-Ranges') == 'bytes'
            
            # Create empty file
            with open(self.target_path, 'wb') as f:
                f.truncate(self.total_size)
            
            self.start_time = time.time()
            
            if accept_ranges and self.total_size > 0 and self.num_threads > 1:
                # Multi-threaded download
                chunk_size = self.total_size // self.num_threads
                with ThreadPoolExecutor(max_workers=self.num_threads) as executor:
                    futures = []
                    for i in range(self.num_threads):
                        start = i * chunk_size
                        end = self.total_size - 1 if i == self.num_threads - 1 else (i + 1) * chunk_size - 1
                        futures.append(executor.submit(self._download_chunk, start, end, True))
                    for future in futures:
                        future.result()
            else:
                # Single-thread fallback
                self._download_chunk(0, self.total_size - 1 if self.total_size > 0 else '', expect_range=False)

            if self.cancelled:
                return False
            if self.total_size > 0 and self.downloaded != self.total_size:
                print(f"Download incomplete: {self.downloaded} / {self.total_size} bytes")
                return False
            return True
        
        except Exception as e:
            print(f"Download error: {e}")
            return False


def extract_update(zip_path: Path, extract_dir: Path) -> bool:
    """Extract the downloaded zip to a temporary directory with Zip-Slip protection."""
    try:
        if extract_dir.exists():
            shutil.rmtree(extract_dir)
        extract_dir.mkdir(parents=True, exist_ok=True)
        extract_root = extract_dir.resolve()

        with zipfile.ZipFile(zip_path, 'r') as zf:
            for info in zf.infolist():
                target = (extract_root / info.filename).resolve()
                if not target.is_relative_to(extract_root):
                    raise ValueError(f"Blocked unsafe archive entry (Zip-Slip): {info.filename}")
            zf.extractall(extract_root)
        
        return True
    except Exception as e:
        print(f"Extract error: {e}")
        if extract_dir.exists():
            shutil.rmtree(extract_dir, ignore_errors=True)
        return False


def _validate_exe_name(exe_name: str) -> str:
    """Validate that exe_name is a simple filename without path separators or shell metacharacters."""
    if (
        not exe_name
        or "/" in exe_name
        or "\\" in exe_name
        or ".." in exe_name
        or _DANGEROUS_BAT_CHARS.search(exe_name)
    ):
        raise ValueError(f"Invalid executable name: {exe_name!r}")
    return exe_name


def generate_update_script(
    app_root: Path,
    update_source: Path,
    exe_name: str,
    staging_dir: Path = None,
) -> Path:
    """
    Generate a bat script in the staging directory that:
    1. Waits for the app to close
    2. Migrates legacy resources/settings.ini -> data/settings.ini if needed
    3. Clean-mirrors _internal/ (deleting obsolete files, preserving _internal/data)
    4. Updates root-level files (e.g. the main exe) without touching user folders
    5. Cleans up staging files and restarts the app

    Paths are read from process environment variables (set by apply_update).
    For standalone execution without dangerous shell characters, safe defaults are included.
    Returns the path to the generated script.
    """
    _validate_exe_name(exe_name)
    staging = Path(staging_dir) if staging_dir is not None else Path(update_source).parent
    staging.mkdir(parents=True, exist_ok=True)
    script_path = staging / "_apply_update.bat"

    def _safe_default_line(var_name: str, val: str) -> str:
        if _DANGEROUS_BAT_CHARS.search(val):
            return f'if not defined {var_name} exit /b 1'
        return f'if not defined {var_name} set "{var_name}={val}"'

    defaults_block = "\n".join([
        _safe_default_line("APP_ROOT", str(app_root)),
        _safe_default_line("STAGING_DIR", str(staging)),
        _safe_default_line("UPDATE_SOURCE", str(update_source)),
        _safe_default_line("EXE_NAME", exe_name),
    ])

    content_check = f'''@echo off
chcp 65001 >nul 2>&1
setlocal ENABLEDELAYEDEXPANSION

{defaults_block}
set "PID_FILE=!STAGING_DIR!\\_update_pid.txt"
set "LOG_FILE=!STAGING_DIR!\\update.log"

echo [%DATE% %TIME%] Starting update > "!LOG_FILE!"

REM --- Wait for the application to close ---
if not exist "!PID_FILE!" goto wait_name_loop
set /p APP_PID=<"!PID_FILE!"
:wait_loop
tasklist /FI "PID eq !APP_PID!" 2>nul | find /i "!APP_PID!" >nul
if not errorlevel 1 (
    timeout /t 1 /nobreak >nul
    goto wait_loop
)
del /f /q "!PID_FILE!" >nul 2>&1
goto wait_done

:wait_name_loop
tasklist /FI "IMAGENAME eq !EXE_NAME!" 2>nul | find /i "!EXE_NAME!" >nul
if not errorlevel 1 (
    timeout /t 1 /nobreak >nul
    goto wait_name_loop
)

:wait_done
timeout /t 1 /nobreak >nul

REM --- Find the content directory ---
set "CONTENT_DIR=!UPDATE_SOURCE!"
set "SUBFOLDER_COUNT=0"
set "LAST_SUBFOLDER="
for /d %%D in ("!UPDATE_SOURCE!\\*") do (
    set /a SUBFOLDER_COUNT+=1
    set "LAST_SUBFOLDER=%%D"
)

set "FILE_COUNT=0"
for %%F in ("!UPDATE_SOURCE!\\*.*") do set /a FILE_COUNT+=1

if !SUBFOLDER_COUNT! EQU 1 if !FILE_COUNT! EQU 0 (
    set "CONTENT_DIR=!LAST_SUBFOLDER!"
)

echo Source: !CONTENT_DIR! >> "!LOG_FILE!"
echo Target: !APP_ROOT! >> "!LOG_FILE!"

REM --- Safety migration of legacy resources/settings.ini before mirroring _internal ---
if not exist "!APP_ROOT!\\_internal\\data\\settings.ini" if exist "!APP_ROOT!\\_internal\\resources\\settings.ini" (
    if not exist "!APP_ROOT!\\_internal\\data" mkdir "!APP_ROOT!\\_internal\\data" >nul 2>&1
    move /y "!APP_ROOT!\\_internal\\resources\\settings.ini" "!APP_ROOT!\\_internal\\data\\settings.ini" >nul 2>&1
)

REM --- Clean-mirror _internal/ while preserving data/ ---
if exist "!CONTENT_DIR!\\_internal" (
    robocopy "!CONTENT_DIR!\\_internal" "!APP_ROOT!\\_internal" /MIR /IS /IT /XD "!APP_ROOT!\\_internal\\data" "!CONTENT_DIR!\\_internal\\data" /NFL /NDL /NJH /NJS /R:3 /W:1 >> "!LOG_FILE!" 2>&1
    if !ERRORLEVEL! GEQ 8 (
        echo [ERROR] robocopy _internal failed with code !ERRORLEVEL! >> "!LOG_FILE!"
        exit /b 1
    )
)

REM --- Update root-level files (exe) without deleting user folders ---
robocopy "!CONTENT_DIR!" "!APP_ROOT!" /LEV:1 /IS /IT /NFL /NDL /NJH /NJS /R:3 /W:1 >> "!LOG_FILE!" 2>&1
if !ERRORLEVEL! GEQ 8 (
    echo [ERROR] robocopy root failed with code !ERRORLEVEL! >> "!LOG_FILE!"
    exit /b 1
)

REM --- Cleanup ---
rmdir /s /q "!UPDATE_SOURCE!" >nul 2>&1
if exist "!STAGING_DIR!\\_update_download.zip" del /f /q "!STAGING_DIR!\\_update_download.zip" >nul 2>&1

REM --- Restart the application ---
start "" "!APP_ROOT!\\!EXE_NAME!"

REM --- Self-delete script and staging dir (%STAGING_DIR% expands before goto ends setlocal) ---
(goto) 2>nul & del /f /q "%~f0" >nul 2>&1 & rmdir /s /q "%STAGING_DIR%" >nul 2>&1
'''

    script_path.write_text(content_check, encoding='utf-8')
    return script_path


def apply_appimage_update(
    appimage_download_path: Path,
    progress_callback=None,
    expected_sha256: str = "",
) -> bool:
    """
    Atomically replace the running AppImage with the downloaded one, chmod +x, and relaunch.
    """
    appimage_env = os.environ.get("APPIMAGE", "")
    if not appimage_env:
        return False
    target_path = Path(appimage_env)
    if not target_path.is_file() or not is_dir_writable(target_path.parent):
        return False
    if not appimage_download_path.is_file():
        return False
    if appimage_download_path.suffix.lower() != ".appimage":
        return False

    if expected_sha256 and not verify_sha256(appimage_download_path, expected_sha256):
        print("AppImage update SHA-256 verification failed")
        return False

    if progress_callback:
        progress_callback(status="preparing")

    tmp_target = target_path.parent / f".{target_path.name}.update.tmp"
    try:
        shutil.copy2(appimage_download_path, tmp_target)
        os.chmod(tmp_target, 0o755)
        os.replace(tmp_target, target_path)
    except Exception as e:
        print(f"Failed to replace AppImage: {e}")
        try:
            if tmp_target.exists():
                tmp_target.unlink()
        except OSError:
            pass
        return False

    if progress_callback:
        progress_callback(status="launching")

    try:
        if appimage_download_path.exists():
            appimage_download_path.unlink()
    except OSError:
        pass

    env = os.environ.copy()
    for var in ("APPIMAGE", "APPDIR", "ARGV0", "OWD"):
        env.pop(var, None)
    if "LD_LIBRARY_PATH" in env:
        parts = [p for p in env["LD_LIBRARY_PATH"].split(":") if p and "/tmp/.mount_" not in p]
        if parts:
            env["LD_LIBRARY_PATH"] = ":".join(parts)
        else:
            env.pop("LD_LIBRARY_PATH", None)

    try:
        subprocess.Popen([str(target_path)], env=env, start_new_session=True)
    except Exception as e:
        print(f"Failed to relaunch updated AppImage: {e}")
        return False

    return True


def apply_update(zip_path: Path, progress_callback=None, expected_sha256: str = "") -> bool:
    """
    Apply a downloaded update:
    On Linux AppImage: atomically replace $APPIMAGE and relaunch.
    On Windows:
    1. Verify SHA-256 checksum (if provided)
    2. Extract zip to data/_update/extracted (with Zip-Slip check)
    3. Generate update bat script in data/_update/
    4. Write PID file for the script to wait on
    5. Launch bat script from %TEMP% with env vars so _internal/ is not locked
    6. Signal the app to close
    """
    if sys.platform.startswith("linux") and os.environ.get("APPIMAGE"):
        return apply_appimage_update(
            zip_path,
            progress_callback=progress_callback,
            expected_sha256=expected_sha256,
        )

    app_root = get_app_root()
    if not can_auto_update(app_root):
        return False

    if expected_sha256 and not verify_sha256(zip_path, expected_sha256):
        print("Update SHA-256 verification failed")
        return False

    staging_dir = get_update_staging_dir()
    update_dir = staging_dir / "extracted"

    if progress_callback:
        progress_callback(status="extracting")

    if not extract_update(zip_path, update_dir):
        return False

    if progress_callback:
        progress_callback(status="preparing")

    if getattr(sys, 'frozen', False):
        exe_name = Path(sys.executable).name
    else:
        exe_name = "SP Audiobook Player.exe"

    pid_file = staging_dir / "_update_pid.txt"
    pid_file.write_text(str(os.getpid()), encoding='utf-8')

    script_path = generate_update_script(app_root, update_dir, exe_name, staging_dir=staging_dir)

    if progress_callback:
        progress_callback(status="launching")

    env = os.environ.copy()
    env["APP_ROOT"] = str(app_root)
    env["STAGING_DIR"] = str(staging_dir)
    env["UPDATE_SOURCE"] = str(update_dir)
    env["EXE_NAME"] = exe_name

    # 0x08000000 is CREATE_NO_WINDOW; run from temp dir so app_root/_internal is not locked
    subprocess.Popen(
        ['cmd', '/c', str(script_path)],
        creationflags=0x08000000,
        cwd=tempfile.gettempdir(),
        env=env,
    )

    return True


def format_size(size_bytes: int) -> str:
    """Format bytes into human readable string"""
    if size_bytes < 1024:
        return f"{size_bytes} B"
    elif size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.1f} KB"
    else:
        return f"{size_bytes / (1024 * 1024):.1f} MB"
