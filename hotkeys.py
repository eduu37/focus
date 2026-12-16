"""Atajos de teclado globales de Windows (RegisterHotKey) para v5.

Ctrl+Alt+S: Iniciar / Pausar
Ctrl+Alt+P: alternar Vista Píldora / Expandida
"""
import ctypes
from ctypes import wintypes

from PySide6.QtCore import QAbstractNativeEventFilter

HOTKEY_START = 1
HOTKEY_PILL = 2
WM_HOTKEY = 0x0312
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_NOREPEAT = 0x4000
HOTKEY_MODS = MOD_ALT | MOD_CONTROL | MOD_NOREPEAT
VK_S = 0x53
VK_P = 0x50

_user32 = ctypes.windll.user32


class HotkeyFilter(QAbstractNativeEventFilter):
    """Registra los atajos globales y atiende los mensajes WM_HOTKEY."""

    def __init__(self, start_callback=None, pill_callback=None):
        super().__init__()
        self.start_callback = start_callback
        self.pill_callback = pill_callback
        self._registered = []

    def register(self):
        """Registra los dos atajos. Devuelve la lista de atajos registrados."""
        for hotkey_id, vk in ((HOTKEY_START, VK_S), (HOTKEY_PILL, VK_P)):
            try:
                if _user32.RegisterHotKey(None, hotkey_id, HOTKEY_MODS, vk):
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
        try:
            event_bytes = bytes(eventType)
        except Exception:
            event_bytes = b""
        if b"MSG" not in event_bytes:
            return False, 0
        try:
            address = int(message)
        except Exception:
            try:
                address = int(message.__int__())
            except Exception:
                return False, 0
        try:
            msg = ctypes.cast(address, ctypes.POINTER(wintypes.MSG)).contents
        except Exception:
            return False, 0
        if self.handle_message_id(int(msg.message), int(msg.wParam)):
            return True, 0
        return False, 0
