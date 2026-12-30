import os
import sys
import ctypes
import math
import subprocess
import tempfile
from ctypes import c_float, c_int, c_void_p, c_bool
from PyQt6.QtCore import QThread, pyqtSignal

SPEED_SCALE = 20
SPEED_MIN = 10
SPEED_NORMAL = 20
SPEED_MAX = 60


def speed_to_multiplier(position: int) -> float:
    """Convert a speed slider position to a playback multiplier."""
    return position / SPEED_SCALE


def multiplier_to_speed(value: object) -> int:
    """Normalize a stored playback multiplier to the nearest valid position."""
    try:
        multiplier = float(value)
    except (TypeError, ValueError, OverflowError):
        return SPEED_NORMAL
    if not math.isfinite(multiplier):
        return SPEED_NORMAL
    multiplier = max(speed_to_multiplier(SPEED_MIN), min(speed_to_multiplier(SPEED_MAX), multiplier))
    return round(multiplier * SPEED_SCALE)

# BASS constants
BASS_STREAM_DECODE = 0x200000
BASS_STREAM_PRESCAN = 0x20000
BASS_SAMPLE_FLOAT = 0x100
BASS_UNICODE = 0x80000000
BASS_FX_FREESOURCE = 0x10000
BASS_ATTRIB_VOL = 2
BASS_ATTRIB_TEMPO = 0x10000
BASS_ATTRIB_TEMPO_PITCH = 0x10001
BASS_ATTRIB_PAN = 6
BASS_ATTRIB_MIX_MATRIX = 0x1020
BASS_POS_BYTE = 0
BASS_ACTIVE_PLAYING = 1
BASS_ACTIVE_STALLED = 2
BASS_FILEPOS_DOWNLOAD = 1
BASS_FILEPOS_END = 2
BASS_FILEPOS_CONNECTED = 4
BASS_FILEPOS_SIZE = 8
BASS_FILEPOS_BUFFERING = 9
BASS_FX_BFX_PEAKEQ = 0x10004
BASS_FX_BFX_COMPRESSOR2 = 0x10011
BASS_FX_BFX_MIX = 0x10007
BASS_BFX_CHANALL = -1

# BASS constants for network streaming
BASS_CONFIG_NET_BUFFER = 15
BASS_CONFIG_NET_PREBUF = 21
BASS_CONFIG_NET_TIMEOUT = 11

# Plugin flags
BASS_PLUGIN_UNICODE = 0x80000000

# VST flags
BASS_VST_KEEP_CHANS = 1  # Keep original channel count

def load_library(name, global_symbols: bool = False):
    """Load BASS shared library from resources or system path"""
    try:
        kwargs = {}
        if global_symbols and hasattr(ctypes, "RTLD_GLOBAL"):
            kwargs["mode"] = ctypes.RTLD_GLOBAL
        local_path = os.path.join(os.path.dirname(__file__), name)
        if os.path.exists(local_path):
            return ctypes.CDLL(local_path, **kwargs)
        return ctypes.CDLL(name, **kwargs)
    except OSError:
        return None


def _encode_bass_path(path: str) -> tuple[bytes, int]:
    """Encode a file/plugin path for BASS and return (encoded_bytes, unicode_flag)."""
    if sys.platform == "win32":
        return path.encode("utf-16le") + b"\x00\x00", BASS_UNICODE
    return path.encode("utf-8") + b"\x00", 0


# Load libraries
if sys.platform == "win32":
    _BASS_BIN_DIR = "resources/bin"
    bass = load_library("resources/bin/bass.dll")
    bass_fx = load_library("resources/bin/bass_fx.dll")
    bass_vst = load_library("resources/bin/bass_vst.dll")
    rnnoise_bridge = None
else:
    _BASS_BIN_DIR = "resources/bin/linux"
    bass = load_library("resources/bin/linux/libbass.so", global_symbols=True)
    bass_fx = load_library("resources/bin/linux/libbass_fx.so")
    bass_vst = None
    rnnoise_bridge = load_library("resources/bin/linux/libsp_rnnoise_bridge.so")

class BASS_BFX_PEAKEQ(ctypes.Structure):
    _fields_ = [
        ("lBand", c_int),
        ("fBandwidth", c_float),
        ("fQ", c_float),
        ("fCenter", c_float),
        ("fGain", c_float),
        ("lChannel", c_int),
    ]

class BASS_BFX_COMPRESSOR2(ctypes.Structure):
    _fields_ = [
        ("fGain", c_float),
        ("fThreshold", c_float),
        ("fRatio", c_float),
        ("fAttack", c_float),
        ("fRelease", c_float),
        ("lChannel", c_int),
    ]

class BASS_CHANNELINFO(ctypes.Structure):
    _fields_ = [
        ("freq", c_int),
        ("chans", c_int),
        ("flags", c_int),
        ("ctype", c_int),
        ("origres", c_int),
        ("plugin", c_int),
        ("sample", c_int),
        ("filename", c_void_p),
    ]

# DSP callback type
DSPPROC = ctypes.CFUNCTYPE(None, c_int, c_int, c_void_p, c_int, c_void_p)

# Sync callback type
SYNCPROC = ctypes.CFUNCTYPE(None, c_int, c_int, c_int, c_void_p)
BASS_SYNC_END = 2

# Define BASS functions if library is loaded
if bass:
    bass.BASS_Init.argtypes = [c_int, c_int, c_int, c_void_p, c_void_p]
    bass.BASS_Init.restype = c_bool
    bass.BASS_StreamCreateFile.argtypes = [c_bool, c_void_p, ctypes.c_uint64, ctypes.c_uint64, ctypes.c_uint32]
    bass.BASS_StreamCreateFile.restype = c_int
    bass.BASS_ChannelPlay.argtypes = [c_int, c_bool]
    bass.BASS_ChannelPlay.restype = c_bool
    bass.BASS_ChannelPause.argtypes = [c_int]
    bass.BASS_ChannelPause.restype = c_bool
    bass.BASS_ChannelStop.argtypes = [c_int]
    bass.BASS_ChannelStop.restype = c_bool
    bass.BASS_ChannelIsActive.argtypes = [c_int]
    bass.BASS_ChannelIsActive.restype = c_int
    bass.BASS_ChannelSetAttribute.argtypes = [c_int, c_int, c_float]
    bass.BASS_ChannelSetAttribute.restype = c_bool
    bass.BASS_ChannelSetAttributeEx.argtypes = [c_int, c_int, c_void_p, c_int]
    bass.BASS_ChannelSetAttributeEx.restype = c_bool
    bass.BASS_ChannelGetPosition.argtypes = [c_int, c_int]
    bass.BASS_ChannelGetPosition.restype = ctypes.c_uint64
    bass.BASS_ChannelSetPosition.argtypes = [c_int, ctypes.c_uint64, c_int]
    bass.BASS_ChannelSetPosition.restype = c_bool
    bass.BASS_ChannelGetLength.argtypes = [c_int, c_int]
    bass.BASS_ChannelGetLength.restype = ctypes.c_uint64
    bass.BASS_ChannelBytes2Seconds.argtypes = [c_int, ctypes.c_uint64]
    bass.BASS_ChannelBytes2Seconds.restype = ctypes.c_double
    bass.BASS_ChannelSeconds2Bytes.argtypes = [c_int, ctypes.c_double]
    bass.BASS_ChannelSeconds2Bytes.restype = ctypes.c_uint64
    bass.BASS_Free.argtypes = []
    bass.BASS_Free.restype = c_bool
    bass.BASS_StreamFree.argtypes = [c_int]
    bass.BASS_StreamFree.restype = c_bool
    bass.BASS_ChannelSetFX.argtypes = [c_int, c_int, c_int]
    bass.BASS_ChannelSetFX.restype = c_int
    bass.BASS_ChannelRemoveFX.argtypes = [c_int, c_int]
    bass.BASS_ChannelRemoveFX.restype = c_bool
    bass.BASS_FXSetParameters.argtypes = [c_int, c_void_p]
    bass.BASS_FXSetParameters.restype = c_bool
    bass.BASS_PluginLoad.argtypes = [c_void_p, ctypes.c_uint32]
    bass.BASS_PluginLoad.restype = c_int
    bass.BASS_PluginFree.argtypes = [c_int]
    bass.BASS_PluginFree.restype = c_bool
    bass.BASS_ChannelGetData.argtypes = [c_int, c_void_p, c_int]
    bass.BASS_ChannelGetData.restype = c_int
    bass.BASS_ChannelGetInfo.argtypes = [c_int, ctypes.POINTER(BASS_CHANNELINFO)]
    bass.BASS_ChannelGetInfo.restype = c_bool
    bass.BASS_ChannelSetDSP.argtypes = [c_int, DSPPROC, c_void_p, c_int]
    bass.BASS_ChannelSetDSP.restype = c_int
    bass.BASS_ChannelRemoveDSP.argtypes = [c_int, c_int]
    bass.BASS_ChannelRemoveDSP.restype = c_bool
    bass.BASS_ChannelSetSync.argtypes = [c_int, c_int, ctypes.c_uint64, SYNCPROC, c_void_p]
    bass.BASS_ChannelSetSync.restype = c_int
    bass.BASS_SetConfig.argtypes = [c_int, c_int]
    bass.BASS_SetConfig.restype = c_bool
    bass.BASS_StreamCreateURL.argtypes = [c_void_p, c_int, ctypes.c_uint32, c_void_p, c_void_p]
    bass.BASS_StreamCreateURL.restype = c_int
    bass.BASS_StreamGetFilePosition.argtypes = [c_int, c_int]
    bass.BASS_StreamGetFilePosition.restype = ctypes.c_uint64

# BASS constants for FFT
BASS_DATA_FFT2048 = 0x80000003

if bass_fx:
    bass_fx.BASS_FX_TempoCreate.argtypes = [c_int, c_int]
    bass_fx.BASS_FX_TempoCreate.restype = c_int

if bass_vst:
    # BASS_VST_ChannelSetDSP(chan, dllFile, flags, priority) -> vstHandle
    bass_vst.BASS_VST_ChannelSetDSP.argtypes = [c_int, c_void_p, c_int, c_int]
    bass_vst.BASS_VST_ChannelSetDSP.restype = c_int
    # BASS_VST_ChannelRemoveDSP(chan, vstHandle) -> BOOL
    bass_vst.BASS_VST_ChannelRemoveDSP.argtypes = [c_int, c_int]
    bass_vst.BASS_VST_ChannelRemoveDSP.restype = c_bool
    # BASS_VST_SetParam(vstHandle, paramIndex, value) -> BOOL
    bass_vst.BASS_VST_SetParam.argtypes = [c_int, c_int, c_float]
    bass_vst.BASS_VST_SetParam.restype = c_bool

if rnnoise_bridge:
    rnnoise_bridge.sp_rnnoise_create.argtypes = [ctypes.c_char_p, c_int, c_int]
    rnnoise_bridge.sp_rnnoise_create.restype = c_void_p
    rnnoise_bridge.sp_rnnoise_destroy.argtypes = [c_void_p]
    rnnoise_bridge.sp_rnnoise_destroy.restype = None
    rnnoise_bridge.sp_rnnoise_set_params.argtypes = [c_void_p, c_float, c_float, c_float]
    rnnoise_bridge.sp_rnnoise_set_params.restype = None
    rnnoise_bridge.sp_rnnoise_reset.argtypes = [c_void_p]
    rnnoise_bridge.sp_rnnoise_reset.restype = None


def _get_rnnoise_dsp_proc(bridge):
    """Return a BASS DSPPROC callback pointing directly to C sp_rnnoise_dsp_proc."""
    proc = getattr(bridge, "sp_rnnoise_dsp_proc", None)
    if proc is None:
        return None
    if isinstance(proc, ctypes._CFuncPtr):
        addr = ctypes.cast(proc, ctypes.c_void_p).value
        return DSPPROC(addr) if addr else None
    return proc

class StreamLoadThread(QThread):
    """Runs blocking BASS_StreamCreateURL in a background thread to avoid freezing the UI."""
    stream_ready = pyqtSignal(int)   # emits chan0 handle on success
    stream_error = pyqtSignal(str)   # emits url on failure

    def __init__(self, url: str, flags: int, parent=None):
        super().__init__(parent)
        self.url = url
        self.flags = flags

    def run(self):
        try:
            url_bytes = self.url.encode('utf-8') + b'\x00'
            chan0 = bass.BASS_StreamCreateURL(url_bytes, 0, self.flags, None, None)
            if chan0 != 0:
                self.stream_ready.emit(chan0)
            else:
                self.stream_error.emit(self.url)
        except Exception:
            self.stream_error.emit(self.url)


class BassPlayer:
    """Audio player using BASS library with tempo control support"""
    
    def __init__(self):
        """Initialize BASS audio engine"""
        self.chan = 0
        self.chan0 = 0
        self.vol_pos = 100
        self.speed_pos = SPEED_NORMAL
        self._applied_speed_pos = SPEED_NORMAL
        self.initialized = False
        self.has_fx = bass_fx is not None
        self._chan_has_fx = False
        self.current_file = ""
        self.deesser_handle = 0
        self.deesser_enabled = False
        self.compressor_handle = 0
        self.compressor_enabled = False
        self.temp_file = None
        
        # Noise suppression (VST) state
        self.noise_suppression_enabled = False
        self.noise_suppression_handle = 0
        self.vad_threshold = 0.90  # Default 90% (0.0-1.0)
        self.vad_grace_period = 0.0  # Param 1: Grace Period
        self.vad_retroactive_grace = 0.0  # Param 2: Retroactive Grace
        
        # Effect Presets (0=Light, 1=Medium, 2=Strong)
        self.deesser_preset = 1
        self.compressor_preset = 1
        self.has_vst = bass_vst is not None
        self._rnnoise_state = None
        self._rnnoise_dsp_proc_ref = None
        self._rnnoise_ladspa_path = os.path.join(
            os.path.dirname(__file__), "resources/bin/linux/librnnoise_ladspa.so"
        )
        self.has_noise_suppression = self.has_vst or (
            rnnoise_bridge is not None and os.path.exists(self._rnnoise_ladspa_path)
        )
        
        # Pitch state
        self.pitch_enabled = False
        self.pitch_pos = 0.0
        
        # Mono state
        self.mono_enabled = False
        self.mono_dsp_handle = 0
        self._mono_dsp_callback_ref = DSPPROC(self._mono_dsp_callback)
        
        # Volume boost state
        self.volume_boost_enabled = False
        self.volume_boost_level = 4.0  # 400% по умолчанию

        # Stream end sync state
        self.on_stream_end = None
        self._sync_handle = 0
        self._sync_callback_ref = SYNCPROC(self._sync_callback)

        self.is_streaming = False

        # Async URL loading state
        self._stream_load_thread: 'StreamLoadThread | None' = None
        self._orphaned_threads: list = []
        self._load_generation: int = 0
        self._pending_url: str = ''
        self._on_url_ready_cb = None
        self._on_url_error_cb = None

        # Initialize BASS at 48kHz (required for RNNoise VST plugin)
        if bass and bass.BASS_Init(-1, 48000, 0, 0, None):
            self.initialized = True
            
            # Configure network buffer, pre-buffer, and timeout
            bass.BASS_SetConfig(BASS_CONFIG_NET_BUFFER, 5000)   # 5s buffer
            bass.BASS_SetConfig(BASS_CONFIG_NET_PREBUF, 0)      # 0% pre-buffer (return immediately after connection)
            bass.BASS_SetConfig(BASS_CONFIG_NET_TIMEOUT, 10000)  # 10s timeout

            # Plugins (OPUS, AAC/M4B, FLAC, APE) are loaded lazily on demand to speed up startup
            self.plugins = {}
            self._all_plugins_loaded = False

    if sys.platform == "win32":
        _ALL_PLUGINS = ("bassopus.dll", "bass_aac.dll", "bassflac.dll", "bassape.dll")
        _EXT_PLUGIN_MAP = {
            ".opus": "bassopus.dll",
            ".aac": "bass_aac.dll",
            ".m4a": "bass_aac.dll",
            ".m4b": "bass_aac.dll",
            ".mp4": "bass_aac.dll",
            ".flac": "bassflac.dll",
            ".ape": "bassape.dll",
        }
    else:
        _ALL_PLUGINS = ("libbassopus.so", "libbass_aac.so", "libbassflac.so", "libbassape.so")
        _EXT_PLUGIN_MAP = {
            ".opus": "libbassopus.so",
            ".aac": "libbass_aac.so",
            ".m4a": "libbass_aac.so",
            ".m4b": "libbass_aac.so",
            ".mp4": "libbass_aac.so",
            ".flac": "libbassflac.so",
            ".ape": "libbassape.so",
        }

    def _sync_callback(self, handle, channel, data, user):
        """Called by BASS when stream reaches the end"""
        if self.on_stream_end:
            self.on_stream_end()

    def _load_plugin(self, filename: str):
        """Helper to load a BASS plugin"""
        if not self.initialized or filename in self.plugins:
            return
        plugin_path = os.path.join(os.path.dirname(__file__), _BASS_BIN_DIR, filename)
        if os.path.exists(plugin_path):
            path_bytes, unicode_flag = _encode_bass_path(plugin_path)
            hplugin = bass.BASS_PluginLoad(path_bytes, unicode_flag)
            if hplugin:
                self.plugins[filename] = hplugin

    def ensure_plugin_for_file(self, filepath: str):
        """Load the BASS plugin matching the file extension, if any."""
        if not self.initialized or self._all_plugins_loaded:
            return
        ext = os.path.splitext(filepath)[1].lower()
        plugin = self._EXT_PLUGIN_MAP.get(ext)
        if plugin:
            self._load_plugin(plugin)

    def ensure_all_plugins_loaded(self):
        """Ensure all BASS format plugins are loaded."""
        if not self.initialized or self._all_plugins_loaded:
            return
        for plugin in self._ALL_PLUGINS:
            self._load_plugin(plugin)
        self._all_plugins_loaded = True

    def _mono_dsp_callback(self, handle, channel, buffer, length, user):
        """DSP callback to mix stereo to mono in real-time"""
        if not self.mono_enabled:
            return
            
        # Get channel info to check channel count (only mix if stereo)
        # We cache this or assume 2 for efficiency in the callback
        # For now, let's just process if length is multiple of 8 (2 floats)
        num_floats = length // 4
        if num_floats < 2:
            return
            
        ptr = ctypes.cast(buffer, ctypes.POINTER(ctypes.c_float))
        # Simple L+R mixing
        for i in range(0, num_floats - 1, 2):
            mono = (ptr[i] + ptr[i+1]) * 0.5
            ptr[i] = mono
            ptr[i+1] = mono

    def load(self, filepath: str) -> bool:
        """Load an audio file or URL stream into the player"""
        is_url = filepath.startswith(('http://', 'https://'))
        if not self.initialized:
            return False
        if not is_url and not os.path.exists(filepath):
            return False

        if self.chan != 0:
            self._cleanup_noise_suppression(remove_dsp=True)
            bass.BASS_StreamFree(self.chan)
            self.chan = 0
            self.chan0 = 0
            self.deesser_handle = 0
            self.compressor_handle = 0
            self.noise_suppression_handle = 0
            self.mono_dsp_handle = 0
            self._sync_handle = 0

        # Cleanup previous temp file
        if self.temp_file and os.path.exists(self.temp_file):
            try:
                os.remove(self.temp_file)
            except:
                pass
            self.temp_file = None

        self.is_streaming = is_url

        if is_url:
            # URL streams must go through load_url_async() to avoid blocking the UI.
            # Callers that call load() directly with a URL will get False here.
            return False
        else:
            self._invalidate_pending_url_load()
            self.ensure_plugin_for_file(filepath)
            # Try to load file directly
            path_bytes, unicode_flag = _encode_bass_path(filepath)
            flags0 = BASS_STREAM_DECODE | unicode_flag | BASS_SAMPLE_FLOAT
            self.chan0 = bass.BASS_StreamCreateFile(False, path_bytes, 0, 0, flags0)

            # If loading failed with BASS_ERROR_FILEFORM and not all plugins are loaded yet,
            # load remaining plugins and retry before falling back to FFmpeg
            if self.chan0 == 0 and not self._all_plugins_loaded:
                if bass.BASS_ErrorGetCode() == 41:
                    self.ensure_all_plugins_loaded()
                    self.chan0 = bass.BASS_StreamCreateFile(False, path_bytes, 0, 0, flags0)

            # If loading failed, check for BASS_ERROR_FILEFORM (41) and try FFmpeg fallback
            if self.chan0 == 0:
                error_code = bass.BASS_ErrorGetCode()
                if error_code == 41:  # BASS_ERROR_FILEFORM
                    # Check for ffmpeg from config or default
                    from utils import get_config_file, get_ffmpeg_binary, get_user_data_root
                    user_data_root = str(get_user_data_root())
                    config_path = str(get_config_file())
                    configured_ffmpeg = None
                    temp_dir = os.path.join(user_data_root, "data", "temp") # Default
                    
                    if os.path.exists(config_path):
                        import configparser
                        config = configparser.ConfigParser()
                        try:
                            config.read(config_path, encoding='utf-8')
                            if 'Paths' in config:
                                # Read temp_dir
                                if 'temp_dir' in config['Paths']:
                                    configured_temp = config['Paths']['temp_dir']
                                    if not os.path.isabs(configured_temp):
                                        temp_dir = os.path.join(user_data_root, configured_temp)
                                    else:
                                        temp_dir = configured_temp
                                
                                # Read ffmpeg_path
                                if 'ffmpeg_path' in config['Paths']:
                                    configured_ffmpeg = config['Paths']['ffmpeg_path']
                        except Exception:
                            pass

                    ffmpeg_bin = get_ffmpeg_binary("ffmpeg", configured_path=configured_ffmpeg)
                    if ffmpeg_bin is not None:
                        try:
                            os.makedirs(temp_dir, exist_ok=True)
                            
                            # Create temp file path
                            fd, temp_path = tempfile.mkstemp(suffix=".opus", dir=temp_dir)
                            os.close(fd)
                            
                            # Run ffmpeg to transmux
                            subprocess.run([
                                str(ffmpeg_bin),
                                '-y',
                                '-v', 'error',
                                '-i', filepath,
                                '-c:a', 'copy',
                                temp_path
                            ], check=True, startupinfo=self._get_startupinfo())
                            
                            if os.path.exists(temp_path) and os.path.getsize(temp_path) > 0:
                                self.temp_file = temp_path
                                # Try loading the converted file
                                temp_path_bytes, _ = _encode_bass_path(temp_path)
                                self.chan0 = bass.BASS_StreamCreateFile(False, temp_path_bytes, 0, 0, flags0)
                        except Exception as e:
                            print(f"FFmpeg fallback failed: {e}")
                            pass

        if self.chan0 == 0:
            return False

        self._chan_has_fx = False
        self._applied_speed_pos = SPEED_NORMAL
        if self.has_fx:
            flags_fx = BASS_STREAM_PRESCAN | BASS_FX_FREESOURCE | BASS_SAMPLE_FLOAT
            self.chan = bass_fx.BASS_FX_TempoCreate(self.chan0, flags_fx)
            self._chan_has_fx = bool(self.chan)

        if self.chan == 0:
            bass.BASS_StreamFree(self.chan0)
            # Retry with original file if fallback wasn't used, or explicitly with what we have
            target_bytes = path_bytes
            if self.temp_file:
                 target_bytes, _ = _encode_bass_path(self.temp_file)
            self.chan = bass.BASS_StreamCreateFile(False, target_bytes, 0, 0, unicode_flag | BASS_SAMPLE_FLOAT)
            self.chan0 = 0

        if self.chan != 0:
            self.current_file = filepath
            # Setup Mono DSP
            self.mono_dsp_handle = bass.BASS_ChannelSetDSP(self.chan, self._mono_dsp_callback_ref, None, 0)
            
            # Setup End of Stream Sync
            if self.initialized:
                self._sync_handle = bass.BASS_ChannelSetSync(
                    self.chan, BASS_SYNC_END, 0, self._sync_callback_ref, None
                )
                
            self._apply_tempo(self.speed_pos)
            self.apply_attributes()
            return True
        return False

    def _cleanup_orphaned_thread(self, thread):
        """Remove a cancelled StreamLoadThread once it has finished running."""
        if thread in self._orphaned_threads:
            self._orphaned_threads.remove(thread)

    def _invalidate_pending_url_load(self):
        """Invalidate any in-flight async URL load and keep its QThread alive until finished."""
        self._load_generation += 1
        old_thread = self._stream_load_thread
        if old_thread is not None:
            self._stream_load_thread = None
            if old_thread.isRunning():
                self._orphaned_threads.append(old_thread)
                old_thread.finished.connect(
                    lambda t=old_thread: self._cleanup_orphaned_thread(t)
                )

    def load_url_async(self, url: str, on_ready, on_error):
        """Start loading a network URL stream in a background thread.

        on_ready() is called (in the main thread via signal) when the stream is connected.
        on_error() is called if the connection fails.
        """
        # Invalidate any existing load thread safely without blocking/destroying a running QThread
        self._invalidate_pending_url_load()
        generation = self._load_generation

        # Release any existing channel
        if self.chan != 0:
            self._cleanup_noise_suppression(remove_dsp=True)
            bass.BASS_StreamFree(self.chan)
            self.chan = 0
            self.chan0 = 0
            self.deesser_handle = 0
            self.compressor_handle = 0
            self.noise_suppression_handle = 0
            self.mono_dsp_handle = 0
            self._sync_handle = 0

        self._pending_url = url
        self._on_url_ready_cb = on_ready
        self._on_url_error_cb = on_error
        self.is_streaming = True
        self.ensure_all_plugins_loaded()

        flags0 = BASS_STREAM_DECODE | BASS_SAMPLE_FLOAT
        thread = StreamLoadThread(url, flags0)
        thread.stream_ready.connect(lambda chan0, g=generation: self._finish_url_load(chan0, g))
        thread.stream_error.connect(lambda u, g=generation: self._on_url_load_failed(u, g))
        self._stream_load_thread = thread
        thread.start()

    def _finish_url_load(self, chan0: int, generation: int = None):
        """Called in the main thread when background URL connection succeeds."""
        if generation is not None and generation != self._load_generation:
            if chan0:
                bass.BASS_StreamFree(chan0)
            return

        self.chan0 = chan0

        self._chan_has_fx = False
        self._applied_speed_pos = SPEED_NORMAL
        if self.has_fx:
            flags_fx = BASS_STREAM_PRESCAN | BASS_FX_FREESOURCE | BASS_SAMPLE_FLOAT
            self.chan = bass_fx.BASS_FX_TempoCreate(self.chan0, flags_fx)
            self._chan_has_fx = bool(self.chan)

        if self.chan == 0:
            # FX creation failed — use the raw stream directly
            bass.BASS_StreamFree(self.chan0)
            url_bytes = self._pending_url.encode('utf-8') + b'\x00'
            self.chan = bass.BASS_StreamCreateURL(url_bytes, 0, BASS_SAMPLE_FLOAT, None, None)
            self.chan0 = 0

        if self.chan != 0:
            self.current_file = self._pending_url
            self.mono_dsp_handle = bass.BASS_ChannelSetDSP(self.chan, self._mono_dsp_callback_ref, None, 0)
            if self.initialized:
                self._sync_handle = bass.BASS_ChannelSetSync(
                    self.chan, BASS_SYNC_END, 0, self._sync_callback_ref, None
                )
            self._apply_tempo(self.speed_pos)
            self.apply_attributes()
            if self._on_url_ready_cb:
                self._on_url_ready_cb()
        else:
            self.is_streaming = False
            if self._on_url_error_cb:
                self._on_url_error_cb()

    def _on_url_load_failed(self, url: str, generation: int = None):
        """Called in the main thread when background URL connection fails."""
        if generation is not None and generation != self._load_generation:
            return
        self.is_streaming = False
        if self._on_url_error_cb:
            self._on_url_error_cb()

    def _get_startupinfo(self):
        """Get startupinfo to hide console window on Windows"""
        if os.name == 'nt':
            startupinfo = subprocess.STARTUPINFO()
            startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            return startupinfo
        return None

    def play(self):
        """Resume or start playback"""
        if self.chan != 0:
            self.apply_attributes()
            bass.BASS_ChannelPlay(self.chan, False)

    def pause(self):
        """Pause playback"""
        if self.chan != 0:
            bass.BASS_ChannelPause(self.chan)

    def stop(self):
        """Stop playback"""
        if self.chan != 0:
            bass.BASS_ChannelStop(self.chan)

    def unload(self):
        """Stop playback and free the current stream and temporary files"""
        self._invalidate_pending_url_load()
        if self.chan != 0:
            # Remove noise suppression DSP before freeing stream
            self._cleanup_noise_suppression(remove_dsp=True)

            self._sync_handle = 0

            bass.BASS_StreamFree(self.chan)
            self.chan = 0
            self.chan0 = 0
            self.current_file = ""
            self.deesser_handle = 0
            self.compressor_handle = 0
            self.mono_dsp_handle = 0

        if self.temp_file and os.path.exists(self.temp_file):
            try:
                os.remove(self.temp_file)
            except:
                pass
            self.temp_file = None


    def is_playing(self) -> bool:
        """Check if currently playing"""
        return self.chan != 0 and bass.BASS_ChannelIsActive(self.chan) == BASS_ACTIVE_PLAYING

    def get_stream_info(self) -> dict:
        """Get network streaming information (download progress, total size, stalled status)"""
        info = {
            "is_streaming": getattr(self, "is_streaming", False),
            "connected": False,
            "downloaded": 0,
            "total_size": 0,
            "is_stalled": False,
            "buffering_percent": -1
        }
        
        if not info["is_streaming"] or self.chan == 0:
            return info

        handle = self.chan0 if self.chan0 != 0 else self.chan
        if handle == 0:
            return info

        try:
            connected_val = bass.BASS_StreamGetFilePosition(handle, BASS_FILEPOS_CONNECTED)
            info["connected"] = (connected_val == 1)
        except:
            pass

        try:
            downloaded_val = bass.BASS_StreamGetFilePosition(handle, BASS_FILEPOS_DOWNLOAD)
            if downloaded_val != 18446744073709551615:  # -1 as uint64
                info["downloaded"] = downloaded_val
        except:
            pass

        try:
            size_val = bass.BASS_StreamGetFilePosition(handle, BASS_FILEPOS_SIZE)
            if size_val != 18446744073709551615 and size_val > 0:
                info["total_size"] = size_val
        except:
            pass

        try:
            buff_val = bass.BASS_StreamGetFilePosition(handle, BASS_FILEPOS_BUFFERING)
            if buff_val != 18446744073709551615:
                # BASS_FILEPOS_BUFFERING returns percentage of buffering remaining (0-100)
                info["buffering_percent"] = max(0, min(100, 100 - int(buff_val)))
        except:
            pass

        try:
            active_status = bass.BASS_ChannelIsActive(self.chan)
            info["is_stalled"] = (active_status == BASS_ACTIVE_STALLED)
        except:
            pass

        return info

    def get_position(self) -> float:
        """Get current playback position in seconds"""
        if self.chan != 0:
            pos_bytes = bass.BASS_ChannelGetPosition(self.chan, BASS_POS_BYTE)
            return bass.BASS_ChannelBytes2Seconds(self.chan, pos_bytes)
        return 0.0

    def set_position(self, seconds: float) -> bool:
        """Set playback position in seconds"""
        if self.chan != 0:
            pos_bytes = bass.BASS_ChannelSeconds2Bytes(self.chan, max(0.0, seconds))
            len_bytes = bass.BASS_ChannelGetLength(self.chan, BASS_POS_BYTE)
            if 0 < len_bytes < 0xFFFFFFFFFFFFFFFF and pos_bytes >= len_bytes:
                pos_bytes = max(0, len_bytes - 1)
            ok = bool(bass.BASS_ChannelSetPosition(self.chan, pos_bytes, BASS_POS_BYTE))
            if ok and getattr(self, "_rnnoise_state", None) and rnnoise_bridge is not None:
                rnnoise_bridge.sp_rnnoise_reset(self._rnnoise_state)
            return ok
        return False

    def get_duration(self) -> float:
        """Get total duration of loaded file in seconds"""
        if self.chan != 0:
            len_bytes = bass.BASS_ChannelGetLength(self.chan, BASS_POS_BYTE)
            return bass.BASS_ChannelBytes2Seconds(self.chan, len_bytes)
        return 0.0

    def is_seekable(self) -> bool:
        """Return True if the current stream supports seeking (has a known finite length).
        
        Live / unbounded network streams return 0xFFFFFFFFFFFFFFFF from
        BASS_ChannelGetLength, which means seeking is not supported.
        """
        if self.chan == 0:
            return False
        len_bytes = bass.BASS_ChannelGetLength(self.chan, BASS_POS_BYTE)
        # BASS returns max uint64 (0xFFFFFFFFFFFFFFFF) for streams with no known length
        return len_bytes not in (0, 18446744073709551615)


    def get_spectrum(self):
        """Get FFT data for visualization (returns 1024 floats)"""
        if self.chan == 0:
            return None
        
        # Buffer for 1024 floats (FFT2048 returns 1024 values)
        fft_data = (c_float * 1024)()
        if bass.BASS_ChannelGetData(self.chan, fft_data, BASS_DATA_FFT2048) != -1:
            return list(fft_data)
        return None

    def set_volume(self, value: int):
        """Set volume (0-100)"""
        self.vol_pos = max(0, min(100, value))
        self.apply_attributes()

    @property
    def speed(self) -> float:
        """Preferred playback multiplier, including when FX is unavailable."""
        return speed_to_multiplier(self.speed_pos)

    @property
    def speed_available(self) -> bool:
        """Allow a deferred selection before a stream is loaded."""
        return not self.chan or self._chan_has_fx

    @property
    def effective_speed(self) -> float:
        """Multiplier actually applied to the current audio stream."""
        if not self.chan:
            return self.speed
        if not self.speed_available:
            return 1.0
        return speed_to_multiplier(self._applied_speed_pos)

    def _apply_tempo(self, position: int) -> bool:
        if not self.chan or not self.speed_available:
            return False
        tempo_percent = (position - SPEED_NORMAL) * (100 / SPEED_SCALE)
        if not bass.BASS_ChannelSetAttribute(self.chan, BASS_ATTRIB_TEMPO, c_float(tempo_percent)):
            print(f"BASS failed to set playback tempo to {tempo_percent}%: {bass.BASS_ErrorGetCode()}")
            return False
        self._applied_speed_pos = position
        return True

    def set_speed(self, value: int) -> bool:
        """Set playback speed and report whether the selection was accepted."""
        position = max(SPEED_MIN, min(SPEED_MAX, int(value)))
        if self.chan and not self._apply_tempo(position):
            return False
        self.speed_pos = position
        return True

    def set_pitch(self, semitones: float):
        """Set pitch in semitones (e.g. -12 to +12)"""
        self.pitch_pos = semitones
        self.apply_attributes()

    def set_pitch_enabled(self, enabled: bool):
        """Enable/Disable pitch shifting"""
        self.pitch_enabled = enabled
        self.apply_attributes()

    def set_mono_enabled(self, enabled: bool):
        """Enable/Disable mono output (mix L+R to both channels)"""
        self.mono_enabled = enabled
        self.apply_mono()

    def apply_mono(self):
        """Apply or remove mono mixing (legacy matrix approach removed in favor of DSP)"""
        # The actual work is done in _mono_dsp_callback when self.mono_enabled is True
        pass

    def set_volume_boost(self, enabled: bool):
        """Enable/Disable volume boost above 100%"""
        self.volume_boost_enabled = enabled
        self.apply_attributes()

    def set_volume_boost_level(self, level: float):
        """Set volume boost level (2.0-4.0 where 4.0 = 400%)"""
        self.volume_boost_level = max(2.0, min(4.0, level))
        self.apply_attributes()

    def _cleanup_noise_suppression(self, remove_dsp: bool = True):
        """Remove active noise suppression DSP and free Linux RNNoise state in safe order."""
        if remove_dsp and self.chan != 0 and self.noise_suppression_handle != 0:
            if self.has_vst and bass_vst is not None:
                bass_vst.BASS_VST_ChannelRemoveDSP(self.chan, self.noise_suppression_handle)
            elif rnnoise_bridge is not None and bass is not None:
                bass.BASS_ChannelRemoveDSP(self.chan, self.noise_suppression_handle)
        self.noise_suppression_handle = 0
        if getattr(self, "_rnnoise_state", None):
            if rnnoise_bridge is not None:
                rnnoise_bridge.sp_rnnoise_destroy(self._rnnoise_state)
            self._rnnoise_state = None
        self._rnnoise_dsp_proc_ref = None

    def _sync_linux_rnnoise_params(self):
        """Push current VAD parameters to the active Linux RNNoise bridge state."""
        state = getattr(self, "_rnnoise_state", None)
        if state and rnnoise_bridge is not None:
            rnnoise_bridge.sp_rnnoise_set_params(
                state,
                self.vad_threshold,
                self.vad_grace_period,
                self.vad_retroactive_grace,
            )

    def set_noise_suppression(self, enabled: bool):
        """Toggle noise suppression (RNNoise VST on Windows, LADSPA bridge on Linux)"""
        self.noise_suppression_enabled = enabled
        self.apply_noise_suppression()

    def set_vad_threshold(self, value: float):
        """Set VAD threshold (0.0-1.0) for noise suppression sensitivity"""
        self.vad_threshold = max(0.0, min(1.0, value))
        if self.noise_suppression_handle != 0 and self.has_vst:
            bass_vst.BASS_VST_SetParam(self.noise_suppression_handle, 0, self.vad_threshold)
        else:
            self._sync_linux_rnnoise_params()

    def set_vad_grace_period(self, value: float):
        """Set VAD Grace Period (0.0-1.0) - delay before silence"""
        self.vad_grace_period = max(0.0, min(1.0, value))
        if self.noise_suppression_handle != 0 and self.has_vst:
            bass_vst.BASS_VST_SetParam(self.noise_suppression_handle, 1, self.vad_grace_period)
        else:
            self._sync_linux_rnnoise_params()

    def set_retroactive_grace(self, value: float):
        """Set Retroactive Grace Period (0.0-1.0) - pre-recording buffer (latency!)"""
        self.vad_retroactive_grace = max(0.0, min(1.0, value))
        if self.noise_suppression_handle != 0 and self.has_vst:
            bass_vst.BASS_VST_SetParam(self.noise_suppression_handle, 2, self.vad_retroactive_grace)
        else:
            self._sync_linux_rnnoise_params()

    def apply_noise_suppression(self):
        """Apply or remove the noise suppression effect on the current channel"""
        if self.chan == 0 or not self.initialized:
            return
        if not self.has_vst and rnnoise_bridge is None:
            return

        # Remove existing DSP and free any previous Linux state before re-applying
        self._cleanup_noise_suppression(remove_dsp=True)

        if not self.noise_suppression_enabled:
            return

        if self.has_vst:
            vst_path = os.path.join(
                os.path.dirname(__file__), "resources/bin/rnnoise_stereo.dll"
            )
            if os.path.exists(vst_path):
                # Encode path as UTF-16LE for BASS_UNICODE
                path_bytes = vst_path.encode("utf-16le") + b"\x00\x00"
                # Priority -1 = process FIRST (before other effects)
                self.noise_suppression_handle = bass_vst.BASS_VST_ChannelSetDSP(
                    self.chan, path_bytes, BASS_UNICODE | BASS_VST_KEEP_CHANS, -1
                )

                if self.noise_suppression_handle != 0:
                    # Configure plugin parameters using stored threshold
                    bass_vst.BASS_VST_SetParam(self.noise_suppression_handle, 0, self.vad_threshold)
                    bass_vst.BASS_VST_SetParam(self.noise_suppression_handle, 1, self.vad_grace_period)
                    bass_vst.BASS_VST_SetParam(self.noise_suppression_handle, 2, self.vad_retroactive_grace)
            return

        ladspa_path = getattr(
            self,
            "_rnnoise_ladspa_path",
            os.path.join(os.path.dirname(__file__), "resources/bin/linux/librnnoise_ladspa.so"),
        )
        if not os.path.exists(ladspa_path):
            return

        info = BASS_CHANNELINFO()
        if not bass.BASS_ChannelGetInfo(self.chan, ctypes.byref(info)):
            return
        if info.freq <= 0 or info.chans <= 0:
            return

        state = rnnoise_bridge.sp_rnnoise_create(
            ladspa_path.encode("utf-8"), info.freq, info.chans
        )
        if not state:
            return

        rnnoise_bridge.sp_rnnoise_set_params(
            state,
            self.vad_threshold,
            self.vad_grace_period,
            self.vad_retroactive_grace,
        )
        dsp_proc = _get_rnnoise_dsp_proc(rnnoise_bridge)
        if dsp_proc is None:
            rnnoise_bridge.sp_rnnoise_destroy(state)
            return

        handle = bass.BASS_ChannelSetDSP(self.chan, dsp_proc, state, -1)
        if handle != 0:
            self._rnnoise_state = state
            self._rnnoise_dsp_proc_ref = dsp_proc
            self.noise_suppression_handle = handle
        else:
            rnnoise_bridge.sp_rnnoise_destroy(state)

    def set_deesser_preset(self, preset: int):
        """Set DeEsser Preset (0=Light, 1=Medium, 2=Strong)"""
        self.deesser_preset = max(0, min(2, preset))
        if self.deesser_enabled and self.deesser_handle:
            self.apply_deesser()

    def set_compressor_preset(self, preset: int):
        """Set Compressor Preset (0=Light, 1=Medium, 2=Strong)"""
        self.compressor_preset = max(0, min(2, preset))
        if self.compressor_enabled and self.compressor_handle:
            self.apply_compressor()

    def set_deesser(self, enabled: bool):
        """Toggle DeEsser (parametric EQ filter at 6kHz)"""
        self.deesser_enabled = enabled
        self.apply_deesser()

    def apply_deesser(self):
        """Apply or remove the DeEsser effect on the current channel"""
        if self.chan == 0 or not self.initialized:
            return

        # Remove existing effect if any
        if self.deesser_handle != 0:
            bass.BASS_ChannelRemoveFX(self.chan, self.deesser_handle)
            self.deesser_handle = 0

        if self.deesser_enabled:
            # Set BASS_FX Peaking EQ at 6000Hz
            # Using BASS_FX_BFX_PEAKEQ instead of DX8 to avoid constant conflicts
            self.deesser_handle = bass.BASS_ChannelSetFX(self.chan, BASS_FX_BFX_PEAKEQ, 0)
            if self.deesser_handle != 0:
                # Presets: Light(0), Medium(1), Strong(2)
                defaults = {
                    0: (3.0, -3.0),   # Light: Bandwidth 3.0, Gain -3dB
                    1: (4.5, -6.0),   # Medium: Bandwidth 4.5, Gain -6dB
                    2: (6.0, -12.0)   # Strong: Bandwidth 6.0, Gain -12dB
                }
                bw, gain = defaults.get(self.deesser_preset, (4.5, -6.0))
                
                # lBand=0, fBandwidth=bw, fQ=0, fCenter=6000.0, fGain=gain, lChannel=BASS_BFX_CHANALL
                params = BASS_BFX_PEAKEQ(0, bw, 0.0, 6000.0, gain, BASS_BFX_CHANALL)
                bass.BASS_FXSetParameters(self.deesser_handle, ctypes.byref(params))

    def set_compressor(self, enabled: bool):
        """Toggle Compressor (DX8 Compressor filter)"""
        self.compressor_enabled = enabled
        self.apply_compressor()

    def apply_compressor(self):
        """Apply or remove the Compressor effect on the current channel"""
        if self.chan == 0 or not self.initialized:
            return

        # Remove existing effect if any
        if self.compressor_handle != 0:
            bass.BASS_ChannelRemoveFX(self.chan, self.compressor_handle)
            self.compressor_handle = 0

        if self.compressor_enabled:
            # Set BASS_FX Compressor 2 (Hard Preset)
            # Using BASS_FX_BFX_COMPRESSOR2 ($10011) to avoid echo issue
            self.compressor_handle = bass.BASS_ChannelSetFX(self.chan, BASS_FX_BFX_COMPRESSOR2, 0)
            if self.compressor_handle != 0:
                # Presets: Light(0), Medium(1), Strong(2) (Ratio, Threshold, Gain)
                defaults = {
                    0: (2.0, -15.0, 4.0),  # Light
                    1: (4.0, -20.0, 7.0),  # Medium
                    2: (8.0, -28.0, 12.0)  # Strong
                }
                ratio, thresh, gain = defaults.get(self.compressor_preset, (4.0, -20.0, 7.0))
                
                # fGain, fThreshold, fRatio, fAttack=10.0, fRelease=300.0, lChannel=CHANALL
                params = BASS_BFX_COMPRESSOR2(gain, thresh, ratio, 10.0, 300.0, BASS_BFX_CHANALL)
                bass.BASS_FXSetParameters(self.compressor_handle, ctypes.byref(params))

    def apply_attributes(self):
        """Apply volume and tempo attributes to the channel"""
        if self.chan == 0:
            return
        
        # Apply volume with boost multiplier if enabled
        effective_volume = self.vol_pos / 100.0
        if self.volume_boost_enabled:
            effective_volume *= self.volume_boost_level
        bass.BASS_ChannelSetAttribute(self.chan, BASS_ATTRIB_VOL, c_float(effective_volume))
        
        if self.speed_available:
            pitch_val = self.pitch_pos if self.pitch_enabled else 0.0
            bass.BASS_ChannelSetAttribute(self.chan, BASS_ATTRIB_TEMPO_PITCH, c_float(pitch_val))
        # Always reapply effects when attributes are reapplied (e.g. on new track)
        self.apply_noise_suppression()  # First in chain (priority -1)
        self.apply_deesser()
        self.apply_compressor()
        self.apply_mono()

    def rewind(self, seconds: float):
        """Rewind or fast forward by specified seconds"""
        if self.chan != 0:
            new_pos = max(0, min(self.get_duration(), self.get_position() + seconds))
            self.set_position(new_pos)

    def free(self):
        """Free BASS resources"""
        self._load_generation += 1
        any_network_thread_running = False
        if hasattr(self, '_stream_load_thread') and self._stream_load_thread:
            t = self._stream_load_thread
            self._stream_load_thread = None
            try:
                if t.isRunning():
                    t.quit()
                    if not t.wait(200) and t.isRunning():
                        any_network_thread_running = True
                        if hasattr(self, '_orphaned_threads'):
                            self._orphaned_threads.append(t)
                            t.finished.connect(lambda th=t: self._cleanup_orphaned_thread(th))
            except Exception:
                pass

        if hasattr(self, '_orphaned_threads'):
            remaining = []
            for t in list(self._orphaned_threads):
                try:
                    if t.isRunning():
                        t.wait(200)
                        if t.isRunning():
                            any_network_thread_running = True
                            remaining.append(t)
                except Exception:
                    pass
            self._orphaned_threads[:] = remaining

        if self.chan != 0:
            self._cleanup_noise_suppression(remove_dsp=True)
            bass.BASS_StreamFree(self.chan)
            self.chan = 0
        else:
            self._cleanup_noise_suppression(remove_dsp=False)
            
        if self.initialized and not any_network_thread_running:
            # Free plugins
            if hasattr(self, 'plugins'):
                for hplugin in self.plugins.values():
                    bass.BASS_PluginFree(hplugin)
                self.plugins.clear()
            
            # Legacy cleanup
            if hasattr(self, 'opus_plugin') and self.opus_plugin:
                 bass.BASS_PluginFree(self.opus_plugin)
                 
            bass.BASS_Free()
            self.initialized = False

        # Cleanup temporary file if it exists
        if hasattr(self, 'temp_file') and self.temp_file and os.path.exists(self.temp_file):
            try:
                os.remove(self.temp_file)
            except:
                pass
            self.temp_file = None

