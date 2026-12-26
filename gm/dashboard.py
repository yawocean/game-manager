"""One read-only picture of the work, for the dashboard: built from plans, the scheduler, the
merge journal, usage and sessions. No model calls."""
from pathlib import Path

from . import brain, claude, config, merge, quota, scheduler
from .util import read_json

ACTIVE = ("queued", "granted", "running")


def tasks(cfg):
    jobs = scheduler.from_config(cfg).snapshot()
    order = lambda item: int(item[0].rsplit("~", 1)[-1]) if "~" in item[0] else 0
    by_branch = {j["branch"]: (key, j) for key, j in sorted(jobs["jobs"].items(), key=order)}
    parked = {(r["job"], task) for r in quota.scheduled(cfg.repo) for task in r["tasks"]}
    why = {e["job"]: e.get("why", e["kind"]) for e in jobs["events"]}
    out = []
    for path in sorted((cfg.state / "plans").glob("*.json"), key=lambda p: -p.stat().st_mtime):
        for t in read_json(path)["tasks"]:
            branch = f"gm/{path.stem}/{t['id']}"
            key, job = by_branch.get(branch, ("", {}))
            out.append({"job": path.stem, "id": t["id"], "role": t.get("role", ""), "brief": t.get("brief", ""),
                        "paths": t.get("owned_paths", []), "branch": branch, "when": path.stat().st_mtime,
                        "state": "waiting for limit" if (path.stem, t["id"]) in parked else job.get("state", "planned"),
                        "last": why.get(key, "")})
    return out


def games(store, repo, rows):
    out = []
    for r in store.runners.values():
        game = r.meta.get("game")
        if r.meta["repo"] != repo or not game or r.meta.get("parent") or r.meta.get("scheduled"):
            continue
        root = Path(repo) / "assets" / game
        files = [p for p in root.rglob("*") if p.is_file() and not p.is_symlink()] if root.is_dir() else []
        mine = [t for t in rows if any(p.startswith(f"assets/{game}/") for p in t["paths"])]
        with brain.use(r.meta.get("brain", "")):
            notes = len(brain.pages(repo))
        out.append({"game": game, "session": r.meta["id"], "assets": len(files),
                    "kb": round(sum(p.stat().st_size for p in files) / 1024), "brain_pages": notes,
                    "done": sum(t["state"] == "done" for t in mine), "tasks": len(mine)})
    return out


def workers(store, repo):
    """What each session and side chat last did, in its own words."""
    out = []
    for r in sorted(store.runners.values(), key=lambda r: -r.meta["updated"]):
        if r.meta["repo"] != repo:
            continue
        said = [e["text"] for e in r.meta["events"] if e["kind"] in ("gm", "ask") and not e["text"].startswith("  ·")]
        asked = [e["text"] for e in r.meta["events"] if e["kind"] == "you"]
        out.append({"session": r.meta["id"], "title": r.meta["title"], "status": r.status(),
                    "side": bool(r.meta.get("parent")), "updated": r.meta["updated"],
                    "asked": asked[-1][:160] if asked else "", "summary": " ".join(said[-1].split())[:220] if said else ""})
    return out[:30]


def build(store, schedules, repo):
    cfg = config.load(repo)
    rows = tasks(cfg)
    done = [t for t in rows if t["state"] == "done"]
    journal = merge.digest_report(cfg)
    usage = claude.usage(cfg.state)
    packets = [read_json(p) for p in cfg.state.glob("evidence/*/packet.json")]
    proofs = len(packets)
    passed = sum(str(p.get("verdict", "")).upper() == "PASS" for p in packets)
    every = [{"job": t["job"], "id": t["id"], "bot": t["role"] or "worker", "state": t["state"], "when": t["when"],
              "games": sorted({p.split("/")[1] for p in t["paths"] if p.startswith("assets/") and p.count("/") > 1})}
             for t in rows]
    return {
        "meter": every,
        "progress": {"done": len(done), "total": len(rows), "percent": round(100 * len(done) / len(rows)) if rows else 0},
        "outstanding": [t for t in rows if t["state"] != "done"][:40], "finished": done[:40],
        "workers": workers(store, repo), "games": games(store, repo, rows),
        "scheduled": [t for t in schedules.all() if t["repo"] == repo],
        "metrics": {"active workers": sum(t["state"] in ACTIVE for t in rows),
                    "jobs": len({t["job"] for t in rows}),
                    "merged": len(journal["shipped"]), "stopped by checks": len(journal["prevented"]),
                    "waiting for you": len(journal["exceptions"]),
                    "proofs passed": f"{passed}/{proofs}",
                    "model calls": sum(u["calls"] for u in usage.values()),
                    "tokens in": sum(u["input_tokens"] for u in usage.values()),
                    "tokens out": sum(u["output_tokens"] for u in usage.values())},
        "usage": usage}
