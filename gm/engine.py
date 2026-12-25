"""Versioned recipes: plan / run / verify / replay / dry-run. No model is ever called here."""
import shutil, subprocess, tempfile, time
from pathlib import Path

from . import checks
from .config import TOOL_ROOT
from .util import digest, export_tree, file_digest, git, read_json, write_json

BL = TOOL_ROOT / "gm" / "blender"
ENGINE_VERSION = 1


def load_recipe(tree, name):
    r = read_json(Path(tree) / "recipes" / f"{name}.json")
    if r is None:
        raise FileNotFoundError(f"recipe {name} not in this commit")
    need = {"version", "script", "inputs", "output", "timeout_s", "resources", "controls"}
    if need - r.keys():
        raise ValueError(f"recipe {name} lacks {sorted(need - r.keys())}")
    for rel in [r["script"], *r["inputs"]]:
        if not (Path(tree) / rel).resolve().is_relative_to(Path(tree).resolve()):
            raise ValueError(f"recipe path escapes tree: {rel}")
        if not (Path(tree) / rel).is_file():
            raise FileNotFoundError(f"recipe {name}: missing {rel}")
    return r


def suite_digest():
    files = sorted([*BL.glob("*.py"), TOOL_ROOT / "gm" / "checks.py", TOOL_ROOT / "gm" / "engine.py"])
    return digest({p.name: file_digest(p) for p in files})


def pins(cfg, tree, name, rules):
    r = load_recipe(tree, name)
    manifest = Path(tree) / "game" / "manifest.json"
    return {
        "engine": ENGINE_VERSION, "recipe": name, "recipe_version": r["version"],
        "recipe_digest": digest(r), "script_digest": file_digest(Path(tree) / r["script"]),
        "inputs": {p: file_digest(Path(tree) / p) for p in r["inputs"]},
        "fixtures": r["controls"], "manifest_digest": file_digest(manifest),
        "suite_digest": suite_digest(), "policy_digest": cfg.policy_digest,
        "policy_version": cfg["policy"]["version"], "rules_digest": digest(list(rules)),
        "blender_required": cfg["blender"]["required_version"],
        "image": "host-process (no VM image)",
    }


class Log:
    def __init__(self, out):
        self.out, self.commands = Path(out), []

    def run(self, argv, timeout, cwd):
        n = len(self.commands)
        log = self.out / "logs" / f"{n:02d}.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        t0 = time.time()
        with open(log, "wb") as f:
            try:
                code = subprocess.run(argv, cwd=cwd, stdout=f, stderr=f, timeout=timeout).returncode
            except subprocess.TimeoutExpired:
                code = "timeout"
        self.commands.append({"argv": argv, "exit": code, "log": f"logs/{n:02d}.log",
                              "seconds": round(time.time() - t0, 2)})
        if code != 0:
            tail = log.read_text(errors="replace")[-800:]
            raise RuntimeError(f"step {n} exit {code}: {tail}")


def _inspect(cfg, log, src, out, timeout, preview=None):
    log.run(cfg.blender_argv(BL / "bl_inspect.py", src, out, *([preview] if preview else [])),
            timeout, out.parent)
    return read_json(out)


def _controls(cfg, log, work, recipe, rules):
    """Positive control must pass the source checks, negative control must fail the named one."""
    out = []
    for kind, spec in (("positive", recipe["controls"]["positive"]),
                       ("negative", recipe["controls"]["negative"])):
        blend = work / f"control-{kind}.blend"
        log.run(cfg.blender_argv(BL / "bl_assets.py", blend, *spec["args"]), 120, work)
        facts = _inspect(cfg, log, blend, work / f"control-{kind}.json", 120)
        ctx = {"source": facts, "limits": cfg["limits"]}
        status = checks.BUILTIN[spec["check"]](ctx)[0]
        want = checks.PASS if kind == "positive" else checks.FAIL
        out.append({"kind": kind, "check": spec["check"], "want": want, "got": status})
    return out


def execute(cfg, tree, name, out, preview=True, controls=True):
    """Run a recipe on a materialized tree. Returns the run record (also out/result.json)."""
    tree, out = Path(tree).resolve(), Path(out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    recipe = load_recipe(tree, name)
    rules = checks.load_rules(cfg.repo)  # control plane's rules, never the candidate's
    log = Log(out)
    record = {"pins": pins(cfg, tree, name, rules), "results": [], "controls": [], "error": None}
    try:
        t = recipe["timeout_s"]
        source = _inspect(cfg, log, tree / recipe["inputs"][0], out / "source.json", t)
        final = out / recipe["output"]
        with tempfile.TemporaryDirectory(dir=out) as tmp:  # atomic: publish only if complete
            partial = Path(tmp) / recipe["output"]
            log.run(cfg.blender_argv(tree / recipe["script"], tree / recipe["inputs"][0], partial),
                    t, tmp)
            partial.replace(final)
        export = _inspect(cfg, log, final, out / "export.json", t,
                          out / "preview.png" if preview else None)
        ctx = {"source": source, "export": export, "limits": cfg["limits"],
               "manifest": read_json(tree / "game" / "manifest.json")}
        record["results"] = checks.run(ctx, cfg["policy"]["required_checks"], rules)
        record["blender"] = export["blender"]
        record["normalized"] = {"source": source, "export": export}
        if controls:
            record["controls"] = _controls(cfg, log, out, recipe, rules)
    except Exception as e:
        record["error"] = str(e)
    record["commands"] = log.commands
    record["verdict"] = judge(cfg, record)
    record["artifacts"] = {p.name: file_digest(p) for p in sorted(out.iterdir())
                           if p.is_file() and p.name != "result.json"}
    write_json(out / "result.json", record)
    return record


def judge(cfg, record):
    if record["error"]:
        return checks.INCONCLUSIVE
    if record.get("blender") != cfg["blender"]["required_version"]:
        return checks.INCONCLUSIVE
    ctl = record["controls"]
    if {c["kind"] for c in ctl} != {"positive", "negative"} or any(c["want"] != c["got"] for c in ctl):
        return checks.INCONCLUSIVE
    return checks.verdict(record["results"])


def same_result(a, b, tol):
    """Equality definition for export recipes: identical structure and strings; numbers within tol.
    Output bytes and preview pixels are deliberately not compared."""
    if isinstance(a, dict):
        return isinstance(b, dict) and a.keys() == b.keys() and all(same_result(a[k], b[k], tol) for k in a)
    if isinstance(a, list):
        return isinstance(b, list) and len(a) == len(b) and all(same_result(x, y, tol) for x, y in zip(a, b))
    if isinstance(a, float) or isinstance(b, float):
        return abs(a - b) <= tol
    return a == b


def cached_run(cfg, name, commit="HEAD", dry_run=False, out=None):
    commit = git(cfg.repo, "rev-parse", commit)
    with tempfile.TemporaryDirectory() as tmp:
        tree = Path(tmp) / "src"
        export_tree(cfg.repo, commit, tree)
        rules = checks.load_rules(cfg.repo)
        key = digest(pins(cfg, tree, name, rules))
        dest = Path(out) if out else cfg.state / "cache" / key
        if dry_run:
            r = load_recipe(tree, name)
            return {"key": key, "cached": (dest / "result.json").exists(), "recipe": r,
                    "steps": ["inspect source", f"run {r['script']}", "reimport in clean scene",
                              "checks", "positive/negative controls"]}
        hit = read_json(dest / "result.json")
        if hit and hit["pins"] == pins(cfg, tree, name, rules) and not hit["error"] and all(
                (dest / n).exists() and file_digest(dest / n) == d for n, d in hit["artifacts"].items()):
            return {**hit, "cache_hit": True, "dir": str(dest)}
        if dest.exists() and not out:
            shutil.rmtree(dest)  # our own stale cache entry
        from . import evidence, improve
        t0 = time.time()
        rec = execute(cfg, tree, name, dest)
        improve.observe(cfg, "run", name, time.time() - t0, rec["verdict"] == checks.PASS,
                        evidence.failure_text(rec))
        return {**rec, "cache_hit": False, "dir": str(dest)}


def accept(cfg, name, record):
    write_json(cfg.state / "accepted" / f"{name}.json",
               {"pins": record["pins"], "normalized": record["normalized"]})


def replay(cfg, name, commit="HEAD"):
    """Fresh execution (no cache) of an accepted recipe, compared to the accepted result."""
    acc = read_json(cfg.state / "accepted" / f"{name}.json")
    if not acc:
        raise FileNotFoundError(f"no accepted result for {name}")
    with tempfile.TemporaryDirectory() as tmp:
        tree = Path(tmp) / "src"
        export_tree(cfg.repo, git(cfg.repo, "rev-parse", commit), tree)
        rec = execute(cfg, tree, name, Path(tmp) / "out", preview=False)
    same = rec["verdict"] == checks.PASS and same_result(
        acc["normalized"], rec["normalized"], cfg["limits"]["position_tolerance"])
    return {"same": same, "verdict": rec["verdict"], "error": rec["error"]}
