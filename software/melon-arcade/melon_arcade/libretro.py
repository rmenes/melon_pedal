"""A small libretro front-end (ctypes): loads a core (.so), runs a game, and hands out its picture,
sound and save data. No RetroArch needed: the Debian packages libretro-nestopia, libretro-snes9x and
libretro-genesisplusgx are enough.

The front-end owns nothing else: picture -> on_video(rgb565 big-endian numpy array, w, h),
sound -> on_audio(int16 stereo numpy array, rate), buttons <- input_bits() (RetroPad bits),
sticks <- analog(stick, axis) (-32768..32767; only cores loaded with an analog `device` ask for them).
"""
import ctypes as C
import os

import numpy as np

# --- libretro.h ------------------------------------------------------------------------------------------
API_VERSION = 1
DEVICE_JOYPAD = 1
DEVICE_ANALOG = 5
ID_MASK = 256                                     # RETRO_DEVICE_ID_JOYPAD_MASK (with input bitmasks)
MEMORY_SAVE_RAM = 0
PIXEL_0RGB1555, PIXEL_XRGB8888, PIXEL_RGB565 = 0, 1, 2
EXPERIMENTAL = 0x10000
# RetroPad buttons
B, Y, SELECT, START, UP, DOWN, LEFT, RIGHT, A, X, L, R, L2, R2, L3, R3 = range(16)

ENV_SET_ROTATION, ENV_GET_OVERSCAN, ENV_GET_CAN_DUPE = 1, 2, 3
ENV_SHUTDOWN = 7
ENV_SET_PERFORMANCE_LEVEL, ENV_GET_SYSTEM_DIRECTORY, ENV_SET_PIXEL_FORMAT = 8, 9, 10
ENV_SET_INPUT_DESCRIPTORS, ENV_GET_VARIABLE, ENV_SET_VARIABLES, ENV_GET_VARIABLE_UPDATE = 11, 15, 16, 17
ENV_GET_SAVE_DIRECTORY, ENV_SET_CONTROLLER_INFO, ENV_SET_MEMORY_MAPS, ENV_SET_GEOMETRY = 31, 35, 36, 37
ENV_GET_LOG_INTERFACE = 27
ENV_GET_LANGUAGE, ENV_SET_SERIALIZATION_QUIRKS, ENV_GET_AUDIO_VIDEO_ENABLE = 39, 44, 47
ENV_GET_INPUT_BITMASKS, ENV_GET_CORE_OPTIONS_VERSION = 51, 52

environment_t = C.CFUNCTYPE(C.c_bool, C.c_uint, C.c_void_p)
video_refresh_t = C.CFUNCTYPE(None, C.c_void_p, C.c_uint, C.c_uint, C.c_size_t)
audio_sample_t = C.CFUNCTYPE(None, C.c_int16, C.c_int16)
audio_sample_batch_t = C.CFUNCTYPE(C.c_size_t, C.POINTER(C.c_int16), C.c_size_t)
log_t = C.CFUNCTYPE(None, C.c_int, C.c_char_p)       # printf style: the arguments after the format are ignored
input_poll_t = C.CFUNCTYPE(None)
input_state_t = C.CFUNCTYPE(C.c_int16, C.c_uint, C.c_uint, C.c_uint, C.c_uint)


class SystemInfo(C.Structure):
    _fields_ = [("library_name", C.c_char_p), ("library_version", C.c_char_p), ("valid_extensions", C.c_char_p),
                ("need_fullpath", C.c_bool), ("block_extract", C.c_bool)]


class Geometry(C.Structure):
    _fields_ = [("base_width", C.c_uint), ("base_height", C.c_uint), ("max_width", C.c_uint),
                ("max_height", C.c_uint), ("aspect_ratio", C.c_float)]


class Timing(C.Structure):
    _fields_ = [("fps", C.c_double), ("sample_rate", C.c_double)]


class AvInfo(C.Structure):
    _fields_ = [("geometry", Geometry), ("timing", Timing)]


class GameInfo(C.Structure):
    _fields_ = [("path", C.c_char_p), ("data", C.c_void_p), ("size", C.c_size_t), ("meta", C.c_char_p)]


class Variable(C.Structure):
    _fields_ = [("key", C.c_char_p), ("value", C.c_char_p)]


class CoreError(Exception):
    pass


class Core:
    """One loaded core and (after load()) one game."""

    def __init__(self, path, system_dir, save_dir, options=None, on_video=None, on_audio=None, input_bits=None,
                 analog=None, device=None):
        if not os.path.exists(path):
            raise CoreError(f"core not installed: {path}")
        self.path = path
        self.lib = C.CDLL(path)
        self.on_video = on_video or (lambda frame, w, h: None)
        self.on_audio = on_audio or (lambda samples, rate: None)
        self.input_bits = input_bits or (lambda: 0)
        self.analog = analog or (lambda stick, axis: 0)
        self.device = device                      # controller type the core should use on port 1 (None: its default)
        self.done = False                         # the game asked to quit (its own menu)
        self.pixel_format = PIXEL_0RGB1555
        self.options = dict(options or {})        # key -> value we want
        self.defaults = {}                        # key -> the core's default (first choice)
        self._keep = {}                           # bytes handed to the core: keep them alive
        self._sysdir = os.fsencode(system_dir)
        self._savedir = os.fsencode(save_dir)
        self.av = AvInfo()
        self.loaded = False
        self.sample_rate = 0.0
        self._cbs = [environment_t(self._env), video_refresh_t(self._video), audio_sample_t(self._sample),
                     audio_sample_batch_t(self._batch), input_poll_t(lambda: None), input_state_t(self._input), log_t(lambda level, fmt: None)]
        L = self.lib
        if L.retro_api_version() != API_VERSION:
            raise CoreError("libretro API version mismatch")
        L.retro_set_environment(self._cbs[0])
        L.retro_set_video_refresh(self._cbs[1])
        L.retro_set_audio_sample(self._cbs[2])
        L.retro_set_audio_sample_batch(self._cbs[3])
        L.retro_set_input_poll(self._cbs[4])
        L.retro_set_input_state(self._cbs[5])
        L.retro_init()
        self.info = SystemInfo()
        L.retro_get_system_info(C.byref(self.info))
        L.retro_serialize_size.restype = C.c_size_t
        L.retro_get_memory_size.restype = C.c_size_t
        L.retro_get_memory_data.restype = C.c_void_p
        L.retro_load_game.restype = C.c_bool
        L.retro_unserialize.restype = C.c_bool
        L.retro_serialize.restype = C.c_bool
        self._sample_buf = []

    @property
    def name(self):
        return (self.info.library_name or b"").decode(errors="replace")

    # ---------------------------------------------------------------- game
    def load(self, rom_path, data=None):
        """Load a game: from memory (data) when the core allows it, else by path."""
        if self.info.need_fullpath or data is None:
            gi = GameInfo(os.fsencode(rom_path), None, 0, None)
        else:
            buf = C.create_string_buffer(data, len(data))
            self._keep["rom"] = buf
            gi = GameInfo(os.fsencode(rom_path), C.cast(buf, C.c_void_p), len(data), None)
        if not self.lib.retro_load_game(C.byref(gi)):
            raise CoreError("the core could not load this game")
        self.loaded = True
        if self.device is not None:
            self.lib.retro_set_controller_port_device(0, self.device)
        self.lib.retro_get_system_av_info(C.byref(self.av))
        self.sample_rate = float(self.av.timing.sample_rate) or 48000.0

    @property
    def fps(self):
        return float(self.av.timing.fps) or 60.0

    def run(self):
        """One frame."""
        self.lib.retro_run()
        if self._sample_buf:                      # cores that send samples one by one
            self.on_audio(np.array(self._sample_buf, dtype=np.int16).reshape(-1, 2), self.sample_rate)
            self._sample_buf = []

    def reset(self):
        self.lib.retro_reset()

    def save_state(self):
        n = self.lib.retro_serialize_size()
        if not n:
            return None
        buf = C.create_string_buffer(n)
        return buf.raw if self.lib.retro_serialize(buf, n) else None

    def load_state(self, data):
        buf = C.create_string_buffer(data, len(data))
        return bool(self.lib.retro_unserialize(buf, len(data)))

    def sram(self):
        n = self.lib.retro_get_memory_size(MEMORY_SAVE_RAM)
        p = self.lib.retro_get_memory_data(MEMORY_SAVE_RAM)
        return C.string_at(p, n) if n and p else None

    def set_sram(self, data):
        n = self.lib.retro_get_memory_size(MEMORY_SAVE_RAM)
        p = self.lib.retro_get_memory_data(MEMORY_SAVE_RAM)
        if n and p and data:
            C.memmove(p, data, min(n, len(data)))

    def close(self):
        if self.loaded:
            self.lib.retro_unload_game()
            self.loaded = False
        self.lib.retro_deinit()
        try:                                      # unload the library: the next game starts from a clean core
            import _ctypes
            _ctypes.dlclose(self.lib._handle)
        except Exception:
            pass

    # ---------------------------------------------------------------- callbacks from the core
    def _env(self, cmd, data):
        try:
            return self._environment(cmd & ~EXPERIMENTAL, data)
        except Exception as e:                    # never let an exception reach C
            print(f"! environment {cmd}: {e!r}", flush=True)
            return False

    def _environment(self, cmd, data):
        if cmd == ENV_SHUTDOWN:
            self.done = True
        elif cmd == ENV_GET_CAN_DUPE:
            C.cast(data, C.POINTER(C.c_bool))[0] = True
        elif cmd == ENV_GET_OVERSCAN:
            C.cast(data, C.POINTER(C.c_bool))[0] = False
        elif cmd == ENV_SET_PIXEL_FORMAT:
            fmt = C.cast(data, C.POINTER(C.c_int))[0]
            if fmt not in (PIXEL_0RGB1555, PIXEL_XRGB8888, PIXEL_RGB565):
                return False
            self.pixel_format = fmt
        elif cmd in (ENV_GET_SYSTEM_DIRECTORY, ENV_GET_SAVE_DIRECTORY):
            C.cast(data, C.POINTER(C.c_char_p))[0] = self._sysdir if cmd == ENV_GET_SYSTEM_DIRECTORY else self._savedir
        elif cmd == ENV_SET_VARIABLES:
            arr = C.cast(data, C.POINTER(Variable))
            i = 0
            while arr[i].key:
                key = arr[i].key.decode()
                desc = (arr[i].value or b"").decode(errors="replace")
                choices = desc.split(";", 1)[-1].strip().split("|")
                self.defaults[key] = choices[0] if choices else ""
                i += 1
        elif cmd == ENV_GET_VARIABLE:
            var = C.cast(data, C.POINTER(Variable))[0]
            key = (var.key or b"").decode()
            value = self.options.get(key, self.defaults.get(key))
            if value is None:
                return False
            b = self._keep.setdefault(("var", key, value), value.encode())
            C.cast(data, C.POINTER(Variable))[0].value = b
        elif cmd == ENV_GET_VARIABLE_UPDATE:
            C.cast(data, C.POINTER(C.c_bool))[0] = False
        elif cmd == ENV_GET_LOG_INTERFACE:        # PrBoom logs without checking that there is a log
            C.cast(data, C.POINTER(log_t))[0] = self._cbs[6]
        elif cmd == ENV_GET_LANGUAGE:
            C.cast(data, C.POINTER(C.c_uint))[0] = 0
        elif cmd == ENV_GET_AUDIO_VIDEO_ENABLE:
            if data:
                C.cast(data, C.POINTER(C.c_int))[0] = 3
        elif cmd == ENV_GET_CORE_OPTIONS_VERSION:
            C.cast(data, C.POINTER(C.c_uint))[0] = 0       # 0 = the core uses SET_VARIABLES
        elif cmd == ENV_SET_GEOMETRY:
            g = C.cast(data, C.POINTER(Geometry))[0]
            self.av.geometry = g
        elif cmd in (ENV_SET_ROTATION, ENV_SET_PERFORMANCE_LEVEL, ENV_SET_INPUT_DESCRIPTORS,
                     ENV_SET_CONTROLLER_INFO, ENV_SET_MEMORY_MAPS, ENV_SET_SERIALIZATION_QUIRKS,
                     ENV_GET_INPUT_BITMASKS):
            return True
        else:
            return False
        return True

    def _video(self, data, w, h, pitch):
        if not data or not w or not h:            # dupe: the last frame stays
            return
        try:
            raw = C.string_at(data, pitch * h)
            if self.pixel_format == PIXEL_RGB565:
                px = np.frombuffer(raw, dtype="<u2").reshape(h, pitch // 2)[:, :w]
            elif self.pixel_format == PIXEL_XRGB8888:
                v = np.frombuffer(raw, dtype="<u4").reshape(h, pitch // 4)[:, :w]
                px = (((v >> 8) & 0xF800) | ((v >> 5) & 0x07E0) | ((v >> 3) & 0x001F)).astype(np.uint16)
            else:                                 # 0RGB1555
                v = np.frombuffer(raw, dtype="<u2").reshape(h, pitch // 2)[:, :w]
                px = (((v & 0x7C00) << 1) | ((v & 0x03E0) << 1) | (v & 0x001F)).astype(np.uint16)
            self.on_video(px, w, h)
        except Exception as e:
            print(f"! video: {e!r}", flush=True)

    def _sample(self, left, right):
        self._sample_buf.extend((left, right))

    def _batch(self, data, frames):
        try:
            a = np.ctypeslib.as_array(data, shape=(frames * 2,)).copy().reshape(-1, 2)
            self.on_audio(a, self.sample_rate)
        except Exception as e:
            print(f"! audio: {e!r}", flush=True)
        return frames

    def _input(self, port, device, index, id_):
        if port != 0:
            return 0
        if device & 0xFF == DEVICE_ANALOG and index < 2:
            return max(-32768, min(32767, int(self.analog(index, id_))))
        if device & 0xFF != DEVICE_JOYPAD:
            return 0
        bits = self.input_bits()
        if id_ == ID_MASK:
            return bits & 0x7FFF if bits < 0x8000 else bits - 0x10000
        return 1 if bits >> id_ & 1 else 0
