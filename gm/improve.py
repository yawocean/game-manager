"""Failure -> proven, permanent fix. Also tracks how long key steps take.

Every failed key step is recorded automatically. An incident stays open until it is resolved
with evidence or deferred to the owner with a reason; a recurrence reopens it."""
import json, re, statistics, subprocess, sys, tempfile, time, tomllib
from pathlib import Path

from .util import digest, export_tree, git, locked, read_json, write_json

LESSONS = "improvements.jsonl"   # tracked in git: what was learned survives a fresh clone
SLOW_FACTOR, SLOW_MIN_EXTRA_S, HISTORY = 2.0, 5.0, 5


def _path(cfg):
    return cfg.state / "incidents.json"


def all_incidents(cfg):
    return read_json(_path(cfg), {})


def _update(cfg, fn):
    with locked(cfg.state / "incidents.lock"):
        items = read_json(_path(cfg), {})
        out = fn(items)
        write_json(_path(cfg), items)
        return out


def signature(detail: str) -> str:
    """Same mistake => same signature, whatever the hashes, paths or numbers."""
    lines = [x for x in str(detail).strip().splitlines() if x.strip()]
    s = lines[-1] if lines else "unknown"
    s = re.sub(r"(/[\w.\-]+)+", "<path>", s)
    s = re.sub(r"\b[0-9a-f]{7,}\b", "<hash>", s)
    return re.sub(r"\d+(\.\d+)?", "N", s)[:200]


def redact(text: str) -> str:
    text = re.sub(r"(?i)(sk-[\w-]{8,}|gh[pousr]_\w{16,}|bearer\s+\S+)", "<redacted>", str(text))
    return re.sub(r"(?i)((?:api_?key|token|secret|password)\s*[=:]\s*)\S+", r"\1<redacted>", text)


def capture(cfg, stage, name, detail, cost_s=0.0, kind="behavior-broke"):
    from . import incidents
    detail = redact(detail)
    return incidents.log(cfg, requirement=f"{stage} {name} succeeds", reproduction=detail[-600:],
                         root_cause="", kind=kind, retry_cost={"seconds": round(cost_s, 2)},
                         fingerprint=[stage, name, signature(detail)])


def observe(cfg, stage, name, seconds, ok, detail=""):
    """Call after every key step. Records timing; captures failures and slowdowns."""
    path = cfg.state / "metrics.json"
    with locked(cfg.state / "metrics.lock"):
        rows = read_json(path, [])
        before = [r["seconds"] for r in rows
                  if r["ok"] and r["stage"] == stage and r["name"] == name][-20:]
        rows.append({"stage": stage, "name": name, "seconds": round(seconds, 2), "ok": bool(ok),
                     "t": time.time()})
        write_json(path, rows[-2000:])
    if not ok:
        capture(cfg, stage, name, detail or "failed without detail", seconds)
    elif len(before) >= HISTORY:
        usual = statistics.median(before)
        if seconds > usual * SLOW_FACTOR and seconds - usual > SLOW_MIN_EXTRA_S:
            capture(cfg, stage, name, "slower than its usual time", seconds, kind="repeated-steps")


def metrics(cfg):
    groups = {}
    for r in read_json(cfg.state / "metrics.json", []):
        groups.setdefault(f"{r['stage']}:{r['name']}", []).append(r)
    out = {}
    for key, rows in sorted(groups.items()):
        ok = [r["seconds"] for r in rows if r["ok"]]
        out[key] = {"runs": len(rows), "failures": len(rows) - len(ok),
                    "median_s": round(statistics.median(ok), 2) if ok else None,
                    "last_s": rows[-1]["seconds"]}
    return out


def open_incidents(cfg):
    return sorted((i for i in all_incidents(cfg).values() if i.get("status", "open") == "open"),
                  key=lambda i: (-i["count"], i["first"]))


def defer(cfg, incident_id, why):
    if not why.strip():
        raise ValueError("a reason is required")

    def fn(items):
        items[incident_id].update(status="deferred", why=why)
    _update(cfg, fn)
    from . import merge
    merge.raise_exception(cfg, "deferred-incident", incident_id, why)


def _python(cfg):
    py = Path(cfg.blender_argv("x")[0])
    return str(py) if not cfg["blender"].get("binary") and py.exists() else sys.executable


def _pytest(cfg, tree, test):
    return subprocess.run([_python(cfg), "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider", test],
                          cwd=tree, capture_output=True, text=True, timeout=900).returncode


def _guard_no_loosening(cfg, before):
    """A 'fix' may not weaken what judges the work."""
    changed = git(cfg.repo, "diff", "--numstat", "--no-renames", before, "--", "tests", "rules")
    removed = [line.split("\t")[2] for line in changed.splitlines() if line.split("\t")[1] != "0"]
    if removed:
        raise PermissionError(f"removes existing test/rule lines in {removed}: owner approval path")
    try:
        old = tomllib.loads(git(cfg.repo, "show", f"{before}:gm.toml"))
    except RuntimeError:
        return
    pol, old_pol = dict(cfg["policy"]), dict(old["policy"])
    now_req, old_req = set(pol.pop("required_checks")), set(old_pol.pop("required_checks"))
    if not old_req <= now_req or pol != old_pol or cfg["limits"] != old["limits"]:
        raise PermissionError("gm.toml policy/limits changed: that is the owner's decision")


def resolve(cfg, incident_id, how, *, test=None, before=None, rule=None, recipe=None):
    """how: lint | regression | refactor | recipe. Each needs its own evidence."""
    inc = all_incidents(cfg)[incident_id]
    if how == "lint":
        data = read_json(cfg.repo / "rules" / f"{rule}.json")
        if not data or data.get("incident") != incident_id:
            raise ValueError("lint must exist in rules/ (via propose_rule) and name this incident")
        ref = f"rules/{rule}.json"
    elif how in ("regression", "refactor"):
        if not test or not before:
            raise ValueError("--test and --before <commit without the fix> are required")
        if not (cfg.repo / test.split("::")[0]).is_file():
            raise FileNotFoundError(test)
        _guard_no_loosening(cfg, before)
        with tempfile.TemporaryDirectory() as tmp:
            tree = Path(tmp) / "src"
            export_tree(cfg.repo, before, tree)
            for extra in [test.split("::")[0], "tests/conftest.py"]:
                if (cfg.repo / extra).is_file():
                    (tree / extra).parent.mkdir(parents=True, exist_ok=True)
                    (tree / extra).write_bytes((cfg.repo / extra).read_bytes())
            old = _pytest(cfg, tree, test)
        # exit 1 = tests ran and failed; other codes mean they never ran, which proves nothing
        want = 1 if how == "regression" else 0
        if old != want:
            raise ValueError(f"before the fix pytest exited {old}, need {want} for a {how}")
        if _pytest(cfg, cfg.repo, test) != 0:
            raise ValueError("test does not pass with the fix")
        ref = test
    elif how == "recipe":
        from . import engine
        if not engine.replay(cfg, recipe)["same"]:
            raise ValueError("accepted recipe does not replay")
        ref = f"recipes/{recipe}.json"
    else:
        raise ValueError(f"unknown resolution {how}")

    def fn(items):
        items[incident_id].update(status="resolved", how=how, ref=ref, resolved=time.time())
    _update(cfg, fn)
    lesson = {"incident": incident_id, "failed": inc["requirement"],
              "symptom": signature(inc["reproduction"]), "how": how, "ref": ref}
    with open(cfg.repo / LESSONS, "a") as f:
        f.write(json.dumps(lesson, sort_keys=True) + "\n")
    from . import merge
    merge.journal(cfg, "rule", id=ref, incident=incident_id)
    return lesson


def pitfalls(repo, limit=20):
    """Put into every worker brief so a solved mistake is not rediscovered by a model."""
    path = Path(repo) / LESSONS
    if not path.exists():
        return []
    rows = [json.loads(x) for x in path.read_text().splitlines() if x.strip()]
    return [f"{r['failed']}: {r['symptom']} (guarded by {r['ref']})" for r in rows[-limit:]]


def report(cfg):
    items = all_incidents(cfg).values()
    return {"open": [{k: i[k] for k in ("id", "requirement", "count", "suggested", "reproduction")}
                     for i in open_incidents(cfg)],
            "resolved": sum(i.get("status") == "resolved" for i in items),
            "deferred": sum(i.get("status") == "deferred" for i in items),
            "escaped_regressions": sum(i.get("escaped", 0) for i in items),
            "timings": metrics(cfg)}


# Claude Code hooks ----------------------------------------------------------------------------
KEY_COMMAND = re.compile(r"\b(blender|bpy|bl_\w+\.py|pytest|recipes/|uv pip|pip install)")


def hook(cfg, which, payload: dict):
    """Returns (exit code, message for Claude)."""
    if which == "failure":
        tool, args = payload.get("tool_name", ""), payload.get("tool_input") or {}
        cmd = str(args.get("command") or args.get("skill") or "")
        # `gm` commands record their own failures
        if payload.get("is_interrupt") or (tool == "Bash" and not KEY_COMMAND.search(cmd)):
            return 0, ""
        name = args.get("skill") or (KEY_COMMAND.search(cmd) or [tool])[0]
        error = str(payload.get("error", ""))
        if (name == "pytest" and re.search(r"\b\d+ passed\b", error)
                and not re.search(r"\b\d+ (failed|errors?)\b", error)):
            name = "step-after-pytest"  # the tests passed; something later in the command broke
        capture(cfg, tool.lower(), name, f"{redact(cmd)[:200]}\n{error}")
        return 0, ""
    pending = open_incidents(cfg)
    if not pending or payload.get("stop_hook_active"):  # block once, never loop
        return 0, ""
    lines = [f"- {i['id']} x{i['count']}: {i['requirement']} -> {i['suggested']}" for i in pending[:5]]
    return 2, (f"{len(pending)} unhandled failure(s). Before finishing, fix each with proof "
               "(`python -m gm resolve ID ...`) or hand it to the owner "
               "(`python -m gm defer ID --why ...`). Never loosen a check.\n" + "\n".join(lines))
