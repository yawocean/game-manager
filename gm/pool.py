"""Worker runner ("process" backend) and the broker that imports results.

This is NOT a VM: the guest gets its own tree (no .git), HOME, scrubbed environment and
process group, but runs as the same user and can reach the host filesystem and network."""
import json, os, shutil, subprocess, sys, time
from pathlib import Path

from . import osproc
from . import gates, improve, quota, worktrees
from .config import TOOL_ROOT
from .util import atomic_write, export_tree, file_digest, git, under, write_json


LOGIN_VARS = {"HOME", "USER", "LOGNAME", "SHELL", "TERM", "TMPDIR", "ANTHROPIC_BASE_URL",
              "HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY", "http_proxy", "https_proxy", "no_proxy",
              "NODE_EXTRA_CA_CERTS", "SSL_CERT_FILE", "GM_CLAUDE_BIN"}
# Windows programs do not start without these; the login lives under USERPROFILE/APPDATA.
WINDOWS_VARS = ("SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "PATHEXT", "TEMP", "TMP",
                "NUMBER_OF_PROCESSORS", "PROGRAMFILES", "PROGRAMDATA")
WINDOWS_LOGIN_VARS = ("USERPROFILE", "USERNAME", "APPDATA", "LOCALAPPDATA", "HOMEDRIVE", "HOMEPATH")
LOGIN_PREFIXES = ("CLAUDE", "XDG_")


class Guest:
    def __init__(self, cfg, job, task, base):
        self.cfg, self.task, self.base = cfg, task, base
        self.root = cfg.state / "guests" / job / task.id
        self.src, self.artifacts = self.root / "src", self.root / "artifacts"
        if self.root.exists():
            self.root.rename(self.root.with_name(f"{task.id}.{time.time_ns()}"))  # keep, don't wipe
        export_tree(cfg.repo, base, self.src)
        # as handed over: line-ending settings can make the bytes differ from git's copy
        self.before = {p.relative_to(self.src).as_posix(): file_digest(p)
                       for p in self.src.rglob("*") if p.is_file() and not p.is_symlink()}
        self.artifacts.mkdir()
        (self.root / "home").mkdir()
        write_json(self.root / "brief.json",
                   {**task.__dict__, "known_pitfalls": improve.pitfalls(cfg.repo),
                    "pass_gates": gates.commands(cfg.repo)})

    def env(self):
        names = ("PATH", "LANG", "GM_MODEL_CALLS", "GM_HOME", *(WINDOWS_VARS if osproc.WINDOWS else ()))
        keep = {k: os.environ[k] for k in names if k in os.environ}
        env = {**keep, "HOME": str(self.root / "home"), "GM_ARTIFACTS": str(self.artifacts),
               "PYTHONPATH": str(TOOL_ROOT), "GM_CONFIG": str(self.cfg.path),
               "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUTF8": "1", "GM_REPO": str(self.cfg.repo)}
        if osproc.WINDOWS:
            env["USERPROFILE"] = env["HOME"]
        if self.is_model_worker():
            env.setdefault("GM_HOME", str(quota.root().parent))
            # Claude Code finds its login through these (keychain lookup needs USER). API keys
            # and unrelated host secrets stay out.
            env.update({k: v for k, v in os.environ.items()
                        if k in LOGIN_VARS or k.startswith(LOGIN_PREFIXES)
                        or (osproc.WINDOWS and k in WINDOWS_LOGIN_VARS)})
        if os.environ.get("GM_BLENDER_PYTHON"):
            env["GM_BLENDER_PYTHON"] = os.environ["GM_BLENDER_PYTHON"]
        return env

    def is_model_worker(self):
        return "gm.worker" in self.task.command

    def argv(self):
        if self.is_model_worker() and not self.cfg["pool"]["allow_model_credentials"]:
            raise RuntimeError(f"{self.task.id}: model workers not allowed; run `gm setup`")
        if self.task.command:
            return [sys.executable if a == "{python}" else a for a in self.task.command]
        raise RuntimeError(f"{self.task.id}: empty command; model workers run via gm.worker")

    def spawn(self):
        argv = self.argv()
        env = self.env()
        log = open(self.artifacts / "worker.log", "wb")
        return subprocess.Popen(argv, cwd=self.src, env=env, stdout=log, stderr=log,
                                **osproc.new_group())

    def changes(self):
        """Files the guest added or modified, relative to base."""
        base = dict()
        for line in git(self.cfg.repo, "ls-tree", "-r", self.base).splitlines():
            meta, path = line.split("\t", 1)
            if not meta.startswith("160000"):  # a nested git folder is not a file a worker can change
                base[path] = meta.split()[2]
        out, present = [], set()
        for p in sorted(self.src.rglob("*")):
            rel = p.relative_to(self.src).as_posix()
            if p.is_symlink():
                if rel not in base:
                    raise PermissionError(f"symlink from guest refused: {rel}")
                present.add(rel)
            elif p.is_file() and "__pycache__" not in rel and not rel.startswith("scratch/") and not rel.endswith(".blend1") and not rel.startswith("gate-build."):
                present.add(rel)
                if self.before.get(rel) != file_digest(p) and git(self.cfg.repo, "hash-object", "--no-filters", str(p)) != base.get(rel):
                    out.append(rel)
        deleted = sorted(set(base) - present)
        return out, deleted


def broker_import(cfg, job, guest):
    """Copy approved changes into the task's branch. Out-of-scope writes reject the whole result."""
    task = guest.task
    changed, deleted = guest.changes()
    bad = [p for p in changed + deleted if not under(p, task.owned_paths)]
    if bad:
        raise PermissionError(f"{task.id} wrote outside its scope: {bad}")
    missing = [a for a in task.artifacts if not (guest.src / a).is_file()]
    if missing:
        raise FileNotFoundError(f"{task.id} did not produce {missing}")
    if not changed and not deleted:
        raise RuntimeError(f"{task.id} produced no change")
    branch, wt = worktrees.add(cfg, job, task.id, guest.base)
    for rel in changed:
        (wt / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(guest.src / rel, wt / rel)
    for rel in deleted:
        (wt / rel).unlink()
    git(wt, "add", "-A", "--", *changed, *deleted)
    git(wt, "commit", "-q", "-m", f"{job}: {task.id}")
    return branch, git(wt, "rev-parse", "HEAD")


def dispatch(cfg, sched, job, tasks, base, say=print, poll=0.1, cancelled=lambda: False):
    """Run independent tasks in parallel; a task starts once its deps have imported.
    A dependent task sees the same pinned base plus its deps' artifacts."""
    results, running, pending = {}, {}, {t.id: t for t in tasks}
    began, parked, attempts = {}, {}, {}
    announced, last_hold = False, None
    def lease(tid):
        attempt = attempts.get(tid, 0)
        return f"{job}/{tid}" + (f"~{attempt}" if attempt else "")

    while pending or running:
        if cancelled():
            quota.clear(job)
            if not announced:
                say("Stopping the superseded workers; their worktrees stay available.")
                announced = True
            for tid in tuple(pending):
                sched.stop(f"gm/{job}/{tid}")
                results[tid] = {"ok": False, "error": "stopped"}
                del pending[tid]
            for tid, (proc, guest, jid, t0) in list(running.items()):
                if proc.poll() is None:
                    sched.stop(f"gm/{job}/{tid}")
                if proc.poll() is not None:
                    sched.exited(jid, ok=False)
                    del running[tid]
                    results[tid] = {"ok": False, "error": "stopped"}
            if running:
                time.sleep(poll)
            continue
        hold = quota.block()
        held = [tid for tid, t in pending.items() if "gm.worker" in t.command] if hold else []
        marker = (hold["resume_at"], tuple(held)) if held else None
        if marker != last_hold:
            if held:
                quota.schedule(job, repo=cfg.repo, tasks=held, hold=hold)
                resume_at = hold["resume_at"]
                reset = time.strftime("%b %d %H:%M %Z", time.localtime(resume_at)) if resume_at else "not reported"
                say(f"Usage safeguard: {len(held)} worker task(s) saved or queued. Provider reset: {reset}.")
            else:
                quota.clear(job)
            last_hold = marker
        for tid, t in list(pending.items()):
            if cancelled():
                break
            failed = [d for d in t.deps if results.get(d, {}).get("ok") is False]
            if failed:
                results[tid] = {"ok": False, "error": f"blocked by {failed}: {t.if_blocked}"}
                del pending[tid]
                continue
            if not all(d in results for d in t.deps):
                continue
            jid = lease(tid)
            if tid in held:
                if sched.state_of(jid) in ("queued", "granted"):
                    sched.stop(f"gm/{job}/{tid}")
                    attempts[tid] = attempts.get(tid, 0) + 1
                continue
            state = sched.state_of(jid)
            if state not in ("queued", "granted"):
                if state in ("stopped", "expired"):
                    results[tid] = {"ok": False, "error": state}
                    del pending[tid]
                    continue
                sched.submit(jid, dict(t.resources), branch=f"gm/{job}/{tid}")
                state = sched.state_of(jid)
            if state != "granted":
                continue
            del pending[tid]
            began[tid] = time.monotonic()
            try:
                existing = parked.pop(tid, None)
                guest = existing or Guest(cfg, job, t, base)
                for d in (() if existing else t.deps):
                    for a in results[d]["artifacts"]:
                        (guest.src / a).parent.mkdir(parents=True, exist_ok=True)
                        shutil.copyfile(results[d]["guest_src"] / a, guest.src / a)
                proc = guest.spawn()
            except Exception as e:
                sched.started(jid, -1)
                sched.exited(jid, ok=False)
                results[tid] = {"ok": False, "error": str(e)}
                continue
            sched.started(jid, proc.pid)
            say(f"  start {jid} pid={proc.pid}")
            running[tid] = (proc, guest, jid, time.monotonic())
        for tid, (proc, guest, jid, t0) in list(running.items()):
            if cancelled():
                break
            events = guest.artifacts / "events.jsonl"
            if sched.state_of(jid) == "running":
                sched.heartbeat(jid, events.stat().st_size if events.exists() else None)
            if sched.snapshot()["paused"]:
                t0 = time.monotonic()  # Pause All must not burn a worker's timeout
                running[tid] = (proc, guest, jid, t0)
            code = proc.poll()
            if code is None:
                if time.monotonic() - t0 > guest.task.timeout_s:
                    sched.stop(f"gm/{job}/{tid}")
                continue
            if not sched.exited(jid, ok=code == 0):
                sched.stop(f"gm/{job}/{guest.task.id}")  # reap stragglers before releasing
                continue
            del running[tid]
            if code == 75 and guest.is_model_worker():
                if not quota.block():
                    quota.observe({"status": "rejected"})
                atomic_write(guest.artifacts / "quota-parked", "workspace retained\n")
                parked[tid] = guest
                attempts[tid] = attempts.get(tid, 0) + 1
                pending[tid] = guest.task
                say(f"{tid}: Claude hit its limit. The saved workspace is kept for continuation.")
                continue
            try:
                if code:
                    log = (guest.artifacts / "worker.log").read_text(errors="replace")[-600:]
                    raise RuntimeError(f"worker exit {code}: {log}")
                # deps' artifacts were seeded into this guest; they aren't this task's changes
                for d in guest.task.deps:
                    for a in results[d]["artifacts"]:
                        if file_digest(guest.src / a) == file_digest(results[d]["guest_src"] / a):
                            orig = subprocess.run(["git", "show", f"{base}:{a}"], cwd=cfg.repo,
                                                  capture_output=True)
                            if orig.returncode:
                                (guest.src / a).unlink()
                            else:
                                (guest.src / a).write_bytes(orig.stdout)
                try:
                    branch, commit = broker_import(cfg, job, guest)
                except Exception as e:  # keep what the worker said, so the fix isn't a guess
                    log = (guest.artifacts / "worker.log").read_text(errors="replace")[-400:]
                    raise RuntimeError(f"worker said: {log}\n{e}") from None
                results[tid] = {"ok": True, "branch": branch, "commit": commit,
                                "artifacts": list(guest.task.artifacts),
                                "guest_src": cfg.state / "worktrees" / job / tid}
            except Exception as e:
                results[tid] = {"ok": False, "error": str(e)}
            say(f"  done  {jid} ok={results[tid]['ok']} {results[tid].get('error', '')}")
        sched.tick()
        time.sleep(poll)
    quota.clear(job)
    for tid, r in results.items():
        if tid in began and r.get("error") != "stopped" and "USAGE_LIMIT" not in r.get("error", ""):  # an owner stop is not a failure
            improve.observe(cfg, "task", tid, time.monotonic() - began[tid], r["ok"], r.get("error", ""))
    return results


def checkpoint(artifacts, name, data: bytes):
    """Atomic checkpoint + digest; a torn write never replaces the last valid one."""
    seq = len(list(Path(artifacts).glob(f"{name}.*.ckpt")))
    path = Path(artifacts) / f"{name}.{seq:06d}.ckpt"
    atomic_write(path, data)
    atomic_write(path.with_suffix(".sha256"), file_digest(path))


def last_checkpoint(artifacts, name):
    for path in sorted(Path(artifacts).glob(f"{name}.*.ckpt"), reverse=True):
        sha = path.with_suffix(".sha256")
        if sha.exists() and sha.read_text() == file_digest(path):
            return path
    return None


def emit(event: str, **kw):
    """Workers call this to report real operations (no fake cursor on headless jobs)."""
    with open(Path(os.environ["GM_ARTIFACTS"]) / "events.jsonl", "a") as f:
        f.write(json.dumps({"t": time.time(), "event": event, **kw}) + "\n")
