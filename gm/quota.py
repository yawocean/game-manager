"""Observe provider-reported subscription windows across Yak processes; no token estimates."""
import math
import os
import time
from pathlib import Path

from .util import locked, read_json, write_json

DRAIN_AT = .98


def root():
    return Path(os.environ.get("GM_HOME") or Path.home() / ".config" / "gm") / "quota"


def observe(info, now=None):
    now = time.time() if now is None else now
    window = str(info.get("rateLimitType") or info.get("rate_limit_type") or "unknown")
    raw = info.get("utilization")
    frac = raw if isinstance(raw, (int, float)) and not isinstance(raw, bool) and math.isfinite(raw) else None
    if frac is not None and 1 < frac <= 100:
        frac /= 100
    reset = info.get("resetsAt") or info.get("resets_at")
    if not isinstance(reset, (int, float)) or not math.isfinite(reset) or reset <= now:
        reset = None
    denied = info.get("status") == "rejected"
    if not denied and frac is None:
        return
    file = root() / "windows.json"
    with locked(file.with_suffix(".lock")):
        data = read_json(file, {})
        previous = data.get(window, {})
        if denied and reset is None and (previous.get("resume_at") or 0) > now:
            reset = previous["resume_at"]
        # A final event from another in-flight request must not lift a still-active hold.
        if previous.get("blocked") and (previous.get("resume_at") or float("inf")) > now and not denied:
            return
        data[window] = {"window": window, "utilization": frac, "resume_at": reset,
                        "blocked": denied or (frac is not None and frac >= DRAIN_AT),
                        "measured_at": now}
        write_json(file, data)


def observed():
    return list(read_json(root() / "windows.json", {}).values())


def block(now=None):
    now = time.time() if now is None else now
    holds = [row for row in observed()
             if row["blocked"] and (row["resume_at"] is None or row["resume_at"] > now)]
    if not holds:
        return None
    return {"resume_at": None if any(r["resume_at"] is None for r in holds)
            else max(r["resume_at"] for r in holds), "windows": holds}


def schedule(job, *, repo, tasks, hold):
    write_json(root() / "resumes" / f"{job}.json",
               {"job": job, "repo": str(repo), "tasks": tasks, **hold, "updated": time.time()})


def clear(job):
    (root() / "resumes" / f"{job}.json").unlink(missing_ok=True)


def scheduled(repo):
    return [row for p in sorted((root() / "resumes").glob("*.json"))
            if (row := read_json(p, {})).get("repo") == str(repo)]
