import json, shutil, subprocess

from conftest import needs_blender
from gm import demo, engine, evidence, merge, review, worktrees

pytestmark = needs_blender


def rigged_branch(cfg, name, *extra):
    branch, wt = worktrees.add(cfg, "t", name, worktrees.pin_base(cfg.repo))
    for f in ("export_prop.py", "export_prop.json"):
        shutil.copyfile(wt / "tools" / f, wt / "recipes" / f)
    subprocess.run(cfg.blender_argv(engine.BL / "bl_assets.py", wt / "assets/crate.blend",
                                    "--rig", *extra), check=True, capture_output=True)
    (wt / "game/manifest.json").write_text(json.dumps(
        {"objects": ["crate_body"], "bones": ["root"],
         "actions": {"bob_loop": {"frames": 24, "loop": True}}}))
    demo.commit(wt, name)
    return branch


def test_rig_and_loop_checks_and_packet_tamper(sandbox):
    base = worktrees.pin_base(sandbox.repo)
    good, bad = rigged_branch(sandbox, "good"), rigged_branch(sandbox, "bad", "--loop-break")

    pk = evidence.produce(sandbox, "good", "export_prop", base, good)
    sha = worktrees.pin_base(sandbox.repo, good)
    assert review.review(sandbox, pk, sha)["verdict"] == "PASS", (pk / "summary.md").read_text()

    pk_bad = evidence.produce(sandbox, "bad", "export_prop", base, bad)
    r = review.review(sandbox, pk_bad, worktrees.pin_base(sandbox.repo, bad), rerun=False)
    assert r["verdict"] == "FAIL" and r["criteria"]["animation"]["status"] == "FAIL"

    # a lint added after the proof makes it stale
    (sandbox.repo / "rules" / "r.json").write_text(json.dumps(
        {"id": "r", "version": 1, "field": "scale", "value": [1, 1, 1], "fix": "x", "incident": "i"}))
    assert any("rules" in p for p in evidence.problems(sandbox, pk, sha))
    (sandbox.repo / "rules" / "r.json").unlink()

    # edited verdict, then altered artifact
    original = (pk / "packet.json").read_text()
    (pk / "export.json").write_text("{}")
    assert any("altered" in p for p in evidence.problems(sandbox, pk, sha))
    forged = json.loads((pk_bad / "packet.json").read_text())
    forged["verdict"] = "PASS"
    (pk_bad / "packet.json").write_text(json.dumps(forged))
    assert "signature" in evidence.problems(sandbox, pk_bad, forged["candidate"])[0]


def test_wrong_tool_version_is_never_pass(sandbox):
    base = worktrees.pin_base(sandbox.repo)
    branch = rigged_branch(sandbox, "v")
    sandbox.data["blender"]["required_version"] = "0.0.0"
    pk = evidence.produce(sandbox, "v", "export_prop", base, branch)
    assert json.loads((pk / "packet.json").read_text())["verdict"] == "INCONCLUSIVE"


def test_two_edits_of_one_blend_refused(sandbox):
    a, b = rigged_branch(sandbox, "a"), rigged_branch(sandbox, "b", "--size", "2")
    try:
        merge.integrate(sandbox, "t", [a, b])
    except RuntimeError as e:
        assert "never" in str(e)
    else:
        raise AssertionError("merged two .blend edits")
