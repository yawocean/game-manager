"""A click-through window with smooth see-through edges (Windows). It never takes focus or the taskbar."""
import ctypes
from ctypes import byref, c_int, c_uint, c_void_p, c_wchar_p


class Point(ctypes.Structure):
    _fields_ = [("x", c_int), ("y", c_int)]


class Rect(ctypes.Structure):
    _fields_ = [("left", c_int), ("top", c_int), ("right", c_int), ("bottom", c_int)]


class Blend(ctypes.Structure):
    _fields_ = [("op", ctypes.c_ubyte), ("flags", ctypes.c_ubyte), ("alpha", ctypes.c_ubyte), ("format", ctypes.c_ubyte)]


class BitmapInfo(ctypes.Structure):
    _fields_ = [("size", c_uint), ("width", c_int), ("height", c_int), ("planes", ctypes.c_ushort),
                ("bits", ctypes.c_ushort), ("compression", c_uint), ("image", c_uint), ("xppm", c_int),
                ("yppm", c_int), ("used", c_uint), ("important", c_uint)]


def libraries():
    """Own copies of the libraries, so these signatures affect nobody else. Handles are 64-bit."""
    user32, gdi32 = ctypes.WinDLL("user32", use_last_error=True), ctypes.WinDLL("gdi32", use_last_error=True)
    for f, result, *args in (
            (user32.CreateWindowExW, c_void_p, c_uint, c_wchar_p, c_wchar_p, c_uint, c_int, c_int, c_int, c_int,
             c_void_p, c_void_p, c_void_p, c_void_p),
            (user32.ShowWindow, c_int, c_void_p, c_int),
            (user32.GetWindowLongW, c_int, c_void_p, c_int),
            (user32.SetWindowLongW, c_int, c_void_p, c_int, c_int),
            (user32.UpdateLayeredWindow, c_int, c_void_p, c_void_p, c_void_p, c_void_p, c_void_p, c_void_p, c_uint,
             c_void_p, c_uint),
            (user32.SystemParametersInfoW, c_int, c_uint, c_uint, c_void_p, c_uint),
            (gdi32.CreateCompatibleDC, c_void_p, c_void_p),
            (gdi32.CreateDIBSection, c_void_p, c_void_p, c_void_p, c_uint, c_void_p, c_void_p, c_uint),
            (gdi32.SelectObject, c_void_p, c_void_p, c_void_p),
            (gdi32.DeleteObject, c_int, c_void_p)):
        f.restype, f.argtypes = result, args
    return user32, gdi32


def work_area():
    """(left, top, right, bottom) of the main screen without the taskbar."""
    area = Rect()
    if not libraries()[0].SystemParametersInfoW(0x30, 0, byref(area), 0):
        raise ctypes.WinError(ctypes.get_last_error())
    return area.left, area.top, area.right, area.bottom


class Window:
    def __init__(self):
        self.user32, self.gdi32 = libraries()
        # layered | clicks pass through | topmost | no taskbar button | never focused; a bare popup
        self.handle = self.user32.CreateWindowExW(0x80000 | 0x20 | 0x8 | 0x80 | 0x08000000, "STATIC", None, 0x80000000,
                                                  0, 0, 1, 1, None, None, None, None)
        if not self.handle:
            raise ctypes.WinError(ctypes.get_last_error())
        self.dc, self.size, self.bitmap, self.first, self.shown = self.gdi32.CreateCompatibleDC(None), None, None, None, False

    def show(self, picture, x, y, opacity=1.0):
        """picture: premultiplied RGBa from Pillow. Position in screen pixels."""
        if picture.size != self.size:
            self.resize(picture.size)
        data = picture.tobytes("raw", "BGRa")
        ctypes.memmove(self.bits, data, len(data))
        blend = Blend(0, 0, max(0, min(255, round(opacity * 255))), 1)
        ok = self.user32.UpdateLayeredWindow(self.handle, None, byref(Point(round(x), round(y))), byref(Point(*self.size)),
                                             self.dc, byref(Point(0, 0)), 0, byref(blend), 2)
        if not ok:
            raise ctypes.WinError(ctypes.get_last_error())
        if not self.shown:
            self.user32.ShowWindow(self.handle, 4)  # shown without being activated
            self.shown = True

    def solid(self, on):
        """Take clicks (to be dragged) or let them through."""
        if on != getattr(self, "is_solid", False):
            style = self.user32.GetWindowLongW(self.handle, -20)
            self.user32.SetWindowLongW(self.handle, -20, style & ~0x20 if on else style | 0x20)
            self.is_solid = on

    def hide(self):
        if self.shown:
            self.user32.ShowWindow(self.handle, 0)
            self.shown = False

    def resize(self, size):
        info = BitmapInfo(ctypes.sizeof(BitmapInfo), size[0], -size[1], 1, 32)  # negative height: top row first
        bits = c_void_p()
        bitmap = self.gdi32.CreateDIBSection(self.dc, byref(info), 0, byref(bits), None, 0)
        if not bitmap:
            raise ctypes.WinError(ctypes.get_last_error())
        before = self.gdi32.SelectObject(self.dc, bitmap)
        if self.bitmap:
            self.gdi32.DeleteObject(self.bitmap)
        else:
            self.first = before
        self.bitmap, self.bits, self.size = bitmap, bits, size
