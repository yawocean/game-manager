"""Local web app over the same Harness: chat, second-brain graph, status. 127.0.0.1 only."""
import json, queue, secrets, threading, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import brain, claude, improve, scheduler
from .harness import Harness

PAGE = Path(__file__).with_name("ui.html")


class App:
    def __init__(self, repo):
        self.events, self.inbox, self.answers = [], queue.Queue(), queue.Queue()
        self.token = secrets.token_urlsafe(16)
        self.waiting = False
        self.harness = Harness(repo, ask=self.ask, say=self.say)
        threading.Thread(target=self.work, daemon=True).start()

    def add(self, kind, text):
        self.events.append({"kind": kind, "text": str(text)})

    def say(self, text):
        self.add("gm", text)

    def ask(self, question):
        self.add("ask", question.strip())
        self.waiting = True
        answer = self.answers.get()
        self.waiting = False
        return answer

    def work(self):
        while True:  # one job at a time, same as the terminal
            line = self.inbox.get()
            self.add("busy", "1")
            self.harness.handle(line)
            self.add("busy", "0")

    def send(self, text):
        self.add("you", text)
        if self.waiting:
            self.answers.put(text)
        elif text.split()[0] in ("/stop", "/pause", "/resume"):
            self.harness.handle(text)  # control must work while a job runs
        else:
            self.inbox.put(text)

    def state(self):
        cfg = self.harness.cfg
        jobs = scheduler.from_config(cfg).snapshot()["jobs"]
        return {"jobs": {k: j["state"] for k, j in list(jobs.items())[-8:]},
                "failures": len(improve.open_incidents(cfg)), "usage": claude.usage(cfg.state),
                "lint": brain.lint(cfg.repo)}


def handler(app):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def reply(self, code, body, kind="application/json"):
            data = body if isinstance(body, bytes) else json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Security-Policy",
                             "default-src 'self'; script-src 'unsafe-inline'; style-src 'unsafe-inline'")
            self.end_headers()
            self.wfile.write(data)

        def allowed(self, token):
            host = (self.headers.get("Host") or "").split(":")[0]  # blocks DNS rebinding
            return host in ("127.0.0.1", "localhost") and secrets.compare_digest(token or "", app.token)

        def do_GET(self):
            path, _, query = self.path.partition("?")
            args = dict(p.split("=", 1) for p in query.split("&") if "=" in p)
            if path == "/":
                if not self.allowed(args.get("t")):
                    return self.reply(403, {"error": "open the URL printed by `gm ui`"})
                return self.reply(200, PAGE.read_bytes(), "text/html; charset=utf-8")
            if not self.allowed(self.headers.get("X-Token")):
                return self.reply(403, {"error": "forbidden"})
            repo = app.harness.cfg.repo
            if path == "/api/events":
                return self.reply(200, app.events[int(args.get("since", 0)):])
            if path == "/api/graph":
                return self.reply(200, brain.graph(repo))
            if path == "/api/page":
                page = brain.pages(repo).get(args.get("id", ""))  # ids only: no path traversal
                return self.reply(200, {"text": page["path"].read_text() if page else "(no page yet)"})
            if path == "/api/state":
                return self.reply(200, app.state())
            self.reply(404, {"error": "not found"})

        def do_POST(self):
            if self.path != "/api/send" or not self.allowed(self.headers.get("X-Token")):
                return self.reply(403, {"error": "forbidden"})
            size = int(self.headers.get("Content-Length") or 0)
            text = str(json.loads(self.rfile.read(min(size, 100_000)))["text"]).strip()
            if text:
                app.send(text)
            self.reply(200, {"ok": True})
    return Handler


def serve(repo, port=8765, open_browser=True):
    app = App(repo)
    server = ThreadingHTTPServer(("127.0.0.1", port), handler(app))
    url = f"http://127.0.0.1:{server.server_port}/?t={app.token}"
    print(f"gm app: {url}\nCtrl-C to quit")
    if open_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        return 0
