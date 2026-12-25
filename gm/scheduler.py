"""Host scheduler: reservations, start-by leases, watchdog, stop/pause/takeover.

State is one locked JSON file, so it survives restarts. CPU/RAM/VRAM are *admission*
reservations; this module does not cgroup-limit what an admitted process actually uses."""
import os, signal, subprocess, time
from pathlib import Path

from . import osproc
from .util import locked, read_json, write_json

KINDS = ("cpu", "ram_mb", "vram_mb")


def group_stats_ps(pgid):
    """Same facts from `ps`, for systems without /proc (macOS)."""
    out = subprocess.run(["ps", "-A", "-o", "pid=,pgid=,state=,time="],
                         capture_output=True, text=True, check=True).stdout
    pids, ticks = [], 0
    for line in out.splitlines():
        pid, group, state, cpu = line.split(None, 3)
        if int(group) == pgid and not state.startswith("Z"):
            pids.append(int(pid))
            seconds = 0.0
            for part in cpu.strip().replace("-", ":").split(":"):
                seconds = seconds * 60 + float(part)
            ticks += int(seconds * 100)
    return pids, ticks


def group_stats(pgid):
    """(live pids, cpu ticks) of a process group, from /proc. Zombies don't count."""
    if osproc.WINDOWS:
        return osproc.tree_stats(pgid)
    if not Path("/proc/self/stat").exists():
        return group_stats_ps(pgid)
    pids, ticks = [], 0
    for d in Path("/proc").iterdir():
        if not d.name.isdigit():
            continue
        try:
            f = (d / "stat").read_text().rsplit(")", 1)[1].split()
        except OSError:
            continue
        if int(f[2]) == pgid and f[0] != "Z":
            pids.append(int(d.name))
            ticks += int(f[11]) + int(f[12])
    return pids, ticks


def detect_capacity(res: dict) -> dict:
    if osproc.WINDOWS:
        import psutil
        mem_mb = psutil.virtual_memory().total // 2**20
    else:
        mem_mb = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") // 2**20
    return {"cpu": (res["cpu"] or os.cpu_count()) - res["headroom_cpu"],
            "ram_mb": (res["ram_mb"] or mem_mb) - res["headroom_ram_mb"],
            "vram_mb": res["vram_mb"], "vm_slots": res["vm_slots"]}


class Scheduler:
    def __init__(self, state_dir, capacity, start_by_s=600, stall_after_s=1800,
                 clock=time.time, probe=group_stats):
        self.path = Path(state_dir) / "scheduler.json"
        self.capacity, self.start_by_s, self.stall_after_s = capacity, start_by_s, stall_after_s
        self.clock, self.probe = clock, probe

    def _tx(self, fn):
        with locked(self.path.with_suffix(".lock")):
            s = read_json(self.path, {"jobs": {}, "queue": [], "paused": False,
                                      "held": [], "events": []})
            out = fn(s)
            write_json(self.path, s)
            return out

    def _event(self, s, kind, job, **kw):
        s["events"].append({"t": self.clock(), "kind": kind, "job": job, **kw})

    def snapshot(self):
        return self._tx(lambda s: s)

    def free(self, s):
        used = [j for j in s["jobs"].values() if j["state"] in ("granted", "running")]
        out = {k: self.capacity[k] - sum(j["need"].get(k, 0) for j in used) for k in KINDS}
        out["vm_slots"] = self.capacity["vm_slots"] - len(used)
        return out

    def submit(self, job_id, need: dict, branch=""):
        for k in KINDS:
            if need.get(k, 0) > self.capacity[k]:
                why = "no verified GPU" if k == "vram_mb" and not self.capacity[k] else "exceeds host"
                raise ValueError(f"{job_id}: {k}={need[k]} {why} (allocatable {self.capacity[k]})")

        def fn(s):
            if s["jobs"].get(job_id, {}).get("state") in ("queued", "granted", "running"):
                raise ValueError(f"{job_id} already active")
            s["jobs"][job_id] = {"state": "queued", "need": need, "branch": branch}
            s["queue"].append(job_id)
            self._admit(s)
        self._tx(fn)

    def _admit(self, s):
        if s["paused"]:
            return
        for job_id in list(s["queue"]):
            j = s["jobs"][job_id]
            if j["branch"] in s["held"]:
                continue
            free = self.free(s)
            # strict FIFO: a big job at the head is not starved by small ones behind it
            if free["vm_slots"] < 1 or any(j["need"].get(k, 0) > free[k] for k in KINDS):
                break
            s["queue"].remove(job_id)
            j.update(state="granted", granted_at=self.clock())
            self._event(s, "granted", job_id)

    def admit(self):
        self._tx(self._admit)

    def state_of(self, job_id):
        return self.snapshot()["jobs"].get(job_id, {}).get("state")

    def started(self, job_id, pgid):
        def fn(s):
            j = s["jobs"][job_id]
            if j["state"] != "granted":
                raise ValueError(f"{job_id}: lease is {j['state']}, cannot start")
            now = self.clock()
            j.update(state="running", pgid=pgid, heartbeat=now, moved_at=now,
                     progress=None, ticks=0)
        self._tx(fn)

    def heartbeat(self, job_id, progress=None):
        def fn(s):
            j = s["jobs"][job_id]
            j["heartbeat"] = self.clock()
            if progress is not None and progress != j.get("progress"):
                j.update(progress=progress, moved_at=self.clock())
        self._tx(fn)

    def _release(self, s, job_id, state, why):
        j = s["jobs"][job_id]
        j["state"] = state
        if job_id in s["queue"]:
            s["queue"].remove(job_id)
        self._event(s, state, job_id, why=why)

    def exited(self, job_id, ok=True):
        """Release only once the whole process group is gone."""
        def fn(s):
            j = s["jobs"][job_id]
            if j["state"] != "running":
                return True
            if self.probe(j["pgid"])[0]:
                self._event(s, "release-blocked", job_id, why="child processes still alive")
                return False
            self._release(s, job_id, "done" if ok else "failed", "exit")
            self._admit(s)
            return True
        return self._tx(fn)

    def tick(self):
        """Watchdog pass."""
        def fn(s):
            now, notes = self.clock(), []
            for job_id, j in s["jobs"].items():
                if j["state"] == "granted" and now - j["granted_at"] >= self.start_by_s:
                    self._release(s, job_id, "expired", "not started before start-by lease")
                    notes.append(("expired", job_id))
                elif j["state"] == "running":
                    pids, ticks = self.probe(j["pgid"])
                    if not pids:
                        self._release(s, job_id, "done", "watchdog: process gone")
                        notes.append(("released", job_id))
                        continue
                    if ticks > j["ticks"]:
                        j.update(ticks=ticks, moved_at=now)
                    quiet = now - max(j["moved_at"], j["heartbeat"])
                    if quiet >= self.stall_after_s:
                        self._event(s, "stalled", job_id, why=f"silent {int(quiet)}s")
                        notes.append(("stalled", job_id))  # exception queue; never auto-kill
            self._admit(s)
            return notes
        return self._tx(fn)

    def _kill(self, pgid, grace=5.0):
        if osproc.WINDOWS:
            for action in ("resume", "terminate", "kill"):
                osproc.signal_tree(pgid, action)
                end = time.monotonic() + (0 if action == "resume" else grace)
                while time.monotonic() < end:
                    if not self.probe(pgid)[0]:
                        return True
                    time.sleep(0.05)
            return not self.probe(pgid)[0]
        for sig in (signal.SIGCONT, signal.SIGTERM, signal.SIGKILL):
            try:
                os.killpg(pgid, sig)
            except ProcessLookupError:
                return True
            if sig == signal.SIGCONT:
                continue
            end = time.monotonic() + grace
            while time.monotonic() < end:
                if not self.probe(pgid)[0]:
                    return True
                time.sleep(0.05)
        return not self.probe(pgid)[0]

    def stop(self, branch):
        def fn(s):
            stopped = []
            for job_id, j in s["jobs"].items():
                if j["branch"] != branch or j["state"] not in ("queued", "granted", "running"):
                    continue
                if j["state"] == "running" and not self._kill(j["pgid"]):
                    self._event(s, "release-blocked", job_id, why="would not die")
                    continue
                self._release(s, job_id, "stopped", "owner stop")
                stopped.append(job_id)
            self._admit(s)
            return stopped
        return self._tx(fn)

    def _signal_all(self, s, paused):
        for j in s["jobs"].values():
            if j["state"] == "running":
                if osproc.WINDOWS:
                    osproc.signal_tree(j["pgid"], "suspend" if paused else "resume")
                    continue
                try:
                    os.killpg(j["pgid"], signal.SIGSTOP if paused else signal.SIGCONT)
                except ProcessLookupError:
                    pass

    def pause_all(self, paused=True):
        def fn(s):
            s["paused"] = paused
            self._signal_all(s, paused)
            self._event(s, "paused" if paused else "resumed", "*")
            self._admit(s)
        self._tx(fn)

    def takeover(self, branch, release=False):
        """Owner holds a branch: workers stopped, nothing new admitted for it."""
        if not release:
            self.stop(branch)

        def fn(s):
            s["held"] = [b for b in s["held"] if b != branch] + ([] if release else [branch])
            self._admit(s)
        self._tx(fn)


def from_config(cfg):
    sc = cfg["scheduler"]
    return Scheduler(cfg.state, detect_capacity(cfg["resources"]),
                     sc["start_by_s"], sc["stall_after_s"])
