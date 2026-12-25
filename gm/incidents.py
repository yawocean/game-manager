"""Failure log -> narrowest lasting fix. New rules start report-only; promotion is the owner's."""
import tempfile, time
from pathlib import Path

from . import checks, engine, merge
from .util import digest, locked, read_json, write_json

FIXES = {
    "invalid-state": "type or schema that makes it unrepresentable",
    "wrong-convention": "actionable lint (asset, field, expected, fix)",
    "behavior-broke": "regression fixture: fails before, passes after",
    "repeated-steps": "idempotent Python recipe",
    "cross-cutting": "refactor behind one tested interface",
    "subjective": "rubric + comparable evidence; stays a human call",
}


def log(cfg, *, requirement, reproduction, root_cause, kind, retry_cost, fingerprint):
    if kind not in FIXES:
        raise ValueError(f"kind must be one of {sorted(FIXES)}")
    path = cfg.state / "incidents.json"
    with locked(cfg.state / "incidents.lock"):
        items = read_json(path, {})
        key = digest(fingerprint)[:10]
        i = items.setdefault(key, {
            "id": key, "requirement": requirement, "reproduction": reproduction,
            "root_cause": root_cause, "kind": kind, "suggested": FIXES[kind],
            "count": 0, "retry_cost": [], "first": time.time(), "status": "open"})
        if i.get("status") == "resolved":
            i["escaped"] = i.get("escaped", 0) + 1  # the fix did not hold
        i["status"] = "open"
        i["count"] += 1
        i["retry_cost"].append(retry_cost)
        write_json(path, items)
        return i


def propose_rule(cfg, rule, bad_args, good_args, known_good=()):
    """Demonstrate fail on bad, pass on neighbouring good and on known-good assets.
    Writes rules/<id>.json for review. It is report-only until the owner adds it to
    policy.required_checks; this function cannot do that."""
    proof = {}
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        logger = engine.Log(tmp)
        blends = {}
        for name, args in (("bad", bad_args), ("good", good_args)):
            blends[name] = tmp / f"{name}.blend"
            logger.run(cfg.blender_argv(engine.BL / "bl_assets.py", blends[name], *args), 120, tmp)
        for n, path in enumerate(known_good):
            blends[f"known{n}"] = Path(path).resolve()
        for name, blend in blends.items():
            facts = engine._inspect(cfg, logger, blend, tmp / f"{name}.json", 120)
            status, _, _, fix = checks.lint(rule, facts)
            proof[name] = {"status": status, "message": fix if status == checks.FAIL else ""}
    wrong = [n for n, p in proof.items()
             if p["status"] != (checks.FAIL if n == "bad" else checks.PASS)]
    if wrong:
        raise ValueError(f"rule {rule['id']} not proven: wrong outcome on {wrong}")
    write_json(cfg.repo / "rules" / f"{rule['id']}.json", rule)
    merge.journal(cfg, "rule", id=rule["id"], version=rule["version"], incident=rule["incident"])
    merge.raise_exception(cfg, "rule-promotion", rule["id"],
                          "proven, report-only; owner decides when it becomes required")
    return proof
