"""Atajos de teclado globales de Windows (RegisterHotKey) y aviso de bloqueo/suspensión.

Atajos por defecto:
Ctrl+Alt+S: Iniciar / Pausar
Ctrl+Alt+P: alternar Vista Píldora / Expandida
"""
import ctypes
from ctypes import wintypes

from PySide6.QtCore import QAbstractNativeEventFilter

from config import DEFAULTS, clean_hotkey

HOTKEY_START = 1
HOTKEY_PILL = 2
WM_HOTKEY = 0x0312
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000
WM_WTSSESSION_CHANGE = 0x02B1
WTS_SESSION_LOCK = 0x7
WM_POWERBROADCAST = 0x0218
PBT_APMSUSPEND = 0x0004
NOTIFY_FOR_THIS_SESSION = 0

_MODIFIER_BITS = {
    "Ctrl": MOD_CONTROL,
    "Alt": MOD_ALT,
    "Shift": MOD_SHIFT,
    "Win": MOD_WIN,
}
_KEYS = {}
for _code in range(ord("A"), ord("Z") + 1):
    _KEYS[chr(_code)] = _code
for _digit in range(10):
    _KEYS[str(_digit)] = ord(str(_digit))
for _number in range(1, 13):
    _KEYS[f"F{_number}"] = 0x70 + _number - 1

_user32 = ctypes.windll.user32


def parse_shortcut(combo):
    """Convierte \"Ctrl+Alt+S\" en (modificadores de Windows, código de tecla)."""
    normalized = clean_hotkey(combo, "")
    if not normalized:
        return None
    parts = normalized.split("+")
    key = parts[-1]
    vk = _KEYS.get(key)
    if vk is None:
        return None
    mods = MOD_NOREPEAT
    for modifier in parts[:-1]:
        mods |= _MODIFIER_BITS.get(modifier, 0)
    return mods, vk


def _msg_from_native_event(eventType, message):
    try:
        event_bytes = bytes(eventType)
    except Exception:
        event_bytes = b""
    if b"MSG" not in event_bytes:
        return None
    try:
        address = int(message)
    except Exception:
        try:
            address = int(message.__int__())
        except Exception:
            return None
    try:
        return ctypes.cast(address, ctypes.POINTER(wintypes.MSG)).contents
    except Exception:
        return None


class HotkeyFilter(QAbstractNativeEventFilter):
    """Registra los atajos globales y atiende los mensajes WM_HOTKEY."""

    def __init__(self, start_callback=None, pill_callback=None, start_combo=None, pill_combo=None):
        super().__init__()
        self.start_callback = start_callback
        self.pill_callback = pill_callback
        self._shortcuts = {
            HOTKEY_START: clean_hotkey(start_combo, DEFAULTS["hotkey_start"]),
            HOTKEY_PILL: clean_hotkey(pill_combo, DEFAULTS["hotkey_pill"]),
        }
        self._registered = []

    def set_shortcuts(self, start_combo, pill_combo):
        self._shortcuts = {
            HOTKEY_START: clean_hotkey(start_combo, DEFAULTS["hotkey_start"]),
            HOTKEY_PILL: clean_hotkey(pill_combo, DEFAULTS["hotkey_pill"]),
        }

    def register(self):
        """Registra los dos atajos. Devuelve la lista de atajos registrados."""
        self.unregister()
        for hotkey_id in (HOTKEY_START, HOTKEY_PILL):
            parsed = parse_shortcut(self._shortcuts.get(hotkey_id, ""))
            if parsed is None:
                continue
            mods, vk = parsed
            try:
                if _user32.RegisterHotKey(None, hotkey_id, mods, vk):
                    self._registered.append(hotkey_id)
            except Exception:
                pass
        return list(self._registered)

    def unregister(self):
        for hotkey_id in list(self._registered):
            try:
                _user32.UnregisterHotKey(None, hotkey_id)
            except Exception:
                pass
        self._registered = []

    def handle_message_id(self, msg_id, wparam):
        """Procesa un mensaje ya extraído. Devuelve True si era un atajo nuestro."""
        if msg_id != WM_HOTKEY:
            return False
        if wparam == HOTKEY_START:
            if self.start_callback is not None:
                self.start_callback()
            return True
        if wparam == HOTKEY_PILL:
            if self.pill_callback is not None:
                self.pill_callback()
            return True
        return False

    def nativeEventFilter(self, eventType, message):
        msg = _msg_from_native_event(eventType, message)
        if msg is None:
            return False, 0
        if self.handle_message_id(int(msg.message), int(msg.wParam)):
            return True, 0
        return False, 0


class SessionEventFilter(QAbstractNativeEventFilter):
    """Avisa cuando Windows bloquea la sesión o suspende el equipo."""

    def __init__(self, callback=None):
        super().__init__()
        self.callback = callback
        self._hwnd = 0
        self._wts = None
        self._registered = False

    def attach(self, hwnd):
        self._hwnd = int(hwnd or 0)
        if not self._hwnd:
            return False
        try:
            self._wts = ctypes.windll.wtsapi32
            self._wts.WTSRegisterSessionNotification.argtypes = [wintypes.HWND, wintypes.DWORD]
            self._wts.WTSRegisterSessionNotification.restype = wintypes.BOOL
            self._wts.WTSUnRegisterSessionNotification.argtypes = [wintypes.HWND]
            self._wts.WTSUnRegisterSessionNotification.restype = wintypes.BOOL
            if self._wts.WTSRegisterSessionNotification(self._hwnd, NOTIFY_FOR_THIS_SESSION):
                self._registered = True
        except Exception:
            self._registered = False
        return self._registered

    def detach(self):
        if self._registered and self._wts is not None and self._hwnd:
            try:
                self._wts.WTSUnRegisterSessionNotification(self._hwnd)
            except Exception:
                pass
        self._registered = False
        self._hwnd = 0

    def nativeEventFilter(self, eventType, message):
        msg = _msg_from_native_event(eventType, message)
        if msg is None:
            return False, 0
        try:
            msg_id = int(msg.message)
            wparam = int(msg.wParam)
        except Exception:
            return False, 0
        if msg_id == WM_WTSSESSION_CHANGE and wparam == WTS_SESSION_LOCK:
            if self.callback is not None:
                self.callback()
        elif msg_id == WM_POWERBROADCAST and wparam == PBT_APMSUSPEND:
            if self.callback is not None:
                self.callback()
        return False, 0
