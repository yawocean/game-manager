"""The front desk: a small model kept running, so the owner gets an answer in seconds while the Lead
and workers carry on. It can only talk. Anything that needs work goes to the Lead."""
import threading

from . import brain, config, reports, scheduler, voice
from .util import git, read_json

SYSTEM = """You are Yak, the owner's assistant at the front desk. You cannot read files, run anything
or change anything. You get the recent chat and what the workers are doing, then the owner's new
message. You also get this session's worker tasks and reports, its project memory and latest
commits. If you can answer truthfully from those (small talk, what is happening, who is doing what,
what was finished, what the project notes say, how to use Yak), answer in at most four short plain sentences. Otherwise, and for any request
to make, fix, check, look up or change something, reply with exactly TASK and nothing else. Never
claim work is done unless the chat says so. If unsure, reply TASK."""


def knows(runner):
    """What this session has going on: its own tasks, their reports, its brain, what has landed."""
    repo, parts = runner.meta["repo"], []
    try:
        cfg = config.load(repo)
        jobs = scheduler.from_config(cfg).snapshot()["jobs"]
        mine = set(runner.harness.jobs) if runner.harness else set()
        work = []
        plans = sorted((cfg.state / "plans").glob("*.json"), key=lambda p: p.stat().st_mtime)
        for path in plans[-6:]:
            for t in read_json(path)["tasks"]:
                branch = f"gm/{path.stem}/{t['id']}"
                ours = branch in mine or any(f"assets/{runner.meta.get('game')}/" in p for p in t.get("owned_paths", []))
                if mine and not ours:  # another session's crew
                    continue
                state = jobs.get(f"{path.stem}/{t['id']}", {}).get("state", "planned")
                line = f"- {t['id']} ({t.get('role', 'worker')}, {state}): {t['brief'].split(chr(10) * 2)[0][:300]}"
                report = reports.text(cfg, branch)
                work.append(line + (f"\n  report: {report[:400]}" if report else ""))
        parts.append("Worker tasks, newest last:\n" + ("\n".join(work[-8:]) or "none"))
        with brain.use(runner.meta.get("brain", "")):
            pages = sorted(brain.pages(repo).values(), key=lambda p: p["path"].stat().st_mtime)[-12:]
        parts.append("Project memory:\n" + "\n".join(f"- {p['title']}: {p['summary'][:160]}" for p in pages))
        parts.append("Latest commits:\n" + git(repo, "log", "--oneline", "-8"))
    except (OSError, ValueError, KeyError, RuntimeError) as e:  # still answer from the chat
        parts.append(f"(some project state could not be read: {e})")
    return "\n".join(parts)[-6000:]


class Front:
    """One front desk for each session, so none of them mixes up another's project."""

    def __init__(self, app, warm=None):
        self.app, self.fixed = app, warm
        self.desks, self.spare, self.lock = {}, None, threading.Lock()

    def make(self):
        if self.fixed:
            return self.fixed
        warm = voice.Warm(self.app, "utility", SYSTEM)
        warm.wait, warm.limit = 20, 4  # each message carries its context, so keep the history short
        return warm

    def start(self):
        """Keep one desk warm, so a session's first message does not wait for it."""
        try:
            warm = self.make()
            if not self.fixed:
                warm.start()
            with self.lock:
                self.spare = warm
        except Exception as e:  # without it, messages simply go straight to the Lead
            print(f"front desk off: {e}", flush=True)

    def desk(self, session):
        with self.lock:
            if session not in self.desks:
                warm, self.spare = self.spare, None
                self.desks[session] = (warm or self.make(), threading.Lock())
                if warm and not self.fixed:
                    threading.Thread(target=self.start, daemon=True).start()
            return self.desks[session]

    def close(self, session):
        with self.lock:
            desk = self.desks.pop(session, None)
        if desk and hasattr(desk[0], "close"):
            desk[0].close()

    def context(self, runner):
        said = [f"{'owner' if e['kind'] == 'you' else 'yak'}: {e['text'][:300]}" for e in list(runner.meta["events"])
                if e["kind"] in ("you", "gm") and not e["text"].startswith("  ")][-10:]
        lead = "the Lead is working on an earlier request" if runner.busy else "the Lead is free"
        return (f"Session: {runner.meta.get('title')} (project {runner.meta.get('game') or 'this folder'}); {lead}.\n"
                f"{knows(runner)}\nRecent chat:\n" + "\n".join(said))

    def answer(self, runner, text):
        """What to say now, or None when the Lead has to take it."""
        try:
            warm, lock = self.desk(runner.meta["id"])
            with lock:
                reply = warm.ask(f"{self.context(runner)}\n\nOwner's new message:\n{text}", lambda piece: None)
        except Exception as e:
            print(f"front desk: {e}", flush=True)
            return None
        reply = (reply or "").strip()
        return None if not reply or reply.upper().startswith("TASK") else reply
