"""Integration and merge admission. The only code that moves the target branch."""
import time
from pathlib import Path

from . import checks, evidence, review, worktrees
from .util import git, locked, read_json, under, write_json


def raise_exception(cfg, kind, subject, detail):
    path = cfg.state / "exceptions.json"
    with locked(cfg.state / "exceptions.lock"):
        items = read_json(path, [])
        key = [kind, subject, detail]
        if key not in [[i["kind"], i["subject"], i["detail"]] for i in items]:
            items.append({"kind": kind, "subject": subject, "detail": detail,
                          "t": time.time(), "open": True})
            write_json(path, items)


def journal(cfg, kind, **kw):
    path = cfg.state / "journal.json"
    with locked(cfg.state / "journal.lock"):
        write_json(path, read_json(path, []) + [{"kind": kind, "t": time.time(), **kw}])


def integrate(cfg, job, branches, target="main"):
    """Clean candidate = current target + branches, in the dependency order given."""
    target_sha = git(cfg.repo, "rev-parse", target)
    seen = {}
    for b in branches:
        mb = git(cfg.repo, "merge-base", target_sha, b)
        for path in git(cfg.repo, "diff", "--name-only", "--no-renames", mb, b).splitlines():
            if path.endswith(".blend") and path in seen:
                raise RuntimeError(f"{path} edited by {seen[path]} and {b}: .blend files are never "
                                   "merged; give the asset one writer")
            seen[path] = b
    n = 0
    while (cfg.state / "worktrees" / job / f"integration-{n}").exists():
        n += 1
    branch, wt = worktrees.add(cfg, job, f"integration-{n}", target_sha)
    for b in branches:
        try:
            git(wt, "merge", "--no-ff", "--no-edit", "-q", b)
        except RuntimeError as e:
            git(wt, "merge", "--abort", check=False)
            from . import improve
            improve.capture(cfg, "integrate", job, f"conflict merging: {e}")
            raise RuntimeError(f"conflict merging {b}: {e}") from None
    return {"target": target, "target_sha": target_sha, "branch": branch,
            "candidate": git(wt, "rev-parse", "HEAD")}


def admit(cfg, cand, packet_dir, scope, target=None, owner_approved=False):
    """Serialized. Returns {admitted, reasons}. In report-only mode nothing moves."""
    target = target or cand["target"]
    with locked(cfg.state / "merge.lock"):
        sha, reasons, exceptions = cand["candidate"], [], []
        now = git(cfg.repo, "rev-parse", target)
        if now != cand["target_sha"]:
            reasons.append("target moved: rebuild candidate and re-prove")
        r = review.review(cfg, packet_dir, sha)
        if r["verdict"] != checks.PASS:
            failed = [k for k, v in r["criteria"].items() if v["status"] != checks.PASS]
            reasons.append(f"proof {r['verdict']}: failed={failed} problems={r['problems']}")
        changed = git(cfg.repo, "diff", "--name-only", "--no-renames",
                      cand["target_sha"], sha).splitlines()
        outside = [p for p in changed if not under(p, scope)]
        if outside:
            reasons.append(f"outside approved scope: {outside}")
        pol = cfg["policy"]
        protected = [p for p in changed if under(p, pol["protected_paths"])]
        if protected:
            exceptions.append(f"protected paths changed: {protected}")
        risky = [p for p in changed if not under(p, pol["auto_merge_paths"])]
        if risky:
            exceptions.append(f"not low-risk: {risky}")
        deleted = git(cfg.repo, "diff", "--name-only", "--diff-filter=D", "--no-renames",
                      cand["target_sha"], sha).splitlines()
        if deleted:
            exceptions.append(f"destructive: deletes {deleted}")
        if exceptions and not owner_approved:
            reasons += exceptions
        if reasons:
            journal(cfg, "prevented", candidate=sha, reasons=reasons)
            raise_exception(cfg, "merge-blocked", cand["branch"], reasons[0])
            return {"admitted": False, "reasons": reasons}
        if pol["mode"] != "auto" and not owner_approved:
            journal(cfg, "would-merge", candidate=sha)
            return {"admitted": False, "reasons": ["report-only: eligible, not merged"]}
        _advance(cfg, target, sha, cand["target_sha"])
        journal(cfg, "shipped", candidate=sha, rollback_to=cand["target_sha"], target=target)
        return {"admitted": True, "reasons": [], "rollback_to": cand["target_sha"]}


def _advance(cfg, target, sha, old):
    """Fast-forward only. A checked-out target is updated through its worktree, never clobbered."""
    ref = f"refs/heads/{target}"
    holder, path = None, None
    for line in git(cfg.repo, "worktree", "list", "--porcelain").splitlines():
        if line.startswith("worktree "):
            path = line[9:]
        elif line == f"branch {ref}":
            holder = path
    if not holder:
        git(cfg.repo, "update-ref", ref, sha, old)  # compare-and-swap
        return
    if git(holder, "status", "--porcelain", "--untracked-files=no"):
        raise RuntimeError(f"{holder} has uncommitted work; not touching it")
    if git(holder, "rev-parse", "HEAD") != old:
        raise RuntimeError("target moved during admission")
    git(holder, "merge", "--ff-only", "-q", sha)


def digest_report(cfg):
    journal_ = read_json(cfg.state / "journal.json", [])
    out = {"shipped": [], "prevented": [], "would-merge": [], "rule": []}
    for e in journal_:
        out.setdefault(e["kind"], []).append(e)
    out["exceptions"] = [e for e in read_json(cfg.state / "exceptions.json", []) if e["open"]]
    return out
