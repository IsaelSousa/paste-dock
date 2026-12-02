import ctypes as ct
from ctypes import wintypes as wt
import os
import sys


class KeyboardError(Exception):
    pass


class MouseInput(ct.Structure):
    _fields_ = [
        ("dx", wt.LONG), ("dy", wt.LONG), ("data", wt.DWORD),
        ("flags", wt.DWORD), ("time", wt.DWORD), ("extra", ct.c_size_t),
    ]


class KeyboardInput(ct.Structure):
    _fields_ = [
        ("vk", wt.WORD), ("scan", wt.WORD), ("flags", wt.DWORD),
        ("time", wt.DWORD), ("extra", ct.c_size_t),
    ]


class InputData(ct.Union):
    _fields_ = [("mouse", MouseInput), ("keyboard", KeyboardInput)]


class Input(ct.Structure):
    _fields_ = [("kind", wt.DWORD), ("data", InputData)]


class GuiThreadInfo(ct.Structure):
    _fields_ = [
        ("size", wt.DWORD), ("flags", wt.DWORD),
        ("active", wt.HWND), ("focus", wt.HWND), ("capture", wt.HWND),
        ("menu", wt.HWND), ("move", wt.HWND), ("caret", wt.HWND),
        ("caret_rect", wt.RECT),
    ]


def bind(library, name, result, *arguments):
    function = getattr(library, name)
    function.restype = result
    function.argtypes = arguments
    return function


class WindowsKeyboard:
    def __init__(self):
        user32 = ct.WinDLL("user32")
        self.foreground = bind(user32, "GetForegroundWindow", wt.HWND)
        self.info = bind(user32, "GetGUIThreadInfo", wt.BOOL, wt.DWORD, ct.POINTER(GuiThreadInfo))
        self.key_state = bind(user32, "GetAsyncKeyState", wt.SHORT, ct.c_int)
        self.send = bind(user32, "SendInput", wt.UINT, wt.UINT, ct.POINTER(Input), ct.c_int)

    def focused(self):
        window = self.foreground()
        info = GuiThreadInfo(size=ct.sizeof(GuiThreadInfo))
        if window and self.info(0, ct.byref(info)) and info.active == window and info.focus:
            if not info.flags & 0x1E:
                return window, info.focus
        return None

    def type_character(self, character):
        if any(self.key_state(key) & 0x8000 for key in (0x10, 0x11, 0x12, 0x5B, 0x5C)):
            raise KeyboardError("Digitação interrompida. Solte as teclas modificadoras.")
        encoded = character.encode("utf-16-le")
        events = []
        for offset in range(0, len(encoded), 2):
            code_unit = int.from_bytes(encoded[offset:offset + 2], "little")
            for flags in (0x04, 0x06):
                events.append(Input(1, InputData(keyboard=KeyboardInput(0, code_unit, flags))))
        inputs = (Input * len(events))(*events)
        if self.send(len(events), inputs, ct.sizeof(Input)) != len(events):
            raise KeyboardError("O Windows bloqueou a digitação no destino.")


class X11Keyboard:
    def __init__(self):
        library = ct.CDLL("libxdo.so.3")
        xlib = ct.CDLL("libX11.so.6")
        handle = ct.c_void_p
        window = ct.c_ulong
        keysym = ct.c_ulong
        self.get_active = bind(library, "xdo_get_active_window", ct.c_int, handle, ct.POINTER(window))
        self.get_focus = bind(library, "xdo_get_focused_window", ct.c_int, handle, ct.POINTER(window))
        self.input_state = bind(library, "xdo_get_input_state", ct.c_uint, handle)
        self.send = bind(
            library, "xdo_send_keysequence_window", ct.c_int, handle, window, ct.c_char_p, ct.c_uint
        )
        self.free = bind(library, "xdo_free", None, handle)
        self.keysym = bind(xlib, "XStringToKeysym", keysym, ct.c_char_p)
        self.keycode = bind(xlib, "XKeysymToKeycode", ct.c_ubyte, handle, keysym)
        self.convert_case = bind(
            xlib, "XConvertCase", None, keysym, ct.POINTER(keysym), ct.POINTER(keysym)
        )
        open_display = bind(xlib, "XOpenDisplay", handle, ct.c_char_p)
        close_display = bind(xlib, "XCloseDisplay", ct.c_int, handle)
        integer = ct.POINTER(ct.c_int)
        has_extension = bind(xlib, "XQueryExtension", ct.c_int, handle, ct.c_char_p, integer, integer, integer)
        new_xdo = bind(library, "xdo_new_with_opened_display", handle, handle, ct.c_char_p, ct.c_int)
        self.display = open_display(None)
        if not self.display:
            raise KeyboardError("Não foi possível conectar ao servidor X11.")
        opcode, event, error = ct.c_int(), ct.c_int(), ct.c_int()
        if not has_extension(self.display, b"XTEST", ct.byref(opcode), ct.byref(event), ct.byref(error)):
            close_display(self.display)
            raise KeyboardError("A extensão XTEST está indisponível nesta sessão X11.")
        debug = os.environ.pop("DEBUG", None)
        try:
            self.handle = new_xdo(self.display, None, 1)
        finally:
            if debug is not None:
                os.environ["DEBUG"] = debug
        if not self.handle:
            close_display(self.display)
            raise KeyboardError("Não foi possível conectar ao servidor X11.")

    def focused(self):
        active = ct.c_ulong()
        focused = ct.c_ulong()
        if self.get_active(self.handle, ct.byref(active)) != 0:
            return None
        if self.get_focus(self.handle, ct.byref(focused)) != 0:
            return None
        if active.value > 1 and focused.value > 1:
            return active.value, focused.value
        return None

    def type_character(self, character):
        if self.input_state(self.handle) & 0xEF:
            raise KeyboardError("Digitação interrompida. Solte as teclas modificadoras e desative Caps Lock.")
        sequence = f"U{ord(character):04X}".encode("ascii")
        symbol = self.keysym(sequence)
        if not symbol:
            raise KeyboardError("A senha contém um caractere que esta sessão X11 não pode digitar.")
        if not self.keycode(self.display, symbol):
            lower = ct.c_ulong()
            upper = ct.c_ulong()
            self.convert_case(symbol, ct.byref(lower), ct.byref(upper))
            if symbol == upper.value and symbol != lower.value:
                sequence = b"Shift+" + sequence
        if self.send(self.handle, 0, sequence, 40_000) != 0:
            raise KeyboardError("O servidor X11 não aceitou a digitação.")

    def close(self):
        self.free(self.handle)


def keyboard_for(platform_name):
    if sys.platform == "win32":
        return WindowsKeyboard()
    if sys.platform == "linux":
        if platform_name.startswith("wayland") or os.environ.get("XDG_SESSION_TYPE") == "wayland":
            raise KeyboardError("Digitação indisponível no Wayland. Use uma sessão X11.")
        if platform_name == "xcb":
            try:
                return X11Keyboard()
            except OSError as error:
                raise KeyboardError("Instale a biblioteca libxdo para habilitar a digitação.") from error
    raise KeyboardError("Digitação indisponível nesta sessão gráfica.")
