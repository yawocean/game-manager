"""Proof packets: produced by the runner from a clean tree of one exact commit, then signed.

The HMAC key lives in .gm/. It detects edits and copy-paste from another run; it does not
stop a process running as the same user from reading the key."""
import hashlib, hmac, os, secrets, tempfile, time
from pathlib import Path

from . import checks, engine, improve
from .util import canonical, digest, export_tree, file_digest, git, read_json, write_json


def _key(cfg):
    path = cfg.state / "runner.key"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        os.write(fd, secrets.token_bytes(32))
        os.close(fd)
    return path.read_bytes()


def sign(cfg, packet):
    body = {k: v for k, v in packet.items() if k != "signature"}
    return hmac.new(_key(cfg), canonical(body), hashlib.sha256).hexdigest()


def produce(cfg, task_id, recipe, base, candidate):
    candidate = git(cfg.repo, "rev-parse", candidate)
    out = cfg.state / "evidence" / f"{task_id}-{candidate[:12]}-{secrets.token_hex(3)}"
    with tempfile.TemporaryDirectory() as tmp:
        tree = Path(tmp) / "src"
        export_tree(cfg.repo, candidate, tree)
        t0 = time.time()
        record = engine.execute(cfg, tree, recipe, out)
    improve.observe(cfg, "proof", recipe, time.time() - t0, record["verdict"] == checks.PASS,
                    failure_text(record))
    packet = {"task": task_id, "base": base, "candidate": candidate,
              "changed_paths": git(cfg.repo, "diff", "--name-only", "--no-renames",
                                   base, candidate).splitlines(),
              **{k: record.get(k) for k in ("pins", "results", "controls", "commands",
                                            "verdict", "error", "blender", "artifacts")}}
    packet["signature"] = sign(cfg, packet)
    write_json(out / "packet.json", packet)
    (out / "summary.md").write_text(summary(packet))
    return out


def failure_text(record):
    if record.get("error"):
        return record["error"]
    bad = sorted(r["id"] for r in record.get("results", []) if r["required"] and r["status"] != checks.PASS)
    return f"{record['verdict']}: checks {bad}"


def problems(cfg, directory, candidate):
    """Reasons this packet cannot support `candidate`. Empty list = admissible."""
    directory = Path(directory)
    p = read_json(directory / "packet.json")
    if not p:
        return ["no packet"]
    out = []
    if not hmac.compare_digest(p.get("signature", ""), sign(cfg, p)):
        return ["signature mismatch: not written by the runner or edited since"]
    if p["candidate"] != candidate:
        out.append(f"wrong commit: proof is for {p['candidate'][:12]}, candidate is {candidate[:12]}")
    if p["pins"]["policy_digest"] != cfg.policy_digest:
        out.append("stale: policy changed")
    if p["pins"]["suite_digest"] != engine.suite_digest():
        out.append("stale: check suite changed")
    if p["pins"]["blender_required"] != cfg["blender"]["required_version"]:
        out.append("stale: tool version changed")
    if p["pins"]["rules_digest"] != digest(checks.load_rules(cfg.repo)):
        out.append("stale: lint rules changed")
    for name, d in (p["artifacts"] or {}).items():
        if not (directory / name).exists() or file_digest(directory / name) != d:
            out.append(f"artifact missing or altered: {name}")
    if p["verdict"] != checks.PASS:
        out.append(f"verdict {p['verdict']}")
    return out


def summary(p):
    lines = [f"# {p['task']}: {p['verdict']}", "",
             f"base `{p['base'][:12]}` candidate `{p['candidate'][:12]}` · recipe "
             f"{p['pins']['recipe']} v{p['pins']['recipe_version']} · policy v{p['pins']['policy_version']}"
             f" · Blender {p.get('blender')} · {p['pins']['image']}", ""]
    if p["error"]:
        lines += ["**Runner error:** " + p["error"].strip().splitlines()[-1], ""]
    lines += ["| criterion | required | status | actual |", "|---|---|---|---|"]
    lines += [f"| {r['id']} | {'yes' if r['required'] else 'report-only'} | {r['status']} | "
              f"{str(r['actual'])[:80]} |" for r in p["results"] or []]
    lines += ["", "Controls: " + ", ".join(f"{c['kind']} {c['check']} want {c['want']} got {c['got']}"
                                           for c in p["controls"] or []),
              "", "Raw: [packet.json](packet.json), [logs/](logs/), [source.json](source.json), "
              "[export.json](export.json), [preview.png](preview.png)", ""]
    return "\n".join(lines)
