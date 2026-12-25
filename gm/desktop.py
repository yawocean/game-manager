"""Yak as its own app: a native window (WebView2 on Windows), no browser and no visible address."""
import subprocess, sys, threading
from http.server import ThreadingHTTPServer
from pathlib import Path

from . import osproc, ui
from .config import TOOL_ROOT


def serve(repo, talk=False):
    try:
        import webview
    except ImportError:
        raise RuntimeError("the app window needs: pip install -r requirements.txt (pywebview is missing)")
    app = ui.App(repo)
    server = ThreadingHTTPServer(("127.0.0.1", 0), ui.handler(app))  # private, this window only
    app.browser.blocked_port = server.server_port
    threading.Thread(target=app.schedules.loop, daemon=True).start()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    if talk:
        threading.Thread(target=overlay, args=(app,), daemon=True).start()
    webview.create_window("Yak", f"http://127.0.0.1:{server.server_port}/?t={app.token}",
                          width=1360, height=860, min_size=(760, 560), background_color="#1a1038")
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
    script = ("$d=[Environment]::GetFolderPath('Desktop'); "
              "$s=(New-Object -ComObject WScript.Shell).CreateShortcut(\"$d\\Yak.lnk\"); "
              f"$s.TargetPath={quote(target)}; "
              f"$s.Arguments={quote(f'-X utf8 \"{launcher}\" \"{Path(repo).resolve()}\"')}; "
              f"$s.WorkingDirectory={quote(TOOL_ROOT)}; $s.Save()")
    subprocess.run(["powershell", "-NoProfile", "-Command", script], check=True)
    return "Yak shortcut is on your desktop"
