"""One Yak at a time: a second one would put a second yak on the screen."""
from . import osproc

_held = []


def claim(name, kernel=None):
    """True if nothing else holds `name`. Windows frees it when the program ends, however it ends."""
    if kernel is None:
        if not osproc.WINDOWS:
            return True
        import ctypes
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateMutexW.restype = ctypes.c_void_p
        last = ctypes.get_last_error
    else:
        last = kernel.GetLastError
    handle = kernel.CreateMutexW(None, False, "Local\\Yak." + name)
    if last() == 183:  # already exists
        return False
    _held.append(handle)
    return True


def show_running():
    if osproc.WINDOWS:
        import ctypes
        user32 = ctypes.windll.user32
        window = user32.FindWindowW(None, "Yak")
        if window:
            user32.ShowWindow(window, 9)
            user32.SetForegroundWindow(window)
