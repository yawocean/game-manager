"""Acceptance demo in a throwaway repo. Workers are SCRIPTED stand-ins; no model is called.
Blender, git, processes, signing and admission are real. Lease timing uses an injected clock."""
import copy, json, os, shutil, subprocess, sys, time
from pathlib import Path

from . import osproc
from . import checks, config, contracts, engine, evidence, incidents, merge, pool, review, scheduler, worktrees
from .util import git, write_json

TEMPLATE = config.TOOL_ROOT / "sandbox_template"
CHECKS = []


def expect(label, cond, detail=""):
    CHECKS.append((label, bool(cond)))
    print(f"  [{'ok' if cond else 'BROKEN'}] {label}" + (f": {detail}" if detail else ""))


def commit(wt, msg):
    git(wt, "add", "-A")
    git(wt, "commit", "-q", "-m", msg)
    return git(wt, "rev-parse", "HEAD")


def make_sandbox(root, config_path):
    shutil.copytree(TEMPLATE, root)
    for d in ("assets", "recipes", "rules"):
        (root / d).mkdir()
        (root / d / ".keep").touch()
    shutil.copyfile(config_path or config.TOOL_ROOT / "gm.toml", root / "gm.toml")
    (root / ".gitignore").write_text(".gm/\n")
    git(root, "init", "-q", "-b", "main")
    git(root, "config", "user.name", "gm-sandbox")
    git(root, "config", "user.email", "gm@sandbox.invalid")
    git(root, "config", "commit.gpgsign", "false")
    commit(root, "sandbox base")
    return config.load(root)


def asset_edit(cfg, job, name, *args):
    """A branch off current main that rebuilds the crate with different parameters."""
    branch, wt = worktrees.add(cfg, job, name, worktrees.pin_base(cfg.repo))
    subprocess.run(cfg.blender_argv(engine.BL / "bl_assets.py", wt / "assets/crate.blend", *args),
                   check=True, capture_output=True)
    commit(wt, name)
    return branch


def prove(cfg, job, branches):
    base = worktrees.pin_base(cfg.repo)
    cand = merge.integrate(cfg, job, branches)
    return cand, evidence.produce(cfg, job, "export_prop", base, cand["candidate"])


def step(title):
    print(f"\n== {title}")


def main(directory, config_path=None):
    root = Path(directory).resolve()
    if root.exists() and any(root.iterdir()):
        print(f"refusing: {root} is not empty")
        return 2
    CHECKS.clear()
    cfg = make_sandbox(root, config_path)
    sched = scheduler.from_config(cfg)

    step("1. two workers in parallel from one pinned base")
    base = worktrees.pin_base(cfg.repo)
    blender = cfg.blender_argv(engine.BL / "bl_assets.py", "assets/crate.blend")
    common = {"criteria": ["required checks PASS on the integrated commit"],
              "if_blocked": "report in the exception queue; do not widen scope"}
    tasks = contracts.load_plan({"tasks": [
        {"id": "asset", "brief": "crate prop; object crate_body; collection Game",
         "owned_paths": ["assets/"], "artifacts": ["assets/crate.blend"],
         "command": blender, **common},
        {"id": "recipe", "brief": "validation/export recipe export_prop v1",
         "owned_paths": ["recipes/"], "artifacts": ["recipes/export_prop.py", "recipes/export_prop.json"],
         "command": ["{python}", "tools/write_recipe.py"], "role": "utility", **common}]})
    res = pool.dispatch(cfg, sched, "job1", tasks, base)
    expect("both workers imported onto their own branches", all(r["ok"] for r in res.values()))
    if not all(r["ok"] for r in res.values()):
        return 1

    step("2. integrate, prove the exported asset loads in a clean Blender scene")
    cand, packet = prove(cfg, "job1-int", [res["recipe"]["branch"], res["asset"]["branch"]])
    verdict = review.review(cfg, packet, cand["candidate"])
    expect("independent review with clean rerun", verdict["verdict"] == "PASS", verdict["problems"])
    out = merge.admit(cfg, cand, packet, ["assets/", "recipes/"])
    expect("report-only policy does not merge", not out["admitted"], out["reasons"][0])

    step("3. sandbox owner enables auto for low-risk paths (changes policy => old proof is stale)")
    text = cfg.path.read_text().replace('mode = "report-only"', 'mode = "auto"')
    cfg.path.write_text(text)
    commit(root, "owner: auto for sandbox")
    cfg = config.load(root)
    stale = evidence.problems(cfg, packet, cand["candidate"])
    expect("old packet invalidated", any("policy" in s for s in stale), stale)
    cand, packet = prove(cfg, "job1-re", [res["recipe"]["branch"], res["asset"]["branch"]])
    out = merge.admit(cfg, cand, packet, ["assets/", "recipes/"])
    expect("fresh proof ships into sandbox main", out["admitted"], out["reasons"])
    example = cfg.state / "example-packet"
    shutil.copytree(packet, example)

    step("4. replay accepted recipe with model calls disabled")
    rec = engine.cached_run(cfg, "export_prop")
    engine.accept(cfg, "export_prop", rec)
    env = {**os.environ, "GM_MODEL_CALLS": "disabled", "PYTHONPATH": str(config.TOOL_ROOT)}
    env.pop("ANTHROPIC_API_KEY", None)
    p = subprocess.run([sys.executable, "-m", "gm", "--repo", str(root), "replay", "export_prop"],
                       env=env, capture_output=True, text=True)
    expect("replay matches accepted result", p.returncode == 0, " ".join(p.stdout.split()))

    step("5. two branches pass alone, fail together")
    consumer, wt = worktrees.add(cfg, "job2", "consumer", worktrees.pin_base(cfg.repo))
    write_json(wt / "game/manifest.json", {"objects": ["crate_body"], "bones": [], "actions": {}})
    commit(wt, "game loads crate_body by name")
    rename = asset_edit(cfg, "job2", "rename", "--name", "crate_mesh")
    cand_c, pk_c = prove(cfg, "job2-consumer", [consumer])
    cand_r, pk_r = prove(cfg, "job2-rename", [rename])
    for label, c, pk in (("consumer", cand_c, pk_c), ("rename", cand_r, pk_r)):
        expect(f"{label} alone PASSes", review.review(cfg, pk, c["candidate"])["verdict"] == "PASS")
    wrong = review.review(cfg, pk_c, cand_r["candidate"], rerun=False)
    expect("proof from wrong commit rejected", wrong["verdict"] != "PASS", wrong["problems"][0][:60])
    out = merge.admit(cfg, cand_c, pk_c, ["game/"], owner_approved=True)
    expect("owner approves protected manifest change", out["admitted"], out["reasons"])
    out = merge.admit(cfg, cand_r, pk_r, ["assets/"])
    expect("stale-target candidate refused", not out["admitted"], out["reasons"][0])
    cand, pk = prove(cfg, "job2-both", [rename])
    out = merge.admit(cfg, cand, pk, ["assets/"])
    expect("combined commit cannot merge", not out["admitted"] and "manifest_objects" in out["reasons"][0],
           out["reasons"][0][:110])

    step("6. repeated mistake becomes a lint")
    for attempt in (1, 2):
        inc = incidents.log(cfg, requirement="exported transforms are applied",
                            reproduction="bl_assets --scale 2", root_cause="scale left unapplied",
                            kind="wrong-convention", retry_cost={"attempt": attempt, "model_calls": 0},
                            fingerprint=["unapplied-scale"])
    expect("deduplicated", inc["count"] == 2, inc["suggested"])
    rule = {"id": "applied_scale", "version": 1, "field": "scale", "value": [1, 1, 1],
            "tolerance": 0.001, "fix": "apply scale (Ctrl+A > Scale)", "incident": inc["id"]}
    proof = incidents.propose_rule(cfg, rule, ["--scale", "2"], [], [root / "assets/crate.blend"])
    expect("fails bad fixture, passes neighbour and known-good",
           [proof[k]["status"] for k in ("bad", "good", "known0")] == ["FAIL", "PASS", "PASS"],
           proof["bad"]["message"])
    commit(root, "rule applied_scale (report-only)")
    scaled = asset_edit(cfg, "job3", "scaled", "--scale", "2")
    cand, pk = prove(cfg, "job3-int", [scaled])
    r = review.review(cfg, pk, cand["candidate"], rerun=False)
    pj = json.loads((pk / "packet.json").read_text())
    seen = [x for x in pj["results"] if x["id"] == "applied_scale"][0]
    expect("report-only: flagged but not blocking", seen["status"] == "FAIL" and r["verdict"] == "PASS")
    promoted = copy.deepcopy(cfg.data)
    promoted["policy"]["required_checks"].append("applied_scale")
    strict = config.Config(promoted, cfg.path, cfg.repo)
    pk = evidence.produce(strict, "job3-strict", "export_prop", cand["target_sha"], cand["candidate"])
    r = review.review(strict, pk, cand["candidate"], rerun=False)
    expect("after owner promotion it blocks (simulated, not saved)", r["verdict"] == "FAIL")

    step("7. leases, quiet render, stop (clock injected for the 10-minute rules)")
    now = [1000.0]
    s = scheduler.Scheduler(root / ".gm" / "lease-demo", {"cpu": 4, "ram_mb": 8000, "vram_mb": 0,
                            "vm_slots": 3}, clock=lambda: now[0])
    s.submit("opus-vm", {"cpu": 2, "ram_mb": 4000})
    s.submit("queued", {"cpu": 3, "ram_mb": 1000})
    expect("50% reserved before Opus starts", s.state_of("queued") == "queued")
    now[0] += 601
    s.tick()
    expect("unstarted lease expires, queue admitted",
           (s.state_of("opus-vm"), s.state_of("queued")) == ("expired", "granted"))
    render = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], **osproc.new_group())
    s.started("queued", render.pid)
    for frame in range(1, 5):
        now[0] += 900
        s.heartbeat("queued", progress=frame)
        notes = s.tick()
    expect("quiet progressing render keeps lease", s.state_of("queued") == "running" and not notes)
    s.takeover("", release=True)
    s.stop("")
    render.wait()

    arts = root / ".gm" / "ckpt-demo"
    arts.mkdir()
    code = ("import sys,time,pathlib; from gm import pool; a=pathlib.Path(sys.argv[1]);"
            "pool.checkpoint(a,'mesh',b'v1'); pool.checkpoint(a,'mesh',b'v2 valid');"
            "(a/'mesh.000002.ckpt').write_bytes(b'torn'); (a/'ready').touch(); time.sleep(60)")
    vm = subprocess.Popen([sys.executable, "-c", code, str(arts)], **osproc.new_group(),
                          env={**os.environ, "PYTHONPATH": str(config.TOOL_ROOT)})
    s.submit("vm2", {"cpu": 1, "ram_mb": 100}, branch="gm/x/vm2")
    s.started("vm2", vm.pid)
    deadline = time.monotonic() + 20
    while not (arts / "ready").exists() and time.monotonic() < deadline:
        time.sleep(0.05)
    import threading
    threading.Thread(target=vm.wait, daemon=True).start()
    s.stop("gm/x/vm2")
    last = pool.last_checkpoint(arts, "mesh")
    expect("stop releases and keeps last VALID checkpoint",
           s.state_of("vm2") == "stopped" and last and last.read_bytes() == b"v2 valid")

    report = merge.digest_report(cfg)
    step("digest")
    print(f"  shipped {len(report['shipped'])} · prevented {len(report['prevented'])} · "
          f"rules {len(report['rule'])} · open exceptions {len(report['exceptions'])}")
    failed = [n for n, ok in CHECKS if not ok]
    print(f"\n{len(CHECKS) - len(failed)}/{len(CHECKS)} demo expectations held. Sandbox: {root}")
    print(f"Example proof packet: {example}")
    return 1 if failed else 0
