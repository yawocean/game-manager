"""Local web app over the harness. Binds 127.0.0.1; every request needs the launch token."""
import base64, json, os, re, secrets, shutil, signal, subprocess, threading, time, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from . import reports, freedom, models, mcp, brain, claude, config, dashboard, floor, improve, loops, merge, picker, quota, scheduler, scripts, side, skills
from . import appstate
from .appstate import Schedules, Store
from .browser import Browser, normalize
from .util import git, read_json, write_json

WEB = Path(__file__).with_name("web")
TYPES = {".html": "text/html; charset=utf-8", ".css": "text/css", ".js": "text/javascript",
         ".svg": "image/svg+xml", ".webp": "image/webp", ".json": "application/json"}
CSP = ("default-src 'self'; img-src 'self' blob: data:; style-src 'self' 'unsafe-inline'; "
       "script-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
TERMINAL_TIMEOUT = 120


def tracked(repo):
    """Tracked files as git stores them; -z keeps non-ASCII names unquoted."""
    return [f for f in git(repo, "ls-files", "-z").split("\0") if f]


def terminal(command, cwd):
    """One owner command. A timeout ends everything it started, not only the shell."""
    env = {k: v for k, v in os.environ.items() if k not in claude.API_KEY_VARS}
    group = {"start_new_session": True} if os.name == "posix" else {}
    p = subprocess.Popen(command, shell=True, cwd=cwd, env=env, text=True, errors="replace",
                         stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, **group)
    try:
        out, _ = p.communicate(timeout=TERMINAL_TIMEOUT)
        return {"output": out[-50_000:], "code": p.returncode}
    except subprocess.TimeoutExpired:
        if os.name == "posix":
            os.killpg(p.pid, signal.SIGKILL)
        else:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True)
        out, _ = p.communicate()
        return {"output": f"{out[-50_000:]}\n(stopped after {TERMINAL_TIMEOUT}s)\n", "code": -1}


class App:
    def __init__(self, repo):
        self.token = secrets.token_urlsafe(16)
        self.store = Store(repo)
        self.schedules = Schedules(self.store)
        self.browser = Browser(self.store.dir / "browser-profile")
        self._account, self._account_at = None, 0.0

    def account(self):
        # keep asking while signed out, so signing in shows up without a restart
        stale = not (self._account or {}).get("loggedIn") and time.time() - self._account_at > 60
        if self._account is None or stale:
            self._account_at = time.time()
            try:
                out = subprocess.run([claude.binary(), "auth", "status"], capture_output=True,
                                     text=True, timeout=15).stdout
                d = json.loads(out)
                self._account = {"loggedIn": d.get("loggedIn"), "name": d.get("email") or "Signed in",
                                 "plan": d.get("subscriptionType") or d.get("authMethod", "")}
            except Exception:
                self._account = {"loggedIn": False, "name": "Not signed in", "plan": "run claude /login"}
        return self._account

    # ---- reads --------------------------------------------------------------------------
    def get(self, path, q):
        with brain.use(q.get("brain", "")):
            return self._get(path, q)

    def _get(self, path, q):
        repo = lambda: self.store.repo(q.get("repo"))
        cfg = lambda: config.load(repo())
        if path == "/api/boot":
            c = cfg()
            tokens = sum(r["input_tokens"] + r["output_tokens"] for r in claude.usage(c.state).values())
            return {"repos": self.store.listing(), "repo": repo(), "account": self.account(),
                    "models": {k: {"label": m["label"], "id": m.get("id", ""), "effort": m["effort"]}
                               for k, m in c["models"].items()},
                    "choices": models.CHOICES, "full": freedom.on(), "limit": claude.LAST_LIMIT, "tokens": tokens,
                    "failures": len(improve.open_incidents(c)), "schedules": self.schedules.all()}
        if path == "/api/events":
            runner = self.store.get(q["session"])
            status = runner.status()
            return {"events": runner.meta["events"][int(q.get("since", 0)):], "status": status,
                    "active_since": runner.active_since, "progress": runner.progress() if status == "working" else ""}
        if path == "/api/search":
            found = brain.pages(repo())
            needle = q.get("q", "").lower()
            return {"sessions": self.store.search(needle),
                    "pages": [{"id": i, "title": p["title"]} for i, p in found.items()
                              if needle and needle in p["path"].read_text(errors="replace").lower()][:20]}
        if path == "/api/graph":
            return brain.graph(repo())
        if path == "/api/page":
            page = brain.pages(repo()).get(q.get("id", ""))  # ids only: no path traversal
            return {"text": page["path"].read_text(errors="replace") if page else "(no page yet)"}
        if path == "/api/files":
            return {"files": tracked(repo())[:2000]}
        if path == "/api/file":
            name = q.get("path", "")
            if name not in tracked(repo()):
                raise PermissionError("not a tracked file")
            target = Path(repo()) / name
            if target.is_symlink() or not target.resolve().is_relative_to(Path(repo()).resolve()):
                raise PermissionError("symlink")  # the file, or a folder above it
            data = target.read_bytes()[:200_000]
            return {"text": "(binary file)" if b"\0" in data else data.decode(errors="replace")}
        if path == "/api/branches":
            names = git(repo(), "for-each-ref", "--sort=committerdate", "--format=%(refname:short)",
                        "refs/heads/gm").splitlines()
            return {"current": git(repo(), "branch", "--show-current") or "a detached commit", "target": git(repo(), "branch", "--show-current") or "main",
                    "dirty": bool(git(repo(), "status", "--porcelain", "--untracked-files=no")),
                    "branches": names}
        if path == "/api/diff":
            branches = git(repo(), "for-each-ref", "--sort=committerdate", "--format=%(refname:short)",
                           "refs/heads/gm").splitlines()
            ref = q.get("ref", "")
            if ref and ref not in branches:
                raise PermissionError("unknown branch")
            text = git(repo(), "diff", f"main...{ref}" if ref else "HEAD")
            return {"branches": branches[-60:], "text": text[:200_000] or "(no changes)"}
        if path == "/api/evidence":
            root = cfg().state / "evidence"
            rows = []
            for d in sorted(root.glob("*"), key=os.path.getmtime, reverse=True)[:20] if root.is_dir() else []:
                p = read_json(d / "packet.json")
                if p:
                    rows.append({"name": d.name, "task": p["task"], "verdict": p["verdict"],
                                 "preview": (d / "preview.png").is_file()})
            return {"packets": rows}
        if path == "/api/packet":
            name = q.get("name", "")
            if not re.fullmatch(r"[\w-]+", name):
                raise PermissionError("bad name")
            d = cfg().state / "evidence" / name
            png = d / "preview.png"
            return {"summary": (d / "summary.md").read_text(),
                    "preview": base64.b64encode(png.read_bytes()).decode() if png.is_file() else ""}
        if path == "/api/brains":
            return {"brains": brain.names(repo())}
        if path == "/api/agents":
            return {"agents": sorted(side.worktrees(repo()))}
        if path == "/api/skills":
            return {"skills": skills.installed(repo())}
        if path == "/api/plugins":
            c = cfg()
            return {"recipes": sorted(p.stem for p in (c.repo / "recipes").glob("*.json")),
                    "rules": sorted(p.stem for p in (c.repo / "rules").glob("*.json")),
                    "lessons": improve.pitfalls(c.repo),
                    "apps": sorted(mcp.servers(c.repo)) if mcp.on() else []}
        if path == "/api/folders":
            return picker.folders(q.get("path", ""))
        if path == "/api/github":
            return picker.github()
        if path == "/api/code":
            return scripts.listing(repo())
        if path == "/api/code_file":
            return scripts.read(repo(), q.get("path", ""))
        if path == "/api/loops":
            return {"loops": loops.load(repo())}
        if path == "/api/dashboard":
            return {**dashboard.build(self.store, self.schedules, repo()),
                    "quota_resumes": quota.scheduled(repo()), "quota_hold": quota.block(),
                    "quota_windows": quota.observed()}
        if path == "/api/shot":
            return reports.picture(cfg(), q.get("branch", ""), q.get("name", ""))
        if path == "/api/floor":
            return floor.build(self.store, repo())
        if path == "/api/state":
            c = cfg()
            return {"jobs": scheduler.from_config(c).snapshot()["jobs"], "usage": claude.usage(c.state),
                    "digest": merge.digest_report(c), "improve": improve.report(c),
                    "lint": brain.lint(c.repo)}
        raise KeyError(path)

    # ---- actions ------------------------------------------------------------------------
    def act(self, name, a):
        store = self.store
        if name in ("code_approve", "code_kill", "code_changes", "loop_kill"):
            repo_ = store.repo(a.get("repo"))
            if name == "code_approve":
                return {"path": scripts.approve(repo_, a["path"])}
            if name == "code_kill":
                return {"trash": scripts.remove(repo_, a["path"])}
            if name == "loop_kill":
                with brain.use(a.get("brain", "")):
                    scripts.remove_loop(repo_, a["loop"])
                return {}
            text = scripts.ask(str(a["path"])[:300], str(a["note"]))
            session = a.get("session") or self.act("new_session", {"repo": repo_})["id"]
            self.act("send", {"session": session, "text": text})
            return {"session": session}
        if name == "browse":  # the system's own folder window; only the app has one
            pick = getattr(self, "pick_folder", None)
            return {"native": True, "path": pick(str(store.repo()))} if pick else {"native": False}
        if name == "add_folder":
            return {"path": store.add_folder(str(a["path"]))}
        if name == "cloud":
            store.get(a["session"]).cloud(str(a["text"]))
            return {}
        if name in ("loop_save", "loop_assign"):
            repo_ = store.repo(a.get("repo"))
            with brain.use(a.get("brain", "")):
                if name == "loop_save":
                    return loops.save(repo_, a["loop"])
                loop = next(x for x in loops.load(repo_) if x["id"] == a["loop"])
                node = next(n for n in loop["nodes"] if n["id"] == a["node"])
                text = loops.brief(loop, node)
            session = a.get("session") or self.act("new_session", {"repo": repo_})["id"]
            self.act("send", {"session": session, "text": text})
            return {"session": session}
        if name == "fire":
            branch = str(a["branch"])
            if not branch.startswith("gm/"):
                raise ValueError("not a worker branch")
            return {"stopped": scheduler.from_config(config.load(store.repo(a.get("repo")))).stop(branch)}
        if name == "new_session":
            return {"id": store.new_session(a.get("repo"), **({"game": a["game"]} if a.get("game") else {}))}
        if name == "send":
            text = str(a["text"]).strip()
            if text:
                store.get(a["session"]).send(text)
        elif name == "side_chat":
            parent = store.get(a["session"]).meta
            agent = a.get("agent") or None
            if agent and agent not in side.worktrees(parent["repo"]):
                raise ValueError("no worker checkout for that branch")
            title = "Talk: " + (agent.removeprefix("gm/") if agent else parent["title"])
            return {"id": store.new_session(parent["repo"], title[:60], parent=parent.get("parent") or parent["id"],
                                            agent=agent, game=parent.get("game", ""), brain=parent.get("brain", ""))}
        elif name == "brain_new":
            meta = store.get(a["session"]).meta
            if not str(a.get("name", "")).strip():
                raise ValueError("name the brain")
            meta["brain"] = brain.create(meta["repo"], a["name"])
            store.save(meta)
            return {"brain": meta["brain"]}
        elif name == "stop":
            store.get(a["session"]).stop()
        elif name == "role_model":
            root = Path(store.repo(a.get("repo")))
            if a["role"] not in config.load(root)["models"]:
                raise ValueError("no such role")
            if a.get("model") and a["model"] not in models.CHOICES or a.get("effort") and a["effort"] not in models.EFFORTS:
                raise ValueError("unknown model or effort")
            picks = read_json(root / ".gm" / "models.json", {})
            picks.setdefault(a["role"], {}).update({k: v for k, v in (("id", a.get("model")), ("effort", a.get("effort"))) if v})
            (root / ".gm").mkdir(exist_ok=True)
            write_json(root / ".gm" / "models.json", picks)
        elif name in ("rename", "settings"):
            meta = store.get(a["session"]).meta
            if name == "rename" and str(a["title"]).strip():
                meta["title"] = str(a["title"]).strip()[:60]
            if "brain" in a:
                if a["brain"] not in brain.names(meta["repo"]):
                    raise ValueError("no such brain in this project")
                meta["brain"] = a["brain"]
            if "auto" in a:
                meta["auto"] = bool(a["auto"])
                harness = store.get(a["session"]).harness
                if harness:  # turning it off must also hold for the turn already running
                    harness.auto = meta["auto"]
            if a.get("effort") in ("low", "medium", "high", "xhigh", "max"):
                meta.setdefault("lead", {})["effort"] = a["effort"]
            if a.get("model"):
                known = {m.get("id") for m in config.load(meta["repo"])["models"].values()}
                if a["model"] not in known and a["model"] not in models.CHOICES:
                    raise ValueError("model was not verified by gm setup")
                meta.setdefault("lead", {})["id"] = a["model"]
            store.save(meta)
        elif name == "delete":
            store.delete(a["session"])
        elif name == "add_repo":
            return {"path": store.add_repo(a["path"])}
        elif name == "pause_all":
            for repo in store.repos():
                scheduler.from_config(config.load(repo)).pause_all(bool(a["paused"]))
        elif name == "schedule_save":
            return self.schedules.save(a)
        elif name == "schedule_delete":
            self.schedules.delete(a["id"])
        elif name == "schedule_run":
            return {"id": self.schedules.run(a["id"])}
        elif name == "upload":
            repo = Path(store.repo(a.get("repo")))
            fname = re.sub(r"[^\w.-]", "-", Path(str(a["name"])).name).lstrip(".") or "file"
            dest = repo / ".gm" / "uploads" / fname
            dest.parent.mkdir(parents=True, exist_ok=True)
            data, n = base64.b64decode(a["data"]), 1
            while dest.exists() and dest.read_bytes() != data:  # an earlier message may point at it
                n += 1
                dest = dest.with_name(f"{Path(fname).stem}-{n}{Path(fname).suffix}")
            dest.write_bytes(data)
            return {"path": str(dest)}
        elif name == "terminal":
            return terminal(str(a["command"]), store.repo(a.get("repo")))
        elif name == "browser":
            args = {k: v for k, v in a.items() if k != "op"}
            return self.browser.call(a["op"], **args)
        else:
            raise KeyError(name)
        return {"ok": True}


def handler(app):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def reply(self, code, body, kind="application/json"):
            data = body if isinstance(body, bytes) else json.dumps(body, default=str).encode()
            self.send_response(code)
            for k, v in (("Content-Type", kind), ("Content-Length", str(len(data))),
                         ("Cache-Control", "no-store"), ("Content-Security-Policy", CSP),
                         ("Referrer-Policy", "no-referrer"), ("X-Content-Type-Options", "nosniff")):
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(data)

        def local(self):
            host = (self.headers.get("Host") or "").rsplit(":", 1)[0]  # blocks DNS rebinding
            return host in ("127.0.0.1", "localhost")

        def allowed(self, token):
            return self.local() and secrets.compare_digest((token or "").encode(), app.token.encode())

        def run(self, fn):
            try:
                out = fn()
                if isinstance(out, bytes):
                    return self.reply(200, out, "image/jpeg")
                self.reply(200, out)
            except PermissionError as e:
                self.reply(403, {"error": str(e)})
            except KeyError:
                self.reply(404, {"error": "not found"})
            except Exception as e:
                self.reply(400, {"error": str(e)})

        def do_GET(self):
            url = urlsplit(self.path)
            q = {k: v[0] for k, v in parse_qs(url.query).items()}
            if url.path == "/":
                if not self.allowed(q.get("t")):
                    return self.reply(403, {"error": "open the URL printed by `gm ui`"})
                return self.reply(200, (WEB / "index.html").read_bytes(), TYPES[".html"])
            if url.path in ("/sfmono", "/sfmono-medium", "/sfmono-semibold", "/sfmono-bold") and self.local():
                fonts, face = appstate.home() / "fonts", url.path.partition("-")[2]
                face = fonts / f"SFMono-{face.title()}.otf"  # only `yak font` fetches these; else Regular
                font = face if face.is_file() else next(iter(sorted(fonts.glob("sfmono.*"))), None)
                return self.reply(200, font.read_bytes(), "font/otf") if font else self.reply(204, b"", "font/otf")  # none added: not an error
            if url.path in ("/style.css", "/app.js", "/logo.svg", "/dashboard.js", "/dashboard.css",
                            "/yak.js", "/yak.webp", "/yak.json", "/loops.js", "/loops.css", "/code.js", "/code.css", "/picker.js",
                            "/floor.js", "/floor.css") and self.local():  # static, holds no secrets
                f = WEB / url.path[1:]
                return self.reply(200, f.read_bytes(), TYPES[f.suffix])
            if not self.allowed(self.headers.get("X-Token")):
                return self.reply(403, {"error": "forbidden"})
            self.run(lambda: app.get(url.path, q))

        def do_POST(self):
            if not self.allowed(self.headers.get("X-Token")):
                return self.reply(403, {"error": "forbidden"})
            size = int(self.headers.get("Content-Length") or 0)
            if size > 15_000_000:
                return self.reply(413, {"error": "too large"})
            name = urlsplit(self.path).path.removeprefix("/api/")
            self.run(lambda: app.act(name, json.loads(self.rfile.read(size) or b"{}")))
    return Handler


def app_browser():
    """A Chromium-family browser that can open the page as its own window, or None."""
    names = ["google-chrome", "chromium", "microsoft-edge",
             "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"]
    if os.name == "nt":  # Windows browsers are not on PATH
        roots = [os.environ.get(v) for v in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA")]
        names += [os.path.join(root, *exe) for exe in (("Google", "Chrome", "Application", "chrome.exe"),
                                                       ("Microsoft", "Edge", "Application", "msedge.exe"))
                  for root in roots if root]
    return next((c for c in names if shutil.which(c)), None)


def serve(repo, port=8765, open_browser=True, window=False, talk=False):
    app = App(repo)
    server = ThreadingHTTPServer(("127.0.0.1", port), handler(app))
    app.browser.blocked_port = server.server_port
    threading.Thread(target=app.schedules.loop, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}/?t={app.token}"
    print(f"Yak: {url}\nCtrl-C to quit", flush=True)
    if window:
        chrome = app_browser()
        if chrome:
            subprocess.Popen([chrome, f"--app={url}"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            webbrowser.open(url)
    elif open_browser:
        webbrowser.open(url)
    try:
        if talk:
            from . import voice
            overlay = voice.start(app)  # tkinter needs the main thread, so the server moves off it
            threading.Thread(target=server.serve_forever, daemon=True).start()
            print(f"Hold {voice.keys()['talk']} to talk.", flush=True)
            return overlay.run()
        server.serve_forever()
    except KeyboardInterrupt:
        return 0
