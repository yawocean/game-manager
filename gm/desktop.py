"""Yak as its own app: a native window (WebView2 on Windows), no browser and no visible address."""
import subprocess, sys, threading
from http.server import ThreadingHTTPServer
from pathlib import Path

from . import front, osproc, single, ui
from .config import TOOL_ROOT


ICON = Path(__file__).resolve().parent / "web" / "yak.ico"
APP_ID = "Yak.App"


def identify():
    """Tell Windows this is Yak and not Python, so the taskbar groups and names it so."""
    if osproc.WINDOWS:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)


def wear_icon(window):
    """Put the yak on the title bar and taskbar button."""
    if not osproc.WINDOWS:
        return
    try:
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.WinDLL("user32")
        user32.FindWindowW.restype, user32.FindWindowW.argtypes = wintypes.HWND, [wintypes.LPCWSTR, wintypes.LPCWSTR]
        user32.LoadImageW.restype = wintypes.HANDLE
        user32.LoadImageW.argtypes = [wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT, ctypes.c_int, ctypes.c_int, wintypes.UINT]
        user32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        handle = user32.FindWindowW(None, window.title)
        for which, size in ((0, 32), (1, 256)):  # small, big
            icon = user32.LoadImageW(None, str(ICON), 1, size, size, 0x10)
            if handle and icon:
                user32.SendMessageW(handle, 0x80, which, icon)
    except Exception as e:  # a missing icon must not stop the app
        print(f"icon not set: {e}", file=sys.stderr, flush=True)


def folder_dialog(webview, window, start):
    """Explorer's "Select folder" window, over the app. None if it was cancelled."""
    kind = getattr(webview, "FileDialog", None)
    picked = window.create_file_dialog(kind.FOLDER if kind else webview.FOLDER_DIALOG, directory=str(Path(start).parent))
    return str(picked[0]) if picked else None


def serve(repo, talk=False):
    try:
        import webview
    except ImportError:
        raise RuntimeError("the app window needs: pip install -r requirements.txt (pywebview is missing)")
    if not single.claim("app"):
        single.show_running()
        return 0
    app = ui.App(repo)
    app.store.front = front.Front(app)
    threading.Thread(target=app.store.front.start, daemon=True).start()  # warm before you type
    server = ThreadingHTTPServer(("127.0.0.1", 0), ui.handler(app))  # private, this window only
    app.browser.blocked_port = server.server_port
    threading.Thread(target=app.schedules.loop, daemon=True).start()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    if talk:
        threading.Thread(target=overlay, args=(app,), daemon=True).start()
    identify()
    window = webview.create_window("Yak", f"http://127.0.0.1:{server.server_port}/?t={app.token}",
                          width=1360, height=860, min_size=(760, 560), background_color="#1a1038")
    if window:
        app.pick_folder = lambda start: folder_dialog(webview, window, start)
        window.events.shown += lambda: wear_icon(window)
    webview.start()
    server.shutdown()
    return 0


def overlay(app):
    """Tk lives entirely on this thread; the window keeps the main one. Voice failing must not
    take the app down."""
    try:
        from . import voice
        voice.start(app).run()
    except Exception as e:
        print(f"voice is off: {e}", file=sys.stderr, flush=True)


def shortcut(repo):
    """Put a Yak icon on the Windows desktop that opens the app with no console."""
    if not osproc.WINDOWS:
        raise RuntimeError("the desktop shortcut is Windows-only")
    target = Path(sys.executable).with_name("pythonw.exe")
    launcher = TOOL_ROOT / "bin" / "yak_app.pyw"
    quote = lambda value: "'" + str(value).replace("'", "''") + "'"
    script = ("foreach($d in [Environment]::GetFolderPath('Desktop'),[Environment]::GetFolderPath('Programs')){"
              "$s=(New-Object -ComObject WScript.Shell).CreateShortcut(\"$d\\Yak.lnk\"); "
              f"$s.TargetPath={quote(target)}; "
              f"$s.Arguments={quote(f'-X utf8 \"{launcher}\" \"{Path(repo).resolve()}\"')}; "
              f"$s.IconLocation={quote(ICON)}; $s.Description='Yak'; "
              f"$s.WorkingDirectory={quote(TOOL_ROOT)}; $s.Save(); $s.FullName}}")
    made = subprocess.run(["powershell", "-NoProfile", "-Command", script], check=True, capture_output=True, text=True)
    for link in (made.stdout or "").splitlines():
        if link.strip():
            name_link(link.strip())
    return "Yak is on your desktop and in the Start menu"


def name_link(path, app_id=APP_ID):
    """Give the shortcut the id the running window has, so a taskbar pin of one is the pin of the other."""
    import ctypes, uuid
    from ctypes import wintypes

    class Guid(ctypes.Structure):
        _fields_ = [("bytes", ctypes.c_ubyte * 16)]

    class Key(ctypes.Structure):
        _fields_ = [("fmtid", Guid), ("pid", wintypes.DWORD)]

    class Value(ctypes.Structure):  # a PROPVARIANT holding a string
        _fields_ = [("vt", ctypes.c_ushort), ("reserved", ctypes.c_ushort * 3),
                    ("text", ctypes.c_wchar_p), ("spare", ctypes.c_void_p)]

    guid = lambda text: Guid.from_buffer_copy(uuid.UUID(text).bytes_le)
    shell32, ole32 = ctypes.WinDLL("shell32"), ctypes.WinDLL("ole32")
    ole32.CoInitialize(None)
    store = ctypes.c_void_p()
    shell32.SHGetPropertyStoreFromParsingName.argtypes = [wintypes.LPCWSTR, ctypes.c_void_p, ctypes.c_int,
                                                          ctypes.c_void_p, ctypes.c_void_p]
    shell32.SHGetPropertyStoreFromParsingName.restype = ctypes.HRESULT
    iid = guid("886d8eeb-8cf2-4446-8d02-cdba1dbdcf99")  # IPropertyStore
    shell32.SHGetPropertyStoreFromParsingName(str(path), None, 2, ctypes.byref(iid), ctypes.byref(store))  # read-write
    table = ctypes.cast(ctypes.cast(store, ctypes.POINTER(ctypes.c_void_p))[0], ctypes.POINTER(ctypes.c_void_p))
    method = lambda n, *types: ctypes.WINFUNCTYPE(ctypes.HRESULT, ctypes.c_void_p, *types)(table[n])
    try:
        key = Key(guid("9f4c2855-9f79-4b39-a8d0-e1d42de1d5f3"), 5)  # System.AppUserModel.ID
        value = Value(31, (ctypes.c_ushort * 3)(), app_id, None)
        method(6, ctypes.c_void_p, ctypes.c_void_p)(store, ctypes.byref(key), ctypes.byref(value))  # SetValue
        method(7)(store)  # Commit
    finally:
        ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(table[2])(store)  # Release
