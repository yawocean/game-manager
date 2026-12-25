"""The app's own browser: a headless Chromium with its own profile, shown as screenshots.
Page content never runs inside the app's window. Only http(s) pages; never the app itself."""
import os, queue, threading
from pathlib import Path
from urllib.parse import urlsplit

VIEW = {"width": 1100, "height": 720}


def normalize(url):
    url = url.strip()
    if "://" not in url:
        local = url.startswith(("localhost", "127.0.0.1"))
        if " " in url or ("." not in url and not local):
            from urllib.parse import quote_plus
            return "https://duckduckgo.com/?q=" + quote_plus(url)
        url = ("http://" if local else "https://") + url
    if not url.startswith(("http://", "https://")):
        raise ValueError("only http and https pages")
    return url


class Browser:
    def __init__(self, profile, blocked_port=None):
        self.profile, self.blocked_port = Path(profile), blocked_port
        self.jobs, self.thread = queue.Queue(), None
        self.lock = threading.Lock()

    def call(self, op, **args):
        with self.lock:  # Playwright's sync API must stay on one thread
            if not self.thread or not self.thread.is_alive():
                self.jobs = queue.Queue()
                self.thread = threading.Thread(target=self._run, daemon=True)
                self.thread.start()
        done, box = threading.Event(), {}
        self.jobs.put((op, args, done, box))
        if not done.wait(60):
            raise TimeoutError("browser did not answer")
        if "error" in box:
            raise RuntimeError(box["error"])
        return box["value"]

    def _run(self):
        try:
            from playwright.sync_api import sync_playwright
            self.profile.mkdir(parents=True, exist_ok=True)
            with sync_playwright() as p:
                context = p.chromium.launch_persistent_context(
                    str(self.profile), viewport=VIEW,
                    executable_path=os.environ.get("GM_CHROMIUM") or None)
                context.route("**/*", self._route)
                state = {"context": context, "active": 0}
                while True:
                    op, args, done, box = self.jobs.get()
                    try:
                        box["value"] = self._do(state, op, args)
                    except Exception as e:
                        box["error"] = str(e).splitlines()[0]
                    done.set()
        except Exception as e:
            reason = ("browser needs Playwright: pip install playwright && playwright install chromium"
                      if isinstance(e, ImportError) else str(e).splitlines()[0])
            while True:
                _, _, done, box = self.jobs.get()
                box["error"] = reason
                done.set()

    def _route(self, route):
        url = route.request.url
        part = urlsplit(url)  # parsed, so user@host cannot hide the app and a query cannot trip this
        mine = (self.blocked_port and part.port == self.blocked_port
                and part.hostname in ("127.0.0.1", "localhost", "::1", "0.0.0.0"))
        if mine or not url.startswith(("http://", "https://", "data:", "blob:")):
            return route.abort()
        route.continue_()

    def _do(self, state, op, a):
        context = state["context"]
        pages = context.pages or [context.new_page()]
        state["active"] = min(state["active"], len(pages) - 1)
        page = pages[state["active"]]
        if op == "open":
            page.goto(normalize(a["url"]), wait_until="domcontentloaded", timeout=30000)
        elif op in ("back", "forward"):
            (page.go_back if op == "back" else page.go_forward)(timeout=15000)
        elif op == "reload":
            page.reload(timeout=30000)
        elif op == "click":
            page.mouse.click(float(a["x"]), float(a["y"]))
        elif op == "scroll":
            page.mouse.wheel(0, float(a["dy"]))
        elif op == "type":
            page.keyboard.type(str(a["text"]))
        elif op == "key":
            page.keyboard.press(str(a["key"]))
        elif op == "new_tab":
            context.new_page()
            state["active"] = len(context.pages) - 1
        elif op == "select_tab":
            state["active"] = int(a["index"])
        elif op == "close_tab":
            if len(pages) == 1:
                context.new_page()
            index = int(a["index"])
            context.pages[index].close()
            state["active"] = max(0, state["active"] - (index <= state["active"]))
        elif op == "shot":
            page.wait_for_timeout(50)
            return page.screenshot(type="jpeg", quality=75)
        page = context.pages[min(state["active"], len(context.pages) - 1)]
        return {"url": page.url, "active": state["active"], "view": VIEW,
                "tabs": [p.title() or p.url for p in context.pages]}
