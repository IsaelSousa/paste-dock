import ctypes
from ctypes import wintypes
import sys

from PySide6.QtCore import QSocketNotifier, Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QWidget


MODIFIERS = (
    (Qt.KeyboardModifier.ShiftModifier, 0x04, 0x01),
    (Qt.KeyboardModifier.ControlModifier, 0x02, 0x04),
    (Qt.KeyboardModifier.AltModifier, 0x01, 0x08),
    (Qt.KeyboardModifier.MetaModifier, 0x08, 0x40),
)


def shortcut_key(sequence):
    if sequence.count() != 1:
        raise ValueError("Use uma única combinação.")
    combination = sequence[0]
    modifiers = combination.keyboardModifiers()
    primary = Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier | Qt.KeyboardModifier.MetaModifier
    if not modifiers & primary:
        raise ValueError("Inclua Ctrl, Alt ou a tecla do sistema.")
    key = combination.key()
    if Qt.Key.Key_0 <= key <= Qt.Key.Key_9 or Qt.Key.Key_A <= key <= Qt.Key.Key_Z:
        return modifiers, key.value, chr(key).lower()
    if Qt.Key.Key_F1 <= key <= Qt.Key.Key_F24:
        offset = key - Qt.Key.Key_F1
        return modifiers, 0x70 + offset, f"F{offset + 1}"
    raise ValueError("Use uma letra, um número ou uma tecla de função.")


class WindowsHotkeys(QWidget):
    def __init__(self):
        super().__init__()
        self.user32 = ctypes.WinDLL("user32")
        self.user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
        self.user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
        self.callbacks = {}
        self.handle = int(self.winId())

    def register(self, token, sequence, callback):
        modifiers, key, _ = shortcut_key(sequence)
        mask = sum(win for flag, win, _ in MODIFIERS if modifiers & flag)
        if not self.user32.RegisterHotKey(self.handle, token, mask | 0x4000, key):
            return False
        self.callbacks[token] = callback
        return True

    def unregister(self, token):
        if token in self.callbacks:
            self.user32.UnregisterHotKey(self.handle, token)
            del self.callbacks[token]

    def nativeEvent(self, event_type, message):
        if bytes(event_type) == b"windows_generic_MSG":
            event = wintypes.MSG.from_address(int(message))
            if event.message == 0x0312 and event.wParam in self.callbacks:
                self.callbacks[event.wParam]()
                return True, 0
        return super().nativeEvent(event_type, message)

    def close(self):
        for token in list(self.callbacks):
            self.unregister(token)
        self.destroy()


class X11Hotkeys:
    def __init__(self):
        from Xlib import X, XK, display

        self.x = X
        self.keysym = XK.string_to_keysym
        self.display = display.Display()
        self.root = self.display.screen().root
        self.registrations = {}
        self.callbacks = {}
        self.ignored_masks = [0, X.LockMask]
        num_lock = self.display.keysym_to_keycode(self.keysym("Num_Lock"))
        for index, codes in enumerate(self.display.get_modifier_mapping()):
            if num_lock and num_lock in codes:
                mask = 1 << index
                self.ignored_masks += [value | mask for value in self.ignored_masks]
                break
        self.notifier = QSocketNotifier(self.display.fileno(), QSocketNotifier.Type.Read)
        self.notifier.activated.connect(self.dispatch)

    def register(self, token, sequence, callback):
        modifiers, _, symbol = shortcut_key(sequence)
        key = self.display.keysym_to_keycode(self.keysym(symbol))
        if not key:
            return False
        mask = sum(x11 for flag, _, x11 in MODIFIERS if modifiers & flag)
        binding = (key, mask)
        if binding in self.callbacks:
            return False
        errors = []
        for ignored in self.ignored_masks:
            self.root.grab_key(key, mask | ignored, False, self.x.GrabModeAsync, self.x.GrabModeAsync,
                               onerror=lambda error, request: errors.append(error) or True)
        self.display.sync()
        if errors:
            self.release(key, mask)
            return False
        self.registrations[token] = binding
        self.callbacks[binding] = callback
        return True

    def release(self, key, mask):
        for ignored in self.ignored_masks:
            self.root.ungrab_key(key, mask | ignored)
        self.display.flush()

    def unregister(self, token):
        if token in self.registrations:
            binding = self.registrations.pop(token)
            self.release(*binding)
            del self.callbacks[binding]

    def dispatch(self):
        while self.display.pending_events():
            event = self.display.next_event()
            if event.type == self.x.KeyPress:
                mask = event.state & 0xFF & ~max(self.ignored_masks)
                callback = self.callbacks.get((event.detail, mask))
                if callback is not None:
                    callback()

    def close(self):
        self.notifier.setEnabled(False)
        self.display.close()


class LocalHotkeys:
    def __init__(self, window):
        self.window = window
        self.shortcuts = {}

    def register(self, token, sequence, callback):
        shortcut = QShortcut(sequence, self.window)
        shortcut.setContext(Qt.ShortcutContext.ApplicationShortcut)
        shortcut.setAutoRepeat(False)
        shortcut.activated.connect(callback)
        self.shortcuts[token] = shortcut
        return True

    def unregister(self, token):
        if token in self.shortcuts:
            shortcut = self.shortcuts.pop(token)
            shortcut.setEnabled(False)
            shortcut.deleteLater()

    def close(self):
        for token in list(self.shortcuts):
            self.unregister(token)


def make_hotkeys(window, platform):
    if sys.platform == "win32" and platform == "windows":
        return WindowsHotkeys()
    if platform == "xcb":
        try:
            from Xlib.error import DisplayConnectionError

            try:
                return X11Hotkeys()
            except DisplayConnectionError:
                pass
        except ImportError:
            pass
    return LocalHotkeys(window)
