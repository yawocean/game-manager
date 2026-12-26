"""Mechanical proof review: reads the contract and the evidence, never the worker's diff.
A model reviewer is only needed for criteria this returns INCONCLUSIVE."""
import tempfile
from pathlib import Path

from . import checks, engine, evidence
from .util import export_tree, read_json


def review(cfg, directory, candidate, rerun=True):
    directory = Path(directory)
    probs = evidence.problems(cfg, directory, candidate)
    p = read_json(directory / "packet.json") or {}
    criteria = {r["id"]: {"status": r["status"], "ref": str(directory / "packet.json")}
                for r in p.get("results") or [] if r["required"]}
    missing = set(cfg["policy"]["required_checks"]) - set(criteria)
    for m in missing:
        probs.append(f"skipped check: {m}")
        criteria[m] = {"status": checks.INCONCLUSIVE, "ref": "absent"}
    if rerun and not probs:
        with tempfile.TemporaryDirectory() as tmp:
            tree = Path(tmp) / "src"
            export_tree(cfg.repo, candidate, tree)
            again = engine.execute(cfg, tree, p["pins"]["recipe"], Path(tmp) / "out", preview=False)
        first = {r["id"]: r["status"] for r in p["results"]}
        second = {r["id"]: r["status"] for r in again["results"]}
        if again["verdict"] != p["verdict"] or first != second:
            probs.append("unexplained flake: clean rerun disagrees")
    if any(c["status"] == checks.FAIL for c in criteria.values()):
        overall = checks.FAIL
    else:
        overall = checks.PASS if not probs else checks.INCONCLUSIVE
    return {"verdict": overall, "criteria": criteria, "problems": probs}
