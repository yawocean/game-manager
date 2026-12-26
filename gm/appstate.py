"""What the app remembers: repos, sessions, scheduled tasks. Plain JSON under ~/.config/gm."""
import os, re, secrets, shutil, subprocess, threading, time
from pathlib import Path

from . import freedom, brain, claude, config, scheduler, side, setup
from .harness import Harness, Revision, TURN
from .util import read_json, write_json, git


def home():
    return Path(os.environ.get("GM_HOME") or Path.home() / ".config" / "gm")


class RepoLock:
    """Held while a job runs; released while waiting for the owner so other sessions can work."""

    def __init__(self, lock, stopped=lambda: False):
        self.lock, self.stopped, self.held = lock, stopped, False

    def __enter__(self):
        while not self.lock.acquire(timeout=0.3):
            if self.stopped():  # Stop must also reach a job still waiting for its turn
                raise RuntimeError("stopped while waiting for another session's job")
        self.held = True

    def __exit__(self, *_):
        if self.held:  # never release a lock another session now holds
            self.held = False
            self.lock.release()


# A reply must not stop a worker unless the owner actually asks to change the work.
# Unfamiliar phrasing can always be made explicit with /steer.
STEER_ACTION = r"add|adjust|aim|animate|build|change|create|cut|don't|edit|fix|keep|make|move|redo|remove|rename|replace|revert|save|set|skip|switch|try|use"
STEER_CLAUSE = re.compile(
    r"(?:^|[.!?;,]\s*)(?:(?:wait|actually|instead|please|hey)\b[ ,:]*)*"
    r"(?:(?:can|could|would|will) you (?:please )?|(?:i want you to|let's) )?"
    r"(?:" + STEER_ACTION + r")\b")
ACKNOWLEDGMENT = re.compile(r"(?:thanks(?: so much)?|thank you|thx|got it|ok(?:ay)?|cool|nice|sounds good)[!.]*")


class Runner:
    """One session: its own Harness, its own thread, its own approval queue."""

    def __init__(self, store, meta):
        self.store, self.meta = store, meta
        self.pending, self.busy, self.question = [], False, None
        self.answer, self.stopping, self.stops = None, False, 0
        self.cond = threading.Condition()
        self.harness, self.thread = None, None
        self.revision = None
        self.active_since = None
        self._progress_cache = (None, 0, "")

    def add(self, kind, text, **data):
        with self.store.lock:
            self.meta["events"].append({"kind": kind, "text": str(text), "t": time.time(), **data})
            self.meta["updated"] = time.time()
            self.store.save(self.meta)

    def status(self):
        if self.question:
            return "waiting"
        if self.busy or self.pending or (self.harness and self.harness.running()):
            return "working"
        return self.meta.get("status", "idle")

    def _harness(self):
        if not self.harness:
            h = Harness(self.meta["repo"], ask=self.ask, say=lambda t: self.add("gm", t) if self.harness is None or self.harness.current() else None)
            h.session = self.meta.get("lead_session")
            h.report = lambda kind, **data: self.add(kind, "", **data)
            h.lock = RepoLock(self.store.repo_lock(self.meta["repo"]), lambda: self.stopping)
            h.background = True
            self.harness = h
        self.harness.cfg = config.load(self.meta["repo"])  # `gm setup` may have run since
        lead = self.harness.cfg["models"]["lead"]
        lead.update({k: v for k, v in self.meta.get("lead", {}).items() if v})
        if freedom.workers():  # in Yak the owner's workers are always allowed, unless set to limited
            self.harness.cfg.data["pool"]["allow_model_credentials"] = True
        self.harness.auto = self.meta.get("auto", False) or freedom.on()
        self.harness.game = self.meta.get("game", "")
        return self.harness

    def ask(self, question):
        with self.cond:
            self.question, self.answer = question.strip(), None
            self.add("ask", self.question)
            lock = self.harness.lock
            released = lock.held
            if released:
                lock.__exit__()
            while self.answer is None:
                self.cond.wait()
            self.question = None
        if released:
            lock.__enter__()
        return self.answer

    def cloud(self, text):
        """Hand the request to a Claude Code cloud session, which works from the GitHub copy."""
        self.add("you", text)
        env = {k: v for k, v in os.environ.items() if k not in claude.API_KEY_VARS}
        try:
            done = subprocess.run([claude.binary(), "--cloud", text], cwd=self.meta["repo"], env=env, text=True,
                                  capture_output=True, stdin=subprocess.DEVNULL, timeout=180)
        except (OSError, subprocess.TimeoutExpired) as e:
            return self.add("error", f"cloud session not started: {e}")
        out = (done.stdout + done.stderr).strip()[-1500:]
        self.add("gm" if done.returncode == 0 else "error", out or "no answer from claude")

    def send(self, text):
        self.add("you", text)
        if self.meta["title"] == "New session" and not text.startswith("/"):
            self.meta["title"] = text.strip().splitlines()[0][:60]
        with self.cond:
            yes_no = self.question and "[y/n]" in self.question.lower()
            if self.question and self.answer is None and (not yes_no or text.strip().lower() in ("y", "n", "yes", "no")):
                self.answer = text
                self.cond.notify_all()
                return
        # Mid-task messages must not go through the front desk or sit behind the old job.
        command = text.strip().lower()
        if self.revision and not self.busy and not self.pending and not (self.harness and self.harness.running()):
            self.revision = None
            self.active_since = None
        if self.revision and not self.meta.get("parent"):
            if re.fullmatch(r"(?:/status|status|progress|what(?:'s| is) (?:the )?(?:progress|status|happening|going on)|what are you (?:doing|working on)|how(?:'s| is) it going)[?!.]*", command):
                self.add("progress", self.progress(fresh=True))
                return
            if ACKNOWLEDGMENT.fullmatch(command):
                self.add("progress", "Got it. I’m keeping the current task running.")
                return
            explicit = re.match(r"^/steer\s+(.+)", text.strip(), re.I | re.S)
            if explicit or (not command.startswith("/") and STEER_CLAUSE.search(command)):
                correction = explicit[1] if explicit else text
                with self.cond:
                    old = self.revision
                    if old:
                        old.supersede()
                        r = Revision(old.original, (*old.updates, correction))
                        self.revision = r
                        self.pending = [p for p in self.pending if not isinstance(p, Revision)]
                        self.pending.insert(0, r)
                        # A correction is not approval to run or merge the superseded plan.
                        if self.question:
                            self.answer = "n"
                        self.add("steer", "Got it. I’m replacing the old instructions with your update.")
                        if self.thread and self.busy:
                            claude.cancel(self.thread.ident)
                        self.cond.notify_all()
                        return
            elif not command.startswith("/"):
                if re.match(r"^(?:which|what|where|when|how|why|is|are|did|do|can|could)\b", command):
                    self.add("progress", self.progress(fresh=True) +
                             "\nI haven’t changed the task. To give a new instruction, use /steer.")
                else:
                    self.add("progress", "I’m keeping the task running. If that’s a correction, send it with /steer.")
                return
        if re.match(r"^/steer(?:\s|$)", command):
            self.add("progress", "Use /steer followed by a correction while a task is running.")
            return
        if self.store.front and not text.startswith("/") and not self.meta.get("parent"):
            threading.Thread(target=self.greet, args=(text,), daemon=True).start()
        else:
            self.queue(text)

    def greet(self, text):
        """Answer at once if it is only talk; else say so and give it to the Lead."""
        stops = self.stops
        reply = self.store.front.answer(self, text)
        if stops != self.stops:  # Stop was pressed while we were reading it
            return
        if reply:
            self.add("gm", reply)
            with self.store.lock:  # the Lead hears about it on its next turn
                self.meta.setdefault("notes", []).append(f"(front desk) owner said: {text[:200]} | told: {reply[:200]}")
        else:
            self.add("gm", "On it. You can keep talking to me." if not self.busy else
                     "Got it. The Lead will take that next.")
            self.queue(text)

    def queue(self, text):
        with self.cond:
            item = text
            if not text.startswith("/") and not self.meta.get("parent"):
                item = Revision(text)
                if self.revision is None:
                    self.revision = item
            self.pending.append(item)
            self.cond.notify_all()
            if not self.thread:
                self.thread = threading.Thread(target=self.work, daemon=True)
                self.thread.start()

    def work(self):
        while True:
            with self.cond:
                while not self.pending:
                    self.cond.wait()
                item = self.pending.pop(0)
                revision = item if isinstance(item, Revision) else None
                self.busy, self.stopping = True, False
                if revision:
                    self.revision = revision
                    self.active_since = time.time()
                line = revision.prompt() if revision else item
            token = TURN.set(revision)
            try:
                if self.meta.get("parent"):
                    self.side_turn(line)
                    continue
                h = self._harness()
                before, auto = len(self.meta["events"]), h.auto
                with self.store.lock:
                    notes = self.meta.get("notes") if not line.startswith("/") else None
                    line = side.with_notes(self.meta, line)
                last, h.last_reply = h.last_reply, None if notes else h.last_reply
                with brain.use(self.meta.get("brain", "")):
                    h.handle(line)
                if notes and h.last_reply is None:  # the Lead never answered: keep the owner's decisions
                    h.last_reply = last
                    with self.store.lock:
                        self.meta["notes"] = notes + self.meta["notes"]
                if line.split()[0] == "/auto" and h.auto != auto:
                    self.meta["auto"] = h.auto
                failed = any(e["text"].startswith(("error:", "failed:", "subscription usage limit")) for e in self.meta["events"][before:])
                self.meta["lead_session"] = h.session
                if not revision or not revision.cancelled.is_set():
                    self.meta["status"] = "error" if failed else "done"
            except Exception as e:
                if not revision or not revision.cancelled.is_set():
                    self.add("gm", f"error: {e}")
                    self.meta["status"] = "error"
            finally:
                TURN.reset(token)
                with self.cond:
                    self.busy = False
                    if self.revision is revision and not (self.harness and self.harness.running()):
                        self.revision = None
                        self.active_since = None
                    self.store.save(self.meta)

    def side_turn(self, line):
        data = side.reply(self.meta, line)
        self.add("gm", data["reply"])
        note = data["note_for_lead"].strip()
        parent = self.store.runners.get(self.meta["parent"])
        if note and parent:
            who = self.meta.get("agent") or "this session"
            with self.store.lock:
                parent.meta.setdefault("notes", []).append(f"({who}) {note}")
                self.store.save(parent.meta)
            self.add("gm", f"  · passed to the Lead: {note}")
        self.meta["status"] = "done"

    def progress(self, fresh=False):
        revision, sampled, text = self._progress_cache
        if not fresh and revision is self.revision and time.monotonic() - sampled < 1.5:
            return text
        text = self._read_progress()
        self._progress_cache = (self.revision, time.monotonic(), text)
        return text

    def _read_progress(self):
        """Report the last thing we actually observed, never an invented percent complete."""
        from .floor import last_event
        r = self.revision
        repo = self.meta["repo"]
        updates = []
        if r:
            with r.lock:
                branches = tuple(r.branches)
            jobs = scheduler.from_config(config.load(repo)).snapshot()["jobs"]
            for branch in sorted(branches):
                jid = branch.removeprefix("gm/")
                attempts = [j for j in jobs.values() if j.get("branch") == branch]
                state = (attempts[-1] if attempts else jobs.get(jid, {})).get("state")
                if not state:
                    continue
                hit = last_event(config.load(repo).state / "guests" / jid / "artifacts" / "events.jsonl")
                detail = " ".join(str(hit.get(k) or "") for k in ("tool", "target")).strip()
                updates.append(f"{jid.split('/')[-1]}: {state}" + (f" · last action: {detail[:140]}" if detail else ""))
        if updates:
            return "\n".join(updates[:8])
        last = next((e["text"].strip() for e in reversed(self.meta["events"])
                     if e["kind"] == "gm" and e["t"] >= (self.active_since or 0)
                     and not e["text"].startswith(("  start", "  done"))), "")
        return f"Last update: {last[:260]}" if last else "The agent is still working. It hasn’t reported a new action yet."

    def stop(self):
        with self.cond:
            self.pending.clear()
            if self.revision:
                self.revision.supersede()
                self.revision = None
            self.stopping = True
            self.stops += 1
        if self.thread:
            claude.cancel(self.thread.ident)
        if self.harness:
            sched = scheduler.from_config(self.harness.cfg)
            for branch in self.harness.jobs:
                sched.stop(branch)
        with self.cond:
            if self.question:
                self.answer = "n"
                self.cond.notify_all()
        self.add("gm", "stop requested")


class Store:
    def __init__(self, repo=None):
        self.dir = home()
        (self.dir / "sessions").mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.runners, self.locks = {}, {}
        self.front = None  # the app sets one up; without it every message goes to the Lead
        self.settings = read_json(self.dir / "app.json", {"repos": []})
        self.default = self.add_repo(repo) if repo else None  # the repo Yak was opened on
        for path in (self.dir / "sessions").glob("*.json"):
            meta = read_json(path)
            self.runners[meta["id"]] = Runner(self, meta)

    def repo_lock(self, repo):
        with self.lock:
            return self.locks.setdefault(repo, threading.Lock())

    def add_repo(self, path):
        root = Path(path).expanduser().resolve()
        if not (root / ".git").exists() or not (root / "gm.toml").is_file():
            raise ValueError(f"{root} is not a gm repo: run `gm init` there first")
        if str(root) not in self.settings["repos"]:
            self.settings["repos"].append(str(root))
            write_json(self.dir / "app.json", self.settings)
        return str(root)

    def add_folder(self, where):
        """A folder on this computer, or a GitHub address to clone first. Adds Yak's own files
        beside yours and commits only those."""
        where = where.strip()
        if re.match(r"(https://|git@)[\w.@:/~-]+$", where):
            name = re.sub(r"\.git$", "", where.rstrip("/").rsplit("/", 1)[-1])
            root = self.dir / "repos" / (brain.slug(name) or "repo")
            if not root.exists():
                root.parent.mkdir(parents=True, exist_ok=True)
                git(self.dir, "clone", "--", where, str(root))
        else:
            root = Path(where).expanduser()
            if not root.is_dir():
                raise ValueError(f"no folder at {root}")
        root = root.resolve()
        if root == Path.home() or root.parent == root:
            raise ValueError("pick a project folder, not your home folder or a whole drive")
        if not (root / "gm.toml").is_file():
            setup.init(root)
        return self.add_repo(str(root))

    def repos(self):
        """Registered repos still on disk; one moved folder must not stop the app."""
        return [r for r in self.settings["repos"] if (Path(r) / "gm.toml").is_file()]

    def repo(self, path=None):
        """Only registered repos are reachable through the app."""
        known = self.repos()
        path = path or (self.default if self.default in known else known[0] if known else None)
        if path not in known:
            raise PermissionError("unknown repo")
        return path

    def save(self, meta):
        with self.lock:
            if meta["id"] in self.runners:
                write_json(self.dir / "sessions" / f"{meta['id']}.json", meta)

    def new_session(self, repo, title="New session", **extra):
        repo, game = self.repo(repo), str(extra.pop("game", "")).strip()[:40]
        with self.lock:  # two quick clicks must not open the same game twice
            if game and not extra.get("parent"):
                key = brain.slug(game)
                if not extra.get("scheduled") and any(
                        r.meta["repo"] == repo and r.meta.get("game") == key and not r.meta.get("parent")
                        and not r.meta.get("scheduled") for r in self.runners.values()):
                    raise ValueError(f"{game} already has a session: each session is for a different game")
                extra.update(game=key, brain=brain.create(repo, game))
                title = game if title == "New session" else title
            meta = {"id": secrets.token_hex(6), "repo": repo, "title": title, "events": [],
                    "updated": time.time(), "status": "idle", **extra}
            self.runners[meta["id"]] = Runner(self, meta)
            self.save(meta)
        return meta["id"]

    def get(self, sid):
        return self.runners[sid]

    def delete(self, sid):
        runner = self.runners[sid]
        if runner.busy:
            raise RuntimeError("stop the session first")
        with self.lock:
            for gone in [sid, *(i for i, r in self.runners.items() if r.meta.get("parent") == sid)]:
                del self.runners[gone]
                if self.front:
                    self.front.close(gone)
                (self.dir / "sessions" / f"{gone}.json").unlink(missing_ok=True)

    def listing(self):
        out = []
        for repo in self.repos():
            rows = sorted((r for r in list(self.runners.values()) if r.meta["repo"] == repo),
                          key=lambda r: -r.meta["updated"])
            out.append({"path": repo, "name": Path(repo).name, "sessions": [
                {"id": r.meta["id"], "title": r.meta["title"], "status": r.status(),
                 "scheduled": r.meta.get("scheduled", False), "auto": r.meta.get("auto", False),
                 "lead": r.meta.get("lead", {}), "parent": r.meta.get("parent"), "game": r.meta.get("game", ""),
                 "brain": r.meta.get("brain", ""), "updated": r.meta["updated"]} for r in rows]})
        return out

    def search(self, query):
        q, hits = query.lower().strip(), []
        for r in list(self.runners.values()):
            for e in [{"text": r.meta["title"]}, *r.meta["events"]]:
                i = e["text"].lower().find(q)
                if q and i >= 0:
                    hits.append({"session": r.meta["id"], "title": r.meta["title"],
                                 "snippet": e["text"][max(0, i - 40):i + 80]})
                    break
        return hits[:30]


class Schedules:
    """Runs while the app is open. Each run is a new session; merges still ask the owner."""

    def __init__(self, store, clock=time.time):
        self.store, self.clock = store, clock
        self.path = store.dir / "schedules.json"

    def all(self):
        return read_json(self.path, [])

    def next_time(self, task, after):
        if task["kind"] == "every":
            return after + task["minutes"] * 60
        hour, minute = map(int, task["at"].split(":"))
        day = time.localtime(after)
        on = lambda d: time.mktime((day.tm_year, day.tm_mon, day.tm_mday + d, hour, minute, 0, 0, 0, -1))
        return on(0) if on(0) > after else on(1)  # calendar day, so a clock change keeps the time

    def save(self, data):
        task = {"id": data.get("id") or secrets.token_hex(4), "title": str(data["title"]).strip()[:60],
                "prompt": str(data["prompt"]).strip(), "repo": self.store.repo(data.get("repo")),
                "kind": data["kind"], "enabled": bool(data.get("enabled", True)),
                "auto": bool(data.get("auto", False)), "last_run": data.get("last_run"),
                "game": str(data.get("game", "")).strip()[:40]}
        if not task["title"] or not task["prompt"]:
            raise ValueError("title and prompt are required")
        if task["game"] and brain.slug(task["game"]) not in brain.names(task["repo"]):
            raise ValueError(f"{task['game']} is not a game in {Path(task['repo']).name}")
        if task["kind"] == "every":
            task["minutes"] = int(data["minutes"])
            if task["minutes"] < 5:
                raise ValueError("minimum interval is 5 minutes")
        elif task["kind"] == "daily" and re.fullmatch(r"([01]?\d|2[0-3]):[0-5]\d", data.get("at", "")):
            task["at"] = data["at"]
        else:
            raise ValueError("kind must be 'every' or 'daily' with HH:MM")
        task["next_run"] = self.next_time(task, self.clock())
        with self.store.lock:
            tasks = self.all()  # edits stay in place, so the list does not jump
            known = any(t["id"] == task["id"] for t in tasks)
            write_json(self.path, [task if t["id"] == task["id"] else t for t in tasks] + ([] if known else [task]))
        return task

    def delete(self, task_id):
        with self.store.lock:
            write_json(self.path, [t for t in self.all() if t["id"] != task_id])

    def run(self, task_id):
        with self.store.lock:
            tasks = self.all()
            task = next(t for t in tasks if t["id"] == task_id)
            now = self.clock()
            task.update(last_run=now, next_run=self.next_time(task, now))
            write_json(self.path, tasks)
        sid = self.store.new_session(task["repo"], task["title"], scheduled=True, auto=task["auto"],
                                     game=task.get("game", ""))
        self.store.get(sid).send(task["prompt"])
        return sid

    def tick(self):
        busy = {r.meta["title"] for r in list(self.store.runners.values()) if r.busy or r.question}
        return [self.run(t["id"]) for t in self.all()
                if t["enabled"] and t["next_run"] <= self.clock() and t["title"] not in busy]

    def loop(self):
        while True:
            try:
                self.tick()
            except Exception as e:  # one bad task must not end scheduling
                print(f"schedule error: {e}")
            time.sleep(20)
